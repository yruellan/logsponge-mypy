# xfail: `A * B` is typed as B, so a composite branch loses its Input (option B)
"""Branches that are themselves pipelines: `Src * (A * SinkA | B * SinkB)`.
This should type-check: Src feeds A and B, which feed their own sinks."""
from collections.abc import Iterator
from typing import TypedDict

import logicsponge.core as ls

InputMsg = TypedDict("InputMsg", {"data": int})
OutA = TypedDict("OutA", {"a_processed": bool})
OutB = TypedDict("OutB", {"b_processed": bool})
VoidMsg = TypedDict("VoidMsg", {})


class Source(ls.SourceTerm):
    Output = InputMsg

    def generate(self) -> Iterator[ls.DataItem]:
        yield ls.DataItem({"data": 10})


class ProcessorA(ls.FunctionTerm):
    Input = InputMsg
    Output = OutA

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"a_processed": True})


class ProcessorB(ls.FunctionTerm):
    Input = InputMsg
    Output = OutB

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"b_processed": True})


class SinkA(ls.FunctionTerm):
    Input = OutA
    Output = VoidMsg

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({})


class SinkB(ls.FunctionTerm):
    Input = OutB
    Output = VoidMsg

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({})


ok_branches = Source() * (ProcessorA() * SinkA() | ProcessorB() * SinkB())
