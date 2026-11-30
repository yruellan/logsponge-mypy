# xfail: the Merge rule (MergeToSingleStream after a parallel composition) is not implemented yet (option C)
"""Fan-out then merge: `Src * (A | B) * ls.MergeToSingleStream() * C`,
where C accepts the outputs of both branches."""
from collections.abc import Iterator
from typing import TypedDict, Union

import logicsponge.core as ls

InputMsg = TypedDict("InputMsg", {"value": int})
OutA = TypedDict("OutA", {"a_val": str})
OutB = TypedDict("OutB", {"b_val": float})
FinalMsg = TypedDict("FinalMsg", {"final_val": str})


class Source(ls.SourceTerm):
    Output = InputMsg

    def generate(self) -> Iterator[ls.DataItem]:
        yield ls.DataItem({"value": 1})


class ProcessorA(ls.FunctionTerm):
    Input = InputMsg
    Output = OutA

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"a_val": str(di["value"])})


class ProcessorB(ls.FunctionTerm):
    Input = InputMsg
    Output = OutB

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"b_val": di["value"] * 1.5})


class Collect(ls.FunctionTerm):
    Input = Union[OutA, OutB]
    Output = FinalMsg

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"final_val": str(di)})


ok_merge = Source() * (ProcessorA() | ProcessorB()) * ls.MergeToSingleStream(combine=True) * Collect()
