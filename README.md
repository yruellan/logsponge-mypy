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
| Fan-out `Src * (A \| B)` | `parallel_fanout.py` | ✅ supported (but `(A \| B) * C` is accepted unsoundly, see rules) |
| Branches that are pipelines `Src * (A * SA \| B * SB)` | `parallel_branches.py` | ❌ xfail: `A * B` is typed as `B`, the composite loses its Input |
| `ls.MergeToSingleStream` after a fan-out | `merge.py` | ❌ xfail: no Input/Output behaviour for library merge terms |
| Generic terms `XtoY_Gen[T]` | `generics.py` | ❌ xfail: type variables not resolved |

### Typing rules

A judgement $A : \sigma \to \tau$ means that term `A` reads items of record type $\sigma$ and
emits items of record type $\tau$. Records are TypedDicts $\lbrace k_1 : \tau_1, \dots \rbrace$,
$\mathbf{1}$ is "no input" (a source), $\mathbf{0}$ is "no output" (a sink) and $\top$ is `Any`.
Each rule names the case file that exercises it.

#### Contract declaration (`contract_syntax.py`) ✅

```math
\frac{\mathtt{Input}(T) = \sigma \qquad \mathtt{Output}(T) = \tau}{T() : \sigma \to \tau}\;(\mathrm{Decl})
\qquad\qquad
\frac{T <: \mathtt{SourceTerm} \qquad \mathtt{Output}(T) = \tau}{T() : \mathbf{1} \to \tau}\;(\mathrm{Src})
```

*Implementation.* `Input` / `Output` are looked up through the MRO (`_get_type_attribute`), so
they can be inherited. A missing contract is an error ("No Input/Output type found"), unless
`allow_untyped_streams = true`, in which case the check is skipped (the term behaves as
$\top \to \top$). A source on the right of `*` is rejected only because it has no `Input`;
`Behavior.SOURCE` is never registered.

#### Structural subtyping (`typeddict_structural.py`) ✅

```math
\frac{\forall k \in \mathrm{dom}(\sigma).\;\; k \in \mathrm{dom}(\tau) \;\wedge\; \tau(k) <: \sigma(k)}{\tau <: \sigma}\;(\mathrm{Sub\text{-}Rec})
\qquad\qquad
\frac{}{\tau <: \top}\;(\mathrm{Sub\text{-}Top})
```

Width subtyping (the producer may have extra keys) and depth subtyping (field types are compared
with mypy's `is_subtype`, so `int <: float` and `x: Any` accepts anything).

*Implementation differences.* (1) A nominal check (`Output` inherits from `Input`) is tried
first. (2) Depth subtyping is covariant, which mypy itself forbids for mutable TypedDicts; this is
sound only as long as a term does not write into the item it received. (3) `NotRequired` keys
are treated as required.

#### Sequential composition (`sequential_basic.py`) ✅

```math
\frac{A : \alpha \to \tau \qquad B : \sigma \to \beta \qquad \tau <: \sigma}{A * B : \alpha \to \beta}\;(\mathrm{Seq})
```

*Implementation difference.* The result of `A * B` is typed as `B` itself, i.e.
$\sigma \to \beta$ instead of $\alpha \to \beta$. This is harmless for left-nested chains
`((A * B) * C)`, where only the output is read next, but it loses $\alpha$ when a composite is
on the right of `*` (see *Composite branches* below).

#### Library terms (`library_terms.py`) ✅

```math
\frac{A : \alpha \to \tau}{A * \mathtt{Print}() : \alpha \to \tau}\;(\mathrm{Print})
\qquad\qquad
\frac{A : \alpha \to \tau}{A * \mathtt{Stop}() : \alpha \to \mathbf{0}}\;(\mathrm{Stop})
```

*Implementation.* Looked up by the right-hand class name in `LIBRARY_BEHAVIORS`
(`IDENTITY`, `SINK`). Other library terms (`Flatten`, `AddIndex`, `DataItemFilter`,
`MergeToSingleStream`, ...) have no rule yet and fail with "No Input type found".

#### Parallel composition and fan-out (`parallel_fanout.py`) ⚠️ partly

At runtime (checked by running a circuit), `A | B` broadcasts its input to both terms, and the
next term receives **one item holding both outputs, keyed by term name**:
`{"A": {...}, "B": {...}}`. The ideal rule is therefore a product, with $n_A$ the name of `A`
and $\alpha \wedge \alpha'$ the record that satisfies both inputs:

```math
\frac{A : \alpha \to \tau_A \qquad B : \alpha' \to \tau_B}{A \mid B \;:\; \alpha \wedge \alpha' \to \lbrace n_A : \tau_A,\; n_B : \tau_B \rbrace}\;(\mathrm{Par})
```

Fan-out is `Seq` followed by `Par`:

```math
\frac{S : \mathbf{1} \to \tau \qquad A : \alpha \to \tau_A \qquad B : \alpha' \to \tau_B \qquad \tau <: \alpha \qquad \tau <: \alpha'}{S * (A \mid B) \;:\; \mathbf{1} \to \lbrace n_A : \tau_A,\; n_B : \tau_B \rbrace}\;(\mathrm{Fan\text{-}out})
```

*Implementation.* `A | B` is typed as the union `A | B` of the two term types, and `*` checks
every pair of the Cartesian product. For `S * (A | B)` this checks $\tau <: \alpha$ and
$\tau <: \alpha'$, which matches the rule. For `(A | B) * C` it checks $\tau_A <: \sigma_C$ and
$\tau_B <: \sigma_C$ separately, i.e. a *sum* $\tau_A + \tau_B$ (also the rule written in the
report). That is **unsound**: `C` actually receives the product above, so
`Source() * (Double() | Negate()) * Double()` type-checks but raises `KeyError` at runtime.

#### Planned

**Merge (`merge.py`, option C).** With `combine=True`, `MergeToSingleStream` flattens the
product into one record ($\oplus$ = record concatenation; on a key collision the last branch wins,
so the plugin could reject overlapping keys). Without `combine` it is the identity on the product.

```math
\frac{P : \alpha \to \lbrace n_1 : \tau_1, \dots, n_k : \tau_k \rbrace}{P * \mathtt{MergeToSingleStream}(\mathtt{combine{=}True}) \;:\; \alpha \to \tau_1 \oplus \dots \oplus \tau_k}\;(\mathrm{Merge})
```

**Composite branches (`parallel_branches.py`, option B).** No new rule is needed: once `Seq`
returns $\alpha \to \beta$ (for instance as a synthetic `Pipe[α, β]` type) instead of `B`,
`Par` applies to `(A * SA) | (B * SB)` directly.

**Generics (`generics.py`).** Explicit instantiation substitutes the type variable. Without an
explicit argument, $\rho$ would be inferred from the left operand by solving
$\tau_A <: \sigma[X]$.

```math
\frac{T[X] : \sigma[X] \to \tau[X]}{T[\rho]() : \sigma[X := \rho] \to \tau[X := \rho]}\;(\mathrm{Inst})
```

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
