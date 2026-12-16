"""The chain of strips: Input strip, processor and sink strips, taps and gaps.

One chain on one thick line, the signal (docs/RAILS.md). Every strip sits on it in
order; a feature strip passes the signal on unchanged. Above the strips, thinner
parallel rails show what else travels with the signal: each feature strip starts
a rail named after it, the input's events start the Events rail, and the strips
that read a rail (an output, a classifier, CSP) draw from it. A rail ends at its
last reader, and rails share rows where they do not overlap, so the band stays
low. Each strip's top band, shape and label give its group: ■ input,
● preprocessing, ◆ feature extraction, ▶ output.
"""

from __future__ import annotations

import contextlib
from typing import Any

from PySide6.QtCore import (
    QEvent,
    QMimeData,
    QPoint,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QCursor,
    QDrag,
    QFont,
    QFontMetrics,
    QHelpEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from meegxer.gui.focus import mark as mark_focus
from meegxer.gui.focus import visible as focus_visible
from meegxer.gui.labels import param_label
from meegxer.gui.names import badge, title
from meegxer.gui.pipeline_doc import PipelineDoc, Rail, StripNode
from meegxer.gui.plain import tip as plain_tip
from meegxer.gui.theme import FOCUSED, Theme, focus_button

MIME = "application/x-meegxer-strip"
STRIP_WIDTH = 158  # at the reference text size (10 pt; see strip_width)
_ALPHABET = "abcdefghijklmnopqrstuvwxyz"
_REF_ALPHABET = 181  # px the alphabet takes at 10 pt on the reference font
TAP_STATES = ("off", "comparison", "main")
RAIL_Y = 26  # the signal line's height in the chain, px below the strips' top
SIGNAL_WIDTH = 6  # the signal is the thick main line
GAP_WIDTH = 34  # between two strips
CHAIN_MIN_HEIGHT = 110  # the strip row on a short window: it scrolls (B15)
LANE_H = 15  # rows of the parallel rails above the strips
TOP = 6  # margin above the rails
PORT = 22  # a strip reads a rail near its left edge, writes near its right
LOWER = 52  # feature and output strips sit this far below the others
TAP_SIZE = 22
GROUP_LABELS = {
    "input": "■ INPUT",
    "preprocess": "● PREPROCESSING",
    "features": "◆ FEATURES",
    "output": "▶ OUTPUT",
}


def spoken_status(status: str) -> str:
    """A strip's status as a screen reader says it ("needs-refit": "needs
    refit"); the LED shows it only by colour."""
    return status.replace("-", " ")


def _led(color: str, size: int = 10) -> QLabel:
    led = QLabel()
    led.setFixedSize(size, size)
    led.setStyleSheet(f"background: {color}; border-radius: {size // 2}px;")
    return led


def strip_width(fm: QFontMetrics, size: int | str = 100, points: float = 10.0) -> int:
    """A strip's width (Settings -> Appearance, ``appearance.strip_width``):
    ``size`` percent of 158 px at the reference text size, grown with the text
    size (``points``, 10 at 100 %; B16), or with ``"text"`` in proportion to
    the font it is drawn in, so it also grows with a wider font (Windows draws
    the same point size wider)."""
    if size == "text":
        return round(STRIP_WIDTH * fm.horizontalAdvance(_ALPHABET) / _REF_ALPHABET)
    text = max(1.0, points / 10.0) if points > 0 else 1.0
    return round(STRIP_WIDTH * int(size) / 100 * text)


class ElidedLabel(QLabel):
    """One line of text that ends in "…" when the label is narrower than it,
    at whatever width the layout gives it (fonts differ between platforms, so
    a width worked out beforehand would clip on some)."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.full_text = text
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self.setText(self.fontMetrics().elidedText(
            self.full_text, Qt.TextElideMode.ElideRight, self.width()))  # fmt: skip


def wrap_text(fm: QFontMetrics, text: str, width: int, lines: int = 2) -> str:
    """``text`` on at most ``lines`` lines of ``width`` pixels, broken between
    words (after a comma too); the last line ends in "…" if the rest does
    not fit. A strip's name or a long value reads whole where it can."""
    words = text.replace(",", ", ").replace(",  ", ", ").split(" ")
    out: list[str] = []
    line = ""
    for i, word in enumerate(words):
        candidate = f"{line} {word}".strip()
        if fm.horizontalAdvance(candidate) <= width or not line:
            line = candidate
            continue
        out.append(fm.elidedText(line, Qt.TextElideMode.ElideRight, width))
        if len(out) == lines - 1:  # the last line takes the rest, elided
            rest = " ".join(words[i:])
            out.append(fm.elidedText(rest, Qt.TextElideMode.ElideRight, width))
            return "\n".join(out)
        line = word
    out.append(fm.elidedText(line, Qt.TextElideMode.ElideRight, width))
    return "\n".join(out[:lines])


def fit_width(fm: QFontMetrics, text: str, lines: int = 2) -> int:
    """The least width at which ``text`` reads whole on ``lines`` lines
    (``wrap_text`` cuts no word and adds no "…"); never under its longest
    word."""
    low = max((fm.horizontalAdvance(w) for w in text.split()), default=0)
    high = max(low, fm.horizontalAdvance(text))
    while low < high:  # wider never needs more lines: halve the range
        mid = (low + high) // 2
        if "…" in wrap_text(fm, text, mid, lines):
            low = mid + 1
        else:
            high = mid
    return low


class WrapLabel(QLabel):
    """Text on up to ``lines`` lines at whatever width the layout gives it,
    broken between words, the last line ending in "…" if the rest does not
    fit (``wrap_text``); the whole text is its tooltip's."""

    def __init__(self, text: str, width: int, name: str = "", lines: int = 2) -> None:
        super().__init__(text)
        self.setTextFormat(Qt.TextFormat.PlainText)  # values from files: as written
        self.setObjectName(name)  # before measuring: "title" is bold
        self.full_text, self.lines = text, lines
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.ensurePolished()  # wrapped now at the width it will about get, so
        # the strip asks for the height of every line from the start
        self.setText(wrap_text(self.fontMetrics(), text, width, lines))

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        shown = wrap_text(self.fontMetrics(), self.full_text, self.width(), self.lines)
        if shown != self.text():
            self.setText(shown)


class StripWidget(QFrame):
    """One node: title, status LED, the parameters chosen for the strip."""

    clicked = Signal(str)
    remove_requested = Signal(str)
    calibrate_requested = Signal(str)

    def __init__(
        self,
        doc: PipelineDoc,
        strip: StripNode,
        theme: Theme,
        *,
        status: str,
        advanced: bool,
        selected: bool,
        size: int | str = 100,
    ) -> None:
        super().__init__()
        self.strip_id = strip.id
        self._press: QPoint | None = None
        self._ring = theme.text  # the keyboard focus ring (paintEvent)
        self.setObjectName("strip")
        # Tab and a click reach the strip; the chain's keys act on it
        # (ChainView.eventFilter)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.ensurePolished()  # the text size the stylesheet sets
        self.strip_width = strip_width(
            self.fontMetrics(), size, self.font().pointSizeF()
        )
        self.setFixedWidth(self.strip_width)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        problem = doc.incompatibility(strip)
        bg = theme.incompatible if problem else theme.surface
        border = (
            theme.incompatible_border
            if problem
            else theme.accent
            if selected
            else theme.border
        )
        group = doc.group(strip)
        band = theme.group_color(group)
        self.setStyleSheet(
            f"QFrame#strip {{ background: {bg}; border: {2 if selected else 1}px "
            f"solid {border}; border-top: 4px solid {band}; border-radius: 8px; }}"
        )
        manifest = doc.manifest(strip)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 8)
        lay.setSpacing(3)
        text = GROUP_LABELS[group]
        if doc.is_custom(strip):  # "● CUSTOM PREPROCESSING"
            text = f"{text[:2]}CUSTOM {text[2:]}"
        label = ElidedLabel(text)  # "● CUSTOM PREPROCESSING" is wide on Windows
        label.setObjectName("group")
        label.setStyleSheet(
            f"color: {band}; font-size: 7pt; font-weight: 700; letter-spacing: 1px;"
        )
        lay.addWidget(label)

        head = QHBoxLayout()
        led = _led(theme.status_color(status))
        led.setAccessibleName(f"status: {spoken_status(status)}")
        head.addWidget(led)
        full = (
            "Input" if manifest["role"] == "source" else title(strip.node, strip.params)
        )
        close_room = 30 if manifest["role"] != "source" else 0  # LED, ✕, spacing
        name = WrapLabel(full, self.strip_width - 24 - 22 - close_room, "title")
        name.setToolTip(plain_tip(full))
        head.addWidget(name, 1)
        if manifest["role"] != "source":
            close = QToolButton()
            close.setText("✕")
            close.setToolTip("Remove this strip")
            close.setAccessibleName(f"Remove {full}")
            close.setStyleSheet(
                "QToolButton { border: none; padding: 0 2px; background: transparent; }"
                + focus_button(theme)
            )
            close.clicked.connect(lambda: self.remove_requested.emit(self.strip_id))
            head.addWidget(close)
        lay.addLayout(head)
        # never so narrow that the name is cut (B16: Windows draws the same
        # point size wider, and its ✕ and spacing take more room): the
        # name's least width is what reads it whole on its two lines, and
        # the strip is at least what its layout then needs, measured with
        # the stylesheet's fonts (children are polished only when shown,
        # unless asked now)
        for child in self.findChildren(QWidget):
            child.ensurePolished()
        least = fit_width(name.fontMetrics(), full) + 4
        name.setMinimumWidth(least)
        needed = self.minimumSizeHint().width()
        if needed > self.strip_width:
            self.strip_width = needed
            self.setFixedWidth(self.strip_width)
            name.setText(wrap_text(name.fontMetrics(), full, least))

        if advanced:  # the id is for pipeline files and the command line
            sub = ElidedLabel(strip.id)
            sub.setObjectName("muted")
            lay.addWidget(sub)
        missing = doc.input_missing() if manifest["role"] == "source" else None
        note = problem or missing or badge(strip.node, strip.params, doc.mode)
        if not problem and strip.channel_types and strip.channel_types != ["eeg"]:
            types = "+".join(t.upper() for t in strip.channel_types)
            note = f"{note} · {types}" if note else types
        if status == "armed":  # an action sink acting: plain to see (rule 9)
            note = "ARMED · Esc disarms"
        if note:
            chip = QLabel(note)
            chip.setWordWrap(True)  # a problem is read in full, on two lines if need be
            colour = (theme.incompatible_border if problem or missing
                      else theme.status_color("armed") if status == "armed"
                      else theme.text_muted)  # fmt: skip
            chip.setStyleSheet(f"color: {colour}; font-size: 8pt; font-weight: 600;")
            lay.addWidget(chip)
        if manifest["role"] == "source" and doc.input_summary and not missing:
            summary = QLabel(doc.input_summary)  # what was read: 32 ch · 250 Hz …
            summary.setObjectName("muted")
            summary.setWordWrap(True)
            lay.addWidget(summary)
        lay.addSpacing(4)
        width = self.strip_width - 24  # inside the margins (10 + 10) and border
        gap = 4  # between a name and its value
        for pname in doc.shown_params(strip, advanced):
            pretty = param_label(pname)
            text = doc.format_param(strip, pname)
            key, value = QLabel(), QLabel()
            key.setObjectName("muted")
            key.ensurePolished()  # measure both in the fonts they are drawn in
            value.ensurePolished()
            fm = value.fontMetrics()
            needed = key.fontMetrics().horizontalAdvance(pretty) + gap
            if needed + fm.horizontalAdvance(text) <= width:  # both on one line
                key = ElidedLabel(pretty)  # a pixel short still shows "…"
                key.setObjectName("muted")
                value.setText(text)
                row = QHBoxLayout()
                row.setSpacing(gap)
                row.addWidget(key, 1)
                row.addWidget(value)
                lay.addLayout(row)
            else:  # the value under its name, each on up to two lines
                key = WrapLabel(pretty, width - 4, "muted")
                value = WrapLabel(text, width - 4)
                value.setAlignment(Qt.AlignmentFlag.AlignRight)
                lay.addWidget(key)
                lay.addWidget(value)
            key.setToolTip(plain_tip(f"{pretty}: {text}"))
            value.setToolTip(plain_tip(f"{pretty}: {text}"))
        lay.addStretch(1)
        if manifest.get("requires_fit") and doc.mode == "live":
            calib = QPushButton("Calibrate")
            calib.clicked.connect(lambda: self.calibrate_requested.emit(self.strip_id))
            lay.addWidget(calib)
        elif manifest.get("requires_fit"):
            fit_note = QLabel("fits on the whole recording")
            fit_note.setObjectName("muted")
            fit_note.setWordWrap(True)  # a strip is narrower than the note
            lay.addWidget(fit_note)
        if problem:
            self.setToolTip(
                f"{problem}: this strip cannot run in "
                f"{doc.mode} mode; the pipeline will not start."
            )
        # what a screen reader says (WCAG 4.1.2): the name, its group (the
        # chain adds its place), then its state and settings
        word = GROUP_LABELS[group][2:].lower()
        if doc.is_custom(strip):
            word = f"custom {word}"
        self.setAccessibleName(f"{full}, {word} strip")
        said = [spoken_status(status)] + (["selected"] if selected else [])
        if problem:
            said.append(f"{problem}: cannot run in {doc.mode} mode")
        elif note:
            said.append(note)
        if manifest["role"] == "source" and doc.input_summary and not missing:
            said.append(doc.input_summary)
        said += [
            f"{param_label(p)}: {doc.format_param(strip, p)}"
            for p in doc.shown_params(strip, advanced)
        ]
        self.setAccessibleDescription("; ".join(said))

    def paintEvent(self, event: Any) -> None:
        """The frame, then, while the keyboard is on the strip, a 2 px ring
        in the text colour inside its border (apart from the accent border
        that marks the selected strip)."""
        super().paintEvent(event)
        if not focus_visible(self):
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(self._ring), 2)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        # inside the border (4 px band on top) and outside the content margins
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(4, 7, -4, -4), 5, 5)
        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._press is None or self.objectName() == "input":
            return
        if (event.position().toPoint() - self._press).manhattanLength() < 8:
            return
        self._press = None
        mime = QMimeData()
        mime.setData(MIME, self.strip_id.encode())
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(self.grab())
        drag.exec(Qt.DropAction.MoveAction)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._press is not None:
            self.clicked.emit(self.strip_id)
        self._press = None
        super().mouseReleaseEvent(event)


class InputStrip(StripWidget):
    """The source strip: picks the input and, with it, live or offline."""

    source_changed = Signal(str)
    mode_toggled = Signal()
    recording_requested = Signal()

    def __init__(
        self,
        doc: PipelineDoc,
        strip: StripNode,
        theme: Theme,
        *,
        status: str,
        advanced: bool,
        selected: bool,
        size: int | str = 100,
    ) -> None:
        super().__init__(doc, strip, theme, status=status, advanced=advanced,
                         selected=selected, size=size)  # fmt: skip
        self.setObjectName("input")
        self.setStyleSheet(self.styleSheet().replace("QFrame#strip", "QFrame#input"))
        lay = self.layout()
        assert isinstance(lay, QVBoxLayout)
        combo = QComboBox()
        combo.setAccessibleName("Input source")
        for m in doc.sources():
            combo.addItem(title(m["name"]), m["name"])
        combo.setCurrentIndex(combo.findData(strip.node))
        combo.currentIndexChanged.connect(
            lambda _: self.source_changed.emit(combo.currentData())
        )
        lay.insertWidget(1, combo)
        mode = QPushButton("● LIVE" if doc.mode == "live" else "◼ OFFLINE")
        mode.setCheckable(True)
        mode.setChecked(doc.mode == "live")
        mode.setEnabled(not doc.mode_is_fixed())
        mode.setToolTip(
            "LSL input is always live"
            if doc.mode_is_fixed()
            else "Play this input live, or process it offline"
        )
        mode.clicked.connect(self.mode_toggled)
        lay.insertWidget(2, mode)
        rec = QPushButton("Recording…" + (" ●" if strip.recording else ""))
        rec.setToolTip(
            "Channel names, types, bad channels, positions and events"
            + (" (edited)" if strip.recording else "")
        )
        rec.clicked.connect(self.recording_requested)
        lay.addWidget(rec)
        # never so narrow that the input's name or a button is cut (B16 on
        # Windows at strip width 50 and text 150 %: "BIDS re", "OFFLIN"):
        # the combo shows its input whole, and the strip is at least what
        # its layout then needs
        combo.ensurePolished()
        combo.setMinimumContentsLength(len(combo.currentText()))
        for child in (mode, rec):
            child.ensurePolished()
        needed = self.minimumSizeHint().width()
        if needed > self.strip_width:
            self.strip_width = needed
            self.setFixedWidth(self.strip_width)


def _focusable(widget: QWidget) -> list[QWidget]:
    """The children of a strip that take the keyboard, in order."""
    return [
        w
        for w in widget.findChildren(QWidget)
        if w.focusPolicy() != Qt.FocusPolicy.NoFocus
    ]


def menu_point(anchor: QWidget) -> QPoint:
    """Where a menu opened by a button goes: at the pointer while it is on the
    button (a click), otherwise at the button's centre (a key press)."""
    pointer = QCursor.pos()
    if anchor.rect().contains(anchor.mapFromGlobal(pointer)):
        return pointer
    return anchor.mapToGlobal(anchor.rect().center())


class Gap(QWidget):
    """Between two strips: the signal line, a probe tap and an insert button."""

    insert_requested = Signal(int)
    moved_here = Signal(str, int)
    tap_clicked = Signal(str, bool)  # strip id, make main

    def __init__(
        self,
        index: int,
        theme: Theme,
        tap_of: str | None,
        tap_state: str,
        after: str = "",
    ) -> None:
        super().__init__()
        self.index = index
        self.theme = theme
        self.rail = signal_colour(theme)
        self.setAcceptDrops(True)
        self.setFixedWidth(GAP_WIDTH)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, RAIL_Y - TAP_SIZE // 2, 0, 0)
        lay.setSpacing(4)
        self.tap: QToolButton | None = None  # the probe tap, reached by keys
        if tap_of is None:
            lay.addSpacing(TAP_SIZE)
        else:
            tap = QToolButton()  # sits on the rail
            tap.setFixedSize(TAP_SIZE, TAP_SIZE)
            tap.setText({"main": "◆", "comparison": "◆", "off": "◇"}[tap_state])
            colour = {
                "main": theme.accent,
                "comparison": theme.text_muted,
                "off": theme.border,
            }[tap_state]
            size = 13 if tap_state == "main" else 10  # pt: px leaves pointSize -1
            tap.setStyleSheet(
                f"QToolButton {{ border: none; background: {theme.background}; "
                f"color: {colour}; font-size: {size}pt; padding: 0; }}"
                # the keyboard on it: a ring, the glyph keeps its state colour
                f"QToolButton{FOCUSED} {{ border: 2px solid {theme.text}; "
                "border-radius: 4px; }"
            )
            tap.setToolTip(
                f"Probe tap after {tap_of} ({tap_state}).\nClick or Enter: show "
                "or hide in the signal view. Right-click or Shift+Enter: make "
                "it Main."
            )
            tap.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            tap.setAccessibleName(f"Probe tap after {after or tap_of}")
            tap.setAccessibleDescription(
                {
                    "main": "Main: shown in the signal view",
                    "comparison": "shown for comparison",
                    "off": "not shown",
                }[tap_state]
                + "; Enter shows or hides it, Shift+Enter makes it Main"
            )
            self.tap = tap
            tap.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            tap.clicked.connect(lambda: self.tap_clicked.emit(tap_of, False))
            tap.customContextMenuRequested.connect(
                lambda _: self.tap_clicked.emit(tap_of, True)
            )
            lay.addWidget(tap, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch(1)
        add = QToolButton()
        add.setText("+")
        add.setToolTip("Insert a strip here")
        add.setAccessibleName(f"Insert a strip after {after}" if after
                              else "Insert a strip here")  # fmt: skip
        add.setStyleSheet(
            f"QToolButton {{ border: 1px dashed {theme.border}; "
            "border-radius: 9px; padding: 0 4px; }" + focus_button(theme)
        )
        add.clicked.connect(lambda: self.insert_requested.emit(self.index))
        lay.addWidget(add, 0, Qt.AlignmentFlag.AlignHCenter)
        self.add_button = add  # the add-strip menu opens at it
        lay.addStretch(1)

    def paintEvent(self, event: Any) -> None:
        """The rail board draws the signal; a gap only lights it up while a
        strip is dragged over it."""
        if self.rail == signal_colour(self.theme):
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(self.rail), SIGNAL_WIDTH)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        painter.setPen(pen)
        painter.drawLine(0, RAIL_Y, self.width(), RAIL_Y)
        painter.end()

    def _line_colour(self, colour: str) -> None:
        self.rail = colour
        self.update()

    def dragEnterEvent(self, event: Any) -> None:
        if event.mimeData().hasFormat(MIME):
            self._line_colour(self.theme.accent)
            event.acceptProposedAction()

    def dragLeaveEvent(self, event: Any) -> None:
        self._line_colour(signal_colour(self.theme))

    def dropEvent(self, event: Any) -> None:
        self._line_colour(signal_colour(self.theme))
        strip_id = bytes(event.mimeData().data(MIME)).decode()
        self.moved_here.emit(strip_id, self.index)
        event.acceptProposedAction()


def signal_colour(theme: Theme) -> str:
    """The signal line: neutral grey, so Signal rails (the ICs) stand apart."""
    return theme.text_muted


def rail_colour(theme: Theme, kind: str) -> str:
    """Events violet, Signal rails (e.g. ICs) in the preprocessing colour,
    feature rails in the feature strips' colour."""
    if kind == "events":
        return "#b18cff" if theme.dark else "#7448c2"
    if kind == "signal":
        return theme.group_color("preprocess")
    return theme.group_color("features")


def _toward_text(
    colour: str, theme: Theme, amount: float = 0.45, alpha: float = 0.5
) -> QColor:
    """A rail's colour moved toward the text colour (whiter on dark themes,
    darker on light ones) and half transparent: its continuation past the
    last reader."""
    a, b = QColor(colour), QColor(theme.text)
    mix = [round(x + (y - x) * amount) for x, y in
           zip((a.red(), a.green(), a.blue()), (b.red(), b.green(), b.blue()),
               strict=True)]  # fmt: skip
    out = QColor(*mix)
    out.setAlphaF(alpha)
    return out


def _head(
    painter: QPainter, colour: QColor, tip: QPointF, ux: float, uy: float
) -> None:
    """An arrowhead at ``tip`` pointing along (ux, uy)."""
    head = QPainterPath(tip)
    head.lineTo(tip - QPointF(7 * ux - 4 * uy, 7 * uy + 4 * ux))
    head.lineTo(tip - QPointF(7 * ux + 4 * uy, 7 * uy - 4 * ux))
    head.closeSubpath()
    painter.fillPath(head, colour)


class Lowered(QWidget):
    """A feature or output strip, set below the signal line: the signal passes
    over it (the rail board draws the signal and the arrows into and out of
    it)."""

    def __init__(self, strip: StripWidget, theme: Theme) -> None:
        super().__init__()
        self.strip = strip
        self.setFixedWidth(strip.strip_width)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, LOWER, 0, 0)
        lay.addWidget(strip)


class RailBoard(QWidget):
    """Holds the chain and paints the parallel rails above it (docs/RAILS.md).

    - A feature strip, set below the signal, gets a down arrow from the signal
      (and from each rail it reads) and an up arrow into the rail it starts,
      whose start is a solid node.
    - An output strip, also below, gets a down arrow from what it reads: the
      signal or a feature rail.
    - Each rail is solid up to its last reader, then runs on, thinner, dashed
      and in a fainter colour, to the end of the chain with an arrow.
    - A strip that needs a rail the chain lacks gets a red dashed arrow."""

    tap_clicked = Signal(str, bool)  # a feature rail or rail output, make main

    def __init__(
        self, doc: PipelineDoc, theme: Theme, taps: dict[str, str] | None = None
    ) -> None:
        super().__init__()
        self.theme = theme
        self.taps = taps or {}
        self.rails, self.needs = doc.rails()
        self.lanes = doc.rail_lanes()
        self.strips: dict[str, QWidget] = {}  # StripWidget (strip_width) by id
        self.lowered = {s.id for s in doc.strips if doc.lowered(s)}
        self.pull_signal = {s.id for s in doc.strips
                            if doc.lowered(s) and doc.reads_signal(s)}  # fmt: skip
        self.font_ = QFont(self.font())
        self.font_.setPointSizeF(max(7.0, self.font_.pointSizeF() * 0.82))
        self.font_.setBold(True)
        self.setMouseTracking(True)

    @property
    def band(self) -> int:
        """Height of the rails above the strips."""
        return TOP + self.lanes * LANE_H + (4 if self.lanes else 0)

    @property
    def signal_y(self) -> float:
        return float(self.band + 2 + RAIL_Y)

    def lane_y(self, lane: int) -> float:
        return TOP + (self.lanes - 1 - lane) * LANE_H + LANE_H / 2

    def _rect(self, strip_id: str) -> QRectF | None:
        w = self.strips.get(strip_id)
        if w is None:
            return None
        return QRectF(w.mapTo(self, QPoint(0, 0)).toPointF(), w.size().toSizeF())

    def _reads(self, strip_id: str) -> list[str]:
        """The rails a strip reads, left to right as their arrows are drawn."""
        return [r.id for r in self.rails if strip_id in r.readers]

    def _read_x(self, strip_id: str, rail_id: str | None) -> float | None:
        """Where a strip's arrow from the signal (None) or a rail comes in."""
        rect = self._rect(strip_id)
        if rect is None:
            return None
        slots: list[str | None] = [None] if strip_id in self.pull_signal else []
        slots += self._reads(strip_id)
        slots += [f"needs:{n}" for s, n in self.needs.items() if s == strip_id]
        return rect.left() + PORT + 14 * slots.index(rail_id)

    def end_x(self) -> float:
        rights = [r.right() for sid in self.strips if (r := self._rect(sid))]
        return (max(rights) if rights else 0.0) + 28

    def spans(self) -> list[tuple[Rail, float, float]]:
        """Each drawn rail: where it starts and where its solid part ends."""
        out = []
        produced: dict[str, int] = {}  # a strip writing several rails: side by side
        for rail in self.rails:
            rect = self._rect(rail.producer)
            if rect is None:
                continue
            k = produced[rail.producer] = produced.get(rail.producer, -1) + 1
            x0 = rect.right() - PORT - 14 * k
            xs = [x for r in rail.readers if (x := self._read_x(r, rail.id))]
            xs += [x for w in rail.writers if (x := self._write_x(w))]
            if rail.ends and (end := self._rect(rail.ends)) is not None:
                xs.append(end.left() + 6)  # rewritten there: it ends, its row
                # going on from the rewriter's port (its name in between)
            out.append((rail, x0, max([x0, *xs])))
        return out

    def _write_x(self, strip_id: str) -> float | None:
        """Where a strip adding to a rail (the Events rail) pushes up into it:
        left of the rails it starts itself (an SSVEP strip's own rail), so the
        two arrows stand side by side instead of one over the other."""
        rect = self._rect(strip_id)
        if rect is None:
            return None
        own = sum(r.producer == strip_id for r in self.rails)
        return rect.right() - PORT - 14 * own

    def _vertical(self, painter: QPainter, x: float, y0: float, y1: float,
                  crossings: list[tuple[float, float]]) -> None:  # fmt: skip
        """A line from ``y0`` to ``y1``, hopping over ``crossings`` (each a
        line's y and the hop's radius)."""
        lo, hi = min(y0, y1), max(y0, y1)
        path = QPainterPath(QPointF(x, lo))
        for c, r in sorted((c, r) for c, r in crossings if lo + r + 1 < c < hi - r - 1):
            path.lineTo(x, c - r)
            path.arcTo(QRectF(x - r, c - r, 2 * r, 2 * r), 90, -180)
        path.lineTo(x, hi)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

    def paintEvent(self, event: Any) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(self.font_)
        fm = QFontMetrics(self.font_)
        spans = self.spans()
        end = self.end_x()
        sig = QColor(signal_colour(self.theme))
        signal_y = self.signal_y

        def crossings(x: float, below_lane: int) -> list[tuple[float, float]]:
            """Rails under ``below_lane`` that a vertical at ``x`` passes, and
            the signal (a vertical into a lowered strip crosses it)."""
            rails = [(self.lane_y(r.lane), 4.0) for r, x0, _ in spans
                     if r.lane < below_lane and x0 < x]  # fmt: skip
            return [*rails, (signal_y, SIGNAL_WIDTH / 2 + 3)]

        # the signal first, under every arrow (strips on it hide it)
        rects = [r for sid in self.strips if (r := self._rect(sid))]
        if rects:
            pen = QPen(sig, SIGNAL_WIDTH)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            painter.setPen(pen)
            right = max(r.right() for r in rects) + GAP_WIDTH
            painter.drawLine(QPointF(min(r.left() for r in rects), signal_y),
                             QPointF(right, signal_y))  # fmt: skip

        # down arrows from the signal into lowered strips
        for sid in self.pull_signal:
            rect, x = self._rect(sid), self._read_x(sid, None)
            if rect is None or x is None:
                continue
            painter.setPen(QPen(sig, 1.6))
            painter.drawLine(QPointF(x, signal_y + SIGNAL_WIDTH / 2),
                             QPointF(x, rect.top() - 6))  # fmt: skip
            _head(painter, sig, QPointF(x, rect.top() - 1), 0, 1)

        for rail, x0, x1 in spans:
            colour = QColor(rail_colour(self.theme, rail.kind))
            y = self.lane_y(rail.lane)
            # solid to the last reader, then dashed and fainter to the end
            painter.setPen(QPen(colour, 2))
            painter.drawLine(QPointF(x0, y), QPointF(x1, y))
            if rail.ends:  # rewritten by a later strip: it ends there, a bar
                painter.drawLine(QPointF(x1, y - 5), QPointF(x1, y + 5))
            else:
                faint = _toward_text(colour.name(), self.theme)
                painter.setPen(QPen(faint, 1.2, Qt.PenStyle.DashLine))
                painter.drawLine(QPointF(x1, y), QPointF(end - 6, y))
                _head(painter, faint, QPointF(end, y), 1, 0)
            # up arrow from the producer into its start
            prod = self._rect(rail.producer)
            assert prod is not None
            painter.setPen(QPen(colour, 1.6))
            self._vertical(painter, x0, y + 9, prod.top(), crossings(x0, rail.lane))
            _head(painter, colour, QPointF(x0, y + 4), 0, -1)
            painter.setPen(QPen(colour, 2))
            painter.setBrush(colour)
            painter.drawEllipse(QPointF(x0, y), 3.5, 3.5)
            # up arrows from the strips adding to it (reviews, detectors)
            for writer in rail.writers:
                rect, x = self._rect(writer), self._write_x(writer)
                if rect is None or x is None:
                    continue
                painter.setPen(QPen(colour, 1.6))
                self._vertical(painter, x, y + 9, rect.top(), crossings(x, rail.lane))
                _head(painter, colour, QPointF(x, y + 4), 0, -1)
                painter.setPen(QPen(colour, 1.6))  # ○: adds to a rail it did not start
                painter.setBrush(QColor(self.theme.background))
                painter.drawEllipse(QPointF(x, y), 3.5, 3.5)
            # down arrows into the readers
            for reader in rail.readers:
                rect, x = self._rect(reader), self._read_x(reader, rail.id)
                if rect is None or x is None:
                    continue
                painter.setPen(QPen(colour, 1.6))
                self._vertical(painter, x, y, rect.top() - 6, crossings(x, rail.lane))
                _head(painter, colour, QPointF(x, rect.top() - 1), 0, 1)
            # its name above its producer; a rail with a view has a tap mark
            box = self.label_box(rail, x0, fm)
            label = fm.elidedText(rail.label, Qt.TextElideMode.ElideRight,
                                  int(box.width()))  # fmt: skip
            if self.tappable(rail):
                state = self.taps.get(rail.id, "off")
                label = ("◆ " if state == "main" else "◇ ") + label
                if state == "main":
                    colour = QColor(self.theme.accent)
            painter.setPen(colour)
            painter.drawText(
                box, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, label
            )

        warn = QColor(self.theme.incompatible_border)
        for strip_id, needed in self.needs.items():
            rect = self._rect(strip_id)
            x = self._read_x(strip_id, f"needs:{needed}")
            if rect is None or x is None:
                continue
            y = self.lane_y(self.lanes - 1)
            painter.setPen(QPen(warn, 1.5, Qt.PenStyle.DashLine))
            self._vertical(painter, x, y + 4, rect.top() - 6,
                           crossings(x, self.lanes - 1))  # fmt: skip
            _head(painter, warn, QPointF(x, rect.top() - 1), 0, 1)
            painter.setPen(QPen(warn, 2))
            painter.setBrush(QColor(self.theme.background))
            painter.drawEllipse(QPointF(x, y), 3.5, 3.5)
            text = f"needs {needed}"
            box = QRectF(x + 8, y - fm.height() / 2, fm.horizontalAdvance(text) + 4,
                         fm.height())  # fmt: skip
            painter.setPen(warn)
            painter.drawText(
                box, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text
            )
        painter.end()

    @staticmethod
    def tappable(rail: Rail) -> bool:
        """Feature rails and Signal rail outputs (the ICs) have a view."""
        return rail.kind in ("features", "signal")

    def label_box(self, rail: Rail, x0: float, fm: QFontMetrics) -> QRectF:
        widths = [getattr(w, "strip_width", 0) for w in self.strips.values()]
        room = max(widths, default=STRIP_WIDTH) - 2 * PORT - 30  # as wide as a strip
        # it ends left of every arrow its producer pushes up (its other rails,
        # its events), so no line runs through the name
        rect = self._rect(rail.producer)
        lines = [x0]
        if rect is not None:
            own = sum(r.producer == rail.producer for r in self.rails)
            lines += [rect.right() - PORT - 14 * k for k in range(own)]
            if any(rail.producer in r.writers for r in self.rails):
                lines.append(rect.right() - PORT - 14 * own)
        right = min(lines) - 8
        return QRectF(right - room, self.lane_y(rail.lane) - fm.height() / 2, room,
                      fm.height())  # fmt: skip

    def tap_at(self, point: QPointF) -> Rail | None:
        """The rail whose name or start is at ``point``, when it has a view."""
        fm = QFontMetrics(self.font_)
        for rail, x0, _ in self.spans():
            if not self.tappable(rail):
                continue
            box = self.label_box(rail, x0, fm)
            text = fm.horizontalAdvance("◇ " + rail.label) + 6
            box.setLeft(max(box.left(), box.right() - text))
            if box.adjusted(0, -2, 8, 2).contains(point):
                return rail
        return None

    def mousePressEvent(self, event: QMouseEvent) -> None:
        rail = self.tap_at(event.position())
        if rail is None:
            super().mousePressEvent(event)
            return
        right = event.button() == Qt.MouseButton.RightButton
        self.tap_clicked.emit(rail.id, right)

    def rail_at(self, point: QPointF) -> Rail | None:
        end = self.end_x()
        for rail, x0, _ in self.spans():
            y = self.lane_y(rail.lane)
            if x0 - 4 <= point.x() <= end and abs(point.y() - y) <= 5:
                return rail
        return None

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            assert isinstance(event, QHelpEvent)
            point = QPointF(event.pos())
            rail = self.rail_at(point) or self.tap_at(point)
            if rail is None:
                QToolTip.hideText()
            else:
                readers = ", ".join(rail.readers) or "nothing yet"
                tip = f"{rail.label} rail, from {rail.producer}\nRead by: {readers}"
                if rail.writers:
                    tip += f"\nAdded to by: {', '.join(rail.writers)}"
                if self.tappable(rail):
                    tip += "\nClick its name: show it in the view above"
                QToolTip.showText(event.globalPos(), tip, self)
            return True
        return super().event(event)


class ChainView(QScrollArea):
    """Horizontal chain; rebuilt whenever the pipeline or its status changes."""

    selected = Signal(str)
    remove_requested = Signal(str)
    insert_requested = Signal(int, str)
    script_requested = Signal(int)  # add a custom script, then insert it here
    script_folder_requested = Signal(int)  # the same, for a script folder
    move_requested = Signal(str, int)
    tap_clicked = Signal(str, bool)
    calibrate_requested = Signal(str)
    source_changed = Signal(str)
    mode_toggled = Signal()
    recording_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        # the strips' height is asked of the window (need), not forced on it:
        # a short window (a laptop) scrolls them up and down instead (beta B15)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setMinimumHeight(CHAIN_MIN_HEIGHT)
        self.need = 240  # the height that shows the whole board
        self._doc: PipelineDoc | None = None
        # the strips and probe taps in chain order, which the arrow keys
        # walk: ("strip", id) or ("tap", id of the strip it follows)
        self._ring: list[tuple[tuple[str, str], QWidget]] = []
        # appearance.strip_width: percent of 158 px, or "text" (strip_width)
        self.strip_size: int | str = 100

    def _fit_height(self) -> None:
        inner = getattr(self, "_inner", None)
        if inner is None or not inner.strips:
            return
        try:  # the board's layout: the rails band, lowered strips, margins
            layout = inner.layout()
            board = layout.minimumSize().height()
            if layout.hasHeightForWidth() and inner.width() > 0:
                # wrapped names and values take the height they need at the
                # width the board is given (taller than its least with some
                # fonts: a scroll bar on a window tall enough, DejaVu Sans)
                board = max(board, layout.totalHeightForWidth(inner.width()))
        except RuntimeError:  # rebuilt meanwhile: its widgets are gone
            return
        bar = self.horizontalScrollBar().sizeHint().height()
        self._want(max(232 + inner.band, board + bar + 2 * self.frameWidth()))

    def _want(self, need: int) -> None:
        """Ask for the height that shows every strip whole: taken from the
        pane above (the signal view) while it keeps its minimum; a window too
        short for both scrolls the strips instead."""
        self.need = need
        self.updateGeometry()
        splitter = self.parentWidget()
        if not isinstance(splitter, QSplitter) or self.height() >= need:
            return
        sizes = splitter.sizes()
        at = splitter.indexOf(self)
        above = splitter.widget(at - 1) if at >= 1 else None
        if above is None or not any(sizes):  # not laid out: its sizeHint asks
            return
        floor = max(above.minimumHeight(), above.minimumSizeHint().height())
        grow = min(need - sizes[at], sizes[at - 1] - floor)
        if grow > 0:
            sizes[at - 1] -= grow
            sizes[at] += grow
            splitter.setSizes(sizes)

    def sizeHint(self) -> QSize:
        hint = super().sizeHint()
        return QSize(hint.width(), self.need)

    def rebuild(
        self,
        doc: PipelineDoc,
        theme: Theme,
        *,
        statuses: dict[str, str],
        taps: dict[str, str],
        advanced: bool,
        selected: str | None,
    ) -> None:
        self._doc = doc
        self._theme = theme
        before = self._focus_place()  # the keyboard comes back to it
        ring: list[tuple[tuple[str, str], QWidget]] = []
        scroll = self.horizontalScrollBar().value()
        inner = RailBoard(doc, theme, taps)
        inner.tap_clicked.connect(self.tap_clicked)
        lay = QHBoxLayout(inner)
        lay.setContentsMargins(8, inner.band + 2, 8, 8)
        lay.setSpacing(0)
        self._want(232 + inner.band)
        self._inner = inner
        # once laid out (names and values may take two lines): tall enough for
        # the tallest strip, so none is cut off at the bottom
        QTimer.singleShot(0, self._fit_height)
        tappable = {s.id for s in doc.tappable()}
        for i, strip in enumerate(doc.strips):
            status = statuses.get(strip.id, "stopped")
            chosen = strip.id == selected
            widget: StripWidget
            if i == 0:
                widget = InputStrip(doc, strip, theme, status=status,
                                    advanced=advanced, selected=chosen,
                                    size=self.strip_size)  # fmt: skip
                widget.source_changed.connect(self.source_changed)
                widget.mode_toggled.connect(self.mode_toggled)
                widget.recording_requested.connect(self.recording_requested)
            else:
                widget = StripWidget(doc, strip, theme, status=status,
                                     advanced=advanced, selected=chosen,
                                     size=self.strip_size)  # fmt: skip
            widget.clicked.connect(self.selected)
            widget.remove_requested.connect(self.remove_requested)
            widget.calibrate_requested.connect(self.calibrate_requested)
            # its place in the chain, said after its name
            widget.setAccessibleName(
                f"{widget.accessibleName()}, {i + 1} of {len(doc.strips)}"
            )
            lay.addWidget(Lowered(widget, theme) if doc.lowered(strip) else widget)
            inner.strips[strip.id] = widget
            ring.append((("strip", strip.id), widget))
            tap_of = strip.id if strip.id in tappable else None
            after = "Input" if i == 0 else title(strip.node, strip.params)
            gap = Gap(i + 1, theme, tap_of, taps.get(strip.id, "off"), after)
            gap.insert_requested.connect(
                lambda i, g=gap: self._palette(i, g.add_button)
            )
            gap.moved_here.connect(self.move_requested)
            gap.tap_clicked.connect(self.tap_clicked)
            lay.addWidget(gap)
            if gap.tap is not None:
                ring.append((("tap", strip.id), gap.tap))
        add = QPushButton("+  Add strip")
        add.setAccessibleName("Add a strip at the end")
        add.setFixedWidth(120)
        add.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        add.setStyleSheet(
            f"QPushButton {{ border: 1px dashed {theme.border}; "
            f"border-radius: 8px; color: {theme.text_muted}; }}"
            + focus_button(theme, "QPushButton")
        )
        add.clicked.connect(lambda: self._palette(len(doc.strips), add))
        lay.addWidget(add)
        lay.addStretch(1)
        # A rebuild usually runs inside an event handler of one of the old
        # widgets (a strip clicked, a strip removed): setWidget would delete them
        # while Qt is still delivering that event, so delete them later instead.
        # takeWidget leaves them without a parent, a top-level window (on Windows
        # a visible one flashes up): hide first, keep a hidden child until deleted.
        old = self.widget()
        if old is not None:
            old.hide()
        old = self.takeWidget()
        self.setWidget(inner)
        if old is not None:
            old.setParent(self)
            old.deleteLater()
        self.horizontalScrollBar().setValue(scroll)
        self._ring = ring
        for _, item in ring:
            item.installEventFilter(self)
        if before is not None:
            self._restore_focus(*before)

    # -- the keyboard (WCAG 2.1.1): Tab reaches every strip and tap; on one,
    # ← → move along the chain (Home, End: its ends), Enter or Space selects
    # a strip, Delete removes it; on a tap, Enter shows or hides it and
    # Shift+Enter makes it Main

    def _focus_place(
        self,
    ) -> tuple[tuple[str, str], int, bool, list[tuple[str, str]]] | None:
        """Where the keyboard is in the chain, to find again after a rebuild:
        the strip or tap (key), which of its focusable children (-1: itself),
        whether it showed the focus mark, and the chain's order."""
        focus = QApplication.focusWidget()
        if focus is None or not self._ring:
            return None
        items = {w: key for key, w in self._ring}
        widget: QWidget | None = focus
        while widget is not None and widget not in items:
            widget = widget.parentWidget()
        if widget is None:
            return None
        children = _focusable(widget)
        child = children.index(focus) if focus in children else -1
        return items[widget], child, focus_visible(focus), [k for k, _ in self._ring]

    def _restore_focus(
        self,
        key: tuple[str, str],
        child: int,
        shown: bool,
        order: list[tuple[str, str]],
    ) -> None:
        """Put the keyboard back where it was before a rebuild; on a removed
        strip, on the strip before it."""
        new = dict(self._ring)
        target = new.get(key)
        if target is None:
            child = -1
            earlier = order[: order.index(key)] if key in order else []
            target = next(
                (new[k] for k in reversed(earlier) if k[0] == "strip" and k in new),
                self._ring[0][1] if self._ring else None,
            )
        if target is None:
            return
        if child >= 0:
            children = _focusable(target)
            target = children[child] if child < len(children) else target
        target.setFocus(Qt.FocusReason.OtherFocusReason)
        mark_focus(target, shown)  # marked as it was (a click's is not)
        QTimer.singleShot(0, lambda: self._show(target))

    def _show(self, widget: QWidget) -> None:
        with contextlib.suppress(RuntimeError):  # rebuilt meanwhile
            self.ensureWidgetVisible(widget, 8, 8)

    def _step(self, item: QWidget, to: int) -> None:
        """Move the keyboard ``to`` steps along the chain, stopping at its
        ends (Home and End step the whole length)."""
        widgets = [w for _, w in self._ring]
        j = max(0, min(len(widgets) - 1, widgets.index(item) + to))
        widgets[j].setFocus(Qt.FocusReason.TabFocusReason)
        self._show(widgets[j])

    def _key_action(self, item: QWidget, event: QKeyEvent) -> Any:
        """What a key does on a strip or tap (None: not the chain's key)."""
        key = event.key()
        mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        plain = mods == Qt.KeyboardModifier.NoModifier
        shift = mods == Qt.KeyboardModifier.ShiftModifier
        enter = key in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        last = len(self._ring)
        if plain and key == Qt.Key.Key_Left:
            return lambda: self._step(item, -1)
        if plain and key == Qt.Key.Key_Right:
            return lambda: self._step(item, 1)
        if plain and key == Qt.Key.Key_Home:
            return lambda: self._step(item, -last)
        if plain and key == Qt.Key.Key_End:
            return lambda: self._step(item, last)
        if isinstance(item, StripWidget):
            if plain and (enter or key == Qt.Key.Key_Space):
                return lambda: item.clicked.emit(item.strip_id)
            removable = item.objectName() != "input"  # the input stays
            if plain and removable and key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
                return lambda: item.remove_requested.emit(item.strip_id)
            return None
        of = next((k[1] for k, w in self._ring if w is item), None)
        if not isinstance(item, QToolButton) or of is None:
            return None
        if plain and enter:
            return item.click
        if (
            (shift and enter)
            or (shift and key == Qt.Key.Key_F10)
            or (plain and key == Qt.Key.Key_Menu)
        ):
            return lambda: self.tap_clicked.emit(of, True)
        return None

    def eventFilter(self, obj: Any, event: QEvent) -> bool:
        kind = event.type()
        if (
            kind in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress)
            and isinstance(event, QKeyEvent)
            and isinstance(obj, QWidget)
            and any(w is obj for _, w in self._ring)
        ):
            action = self._key_action(obj, event)
            if action is not None:
                event.accept()  # the key is the chain's, not the window's
                if kind == QEvent.Type.KeyPress:  # Space: not Start
                    action()
                return True
        return super().eventFilter(obj, event)

    def _palette(self, index: int, anchor: QWidget) -> None:
        """Pick a node to insert; nodes that cannot run in this mode are greyed.
        The menu opens where the button was clicked (at the button itself when
        it was pressed from the keyboard)."""
        menu = self.build_palette(index)
        if menu is not None:
            menu.exec(menu_point(anchor))

    def build_palette(self, index: int) -> QMenu | None:
        """The add-strip menu: each group by category (submenus), the user's own
        nodes marked ✎ (unsandboxed) or ⬡ (container plugin)."""
        doc = self._doc
        if doc is None:
            return None
        menu = QMenu(self)
        marks = {"Preprocessing": "●", "Epochs": "■", "Feature extraction": "◆",
                 "Output": "▶"}  # fmt: skip
        for i, (heading, categories) in enumerate(doc.palette_sections()):
            if i:
                menu.addSeparator()
            # a bold, inert heading (menu sections do not show text in every style)
            head = menu.addAction(f"{marks.get(heading, '')} {heading}".strip())
            font = head.font()
            font.setBold(True)
            head.setFont(font)
            head.setEnabled(False)
            for label, names in categories:
                if label:
                    sub = menu.addMenu(label.replace("&", "&&"))  # "&": a shortcut
                    sub.setToolTipsVisible(True)
                else:  # listed in the section itself (Epochs)
                    sub = menu
                for name in names:
                    m = doc.manifest(name)
                    problem = doc.incompatibility(name)
                    text = f"{doc.mark(name)} {title(name)}".strip()
                    action = sub.addAction(
                        text + (f"   ({problem})" if problem else "")
                    )
                    tip = m.get("description", "")
                    if doc.mark(name) == "✎":
                        tip += "\n✎ added by you: runs on this computer, unsandboxed"
                    elif doc.mark(name):
                        tip += "\n⬡ plugin: runs in an isolated container"
                    action.setToolTip(plain_tip(tip.strip()))
                    action.setEnabled(problem is None)
                    action.triggered.connect(
                        lambda _=False, n=name: self.insert_requested.emit(index, n)
                    )
        menu.addSeparator()
        script = menu.addAction("✎ Add a custom script…")
        script.setToolTip(
            "An MNE-Python script: process(raw, ...) for offline runs, "
            "transform(data, state, ...) for live and offline, features(data, "
            "...) per window, or process_epochs(epochs, ...) after an Epochs "
            "strip (runs on your computer, unsandboxed); or an Octave/EEGLAB "
            "script (.m, function EEG = name(EEG, ...)), sandboxed in the Octave "
            "image"
        )
        script.triggered.connect(lambda: self.script_requested.emit(index))
        folder = menu.addAction("✎ Add a script folder…")
        folder.setToolTip(
            "A script made of several files: the folder's .py file that "
            "defines process, transform, features or process_epochs, with its "
            "helper modules and data files"
        )
        folder.triggered.connect(lambda: self.script_folder_requested.emit(index))
        menu.setToolTipsVisible(True)
        return menu
