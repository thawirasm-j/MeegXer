"""The validation report's records and its rendering (M12.2)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import numpy as np
import pytest

from meegxer.core.validation import ENV, Recorder, read_records, record_skip

ROOT = Path(__file__).resolve().parents[1]


def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "validation_report", ROOT / "tools" / "validation_report.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_a_comparison_is_asserted_and_recorded(tmp_path: Path) -> None:
    out = tmp_path / "v.jsonl"
    rec = Recorder("t::a", out)
    ref = np.array([1.0, -2.0, 4.0])
    rec.compare(ref + 1e-9, ref, node="n", reference="r", data="d", rtol=1e-6)
    with pytest.raises(AssertionError):
        rec.compare(ref + 1.0, ref, node="n", reference="r", data="d", rtol=1e-6)
    [ok, bad] = read_records(out)
    assert ok["passed"] and not bad["passed"]  # a failure is recorded too
    assert ok["value"] == pytest.approx(1e-9) and ok["scale"] == 4.0
    assert ok["limit"] == "rtol=1e-06, atol=0" and ok["test"] == "t::a"
    with pytest.raises(AssertionError):
        rec.compare(ref[:2], ref, node="n", reference="r", data="d")  # shapes


def test_a_bound_and_nothing_written_without_a_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(ENV, raising=False)
    rec = Recorder("t::b")
    rec.bound(0.98, 0.95, kind="min", node="n", reference="r", data="d",
              measure="least |r|")  # fmt: skip
    with pytest.raises(AssertionError, match=r"needs ≤ 0\.01"):
        rec.bound(0.5, 0.01, node="n", reference="r", data="d", measure="error")
    assert [r.passed for r in rec.records] == [True, False]
    assert rec.out is None and not list(tmp_path.iterdir())


def test_the_report_lists_comparisons_gaps_failures_and_skips(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "v.jsonl"
    monkeypatch.setenv(ENV, str(out))
    rec = Recorder("t::psd")
    rec.compare([1.0, 2.0], [1.0, 2.0], node="meegxer.nodes.psd",
                reference="scipy | welch", data="noise")  # fmt: skip
    rec.bound(0.99, 0.9, kind="min", node="meegxer.nodes.ica (picard)",
              reference="EEGLAB runica", data="m6", measure="least |r|")  # fmt: skip
    with pytest.raises(AssertionError):
        rec.compare([1.0], [2.0], node="meegxer.nodes.csd", reference="MNE",
                    data="field")  # fmt: skip
    record_skip("t::asr", "needs the image")
    text = tool().render(read_records(out), commit="abc123")
    assert "3 comparisons, **1 failed**" in text
    assert "### `meegxer.nodes.ica`" in text and "| picard | EEGLAB runica" in text
    assert "scipy \\| welch" in text  # table cells escape the pipe
    assert "**FAIL**" in text
    assert "- `meegxer.nodes.notch`: no reference comparison yet." in text
    assert "`meegxer.nodes.keyboard`: an action sink" in text
    assert "- `t::asr`: needs the image" in text
    assert "from commit `abc123`" in text and "m6_ref_ica.npz" in text


def test_the_command_merges_files_and_needs_records(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    a, b = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    Recorder("t::1", a).compare([1.0], [1.0], node="meegxer.nodes.psd",
                                reference="r", data="d")  # fmt: skip
    b.write_text(json.dumps({"test": "t::2", "skipped": "no image"}) + "\n")
    report = tmp_path / "VALIDATION.md"
    assert tool().main([str(a), str(b), "-o", str(report)]) == 0
    assert "1 comparisons" in report.read_text() and "t::2" in report.read_text()
    assert tool().main([str(tmp_path / "missing.jsonl")]) == 1
    assert "no records" in capsys.readouterr().err
