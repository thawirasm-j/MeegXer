import json
import re
from pathlib import Path

import numpy as np
import pytest
from scipy import signal
from typer.testing import CliRunner

from meegxer.cli import app
from meegxer.core.sources import FileSource

runner = CliRunner()


def write_json(path: Path, nodes: list[dict[str, object]]) -> Path:
    path.write_text(json.dumps({"spec_version": "1.0.0", "nodes": nodes}))
    return path


def test_nodes_lists_builtins() -> None:
    result = runner.invoke(app, ["nodes"])
    assert result.exit_code == 0
    assert "meegxer.nodes.iir_filter" in result.output


def test_run_filters_a_set_file(tmp_path: Path) -> None:
    """M2 exit: `meegxer run pipeline.json --input sub-01.set` -> filtered .set."""
    raw = tmp_path / "sub-01.set"
    make = write_json(tmp_path / "make.json", [
        {"node": "meegxer.core.synthetic", "params": {"duration": 10, "sfreq": 250}},
        {"node": "meegxer.core.set_writer", "params": {"path": str(raw)}},
    ])  # fmt: skip
    assert runner.invoke(app, ["run", str(make)]).exit_code == 0

    pipeline = write_json(tmp_path / "pipeline.json", [
        {"id": "input", "node": "meegxer.core.file"},
        {"id": "hp", "node": "meegxer.nodes.iir_filter",
         "params": {"kind": "highpass", "low": 1.0}},
        {"id": "notch", "node": "meegxer.nodes.notch"},
        {"id": "car", "node": "meegxer.nodes.rereference"},
    ])  # fmt: skip
    out = tmp_path / "sub-01_clean.set"
    result = runner.invoke(
        app, ["run", str(pipeline), "--input", str(raw), "--output", str(out)]
    )
    assert result.exit_code == 0, result.output
    assert "computed: input, hp, notch, car" in result.output

    before = FileSource({"path": str(raw)}).read(10**6)
    after = FileSource({"path": str(out)}).read(10**6)
    assert before is not None and after is not None
    assert after.info.ch_labels == before.info.ch_labels
    freqs, p_before = signal.welch(before.data, fs=250.0, nperseg=1000)
    _, p_after = signal.welch(after.data, fs=250.0, nperseg=1000)
    line = np.abs(freqs - 50.0) < 0.5
    assert p_after[:, line].mean() < 0.01 * p_before[:, line].mean()
    np.testing.assert_allclose(after.data.sum(axis=0), 0.0, atol=1e-9)  # CAR

    cache = tmp_path / "cache"
    args = ["run", str(pipeline), "-i", str(raw), "-o", str(out), "--overwrite",
            "--cache-dir", str(cache)]  # fmt: skip
    assert runner.invoke(app, args).exit_code == 0
    again = runner.invoke(app, [*args, "--block-size", "64"])
    assert "from cache: hp, notch, car" in again.output


def test_o_replaces_the_pipelines_own_recording_writers(tmp_path: Path) -> None:
    """Beta B8: -o added a writer beside the pipeline's own, so a template
    with a BIDS writer also wrote into a derivatives folder, and on a file
    not named the BIDS way failed ("BIDS output needs subject and task").
    Now -o says where the recording goes; a feature table still writes."""
    raw = tmp_path / "plain.set"
    make = write_json(tmp_path / "make.json", [
        {"node": "meegxer.core.synthetic", "params": {"duration": 4, "sfreq": 250}},
        {"node": "meegxer.core.set_writer", "params": {"path": str(raw)}},
    ])  # fmt: skip
    assert runner.invoke(app, ["run", str(make)]).exit_code == 0
    own, table = tmp_path / "own.set", tmp_path / "bp.tsv"
    pipeline = write_json(tmp_path / "p.json", [
        {"id": "input", "node": "meegxer.core.file"},
        {"id": "hp", "node": "meegxer.nodes.iir_filter",
         "params": {"kind": "highpass", "low": 1.0}},
        {"id": "bids", "node": "meegxer.core.bids_writer"},
        {"id": "file", "node": "meegxer.core.set_writer",
         "params": {"path": str(own)}},
        {"id": "bp", "node": "meegxer.nodes.band_power", "input": "hp"},
        {"id": "table", "node": "meegxer.core.feature_tsv", "input": "bp",
         "params": {"path": str(table)}},
    ])  # fmt: skip
    out = tmp_path / "out.set"
    result = runner.invoke(app, ["run", str(pipeline), "-i", str(raw),
                                 "-o", str(out)])  # fmt: skip
    assert result.exit_code == 0, result.output
    assert "note: bids not written" in result.output
    assert "note: file not written" in result.output
    assert out.is_file() and table.is_file() and not own.exists()
    assert not (tmp_path / "derivatives").exists()


def test_run_reports_errors(tmp_path: Path) -> None:
    pipeline = write_json(tmp_path / "p.json", [{"node": "meegxer.core.file"}])
    result = runner.invoke(app, ["run", str(pipeline), "-i", str(tmp_path / "no.set")])
    assert result.exit_code == 1 and "error" in result.output
    bad = runner.invoke(app, ["run", str(pipeline), "-o", str(tmp_path / "x.mp3")])
    assert bad.exit_code == 1 and "unsupported" in bad.output


def test_a_wrong_or_locked_file_is_one_line_not_a_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Beta B13: a .txt input ended in a bare AssertionError from MNE's BOXY
    reader (a 130-line traceback), a folder was "not found", and a locked
    output file printed a traceback."""
    pipeline = write_json(tmp_path / "p.json", [{"node": "meegxer.core.file"}])
    notes = tmp_path / "notes.txt"
    notes.write_text("hello")
    txt = runner.invoke(app, ["run", str(pipeline), "-i", str(notes)])
    assert txt.exit_code == 1 and "Traceback" not in txt.output
    assert "notes.txt could not be read as a recording (AssertionError)" in txt.output
    folder = tmp_path / "rec.set"
    folder.mkdir()
    dir_ = runner.invoke(app, ["run", str(pipeline), "-i", str(folder)])
    assert dir_.exit_code == 1
    assert "the input is a folder, not a recording file" in dir_.output

    from meegxer.core.sinks import SetSink

    def locked(self: SetSink) -> None:
        raise PermissionError(13, "Permission denied", str(tmp_path / "out.set"))

    monkeypatch.setattr(SetSink, "close", locked)
    synthetic = write_json(tmp_path / "s.json", [
        {"id": "input", "node": "meegxer.core.synthetic",
         "params": {"duration": 2, "sfreq": 250}},
    ])  # fmt: skip
    out = runner.invoke(app, ["run", str(synthetic), "-o", str(tmp_path / "out.set")])
    assert out.exit_code == 1 and "Traceback" not in out.output
    assert "error: [Errno 13] Permission denied" in out.output


def test_an_existing_output_is_kept_and_the_run_goes_on(tmp_path: Path) -> None:
    """A writer whose file exists skips its save with a note; the other writers
    still write and the command succeeds (--overwrite replaces it)."""
    out, table = tmp_path / "out.set", tmp_path / "bp.tsv"
    pipeline = write_json(tmp_path / "pipeline.json", [
        {"id": "input", "node": "meegxer.core.synthetic",
         "params": {"duration": 4, "sfreq": 250}},
        {"id": "bp", "node": "meegxer.nodes.band_power"},
        {"id": "table", "node": "meegxer.core.feature_tsv",
         "params": {"path": str(table)}},
    ])  # fmt: skip
    out.write_bytes(b"kept")
    result = runner.invoke(app, ["run", str(pipeline), "-o", str(out)])
    assert result.exit_code == 0, result.output
    assert "skipped:" in result.output and f"wrote {out}" not in result.output
    assert out.read_bytes() == b"kept" and table.is_file()
    result = runner.invoke(app, ["run", str(pipeline), "-o", str(out), "--overwrite"])
    assert result.exit_code == 0, result.output
    assert out.read_bytes() != b"kept" and "skipped:" in result.output  # the table


def test_recover_writes_a_crashed_runs_recording(tmp_path: Path) -> None:
    from meegxer.core.block import Block, SignalInfo
    from meegxer.core.sinks import SetSink

    path = tmp_path / "live.set"
    crashed = SetSink({"path": str(path)})
    crashed.write(Block(np.zeros((2, 250)), SignalInfo(("Fz", "Cz"), 250.0), 0, 0.0))
    crashed._spool.close()  # type: ignore[union-attr]  # as if the process died
    result = runner.invoke(app, ["recover", str(path) + ".part", "-o",
                                 str(tmp_path / "saved.set")])  # fmt: skip
    assert result.exit_code == 0, result.output
    assert "wrote" in result.output
    assert FileSource({"path": str(tmp_path / "saved.set")}).info.n_channels == 2
    again = runner.invoke(app, ["recover", str(path)])
    assert again.exit_code == 1 and "no spool" in again.output


def test_export_writes_the_pipeline_as_a_script(tmp_path: Path) -> None:
    pipe = tmp_path / "clean.json"
    pipe.write_text(json.dumps({"spec_version": "1.0.0", "nodes": [
        {"id": "input", "node": "meegxer.core.file"},
        {"id": "hp", "node": "meegxer.nodes.iir_filter", "params": {"low": 1.0}},
    ]}))  # fmt: skip
    first = runner.invoke(app, ["export", str(pipe)])
    assert first.exit_code == 0, first.output
    assert "python clean.py RECORDING -o OUT" in first.output
    assert "from meegxer.api import run" in (tmp_path / "clean.py").read_text()
    again = runner.invoke(app, ["export", str(pipe)])
    assert again.exit_code == 1 and "--overwrite" in again.output
    assert runner.invoke(app, ["export", str(pipe), "--overwrite"]).exit_code == 0


def test_export_standalone_writes_mne_code(tmp_path: Path) -> None:
    pipe = tmp_path / "clean.json"
    pipe.write_text(json.dumps({"spec_version": "1.0.0", "nodes": [
        {"id": "input", "node": "meegxer.core.file"},
        {"id": "hp", "node": "meegxer.nodes.iir_filter", "params": {"low": 1.0}},
    ]}))  # fmt: skip
    done = runner.invoke(app, ["export", str(pipe), "--standalone"])
    assert done.exit_code == 0, done.output
    text = (tmp_path / "clean_mne.py").read_text()
    assert "signal.butter(" in text and "from meegxer" not in text
    ica = tmp_path / "ica.json"
    ica.write_text(json.dumps({"spec_version": "1.0.0", "nodes": [
        {"id": "input", "node": "meegxer.core.file"},
        {"id": "e1", "node": "meegxer.nodes.eog_regression"},
    ]}))  # fmt: skip
    refused = runner.invoke(app, ["export", str(ica), "--standalone"])
    assert refused.exit_code == 1
    assert "e1 (meegxer.nodes.eog_regression)" in refused.output


def test_messages_from_the_windows_beta(tmp_path: Path) -> None:
    """Beta B24: the wording of the command line's messages."""
    # the node list's columns line up, the longest name too
    lines = runner.invoke(app, ["nodes"]).output.splitlines()
    roles = {line.index(" processor ") for line in lines if " processor " in line}
    assert len(roles) == 1
    # the pipeline's own writer says what it wrote, as -o does
    written = tmp_path / "rec.set"
    make = write_json(tmp_path / "make.json", [
        {"node": "meegxer.core.synthetic", "params": {"duration": 2}},
        {"node": "meegxer.core.set_writer", "params": {"path": str(written)}},
    ])  # fmt: skip
    result = runner.invoke(app, ["run", str(make)])
    assert result.exit_code == 0 and f"wrote {written}" in result.output
    # a file that is not JSON is named, with what is wrong
    bad = tmp_path / "bad.json"
    bad.write_text('{"spec_version": "1.0.0",\n')
    result = runner.invoke(app, ["run", str(bad)])
    assert result.exit_code == 1
    assert f"{bad} is not a pipeline or session file" in result.output
    bad.write_bytes(b"\x80\x81")
    assert (
        "it is not valid JSON (not text)"
        in runner.invoke(app, ["run", str(bad)]).output
    )
    # an unknown strip: close names and where to see them all, not all 57
    unknown = write_json(tmp_path / "unknown.json", [
        {"node": "meegxer.core.synthetic"},
        {"node": "meegxer.nodes.iir_filtr"},
    ])  # fmt: skip
    said = runner.invoke(app, ["run", str(unknown)]).output
    assert "did you mean meegxer.nodes.iir_filter" in said
    assert "`meegxer nodes` lists" in said and "meegxer.core.bids" not in said
    # plain flags have no --no- twin (they took half the help's width)
    help_text = runner.invoke(app, ["run", "--help"], terminal_width=200).output
    help_text = re.sub(r"\x1b\[[0-9;]*m", "", help_text)  # colours (Windows CI)
    assert "--overwrite" in help_text and "--no-overwrite" not in help_text
    assert "--no-sterile" in help_text  # a real choice over the setting
    # a development checkout says so
    assert "development checkout" in runner.invoke(app, ["version"]).output


def test_status_without_a_daemon_answers_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Beta B24: it waited 5 s for a daemon that has no token to answer."""
    import time

    monkeypatch.delenv("MEEGXER_TOKEN", raising=False)
    start = time.monotonic()
    result = runner.invoke(app, ["status", "--control", "tcp://127.0.0.1:1"])
    assert result.exit_code == 1
    assert "no MeegXer daemon at tcp://127.0.0.1:1" in result.output
    assert time.monotonic() - start < 2.0


def test_run_names_the_erps_the_epochs_writer_adds(tmp_path: Path) -> None:
    """Beta notes (Q4): the -ave.fif beside the epochs was written unnamed."""
    events = tmp_path / "events.tsv"
    events.write_text("onset\tduration\ttrial_type\n1.0\t0\tgo\n2.0\t0\tgo\n")
    out = tmp_path / "ep-epo.fif"
    pipeline = write_json(tmp_path / "ep.json", [
        {"id": "src", "node": "meegxer.core.synthetic",
         "params": {"duration": 4, "sfreq": 100},
         "recording": {"events": {"file": str(events)}}},
        {"id": "ep", "node": "meegxer.nodes.epochs",
         "params": {"tmin": -0.2, "tmax": 0.5}},
        {"node": "meegxer.core.epochs_writer", "input": "ep:epochs",
         "params": {"path": str(out)}},
    ])  # fmt: skip
    result = runner.invoke(app, ["run", str(pipeline)])
    assert result.exit_code == 0, result.output
    wrote = [line for line in result.output.splitlines() if line.startswith("wrote ")]
    assert wrote == [f"wrote {out}", f"wrote {tmp_path / 'ep-ave.fif'}"]
