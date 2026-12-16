"""What a screen reader says (WCAG 2.2: 4.1.2 Name, Role, Value): every
control the keyboard reaches has a name in words, a symbol button says what
it does, a field says its label, and a strip says its name, its place in the
chain, its state and its settings."""

import re
import subprocess
import time
from collections.abc import Iterator

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QAccessible
from PySide6.QtWidgets import QApplication, QComboBox, QWidget


def _settle(qapp: QApplication, seconds: float = 0.3) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qapp.processEvents()


def said(widget: QWidget) -> str:
    """The name the platform's accessibility layer gives a screen reader."""
    iface = QAccessible.queryAccessibleInterface(widget)
    return iface.text(QAccessible.Text.Name) if iface is not None else ""


def unnamed(root: QWidget, *, shown_only: bool = True) -> list[str]:
    """The keyboard-reachable widgets under ``root`` named without a word."""
    out = []
    for w in root.findChildren(QWidget):
        if w.focusPolicy() == Qt.FocusPolicy.NoFocus:
            continue
        if (shown_only and not w.isVisible()) or w.isHidden():
            continue
        if w.window() is not root.window():  # a combo box's pop-up list
            continue
        # a combo box on Linux gives its value as its name (its label goes by
        # a relation); on Windows and macOS only the name set on it, so every
        # platform asks for that one
        spoken = w.accessibleName() if isinstance(w, QComboBox) else said(w)
        if not re.search(r"[^\W\d_]", spoken):  # a letter, in any script
            parent = w.parentWidget()
            out.append(f"{type(w).__name__} in {type(parent).__name__}: "
                       f"{said(w)!r} {w.toolTip()[:40]!r}")  # fmt: skip
    return out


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
        window.resize(1440, 860)
        window.show()
        _settle(qapp, 0.5)
        yield window
    finally:
        window.close()
        _delete(qapp, window)


def test_every_control_in_the_window_has_a_name(
    qapp: QApplication, win: object
) -> None:
    win.set_advanced(True)  # type: ignore[attr-defined]
    _settle(qapp)
    missing: set[str] = set()
    for strip in [s.id for s in win.doc.strips]:  # type: ignore[attr-defined]
        win.select(strip)  # type: ignore[attr-defined]  # its settings shown
        _settle(qapp)
        missing.update(unnamed(win))  # type: ignore[arg-type]
    assert not missing, sorted(missing)


def test_every_setting_has_a_name(qapp: QApplication) -> None:
    from meegxer.core import settings as core_settings
    from meegxer.gui.settings_dialog import SettingsDialog
    from meegxer.gui.theme import load_theme

    def plugins(args: list[str]) -> tuple[int, str, str]:
        return 0, "[]", ""

    dialog = SettingsDialog(core_settings.defaults(), load_theme("dark"),
                            plugins=plugins)  # fmt: skip
    try:
        assert not unnamed(dialog, shown_only=False)
    finally:
        _delete(qapp, dialog)


def test_a_strip_says_its_name_place_state_and_settings(
    qapp: QApplication, win: object
) -> None:
    from meegxer.gui.chain import StripWidget

    strips = {w.strip_id: w for w in win.chain.findChildren(StripWidget)  # type: ignore[attr-defined]
              if w.isVisible()}  # fmt: skip
    n = len(win.doc.strips)  # type: ignore[attr-defined]
    hp = strips["iirfilter1"]
    assert said(hp) == f"High-pass, preprocessing strip, 2 of {n}"
    description = hp.accessibleDescription()
    assert description.startswith("stopped")  # the LED's colour, in words
    assert "Low cut-off: 1 Hz" in description
    assert said(strips["input"]).startswith("Input, input strip, 1 of")
    win.select("iirfilter1")  # type: ignore[attr-defined]
    _settle(qapp)
    hp = next(w for w in win.chain.findChildren(StripWidget)  # type: ignore[attr-defined]
              if w.strip_id == "iirfilter1" and w.isVisible())  # fmt: skip
    assert "selected" in hp.accessibleDescription().split("; ")
    names = {said(w) for w in hp.findChildren(QWidget)}
    assert "Remove High-pass" in names  # the ✕
    taps = {said(w) for _, w in win.chain._ring}  # type: ignore[attr-defined]
    assert "Probe tap after High-pass" in taps


def test_symbol_buttons_say_what_they_do(qapp: QApplication, win: object) -> None:
    from meegxer.gui.theme import load_theme

    names = {said(w) for w in win.findChildren(QWidget)}  # type: ignore[attr-defined]
    assert {"Undo", "Redo", "Settings", "About MeegXer"} <= names
    win.apply_theme(load_theme("dark"))  # type: ignore[attr-defined]
    assert said(win.theme_btn) == "Switch to a light theme"  # type: ignore[attr-defined]
    win.apply_theme(load_theme("light"))  # type: ignore[attr-defined]
    assert said(win.theme_btn) == "Switch to a dark theme"  # type: ignore[attr-defined]


def test_a_label_becomes_a_fields_name(qapp: QApplication) -> None:
    from PySide6.QtWidgets import QFormLayout, QLabel, QSpinBox

    from meegxer.gui.accessible import name_forms, plain

    assert plain("&Save:") == "Save"
    assert plain("<b>Low</b> cut-off") == "Low cut-off"
    assert plain("Fish && chips") == "Fish & chips"
    host = QWidget()
    form = QFormLayout(host)
    spin = QSpinBox()
    form.addRow(QLabel("Order:"), spin)
    name_forms(host)
    assert said(spin) == "Order"
    edit = spin.lineEdit()  # takes the keyboard in the spin box's place
    assert edit is not None and said(edit) == "Order"
    _delete(qapp, host)
