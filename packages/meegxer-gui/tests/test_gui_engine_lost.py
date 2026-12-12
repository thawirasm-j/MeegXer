"""The window when its processing engine dies (beta B5)."""

import subprocess
from typing import Any

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication

from meegxer.gui.connection import DaemonLink, daemon_running
from meegxer.gui.main_window import MainWindow


def test_a_killed_engine_is_started_again_and_the_window_works_on(
    qapp: QApplication, daemon: tuple[str, subprocess.Popen[bytes]]
) -> None:
    """Killed with taskkill, the engine left the window "running" with Stop
    and Start failing ("no reply") until the window was reopened."""
    control, proc = daemon
    win: Any = MainWindow(DaemonLink(control))
    try:
        lines: list[str] = []
        win.log = lines.append
        win.running = True
        proc.kill()
        proc.wait(5)
        win.link.poll()  # no reply: lost, and nothing answers any more
        assert any("not answering" in line for line in lines)
        assert any("Started a new processing engine" in line for line in lines)
        assert any("The run it held was lost" in line for line in lines)
        assert not win.running and win.owns_daemon
        assert daemon_running(control)
        assert win.call("status")["running"] is False  # calls work again
    finally:
        win.close()  # it owns the new engine: closing shuts it down
        win.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qapp.processEvents()


def test_a_busy_engine_is_left_alone(
    qapp: QApplication, daemon: tuple[str, subprocess.Popen[bytes]]
) -> None:
    control, _ = daemon
    win: Any = MainWindow(DaemonLink(control))
    try:
        lines: list[str] = []
        win.log = lines.append
        win._engine_lost("no reply within 3.0 s")  # it still answers pings
        assert lines == ["The processing engine is not answering: no reply within "
                         "3.0 s"]  # fmt: skip
        assert not win.owns_daemon
    finally:
        win.close()
        win.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qapp.processEvents()
