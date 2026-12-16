"""A visible focus mark for keyboard users only (WCAG 2.2: 2.4.7 Focus
Visible): like a browser's ``:focus-visible``, a widget reached from the
keyboard (Tab, arrow keys, a shortcut) is marked; one clicked with the mouse
is not, so the window does not light up whatever was last clicked.

The mark is the dynamic property ``focusvisible``, which the stylesheet
selects (``QPushButton[focusvisible="true"]``, ``theme.stylesheet``) and a
strip paints as a ring (``chain.StripWidget``).

It follows ``QApplication.focusChanged``, which fires only when the focus
moves: an application-wide event filter would see every event of every
widget, and slowed the window (and its tests) by half."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QWidget

PROPERTY = "focusvisible"


def visible(widget: QWidget) -> bool:
    """Whether ``widget`` shows the keyboard focus mark."""
    return bool(widget.property(PROPERTY))


def mark(widget: QWidget, on: bool) -> None:
    """Show or hide the mark; the stylesheet reads the property again."""
    if visible(widget) == on:
        return
    widget.setProperty(PROPERTY, on)
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def _changed(old: QWidget | None, new: QWidget | None) -> None:
    """Focus moved inside the application: a mouse button held down means a
    click put it there. From or to nothing (a menu, another window), the
    widget keeps its mark: Enter on Add strip, then Esc, still shows where
    the keyboard is."""
    if old is None or new is None:
        return
    mark(old, False)
    mark(new, QGuiApplication.mouseButtons() == Qt.MouseButton.NoButton)


def install(app: QApplication) -> None:
    """Follow the focus once on ``app``."""
    if not getattr(app, "_meegxer_focus", False):
        app.focusChanged.connect(_changed)
        app._meegxer_focus = True  # type: ignore[attr-defined]
