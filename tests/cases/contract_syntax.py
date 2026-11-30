"""All the ways a term can declare its Input / Output contract."""
from collections.abc import Iterator
from typing import TypedDict

import logicsponge.core as ls


class Msg(TypedDict):  # class syntax
    message: str


MsgFunctional = TypedDict("MsgFunctional", {"message": str})  # functional syntax


class Hello(ls.SourceTerm):
    Output = Msg  # plain assignment

    def generate(self) -> Iterator[ls.DataItem]:
        yield ls.DataItem({"message": "Hello"})


class UsesFunctional(ls.FunctionTerm):
    Input = MsgFunctional
    Output = Msg

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return di


class UsesInline(ls.FunctionTerm):
    Input = TypedDict("Input", {"message": str})  # inline functional TypedDict
    Output = Msg

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return di


class UsesNested(ls.FunctionTerm):
    class Input(TypedDict):  # nested class
        message: str

    Output = Msg

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return di


class UsesProperty(ls.FunctionTerm):
    @property
    def Input(self) -> type[Msg]:  # property returning the class
        return Msg

    Output = Msg

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return di


class BaseReader(ls.FunctionTerm):
    Input = Msg
    Output = Msg


class InheritsContract(BaseReader):  # contract inherited from the parent class
    def f(self, di: ls.DataItem) -> ls.DataItem:
        return di


class Untyped(ls.FunctionTerm):  # no contract at all
    def f(self, di: ls.DataItem) -> ls.DataItem:
        return di


# --- accepted -------------------------------------------------------------
ok_functional = Hello() * UsesFunctional()
ok_inline = Hello() * UsesInline()
ok_nested = Hello() * UsesNested()
ok_property = Hello() * UsesProperty()
ok_inherited = Hello() * InheritsContract()

# --- rejected (allow_untyped_streams = false in pyproject.toml) -------------
bad_untyped = Hello() * Untyped()  # E: No Input type found on 'Untyped'
