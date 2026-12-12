"""Opening and saving sessions (spec/session.md) from the GUI."""

import json
import subprocess
import time
from pathlib import Path
from typing import Any

import mne
import numpy as np
import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from meegxer.core.batch import BatchScheduler
from meegxer.core.graph import Graph
from meegxer.core.manifest import SPEC_VERSION
from meegxer.core.registry import Registry
from meegxer.core.session import build_session, write_session

CHANNELS = ["Fp1", "Fp2", "F3", "Fz", "F4", "C3", "Cz", "C4", "P3", "Pz", "P4",
            "O1", "O2"]  # fmt: skip


def pump(app: QApplication, seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


@pytest.fixture
def session_file(tmp_path: Path) -> Path:
    """A study folder with a recording and the session of an ICA run on it."""
    rng = np.random.default_rng(5)
    n = 250 * 40
    t = np.arange(n) / 250.0
    sources = np.vstack([np.sin(2 * np.pi * 10 * t), rng.laplace(size=n)])
    data = rng.standard_normal((len(CHANNELS), 2)) @ sources
    data = (data + 0.3 * rng.standard_normal((len(CHANNELS), n))) * 1e-5
    raw = mne.io.RawArray(data, mne.create_info(CHANNELS, 250.0, "eeg"),
                          verbose="error")  # fmt: skip
    raw.set_montage("colin27_1020")
    study = tmp_path / "study"
    study.mkdir()
    rec = study / "sub-01_raw.fif"
    raw.save(rec, verbose="error")
    pipeline = {"spec_version": SPEC_VERSION, "nodes": [
        {"id": "input", "node": "meegxer.core.file", "params": {"path": str(rec)}},
        {"id": "ica", "node": "meegxer.nodes.ica", "params": {"max_iter": 200}},
    ]}  # fmt: skip
    graph = Graph.from_dict(pipeline, Registry.from_entry_points())
    BatchScheduler().run(graph)
    return write_session(study / "sub-01.meegxer.json", build_session(graph))


def _window(control: str) -> Any:
    from meegxer.gui.connection import DaemonLink
    from meegxer.gui.main_window import MainWindow

    return MainWindow(DaemonLink(control))


def test_open_a_session_run_it_and_save_it_again(
    qapp: QApplication,
    daemon: tuple[str, subprocess.Popen[bytes]],
    session_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    control, _ = daemon
    win = _window(control)
    try:
        monkeypatch.setattr(QFileDialog, "getOpenFileName",
                            lambda *a, **k: (str(session_file), ""))  # fmt: skip
        win.open_pipeline()
        assert [s.node for s in win.doc.strips][-1] == "meegxer.nodes.ica"
        assert win.doc.mode == "offline"
        log = win.logbox.toPlainText()
        assert "fitted models: ica" in log, log
        status = win.link.call("status")
        ica = next(n for n in status["nodes"] if n["id"] == "ica")
        assert ica["calibrated"] is True  # the session's model, in the daemon

        win.start()  # offline run with the session's model
        deadline = time.monotonic() + 60
        while win.offline_state != "done":
            assert win.offline_state != "error", win.logbox.toPlainText()
            assert time.monotonic() < deadline, "offline run did not finish"
            pump(qapp, 0.1)

        saved = session_file.with_name("again.meegxer.json")
        bare = str(saved.parent / "again")
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (bare, ""))
        win.save_session()  # ".meegxer.json" is added to a bare name
        assert saved.is_file(), win.logbox.toPlainText()
        again = json.loads(saved.read_text())
        original = json.loads(session_file.read_text())
        assert again["name"] == "again"
        assert again["pipeline"]["nodes"][0]["params"]["path"] == "sub-01_raw.fif"
        assert (again["models"]["ica"]["content_hash"]
                == original["models"]["ica"]["content_hash"])  # fmt: skip

        shared = session_file.with_name("shared.meegxer.json")  # Share session…
        monkeypatch.setattr(win, "keep_free_text", lambda text: False)  # remove it
        win.save_session(share=True, path=str(shared))
        text = shared.read_text()
        data = json.loads(text)
        assert "sub-01" not in text and "name" not in data
        assert data["pipeline"]["nodes"][0]["params"]["path"] == "<input>.fif"
        for key in ("data", "fingerprint", "content_hash"):  # the model itself
            assert data["models"]["ica"][key] == again["models"]["ica"][key]
    finally:
        win.close()


def test_a_shared_session_asks_for_its_recording(
    qapp: QApplication,
    daemon: tuple[str, subprocess.Popen[bytes]],
    session_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Beta B21: a shared session (no file names) failed with "input file not
    found: <input>.fif". The window asks for the recording and leaves out the
    writers that lost their file name; no recording chosen opens nothing."""
    from meegxer.core.session import read_session, share_safe

    document = read_session(session_file)
    writer = {"id": "out", "node": "meegxer.core.edf_writer",
              "params": {"path": str(session_file.with_name("out.edf"))}}  # fmt: skip
    document["pipeline"]["nodes"].append(writer)
    shared = write_session(session_file.with_name("shared.meegxer.json"),
                           share_safe(document))  # fmt: skip
    assert "<input>.fif" in shared.read_text()
    recording = str(session_file.with_name("sub-01_raw.fif"))
    asked: list[str] = []
    answer = [""]

    def choose(parent: Any, title: str, start: str, filters: str) -> Any:
        asked.append(f"{title} | {filters}")
        return answer[0], ""

    monkeypatch.setattr(QFileDialog, "getOpenFileName", choose)
    control, _ = daemon
    win = _window(control)
    try:
        win.open_session(str(shared))  # cancelled: nothing opened
        assert asked and "shared without file names" in asked[0]
        assert asked[0].endswith("Recording (*.fif);;All files (*)")
        assert "Session not opened" in win.logbox.toPlainText()
        assert win.doc.strips[-1].node != "meegxer.nodes.ica"
        answer[0] = recording
        win.open_session(str(shared))
        log = win.logbox.toPlainText()
        assert "fitted models: ica" in log, log
        assert f"it runs on {recording}" in log
        assert "out left out" in log
        assert [s.node for s in win.doc.strips][-1] == "meegxer.nodes.ica"
        win.start()  # runs on the chosen recording, the session's model
        deadline = time.monotonic() + 60
        while win.offline_state != "done":
            assert win.offline_state != "error", win.logbox.toPlainText()
            assert time.monotonic() < deadline, "offline run did not finish"
            pump(qapp, 0.1)
        assert "input file not found" not in win.logbox.toPlainText()
    finally:
        win.close()


def test_version_mismatch_asks_before_loading(
    qapp: QApplication,
    daemon: tuple[str, subprocess.Popen[bytes]],
    session_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = json.loads(session_file.read_text())
    data["nodes"]["ica"]["version"] = "0.0.1"
    session_file.write_text(json.dumps(data))
    control, _ = daemon
    win = _window(control)
    try:
        asked: list[str] = []

        def answer(*args: Any, **kwargs: Any) -> QMessageBox.StandardButton:
            asked.append(str(args[2]))
            return QMessageBox.StandardButton.No

        monkeypatch.setattr(QMessageBox, "question", answer)
        before = [s.node for s in win.doc.strips]
        win.open_session(str(session_file))
        assert asked and "recorded 0.0.1" in asked[0]
        assert [s.node for s in win.doc.strips] == before  # declined: unchanged

        monkeypatch.setattr(QMessageBox, "question",
                            lambda *a, **k: QMessageBox.StandardButton.Yes)  # fmt: skip
        win.open_session(str(session_file))
        assert [s.node for s in win.doc.strips][-1] == "meegxer.nodes.ica"
        ica = next(n for n in win.link.call("status")["nodes"] if n["id"] == "ica")
        assert ica["calibrated"] is False  # its model was dropped: calibrate again
    finally:
        win.close()


def test_window_offers_to_recover_unfinished_recordings(
    qapp: QApplication, daemon: tuple[str, subprocess.Popen[bytes]],
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    import sys

    from meegxer.core.sinks import spool_paths

    def crash(path: Path) -> None:
        script = (
            "import os, numpy as np\n"
            "from meegxer.core.block import Block, SignalInfo\n"
            "from meegxer.core.sinks import SetSink\n"
            f"sink = SetSink({{'path': {str(path)!r}}})\n"
            "sink.write(Block(np.zeros((2, 200)), SignalInfo(('Fz', 'Cz'), 100.0),"
            " 0, 0.0))\n"
            "os._exit(1)\n"
        )
        subprocess.run([sys.executable, "-c", script], check=False)

    keep, drop = tmp_path / "keep.set", tmp_path / "drop.set"
    crash(keep)
    crash(drop)
    keep.write_bytes(b"a file already there")
    asked: list[dict[str, Any]] = []
    from meegxer.gui.main_window import MainWindow

    def choose(self: Any, rec: dict[str, Any]) -> str:
        asked.append(rec)
        return "recover" if rec["path"].endswith("keep.set") else "discard"

    monkeypatch.setattr(MainWindow, "recovery_choice", choose)
    control, _ = daemon
    window = _window(control)
    spools = [*spool_paths(keep), *spool_paths(drop)]
    # the offer comes once the window is up; the daemon writes in the background
    end = time.monotonic() + 30.0
    while time.monotonic() < end and (
        any(p.exists() for p in spools) or window._recovering or len(asked) < 2
    ):
        pump(qapp, 0.1)
    log = window.logbox.toPlainText()
    assert sorted(Path(r["path"]).name for r in asked) == ["drop.set", "keep.set"], log
    assert not any(p.exists() for p in spools), log
    assert keep.read_bytes() == b"a file already there"  # kept, not replaced
    recovered = tmp_path / "keep_recovered.set"
    assert mne.io.read_raw_eeglab(recovered, verbose="error").n_times == 200
    done = [ln for ln in log.splitlines() if "Recovered the unfinished" in ln]
    assert len(done) == 1 and done[0].endswith("keep_recovered.set."), log

    monkeypatch.undo()  # the real question: its text, and "Ask me later"
    shown: list[str] = []

    def answer() -> None:
        box = next(w for w in qapp.topLevelWidgets()
                   if isinstance(w, QMessageBox) and w.isVisible())  # fmt: skip
        shown.append(box.text())
        next(b for b in box.buttons() if b.text() == "Ask me later").click()

    QTimer.singleShot(200, answer)
    rec = {**asked[0], "seconds": 125.0, "modified": "2026-10-19T03:44:00+00:00"}
    assert window.recovery_choice(rec) == "later"
    assert "2 channels, 2 min 5 s" in shown[0]
    window.close()


def test_stop_and_progress_in_an_offline_run(
    qapp: QApplication, daemon: tuple[str, subprocess.Popen[bytes]]
) -> None:
    """Offline, Stop is there while a run is busy (stop_offline), and an
    all-subjects run shows its progress over the recordings."""
    control, _ = daemon
    win = _window(control)
    try:
        win.doc.input_mode = "offline"
        win.doc.set_source("meegxer.core.bids", {"root": "ds", "subject": ""})
        win.offline_state = "running"
        win.offline_recordings = {"index": 3, "total": 5, "current": "sub-03_task-rest",
                                  "done": [], "skipped": [], "failed": []}  # fmt: skip
        win._transport()
        assert win.doc.mode == "offline"
        assert win.stop_btn.isEnabled() and not win.start_btn.isEnabled()
        bar = win.progress_bar
        assert not bar.isHidden() and (bar.value(), bar.maximum()) == (2, 5)
        assert "sub-03_task-rest" in bar.text()
        win.offline_state = "done"
        win._transport()
        assert not win.stop_btn.isEnabled() and bar.isHidden()
    finally:
        win.close()


def test_unsaved_changes_are_asked_about_and_files_remembered(
    qapp: QApplication,
    daemon: tuple[str, subprocess.Popen[bytes]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """New…/Open… ask before replacing a changed chain (Save, Discard or
    Cancel); the files opened or saved are on the Open button's menu."""
    control, _ = daemon
    win = _window(control)
    answers: list[QMessageBox.StandardButton] = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: answers.pop(0))
    try:
        assert not win.modified()
        win.doc.insert(len(win.doc.strips), "meegxer.nodes.rereference")
        assert win.modified()

        def no_dialog(*a: Any, **k: Any) -> tuple[str, str]:
            raise AssertionError("the file dialog should not open")

        monkeypatch.setattr(QFileDialog, "getOpenFileName", no_dialog)
        answers.append(QMessageBox.StandardButton.Cancel)
        win.open_pipeline()  # cancelled: nothing replaced
        assert win.modified()

        saved = tmp_path / "mine.json"
        monkeypatch.setattr(QFileDialog, "getSaveFileName",
                            lambda *a, **k: (str(saved), ""))  # fmt: skip
        monkeypatch.setattr(QFileDialog, "getOpenFileName",
                            lambda *a, **k: ("", ""))  # fmt: skip
        answers.append(QMessageBox.StandardButton.Save)
        win.open_pipeline()  # saved first, then the (cancelled) open dialog
        assert saved.is_file() and not win.modified()

        win.doc.insert(len(win.doc.strips), "meegxer.nodes.rereference")
        answers.append(QMessageBox.StandardButton.Discard)
        win.open_recent(str(saved))  # discarded: the saved file is back
        assert not win.modified() and not answers
        recent = [a.text() for a in win.recent_menu.actions()]
        assert recent == ["mine.json"]
        assert win.state["recent_pipelines"] == [str(saved.resolve())]

        calls: list[str] = []
        monkeypatch.setattr(win, "start", lambda: calls.append("start"))
        monkeypatch.setattr(win, "stop", lambda: calls.append("stop"))
        win.setFocus()
        win.start_or_stop()  # Space when idle
        win.running = True
        win.start_or_stop()  # Space when running
        assert calls == ["start", "stop"]
    finally:
        win.running = False
        win.close()


def test_the_log_hides_and_the_qc_summary_opens(
    qapp: QApplication,
    daemon: tuple[str, subprocess.Popen[bytes]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtGui import QDesktopServices

    control, _ = daemon
    win = _window(control)
    try:
        assert win.log_btn.isChecked() and not win.logbox.isHidden()
        win.log_btn.setChecked(False)
        assert win.logbox.isHidden() and win.state["log_visible"] is False
        win.log("one")
        win.log("two")
        assert win.log_btn.text() == "Log (2)"  # what was written meanwhile
        win.log_btn.setChecked(True)
        assert win.log_btn.text() == "Log" and not win.logbox.isHidden()

        summary = tmp_path / "qc.html"
        summary.write_text("<html></html>")
        win.doc.input_mode = "offline"
        win.doc.set_source("meegxer.core.bids", {"root": "ds", "subject": ""})
        win.offline_state = "done"
        win.offline_recordings = {"index": 2, "total": 2, "current": "sub-02",
                                  "done": [], "skipped": [], "failed": [],
                                  "summary": str(summary)}  # fmt: skip
        win._transport()
        assert not win.qc_btn.isHidden()
        opened: list[str] = []
        monkeypatch.setattr(QDesktopServices, "openUrl",
                            lambda url: opened.append(url.toLocalFile()))  # fmt: skip
        win.qc_btn.click()
        assert [Path(p) for p in opened] == [summary]
    finally:
        win.close()
