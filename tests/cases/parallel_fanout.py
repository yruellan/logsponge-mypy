"""Parallel composition `A | B`: `Src * (A | B)` feeds Src into every branch,
so each branch must accept Src's Output."""
from collections.abc import Iterator
from typing import TypedDict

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


# --- accepted -------------------------------------------------------------
ok_fanout = Source() * (Double() | Negate())
ok_fanout_then = Source() * (Double() | Negate()) * Double()  # both branches output IntMsg

# --- rejected -------------------------------------------------------------
bad_branch = Source() * (Double() | Shout())  # E: Key 'value' type mismatch  # N: Right operand is of type "Double | Shout"
