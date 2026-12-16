"""Names a screen reader says (WCAG 2.2: 4.1.2 Name, Role, Value).

A button with text is named by its text, but a field set beside a label is
not: Qt links a form's label to its field (its buddy) without making the
label the field's name, so a screen reader says only "spin box". These
helpers give each field its label's words."""

from __future__ import annotations

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QFormLayout,
    QLabel,
    QWidget,
)


def plain(text: str) -> str:
    """A label's words: no markup, no "&" shortcut marks, no trailing colon."""
    text = re.sub(r"<[^>]+>", "", text).replace("&&", "\0").replace("&", "")
    return text.replace("\0", "&").strip().rstrip(":").strip()


def name(widget: QWidget, text: str) -> None:
    """Name ``widget`` (and a spin box's own text field, which takes the
    keyboard in its place); a field holding several controls names those
    still unnamed."""
    text = plain(text)
    if not text:
        return
    targets = [widget]
    if widget.focusPolicy() == Qt.FocusPolicy.NoFocus:  # a holder of controls
        targets = [
            w
            for w in widget.findChildren(QWidget)
            if w.focusPolicy() != Qt.FocusPolicy.NoFocus and not w.accessibleName()
        ]
    for target in targets:
        target.setAccessibleName(text)
        if isinstance(target, QAbstractSpinBox):
            edit = target.lineEdit()
            if edit is not None:
                edit.setAccessibleName(text)


def name_form(form: QFormLayout) -> None:
    """Each field of ``form`` named by the label on its row."""
    for row in range(form.rowCount()):
        label = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
        field = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
        said = label.widget() if label is not None else None
        widget = field.widget() if field is not None else None
        if isinstance(said, QLabel) and widget is not None:
            name(widget, said.text())


def name_forms(root: QWidget) -> None:
    """Every form under ``root``."""
    for form in root.findChildren(QFormLayout):
        name_form(form)
