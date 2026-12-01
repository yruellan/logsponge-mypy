"""Carrier type used by the logicsponge mypy plugin (type-checking only, never imported).

``Circuit[In, Out]`` is the static type the plugin gives to every composite term:
  * ``In``  - record type (TypedDict) the circuit reads, ``None`` for a source, ``Any`` if unknown;
  * ``Out`` - TypedDict mapping each output stream name to the record type it carries.
It subclasses ``SequentialTerm`` so that ``*`` and ``|`` on a circuit still reach the plugin.
"""
from typing import Generic, TypeVar

from logicsponge.core.logicsponge import SequentialTerm

In = TypeVar("In")
Out = TypeVar("Out")

class Circuit(SequentialTerm, Generic[In, Out]): ...
