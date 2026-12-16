"""Render the validation report (M12.2) from the comparisons the tests recorded.

Each test that compares a built-in strip with its reference implementation
(MNE, SciPy, EEGLAB, ...) records the comparison when ``MEEGXER_VALIDATION_OUT``
names a file (``meegxer.core.validation``, the root ``conftest.py``)::

    MEEGXER_VALIDATION_OUT=v.jsonl uv run pytest -m validation \
        --ignore=packages/meegxer-gui
    uv run python tools/validation_report.py v.jsonl -o docs/VALIDATION.md

Several record files (e.g. the plugins job's, run with the container images)
are merged. The report lists every comparison with its measured error and its
tolerance, the built-in strips no comparison covers yet, the comparisons that
did not run (skipped, with the reason), and the library versions.
"""

from __future__ import annotations

import argparse
import os
import platform
import sys
from collections import defaultdict
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, entry_points, version
from pathlib import Path
from typing import Any

from meegxer.core.validation import read_records

# The libraries a reference or a strip's math comes from, in the report's order.
LIBRARIES = ("meegxer-core", "meegxer-nodes", "numpy", "scipy", "mne",
             "mne-connectivity", "mne-icalabel", "python-picard", "scikit-learn",
             "antropy", "specparam")  # fmt: skip

DATA = Path(__file__).resolve().parents[1] / "tests" / "data"

# Built-ins with no numerical method of their own to compare.
NO_METHOD = {
    "meegxer.nodes.keyboard": "an action sink (keypresses), no signal math",
    "meegxer.nodes.pick_channels": "selects channels, no signal math",
}

# Built-ins outside ``meegxer.nodes`` whose output is a computed result.
CORE_METHODS = ("meegxer.core.erp_probe",)


def built_ins() -> list[str]:
    """The built-in strips the report should cover, in name order."""
    names = {e.name for e in entry_points(group="meegxer.nodes")}
    nodes = {n for n in names if n.startswith("meegxer.nodes.")}
    return sorted(nodes | (set(CORE_METHODS) & names))


def strip_of(node: str) -> str:
    """``"meegxer.nodes.ica (ICLabel)"`` -> ``"meegxer.nodes.ica"``."""
    return node.split(" ", 1)[0]


def lib_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "not installed"


def fmt(x: float | None) -> str:
    if x is None:
        return ""
    return "0" if x == 0 else f"{x:.2g}"


def cell(text: str) -> str:
    return text.replace("|", "\\|")


def render(records: list[dict[str, Any]], commit: str = "") -> str:
    comparisons = [r for r in records if "skipped" not in r]
    skipped = {r["test"]: r["skipped"] for r in records if "skipped" in r}
    skipped = {t: why for t, why in skipped.items()
               if not any(c["test"] == t for c in comparisons)}  # fmt: skip
    by_strip: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in comparisons:
        by_strip[strip_of(r["node"])].append(r)
    failed = [r for r in comparisons if not r["passed"]]
    expected = built_ins()
    missing = [n for n in expected if n not in by_strip and n not in NO_METHOD]
    covered = [n for n in expected if n in by_strip]
    when = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")

    out = ["# Validation report", ""]
    out += [
        "Each built-in strip compared with a reference implementation of its",
        "published method, with the tolerance the comparison must meet (M12.2,",
        "`docs/dev/ROADMAP.md`). The rows are the test suite's own comparisons,",
        "recorded as they run (`meegxer.core.validation`) and rendered by",
        "`tools/validation_report.py`; CI renders it on every run (the",
        "*Validation report* job's summary and artifact).",
        "",
        "*Value* is what the *Measure* column says: mostly the largest absolute",
        "difference from the reference, in the output's unit (V, V²/Hz, ...),",
        "which *Relative* divides by the reference's largest magnitude; or a",
        "bound (a correlation, an error ratio) against its limit. *Tolerance* is",
        "what the test asserts (`numpy.testing.assert_allclose`'s rtol and atol,",
        "or the bound).",
        "",
        "## Summary",
        "",
        f"- {len(comparisons)} comparisons, "
        + ("all within tolerance" if not failed else f"**{len(failed)} failed**")
        + f"; {len(covered)} of {len(expected) - len(NO_METHOD)} built-in strips "
        "with a numerical method covered.",
    ]
    if missing:
        out.append(f"- Not compared yet: {', '.join(f'`{n}`' for n in missing)}.")
    if skipped:
        out.append(f"- {len(skipped)} comparison(s) did not run here (below).")
    out += ["", "## Comparisons", ""]
    for strip in sorted(by_strip):
        out += [f"### `{strip}`", "",
                "| Part | Reference | Data | Measure | Value | Relative "
                "| Tolerance | Result |",
                "|---|---|---|---|---|---|---|---|"]  # fmt: skip
        for r in by_strip[strip]:
            part = r["node"][len(strip) :].strip(" ()") or "output"
            scale = r.get("scale")
            rel = r["value"] / scale if scale else None
            out.append("| " + " | ".join([
                cell(part), cell(r["reference"]), cell(r["data"]),
                cell(r["measure"]), fmt(r["value"]), fmt(rel), cell(r["limit"]),
                "pass" if r["passed"] else "**FAIL**",
            ]) + " |")  # fmt: skip
        out.append("")
    if missing or NO_METHOD:
        out += ["## Built-in strips without a comparison", ""]
        out += [f"- `{n}`: no reference comparison yet." for n in missing]
        out += [f"- `{n}`: {why}." for n, why in sorted(NO_METHOD.items())]
        out.append("")
    if skipped:
        out += ["## Not run here", ""]
        out += [f"- `{t}`: {why}" for t, why in sorted(skipped.items())]
        out.append("")
    out += ["## Environment", "",
            f"- Rendered {when}" + (f" from commit `{commit}`" if commit else "")
            + f"; Python {platform.python_version()} on {platform.system()} "
            f"{platform.machine()}.",
            "- " + ", ".join(f"{n} {lib_version(n)}" for n in LIBRARIES) + ".",
            ""]  # fmt: skip
    stored = stored_references()
    if stored:
        out += ["## Stored references", "",
                "Results of EEGLAB and GNU Octave, made once by "
                "`tools/make_m*_references.py` and kept in `tests/data/` "
                "(normal CI needs no Octave):", ""]  # fmt: skip
        for name, notes in stored.items():
            out.append(f"- `{name}`" + (": " + "; ".join(notes) if notes else ""))
        out.append("")
    return "\n".join(out)


def stored_references() -> dict[str, list[str]]:
    """Each stored reference file and the provenance it carries (its text
    fields: commits, settings), from ``tests/data/*_ref_*.npz``."""
    import numpy as np

    found: dict[str, list[str]] = {}
    for path in sorted(DATA.glob("*_ref_*.npz")):
        with np.load(path) as f:
            found[path.name] = [f"{k}: {f[k]}" for k in f.files
                                if f[k].dtype.kind in "US"
                                and f[k].ndim == 0]  # fmt: skip
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("records", nargs="+", type=Path,
                        help="JSON-lines files the tests wrote")  # fmt: skip
    parser.add_argument("-o", "--output", type=Path, help="write here (else stdout)")
    parser.add_argument("--commit", default=os.environ.get("GITHUB_SHA", "")[:12],
                        help="the commit, for the report (CI: GITHUB_SHA)")  # fmt: skip
    args = parser.parse_args(argv)
    records = [r for path in args.records if path.exists() for r in read_records(path)]
    if not records:
        print("no records: run the tests with MEEGXER_VALIDATION_OUT set",
              file=sys.stderr)  # fmt: skip
        return 1
    text = render(records, args.commit)
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
