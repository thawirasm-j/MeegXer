"""The chain from the keyboard (WCAG 2.2: 2.1.1 Keyboard, 2.4.7 Focus
Visible): Tab reaches every strip and probe tap, the arrow keys walk the
chain, Enter or Space selects a strip, Delete removes it, a tap is shown or
made Main, and the keyboard's place is marked (a click's is not)."""

import subprocess
import time
from collections.abc import Iterator

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QWidget


def _settle(qapp: QApplication, seconds: float = 0.3) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qapp.processEvents()


def _delete(qapp: QApplication, widget: QWidget) -> None:
    """Delete a closed window now: a closed one stays alive, and each one
    alive makes every later restyle slower (a settings test that changes
    the theme took 1 s longer for each window these tests left)."""
    widget.deleteLater()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()


@pytest.fixture
def win(
    qapp: QApplication, daemon: tuple[str, subprocess.Popen[bytes]]
) -> Iterator[object]:
    from meegxer.gui.connection import DaemonLink
    from meegxer.gui.main_window import MainWindow

    control, _ = daemon
    window = MainWindow(DaemonLink(control))
    try:
        window.show()
        window.activateWindow()
        _settle(qapp, 0.5)
        yield window
    finally:
        window.close()
        _delete(qapp, window)


def _strip(win: object, strip_id: str) -> QWidget:
    from meegxer.gui.chain import StripWidget

    chain = win.chain  # type: ignore[attr-defined]
    strip: QWidget = next(w for w in chain.findChildren(StripWidget)
                          if w.strip_id == strip_id and w.isVisible())  # fmt: skip
    return strip


def _focus() -> QWidget:
    focus = QApplication.focusWidget()
    assert focus is not None
    return focus


def _press(
    key: Qt.Key, mods: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier
) -> None:
    """A key pressed where the keyboard is."""
    QTest.keyClick(_focus(), key, mods)


def _focused_key(win: object) -> tuple[str, str] | None:
    focus = QApplication.focusWidget()
    ring = win.chain._ring  # type: ignore[attr-defined]
    return next((k for k, w in ring if w is focus), None)


def test_focus_is_marked_from_the_keyboard_not_the_mouse(qapp: QApplication) -> None:
    from meegxer.gui.focus import install, visible

    install(qapp)
    install(qapp)  # once only
    host = QWidget()
    a, b = QPushButton("a", host), QPushButton("b", host)
    host.show()
    host.activateWindow()
    QTest.mouseClick(b, Qt.MouseButton.LeftButton)
    qapp.processEvents()
    assert not visible(a) and not visible(b)
    a.setFocus(Qt.FocusReason.TabFocusReason)
    qapp.processEvents()
    assert visible(a)
    QTest.mouseClick(b, Qt.MouseButton.LeftButton)
    qapp.processEvents()
    assert not visible(a) and not visible(b)
    a.setFocus(Qt.FocusReason.ShortcutFocusReason)
    qapp.processEvents()
    assert visible(a)
    host.close()
    _delete(qapp, host)


@pytest.mark.own_process  # restyles the whole application
def test_a_focused_button_is_drawn_inverted(qapp: QApplication) -> None:
    """Every theme: the button the keyboard is on is filled with the text
    colour (WCAG 2.4.7), whatever it was before."""
    from meegxer.gui.focus import install
    from meegxer.gui.theme import BUILTIN, load_theme, stylesheet

    install(qapp)
    for name in BUILTIN:
        theme = load_theme(name)
        qapp.setStyleSheet(stylesheet(theme))
        host = QWidget()
        button, other = QPushButton("Stop", host), QPushButton("x", host)
        other.move(0, 60)
        host.resize(200, 120)
        host.show()
        QTest.mouseClick(other, Qt.MouseButton.LeftButton)
        qapp.processEvents()
        corner = button.grab().toImage().pixelColor(4, button.height() // 2)
        assert corner != QColor(theme.text), name
        button.setFocus(Qt.FocusReason.TabFocusReason)
        qapp.processEvents()
        corner = button.grab().toImage().pixelColor(4, button.height() // 2)
        assert corner == QColor(theme.text), name
        host.close()
        _delete(qapp, host)
    qapp.setStyleSheet("")


def test_arrow_keys_walk_the_strips_and_taps(qapp: QApplication, win: object) -> None:
    ring = [k for k, _ in win.chain._ring]  # type: ignore[attr-defined]
    strips = [k for k in ring if k[0] == "strip"]
    assert len(strips) == len(win.doc.strips)  # type: ignore[attr-defined]
    assert any(k[0] == "tap" for k in ring)
    first = _strip(win, "input")
    first.setFocus(Qt.FocusReason.TabFocusReason)
    qapp.processEvents()
    seen = [_focused_key(win)]
    for _ in ring[1:]:
        _press(Qt.Key.Key_Right)
        seen.append(_focused_key(win))
    assert seen == ring  # strip, its tap, the next strip, …
    _press(Qt.Key.Key_Right)  # stops at the end
    assert _focused_key(win) == ring[-1]
    _press(Qt.Key.Key_Home)
    assert _focused_key(win) == ring[0]
    _press(Qt.Key.Key_End)
    assert _focused_key(win) == ring[-1]
    _press(Qt.Key.Key_Left)
    assert _focused_key(win) == ring[-2]


def test_tab_reaches_a_strip_and_marks_it(qapp: QApplication, win: object) -> None:
    from meegxer.gui.focus import visible

    QTest.mouseClick(_strip(win, "input"), Qt.MouseButton.LeftButton,
                     pos=QPoint(20, 60))  # fmt: skip
    _settle(qapp)
    assert _focused_key(win) == ("strip", "input")  # clicked: focused, not marked
    assert not visible(_strip(win, "input"))
    seen: list[tuple[str, str]] = []
    for _ in range(60):  # through the input card's own controls
        _press(Qt.Key.Key_Tab)
        key = _focused_key(win)
        if key is not None:
            seen.append(key)
        if key == ("strip", "iirfilter1"):
            break
    assert ("strip", "iirfilter1") in seen
    strip = _strip(win, "iirfilter1")
    assert visible(strip)
    ring = QColor(win.theme.text)  # type: ignore[attr-defined]
    image = strip.grab().toImage()
    assert image.pixelColor(4, strip.height() // 2) == ring  # the drawn ring


def test_enter_and_space_select_a_strip_and_keep_the_keyboard_there(
    qapp: QApplication, win: object
) -> None:
    from meegxer.gui.focus import visible

    _strip(win, "iirfilter1").setFocus(Qt.FocusReason.TabFocusReason)
    _press(Qt.Key.Key_Return)
    _settle(qapp)
    assert win.selected == "iirfilter1"  # type: ignore[attr-defined]
    # the chain was rebuilt: the keyboard is on the new strip, still marked
    assert _focused_key(win) == ("strip", "iirfilter1")
    assert visible(_focus())
    _press(Qt.Key.Key_Right)
    _press(Qt.Key.Key_Right)
    key = _focused_key(win)
    assert key is not None and key[0] == "strip"
    _press(Qt.Key.Key_Space)
    _settle(qapp)
    assert win.selected == key[1]  # type: ignore[attr-defined]
    # Space on a strip selects it: the window's Space (start) is not pressed
    assert not win.running  # type: ignore[attr-defined]
    assert win.offline_state not in ("running", "review")  # type: ignore[attr-defined]


def test_delete_removes_a_strip_and_moves_to_the_one_before(
    qapp: QApplication, win: object
) -> None:
    ids = [s.id for s in win.doc.strips]  # type: ignore[attr-defined]
    victim = ids[2]
    _strip(win, victim).setFocus(Qt.FocusReason.TabFocusReason)
    _press(Qt.Key.Key_Delete)
    _settle(qapp)
    assert victim not in [s.id for s in win.doc.strips]  # type: ignore[attr-defined]
    assert _focused_key(win) == ("strip", ids[1])
    # the input stays
    _strip(win, "input").setFocus(Qt.FocusReason.TabFocusReason)
    _press(Qt.Key.Key_Delete)
    _settle(qapp)
    assert win.doc.strips[0].id == "input"  # type: ignore[attr-defined]
    assert len(win.doc.strips) == len(ids) - 1  # type: ignore[attr-defined]


def test_a_tap_is_shown_or_made_main_from_the_keyboard(
    qapp: QApplication, win: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    chain = win.chain  # type: ignore[attr-defined]
    taps = [(k, w) for k, w in chain._ring if k[0] == "tap"]
    (_, of), tap = taps[0]
    clicks: list[tuple[str, bool]] = []
    chain.tap_clicked.connect(lambda sid, main: clicks.append((sid, main)))
    tap.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(tap, Qt.Key.Key_Return)
    _settle(qapp)
    assert clicks[-1] == (of, False)
    _press(Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    _settle(qapp)
    assert clicks[-1] == (of, True)
    assert _focused_key(win) == ("tap", of)  # rebuilt, still on the tap
