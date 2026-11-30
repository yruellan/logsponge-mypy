"""Structural matching: the producer must provide every key the consumer requires,
with a compatible type. Extra keys are allowed, and `Any` accepts anything."""
from collections.abc import Iterator
from typing import Any, TypedDict

import logicsponge.core as ls


class Point(TypedDict):
    x: int
    y: int


class Point3D(TypedDict):
    x: int
    y: int
    z: int


class OnlyX(TypedDict):
    x: int


class FloatX(TypedDict):
    x: float


class AnyX(TypedDict):
    x: Any


class Source2D(ls.SourceTerm):
    Output = Point

    def generate(self) -> Iterator[ls.DataItem]:
        yield ls.DataItem({"x": 1, "y": 2})


class ReadX(ls.FunctionTerm):
    Input = OnlyX
    Output = OnlyX

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return di


class ReadFloatX(ls.FunctionTerm):
    Input = FloatX
    Output = FloatX

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return di


class ReadAnyX(ls.FunctionTerm):
    Input = AnyX
    Output = AnyX

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return di


class Read3D(ls.FunctionTerm):
    Input = Point3D
    Output = Point3D

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return di


class ReadAnything(ls.FunctionTerm):
    Input = Any
    Output = OnlyX

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"x": 0})


# --- accepted -------------------------------------------------------------
ok_extra_keys = Source2D() * ReadX()  # {x, y} provides {x}
ok_subtype_value = Source2D() * ReadFloatX()  # int is accepted where float is expected
ok_any_value = Source2D() * ReadAnyX()  # x: Any accepts x: int
ok_any_input = Source2D() * ReadAnything()  # Input = Any accepts every stream

# --- rejected -------------------------------------------------------------
bad_missing_key = Source2D() * Read3D()  # E: Input expects key 'z', but Output does not provide it
bad_narrower_value = Source2D() * ReadFloatX() * ReadX()  # E: Key 'x' type mismatch
