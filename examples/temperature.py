"""Typed, runnable demo: every composition below is checked by the logicsponge mypy plugin.

    uv run mypy examples/temperature.py --config-file mypy.ini   # type-check (clean)
    uv run python examples/temperature.py                        # run

Circuit:
    Readings ─┬─ ToFahrenheit ─┐
              └─ Classify ─────┴─ MergeToSingleStream(combine=True) ─ Report ─ Print ─ Stop

Try breaking it and re-running mypy, for instance:
  * drop `ls.MergeToSingleStream(combine=True)`  -> Report would receive
    {"ToFahrenheit": {...}, "Classify": {...}}: "Input expects key 'fahrenheit'";
  * make Classify output `fahrenheit` too       -> "would overwrite key 'fahrenheit'";
  * make Classify read `celsius: str`           -> "branches require incompatible types for key 'celsius'".
"""

from collections.abc import Iterator
from typing import TypedDict

import logicsponge.core as ls


class Reading(TypedDict):
    sensor: str
    celsius: float


class Fahrenheit(TypedDict):
    fahrenheit: float


class Level(TypedDict):
    level: str


class Summary(TypedDict):  # Fahrenheit (+) Level, produced by the merge
    fahrenheit: float
    level: str


class Line(TypedDict):
    line: str


class Readings(ls.SourceTerm):
    Output = Reading

    def generate(self) -> Iterator[ls.DataItem]:
        for sensor, celsius in [("kitchen", 21.5), ("oven", 180.0), ("freezer", -18.0)]:
            yield ls.DataItem({"sensor": sensor, "celsius": celsius})


class ToFahrenheit(ls.FunctionTerm):
    class Input(TypedDict):  # only needs the temperature
        celsius: float

    Output = Fahrenheit

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"fahrenheit": di["celsius"] * 9 / 5 + 32})


class Classify(ls.FunctionTerm):
    Input = Reading
    Output = Level

    def f(self, di: ls.DataItem) -> ls.DataItem:
        celsius = di["celsius"]
        level = "cold" if celsius < 0 else "hot" if celsius > 60 else "mild"
        return ls.DataItem({"level": level})


class Report(ls.FunctionTerm):
    Input = Summary
    Output = Line

    def f(self, di: ls.DataItem) -> ls.DataItem:
        return ls.DataItem({"line": f"{di['fahrenheit']:.1f} °F ({di['level']})"})


circuit = (
    Readings() * (ToFahrenheit() | Classify()) * ls.MergeToSingleStream(combine=True) * Report() * ls.Print() * ls.Stop()
)


def main() -> None:
    circuit.start()
    circuit.join()


if __name__ == "__main__":
    main()
