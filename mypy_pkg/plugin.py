"""mypy plugin that type-checks logicsponge circuits.

Typing model (see README, "Typing rules"):
  every circuit X has a signature  X : In => Out  where
    In  is the record type X reads (a TypedDict; None for a source; Any if unknown),
    Out maps each output stream name to the record type it carries.
  A single term T with contract Input = sigma, Output = tau has  T : sigma => {name(T): tau}.
  Composite terms are typed as the carrier ``logsponge_circuit.Circuit[In, Out]``.
"""

from __future__ import annotations

import os
import sys
import tomllib
from collections.abc import Callable
from dataclasses import dataclass

from mypy.nodes import (
    CallExpr,
    Decorator,
    Expression,
    MypyFile,
    NameExpr,
    StrExpr,
    TypeAlias,
    TypeInfo,
    Var,
)
from mypy.erasetype import erase_typevars
from mypy.expandtype import expand_type
from mypy.options import Options
from mypy.plugin import MethodContext, Plugin
from mypy.subtypes import is_subtype
from mypy.types import (
    AnyType,
    CallableType,
    Instance,
    NoneType,
    ProperType,
    TypedDictType,
    TypeOfAny,
    TypeType,
    TypeVarId,
    TypeVarType,
    UninhabitedType,
    UnionType,
    get_proper_type,
)
from mypy.types import Type as MypyType

LS = "logicsponge.core.logicsponge"
TERM = f"{LS}.Term"
SOURCE_TERM = f"{LS}.SourceTerm"
CIRCUIT_MODULE = "logsponge_circuit"
CIRCUIT = f"{CIRCUIT_MODULE}.Circuit"

# Library terms with a fixed typing behaviour.
IDENTITY = {f"{LS}.Print"}  # passes its input item through unchanged
SINK = {f"{LS}.Stop"}  # consumes anything, produces no stream
MERGE = {f"{LS}.MergeToSingleStream"}  # flattens a product when combine=True

DEBUG = bool(os.environ.get("LOGSPONGE_DEBUG"))


def debug(msg: str) -> None:
    if DEBUG:
        print(msg)


class StreamError(Exception):
    """A typing error to report at the composition site."""


@dataclass
class Sig:
    """Signature of a circuit: ``inp => out``.

    ``inp``: ProperType (TypedDictType, Instance, UnionType, AnyType) or NoneType for a source.
    ``out``: dict stream name -> record type; empty for a sink.
    """

    inp: ProperType
    out: dict[str, MypyType]


class StreamPlugin(Plugin):
    def __init__(self, options: Options) -> None:
        super().__init__(options)

        self.allow_untyped_streams: bool = False
        config_path = "pyproject.toml"
        if options.config_file and options.config_file.endswith(".toml"):
            config_path = options.config_file
        try:
            with open(config_path, "rb") as f:
                settings = tomllib.load(f).get("tool", {}).get("logicsponge", {})
                self.allow_untyped_streams = settings.get("allow_untyped_streams", False)
        except FileNotFoundError:
            pass
        except Exception as e:  # never crash mypy on a bad config
            print(f"Warning: Could not parse configuration: {e}")

    # ------------------------------------------------------------------ hooks

    def get_additional_deps(self, file: MypyFile) -> list[tuple[int, str, int]]:
        # Make the carrier type available in every module (priority 10 = normal import).
        if file.fullname == CIRCUIT_MODULE:
            return []
        return [(10, CIRCUIT_MODULE, -1)]

    def get_method_hook(self, fullname: str) -> Callable[[MethodContext], MypyType] | None:
        cls_name, _, method = fullname.rpartition(".")
        if method not in ("__mul__", "__or__"):
            return None
        sym = self.lookup_fully_qualified(cls_name)
        info = sym.node if sym else None
        if not isinstance(info, TypeInfo) or not info.has_base(TERM):
            return None
        return self.analyze_sequential if method == "__mul__" else self.analyze_parallel

    # ------------------------------------------------------------ composition

    def analyze_sequential(self, ctx: MethodContext) -> MypyType:
        """Rule Seq:  X : a => M,  Y : b => N,  in(M) <: b   |-   X * Y : a => N."""
        operands = self._operands(ctx)
        if operands is None:
            return ctx.default_return_type
        (lhs_t, lhs_e), (rhs_t, rhs_e) = operands
        try:
            # A generic term with nothing on its left: its free variables are unknown (Any).
            left = instantiate(self.signature(ctx, lhs_t, lhs_e), AnyType(TypeOfAny.special_form))
            if not left.out:
                raise StreamError("Stream mismatch: the left side is a sink (ls.Stop) and produces no stream.")
            item = in_type(ctx, left.out)
            rhs = get_proper_type(rhs_t)
            assert isinstance(rhs, Instance)
            name = self.term_name(ctx, rhs, rhs_e)
            fullname = rhs.type.fullname

            if fullname in IDENTITY:
                out: dict[str, MypyType] = {name: item}
            elif fullname in SINK:
                out = {}
            elif fullname in MERGE:
                combine = literal_bool_kwarg(rhs_e, "combine", default=False)
                out = {name: merge_item(ctx, item) if combine else item}
            else:
                right = self.signature(ctx, rhs, rhs_e)
                if isinstance(right.inp, NoneType):
                    raise StreamError("Stream mismatch: Cannot compose into a SourceTerm.")
                right = instantiate(right, item)
                check_sub(item, right.inp)
                out = right.out
            return self.circuit(ctx, left.inp, out)
        except StreamError as e:
            ctx.api.fail(str(e), ctx.context)
            return AnyType(TypeOfAny.from_error)

    def analyze_parallel(self, ctx: MethodContext) -> MypyType:
        """Rule Par:  X : a => M,  Y : b => N,  dom M # dom N   |-   X | Y : a /\\ b => M u N."""
        operands = self._operands(ctx)
        if operands is None:
            return ctx.default_return_type
        (lhs_t, lhs_e), (rhs_t, rhs_e) = operands
        try:
            left = self.signature(ctx, lhs_t, lhs_e)
            right = self.signature(ctx, rhs_t, rhs_e)
            # Both branches receive the same items: a generic branch is instantiated from the
            # concrete input of the other branch (sound, since that input must be satisfied too).
            if free_type_vars(left.inp) and not free_type_vars(right.inp):
                left = instantiate(left, right.inp)
            elif free_type_vars(right.inp) and not free_type_vars(left.inp):
                right = instantiate(right, left.inp)
            dup = sorted(left.out.keys() & right.out.keys())
            if dup:
                raise StreamError(
                    f"Duplicate stream name '{dup[0]}' in parallel composition "
                    "(logicsponge raises ValueError); give the terms distinct name=\"...\"."
                )
            return self.circuit(ctx, meet(left.inp, right.inp), {**left.out, **right.out})
        except StreamError as e:
            ctx.api.fail(str(e), ctx.context)
            return AnyType(TypeOfAny.from_error)

    def _operands(self, ctx: MethodContext) -> tuple[tuple[MypyType, Expression | None], ...] | None:
        if not ctx.arg_types or not ctx.arg_types[0]:
            return None
        lhs_t, rhs_t = ctx.type, ctx.arg_types[0][0]
        lhs, rhs = get_proper_type(lhs_t), get_proper_type(rhs_t)
        if isinstance(lhs, AnyType) or isinstance(rhs, AnyType):
            return None  # an earlier error, or an untyped value: nothing to check
        if not isinstance(lhs, Instance) or not isinstance(rhs, Instance):
            return None
        lhs_e = getattr(ctx.context, "left", None)
        rhs_e = ctx.args[0][0] if ctx.args and ctx.args[0] else None
        return ((lhs, lhs_e), (rhs, rhs_e))

    def circuit(self, ctx: MethodContext, inp: ProperType, out: dict[str, MypyType]) -> MypyType:
        sym = self.lookup_fully_qualified(CIRCUIT)
        if sym is None or not isinstance(sym.node, TypeInfo):
            ctx.api.fail("logicsponge plugin: carrier type logsponge_circuit.Circuit not found; "
                "add 'mypy_path = $MYPY_CONFIG_FILE_DIR/mypy_pkg/stubs' to mypy.ini", ctx.context)
            return ctx.default_return_type
        return Instance(sym.node, [inp, make_record(ctx, out)])

    # ------------------------------------------------------------- signatures

    def signature(self, ctx: MethodContext, t: MypyType, expr: Expression | None) -> Sig:
        """Signature of one operand: a Circuit, or a single term with an Input/Output contract."""
        t = get_proper_type(t)
        assert isinstance(t, Instance)
        info = t.type
        if info.fullname == CIRCUIT:
            inp = get_proper_type(t.args[0])
            out = get_proper_type(t.args[1])
            assert isinstance(out, TypedDictType)
            return Sig(inp, dict(out.items))

        name = self.term_name(ctx, t, expr)
        if info.fullname in IDENTITY | MERGE:
            return Sig(AnyType(TypeOfAny.special_form), {name: AnyType(TypeOfAny.special_form)})
        if info.fullname in SINK:
            return Sig(AnyType(TypeOfAny.special_form), {})

        inp: ProperType = NoneType()
        if not info.has_base(SOURCE_TERM):
            declared_inp = self.contract(info, "Input")
            if declared_inp is None:
                if not self.allow_untyped_streams:
                    raise StreamError(f"No Input type found on '{info.name}' (declare Input = <TypedDict>).")
                declared_inp = AnyType(TypeOfAny.special_form)
            inp = declared_inp
        output = self.contract(info, "Output")
        if output is None:
            if not self.allow_untyped_streams:
                raise StreamError(f"No Output type found on '{info.name}' (declare Output = <TypedDict>).")
            output = AnyType(TypeOfAny.special_form)

        # Generic term (rule Inst): substitute the explicit type arguments, e.g. XtoY_Gen[int].
        # Arguments mypy could not determine (XtoY_Gen() is XtoY_Gen[Never]) stay free and are
        # inferred from the left operand in analyze_sequential.
        subst: dict[TypeVarId, MypyType] = {
            tv.id: arg
            for tv, arg in zip(info.defn.type_vars, t.args)
            if not isinstance(get_proper_type(arg), UninhabitedType)
        }
        if subst:
            inp = get_proper_type(expand_type(inp, subst))
            output = get_proper_type(expand_type(output, subst))
        return Sig(inp, {name: output})

    def term_name(self, ctx: MethodContext, t: Instance, expr: Expression | None) -> str:
        """Stream name of a term: a literal name="..." argument, else the class name."""
        if isinstance(expr, CallExpr):
            for arg_name, arg in zip(expr.arg_names, expr.args):
                if arg_name == "name":
                    if isinstance(arg, StrExpr):
                        return arg.value
                    raise StreamError(
                        f"Stream name of '{t.type.name}' is not a string literal; "
                        "the plugin cannot know the name of its output stream."
                    )
        return t.type.name

    def contract(self, info: TypeInfo, attr: str) -> ProperType | None:
        """Type declared by ``Input`` / ``Output`` on a term class (searched through the MRO)."""
        sym = None
        for base in info.mro:
            sym = base.get(attr)
            if sym:
                break
        if sym is None or sym.node is None:
            return None
        node = sym.node
        if isinstance(node, TypeInfo):  # nested class
            return record_of(Instance(node, []))
        if isinstance(node, TypeAlias):  # Input = Any / Union[...] / Generic[...]
            return record_of(node.target)
        if isinstance(node, Decorator):  # @property def Input(self) -> type[X]
            typ = get_proper_type(node.func.type)
            if isinstance(typ, CallableType):
                ret = get_proper_type(typ.ret_type)
                if isinstance(ret, TypeType):
                    return record_of(ret.item)
            return None
        if isinstance(node, Var):  # Input = SomeTypedDict
            typ = get_proper_type(node.type)
            if isinstance(typ, TypeType):
                return record_of(typ.item)
            if isinstance(typ, CallableType) and typ.is_type_obj():
                return record_of(typ.ret_type)
            if isinstance(typ, Instance) and typ.type.fullname == "builtins.type" and typ.args:
                return record_of(typ.args[0])
        debug(f"Unsupported {attr} declaration on {info.fullname}: {type(node).__name__}")
        return None


# ------------------------------------------------------------------- helpers


def record_of(t: MypyType) -> ProperType:
    """Normalise a declared contract to a TypedDictType when possible."""
    t = get_proper_type(t)
    if isinstance(t, Instance) and t.type.fullname == "typing.Any":
        return AnyType(TypeOfAny.explicit)
    if isinstance(t, Instance) and t.type.typeddict_type is not None:
        return t.type.typeddict_type
    return t


def make_record(ctx: MethodContext, items: dict[str, MypyType]) -> TypedDictType:
    fallback = ctx.api.named_generic_type("typing._TypedDict", [])
    return TypedDictType(dict(items), set(items), set(), fallback)


def in_type(ctx: MethodContext, out: dict[str, MypyType]) -> MypyType:
    """Item received by the next term: the stream itself, or the product keyed by stream name."""
    if len(out) == 1:
        return next(iter(out.values()))
    return make_record(ctx, out)


def free_type_vars(t: MypyType) -> set[TypeVarId]:
    """Type variables occurring in a contract (records, instances, unions)."""
    p = get_proper_type(t)
    if isinstance(p, TypeVarType):
        return {p.id}
    children: list[MypyType] = []
    if isinstance(p, TypedDictType):
        children = list(p.items.values())
    elif isinstance(p, Instance):
        children = list(p.args)
    elif isinstance(p, UnionType):
        children = list(p.items)
    found: set[TypeVarId] = set()
    for child in children:
        found |= free_type_vars(child)
    return found


def unify(provided: MypyType, required: MypyType, bindings: dict[TypeVarId, MypyType]) -> None:
    """Bind the type variables of ``required`` by matching it against ``provided``.

    The first occurrence of a variable fixes it; later occurrences are then checked by
    check_sub like any other field.
    """
    p, r = get_proper_type(provided), get_proper_type(required)
    if isinstance(r, TypeVarType):
        if r.id not in bindings and not isinstance(p, AnyType):
            bindings[r.id] = p
        return
    if isinstance(p, TypedDictType) and isinstance(r, TypedDictType):
        for key, req in r.items.items():
            if key in p.items:
                unify(p.items[key], req, bindings)
    elif isinstance(p, Instance) and isinstance(r, Instance) and p.type == r.type:
        for pa, ra in zip(p.args, r.args):
            unify(pa, ra, bindings)


def instantiate(sig: Sig, item: MypyType) -> Sig:
    """Rule Inst with inference: solve in(M) <: Input[X] for the free variables of a generic term.

    Variables that the input does not determine are erased to Any in the output.
    """
    free = free_type_vars(sig.inp) | {v for t in sig.out.values() for v in free_type_vars(t)}
    if not free:
        return sig
    bindings: dict[TypeVarId, MypyType] = {}
    unify(item, sig.inp, bindings)

    def solve(t: MypyType) -> MypyType:
        return erase_typevars(expand_type(t, bindings), free - bindings.keys())

    return Sig(get_proper_type(solve(sig.inp)), {k: solve(v) for k, v in sig.out.items()})


def literal_bool_kwarg(expr: Expression | None, kwarg: str, default: bool) -> bool:
    """Value of a keyword argument written as a literal True / False in a constructor call."""
    if not isinstance(expr, CallExpr):
        return default
    for arg_name, arg in zip(expr.arg_names, expr.args):
        if arg_name == kwarg:
            if isinstance(arg, NameExpr) and arg.fullname in ("builtins.True", "builtins.False"):
                return arg.fullname == "builtins.True"
            raise StreamError(f"'{kwarg}=' must be a literal True or False for the plugin to type the stream.")
    return default


def merge_item(ctx: MethodContext, item: MypyType) -> MypyType:
    """Rule Merge: MergeToSingleStream(combine=True) concatenates the records of a product.

    At runtime it flattens every field that is itself a DataItem (one per input stream) into one
    dict, the right-most stream winning on a key collision; an item without nested records is
    forwarded unchanged.
    """
    p = get_proper_type(item)
    if isinstance(p, AnyType) or not isinstance(p, TypedDictType):
        return item
    fields = {k: get_proper_type(v) for k, v in p.items.items()}
    nested = [k for k, v in fields.items() if isinstance(v, TypedDictType)]
    if not nested:
        return item  # a single stream: identity
    if len(nested) != len(fields):
        raise StreamError("Unsupported composition: MergeToSingleStream(combine=True) on an item mixing records and plain values.")
    merged: dict[str, MypyType] = {}
    origin: dict[str, str] = {}
    for stream, rec in fields.items():
        assert isinstance(rec, TypedDictType)
        for key, typ in rec.items.items():
            if key in merged:
                raise StreamError(
                    f"Stream mismatch: MergeToSingleStream(combine=True) would overwrite key '{key}' "
                    f"from stream '{origin[key]}' with stream '{stream}'; rename one of them."
                )
            merged[key], origin[key] = typ, stream
    return make_record(ctx, merged)


def meet(a: ProperType, b: ProperType) -> ProperType:
    """Input of a parallel composition: a record satisfying both inputs."""
    if isinstance(a, AnyType):
        return b
    if isinstance(b, AnyType):
        return a
    if isinstance(a, NoneType):
        return b
    if isinstance(b, NoneType):
        return a
    if is_subtype(a, b):
        return a
    if is_subtype(b, a):
        return b
    if isinstance(a, TypedDictType) and isinstance(b, TypedDictType):
        items = dict(a.items)
        for key, typ in b.items.items():
            if key in items and isinstance(get_proper_type(items[key]), TypeVarType):
                items[key] = typ  # a generic branch: the concrete requirement is the meet
            elif key in items and isinstance(get_proper_type(typ), TypeVarType):
                pass
            elif key in items and not is_subtype(items[key], typ):
                if is_subtype(typ, items[key]):
                    items[key] = typ
                else:
                    raise StreamError(f"Stream mismatch: branches require incompatible types for key '{key}'.")
            elif key not in items:
                items[key] = typ
        return TypedDictType(items, set(items), set(), a.fallback)
    raise StreamError("Stream mismatch: branches of a parallel composition require incompatible inputs.")


def check_sub(provided: MypyType, required: MypyType, path: str = "") -> None:
    """Structural (width + depth) subtyping on records; raises StreamError on mismatch."""
    p, r = get_proper_type(provided), get_proper_type(required)
    if isinstance(p, AnyType) or isinstance(r, AnyType):
        return
    if isinstance(r, UnionType):
        errors = []
        for item in r.items:
            try:
                check_sub(p, item, path)
                return
            except StreamError as e:
                errors.append(str(e))
        raise StreamError(errors[0] if errors else "Stream mismatch.")
    if isinstance(p, TypedDictType) and isinstance(r, TypedDictType):
        for key, req in r.items.items():
            where = f"{path}.{key}" if path else key
            if key not in p.items:
                raise StreamError(
                    f"Stream mismatch: Input expects key '{where}', but Output does not provide it."
                )
            check_sub(p.items[key], req, where)
        return
    if not is_subtype(p, r):
        if path:
            raise StreamError(f"Stream mismatch: Key '{path}' type mismatch (expected {r}, got {p}).")
        raise StreamError(f"Stream mismatch: cannot compose {p} into {r}.")


def plugin(version: str) -> type[Plugin]:
    debug(f"StreamPlugin loaded for mypy {version}, python {sys.version}")
    return StreamPlugin
