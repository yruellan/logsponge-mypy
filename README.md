# Mypy Plugin for LogicSponge

This project is a mypy plugin for the python library [logicsponge](https://github.com/innatelogic/logicsponge).

## Usage

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync                                                  # install deps (logicsponge, mypy, pytest)
uv run pytest tests/ -v                                  # run the plugin test suite (same as CI)
uv run mypy tests/hw2.py --config-file mypy.ini          # type-check one file with the plugin
uv run python plain_examples/hello_world.py              # run a logicsponge circuit at runtime
```

Stream terms declare their data contracts as class attributes:

```python
class IntMsg(TypedDict):
    msg: int

class To_str(ls.FunctionTerm):
    Input = IntMsg
    Output = StrMsg
```

## What works (status as of 2026-11-30)

- **Plugin loading and configuration.** mypy loads `StreamPlugin` via `mypy.ini`; the
  `[tool.logicsponge] allow_untyped_streams` flag is read from `pyproject.toml`.
- **Reading `Input` / `Output` contracts.** `_get_type_attribute` resolves them through the MRO
  when they are a nested class, a plain assignment (`Output = HelloMsg`), a functional
  `TypedDict('X', {...})`, or a `@property` returning `type[...]`.
- **Pairwise compatibility check.** Given a left `Output` and a right `Input`, the plugin
  accepts exact matches, `Any`, nominal subtypes, and TypedDicts that structurally provide every
  required key with a compatible type. It reports `Stream mismatch` errors for a missing key or
  a wrong key type.
- **Library behaviours.** `ls.Print` is treated as identity (passes its input type through) and
  `ls.Stop` as a sink (accepts anything).
- **Parallel operator `|`.** Typed as a union of both branches; a following `*` is checked
  against every member of the union.
- **Runtime.** The logicsponge circuits in `plain_examples/` and `tests/` run normally; the
  plugin only affects static checking.
- **CI.** `.github/workflows/test.yml` installs with `uv sync --frozen` and runs pytest.

### Not working yet

- The `*` hook only fires when the left operand is a *library* class: mypy names the hook after
  the receiver's class (e.g. `hw2.Source.__mul__`), which the `startswith("logicsponge.")`
  filter rejects. So `Source() * To_str()` is never checked, and the next `*` fails on
  `SequentialTerm` ("No Output type found on LHS"). Tests: 1/3 pass (`hw1`); `hw2`, `hw4` fail.
- The test harness expects the error on the `# E:` line itself, but the markers are placed on
  the line above the code.
- `A * B` is typed as `B`, so a composite loses its `Input` (affects branches as in `hw5`).
- `MergeToSingleStream` and other library terms have no `Input`/`Output` behaviour (`hw6`, `hw3`).
- Generic terms (`XtoY_Gen[T]`, `hw4`) are not resolved.
