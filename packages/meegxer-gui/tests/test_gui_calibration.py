"""A live calibration from the GUI: the log says when it starts and when the
strip is calibrated (§AL, Windows run: only the start was logged)."""

import subprocess
import time

from PySide6.QtWidgets import QApplication


def test_the_log_says_when_a_calibration_is_done(
    qapp: QApplication, daemon: tuple[str, subprocess.Popen[bytes]]
) -> None:
    from meegxer.gui.connection import DaemonLink
    from meegxer.gui.main_window import MainWindow

    control, _ = daemon
    win = MainWindow(DaemonLink(control))
    try:
        win.show()
        if win.doc.mode != "live":
            win.toggle_mode()
        win.change_source("meegxer.core.synthetic")
        for s in [s.id for s in win.doc.strips[1:]]:
            win.remove_strip(s)
        win.insert_strip(len(win.doc.strips), "meegxer.nodes.normalize")
        nz = win.doc.strips[-1].id
        win.start()
        win.calibrate(nz, 1.0)
        assert win.logbox.toPlainText().rstrip().endswith("on 1 s of input…")
        end = time.monotonic() + 30.0
        while time.monotonic() < end and "Normalize: calibrated." not in (
            win.logbox.toPlainText()
        ):
            qapp.processEvents()
            time.sleep(0.01)
        log = win.logbox.toPlainText()
        assert log.count("Normalize: calibrated.") == 1, log
        win.stop()
    finally:
        win.close()
