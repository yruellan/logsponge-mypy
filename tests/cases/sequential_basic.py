"""Sequential composition `A * B`: A's Output must satisfy B's Input.

Each term declares its data contract with class attributes:
    Input  = <TypedDict the term reads>
    Output = <TypedDict the term produces>
"""
from collections.abc import Iterator
from typing import TypedDict

import logicsponge.core as ls


class IntMsg(TypedDict):
    msg: int


class StrMsg(TypedDict):
    msg: str


class Source(ls.SourceTerm):
    Output = IntMsg

    def generate(self) -> Iterator[ls.DataItem]:
        yield ls.DataItem({"msg": 42})


class IntFun(ls.FunctionTerm):  # int -> int
    Input = IntMsg
    Output = IntMsg

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"msg": di["msg"] + 1})


class StrFun(ls.FunctionTerm):  # str -> str
    Input = StrMsg
    Output = StrMsg

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"msg": di["msg"] * 2})


class ToStr(ls.FunctionTerm):  # int -> str
    Input = IntMsg
    Output = StrMsg

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"msg": str(di["msg"])})


class ToInt(ls.FunctionTerm):  # str -> int
    Input = StrMsg
    Output = IntMsg

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"msg": int(di["msg"])})


# --- accepted -------------------------------------------------------------
ok_simple = Source() * IntFun()
ok_chain = Source() * IntFun() * IntFun()
ok_conversions = Source() * ToStr() * StrFun() * ToInt() * IntFun()

# --- rejected -------------------------------------------------------------
bad_after_source = Source() * StrFun()  # E: Stream mismatch: Key 'msg' type mismatch
bad_in_middle = Source() * ToStr() * IntFun()  # E: Stream mismatch: Key 'msg' type mismatch
bad_converter = Source() * ToInt()  # E: Stream mismatch: Key 'msg' type mismatch
