"""Parallel composition `A | B`.

At runtime `A | B` broadcasts its input to both branches, and the next term receives ONE item
holding every branch output, keyed by stream name (the term's `name=`, else its class name):
    Source() * (Double() | Negate()) * C      # C receives {"Double": {...}, "Negate": {...}}
Branches are synchronised (inner join): every key of that product is always present.
"""
from collections.abc import Iterator
from typing import TypedDict, reveal_type

import logicsponge.core as ls


class IntMsg(TypedDict):
    value: int


class StrMsg(TypedDict):
    value: str


class Source(ls.SourceTerm):
    Output = IntMsg

    def generate(self) -> Iterator[ls.DataItem]:
        yield ls.DataItem({"value": 1})


class Double(ls.FunctionTerm):
    Input = IntMsg
    Output = IntMsg

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"value": di["value"] * 2})


class Negate(ls.FunctionTerm):
    Input = IntMsg
    Output = IntMsg

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"value": -di["value"]})


class Shout(ls.FunctionTerm):
    Input = StrMsg
    Output = StrMsg

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return di


class Pair(TypedDict):  # the product produced by Double() | Negate()
    Double: IntMsg
    Negate: IntMsg


class SumPair(ls.FunctionTerm):
    Input = Pair
    Output = IntMsg

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"value": di["Double"]["value"] + di["Negate"]["value"]})


class LeftRight(TypedDict):
    left: IntMsg
    right: IntMsg


class SumLeftRight(ls.FunctionTerm):
    Input = LeftRight
    Output = IntMsg

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"value": di["left"]["value"] + di["right"]["value"]})


# --- accepted -------------------------------------------------------------
ok_fanout = Source() * (Double() | Negate())
ok_product = Source() * (Double() | Negate()) * SumPair() * Double()
ok_named = Source() * (Double(name="left") | Double(name="right")) * SumLeftRight()
ok_print = Source() * (Double() | Negate()) * ls.Print() * SumPair()  # Print forwards the product
reveal_type(ok_fanout)  # N: Revealed type is "logsponge_circuit.Circuit[None, TypedDict({'Double': TypedDict

# --- rejected -------------------------------------------------------------
# Both branches receive the same input, so their Input types must be compatible.
bad_inputs = Source() * (Double() | Shout())  # E: branches require incompatible types for key 'value'

# The next term receives {"Double": ..., "Negate": ...}, not an IntMsg (KeyError at runtime).
bad_consume = Source() * (Double() | Negate()) * Double()  # E: Input expects key 'value'

# The product is keyed by stream name: SumPair needs "Double" and "Negate".
bad_names = Source() * (Double(name="left") | Negate()) * SumPair()  # E: Input expects key 'Double'

# Two streams with the same name: logicsponge raises ValueError when building the circuit.
bad_duplicate = Source() * (Double() | Double())  # E: Duplicate stream name 'Double'
