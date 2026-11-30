# xfail: generic terms (XtoY_Gen[T]) are not resolved yet
"""Generic terms: `XtoY_Gen[int]` maps {x: int} to {y: int}."""
from collections.abc import Iterator
from typing import Generic, TypedDict, TypeVar

import logicsponge.core as ls

T = TypeVar("T")


class GenX(TypedDict, Generic[T]):
    x: T


class GenY(TypedDict, Generic[T]):
    y: T


IntX = TypedDict("IntX", {"x": int})
IntY = TypedDict("IntY", {"y": int})


class CreateIntX(ls.SourceTerm):
    Output = IntX

    def generate(self) -> Iterator[ls.DataItem]:
        yield ls.DataItem({"x": 42})


class XtoY_Gen(ls.FunctionTerm, Generic[T]):
    @property
    def Input(self) -> type[GenX[T]]:
        return GenX[T]

    @property
    def Output(self) -> type[GenY[T]]:
        return GenY[T]

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"y": di["x"]})


class PrintIntY(ls.FunctionTerm):
    Input = IntY
    Output = IntY

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return di


ok_explicit = CreateIntX() * XtoY_Gen[int]() * PrintIntY()
