"""The review window (docs/dev/REVIEW.md): the stacked view of the recording, with
the tools to mark it below, while the offline run waits at a review strip.

The traces are the stacked view's (the probes chosen as Main and aux, every
channel by default, its own span, spacing and panner) over everything the run
has computed so far: the taps before the strip. Below them:

- the **coverage bar**: the whole recording, the parts already looked at in
  green, rejected spans in red, other marks in the accent colour, the shown
  span outlined; a click moves there;
- the **tools**: drag on the traces from the start to the end of a span (a
  click picks an instant); the span's edges have tabs to adjust it, and when
  it runs past the page a tab at the border shows where it ends (click to go
  there; dragging an edge to the border scrolls). Clicking a mark selects it to
  move its edges or relabel it. *Annotate* (A) labels the span
  with the chosen label (the strip's, one of the input's event types, or a new
  one typed in), *Reject* (R) labels it as rejected (a label starting with one
  of the strip's reject words, `BAD` by default; a Reject segments strip
  downstream cuts it out); pages move with ←/→ (or
  PgUp/PgDn), *Next unreviewed* (N) jumps to the first part not looked at yet;
- the **marks** table: double-click shows a mark, Delete removes it.

Above the traces, the **display**: the montage (monopolar against the average
reference by default), display filters, and the scale: sensitivity in µV/mm and
speed in mm/s on the screen's real size, or channel spacing in µV and seconds
per page (Settings, *Review*). The core computes each page through the montage
and filters from the raw samples. What the Review strip sets (its display
presets) is fixed for the reviewer. *Bad channels* marks channels bad: they are
drawn grey and dashed, left out of the average and the Laplacian, and become
the stream's bad channels after the strip. Keys 1 to 9 mark the band with the
first nine labels; Ctrl+Z undoes the last change to the marks or channels.

With **review points** (events the Review strip names, e.g. a detector's),
◀/▶ and ←/→ step through them: each is centred and selected, to label (a key
or Annotate) and retime by its edges; the mark keeps the point it answers, and
*Next point after marking* moves on. PgUp/PgDn still turn pages.

Each row's channel name is a pill: a click marks the channel bad or good
again (a bipolar pair asks which electrode), a right-click opens its menu.

*Save marks and continue* sends the marks and the spans looked at (saved next
to the recording; the run goes on), asking first when part of the recording
was never shown. *Cancel run*, or closing the window, stops the run.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from typing import Any

import pyqtgraph as pg
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QFont,
    QFontMetricsF,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QGraphicsItem,
    QGraphicsObject,
    QGraphicsSceneMouseEvent,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QStyleOptionGraphicsItem,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from meegxer.core import settings as core_settings
from meegxer.core.montage import MONTAGES
from meegxer.core.review import BAD_CHANNEL
from meegxer.gui.colors import ChannelStyle
from meegxer.gui.signal_view import ChannelMenu, HeadChannelMenu, StackedWindow
from meegxer.gui.theme import Theme

REASONS = {
    "not reviewed": "This recording has not been reviewed at this strip yet.",
    "input changed": "Something before this strip changed since the review: "
    "check the marks below and confirm them, or change them.",
    "reviewer 1 of 2": "Reviewer 1 of 2: mark the recording on your own; the "
    "second reviewer will not see your marks.",
    "reviewer 2 of 2": "Reviewer 2 of 2: mark the recording on your own; the "
    "first reviewer's marks are hidden from you.",
    "reviewer 1 of 2 (input changed)": "Reviewer 1 of 2: something before this "
    "strip changed since your review: confirm your marks, or change them.",
    "reviewer 2 of 2 (input changed)": "Reviewer 2 of 2: something before this "
    "strip changed since your review: confirm your marks, or change them.",
    "resolve": "Resolve: the marks both reviewers made alike are kept; decide "
    "each mark only one of them made (yes, no or edit).",
}
FULL = 0.995  # viewed fraction counted as the whole recording
SENSITIVITIES = (1, 2, 3, 5, 7, 10, 15, 20, 30, 50, 70, 100, 150, 200)  # µV/mm
SPEEDS = (10, 15, 30, 60)  # mm/s
BIPOLAR = ("longitudinal bipolar", "transverse bipolar")  # labels are pairs
BAD_STYLE = ChannelStyle((128, 128, 128), dashed=True)
PRESET_TIP = "Starts as the pipeline's Review strip sets it"
EDGE_ZONE = 0.04  # of the page: dragging an edge this near the border scrolls
SCROLL_STEP = 0.25  # of the page, each time it scrolls
VERDICT_TEXT = {"": "to answer", "accepted": "yes", "edited": "edited",
                "rejected": "no"}  # fmt: skip


def same_suggestion(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """The same suggestion (label, origin, channel, and span to the µs)."""
    keys = ("label", "origin", "channel")
    return all(str(a.get(k) or "") == str(b.get(k) or "") for k in keys) and all(
        abs(float(a.get(k) or 0.0) - float(b.get(k) or 0.0)) < 1e-6
        for k in ("onset", "duration")
    )


class ChannelTag(QGraphicsObject):
    """A channel's name in a rounded box in the margin left of its row: a
    click toggles it good or bad, a right-click opens its menu."""

    def __init__(self, click: Callable[[str], None],
                 menu: Callable[[str, QPointF], None],
                 parent: QGraphicsItem) -> None:  # fmt: skip
        super().__init__(parent)
        self._click, self._menu = click, menu
        self.row_y = 0.0  # the row's height on the plot (µV)
        self.setAcceptedMouseButtons(
            Qt.MouseButton.LeftButton | Qt.MouseButton.RightButton
        )
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setZValue(20)
        self.label = ""
        self.bad = False
        self._color = QColor(128, 128, 128)
        self._fill = QColor(0, 0, 0)
        self._text = QColor(255, 255, 255)
        self._font = QFont()
        self._rect = QRectF()

    def set(self, label: str, color: QColor, bad: bool, theme: Theme) -> None:
        if (label, color.name(), bad) == (self.label, self._color.name(), self.bad):
            return
        self.prepareGeometryChange()
        self.label, self._color, self.bad = label, color, bad
        self._fill = QColor(theme.surface)
        self._text = QColor(theme.text_muted if bad else theme.text)
        self._font.setStrikeOut(bad)
        metrics = QFontMetricsF(self._font)
        h = metrics.height() + 4
        self._rect = QRectF(0, -h / 2, metrics.horizontalAdvance(label) + 14, h)
        now, then = ("bad", "good") if bad else ("good", "bad")
        self.setToolTip(f"{label}: {now}. Click to mark it {then}; right-click "
                        "for more")  # fmt: skip
        self.update()

    def boundingRect(self) -> QRectF:
        return self._rect.adjusted(-1, -1, 1, 1)

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem,
              widget: QWidget | None = None) -> None:  # fmt: skip
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        edge = QColor(128, 128, 128) if self.bad else self._color
        pen = QPen(edge, 1.4)
        if self.bad:
            pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        fill = QColor(self._fill)
        fill.setAlpha(225)
        painter.setBrush(fill)
        r = self._rect.height() / 2
        painter.drawRoundedRect(self._rect, r, r)
        painter.setPen(self._text)
        painter.setFont(self._font)
        painter.drawText(self._rect, Qt.AlignmentFlag.AlignCenter, self.label)

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        event.accept()

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self._menu(self.label, event.screenPos().toPointF())
        elif event.button() == Qt.MouseButton.LeftButton:
            self._click(self.label)
        event.accept()


class EdgeTab(pg.TextItem):  # type: ignore[misc]
    """Where a span that runs past the page ends: a click goes there."""

    def __init__(self, go: Callable[[], None], anchor: tuple[float, float]) -> None:
        super().__init__(anchor=anchor)
        self._go = go
        self.setZValue(21)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseClickEvent(self, ev: Any) -> None:
        if ev.button() == Qt.MouseButton.LeftButton:
            self._go()
            ev.accept()


Span = tuple[float, float]


def note_color(theme: Theme) -> str:
    """Annotations (not rejections): apart from the selection band's accent."""
    return theme.status_color("bypassed")


def merge(spans: list[Span]) -> list[Span]:
    """Sorted spans, overlapping or touching ones merged."""
    out: list[Span] = []
    for lo, hi in sorted(s for s in spans if s[1] > s[0]):
        if out and lo <= out[-1][1] + 1e-9:
            out[-1] = (out[-1][0], max(out[-1][1], hi))
        else:
            out.append((lo, hi))
    return out


def covered(spans: list[Span], duration: float) -> float:
    """The fraction of ``[0, duration)`` the spans cover."""
    if duration <= 0:
        return 1.0
    inside = sum(min(hi, duration) - max(lo, 0.0) for lo, hi in spans
                 if hi > 0 and lo < duration)  # fmt: skip
    return min(1.0, inside / duration)


def first_gap(spans: list[Span], duration: float, after: float = 0.0) -> float | None:
    """The start of the first part of ``[after, duration)`` not covered (None:
    all of it is), wrapping round to the start once."""
    for start in (after, 0.0):
        t = start
        for lo, hi in spans:
            if hi <= t:
                continue
            if lo > t + 1e-6:
                return t
            t = hi
        if t < duration - 1e-6:
            return t
    return None


class CoverageBar(QWidget):
    """The whole recording at a glance: looked at, marked, shown now."""

    seek = Signal(float)  # seconds

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self.theme = theme
        self.duration = 0.0
        self.viewed: list[Span] = []
        self.marks: list[tuple[float, float, bool]] = []  # onset, duration, reject
        self.points: list[tuple[float, bool]] = []  # review points: onset, answered
        self.shown_span: Span | None = None
        self.setMinimumHeight(22)
        self.setMaximumHeight(22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Green: looked at. Red: rejected. Click to go there.")

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        w, h = self.width(), self.height()
        painter.fillRect(0, 0, w, h, QColor(self.theme.surface_alt))
        if self.duration <= 0:
            return
        scale = w / self.duration

        def box(lo: float, hi: float, color: QColor, top: float, height: float) -> None:
            painter.fillRect(QRectF(lo * scale, top, max(1.0, (hi - lo) * scale),
                                    height), color)  # fmt: skip

        seen = QColor(self.theme.status_color("ready"))
        seen.setAlpha(150)
        for lo, hi in self.viewed:
            box(lo, hi, seen, 0, h)
        reject = QColor(self.theme.status_color("error"))
        note = QColor(note_color(self.theme))
        for onset, length, rejected in self.marks:
            box(onset, onset + length, reject if rejected else note, h * 0.55, h * 0.45)
        todo, done = QColor(self.theme.accent), QColor(self.theme.status_color("ready"))
        for onset, answered in self.points:  # a tick at the top for each point
            box(onset, onset, done if answered else todo, 0, h * 0.4)
        if self.shown_span is not None:
            painter.setPen(QColor(self.theme.text))
            lo, hi = self.shown_span
            painter.drawRect(QRectF(lo * scale, 0.5, max(2.0, (hi - lo) * scale),
                                    h - 1.0))  # fmt: skip

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self.duration > 0 and self.width() > 0:
            self.seek.emit(event.position().x() / self.width() * self.duration)


class ReviewWindow(StackedWindow):
    """The stacked view plus the review tools, for one review request
    (``offline.review`` of the daemon status). Channels are picked on a head
    plot (``channel_picker``)."""

    def make_channels(self, theme: Theme) -> ChannelMenu:
        return HeadChannelMenu(theme)

    def __init__(
        self,
        request: dict[str, Any],
        theme: Theme,
        submit: Callable[[list[dict[str, Any]], list[list[float]], list[str]], None],
        cancel: Callable[[], None],
        recording: str = "",
        settings: dict[str, Any] | None = None,
        import_mode: bool = False,
    ) -> None:
        super().__init__(theme)
        self.request = request
        # review at import: the raw recording, before any pipeline; a crop too
        self.import_mode = import_mode
        self.probe: str | None = None  # the tap shown instead of Main (import)
        self._submit, self._cancel = submit, cancel
        # the reviewer's Settings, under the Review strip's presets
        self.prefs = {**core_settings.defaults()["review"], **(settings or {})}
        self.presets: dict[str, Any] = dict(request.get("display") or {})
        self.bads: list[str] = [str(b) for b in request.get("bads", [])]
        self.source_labels: tuple[str, ...] = ()  # the channels (set by the GUI)
        self._history: list[
            tuple[list[dict[str, Any]], list[str], list[dict[str, Any]]]
        ] = []
        self.editing: dict[str, Any] | None = None  # the mark the span edits
        # suggestions (review points): events to step through, each answered
        # by a mark (or, for a bad_channel, by the channel being bad), or no
        self.points: list[dict[str, Any]] = [dict(m) for m in request.get("points", [])]
        self.decision = str(request.get("decision") or "free")  # or "verify"
        self.rejected: list[dict[str, Any]] = []  # suggestions answered no
        self.point_index: int | None = None  # the suggestion shown
        self.current_point: dict[str, Any] | None = None  # it, while at it
        self._page: float | None = None  # the strip's page length, until changed
        self._drag_from: float | None = None
        self._scrolled = 0.0  # when an edge at the border last scrolled
        self.on_display: Callable[[], None] = lambda: None  # the GUI redraws
        self.answered = False
        self.duration = float(request.get("duration_s") or 0.0)
        self.reject_words = tuple(str(w) for w in request.get("reject", ())) or ()
        self.marks: list[dict[str, Any]] = self._previous(request.get("marks", []))
        self.viewed: list[Span] = merge(
            [(float(a), float(b)) for a, b in request.get("viewed", [])]
        )
        self.seek_rate = 0.0  # samples per second of the panner (set by the GUI)
        where = f" · {recording}" if recording else ""
        self.setWindowTitle(f"MeegXer · review {request['node']}{where}")
        self.resize(1100, 820)
        lay = self.layout()
        assert isinstance(lay, QVBoxLayout)
        if import_mode:
            title = "<b>Review at import.</b> " + (
                f"Last reviewed {request['reviewed']} by {request['reviewer']}. "
                if request.get("reviewed")
                else ""
            )
            head = QLabel(title + "The raw recording: its events, spans, bad "
                          "channels and crop are saved with it, and every "
                          "pipeline reading it uses them.")  # fmt: skip
        else:
            note = str(request.get("note") or "")
            head = QLabel(f"<b>{REASONS.get(str(request.get('reason')), '')}</b> "
                          + (f"{note}. " if note else "")
                          + "The run waits here; the traces are the taps before "
                          "this strip (choose Main and aux in the main "
                          "window).")  # fmt: skip
        head.setWordWrap(True)
        lay.insertWidget(0, head)
        lay.insertLayout(1, self._display_bar())

        self.coverage = CoverageBar(theme)
        self.coverage.duration = self.duration
        self.coverage.seek.connect(self._seek_away)
        lay.addWidget(self.coverage)

        tools = QHBoxLayout()
        tools.addWidget(QLabel("Label"))
        self.label = QComboBox()
        self.label.setAccessibleName("Label")
        self.label.setEditable(True)  # a new label is typed in
        self.label.addItems([str(x) for x in request.get("labels", [])])
        self.label.setMinimumWidth(160)
        tools.addWidget(self.label)
        annotate = QPushButton("Annotate (A)")
        annotate.setToolTip("Label the span under the band")
        annotate.clicked.connect(self.annotate)
        tools.addWidget(annotate)
        reject = QPushButton("Reject (R)")
        words = ", ".join(self.reject_words) or "nothing (no reject labels set)"
        reject.setToolTip(f"Label the span under the band as rejected (labels "
                          f"starting with {words}); a Reject segments strip "
                          "cuts it out")  # fmt: skip
        reject.setEnabled(bool(self.reject_words))
        reject.clicked.connect(self.reject)
        tools.addWidget(reject)
        tools.addSpacing(16)
        what = "review point" if self.points else "page"
        back = QPushButton("◀")
        back.setToolTip(
            f"Previous {what} (←)"
            + ("; PgUp: previous page" if self.points else " or PgUp")
        )
        back.setAccessibleName(f"Previous {what}")
        back.clicked.connect(lambda: self.step(-1))
        ahead = QPushButton("▶")
        ahead.setToolTip(
            f"Next {what} (→)" + ("; PgDn: next page" if self.points else " or PgDn")
        )
        ahead.setAccessibleName(f"Next {what}")
        ahead.clicked.connect(lambda: self.step(1))
        unseen = QPushButton("Next unreviewed (N)")
        unseen.clicked.connect(self.next_unreviewed)
        for b in (back, ahead, unseen):
            tools.addWidget(b)
        self.point_label = QLabel("")
        self.auto_next = QCheckBox("Next suggestion after answering")
        self.auto_next.setChecked(True)
        for widget in (self.point_label, self.auto_next):
            widget.setVisible(bool(self.points))
            tools.addWidget(widget)
        undo = QPushButton("Undo")
        undo.setToolTip("Undo the last change to the marks or bad channels (Ctrl+Z)")
        undo.clicked.connect(self.undo)
        tools.addWidget(undo)
        tools.addStretch(1)
        self.progress = QLabel("")
        self.progress.setObjectName("muted")
        tools.addWidget(self.progress)
        lay.addLayout(tools)
        self.palette_hint = QLabel("")
        self.palette_hint.setObjectName("muted")
        lay.addWidget(self.palette_hint)
        self._update_palette()

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Onset (s)", "Duration (s)", "Label"])
        # each column as wide as its header and values (large text: beta B24)
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setMaximumHeight(170)
        self.table.cellDoubleClicked.connect(self._show_mark)
        lay.addWidget(self.table)
        # the suggestions under the marks: each with where it came from and
        # its verdict (verify: Y, N or E for each)
        self.suggestions = QTableWidget(0, 4)
        self.suggestions.setHorizontalHeaderLabels(
            ["Onset (s)", "Suggestion", "From", "Verdict"]
        )
        self.suggestions.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.suggestions.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self.suggestions.verticalHeader().setVisible(False)
        self.suggestions.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.suggestions.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.suggestions.setMaximumHeight(150)
        self.suggestions.cellDoubleClicked.connect(lambda row, _c: self.go_point(row))
        self.suggestions.setVisible(bool(self.points))
        lay.addWidget(self.suggestions)

        bar = QHBoxLayout()
        remove = QPushButton("Remove selected (Del)")
        remove.clicked.connect(self.remove_selected)
        bar.addWidget(remove)
        bar.addStretch(1)
        cancel_btn = QPushButton("Close" if import_mode else "Cancel run")
        cancel_btn.setToolTip(
            "Close without saving" if import_mode
            else "Stop the offline run; nothing is saved"
        )  # fmt: skip
        cancel_btn.clicked.connect(self.cancel)
        go = QPushButton("Save review" if import_mode else "Save marks and continue")
        go.setObjectName("primary")
        go.setToolTip(f"Save the review to {request.get('file', '')}" + (
            "" if import_mode else " and run on"))  # fmt: skip
        go.clicked.connect(self.submit)
        bar.addWidget(cancel_btn)
        bar.addWidget(go)
        if import_mode:
            lay.insertLayout(lay.count() - 2, self._crop_bar())
        lay.addLayout(bar)

        for keys, slot in (("A", self.annotate), ("R", self.reject),
                           ("N", self._key_n),
                           ("Delete", self.remove_selected),
                           ("Right", lambda: self.step(1)),
                           ("PgDown", lambda: self.page(1)),
                           ("Left", lambda: self.step(-1)),
                           ("PgUp", lambda: self.page(-1)),
                           ("Ctrl+Z", self.undo),
                           ("Y", self.accept_current),
                           ("E", self.edit_current),
                           ("Escape", self.clear_selection)):  # fmt: skip
            QShortcut(QKeySequence(keys), self).activated.connect(slot)
        for k in range(9):  # the label palette
            QShortcut(QKeySequence(str(k + 1)), self).activated.connect(
                lambda k=k: self.mark_with(k)
            )

        accent = QColor(theme.accent)
        accent.setAlpha(60)
        self.selection = pg.LinearRegionItem(brush=accent, movable=True)
        self.selection.setZValue(5)
        for line in self.selection.lines:  # a tab at the top to grab each edge
            line.addMarker("<|>", position=0.97, size=14)
            line.setPen(pg.mkPen(theme.accent, width=2))
        self.selection.hide()  # until a span is dragged on the traces
        self.selection.sigRegionChanged.connect(self._region_moving)
        self.selection.sigRegionChangeFinished.connect(self._region_moved)
        self.plot.addItem(self.selection)
        self._edge_tabs = (EdgeTab(lambda: self._go_edge(0), (0, 0)),
                           EdgeTab(lambda: self._go_edge(1), (1, 0)))  # fmt: skip
        for tab in self._edge_tabs:
            tab.hide()
            self.plot.addItem(tab, ignoreBounds=True)
        self._channel_tags: list[ChannelTag] = []
        self._rows = 0  # how many of them name a drawn row
        self._point_spans: list[pg.LinearRegionItem] = []
        self.plot.getPlotItem().getAxis("left").setStyle(showValues=False)
        box = self.plot.getViewBox()
        box.drag_handler = self._drag
        box.click_handler = self._click
        box.sigYRangeChanged.connect(lambda *_: self._draw_spans())
        box.sigYRangeChanged.connect(lambda *_: self._place_overlays())
        box.sigResized.connect(lambda *_: self._place_overlays())
        box.sigXRangeChanged.connect(lambda *_: self._place_overlays())
        self._spans: list[pg.LinearRegionItem] = []
        self._tags: list[pg.TextItem] = []  # each mark's label, at the top
        self._view: Span | None = None
        self._refresh()

    # -- crop (review at import) ------------------------------------------------------

    def _crop_bar(self) -> QHBoxLayout:
        """Keep the recording from ... to ... s (the rest is left out)."""
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Keep from"))
        crop = self.request.get("crop") or [0.0, None]
        self.crop_start, self.crop_end = QDoubleSpinBox(), QDoubleSpinBox()
        for spin in (self.crop_start, self.crop_end):
            spin.setRange(0.0, max(self.duration, 0.0))
            spin.setDecimals(2)
            spin.setSuffix(" s")
            spin.valueChanged.connect(lambda _: self._draw_crop())
        self.crop_start.setValue(float(crop[0] or 0.0))
        self.crop_end.setValue(self.duration if crop[1] is None else float(crop[1]))
        bar.addWidget(self.crop_start)
        bar.addWidget(QLabel("to"))
        bar.addWidget(self.crop_end)
        start = QPushButton("Start at selection")
        start.setToolTip("Keep from the start of the selected span")
        start.clicked.connect(lambda: self._crop_from_selection(0))
        end = QPushButton("End at selection")
        end.setToolTip("Keep up to the end of the selected span")
        end.clicked.connect(lambda: self._crop_from_selection(1))
        whole = QPushButton("Keep all")
        whole.clicked.connect(lambda: self.set_crop(0.0, self.duration))
        for b in (start, end, whole):
            bar.addWidget(b)
        bar.addStretch(1)
        shade = QColor(0, 0, 0, 140)
        self._crop_shades = [pg.LinearRegionItem(movable=False, brush=shade)
                             for _ in range(2)]  # fmt: skip
        for item in self._crop_shades:
            item.setZValue(8)
            for line in item.lines:
                line.setPen(pg.mkPen(None))
            self.plot.addItem(item, ignoreBounds=True)
        self._draw_crop()
        return bar

    def set_crop(self, t0: float, t1: float) -> None:
        self.crop_start.setValue(max(0.0, t0))
        self.crop_end.setValue(min(self.duration, t1))

    def _crop_from_selection(self, side: int) -> None:
        if not self.has_selection():
            self.progress.setText("Select a span first (drag on the traces).")
            return
        value = float(self.selection.getRegion()[side])
        if side == 0:
            self.crop_start.setValue(value)
        else:
            self.crop_end.setValue(value)

    def crop_span(self) -> tuple[float, float | None] | None:
        """The span kept (None: all of it); the end None: to the end."""
        t0, t1 = float(self.crop_start.value()), float(self.crop_end.value())
        end = None if t1 >= self.duration - 1e-6 else t1
        return None if t0 <= 1e-6 and end is None else (t0, end)

    def _draw_crop(self) -> None:
        """The parts left out, shaded."""
        t0, t1 = float(self.crop_start.value()), float(self.crop_end.value())
        before, after = self._crop_shades
        before.setRegion((0.0, t0))
        before.setVisible(t0 > 0)
        after.setRegion((t1, max(t1, self.duration)))
        after.setVisible(t1 < self.duration)

    # -- display ----------------------------------------------------------------------

    def _pref(self, key: str) -> Any:
        return self.presets.get(key, self.prefs[key])

    def _display_bar(self) -> QHBoxLayout:
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Montage"))
        self.montage = QComboBox()
        self.montage.setAccessibleName("Montage")
        for name in MONTAGES:
            self.montage.addItem(name.capitalize(), name)
        self.montage.setCurrentIndex(
            max(0, self.montage.findData(self._pref("montage")))
        )
        self.montage.setToolTip("How the channels are shown (display only)")
        self.montage.currentIndexChanged.connect(lambda _: self._display_changed())
        bar.addWidget(self.montage)
        self.filters: dict[str, QDoubleSpinBox] = {}
        for key, text in (("highpass", "HP"), ("lowpass", "LP"), ("notch", "Notch")):
            spin = QDoubleSpinBox()
            spin.setRange(0.0, 1000.0)
            spin.setDecimals(1)
            spin.setSuffix(" Hz")
            spin.setSpecialValueText("off")
            spin.setValue(float(self._pref(key)))
            spin.setToolTip(f"Display {text.lower()} filter (display only; 0: off)")
            spin.valueChanged.connect(lambda _: self._display_changed())
            bar.addWidget(QLabel(text))
            bar.addWidget(spin)
            self.filters[key] = spin
        self.clinical = (
            self.prefs["units"] == "uv_per_mm" or "sensitivity" in self.presets
        )
        self.sensitivity = QComboBox()
        self.speed = QComboBox()
        scales = ((self.sensitivity, SENSITIVITIES, "µV/mm", "sensitivity"),
                  (self.speed, SPEEDS, "mm/s", "speed"))  # fmt: skip
        for box, values, unit, key in scales:
            box.setAccessibleName(key.capitalize())
            want = float(self._pref(key))
            for v in sorted({*map(float, values), want}):
                box.addItem(f"{v:g} {unit}", v)
            box.setCurrentIndex(box.findData(want))
            box.currentIndexChanged.connect(lambda _: self._display_changed())
            box.setVisible(self.clinical)
            bar.addWidget(box)
        self.speed.setVisible(self.clinical)
        if self.clinical and "page" in self.presets:  # until the speed changes
            self._page = float(self.presets["page"])
        self.speed.currentIndexChanged.connect(lambda _: setattr(self, "_page", None))
        uv_controls = (self.span, self.spacing_label, self.spacing, self.normalize)
        for control in uv_controls:
            control.setVisible(not self.clinical)
        if not self.clinical:
            for box, key, unit in ((self.span, "page", "s"),
                                   (self.spacing, "spacing", "µV")):  # fmt: skip
                want = float(self._pref(key))
                if box.findData(want) < 0:
                    box.addItem(f"{want:g} {unit}", want)
                box.setCurrentIndex(box.findData(want))
        self.bad_button = QToolButton()
        self.bad_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        bad_menu = QMenu(self.bad_button)
        bad_menu.aboutToShow.connect(self._fill_bad_menu)
        self.bad_button.setMenu(bad_menu)
        bar.addWidget(self.bad_button)
        bar.addStretch(1)
        fixed: tuple[tuple[str, QWidget], ...] = (
            ("montage", self.montage), ("highpass", self.filters["highpass"]),
            ("lowpass", self.filters["lowpass"]), ("notch", self.filters["notch"]),
            ("sensitivity", self.sensitivity), ("page", self.span),
        )  # fmt: skip
        for key, widget in fixed:
            if key in self.presets:
                widget.setToolTip(f"{widget.toolTip()} ({PRESET_TIP})".lstrip(" ("))
        self._update_bad_button()
        return bar

    def display(self) -> dict[str, Any]:
        """What the core computes each page through (``offline_window``)."""
        return {"montage": str(self.montage.currentData()),
                **{k: float(s.value()) for k, s in self.filters.items()},
                "bads": list(self.bads)}  # fmt: skip

    def _display_changed(self) -> None:
        self._update_bad_button()
        self.on_display()

    def _px_per_mm(self) -> float:
        screen = self.screen()
        dpi = screen.physicalDotsPerInch() if screen is not None else 96.0
        ratio = screen.devicePixelRatio() if screen is not None else 1.0
        return max(1.0, float(dpi) / 25.4 / max(float(ratio), 1e-6))

    def seconds(self) -> float:
        if self._page is not None:
            return self._page
        if self.clinical:  # the page is the plot's width at the speed
            width_mm = max(10.0, float(self.plot.width()) / self._px_per_mm())
            return width_mm / float(self.speed.currentData())
        return super().seconds()

    def fixed_spacing(self, n_rows: int) -> float | None:
        """At a sensitivity S µV/mm a mm of screen is S µV: the rows share the
        plot's height."""
        if not self.clinical or n_rows <= 0:
            return None
        height_mm = max(10.0, float(self.plot.height()) / self._px_per_mm())
        return height_mm * float(self.sensitivity.currentData()) / n_rows

    def restyle(self, label: str, style: ChannelStyle) -> ChannelStyle:
        """Bad channels, and bipolar pairs with a bad electrode, in grey."""
        bad = label in self.bads or any(p in self.bads for p in label.split("-"))
        return BAD_STYLE if bad else style

    # -- bad channels -----------------------------------------------------------------

    def _fill_bad_menu(self) -> None:
        menu = self.bad_button.menu()
        assert menu is not None
        menu.clear()
        for label in self.source_labels:
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(label in self.bads)
            action.toggled.connect(lambda on, lab=label: self.set_bad(lab, on))

    def set_bad(self, label: str, bad: bool) -> None:
        if (label in self.bads) == bad:
            return
        self._snapshot()
        if bad:
            self.bads.append(label)
        else:
            self.bads.remove(label)
        self._display_changed()

    def _update_bad_button(self) -> None:
        n = len(self.bads)
        self.bad_button.setText(f"Bad channels ({n})")
        bipolar = self.montage.currentData() in BIPOLAR
        self.bad_button.setToolTip(
            "Mark channels bad: grey and dashed here, left out of the average "
            "and the Laplacian, and the stream's bad channels after this strip"
            + (" (marked bad by electrode, not by pair)" if bipolar else "")
        )

    # -- undo -------------------------------------------------------------------------

    def _snapshot(self) -> None:
        self._history.append(([dict(m) for m in self.marks], list(self.bads),
                              [dict(r) for r in self.rejected]))  # fmt: skip
        del self._history[:-100]

    def undo(self) -> None:
        if not self._history:
            return
        marks, bads, rejected = self._history.pop()
        display = bads != self.bads
        self.marks, self.bads, self.rejected = marks, bads, rejected
        self.clear_selection()
        self._refresh()
        if display:
            self._display_changed()

    # -- what is shown ----------------------------------------------------------------

    def shown(self, t0: float, t1: float) -> None:
        """The span drawn: counted as looked at."""
        self._view = (t0, t1)
        hi = min(t1, self.duration) if self.duration else t1
        if hi > max(t0, 0.0):
            self.viewed = merge([*self.viewed, (max(t0, 0.0), hi)])
        self._update_coverage()
        self._place_overlays()

    # -- drawing and adjusting a span -------------------------------------------------

    def _x(self, scene_pos: Any) -> float:
        return float(self.plot.getViewBox().mapSceneToView(scene_pos).x())

    def _drag(self, ev: Any) -> bool:
        """Drag from the start of a span to its end (a new span, not a mark)."""
        if ev.isStart():
            self._drag_from = max(0.0, self._x(ev.buttonDownScenePos()))
            self.editing = None
        if self._drag_from is None:
            return False
        x = max(0.0, self._x(ev.scenePos()))
        self.selection.setRegion(tuple(sorted((self._drag_from, x))))
        self.selection.show()
        self._follow(x)
        if ev.isFinish():
            self._drag_from = None
        ev.accept()
        return True

    def _click(self, ev: Any) -> bool:
        """A click on a mark selects it; elsewhere it picks an instant."""
        if ev.button() != Qt.MouseButton.LeftButton:
            return False
        x = max(0.0, self._x(ev.scenePos()))
        hit = self._mark_at(x)
        if hit is not None:
            self.edit_mark(hit)
        else:
            self.select(x, x)
        ev.accept()
        return True

    def select(self, t0: float, t1: float) -> None:
        """A new span to mark (seconds)."""
        self.editing = None
        self.selection.setRegion((max(0.0, t0), max(0.0, t1)))
        self.selection.show()
        self._place_overlays()

    def clear_selection(self) -> None:
        self.editing = None
        self.selection.hide()
        self._place_overlays()

    def has_selection(self) -> bool:
        return bool(self.selection.isVisible())

    def edit_mark(self, mark: dict[str, Any]) -> None:
        """Select a mark: dragging the span's edges moves its onset and end,
        a label key or Annotate/Reject relabels it, Delete removes it."""
        self.editing = mark
        onset = float(mark["onset"])
        self.selection.setRegion((onset, onset + float(mark["duration"])))
        self.selection.show()
        i = self.label.findText(str(mark["label"]))
        if i >= 0:
            self.label.setCurrentIndex(i)
        self._place_overlays()

    def _mark_at(self, t: float) -> dict[str, Any] | None:
        """The shortest mark under ``t`` (an instant: within a few pixels)."""
        tol = self.seconds() / 300
        under = [
            m
            for m in self.marks
            if m["onset"] - tol <= t <= m["onset"] + m["duration"] + tol
        ]
        return min(under, key=lambda m: m["duration"]) if under else None

    def _follow(self, x: float) -> None:
        """An edge dragged to the border of the page scrolls it on."""
        if self._view is None:
            return
        t0, t1 = self._view
        zone = (t1 - t0) * EDGE_ZONE
        now = time.monotonic()
        if now - self._scrolled < 0.15:
            return
        bar = self.panner.bar
        if x >= t1 - zone and bar.value() < bar.maximum():
            step = 1
        elif x <= t0 + zone and bar.value() > bar.minimum():
            step = -1
        else:
            return
        self._scrolled = now
        bar.setValue(bar.value() + step * max(1, round(bar.pageStep() * SCROLL_STEP)))

    def _region_moving(self) -> None:
        for line in self.selection.lines:
            if getattr(line, "moving", False):
                self._follow(float(line.value()))
        self._place_overlays()

    def _region_moved(self) -> None:
        """An edge or the span was dragged: a selected mark follows."""
        mark = self.editing
        if mark is None or mark not in self.marks:
            return
        s0, s1 = (max(0.0, float(v)) for v in self.selection.getRegion())
        onset, duration = round(s0, 6), round(s1 - s0, 6)
        if (onset, duration) == (mark["onset"], mark["duration"]):
            return
        self._snapshot()
        mark["onset"], mark["duration"] = onset, duration
        self.marks.sort(key=lambda m: (m["onset"], m["label"]))
        self._refresh()

    def _go_edge(self, side: int) -> None:
        """Show the end of the span that runs past the page."""
        s0, s1 = self.selection.getRegion()
        if side == 0:
            self.seek(float(s0))
        else:
            self.seek(max(0.0, float(s1) - 0.8 * self.seconds()))

    def _place_overlays(self) -> None:
        """Keep the channel names at the left edge, and the tabs that show
        where a span runs past the page at the borders."""
        (x0, x1), (_, y1) = self.plot.viewRange()
        box = self.plot.getViewBox()
        axis = self.plot.getPlotItem().getAxis("left")
        rows = self._channel_tags[: self._rows]
        for tag in rows:  # right-aligned in the left margin
            y = axis.mapFromScene(box.mapViewToScene(QPointF(x0, tag.row_y))).y()
            tag.setPos(axis.width() - tag.boundingRect().width() - 3, y)
        # rows closer than a name is tall (many channels, large text): every
        # k-th name, so none covers another (the rest: hover, Bad channels)
        if len(rows) > 1:
            gap = abs(rows[1].pos().y() - rows[0].pos().y())
            k = max(1, math.ceil(rows[0].boundingRect().height() / max(gap, 1e-6)))
            for i, tag in enumerate(rows):
                tag.setVisible(i % k == 0)
        left, right = self._edge_tabs
        s0, s1 = self.selection.getRegion()
        on = self.has_selection()
        left.setVisible(on and s0 < x0 - 1e-6 and s1 > x0)
        right.setVisible(on and s1 > x1 + 1e-6 and s0 < x1)
        color = self.theme.accent
        fill = QColor(self.theme.surface)
        if left.isVisible():
            left.setText(f"◀ {s0:.1f} s", color=color)
            left.fill = pg.mkBrush(fill)
            left.setPos(x0, y1)
        if right.isVisible():
            right.setText(f"{s1:.1f} s ▶", color=color)
            right.fill = pg.mkBrush(fill)
            right.setPos(x1, y1)

    # -- channel names ----------------------------------------------------------------

    def rows_drawn(self, rows: list[tuple[str, float, ChannelStyle]]) -> None:
        axis = self.plot.getPlotItem().getAxis("left")
        while len(self._channel_tags) < len(rows):
            tag = ChannelTag(self.channel_clicked, self._channel_menu, axis)
            self._channel_tags.append(tag)
        for tag, (label, y, style) in zip(self._channel_tags, rows, strict=False):
            bad = style is BAD_STYLE
            tag.set(label, QColor(*style.color), bad, self.theme)
            tag.row_y = y
            tag.setVisible(True)
        self._rows = len(rows)
        for tag in self._channel_tags[len(rows) :]:
            tag.setVisible(False)
        named = self._channel_tags[: self._rows]
        widest = max((t.boundingRect().width() for t in named), default=0.0)
        if widest and abs(axis.width() - (widest + 8)) > 1:
            axis.setWidth(int(widest + 8))
        self._place_overlays()

    def electrodes(self, label: str) -> list[str]:
        """The recorded channels a shown row is made of (two for a bipolar
        pair)."""
        if label in self.source_labels or not self.source_labels:
            return [label]
        parts = [p for p in label.split("-") if p in self.source_labels]
        return parts or [label]

    def channel_clicked(self, label: str) -> None:
        """A click on a channel's name: bad, or good again. A bipolar pair
        asks which electrode."""
        parts = self.electrodes(label)
        if len(parts) == 1:
            self.set_bad(parts[0], parts[0] not in self.bads)
            return
        menu = QMenu(self)
        self._bad_actions(menu, parts)
        menu.exec(self.cursor().pos())

    def channel_menu(self, label: str) -> QMenu:
        """The right-click menu of a channel's name."""
        menu = QMenu(self)
        self._bad_actions(menu, self.electrodes(label))
        menu.addSeparator()
        menu.addAction(f"Hide {label}", lambda: self.channels.toggle_channel(label))
        menu.addAction("Show all channels", self.channels.show_all)
        clear = menu.addAction("Mark all channels good", self._all_good)
        clear.setEnabled(bool(self.bads))
        return menu

    def _channel_menu(self, label: str, where: QPointF) -> None:
        self.channel_menu(label).exec(where.toPoint())

    def _bad_actions(self, menu: QMenu, parts: list[str]) -> None:
        for part in parts:
            action = menu.addAction(f"{part} is bad")
            action.setCheckable(True)
            action.setChecked(part in self.bads)
            action.toggled.connect(lambda on, p=part: self.set_bad(p, on))

    def _all_good(self) -> None:
        if self.bads:
            self._snapshot()
            self.bads = []
            self._display_changed()

    def seek(self, t: float) -> None:
        """Show the page starting near ``t`` seconds (the GUI redraws)."""
        if self.seek_rate <= 0:
            return
        start = max(0.0, t - self.seconds() * 0.1)  # a little context before
        self.panner.bar.setValue(round(start * self.seek_rate))

    def page(self, step: int) -> None:
        self.current_point = None  # away from the point
        bar = self.panner.bar
        bar.setValue(bar.value() + step * bar.pageStep())

    def _seek_away(self, t: float) -> None:
        self.current_point = None
        self.seek(t)

    def step(self, step: int) -> None:
        """◀/▶ and ←/→: the previous or next review point, else page."""
        if not self.points:
            self.page(step)
            return
        if self.point_index is None:
            self.go_point(0 if step > 0 else len(self.points) - 1)
        else:
            self.go_point(self.point_index + step)

    def answer_of(self, point: dict[str, Any]) -> dict[str, Any] | None:
        """The mark that answers a suggestion (None: none yet)."""
        return next((m for m in self.marks if m.get("suggestion") is not None
                     and same_suggestion(m["suggestion"], point)), None)  # fmt: skip

    def verdict_of(self, point: dict[str, Any]) -> str:
        """``accepted``, ``edited``, ``rejected``, or "" (no answer yet)."""
        if any(same_suggestion(point, r) for r in self.rejected):
            return "rejected"
        if point.get("label") == BAD_CHANNEL:
            return "accepted" if point.get("channel") in self.bads else ""
        mark = self.answer_of(point)
        if mark is None:
            return ""
        same = {k: mark[k] for k in ("onset", "duration", "label")}
        return "accepted" if same_suggestion({**point, **same}, point) else "edited"

    def _previous(self, given: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The marks to start from: the request's (a review made before, its
        answers to suggestions still offered kept with them, its rejections in
        ``rejected``); with ``free``, each suggestion not answered yet as a mark
        (and a proposed bad channel bad), to keep, change or delete."""
        marks = []
        for raw in given:
            m = dict(raw)
            verdict, s = m.pop("verdict", ""), m.get("suggestion")
            offered = s is not None and any(same_suggestion(s, p) for p in self.points)
            if s is not None and not offered:
                m.pop("suggestion")  # answers a suggestion no longer made
            if m["label"] == BAD_CHANNEL:
                continue  # its answer is the channel's status
            if verdict == "rejected":
                if offered:
                    self.rejected.append(dict(s))  # type: ignore[arg-type]
                continue
            marks.append(m)
        if self.decision == "free":
            for p in self.points:
                if any(same_suggestion(p, r) for r in self.rejected) or any(
                    m.get("suggestion") and same_suggestion(m["suggestion"], p)
                    for m in marks
                ):
                    continue
                if p.get("label") == BAD_CHANNEL:
                    if p.get("channel") and p["channel"] not in self.bads:
                        self.bads.append(str(p["channel"]))
                    continue
                marks.append({"onset": round(float(p["onset"]), 6),
                              "duration": round(float(p["duration"]), 6),
                              "label": p["label"], "suggestion": dict(p)})  # fmt: skip
        marks.sort(key=lambda m: (m["onset"], m["label"]))
        return marks

    def _current(self) -> dict[str, Any] | None:
        if self.point_index is None or not self.points:
            return None
        return self.points[self.point_index]

    def accept_current(self) -> None:
        """Y: yes to the suggestion shown (as proposed), then the next."""
        p = self._current()
        if p is None:
            return
        if p.get("label") == BAD_CHANNEL:
            self._snapshot()
            self.rejected = [r for r in self.rejected if not same_suggestion(r, p)]
            if p.get("channel") and p["channel"] not in self.bads:
                self.bads.append(str(p["channel"]))
                self._display_changed()
            self._refresh()
        else:
            self._keep(p)
        self._on_answer()

    def reject_current(self) -> None:
        """N (verify): no to the suggestion shown, then the next."""
        p = self._current()
        if p is None:
            return
        self._snapshot()
        self.marks = [m for m in self.marks if not (
            m.get("suggestion") and same_suggestion(m["suggestion"], p))]  # fmt: skip
        if not any(same_suggestion(r, p) for r in self.rejected):
            self.rejected.append(dict(p))
        if p.get("label") == BAD_CHANNEL and p.get("channel") in self.bads:
            self.bads.remove(str(p["channel"]))
            self._display_changed()
        self.clear_selection()
        self._refresh()
        self._on_answer()

    def edit_current(self) -> None:
        """E: keep the suggestion shown, its span selected to retime and its
        label to change (edited once they differ)."""
        p = self._current()
        if p is None or p.get("label") == BAD_CHANNEL:
            return
        if self.answer_of(p) is None or self.verdict_of(p) == "rejected":
            self._keep(p)
        answer = self.answer_of(p)
        if answer is not None:
            self.edit_mark(answer)

    def _keep(self, p: dict[str, Any]) -> None:
        """Answer suggestion ``p`` yes: a mark as proposed, unless it has one."""
        self._snapshot()
        self.rejected = [r for r in self.rejected if not same_suggestion(r, p)]
        if self.answer_of(p) is None:
            self.marks.append({"onset": round(float(p["onset"]), 6),
                               "duration": round(float(p["duration"]), 6),
                               "label": p["label"], "suggestion": dict(p)})  # fmt: skip
            self.marks.sort(key=lambda m: (m["onset"], m["label"]))
        self._refresh()

    def _on_answer(self) -> None:
        """A suggestion got its answer: on to the next, if so chosen."""
        self._update_points()
        if (self.auto_next.isChecked() and self.point_index is not None
                and self.point_index < len(self.points) - 1):  # fmt: skip
            self.go_point(self.point_index + 1)

    def _key_n(self) -> None:
        """N: no to the suggestion shown (verify), else the next unreviewed part."""
        if self.decision == "verify" and self._current() is not None:
            self.reject_current()
        else:
            self.next_unreviewed()

    def go_point(self, index: int) -> None:
        """Show review point ``index``, centred, and select it: its answer to
        change, or the point's span to label and retime."""
        if not self.points:
            return
        index = max(0, min(index, len(self.points) - 1))
        point = self.points[index]
        t0 = float(point["onset"])
        t1 = t0 + float(point["duration"])
        if self.seek_rate > 0:
            start = max(0.0, (t0 + t1) / 2 - self.seconds() / 2)
            self.panner.bar.setValue(round(start * self.seek_rate))
        answer = self.answer_of(point)
        if answer is not None:
            self.edit_mark(answer)
        else:
            self.select(t0, t1)
        self.point_index, self.current_point = index, point
        self._update_points()
        self.suggestions.selectRow(index)

    def next_unreviewed(self) -> None:
        after = self._view[1] if self._view is not None else 0.0
        gap = first_gap(self.viewed, self.duration, after)
        if gap is None:
            self.progress.setText("Everything has been looked at.")
            return
        self.seek(gap)

    # -- marks ------------------------------------------------------------------------

    def annotate(self) -> None:
        label = self.label.currentText().strip()
        if not label:
            self.label.setFocus()
            return
        self._mark(label)

    def reject(self) -> None:
        if not self.reject_words:
            return
        label = self.label.currentText().strip()
        if not label.startswith(self.reject_words):
            label = self.reject_words[0]
        self._mark(label)

    def mark_with(self, k: int) -> None:
        """Mark the span with the palette's label ``k`` (keys 1 to 9)."""
        if k < self.label.count():
            self.label.setCurrentIndex(k)
            self._mark(self.label.itemText(k))

    def _update_palette(self) -> None:
        keys = [f"{k + 1} {self.label.itemText(k)}"
                for k in range(min(9, self.label.count()))]  # fmt: skip
        if self.points:
            keys.insert(0, "Y yes · N no · E edit" if self.decision == "verify"
                        else "Y yes · E edit · Del no")  # fmt: skip
        self.palette_hint.setText("Keys: " + " · ".join(keys) if keys else "")

    def _mark(self, label: str) -> None:
        """Label the span: a new mark, or the selected mark relabelled. The
        span stays on it, to adjust its edges."""
        if self.label.findText(label) < 0:
            self.label.addItem(label)
            self._update_palette()
        mark = self.editing
        if mark is not None and mark in self.marks:
            if mark["label"] != label:
                self._snapshot()
                mark["label"] = label
                self._refresh()
            self._answered(mark)
            return
        if self.decision == "verify" and self.current_point is None:
            self.progress.setText("Verify: answer each suggestion with Y (yes), "
                                  "N (no) or E (edit).")  # fmt: skip
            return
        if not self.has_selection():
            self.progress.setText("Drag on the traces from the start to the end "
                                  "of a span first.")  # fmt: skip
            return
        s0, s1 = self.selection.getRegion()
        onset = max(0.0, float(s0))
        self.editing = self.add_mark(onset, max(0.0, float(s1) - onset), label,
                                     self.current_point)  # fmt: skip
        self._answered(self.editing)

    def _answered(self, mark: dict[str, Any]) -> None:
        """A suggestion got its answer: on to the next, if so chosen."""
        if mark.get("suggestion") is None or self.point_index is None:
            return
        self.rejected = [r for r in self.rejected
                         if not same_suggestion(r, mark["suggestion"])]  # fmt: skip
        self._on_answer()

    def add_mark(self, onset: float, duration: float, label: str,
                 point: dict[str, Any] | None = None) -> dict[str, Any]:  # fmt: skip
        self._snapshot()
        mark: dict[str, Any] = {
            "onset": round(onset, 6),
            "duration": round(duration, 6),
            "label": label,
        }
        if point is not None:  # the suggestion it answers
            mark["suggestion"] = dict(point)
        self.marks.append(mark)
        self.marks.sort(key=lambda m: (m["onset"], m["label"]))
        self._refresh()
        return mark

    def is_reject(self, mark: dict[str, Any]) -> bool:
        return bool(self.reject_words) and str(mark["label"]).startswith(
            self.reject_words
        )

    def remove_selected(self) -> None:
        """Delete: the mark the span is on, else the rows chosen in the table."""
        if self.editing is not None and self.editing in self.marks:
            self._snapshot()
            self._rejected_by_removing(self.editing)
            self.marks.remove(self.editing)
            self.clear_selection()
            self._refresh()
            return
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        if rows:
            self._snapshot()
        for row in rows:
            self._rejected_by_removing(self.marks[row])
            del self.marks[row]
        self._refresh()

    def _rejected_by_removing(self, mark: dict[str, Any]) -> None:
        """Deleting the answer to a suggestion answers it no."""
        s = mark.get("suggestion")
        if s is not None and not any(same_suggestion(s, r) for r in self.rejected):
            self.rejected.append(dict(s))

    def _show_mark(self, row: int, _column: int) -> None:
        m = self.marks[row]
        self.seek(float(m["onset"]))
        self.edit_mark(m)

    def _refresh(self) -> None:
        self.table.setRowCount(len(self.marks))
        reject = QColor(self.theme.status_color("error"))
        for row, m in enumerate(self.marks):
            texts = (f"{m['onset']:.3f}", f"{m['duration']:.3f}", str(m["label"]))
            for col, text in enumerate(texts):
                item = QTableWidgetItem(text)
                if self.is_reject(m):
                    item.setForeground(reject)
                self.table.setItem(row, col, item)
        self._draw_spans()
        self._update_coverage()
        self._update_points()

    def _draw_spans(self) -> None:
        while len(self._spans) < len(self.marks):
            span = pg.LinearRegionItem(movable=False)
            span.setZValue(-5)
            for line in span.lines:
                line.setPen(pg.mkPen(None))
            self.plot.addItem(span)
            self._spans.append(span)
        while len(self._tags) < len(self.marks):
            tag = pg.TextItem(anchor=(0, 0))
            tag.setZValue(6)
            self.plot.addItem(tag, ignoreBounds=True)  # Y fits the traces
            self._tags.append(tag)
        top = self.plot.viewRange()[1][1]
        for span, tag, m in zip(self._spans, self._tags, self.marks, strict=False):
            hue = (self.theme.status_color("error") if self.is_reject(m)
                   else note_color(self.theme))  # fmt: skip
            color = QColor(hue)
            color.setAlpha(55)
            span.setBrush(color)
            # a mark without duration still shows, as a thin span
            span.setRegion((m["onset"], m["onset"] + max(m["duration"], 0.01)))
            span.setVisible(True)
            tag.setText(str(m["label"]), color=hue)
            tag.setPos(float(m["onset"]), top)
            tag.setVisible(True)
        for item in [*self._spans[len(self.marks) :], *self._tags[len(self.marks) :]]:
            item.setVisible(False)

    def _update_points(self) -> None:
        """The review points on the traces (dashed: to answer; green:
        answered), on the coverage bar, and the counter."""
        if not self.points:
            return
        while len(self._point_spans) < len(self.points):
            span = pg.LinearRegionItem(movable=False, brush=QColor(0, 0, 0, 0))
            span.setZValue(-4)
            self.plot.addItem(span)
            self._point_spans.append(span)
        # dashed: as proposed (accent: no answer yet); solid: edited; red: no
        colors = {"": self.theme.accent, "accepted": self.theme.status_color("ready"),
                  "edited": self.theme.status_color("ready"),
                  "rejected": self.theme.status_color("error")}  # fmt: skip
        verdicts = [self.verdict_of(p) for p in self.points]
        for i, (span, point, verdict) in enumerate(zip(
                self._point_spans, self.points, verdicts, strict=False)):  # fmt: skip
            pen = pg.mkPen(colors[verdict], width=2 if i == self.point_index else 1,
                           style=Qt.PenStyle.SolidLine if verdict == "edited"
                           else Qt.PenStyle.DashLine)  # fmt: skip
            for line in span.lines:
                line.setPen(pen)
            t0 = float(point["onset"])
            span.setRegion((t0, t0 + max(float(point["duration"]), 0.01)))
            span.setVisible(point.get("label") != BAD_CHANNEL)  # no span to show
        answered = sum(bool(v) for v in verdicts)
        at = "–" if self.point_index is None else str(self.point_index + 1)  # noqa: RUF001
        self.point_label.setText(f"Suggestion {at}/{len(self.points)} · "
                                 f"{answered} answered")  # fmt: skip
        self.coverage.points = [(float(p["onset"]), bool(v))
                                for p, v in zip(self.points, verdicts,
                                                strict=True)]  # fmt: skip
        self.coverage.update()
        self.suggestions.setRowCount(len(self.points))
        for row, (p, verdict) in enumerate(zip(self.points, verdicts, strict=True)):
            what = str(p["label"]) + (f" {p['channel']}" if p.get("channel") else "")
            texts = (f"{float(p['onset']):.3f}", what, str(p.get("origin") or ""),
                     VERDICT_TEXT[verdict])  # fmt: skip
            for col, text in enumerate(texts):
                item = QTableWidgetItem(text)
                if col == 3:
                    item.setForeground(QColor(colors[verdict]))
                self.suggestions.setItem(row, col, item)

    def _update_coverage(self) -> None:
        bar = self.coverage
        bar.viewed = self.viewed
        bar.marks = [(float(m["onset"]), float(m["duration"]), self.is_reject(m))
                     for m in self.marks]  # fmt: skip
        bar.shown_span = self._view
        bar.update()
        n = len(self.marks)
        cut = sum(float(m["duration"]) for m in self.marks if self.is_reject(m))
        self.progress.setText(
            f"Reviewed {covered(self.viewed, self.duration):.0%} · {n} mark"
            f"{'s' if n != 1 else ''} · {cut:.1f} s rejected"
        )

    # -- answer -----------------------------------------------------------------------

    def submit(self) -> None:
        left = sum(not self.verdict_of(p) for p in self.points)
        if left and self.decision == "verify":
            QMessageBox.warning(
                self, "Suggestions left",
                f"{left} of {len(self.points)} suggestions have no answer yet. "
                "Answer each with Y (yes), N (no) or E (edit) to save.",
            )  # fmt: skip
            return
        if left:
            ask = QMessageBox.question(
                self, "Suggestions left",
                f"{left} of {len(self.points)} suggestions have no answer (they "
                "are saved as rejected). Save the marks and continue anyway?",
            )  # fmt: skip
            if ask != QMessageBox.StandardButton.Yes:
                return
        part = covered(self.viewed, self.duration)
        if not self.points and not self.import_mode and part < FULL:
            ask = QMessageBox.question(
                self, "Not all reviewed",
                f"Only {part:.0%} of the recording has been shown. Save the "
                "marks and continue anyway?",
            )  # fmt: skip
            if ask != QMessageBox.StandardButton.Yes:
                return
        self.answered = True
        rejected = [{"onset": r["onset"], "duration": r["duration"],
                     "label": r["label"], "suggestion": dict(r),
                     "verdict": "rejected"} for r in self.rejected]  # fmt: skip
        self._submit([dict(m) for m in self.marks] + rejected,
                     [[round(a, 6), round(b, 6)] for a, b in self.viewed],
                     list(self.bads))  # fmt: skip
        self.close()

    def cancel(self) -> None:
        self.answered = True
        self._cancel()
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self.answered and self.import_mode:
            if self._history:  # something changed
                ask = QMessageBox.question(
                    self, "Discard the review?",
                    "Close without saving the changes to this review?",
                )  # fmt: skip
                if ask != QMessageBox.StandardButton.Yes:
                    event.ignore()
                    return
            self.answered = True
            self._cancel()
        elif not self.answered:
            ask = QMessageBox.question(
                self, "Stop the run?",
                "The offline run waits for this review. Closing stops the run "
                "(nothing is saved). Stop it?",
            )  # fmt: skip
            if ask != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.answered = True
            self._cancel()
        super().closeEvent(event)
