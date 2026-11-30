"""Merging parallel outputs with `ls.MergeToSingleStream`.

After `A | B` the next term receives {"A": {...}, "B": {...}}.
* `MergeToSingleStream(combine=True)` flattens it into one record: {**A_output, **B_output}.
  A key present in two branches would be silently overwritten at runtime, so it is rejected.
* `MergeToSingleStream()` (combine=False) forwards the product unchanged.
* On a single stream, both forms forward the item unchanged.
"""
from collections.abc import Iterator
from typing import TypedDict, reveal_type

import logicsponge.core as ls


class InputMsg(TypedDict):
    value: int


class OutA(TypedDict):
    a_val: str


class OutB(TypedDict):
    b_val: float


class Both(TypedDict):  # OutA (+) OutB
    a_val: str
    b_val: float


class Pair(TypedDict):  # the product produced by ProcessorA() | ProcessorB()
    ProcessorA: OutA
    ProcessorB: OutB


class NeedsC(TypedDict):
    a_val: str
    c_val: int


class Source(ls.SourceTerm):
    Output = InputMsg

    def generate(self) -> Iterator[ls.DataItem]:
        yield ls.DataItem({"value": 1})


class ProcessorA(ls.FunctionTerm):
    Input = InputMsg
    Output = OutA

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"a_val": str(di["value"])})


class OtherA(ls.FunctionTerm):  # also produces a_val
    Input = InputMsg
    Output = OutA

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"a_val": "other"})


class ProcessorB(ls.FunctionTerm):
    Input = InputMsg
    Output = OutB

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"b_val": di["value"] * 1.5})


class Collect(ls.FunctionTerm):
    Input = Both
    Output = InputMsg

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"value": len(di["a_val"]) + int(di["b_val"])})


class CollectPair(ls.FunctionTerm):
    Input = Pair
    Output = InputMsg

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"value": len(di["ProcessorA"]["a_val"])})


class ReadA(ls.FunctionTerm):
    Input = OutA
    Output = OutA

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return di


class ReadC(ls.FunctionTerm):
    Input = NeedsC
    Output = NeedsC

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return di


# --- accepted -------------------------------------------------------------
ok_merge = Source() * (ProcessorA() | ProcessorB()) * ls.MergeToSingleStream(combine=True) * Collect()
ok_no_combine = Source() * (ProcessorA() | ProcessorB()) * ls.MergeToSingleStream() * CollectPair()
ok_single = Source() * ProcessorA() * ls.MergeToSingleStream(combine=True) * ReadA()
ok_after_print = Source() * (ProcessorA() | ProcessorB()) * ls.Print() * ls.MergeToSingleStream(combine=True) * Collect()
merged = Source() * (ProcessorA() | ProcessorB()) * ls.MergeToSingleStream(combine=True)
reveal_type(merged)  # N: Revealed type is "logsponge_circuit.Circuit[None, TypedDict({'MergeToSingleStream': TypedDict({'a_val': builtins.str, 'b_val': builtins.float})})]"

# --- rejected -------------------------------------------------------------
bad_missing = Source() * (ProcessorA() | ProcessorB()) * ls.MergeToSingleStream(combine=True) * ReadC()  # E: Input expects key 'c_val'
bad_collision = Source() * (ProcessorA() | OtherA()) * ls.MergeToSingleStream(combine=True)  # E: would overwrite key 'a_val'
bad_not_combined = Source() * (ProcessorA() | ProcessorB()) * ls.MergeToSingleStream() * Collect()  # E: Input expects key 'a_val'
flag = True
bad_dynamic = Source() * (ProcessorA() | ProcessorB()) * ls.MergeToSingleStream(combine=flag)  # E: 'combine=' must be a literal True or False
