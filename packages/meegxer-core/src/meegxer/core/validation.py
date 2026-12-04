"""The validation report's records (M12.2, ``docs/VALIDATION.md``).

A test that compares a built-in with its reference implementation (MNE, SciPy,
EEGLAB, ...) does it through a :class:`Recorder`: the comparison is asserted as
before, and, when ``MEEGXER_VALIDATION_OUT`` names a file, also written to it
as one JSON line (the node, the reference, the data, the measured error and
the tolerance). ``tools/validation_report.py`` renders those lines as the
report, so the report and the tests are the same comparisons.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
import numpy.typing as npt

ENV = "MEEGXER_VALIDATION_OUT"


@dataclass(frozen=True)
class Record:
    """One comparison: ``measure`` was ``value``, against a ``limit``."""

    node: str  # e.g. "meegxer.nodes.iir_filter"
    reference: str  # e.g. "scipy.signal.sosfilt"
    data: str  # what was compared on, e.g. "noise + sines, 4 ch, 250 Hz, 8 s"
    measure: str  # e.g. "max |MeegXer - reference|"
    value: float
    limit: str  # the tolerance, as text: "rtol=1e-12, atol=1e-18"
    passed: bool
    test: str  # the test's id (pytest node id)
    scale: float | None = None  # max |reference|, for an error relative to it


class Recorder:
    """Assert a comparison and, when asked to, record it (one per test)."""

    def __init__(self, test: str, out: str | os.PathLike[str] | None = None) -> None:
        self.test = test
        target = out if out is not None else os.environ.get(ENV)
        self.out = Path(target) if target else None
        self.records: list[Record] = []

    def _write(self, record: Record) -> None:
        self.records.append(record)
        if self.out is not None:
            with self.out.open("a", encoding="utf-8") as f:
                f.write(json.dumps(asdict(record)) + "\n")

    def compare(
        self,
        actual: npt.ArrayLike,
        expected: npt.ArrayLike,
        *,
        node: str,
        reference: str,
        data: str,
        rtol: float = 1e-7,
        atol: float = 0.0,
    ) -> None:
        """``np.testing.assert_allclose(actual, expected, rtol, atol)``,
        recording the largest absolute error and the reference's largest
        magnitude (the report shows their ratio too, a scale-free number)."""
        a = np.asarray(actual, dtype=float)
        e = np.asarray(expected, dtype=float)
        assert a.shape == e.shape, (a.shape, e.shape)
        err = float(np.max(np.abs(a - e))) if a.size else 0.0
        scale = float(np.max(np.abs(e))) if e.size else 0.0
        passed = bool(np.allclose(a, e, rtol=rtol, atol=atol))
        self._write(Record(node, reference, data, "max |MeegXer - reference|",
                           err, f"rtol={rtol:g}, atol={atol:g}", passed,
                           self.test, scale))  # fmt: skip
        np.testing.assert_allclose(a, e, rtol=rtol, atol=atol)

    def bound(
        self,
        value: float,
        limit: float,
        *,
        node: str,
        reference: str,
        data: str,
        measure: str,
        kind: Literal["max", "min"] = "max",
    ) -> None:
        """Assert ``value <= limit`` (``kind="max"``) or ``value >= limit``
        (``"min"``), e.g. a correlation with the reference, and record it."""
        passed = value <= limit if kind == "max" else value >= limit
        sign = "≤" if kind == "max" else "≥"
        self._write(Record(node, reference, data, measure, float(value),
                           f"{sign} {limit:g}", bool(passed), self.test))  # fmt: skip
        assert passed, f"{measure} = {value:g}, needs {sign} {limit:g} ({reference})"


def record_skip(test: str, reason: str) -> None:
    """Note a comparison that did not run here (e.g. it needs a container
    image), so the report lists it rather than leaving it out."""
    target = os.environ.get(ENV)
    if target:
        with Path(target).open("a", encoding="utf-8") as f:
            f.write(json.dumps({"test": test, "skipped": reason}) + "\n")


def read_records(path: str | os.PathLike[str]) -> list[dict[str, Any]]:
    """The records a test run wrote, in order (comparisons, and skipped
    tests as ``{"test", "skipped"}``)."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]
