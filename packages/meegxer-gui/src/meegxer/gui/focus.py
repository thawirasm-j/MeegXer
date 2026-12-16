"""A visible focus mark for keyboard users only (WCAG 2.2: 2.4.7 Focus
Visible): like a browser's ``:focus-visible``, a widget reached from the
keyboard (Tab, arrow keys, a shortcut) is marked; one clicked with the mouse
is not, so the window does not light up whatever was last clicked.

The mark is the dynamic property ``focusvisible``, which the stylesheet
selects (``QPushButton[focusvisible="true"]``, ``theme.stylesheet``) and a
strip paints as a ring (``chain.StripWidget``)."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QFocusEvent
from PySide6.QtWidgets import QApplication, QWidget

PROPERTY = "focusvisible"

# focus that leaves for a menu or another window comes back to the same
# widget: it keeps its mark (Enter on Add strip, then Esc, still shows where
# the keyboard is)
_KEEP = (
    Qt.FocusReason.PopupFocusReason,
    Qt.FocusReason.ActiveWindowFocusReason,
)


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


class FocusVisible(QObject):
    """Application-wide event filter that marks keyboard focus."""

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        kind = event.type()
        if (
            kind in (QEvent.Type.FocusIn, QEvent.Type.FocusOut)
            and isinstance(obj, QWidget)
            and isinstance(event, QFocusEvent)
        ):
            reason = event.reason()
            if reason not in _KEEP:
                on = (
                    kind == QEvent.Type.FocusIn
                    and reason != Qt.FocusReason.MouseFocusReason
                )
                mark(obj, on)
        return False


def install(app: QApplication) -> None:
    """Install the filter once on ``app``."""
    if getattr(app, "_meegxer_focus", None) is None:
        watcher = FocusVisible(app)
        app.installEventFilter(watcher)
        app._meegxer_focus = watcher  # type: ignore[attr-defined]
