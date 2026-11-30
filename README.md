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

## Features and tests

Each file in [`tests/cases/`](tests/cases) documents one feature: an `# --- accepted ---` part
that must type-check cleanly and a `# --- rejected ---` part where each line carries the error
mypy must report. Read a case file to see what the plugin allows and refuses.

| Feature | Case file | Status |
|---|---|---|
| Sequential composition `A * B` (Output of A must satisfy Input of B) | `sequential_basic.py` | ✅ supported |
| Structural TypedDict matching (extra keys OK, missing key / wrong type rejected, `Any`) | `typeddict_structural.py` | ✅ supported |
| Contract syntax: class, functional, inline, nested class, `@property`, inherited; untyped terms rejected | `contract_syntax.py` | ✅ supported |
| Library terms: `ls.Print` (identity), `ls.Stop` (sink) | `library_terms.py` | ✅ supported |
| Fan-out `Src * (A \| B)`, then `* C` on the union | `parallel_fanout.py` | ✅ supported |
| Branches that are pipelines `Src * (A * SA \| B * SB)` | `parallel_branches.py` | ❌ xfail: `A * B` is typed as `B`, the composite loses its Input |
| `ls.MergeToSingleStream` after a fan-out | `merge.py` | ❌ xfail: no Input/Output behaviour for library merge terms |
| Generic terms `XtoY_Gen[T]` | `generics.py` | ❌ xfail: type variables not resolved |

### Writing a test case

`tests/test_plugin.py` runs mypy (with `mypy.ini`, hence the plugin) on every `tests/cases/*.py`
and compares the output with markers in the file:

```python
ok = Source() * IntFun()                    # no marker: must type-check
bad = Source() * StrFun()  # E: Key 'msg' type mismatch
bad = Src() * (A() | B())  # E: type mismatch  # N: Right operand is of type "A | B"
```

- `# E: <text>`: an error containing `<text>` must be reported on this line. Any error without a
  marker fails the test.
- `# N: <text>`: a note containing `<text>` must be reported on this line (useful with
  `reveal_type`).
- `# xfail: <reason>` in the first lines: known limitation. The test is expected to fail
  (`strict=True`), so it turns red as soon as the feature works; then remove the line.

Keep each composition on one line: mypy reports the error on the first line of the expression.

The older `tests/hw*.py` files are exploratory scripts and are not run by the test suite.
