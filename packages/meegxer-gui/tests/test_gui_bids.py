"""BIDS-derivatives output from a GUI offline run."""

import subprocess
import time
from pathlib import Path

import mne
import mne_bids
import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QLabel


def pump(app: QApplication, seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def test_offline_run_writes_bids_derivatives(
    qapp: QApplication, daemon: tuple[str, subprocess.Popen[bytes]], tmp_path: Path
) -> None:
    from meegxer.gui.connection import DaemonLink
    from meegxer.gui.main_window import MainWindow

    info = mne.create_info(["Fz", "Cz", "Pz"], 250.0, "eeg")
    raw = mne.io.RawArray(np.random.default_rng(0).standard_normal((3, 2500)) * 1e-5,
                          info, verbose="error")  # fmt: skip
    root = tmp_path / "ds"
    mne_bids.write_raw_bids(
        raw, mne_bids.BIDSPath(root=root, subject="01", task="rest", datatype="eeg"),
        format="EDF", allow_preload=True, verbose="error",
    )  # fmt: skip
    control, _ = daemon
    win = MainWindow(DaemonLink(control))
    try:
        win.change_source("meegxer.core.file")
        assert win.doc.source is not None and win.doc.mode == "offline"
        win.doc.source.params["path"] = str(
            root / "sub-01" / "eeg" / "sub-01_task-rest_eeg.edf"
        )
        offered = [m["name"] for m in win.doc.nodes_for_palette()]
        assert "meegxer.core.bids_writer" in offered
        assert win.doc.incompatibility("meegxer.core.bids_writer") is None
        win.insert_strip(len(win.doc.strips), "meegxer.core.bids_writer")
        win.start()
        deadline = time.monotonic() + 60
        while win.offline_state != "done":
            assert win.offline_state != "error", win.logbox.toPlainText()
            assert time.monotonic() < deadline, "offline run did not finish"
            pump(qapp, 0.1)
        folder = root / "derivatives" / "meegxer" / "sub-01" / "eeg"
        signal = folder / "sub-01_task-rest_desc-clean_eeg.set"
        assert signal.is_file()
        assert (folder / "sub-01_task-rest_desc-clean_meegxer.json").is_file()
        assert f"Saved {signal}" in win.logbox.toPlainText()  # where it went
        # again: the file from before is kept, and the window says so
        win.start()
        deadline = time.monotonic() + 60
        while "Not saved" not in win.logbox.toPlainText():
            assert win.offline_state != "error", win.logbox.toPlainText()
            assert time.monotonic() < deadline, "offline run did not finish"
            pump(qapp, 0.1)
        log = win.logbox.toPlainText()
        assert (
            f"Not saved: {signal} exists, so the file from before is kept. "
            "Turn on Overwrite on the BIDS dataset strip to replace it."
        ) in log
        pump(qapp, 1.5)  # the status line follows on the next poll
        assert "not saved: existed (see the log)" in win.status_line.text()
        # a strip's note on the run (as `meegxer run`'s "note:") names the strip
        writer = win.doc.strips[-1].id
        assert win._strip_note(f"{writer}: wrote it") == "BIDS dataset: wrote it"
        assert (win._strip_note(f"sub-01: {writer}: wrote it")
                == "sub-01: BIDS dataset: wrote it")  # fmt: skip
        assert win._strip_note("nobody: said") == "Note: nobody: said"
    finally:
        win.close()


def test_empty_subject_runs_every_subject_and_shows_the_last(
    qapp: QApplication, daemon: tuple[str, subprocess.Popen[bytes]], tmp_path: Path
) -> None:
    from meegxer.gui.connection import DaemonLink
    from meegxer.gui.inspector import PLACEHOLDERS
    from meegxer.gui.main_window import MainWindow

    root = tmp_path / "ds"
    for i, (subject, seconds) in enumerate((("01", 8), ("02", 9), ("03", 12))):
        info = mne.create_info(["Fz", "Cz", "Pz"], 250.0, "eeg")
        data = np.random.default_rng(i).standard_normal((3, 250 * seconds)) * 1e-5
        mne_bids.write_raw_bids(
            mne.io.RawArray(data, info, verbose="error"),
            mne_bids.BIDSPath(root=root, subject=subject, task="rest", datatype="eeg"),
            format="EDF", allow_preload=True, verbose="error",
        )  # fmt: skip
    assert PLACEHOLDERS[("meegxer.core.bids", "subject")] == "All subjects"
    control, _ = daemon
    win = MainWindow(DaemonLink(control))
    try:
        win.change_source("meegxer.core.bids")
        assert win.doc.source is not None and win.doc.mode == "offline"
        win.doc.source.params.update(root=str(root), subject="", task="rest")
        win.insert_strip(len(win.doc.strips), "meegxer.core.set_writer")
        win.doc.strips[-1].params["path"] = str(tmp_path / "one.set")
        win.start()
        deadline = time.monotonic() + 120
        while win.offline_state != "done":
            assert win.offline_state != "error", win.logbox.toPlainText()
            assert time.monotonic() < deadline, "offline run did not finish"
            pump(qapp, 0.1)
        deriv = root / "derivatives" / "meegxer"
        assert sorted(p.name for p in deriv.glob("sub-*")) == ["sub-01", "sub-02",
                                                               "sub-03"]  # fmt: skip
        assert not (tmp_path / "one.set").exists()  # one file cannot hold all
        log = win.logbox.toPlainText()
        assert "Recording 3/3: sub-03_task-rest" in log
        assert "done 3, skipped 0 (already done), failed 0" in log
        assert "Showing sub-03_task-rest" in log
        assert "one file cannot hold every recording" in log
        assert f"Saved to {deriv}" in log
        assert win.offline_total == 250 * 12  # the views show the last subject
    finally:
        win.close()


def test_chosen_subjects_run_and_are_remembered(
    qapp: QApplication, daemon: tuple[str, subprocess.Popen[bytes]], tmp_path: Path
) -> None:
    """*Choose subjects…* (and a typed list in advanced mode) runs those
    subjects only, as ``meegxer run --subjects``; the pipeline still names
    every subject, and the choice is remembered for the dataset (state)."""
    from meegxer.gui.connection import DaemonLink
    from meegxer.gui.inspector import CHOOSE_SUBJECTS
    from meegxer.gui.main_window import MainWindow
    from meegxer.gui.subjects_dialog import SubjectsDialog

    root = tmp_path / "ds"
    for i, subject in enumerate(("01", "02", "03", "04")):
        info = mne.create_info(["Fz", "Cz", "Pz"], 250.0, "eeg")
        data = np.random.default_rng(i).standard_normal((3, 250 * 8)) * 1e-5
        mne_bids.write_raw_bids(
            mne.io.RawArray(data, info, verbose="error"),
            mne_bids.BIDSPath(root=root, subject=subject, task="rest", datatype="eeg"),
            format="EDF", allow_preload=True, verbose="error",
        )  # fmt: skip
    control, _ = daemon
    state: dict[str, object] = {}
    win = MainWindow(DaemonLink(control), state=state)
    try:
        win.change_source("meegxer.core.bids")
        src = win.doc.source
        assert src is not None
        win.change_param(src.id, "root", str(root))
        win.change_param(src.id, "subject", "")
        pump(qapp, 0.5)
        assert win.doc.bids_choices(src, "subject") == ["01", "02", "03", "04"]

        # the checklist: ticked 01 and 03 (answered while it is open)
        def answer() -> None:
            shown = [w for w in qapp.topLevelWidgets() if w.isVisible()]
            dialog = next(w for w in shown if isinstance(w, SubjectsDialog))
            for i in range(dialog.list.count()):
                item = dialog.list.item(i)
                if item.text() in ("01", "03"):
                    item.setCheckState(Qt.CheckState.Checked)
            dialog.accept()

        QTimer.singleShot(300, answer)
        win.change_param(src.id, "subject", CHOOSE_SUBJECTS)
        assert win.doc.run_subjects == ["01", "03"]
        assert src.params["subject"] == ""  # the pipeline: every subject
        assert "Run offline runs 2 subjects: 01, 03." in win.logbox.toPlainText()
        assert state["run_subjects"] == {str(root): ["01", "03"]}
        # the Input strip's card says so too, not "every subject"
        pump(qapp, 0.2)
        # (by its tooltip: a narrow card wraps or elides the value, as the
        # Windows font does)
        tips = [lb.toolTip() for lb in win.chain.findChildren(QLabel)]
        assert "Subject: 2 subjects: 01, 03" in tips, tips
        win.start()
        deadline = time.monotonic() + 120
        while win.offline_state != "done":
            assert win.offline_state != "error", win.logbox.toPlainText()
            assert time.monotonic() < deadline, "offline run did not finish"
            pump(qapp, 0.1)
        deriv = root / "derivatives" / "meegxer"
        assert sorted(p.name for p in deriv.glob("sub-*")) == ["sub-01", "sub-03"]
        assert "done 2, skipped 0 (already done), failed 0" in win.logbox.toPlainText()

        # typed (advanced): a list; one not in the dataset is left out
        win.change_param(src.id, "subject", "02, 04, 09")
        assert win.doc.run_subjects == ["02", "04"]
        assert "not in the dataset, left out: 09" in win.logbox.toPlainText()
        # one subject picked from the list: that subject, no list
        win.change_param(src.id, "subject", "02")
        assert win.doc.run_subjects == [] and src.params["subject"] == "02"
        assert state["run_subjects"] == {}
    finally:
        win.close()
