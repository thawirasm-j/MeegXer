"""Offline runs through the daemon: background batch run, scrollable probe windows."""

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from meegxer.core.control import Daemon
from meegxer.core.manifest import SPEC_VERSION


@pytest.fixture
def daemon() -> Iterator[Daemon]:
    d = Daemon("tcp://127.0.0.1:*", "tcp://127.0.0.1:*")
    yield d
    d.close()


def wait_done(daemon: Daemon) -> dict[str, Any]:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        status: dict[str, Any] = daemon.status()["offline"]
        if status["state"] != "running":
            return status
        time.sleep(0.05)
    raise AssertionError("offline run did not finish")


PIPELINE = {
    "spec_version": SPEC_VERSION,
    "nodes": [
        {"id": "input", "node": "meegxer.core.synthetic",
         "params": {"duration": 6.0, "n_channels": 4, "sfreq": 500.0}},
        {"id": "tap_input", "node": "meegxer.core.probe", "input": "input",
         "params": {"keep_seconds": 0.0}},
        {"id": "bp", "node": "meegxer.nodes.iir_filter",
         "params": {"kind": "highpass", "low": 1.0}},
        {"id": "tap_bp", "node": "meegxer.core.probe", "input": "bp",
         "params": {"keep_seconds": 0.0}},
    ],
}  # fmt: skip


def test_offline_run_serves_aligned_probe_windows(
    daemon: Daemon, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MEEGXER_OFFLINE_DIR", str(tmp_path))
    started = daemon.run_offline(PIPELINE)
    assert started["state"] == "running"
    status = wait_done(daemon)
    assert status["state"] == "done", status["error"]
    probes = status["probes"]
    assert set(probes) == {"tap_input", "tap_bp"}
    assert probes["tap_bp"]["n_filled"] == probes["tap_bp"]["n_samples"] == 3000
    a = daemon.offline_window("tap_input", 200, 100, 50)
    b = daemon.offline_window("tap_bp", 200, 100, 50)
    assert a["start_bin"] == b["start_bin"] == 100 and a["bin_size"] == 2
    assert np.array(a["mins"]).shape == (4, 50)
    assert np.all(np.array(a["mins"]) <= np.array(a["maxs"]))
    clipped = daemon.offline_window("tap_bp", 2980, 100, 50)
    assert len(clipped["mins"][0]) == 10
    # zoomed out: a coarser level; zoomed in: single samples
    whole = daemon.offline_window("tap_bp", 0, 3000, 100)
    assert whole["bin_size"] >= 30 and len(whole["mins"][0]) <= 100
    fine = daemon.offline_window("tap_bp", 1000, 20, 100)
    assert fine["bin_size"] == 1 and fine["mins"] == fine["maxs"]
    # the stored envelope matches the samples
    coarse = np.array(daemon.offline_window("tap_bp", 1000, 400, 200)["maxs"])
    samples = np.array(daemon.offline_window("tap_bp", 1000, 400, 400)["maxs"])
    np.testing.assert_allclose(coarse, samples.reshape(4, 200, 2).max(axis=2),
                               rtol=1e-6)  # fmt: skip
    assert list((tmp_path).glob("run-*/tap_bp/samples.npy"))


def test_probe_store_is_readable_while_it_fills(tmp_path: Path) -> None:
    from meegxer.core.block import Block, SignalInfo
    from meegxer.core.offline import ProbeStore

    store = ProbeStore(tmp_path / "p", SignalInfo(("Cz",), 500.0), 5000)
    data = np.sin(np.arange(5000) / 10.0)[None, :]
    store.write(Block(data[:, :1000], SignalInfo(("Cz",), 500.0), 0, 0.0))
    early = store.window(0, 5000, 100)
    assert store.filled == 1000
    assert len(early["mins"][0]) <= 1000 // early["bin_size"] + 1
    store.write(Block(data[:, 1000:], SignalInfo(("Cz",), 500.0), 1000, 2.0))
    late = store.window(0, 5000, 100)
    assert len(late["mins"][0]) > len(early["mins"][0])


def test_probe_store_close_does_not_flush(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """mmap.flush holds the interpreter lock (~3 s for an ERP run's stores on
    Windows), so the daemon could not answer the window at the run's end."""
    from meegxer.core.block import Block, SignalInfo
    from meegxer.core.offline import ProbeStore

    store = ProbeStore(tmp_path / "p", SignalInfo(("Cz",), 500.0), 5000)
    store.write(Block(np.ones((1, 5000)), SignalInfo(("Cz",), 500.0), 0, 0.0))

    def refuse(self: object) -> None:
        raise AssertionError("flushed")

    monkeypatch.setattr(np.memmap, "flush", refuse)
    store.close()
    assert store.window(0, 5000, 100)["maxs"][0][0] == 1.0  # still readable


def test_offline_refuses_live_only_nodes_and_reports_errors(daemon: Daemon) -> None:
    live = {"spec_version": SPEC_VERSION, "nodes": [
        {"id": "input", "node": "meegxer.core.lsl_in"}]}  # fmt: skip
    with pytest.raises(ValueError, match="online-only"):
        daemon.run_offline(live)
    endless = {"spec_version": SPEC_VERSION, "nodes": [
        {"id": "input", "node": "meegxer.core.synthetic",
         "params": {"duration": 0.0}}]}  # fmt: skip
    daemon.run_offline(endless)
    status = wait_done(daemon)
    assert status["state"] == "error" and "finite" in status["error"]


def test_status_lists_the_models_the_run_fitted(daemon: Daemon) -> None:
    """Offline runs fit on the whole recording; the GUI shows which nodes have
    a model from the last run (not the live pipeline's calibration)."""
    pipeline = {"spec_version": SPEC_VERSION, "nodes": [
        {"id": "input", "node": "meegxer.core.synthetic",
         "params": {"duration": 20.0, "n_channels": 8, "sfreq": 250.0},
         "recording": {"montage": "colin27_1020"}},
        {"id": "ica", "node": "meegxer.nodes.ica", "params": {"max_iter": 100}},
        {"id": "tap_ica", "node": "meegxer.core.probe", "input": "ica",
         "params": {"keep_seconds": 0.0}},
    ]}  # fmt: skip
    assert daemon.run_offline(pipeline)["models"] == []  # while running
    status = wait_done(daemon)
    assert status["state"] == "done", status["error"]
    assert status["models"] == ["ica"]
    # get_model (control API 0.2.5): the fitted model as readable JSON
    from meegxer.core.session import state_from_json

    model = state_from_json(daemon.get_model("ica", offline=True)["model"])
    assert model["winv"].shape == (8, 8) and len(model["channels"]) == 8
    assert daemon.get_model("tap_ica", offline=True)["model"] is None  # a probe
    with pytest.raises(ValueError, match="no node"):
        daemon.get_model("nope", offline=True)


def test_an_existing_output_is_kept_and_the_run_finishes(
    daemon: Daemon, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MEEGXER_OFFLINE_DIR", str(tmp_path / "offline"))
    out = tmp_path / "out.set"
    out.write_bytes(b"kept")
    doc = {**PIPELINE, "nodes": [*PIPELINE["nodes"],
           {"id": "out", "node": "meegxer.core.set_writer", "input": "bp",
            "params": {"path": str(out)}}]}  # fmt: skip
    daemon.run_offline(doc)
    status = wait_done(daemon)
    assert status["state"] == "done", status["error"]
    assert status["skipped"] and status["skipped"][0].startswith("out: ")
    assert status["saved"] == []  # the window says so, and where the file is
    assert out.read_bytes() == b"kept"
    out.unlink()  # a new file: the run names it
    daemon.run_offline(doc)
    status = wait_done(daemon)
    assert status["saved"] == [str(out)] and status["skipped"] == []
    assert out.stat().st_size > len(b"kept")


def test_a_tap_after_upsampling_holds_the_whole_recording(
    daemon: Daemon, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MEEGXER_OFFLINE_DIR", str(tmp_path))
    pipeline = {
        "spec_version": SPEC_VERSION,
        "nodes": [
            {"id": "input", "node": "meegxer.core.synthetic",
             "params": {"duration": 2.0, "n_channels": 2, "sfreq": 250.0}},
            {"id": "rs", "node": "meegxer.nodes.resample",
             "params": {"sfreq": 1000.0}},
            {"id": "tap_rs", "node": "meegxer.core.probe", "input": "rs",
             "params": {"keep_seconds": 0.0}},
        ],
    }  # fmt: skip
    daemon.run_offline(pipeline)
    status = wait_done(daemon)
    assert status["state"] == "done", status["error"]
    tap = status["probes"]["tap_rs"]
    assert tap["sfreq"] == 1000.0
    assert tap["n_filled"] == tap["n_samples"] == 2000  # not cut at the input's 500
