from __future__ import annotations
from typing import Optional, Callable
from enum import Enum, auto
import sys
import tomllib

from mypy.plugin import Plugin, MethodContext
from mypy.types import (
    Type as MypyType, Instance, TypeVarType,
    AnyType, TypeOfAny, TypeType, CallableType, TypedDictType,
    UnionType, get_proper_type,
)
from mypy.nodes import TypeInfo, Var, TypeAlias, Decorator
from mypy.subtypes import is_subtype
from mypy.expandtype import expand_type
from mypy.options import Options

# https://mypy.readthedocs.io/en/stable/extending_mypy.html

class StreamPlugin(Plugin):

    def __init__(self, options: Options) -> None:
        super().__init__(options)
        
        # Default value
        self.allow_untyped_streams: bool = False
        
        # Try to read from pyproject.toml
        # Note: options.config_file might be 'mypy.ini', 'pyproject.toml', or None
        config_path = "pyproject.toml" 
        
        # If the user explicitly passed a config file to mypy, checks if it is useful
        if options.config_file and options.config_file.endswith(".toml"):
            config_path = options.config_file

        try:
            with open(config_path, "rb") as f:
                data = tomllib.load(f)
                # Navigate to [tool.logicsponge]
                settings = data.get("tool", {}).get("logicsponge", {})
                self.allow_untyped_streams = settings.get("allow_untyped_streams", False)
                
                print(f"Logicsponge Plugin: allow_untyped_streams = {self.allow_untyped_streams}")
        except FileNotFoundError:
            pass
        except Exception as e:
            # Be careful not to crash Mypy if config parsing fails
            print(f"Warning: Could not parse configuration: {e}")


    def get_method_hook(self, fullname: str) -> Optional[Callable[[MethodContext], MypyType]]:
        # Only run this plugin for subclasses of logicsponge's Term.
        # mypy names the hook after the receiver's class (e.g. "hw2.Source.__mul__"),
        # so we look the class up and check its MRO instead of the module prefix.
        cls_name, _, _ = fullname.rpartition(".")
        sym = self.lookup_fully_qualified(cls_name)
        info = sym.node if sym else None
        if not isinstance(info, TypeInfo) or not info.has_base("logicsponge.core.logicsponge.Term"):
            return None
            
        if fullname.endswith(".__mul__"):
            return self.analyze_composition
        if fullname.endswith(".__or__"):
            return self.analyze_parallel
        return None
    
    def analyze_parallel(self, ctx: MethodContext) -> MypyType:
        """
        Hook for the '|' operator (parallel composition).
        Returns a Union of the LHS and RHS types, effectively modeling 
        the result as a group of parallel streams.
        """
        lhs_type = ctx.type
        if not ctx.arg_types or not ctx.arg_types[0]:
            return ctx.default_return_type
        rhs_type = ctx.arg_types[0][0]
        
        # We simply unite the types. Subsequent '*' operations will need to 
        # check compatibility against every member of this union.
        return UnionType.make_union([lhs_type, rhs_type])

    def analyze_composition(self, ctx: MethodContext) -> MypyType:
        """
        Hook for the '*' operator (stream composition).
        Checks if LHS can feed into RHS. Handles cases where LHS or RHS
        are Unions (created by '|' or branching) by verifying all combinations.
        """
        lhs_type = ctx.type
        if not ctx.arg_types or not ctx.arg_types[0]:
            return ctx.default_return_type
        rhs_type = ctx.arg_types[0][0]

        # Helper to flatten nested Unions into a list of Instances
        def get_instances(t: MypyType) -> list[Instance]:
            t = get_proper_type(t)
            if isinstance(t, Instance):
                return [t]
            if isinstance(t, UnionType):
                res = []
                for item in t.items:
                    res.extend(get_instances(item))
                return res
            return []

        # If either side is Any, we cannot strictly check, so we pass.
        if isinstance(get_proper_type(lhs_type), AnyType) or isinstance(get_proper_type(rhs_type), AnyType):
            return rhs_type

        lhs_instances = get_instances(lhs_type)
        rhs_instances = get_instances(rhs_type)

        # If we can't analyze the types (e.g. they aren't Instances or Unions), fallback.
        if not lhs_instances or not rhs_instances:
            return ctx.default_return_type

        # Cartesian Product Check:
        # If LHS is (A | B) and RHS is C, we must ensure A->C is valid AND B->C is valid.
        # If LHS is A and RHS is (C | D), we must ensure A->C is valid AND A->D is valid.
        results = []
        for lhs in lhs_instances:
            for rhs in rhs_instances:
                # Check this specific pair
                res = self.check_pair_compatibility(ctx, lhs, rhs)
                results.append(res)
        
        # Return the union of all resulting types. 
        # E.g. (A | B) * C  -> Union[Result(A*C), Result(B*C)]
        return UnionType.make_union(results)
    
    def check_pair_compatibility(self, ctx: MethodContext, lhs_type: Instance, rhs_type: Instance) -> MypyType:
        """
        Logic to check if a specific LHS Instance matches a specific RHS Instance.
        Refactored from original check_stream_compatibility to accept explicit types.
        """

        print(f"\nAnalyzing stream {lhs_type} * {rhs_type}")
        
        class Behavior(Enum):
            SOURCE = auto()
            IDENTITY = auto()
            SINK = auto()
        
        LIBRARY_BEHAVIORS = {
            "logicsponge.core.logicsponge.Print": Behavior.IDENTITY,
            "logicsponge.core.logicsponge.Stop": Behavior.SINK,
            # "logicsponge.core.logicsponge.JsonParser": Behavior.IDENTITY,
        }

        rhs_fullname = rhs_type.type.fullname
        rhs_behavior: Behavior | None = LIBRARY_BEHAVIORS.get(rhs_fullname)
        # lhs_fullname = lhs_type.type.fullname
        # lhs_behavior = LIBRARY_BEHAVIORS.get(lhs_fullname)

        if rhs_behavior is Behavior.SOURCE:
            ctx.api.fail(
                "Stream mismatch: Cannot compose into a SourceTerm.",
                ctx.context
            )
            return AnyType(TypeOfAny.from_error)
        if rhs_behavior is Behavior.IDENTITY:
            print(f"\tIdentity term detected: passing through type {lhs_type}")
            return lhs_type

        if rhs_behavior is Behavior.SINK:
            print(f"\tSink term detected: accepting any input, returning {rhs_type}")
            return rhs_type
        
        # CASE 3: Regular Terms

        # 1. Extract Output type from Left Hand Side (LHS)
        lhs_output = self._get_type_attribute(lhs_type.type, "Output")
        if lhs_output is None:
            if self.allow_untyped_streams:
                print("\tAllowing untyped stream due to configuration.")
                return rhs_type
            ctx.api.fail("No Output type found on LHS of stream composition.", ctx.context)
            return AnyType(TypeOfAny.from_error)
        
        # 2. Extract Input type from Right Hand Side (RHS)
        rhs_input = self._get_type_attribute(rhs_type.type, "Input")
        if rhs_input is None:
            if self.allow_untyped_streams:
                print("\tAllowing untyped stream due to configuration.")
                return rhs_type
            ctx.api.fail("No Input type found on RHS of stream composition.", ctx.context)
            return AnyType(TypeOfAny.from_error)
        
        # 3. Check Compatibility
        return self._check_stream_compatibility(ctx, rhs_type, lhs_output, rhs_input)


    def _check_stream_compatibility(self, ctx: MethodContext, rhs_type: Instance, lhs_output: TypeInfo, rhs_input: TypeInfo) -> MypyType:
        """
        Logic to check if LHS output matches RHS input using structural subtyping.
        Corrected to verify that LHS satisfies all requirements of RHS.
        """
        
        # 1. Exact Name Match (Optimization)
        if lhs_output.fullname == rhs_input.fullname:
            return rhs_type

        # 2. Handle 'Any'
        if rhs_input.fullname == 'typing.Any':
            return rhs_type

        # 3. Nominal Subtype Check (Inheritance)
        # Useful if not using TypedDicts, or if one inherits from the other
        lhs_out_inst = Instance(lhs_output, [])
        rhs_in_inst = Instance(rhs_input, [])
        if is_subtype(lhs_out_inst, rhs_in_inst):
            return rhs_type

        # 4. TypedDict Structural Check
        if lhs_output.typeddict_type is None or rhs_input.typeddict_type is None:
            # If we are here, nominal check failed and one isn't a TypedDict.
            # We fail because we cannot perform structural comparison on non-TypedDicts.
            ctx.api.fail(
                f"Stream mismatch: Cannot compose '{lhs_output.name}' into '{rhs_input.name}' "
                "(types match neither by inheritance nor TypedDict structure).",
                ctx.context
            )
            return ctx.default_return_type
        
        # Prepare generic mappings for the RHS (Input)
        rhs_map = dict(zip(rhs_type.type.type_vars, rhs_type.args))
        
        # KEY FIX: Iterate over RHS (Requirements), not LHS (Available)
        # We need to ensure every key required by RHS exists in LHS.
        required_inputs = rhs_input.typeddict_type.items
        available_outputs = lhs_output.typeddict_type.items
        
        for key, type_r in required_inputs.items():
            
            # Check A: Does the Output have the required key?
            type_l = available_outputs.get(key)
            if type_l is None:
                ctx.api.fail(
                    f"Stream mismatch: Input expects key '{key}', but Output does not provide it.",
                    ctx.context
                )
                return AnyType(TypeOfAny.from_error)

            # Check B: Are the types compatible?
            expected_type = expand_type(type_r, rhs_map)
            
            if not is_subtype(type_l, expected_type):
                ctx.api.fail(
                    f"Stream mismatch: Key '{key}' type mismatch.\n"
                    f"  Expected: {expected_type}\n"
                    f"  Got:      {type_l}",
                    ctx.context
                )
                return AnyType(TypeOfAny.from_error)
        
        # If we survive the loop, the types are compatible.
        return rhs_type
        
    def _get_type_attribute(self, type_info: TypeInfo, attr_name: str) -> Optional[TypeInfo]:
        """
        Searches for a class attribute (e.g., 'Input', 'Output') in the class 
        and its parents, returning the TypeInfo of the value assigned to it.
        """
        
        # 1. Search the Class and its Parents (MRO)
        # type_info.get() only checks the class itself. 
        # We iterate MRO to find inherited attributes.
        sym = None
        for base in type_info.mro:
            sym = base.get(attr_name)
            if sym:
                break

        if not sym or not sym.node:
            # Debug tip: If this hits, the line 'Output = ...' is missing from your python code.
            print(f"\tNo '{attr_name}' attribute found in {type_info.name}")
            return None

        node = sym.node

        # CASE A: It is a nested class definition
        # class Hello(...):
        #     class Output(TypedDict): ...
        if isinstance(node, TypeInfo):
            print("\tOutput/Input attribute is a TypeInfo.")
            return node
        
        # CASE B: It is a Type Alias
        if isinstance(node, TypeAlias):
            print("\tOutput/Input attribute is a TypeAlias.")
            print(f"{node = }")

            return None
        
        # CASE C: It is a Decorator
        if isinstance(node, Decorator):
            print("\tOutput/Input attribute is a Decorator.")

            if not isinstance(node.type, CallableType):
                print(f"Decorator type is not a CallableType : {type(node.type)}")
                return None
            
            print(f"Decorator type is CallableType: {node.type}")
            ret_type = get_proper_type(node.type.ret_type)
            print(f"\tRet_type is {ret_type}")
            if not isinstance(ret_type, TypeType):
                print("\tOutput/Input attribute does not reference a class")
                return None
            
            item_type = get_proper_type(ret_type.item)
            print(f"Decorator return type is TypeType: {ret_type.item} ({item_type})")
            print(type(item_type)) # mypy.types.TypedDictType

            if isinstance(item_type, Instance):
                return item_type.type
            elif isinstance(item_type, TypedDictType):
                return item_type.fallback.type
            else:
                print("Stream mismatch: Output/Input attribute does not reference a class.")
                return None

        # CASE D: It is a variable assignment
        # class Hello(...):
        #     Output = HelloMsg
        if not isinstance(node, Var):
            print("\tOutput/Input attribute is not of type 'Type[...]'.")
            print(f"{type(node) = }\n{node = }")
            return None
        
        # Unwrap the variable's type
        # The type of the variable 'Output' is 'Type[HelloMsg]'
        var_type = get_proper_type(node.type)
        
        # SUB-CASE 1: It's a TypeType (e.g. Output: Type[HelloMsg] = ...)
        if isinstance(var_type, TypeType):
            item_type = get_proper_type(var_type.item)
            if isinstance(item_type, Instance):
                return item_type.type
            else:
                print("\tOutput/Input attribute does not reference a class.")
                return None

        # SUB-CASE 2: It's a Callable (e.g. Output = HelloMsg)
        # Mypy treats the class symbol 'HelloMsg' as its constructor.
        if isinstance(var_type, CallableType):
            # We want the return type of the constructor: "-> HelloMsg"
            ret_type = get_proper_type(var_type.ret_type)
            if isinstance(ret_type, Instance):
                return ret_type.type
            elif isinstance(ret_type, TypedDictType):
                return ret_type.fallback.type
            else:
                print("\tOutput/Input attribute does not reference a class.")
                print(f"{type(ret_type) = }\n{ret_type = }")
                return None
        
        # SUB-CASE 3: Legacy Instance check (fallback)
        if isinstance(var_type, Instance):
            
            if var_type.type.fullname != 'builtins.type':
                print("\tOutput/Input attribute is not of type 'Type[...]'.")
                return None

            # The argument to Type[...] is the actual class (HelloMsg)
            if not var_type.args:
                print("\tOutput/Input attribute has no type arguments.")
                return None

            actual_type = get_proper_type(var_type.args[0])
            if isinstance(actual_type, Instance):
                return actual_type.type
            else:
                print("\tOutput/Input attribute does not reference a class.")
                return None
            
        print("\tOutput/Input attribute is nor TypeType nor Instance.")
        print(f"{type(var_type) = }\n{var_type = }")
        return None

def plugin(version: str) -> type[Plugin]:
    print(f"StreamPlugin loaded for mypy version {version} and python version {sys.version}")
    return StreamPlugin