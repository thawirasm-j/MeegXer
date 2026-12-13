"""The window fits a laptop screen (1024 px wide and up), also with wider
text (Windows draws the same point size wider, or Text size raised): the
file, undo and mode buttons fold into the toolbar's », the status line and
the views' legends shorten with "…" instead of widening the window, the
run's state is never cut, and the signal view keeps its height first."""

from __future__ import annotations

import subprocess
import time

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QToolButton


def pump(app: QApplication, seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)


def test_the_window_fits_a_laptop_screen(
    qapp: QApplication, daemon: tuple[str, subprocess.Popen[bytes]]
) -> None:
    from meegxer.gui.connection import DaemonLink
    from meegxer.gui.main_window import MainWindow
    from meegxer.gui.theme import stylesheet

    control, _ = daemon
    win = MainWindow(DaemonLink(control))
    try:
        win.show()
        assert win.minimumSizeHint().width() <= 980  # room for wider fonts
        menu = win.save_btn.menu()
        assert menu is not None
        assert [a.text().split("\t")[0] for a in menu.actions()] == [
            "Save pipeline…", "Save session…", "Share session…",
            "Export as Python script…", "Export as standalone MNE script…"]  # fmt: skip
        win.start()
        pump(qapp, 3.0)
        win.resize(1024, 700)
        pump(qapp, 0.5)
        assert win.width() == 1024  # it does not grow past the screen
        line = win.status_line
        full = line.text()
        assert full.startswith("● running · processing load")  # the state first
        assert line.toolTip() == full
        shown = line.shown()
        assert shown == full or shown.endswith("…")  # cut at its end
        assert shown.startswith("● running")  # the state itself whole
        win.resize(2400, 900)  # room for it all, also with Windows' wider text
        pump(qapp, 0.5)
        assert line.shown() == line.text()  # whole (the load may have moved)
        win.resize(1024, 700)
        pump(qapp, 0.5)
        assert win.views.height() >= 200  # the view keeps its height
        assert win.inspector.width() > win.logbox.width()  # settings first
        win.setStyleSheet(stylesheet(win.theme, 1.4))  # text 40 % wider
        pump(qapp, 0.5)
        assert win.minimumSizeHint().width() <= 1024
        assert win.width() == 1024
        fold = win.tools.findChild(QToolButton, "qt_toolbar_ext_button")
        assert fold is not None and fold.isVisible() and fold.width() >= 24  # »
        # clicking » shows the folded buttons as a menu, and they work (Qt's
        # own in-place expansion showed nothing in this layout: T4)
        QTest.mouseClick(fold, Qt.MouseButton.LeftButton)
        pump(qapp, 0.3)
        menus = [w for w in qapp.topLevelWidgets()
                 if isinstance(w, QMenu) and w.isVisible()]  # fmt: skip
        assert len(menus) == 1
        items = {a.text(): a for a in menus[0].actions()}
        assert "Advanced" in items and items["Friendly"].isChecked()
        # the Sterile switch folds too: a checkable item, off
        assert items["Sterile"].isCheckable() and not items["Sterile"].isChecked()
        items["Advanced"].trigger()
        menus[0].close()
        pump(qapp, 0.2)
        assert win.advanced
        assert line.shown().startswith("● running")  # still whole
        legend = win.view.legend.shown()  # what is shown: always some of it
        assert legend.startswith("Main: after") or legend.startswith("Main: a")
        win.stop()
        pump(qapp, 1.0)
    finally:
        win.close()


def test_the_window_fits_a_laptop_screens_height(
    qapp: QApplication, daemon: tuple[str, subprocess.Popen[bytes]]
) -> None:
    """Beta B15: the window was at least 663 px tall on Windows, more than a
    1366x768 laptop at 125 % has (about 570). The strips now ask for their
    height instead of forcing it: a short window scrolls them, a tall one
    still shows them whole."""
    from meegxer.gui.connection import DaemonLink
    from meegxer.gui.main_window import MainWindow
    from meegxer.gui.theme import stylesheet

    control, _ = daemon
    win = MainWindow(DaemonLink(control))
    try:
        win.show()
        win.setStyleSheet(stylesheet(win.theme, 1.4))  # text 40 % wider
        pump(qapp, 0.5)
        assert win.minimumSizeHint().height() <= 480  # was 562 here, 663 there
        win.resize(1024, 600)
        pump(qapp, 0.5)
        chain = win.chain
        assert chain.height() >= chain.need  # room: every strip whole
        assert not chain.verticalScrollBar().isVisible()
        for height in (560, 420):  # dragged shorter: the view's 200 px
            win.resize(1024, height)  # floor gives way to 140 under 600
            pump(qapp, 0.5)
        assert win.height() == 420
        assert chain.height() < chain.need  # short: the strips scroll
        assert chain.verticalScrollBar().isVisible()
        assert win.views.height() >= 100  # the view keeps its share
        # a laptop at 125 % (566 px) with a taller chain: the strip row
        # first, the settings and log give way (B15 on Windows: it showed
        # 218 of its 272 px while the settings kept 130)
        from meegxer.core.templates import template_pipeline

        win.setStyleSheet("")
        win._load_template("ERP study", template_pipeline("erp"))
        pump(qapp, 0.5)
        win.resize(1093, 566)
        pump(qapp, 0.5)
        assert chain.height() >= chain.need
        assert not chain.verticalScrollBar().isVisible()
        assert win.views.height() >= 100
        # tall (the view's 200 px floor), then as short as it goes in one
        # step: Windows reads the least height as a drag begins, and the
        # first drag stopped at the tall floor's (B15 on Windows: 426, then
        # 366 on a second drag)
        win.resize(1093, 900)
        pump(qapp, 0.5)
        assert win.signal_panel.height() >= 200  # kept on a tall window,
        tall = win.minimumHeight()  # though not as the window's least
        win.resize(1093, 300)
        pump(qapp, 0.5)
        layout = win.layout()
        assert layout is not None
        assert win.height() == tall == layout.totalMinimumSize().height()
        assert win.signal_panel.height() >= 140
    finally:
        win.close()
