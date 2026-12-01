# Mypy Plugin for LogicSponge

A mypy plugin that type-checks [logicsponge](https://github.com/innatelogic/logicsponge)
circuits: every term declares the record it reads (`Input`) and the record it produces
(`Output`), and mypy rejects compositions with `*` and `|` whose data does not line up,
before anything runs.

## Quickstart (30 seconds)

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync                                                      # install logicsponge, mypy, pytest
uv run mypy examples/temperature.py --config-file mypy.ini   # type-check the demo circuit: clean
uv run python examples/temperature.py                        # run it
```

To use the plugin on your own code, add these lines to your `mypy.ini` (paths relative to it):

```ini
[mypy]
plugins = mypy_pkg/plugin.py
mypy_path = $MYPY_CONFIG_FILE_DIR/mypy_pkg/stubs
```

and declare the contracts on your terms:

```python
class Reading(TypedDict):
    sensor: str
    celsius: float

class Classify(ls.FunctionTerm):
    Input = Reading                      # what the term reads
    Output = Level                       # what the term produces
```

## What it catches

In [`examples/temperature.py`](examples/temperature.py), the two branches of
`ToFahrenheit() | Classify()` are merged before `Report` reads `fahrenheit` and `level`.
Drop the merge:

```python
circuit = Readings() * (ToFahrenheit() | Classify()) * Report() * ls.Print() * ls.Stop()
```

and mypy reports, without running anything:

```text
examples/temperature.py:82: error: Stream mismatch: Input expects key 'fahrenheit', but Output does not provide it.  [misc]
Found 1 error in 1 file (checked 1 source file)
```

Indeed, after `A | B` logicsponge hands the next term one item `{"ToFahrenheit": {...},
"Classify": {...}}`, so `Report` would fail with `KeyError` at runtime. Other mistakes caught:
a wrong field type, a missing key, two branches writing the same key into a merge, two streams
with the same name, an untyped term.

## Development

```bash
uv run pytest tests/ -v                                      # plugin test suite (same as CI)
uv run mypy tests/cases/merge.py --config-file mypy.ini      # type-check one case file
LOGSPONGE_DEBUG=1 uv run mypy ...                            # plugin debug output
```

## How the plugin works

- **Loading.** `mypy.ini` loads `mypy_pkg/plugin.py` and adds `mypy_pkg/stubs` to `mypy_path`,
  where the carrier type `logsponge_circuit.Circuit[In, Out]` lives. The
  `[tool.logicsponge] allow_untyped_streams` flag is read from `pyproject.toml`.
- **Hooks.** `get_method_hook` intercepts `__mul__` (`*`) and `__or__` (`|`) on every subclass
  of `logicsponge.core.logicsponge.Term`.
- **Signatures.** Every operand gets a signature `In ⇒ Out` (`StreamPlugin.signature`): a
  `Circuit[In, Out]` carries it in its type arguments; a single term builds it from its
  `Input` / `Output` contract and its stream name. The result of `*` and `|` is a new
  `Circuit[In, Out]`, so `reveal_type(circuit)` shows what the circuit reads and produces.
- **Errors.** A violated rule is reported at the composition with a `Stream mismatch` /
  `Unsupported composition` / `Duplicate stream name` message, and the result becomes `Any` so
  one mistake does not cascade.
- **Runtime.** The plugin only affects static checking; circuits run as before.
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
| Library terms: `ls.Print` (forwards its item), `ls.Stop` (sink) | `library_terms.py` | ✅ supported |
| Parallel `A \| B`: fan-out, product consumed by name, `name=`, duplicate names rejected | `parallel_fanout.py` | ✅ supported |
| Branches that are pipelines `Src * (A * SA \| B * SB)` | `parallel_branches.py` | ✅ supported |
| `ls.MergeToSingleStream`: `combine=True` flattens the product, key collisions rejected; without `combine` it forwards the product | `merge.py` | ✅ supported |
| Generic terms `XtoY_Gen[T]`: explicit `XtoY_Gen[int]()` and inferred `XtoY_Gen()` | `generics.py` | ✅ supported |

### Typing rules

A circuit is typed $X : \alpha \Rightarrow M$: it reads items of record type $\alpha$ and
produces the output streams $M$, a map from stream name to record type
$\lbrace n_1 : \tau_1, \dots \rbrace$. Records are TypedDicts, $\mathbf{1}$ is "no input"
(a source) and $\top$ is `Any`. The item that the next term receives is

```math
\mathrm{in}(M) =
\begin{cases}
\tau & \text{if } M = \lbrace n : \tau \rbrace \\
\lbrace n_1 : \tau_1, \dots, n_k : \tau_k \rbrace & \text{if } k > 1 \quad\text{(the product, keyed by stream name)}
\end{cases}
```

These semantics were checked by running circuits with logicsponge 0.0.9: after `A | B` the next
term receives one item `{"A": {...}, "B": {...}}`; branches are synchronised by an inner join on
the source index, so every field of the product is present (items that do not line up are
dropped, which the types do not express).

#### Terms and names (`contract_syntax.py`) ✅

```math
\frac{\mathtt{Input}(T) = \sigma \qquad \mathtt{Output}(T) = \tau}{T() : \sigma \Rightarrow \lbrace n_T : \tau \rbrace}\;(\mathrm{Term})
\qquad\qquad
\frac{T <: \mathtt{SourceTerm} \qquad \mathtt{Output}(T) = \tau}{T() : \mathbf{1} \Rightarrow \lbrace n_T : \tau \rbrace}\;(\mathrm{Src})
```

$n_T$ is the stream name: the literal `name="..."` argument, else the class name (as in
logicsponge). A non-literal `name=` is an error, since the stream name cannot be known.
`Input` / `Output` are looked up through the MRO. A missing contract is an error unless
`allow_untyped_streams = true`, in which case it is $\top$. *Limitations:* a term held in a
variable (`a = A(name="x"); a * b`) is named after its class; a positional name (e.g.
`ls.DataItemFilter(fn)`, whose stream name is `str(fn)`) is not recognised.

#### Structural subtyping (`typeddict_structural.py`) ✅

```math
\frac{\forall k \in \mathrm{dom}(\sigma).\;\; k \in \mathrm{dom}(\tau) \;\wedge\; \tau(k) <: \sigma(k)}{\tau <: \sigma}\;(\mathrm{Sub\text{-}Rec})
\qquad\qquad
\frac{}{\tau <: \top}\;(\mathrm{Sub\text{-}Top})
\qquad\qquad
\frac{\tau <: \sigma_i}{\tau <: \sigma_1 \cup \dots \cup \sigma_n}\;(\mathrm{Sub\text{-}Union})
```

Width and depth subtyping, applied recursively (so it also checks products such as
`{"Double": IntMsg, ...}`). Non-record fields are compared with mypy's `is_subtype` (so
`int <: float`). *Implementation differences:* depth subtyping is covariant, which mypy itself
forbids for mutable TypedDicts (sound as long as a term does not write into the item it
received); `NotRequired` keys are treated as required.

#### Sequential composition (`sequential_basic.py`, `parallel_branches.py`) ✅

```math
\frac{X : \alpha \Rightarrow M \qquad Y : \beta \Rightarrow N \qquad \mathrm{in}(M) <: \beta}{X * Y : \alpha \Rightarrow N}\;(\mathrm{Seq})
\qquad\qquad
\frac{Y : \mathbf{1} \Rightarrow N}{X * Y\ \text{rejected}}\;(\mathrm{Seq\text{-}Src})
```

$Y$ may itself be a composite: `Src * (A * SA | B * SB)` checks the source against the inputs
of `A` and `B`, because a `Circuit` keeps its own $\beta$.

#### Library terms (`library_terms.py`) ✅

```math
\frac{X : \alpha \Rightarrow M}{X * \mathtt{Print}() : \alpha \Rightarrow \lbrace n_{\mathtt{Print}} : \mathrm{in}(M) \rbrace}\;(\mathrm{Print})
\qquad\qquad
\frac{X : \alpha \Rightarrow M}{X * \mathtt{Stop}() : \alpha \Rightarrow \emptyset}\;(\mathrm{Stop})
```

`Print` forwards the item it receives (after `A | B`, the product) as one stream named after
itself. Nothing may follow `Stop`. `MergeToSingleStream` has its own rule below. Other library terms (`Flatten`,
`AddIndex`, `DataItemFilter`, ...) have no rule yet and are rejected as untyped.

#### Parallel composition (`parallel_fanout.py`) ✅

```math
\frac{X : \alpha \Rightarrow M \qquad Y : \beta \Rightarrow N \qquad \mathrm{dom}(M) \cap \mathrm{dom}(N) = \emptyset}{X \mid Y : \alpha \wedge \beta \Rightarrow M \cup N}\;(\mathrm{Par})
```

Both branches receive the same items, so the input is the meet $\alpha \wedge \beta$ (a record
satisfying both; incompatible field types are an error). Output streams are put side by side;
nesting flattens (`(A | B) | C` yields three streams). Two streams with the same name are an
error, as logicsponge raises `ValueError` when building such a circuit. For example
`Source() * (Double() | Negate())` has type
`Circuit[None, {Double: IntMsg, Negate: IntMsg}]`, and the next term must accept
`{"Double": IntMsg, "Negate": IntMsg}`: plugging `Double()` directly is rejected (it would raise
`KeyError` at runtime).

#### Merge (`merge.py`) ✅

```math
\frac{X : \alpha \Rightarrow M \qquad \mathrm{in}(M) = \lbrace n_1 : \tau_1, \dots, n_k : \tau_k \rbrace \qquad \mathrm{dom}(\tau_i) \cap \mathrm{dom}(\tau_j) = \emptyset\ (i \neq j)}{X * \mathtt{MergeToSingleStream}(\mathtt{combine{=}True}) \;:\; \alpha \Rightarrow \lbrace n_{\mathtt{M}} : \tau_1 \oplus \dots \oplus \tau_k \rbrace}\;(\mathrm{Merge})
\qquad\qquad
\frac{X : \alpha \Rightarrow M}{X * \mathtt{MergeToSingleStream}() \;:\; \alpha \Rightarrow \lbrace n_{\mathtt{M}} : \mathrm{in}(M) \rbrace}\;(\mathrm{Merge\text{-}Id})
```

$\oplus$ is record concatenation. At runtime `combine=True` flattens every field of the item
that is itself a record, the right-most branch winning on a key collision: the plugin rejects
overlapping keys instead of modelling the silent overwrite. The rule applies to the *item*, not
to the number of streams, so `(A | B) * Print() * MergeToSingleStream(combine=True)` is typed
like the version without `Print` (checked at runtime). On a single stream (an item without nested
records) `combine=True` forwards the item (`Merge-Id`). `combine=` must be a literal `True` /
`False`; an item mixing records and plain values is rejected.

#### Generic terms (`generics.py`) ✅

```math
\frac{T[X] : \sigma[X] \Rightarrow \lbrace n_T : \tau[X] \rbrace}{T[\rho]() : \sigma[X := \rho] \Rightarrow \lbrace n_T : \tau[X := \rho] \rbrace}\;(\mathrm{Inst})
\qquad
\frac{X : \alpha \Rightarrow M \qquad T[X] : \sigma[X] \Rightarrow N \qquad \theta = \mathrm{unify}(\mathrm{in}(M), \sigma[X]) \qquad \mathrm{in}(M) <: \sigma\theta}{X * T() : \alpha \Rightarrow N\theta}\;(\mathrm{Seq\text{-}Gen})
```

`XtoY_Gen[int]()` substitutes the explicit argument (`Inst`). Without an argument (mypy types
`XtoY_Gen()` as `XtoY_Gen[Never]`), the variable is inferred from the item the term receives:
`unify` walks the required record and binds each variable to the provided field type at its
first occurrence; the binding is then checked like any other field. A variable that nothing
determines (e.g. a generic term with nothing on its left) becomes $\top$. In a parallel
composition, a generic branch is instantiated from the concrete input of the other branch,
since both receive the same items: `CreateIntX() * (XtoY_Gen() | ReadIntX())` binds `T := int`.
*Limitations:* type-variable bounds and constraints are ignored, and a variable is bound to the
first provided type (no join of several occurrences).

### Writing a test case

`tests/test_plugin.py` runs mypy (with `mypy.ini`, hence the plugin) on every `tests/cases/*.py`
and compares the output with markers in the file:

```python
ok = Source() * IntFun()                    # no marker: must type-check
bad = Source() * StrFun()  # E: Key 'msg' type mismatch
reveal_type(c)  # N: Revealed type is "logsponge_circuit.Circuit[
```

- `# E: <text>`: an error containing `<text>` must be reported on this line. Any error without a
  marker fails the test.
- `# N: <text>`: a note containing `<text>` must be reported on this line (useful with
  `reveal_type`).
- `# xfail: <reason>` in the first lines: known limitation. The test is expected to fail
  (`strict=True`), so it turns red as soon as the feature works; then remove the line.

Keep each composition on one line: mypy reports the error on the first line of the expression.

Files in [`examples/`](examples) are typed, runnable circuits. The suite type-checks them (they
must be clean, no markers) and runs them, so the README's demo cannot silently rot. The
untyped `plain_examples/` are kept as plain logicsponge references and are not checked.

## Roadmap

- [x] Sequential and parallel composition with named streams (product semantics)
- [x] `Print`, `Stop`, `MergeToSingleStream`
- [x] Generic terms, explicit and inferred
- [x] Data-driven test suite, typed runnable examples, report (`reports/main.tex`)
- [ ] Rules for the other library terms (`AddIndex`, `Rename`, `KeyFilter`, `DataItemFilter`,
      `Flatten`, `stats.*`) and a typed version of `plain_examples/stats.py`
- [ ] Diagnostics: show the full received item type in a `note:` on mismatches
- [ ] Stream names of terms held in variables
- [ ] Packaging (installable plugin shipping the stub, no `mypy_path` line) and CI (`ruff`,
      report build)
