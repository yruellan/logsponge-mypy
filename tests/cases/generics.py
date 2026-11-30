"""Generic terms: a term parameterised by a type variable, e.g. `XtoY_Gen[T]` maps {x: T} to {y: T}.

* Explicit instantiation `XtoY_Gen[int]()` substitutes T := int in Input and Output.
* Without a type argument, T is inferred from the item the term receives:
  `CreateIntX() * XtoY_Gen()` binds T := int, so its output is {y: int}.
* A variable that cannot be inferred (nothing on the left) becomes Any.
"""
from collections.abc import Iterator
from typing import Generic, TypedDict, TypeVar, reveal_type

import logicsponge.core as ls

T = TypeVar("T")


class GenX(TypedDict, Generic[T]):
    x: T


class GenY(TypedDict, Generic[T]):
    y: T


IntX = TypedDict("IntX", {"x": int})
StrX = TypedDict("StrX", {"x": str})
IntY = TypedDict("IntY", {"y": int})


class CreateIntX(ls.SourceTerm):
    Output = IntX

    def generate(self) -> Iterator[ls.DataItem]:
        yield ls.DataItem({"x": 42})


class CreateStrX(ls.SourceTerm):
    Output = StrX

    def generate(self) -> Iterator[ls.DataItem]:
        yield ls.DataItem({"x": "hello"})


class XtoY_Gen(ls.FunctionTerm, Generic[T]):
    @property
    def Input(self) -> type[GenX[T]]:
        return GenX[T]

    @property
    def Output(self) -> type[GenY[T]]:
        return GenY[T]

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"y": di["x"]})


class ReadIntX(ls.FunctionTerm):
    Input = IntX
    Output = IntX

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return di


class PrintIntY(ls.FunctionTerm):
    Input = IntY
    Output = IntY

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return di


# --- accepted -------------------------------------------------------------
ok_explicit = CreateIntX() * XtoY_Gen[int]() * PrintIntY()
ok_inferred = CreateIntX() * XtoY_Gen() * PrintIntY()  # T := int from {x: int}
ok_in_branch = CreateIntX() * (XtoY_Gen() | ReadIntX())  # T := int from the other branch
ok_no_left = XtoY_Gen() * PrintIntY()  # nothing to infer T from: T is Any
reveal_type(CreateIntX() * XtoY_Gen())  # N: TypedDict({'XtoY_Gen': TypedDict('generics.GenY', {'y': builtins.int})})
reveal_type(CreateStrX() * XtoY_Gen())  # N: TypedDict({'XtoY_Gen': TypedDict('generics.GenY', {'y': builtins.str})})

# --- rejected -------------------------------------------------------------
bad_explicit = CreateIntX() * XtoY_Gen[str]()  # E: Key 'x' type mismatch (expected builtins.str, got builtins.int)
bad_inferred = CreateStrX() * XtoY_Gen() * PrintIntY()  # E: Key 'y' type mismatch (expected builtins.int, got builtins.str)
bad_in_branch = CreateStrX() * (XtoY_Gen() | ReadIntX())  # E: Key 'x' type mismatch (expected builtins.int, got builtins.str)
