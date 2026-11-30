"""Data-driven tests for the logicsponge mypy plugin.

Every file in ``tests/cases/`` is type-checked with mypy (using ``mypy.ini``, which loads
the plugin) and the output is compared with markers written in the file itself:

* ``# E: <text>``  - mypy must report an *error* on this line whose message contains <text>.
* ``# N: <text>``  - mypy must report a *note* on this line whose message contains <text>.

A line may carry several markers (``# E: foo  # E: bar``). Any error that is not announced by
an ``# E:`` marker makes the test fail, so a case file without markers must type-check cleanly.
Notes are only checked when announced (mypy adds extra notes to some errors).

A line ``# xfail: <reason>`` near the top of a case file marks it as a known limitation:
the test is expected to fail (``strict=True``), so it turns red as soon as the feature starts
working and the marker should be removed.

Files in ``examples/`` are type-checked the same way (no markers: they must be clean) and run.
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import pytest
from mypy import api

ROOT = Path(__file__).resolve().parent.parent
CASES_DIR = ROOT / "tests" / "cases"
EXAMPLES_DIR = ROOT / "examples"
CONFIG = ROOT / "mypy.ini"

MARKER_RE = re.compile(r"#\s*([EN]):\s*(.*?)\s*(?=#\s*[EN]:|$)")
XFAIL_RE = re.compile(r"^#\s*xfail:\s*(.*)$")
OUTPUT_RE = re.compile(r"^(?P<file>.+?):(?P<line>\d+):\s+(?P<kind>error|note):\s+(?P<msg>.*)$")

Expectations = dict[str, dict[int, list[str]]]


def parse_markers(path: Path) -> Expectations:
    """Return {"E": {line: [texts]}, "N": {line: [texts]}} from inline markers."""
    expected: Expectations = {"E": defaultdict(list), "N": defaultdict(list)}
    for lineno, line in enumerate(path.read_text().splitlines(), start=1):
        for kind, text in MARKER_RE.findall(line):
            expected[kind][lineno].append(text)
    return expected


def xfail_reason(path: Path) -> str | None:
    for line in path.read_text().splitlines()[:10]:
        match = XFAIL_RE.match(line.strip())
        if match:
            return match.group(1)
    return None


def run_mypy(path: Path) -> Expectations:
    """Type-check one file and return {"E": {line: [msgs]}, "N": {line: [msgs]}}."""
    stdout, stderr, _status = api.run(
        [str(path), "--config-file", str(CONFIG), "--hide-error-codes", "--no-incremental"]
    )
    actual: Expectations = {"E": defaultdict(list), "N": defaultdict(list)}
    for line in stdout.splitlines():
        match = OUTPUT_RE.match(line)
        if match and Path(match["file"]).name == path.name:
            kind = "E" if match["kind"] == "error" else "N"
            actual[kind][int(match["line"])].append(match["msg"])
    if stderr.strip():
        actual["E"][0].append(f"mypy crashed: {stderr.strip()}")
    return actual


def case_params() -> list[pytest.ParameterSet]:
    params = []
    for path in sorted(CASES_DIR.glob("*.py")):
        reason = xfail_reason(path)
        marks = [pytest.mark.xfail(strict=True, reason=reason)] if reason else []
        params.append(pytest.param(path, id=path.stem, marks=marks))
    return params


@pytest.mark.parametrize("path", case_params())
def test_case(path: Path) -> None:
    expected = parse_markers(path)
    actual = run_mypy(path)
    problems: list[str] = []

    # Every announced error / note must be reported.
    for kind, label in (("E", "error"), ("N", "note")):
        for lineno, texts in expected[kind].items():
            for text in texts:
                if not any(text in msg for msg in actual[kind].get(lineno, [])):
                    got = actual[kind].get(lineno) or "nothing"
                    problems.append(f"line {lineno}: expected {label} containing {text!r}, got {got}")

    # No error may be reported without a marker.
    for lineno, msgs in actual["E"].items():
        for msg in msgs:
            if not any(text in msg for text in expected["E"].get(lineno, [])):
                problems.append(f"line {lineno}: unexpected error: {msg}")

    if problems:
        pytest.fail(f"{path.name}:\n  " + "\n  ".join(problems), pytrace=False)


@pytest.mark.parametrize("path", sorted(EXAMPLES_DIR.glob("*.py")), ids=lambda p: p.stem)
def test_example_typechecks(path: Path) -> None:
    """Examples carry no markers: they must type-check cleanly."""
    test_case(path)


@pytest.mark.parametrize("path", sorted(EXAMPLES_DIR.glob("*.py")), ids=lambda p: p.stem)
def test_example_runs(path: Path) -> None:
    """Examples must also run: the plugin's types are only useful if they match the runtime."""
    result = subprocess.run(
        [sys.executable, str(path)], cwd=ROOT, capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr[-2000:]
