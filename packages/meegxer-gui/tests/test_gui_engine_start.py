"""Starting the processing engine at GUI start (beta B23): an engine that
stops at once is started once more; failing again, the window says why in
one line (and a dialog), not with a traceback."""

from __future__ import annotations

import sys
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from meegxer.gui import app as gui_app
from meegxer.gui.connection import exit_text


def test_an_exit_status_is_said_in_words() -> None:
    assert exit_text(3221225786) == (
        "status 0xC000013A (interrupted, as by Ctrl+C or a closed console window)"
    )
    assert exit_text(0xC0000005) == "status 0xC0000005 (it crashed (access violation))"
    killed = "status -9" if sys.platform == "win32" else "status -9 (signal SIGKILL)"
    assert exit_text(-9) == killed
    assert exit_text(1) == "status 1"


def test_an_engine_that_stops_at_once_is_started_once_more(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    told: list[str] = []
    failures: list[Exception] = [
        RuntimeError("the daemon exited with " + exit_text(3221225786))
    ]

    def spawn(control: str, display: str) -> None:
        calls.append(control)
        if failures:
            raise failures.pop(0)

    monkeypatch.setattr(gui_app, "spawn_daemon", spawn)
    monkeypatch.setattr(QMessageBox, "critical",
                        staticmethod(lambda *a: told.append(a[2])))  # fmt: skip
    assert gui_app.start_engine("tcp://127.0.0.1:1", "tcp://127.0.0.1:2")
    assert len(calls) == 2 and not told  # once more, and it started

    calls.clear()
    failures[:] = [RuntimeError("the daemon exited with status 1"),
                   TimeoutError("the daemon did not answer in time")]  # fmt: skip
    assert not gui_app.start_engine("tcp://127.0.0.1:1", "tcp://127.0.0.1:2")
    assert len(calls) == 2
    assert told == [
        "MeegXer could not start its processing engine: the daemon did not "
        "answer in time. Open MeegXer again; if it happens again, run "
        "`meegxer daemon --control tcp://127.0.0.1:1` in a terminal to see why."
    ]


def test_main_ends_without_a_traceback(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    def spawn(*a: Any) -> None:
        raise RuntimeError("the daemon exited with status 1")

    monkeypatch.setattr(gui_app, "spawn_daemon", spawn)
    monkeypatch.setattr(gui_app, "daemon_running", lambda *a, **k: False)
    monkeypatch.setattr(gui_app, "QApplication", lambda *a: qapp)
    monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a: None))
    assert gui_app.main(["--connect", "tcp://127.0.0.1:1"]) == 1
