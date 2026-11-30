"""Built-in logicsponge terms: `ls.Print` passes its input type through unchanged,
`ls.Stop` is a sink that accepts any stream."""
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


class IntFun(ls.FunctionTerm):
    Input = IntMsg
    Output = IntMsg

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return di


class StrFun(ls.FunctionTerm):
    Input = StrMsg
    Output = StrMsg

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return di


# --- accepted -------------------------------------------------------------
ok_print = Source() * ls.Print() * IntFun()  # Print keeps IntMsg
ok_stop = Source() * IntFun() * ls.Stop()
ok_full = Source() * IntFun() * ls.Print() * ls.Stop()

# --- rejected -------------------------------------------------------------
bad_through_print = Source() * ls.Print() * StrFun()  # E: Key 'msg' type mismatch
