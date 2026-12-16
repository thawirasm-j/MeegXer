"""Inspector: every parameter of the selected strip, generated from its manifest.

Laid out as cards: a header (title, group, what the strip does), the settings
(main ones first, on/off switches in a two-column grid), the advanced settings
(folded away in friendly mode), then calibration, the channel types the strip
processes and the values shown on the strip.
"""

from __future__ import annotations

import html
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from meegxer.gui.accessible import name as accessible_name
from meegxer.gui.accessible import name_form
from meegxer.gui.labels import (
    SAVE_ENDINGS,
    SHOWN_IN_MS,
    choice_label,
    param_label,
    unit_label,
)
from meegxer.gui.names import title
from meegxer.gui.pipeline_doc import (
    BIDS_ENTITIES,
    BIDS_SOURCE,
    LSL_SOURCE,
    MAX_STRIP_PARAMS,
    PipelineDoc,
    StripNode,
    subjects_text,
)
from meegxer.gui.plain import tip as plain_tip
from meegxer.gui.plain import web_link
from meegxer.gui.theme import DEFAULT_GROUPS, Theme

# greyed text in an empty field: what leaving it empty means
PLACEHOLDERS = {("meegxer.core.bids", "subject"): "All subjects"}

# the LSL input's stream names, with a Detect… button: the kind of stream each
# reads (list_lsl) and the parameter that narrows it by type
STREAM_PARAMS = {
    (LSL_SOURCE, "stream_name"): ("signal", "stream_type"),
    (LSL_SOURCE, "marker_stream"): ("markers", "marker_type"),
}

# finds the LSL streams (the daemon's list_lsl); None: could not ask
StreamFinder = Callable[[], list[dict[str, Any]] | None]

CHANNEL_TYPES = ("eeg", "eog", "emg", "ecg", "resp", "misc")
CHANNEL_TYPE_NAMES = {
    "eeg": "EEG",
    "eog": "Eye (EOG)",
    "emg": "Muscle (EMG)",
    "ecg": "Heart (ECG)",
    "resp": "Breathing",
    "misc": "Other",
}
STATUS_NAMES = {
    "ready": "calibrated and running",
    "uncalibrated": "not calibrated yet",
    "calibrating": "calibrating…",
    "needs-refit": "needs calibrating again (something before it changed)",
    "bypassed": "passing data through uncalibrated",
    "stopped": "pipeline stopped",
    "error": "error (see the log)",
    "waiting": "waiting for its stream (no samples coming in)",
}


class _Number(QDoubleSpinBox):
    """A float field without trailing zeros (``500 Hz``, not ``500.000 Hz``)."""

    def textFromValue(self, value: float) -> str:
        text = f"{value:.{self.decimals()}f}"
        # only decimals lose their trailing zeros: 200 ms stays 200, not 2
        return text.rstrip("0").rstrip(".") if "." in text else text


# settings that are event labels, comma-separated (picked from the input's
# events), and what an empty one means
# a setting used only when another has a value (the Epochs strip's custom
# baseline): greyed out otherwise, saying which value turns it on
USED_WHEN: dict[tuple[str, str], tuple[str, str]] = {
    ("meegxer.nodes.epochs", "baseline_start"): ("baseline", "custom"),
    ("meegxer.nodes.epochs", "baseline_end"): ("baseline", "custom"),
}

LABEL_PARAMS: dict[tuple[str, str], str] = {
    ("meegxer.nodes.csp", "classes"): "Choose the classes",
    ("meegxer.nodes.lda", "classes"): "Choose the classes",
    ("meegxer.nodes.epochs", "events"): "Every event",
}


def specs_all(doc: Any, strip: StripNode) -> list[dict[str, Any]]:
    """Every parameter of the strip's node (friendly and advanced)."""
    if doc is not None:
        return list(doc.manifest(strip)["params"])
    return []


def split_labels(text: str) -> list[str]:
    return [t.strip() for t in str(text).split(",") if t.strip()]


class LabelPicker(QWidget):
    """Event labels, comma-separated, picked from the labels the input's events
    have (a menu of check boxes). In Advanced mode (``editable``) the text can
    be typed too, for labels the input does not have yet (live markers, a
    strip's events). ``finished`` reports a final value."""

    finished = Signal()

    def __init__(
        self, value: str, labels: list[str], editable: bool, empty: str
    ) -> None:
        super().__init__()
        self.labels, self.empty = list(labels), empty
        self.chosen = split_labels(value)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.line: QLineEdit | None = None
        self.button = QToolButton()
        self.button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu = QMenu(self.button)
        self.button.setMenu(self.menu)
        if editable:
            self.line = QLineEdit(", ".join(self.chosen))
            self.line.setPlaceholderText(empty)
            self.line.editingFinished.connect(self._typed)
            lay.addWidget(self.line, 1)
            self.button.setText("▾")
            self.button.setAccessibleName("Pick event labels")
        else:
            self.button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            grow = QSizePolicy.Policy
            self.button.setSizePolicy(grow.Expanding, grow.Fixed)
        lay.addWidget(self.button, 0 if editable else 1)
        self.button.setEnabled(bool(labels))
        self.button.setToolTip(
            "Pick from the input's event labels" if labels
            else "The input has no events yet"
            + ("" if editable else " (Advanced mode: type the labels)")
        )  # fmt: skip
        self._fill_menu()
        self._show()

    def _fill_menu(self) -> None:
        self.menu.clear()
        for label in [*self.labels, *(c for c in self.chosen if c not in self.labels)]:
            action = self.menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(label in self.chosen)
            action.toggled.connect(lambda on, lb=label: self._toggle(lb, on))

    def _toggle(self, label: str, on: bool) -> None:
        if on and label not in self.chosen:
            self.chosen.append(label)
        elif not on and label in self.chosen:
            self.chosen.remove(label)
        order = {lb: i for i, lb in enumerate(self.labels)}  # the input's order
        self.chosen.sort(key=lambda lb: order.get(lb, len(order)))
        self._show()
        self.finished.emit()

    def _typed(self) -> None:
        assert self.line is not None
        self.chosen = split_labels(self.line.text())
        self._fill_menu()
        self.finished.emit()

    def _show(self) -> None:
        text = ", ".join(self.chosen)
        if self.line is not None:
            self.line.setText(text)
        else:
            missing = [c for c in self.chosen if self.labels and c not in self.labels]
            shown = text or self.empty
            self.button.setText(shown + (" (not in the input)" if missing else ""))

    def text(self) -> str:
        return ", ".join(self.chosen)


class PathEdit(QWidget):
    """A path parameter (manifest ``path``, spec 0.2.20): its text box and a
    Browse… button that opens the matching dialog (a file to read, a folder, or
    a file to write). ``finished`` reports a final value, typed or browsed."""

    finished = Signal()

    def __init__(
        self, value: str, kind: str, extensions: list[str], ending: str = ""
    ) -> None:
        super().__init__()
        self.kind, self.extensions, self.ending = kind, extensions, ending
        self.line = QLineEdit(value)
        room = self.line.fontMetrics().horizontalAdvance(value) + 24  # whole path
        self.line.setMinimumWidth(min(max(220, room), 480))
        self.button = QPushButton("Browse…")
        self.button.setToolTip({"file": "Choose a file", "folder": "Choose a folder",
                                "save": "Choose where to save"}[kind])  # fmt: skip
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        lay.addWidget(self.line, 1)
        lay.addWidget(self.button)
        self.line.editingFinished.connect(self.finished)
        self.button.clicked.connect(self.browse)

    def text(self) -> str:
        return self.line.text()

    def _start(self) -> str:
        current = Path(self.line.text()) if self.line.text() else None
        if current is None:
            return ""
        return str(current if self.kind == "folder" or current.is_dir()
                   else current.parent)  # fmt: skip

    def complete(self, name: str) -> str:
        """A name to save as, with the extension the writer takes, or the
        ending it insists on (``ending``: clean, clean.fif -> clean-ica.fif;
        another extension it takes, such as .set, is kept)."""
        suffix = Path(name).suffix.lower()
        if self.ending:
            tail = Path(self.ending).suffix.lower()  # .fif
            if name.lower().endswith(self.ending.lower()):
                return name
            if (
                suffix
                and suffix != tail
                and suffix in {e.lower() for e in self.extensions}
            ):
                return name
            return (name[: -len(tail)] if suffix == tail else name) + self.ending
        if self.extensions and suffix not in {e.lower() for e in self.extensions}:
            return name + self.extensions[0]
        return name

    def _filter(self) -> str:
        if not self.extensions:
            return "All files (*)"
        patterns = " ".join(f"*{e}" for e in self.extensions)
        return f"Supported files ({patterns});;All files (*)"

    def browse(self) -> None:
        if self.kind == "folder":
            chosen = QFileDialog.getExistingDirectory(self, "Choose a folder",
                                                      self._start())  # fmt: skip
        elif self.kind == "save":
            chosen, _ = QFileDialog.getSaveFileName(self, "Save as", self._start(),
                                                    self._filter())  # fmt: skip
            if chosen:
                chosen = self.complete(chosen)
        else:
            chosen, _ = QFileDialog.getOpenFileName(
                self, "Choose a file", self._start(), self._filter()
            )
        if chosen:
            self.line.setText(str(Path(chosen)))
            self.finished.emit()


def stream_text(stream: dict[str, Any]) -> str:
    """One found LSL stream, as its Detect… menu shows it:
    ``Muse · EEG · 4 ch · 256 Hz · on lab-pc``."""
    parts = [str(stream["name"])]
    if stream.get("type"):
        parts.append(str(stream["type"]))
    parts.append(f"{stream['channels']} ch")
    rate = float(stream.get("rate") or 0)
    parts.append(f"{rate:g} Hz" if rate > 0 else "irregular")
    if stream.get("host"):
        parts.append(f"on {stream['host']}")
    return " · ".join(parts).replace("&", "&&")


class StreamEdit(QWidget):
    """An LSL stream name: its text box and a Detect… button that lists the
    streams the daemon's machine can see (``finder``) of the ``kind`` the
    parameter reads (``signal`` or ``markers``) and fills the name of the one
    picked (``chosen``: the stream). ``finished`` reports a typed name."""

    finished = Signal()
    chosen = Signal(dict)

    def __init__(self, value: str, kind: str, finder: StreamFinder | None) -> None:
        super().__init__()
        self.kind, self.finder = kind, finder
        self.line = QLineEdit(value)
        self.line.setMinimumWidth(180)
        self.button = QPushButton("Detect…")
        self.button.setToolTip(
            "List the LSL streams on the network"
            if kind == "signal"
            else "List the LSL marker streams on the network"
        )
        self.button.setEnabled(finder is not None)
        self.menu: QMenu | None = None  # kept while it shows
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        lay.addWidget(self.line, 1)
        lay.addWidget(self.button)
        self.line.editingFinished.connect(self.finished)
        self.button.clicked.connect(self.detect)

    def text(self) -> str:
        return self.line.text()

    def build(self, streams: list[dict[str, Any]] | None) -> QMenu:
        """The menu of ``streams`` of this field's kind (a note when there are
        none, or when the daemon could not be asked)."""
        menu = QMenu(self)
        mine = [s for s in streams or [] if s.get("kind") == self.kind]
        for stream in mine:
            item = menu.addAction(stream_text(stream))
            item.setCheckable(True)
            item.setChecked(stream["name"] == self.line.text())
            item.triggered.connect(lambda _=False, s=stream: self.pick(s))
        if not mine:
            what = "LSL streams" if self.kind == "signal" else "LSL marker streams"
            note = (
                "Could not ask for the streams (see the log)"
                if streams is None
                else f"No {what} found: is the amplifier's LSL app sending?"
            )
            menu.addAction(note).setEnabled(False)
        return menu

    def detect(self) -> QMenu:
        streams = None
        if self.finder is not None:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                streams = self.finder()
            finally:
                QApplication.restoreOverrideCursor()
        self.menu = self.build(streams)
        self.menu.popup(self.button.mapToGlobal(self.button.rect().bottomLeft()))
        return self.menu

    def pick(self, stream: dict[str, Any]) -> None:
        self.line.setText(str(stream["name"]))
        self.chosen.emit(stream)


def _nice(x: float) -> float:
    """The nearest of 1, 2 or 5 times a power of ten (0.1, 0.2, 0.5, 1, 2, ...)."""
    exponent = math.floor(math.log10(x))
    mantissa = x / 10**exponent
    nice = min((1, 2, 5, 10), key=lambda m: abs(math.log10(m / mantissa)))
    return float(nice * 10.0**exponent)


def param_step(spec: dict[str, Any], value: Any) -> float:
    """How much one step (arrow key, wheel) changes a number: the manifest's
    ``step`` if given, else about a tenth of the value (rounded to 1, 2 or 5 x 10^n),
    no more than a tenth of the allowed range (a 0-1 threshold steps by 0.1)."""
    if spec.get("step"):
        return float(spec["step"])
    lo, hi = spec.get("min"), spec.get("max")
    span = hi - lo if lo is not None and hi is not None and hi > lo else None
    ref = abs(float(value or spec.get("default") or 0))
    if ref > 0:
        step = _nice(ref / 10)
    elif span:
        step = _nice(span / 10)
    else:
        step = 0.1
    if span:
        step = min(step, _nice(span / 10))
    if spec["type"] == "int":
        return float(max(1, round(step)) if ref >= 100 else 1)
    return step


def _editor(
    spec: dict[str, Any], value: Any, ms_step: float | None = None, ending: str = ""
) -> tuple[QWidget, Any]:
    """A control for one parameter and the signal that reports a final value.
    With ``ms_step`` a parameter in seconds is shown and edited in ms (the
    field keeps its ``scale``; ``_value`` turns it back into seconds). With
    ``ending`` a file to save is named with it (``-ica.fif``)."""
    kind = spec["type"]
    if kind == "float" and ms_step and spec.get("unit") == "s":
        ms = _Number()
        ms.setDecimals(0)
        ms.setRange(
            spec["min"] * 1e3 if spec["min"] is not None else -1e12,
            spec["max"] * 1e3 if spec["max"] is not None else 1e12,
        )
        ms.setValue(float(value) * 1e3)
        ms.setSingleStep(ms_step)
        ms.setSuffix(" ms")
        ms.setProperty("scale", 1e3)
        ms.setKeyboardTracking(False)
        return ms, ms.valueChanged
    if kind == "bool":
        box = QCheckBox(param_label(spec["name"], spec))
        box.setChecked(bool(value))
        return box, box.toggled
    if kind == "enum":
        combo = QComboBox()
        for choice in spec["choices"]:
            combo.addItem(choice_label(spec["name"], choice), choice)
        combo.setCurrentIndex(max(0, combo.findData(value)))
        return combo, combo.currentIndexChanged
    if kind == "string" and spec.get("path"):
        edit = PathEdit(str(value), spec["path"], list(spec.get("extensions") or []),
                        ending)  # fmt: skip
        return edit, edit.finished
    if kind == "string":
        line = QLineEdit(str(value))
        # wide enough for what it holds (event labels such as
        # stimulus/compatible/target_left, comma-separated)
        room = line.fontMetrics().horizontalAdvance(str(value)) + 24
        line.setMinimumWidth(min(max(line.sizeHint().width(), room, 220), 480))
        line.setCursorPosition(0)  # a long value shows its start
        return line, line.editingFinished
    spin: QSpinBox | QDoubleSpinBox
    if kind == "int":
        spin = QSpinBox()
        spin.setRange(
            int(spec["min"] if spec["min"] is not None else -(10**9)),
            int(spec["max"] if spec["max"] is not None else 10**9),
        )
        spin.setValue(int(value))
        spin.setSingleStep(int(param_step(spec, value)))
    else:
        spin = _Number()
        spin.setDecimals(3)
        spin.setRange(
            spec["min"] if spec["min"] is not None else -1e12,
            spec["max"] if spec["max"] is not None else 1e12,
        )
        spin.setValue(float(value))
        step = param_step(spec, value)
        spin.setSingleStep(step)
        spin.setDecimals(max(3, -math.floor(math.log10(step)) + 1))
    if spec.get("unit"):
        spin.setSuffix(f" {unit_label(spec['unit'])}")
    if "0 streams forever" in (spec.get("description") or ""):
        spin.setSpecialValueText("forever")
    spin.setKeyboardTracking(False)  # report when typing is done
    return spin, spin.valueChanged


# what an empty BIDS entity means for the BIDS input
BIDS_ANY = {"subject": "Every subject", "session": "Any session", "task": "Any task",
            "run": "Any run"}  # fmt: skip
# the Subject list's entries that are not subjects: open the checklist, and
# the subjects chosen there (a run option, PipelineDoc.run_subjects)
CHOOSE_SUBJECTS = "\x00choose"
CHOSEN_SUBJECTS = "\x00chosen"


def bids_combo(
    entity: str,
    value: str,
    choices: list[str] | None,
    editable: bool,
    note: str = "",
    chosen: list[str] | None = None,
) -> QComboBox:
    """A BIDS input's subject, session, task or run, picked from the values its
    dataset has (``choices``; None: the folder is not listed yet). Editable
    (advanced mode): anything may be typed too, the subject also as a list
    (``001,002``). The subject offers *Choose subjects…* (several), and shows
    those ``chosen`` when it names none."""
    combo = QComboBox()
    combo.addItem(BIDS_ANY[entity], "")
    if entity == "subject" and choices:
        combo.addItem("Choose subjects…", CHOOSE_SUBJECTS)
        if chosen and not value:
            combo.addItem(subjects_text(chosen), CHOSEN_SUBJECTS)
            value = CHOSEN_SUBJECTS
    for choice in choices or []:
        combo.addItem(choice, choice)
    if value and combo.findData(value) < 0:  # typed, or another dataset's
        combo.addItem(f"{value} (not in the dataset)" if choices else value, value)
    combo.setCurrentIndex(max(0, combo.findData(value)))
    if editable:
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    elif not choices:
        combo.setEnabled(False)  # nothing to pick from: the folder first
    tip = note or ("" if choices else "Choose the dataset's folder first")
    combo.setProperty("tip", tip)
    return combo


def _value(widget: QWidget) -> Any:
    if isinstance(widget, QCheckBox):
        return widget.isChecked()
    if isinstance(widget, QComboBox) and widget.isEditable():
        text = widget.currentText().strip()
        index = widget.findText(text)  # a listed item: its value, else as typed
        return widget.itemData(index) if index >= 0 else text
    if isinstance(widget, QComboBox):
        return widget.currentData()
    if isinstance(widget, QLineEdit | PathEdit | LabelPicker | StreamEdit):
        return widget.text()
    if isinstance(widget, QSpinBox | QDoubleSpinBox):
        scale = widget.property("scale")  # shown in ms, kept in seconds
        return widget.value() / scale if scale else widget.value()
    raise TypeError(widget)


def _reference_text(ref: dict[str, str]) -> str:
    if ref.get("doi"):
        return f"{ref['citation']} https://doi.org/{ref['doi']}"
    if ref.get("url"):
        return f"{ref['citation']} {ref['url']}"
    return ref["citation"]


def _card(heading: str, note: str = "") -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("card")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(10, 8, 10, 10)
    lay.setSpacing(6)
    head = QLabel(heading)
    head.setObjectName("section")
    lay.addWidget(head)
    if note:
        text = QLabel(note)
        text.setObjectName("muted")
        text.setWordWrap(True)
        lay.addWidget(text)
    return card, lay


def _grid(widgets: list[QWidget], columns: int = 2) -> QGridLayout:
    grid = QGridLayout()
    grid.setHorizontalSpacing(16)
    grid.setVerticalSpacing(4)
    for i, w in enumerate(widgets):
        grid.addWidget(w, i // columns, i % columns)
    for c in range(columns):
        grid.setColumnStretch(c, 1)
    return grid


class Inspector(QScrollArea):
    param_changed = Signal(str, str, object)  # strip id, name, value
    strip_params_changed = Signal(str, list)
    input_changed = Signal(str, str)  # strip id, the strip it reads ("" = nearest)
    channel_types_changed = Signal(str, list)
    pass_uncalibrated_changed = Signal(str, bool)
    clear_calibration = Signal(str)
    calibrate = Signal(str, float)
    arm = Signal(str, bool)  # an action sink: armed by hand (rule 9)

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setObjectName("panel")
        self.theme: Theme | None = None
        self.advanced_open: bool | None = None  # None: follow the mode
        self._advanced_mode = False
        self._shown: str | None = None  # the strip on show, to keep the scroll
        self._doc: PipelineDoc | None = None  # the document on show
        self.find_streams: StreamFinder | None = None  # set by the main window
        self.show_empty()

    def apply_theme(self, theme: Theme) -> None:
        self.theme = theme

    def show_empty(self) -> None:
        self._shown = None
        hint = QLabel("Select a strip to see all of its settings.")
        hint.setObjectName("muted")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._replace(hint)

    def _replace(self, page: QWidget) -> None:
        # Editing a value rebuilds the inspector while Qt is still delivering that
        # event (wheel, Enter) to the old editor: setWidget would delete the editor
        # under it, so delete the old page later instead. takeWidget leaves it
        # without a parent, a top-level window (on Windows a visible one flashes
        # up): hide it first and keep it a hidden child until it is deleted.
        old = self.widget()
        if old is not None:
            old.hide()
        old = self.takeWidget()
        self.setWidget(page)
        if old is not None:
            old.setParent(self)
            old.deleteLater()

    def show_strip(
        self,
        doc: PipelineDoc,
        strip: StripNode,
        *,
        advanced: bool,
        running: bool,
        node_status: dict[str, Any],
    ) -> None:
        if advanced != self._advanced_mode:  # a mode switch resets the fold
            self._advanced_mode, self.advanced_open = advanced, None
        # the same strip again (a value changed): stay where the user was
        keep = self.verticalScrollBar().value() if strip.id == self._shown else 0
        self._shown = strip.id
        self._doc = doc
        manifest = doc.manifest(strip)
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(10)
        lay.addWidget(self._header(doc, strip, manifest, advanced))

        live = set(manifest.get("live_params", []))
        is_processor = manifest["role"] == "processor"
        main_specs = [p for p in manifest["params"] if not p.get("advanced")]
        main_specs.sort(key=lambda p: not p.get("primary"))  # main ones first
        if strip.node == BIDS_SOURCE:  # the folder, then what to read in it
            order = ["root", *BIDS_ENTITIES]
            main_specs.sort(key=lambda p: order.index(p["name"])
                            if p["name"] in order else len(order))  # fmt: skip
        more_specs = [p for p in manifest["params"] if p.get("advanced")]

        def restart_note(name: str) -> str:
            if running and not is_processor:
                return "Changing this restarts the pipeline."
            if running and name not in live:
                return "Changing this restarts this strip's filter state."
            return ""

        if manifest["inputs"] and (manifest["inputs"][0]["type"] == "features"
                                   or doc.rail_choices(strip)):  # fmt: skip
            lay.addWidget(self._reads(doc, strip))
        if main_specs:
            card, card_lay = _card("Settings")
            self._fill(card_lay, strip, main_specs, restart_note)
            lay.addWidget(card)
        if more_specs:
            lay.addWidget(self._advanced(strip, more_specs, restart_note))
        if not manifest["params"]:
            note = QLabel("This strip has no settings.")
            note.setObjectName("muted")
            lay.addWidget(note)

        if manifest.get("requires_fit") and doc.mode == "live":
            lay.addWidget(self._calibration(strip, node_status, running))
        elif manifest.get("requires_fit"):
            card, _ = _card(
                "Calibration",
                "Offline runs fit this strip on the whole recording. The fit is "
                "reused while the input and the strips before it stay the same.",
            )
            lay.addWidget(card)
        if manifest.get("category") == "actions":
            lay.addWidget(self._arming(strip, node_status, running, doc.mode))
        if manifest.get("authors") or manifest.get("references"):
            lay.addWidget(self._credits(manifest))
        if advanced and is_processor:
            lay.addWidget(self._channel_types(strip, doc.processed_types(strip)))
        if advanced and manifest["params"]:
            lay.addWidget(self._strip_picker(doc, strip))
        lay.addStretch(1)
        self._replace(page)
        if keep:
            page.adjustSize()  # lay the new page out now, so the range is known
            self.verticalScrollBar().setValue(keep)

    def _header(
        self,
        doc: PipelineDoc,
        strip: StripNode,
        manifest: dict[str, Any],
        advanced: bool,
    ) -> QWidget:
        group = doc.group(strip)
        band = self.theme.group_color(group) if self.theme else DEFAULT_GROUPS[group]
        card = QFrame()
        card.setObjectName("card")
        card.setStyleSheet(f"QFrame#card {{ border-left: 4px solid {band}; }}")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(12, 8, 10, 10)
        lay.setSpacing(3)
        is_source = manifest["role"] == "source"
        name = QLabel(
            f"Input: {title(strip.node, strip.params)}"
            if is_source
            else title(strip.node, strip.params)
        )
        name.setObjectName("heading")
        lay.addWidget(name)
        sub = doc.group_label(strip)
        if advanced:
            sub += f" · {strip.id} · {strip.node} {manifest['version']}"
        else:
            sub += f" · version {manifest['version']}"
        kind = QLabel(sub)
        kind.setStyleSheet(f"color: {band}; font-weight: 600;")
        lay.addWidget(kind)
        if manifest.get("description"):
            desc = QLabel(manifest["description"])
            desc.setTextFormat(Qt.TextFormat.PlainText)  # a plugin's: as written
            desc.setObjectName("muted")
            desc.setWordWrap(True)
            lay.addWidget(desc)
        return card

    def _fill(
        self,
        lay: QVBoxLayout,
        strip: StripNode,
        specs: list[dict[str, Any]],
        restart_note: Any,
    ) -> None:
        """Values in a form; on/off switches in a two-column grid below it."""
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(6)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        switches: list[QWidget] = []
        for spec in specs:
            name = spec["name"]
            key = (strip.node, name)
            value = strip.params.get(name, spec["default"])
            signals: list[Any]
            editor: QWidget
            if key in LABEL_PARAMS and self._doc is not None:
                labels, empty = self._doc.event_labels, LABEL_PARAMS[key]
                free = self._advanced_mode  # Advanced: labels may be typed too
                picker = LabelPicker(str(value or ""), labels, free, empty)
                editor, signals = picker, [picker.finished]
            elif strip.node == BIDS_SOURCE and name in BIDS_ENTITIES and self._doc:
                listing = self._doc.bids_listing or {}
                combo = bids_combo(name, str(value or ""),
                                   self._doc.bids_choices(strip, name),
                                   self._advanced_mode,
                                   str(listing.get("note") or ""),
                                   self._doc.run_subjects)  # fmt: skip
                editor, signals = combo, [combo.activated]
                typed = combo.lineEdit() if combo.isEditable() else None
                if typed is not None:
                    signals.append(typed.editingFinished)
            elif key in STREAM_PARAMS:
                kind, type_param = STREAM_PARAMS[key]
                stream_edit = StreamEdit(str(value or ""), kind, self.find_streams)
                stream_edit.chosen.connect(
                    lambda s, n=name, t=type_param: self._stream_chosen(strip, n, t, s)
                )
                editor, signals = stream_edit, [stream_edit.finished]
            else:
                if self._doc is not None and spec.get("unit"):  # the input's
                    spec = {**spec, "unit": self._doc.param_unit(strip, spec)}
                editor, changed = _editor(spec, value, SHOWN_IN_MS.get(key),
                                          SAVE_ENDINGS.get(key, ""))  # fmt: skip
                signals = [changed]
            for signal in signals:
                signal.connect(
                    lambda *_, n=name, w=editor: self.param_changed.emit(
                        strip.id, n, _value(w)
                    )
                )
            tip = "\n".join(
                t for t in (spec.get("description") or "", restart_note(name),
                            str(editor.property("tip") or "")) if t
            )  # fmt: skip
            editor.setToolTip(plain_tip(tip))
            if spec["type"] == "bool":
                switches.append(editor)
                continue
            if spec["type"] == "string":  # at least 260, or what it holds
                editor.setMinimumWidth(max(260, editor.minimumWidth()))
                hint = PLACEHOLDERS.get((strip.node, name))
                if hint and isinstance(editor, QLineEdit):
                    editor.setPlaceholderText(hint)
            elif spec["type"] == "enum":  # its longest choice whole, up to 360
                editor.setMinimumWidth(180)  # the layout gives it its size hint,
                editor.setMaximumWidth(360)  # measured once styled
            else:
                editor.setFixedWidth(180)
            label = QLabel(param_label(name, spec))
            label.setToolTip(plain_tip(tip))
            if key in USED_WHEN:
                other, needed = USED_WHEN[key]
                other_spec = next(p for p in specs_all(self._doc, strip)
                                  if p["name"] == other)  # fmt: skip
                used = strip.params.get(other, other_spec["default"]) == needed
                why = (f"Used only when {param_label(other, other_spec)} is "
                       f"{choice_label(other, needed)}")  # fmt: skip
                editor.setEnabled(used)
                label.setEnabled(used)
                if not used:
                    editor.setToolTip(plain_tip(f"{why}\n{tip}") if tip else why)
                    label.setToolTip(why)
            form.addRow(label, editor)
        if form.rowCount():
            lay.addLayout(form)
            name_form(form)  # each field named by its label (screen readers)
        if switches:
            lay.addLayout(_grid(switches))

    def _stream_chosen(
        self, strip: StripNode, name: str, type_param: str, stream: dict[str, Any]
    ) -> None:
        """A stream picked from Detect…: its name, and its type where the
        strip asks for another type (so it would not be found)."""
        wanted = str(strip.params.get(type_param) or "")
        found = str(stream.get("type") or "")
        if wanted and wanted != found:
            self.param_changed.emit(strip.id, type_param, found)
        self.param_changed.emit(strip.id, name, str(stream["name"]))

    def _advanced(
        self, strip: StripNode, specs: list[dict[str, Any]], restart_note: Any
    ) -> QWidget:
        """Advanced settings, folded away in friendly mode (open in advanced)."""
        is_open = (
            self._advanced_mode if self.advanced_open is None else self.advanced_open
        )
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(10, 6, 10, 8)
        toggle = QToolButton()
        toggle.setObjectName("section")
        toggle.setCheckable(True)
        toggle.setChecked(is_open)
        toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        toggle.setArrowType(
            Qt.ArrowType.DownArrow if is_open else Qt.ArrowType.RightArrow
        )
        toggle.setText(f"Advanced settings ({len(specs)})")
        colour = f"color: {self.theme.text};" if self.theme else ""
        toggle.setStyleSheet(
            "QToolButton, QToolButton:checked { border: none; background: "
            f"transparent; {colour} font-weight: 600; padding: 0; }}"
        )
        lay.addWidget(toggle)
        body = QWidget()
        body.setObjectName("cardbody")
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(0, 0, 0, 0)
        self._fill(body_lay, strip, specs, restart_note)
        # into the card before it is shown: a widget shown with no parent is a
        # window of its own (it flashed up on each strip click, advanced mode)
        lay.addWidget(body)
        body.setVisible(is_open)

        def flip(on: bool) -> None:
            self.advanced_open = on
            body.setVisible(on)
            toggle.setArrowType(
                Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow
            )

        toggle.toggled.connect(flip)
        return card

    def _calibration(
        self, strip: StripNode, node_status: dict[str, Any], running: bool
    ) -> QWidget:
        status = node_status.get("status", "stopped")
        card, lay = _card(
            "Calibration",
            "Records this much input, fits the strip on it, then processes with "
            "the fit.",
        )
        state = QLabel(f"Status: {STATUS_NAMES.get(status, status)}")
        if self.theme:
            state.setStyleSheet(f"color: {self.theme.status_color(status)};")
        lay.addWidget(state)
        row = QHBoxLayout()
        row.addWidget(QLabel("Record"))
        seconds = _Number()
        accessible_name(seconds, "Record (seconds)")
        seconds.setDecimals(1)
        seconds.setRange(1, 3600)
        seconds.setValue(60)
        seconds.setSuffix(" s")
        row.addWidget(seconds)
        go = QPushButton("Calibrate")
        go.setObjectName("primary")
        go.setEnabled(running)
        go.setToolTip(
            "Record this much input, fit, then run"
            if running
            else "Start the pipeline to calibrate"
        )
        go.clicked.connect(lambda: self.calibrate.emit(strip.id, seconds.value()))
        row.addWidget(go)
        row.addStretch(1)
        clear = QPushButton("Clear calibration")
        clear.clicked.connect(lambda: self.clear_calibration.emit(strip.id))
        row.addWidget(clear)
        lay.addLayout(row)
        passthrough = QCheckBox("Pass data through while not calibrated")
        passthrough.setChecked(strip.pass_uncalibrated)
        passthrough.setToolTip(
            "Off (default): nothing passes this strip until it is "
            "calibrated.\nOn: data passes unprocessed and is "
            "marked as bypassed."
        )
        passthrough.toggled.connect(
            lambda on: self.pass_uncalibrated_changed.emit(strip.id, on)
        )
        lay.addWidget(passthrough)
        return card

    def _arming(
        self, strip: StripNode, node_status: dict[str, Any], running: bool, mode: str
    ) -> QWidget:
        """An action sink's switch (rule 9): off until armed by hand, for this
        run only; Esc, this switch or Stop disarm it."""
        armed = bool(node_status.get("armed"))
        card, lay = _card(
            "Armed",
            "It acts (presses keys) only while armed: by hand, for this live run. "
            "Esc, this switch or Stop disarm it. MeegXer is not a medical device.",
        )
        state = QLabel(
            f"<b>ARMED</b>: pressed {node_status.get('pressed', 0)}, dropped "
            f"{node_status.get('dropped', 0)} (over the rate)"
            if armed
            else "Disarmed"
        )
        if armed and self.theme is not None:
            state.setStyleSheet(f"color: {self.theme.status_color('armed')};")
        lay.addWidget(state)
        switch = QPushButton("Disarm" if armed else "Arm")
        switch.setObjectName("" if armed else "primary")
        switch.setEnabled(armed or (running and mode == "live"))
        switch.setToolTip(
            "Stop acting" if armed
            else "Act on its events until disarmed" if running and mode == "live"
            else "Start the live run to arm it (batch runs never act)"
        )  # fmt: skip
        switch.clicked.connect(lambda: self.arm.emit(strip.id, not armed))
        lay.addWidget(switch)
        return card

    def _credits(self, manifest: dict[str, Any]) -> QWidget:
        """Who made the strip and what to cite when using it."""
        card, lay = _card("Credits")
        refs = manifest.get("references") or []
        lines = []
        if manifest.get("authors"):
            lines.append("By " + html.escape(", ".join(manifest["authors"])))
        if manifest.get("license"):
            lines.append("Licence: " + html.escape(manifest["license"]))
        if lines:
            who = QLabel("<br>".join(lines))
            who.setWordWrap(True)
            lay.addWidget(who)
        if refs:
            heading = QLabel("Please cite:")
            heading.setObjectName("muted")
            lay.addWidget(heading)
            colour = f" style='color:{self.theme.accent}'" if self.theme else ""
            items = []
            for ref in refs:
                text = html.escape(ref["citation"])
                if ref.get("doi"):
                    link, shown = f"https://doi.org/{ref['doi']}", f"doi:{ref['doi']}"
                elif ref.get("url") and web_link(ref["url"]):
                    link = shown = ref["url"]
                elif ref.get("url"):  # not a web link: shown, not opened
                    text += " " + html.escape(ref["url"])
                    link = shown = ""
                else:
                    link = shown = ""
                if link:
                    href = html.escape(link)
                    text += f' <a href="{href}"{colour}>{html.escape(shown)}</a>'
                items.append(f"<li>{text}</li>")
            listing = QLabel(
                "<ol style='margin-left:-20px'>" + "".join(items) + "</ol>"
            )
            listing.setWordWrap(True)
            listing.setOpenExternalLinks(True)
            listing.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextBrowserInteraction
            )
            lay.addWidget(listing)
            copy = QPushButton("Copy references")
            copy.setToolTip("Copy the references as text, for a methods section")
            copy.clicked.connect(
                lambda: QApplication.clipboard().setText(
                    "\n".join(_reference_text(r) for r in refs)
                )
            )
            row = QHBoxLayout()
            row.addWidget(copy)
            row.addStretch(1)
            lay.addLayout(row)
        return card

    def _channel_types(self, strip: StripNode, chosen: list[str]) -> QWidget:
        """Which channel types this strip processes; the rest pass through it."""
        card, lay = _card(
            "Channels processed", "Other channel types pass through untouched."
        )
        boxes: list[tuple[str, QCheckBox]] = []

        def changed() -> None:
            picked = [t for t, b in boxes if b.isChecked()]
            if not picked:  # at least one type: keep EEG
                boxes[0][1].setChecked(True)
                return
            self.channel_types_changed.emit(strip.id, picked)

        for kind in CHANNEL_TYPES:
            b = QCheckBox(CHANNEL_TYPE_NAMES[kind])
            b.setChecked(kind in chosen)
            b.toggled.connect(lambda _: changed())
            boxes.append((kind, b))
        lay.addLayout(_grid([b for _, b in boxes], columns=3))
        return card

    def _reads(self, doc: PipelineDoc, strip: StripNode) -> QWidget:
        """The line this strip draws from (docs/RAILS.md): a feature rail, or for
        a strip on the signal the signal or a rail output such as the ICs."""
        on_signal = doc.manifest(strip)["inputs"][0]["type"] == "signal"
        what = "line" if on_signal else "feature rail"
        card, lay = _card("Reads", f"The {what} this strip draws from.")
        choices = doc.rail_choices(strip) if on_signal else doc.input_choices(strip)
        box = QComboBox()
        box.setObjectName("reads")
        if not choices:
            box.addItem("No feature rail before this strip", "")
            box.setEnabled(False)
        else:
            if on_signal:
                box.addItem("The signal", "")
            else:
                box.addItem(f"Nearest ({doc.choice_label(choices[0])})", "")
            for sid in choices:
                box.addItem(doc.choice_label(sid), sid)
            box.setCurrentIndex(max(0, box.findData(strip.input)) if strip.input else 0)
        box.currentIndexChanged.connect(
            lambda _: self.input_changed.emit(strip.id, str(box.currentData()))
        )
        lay.addWidget(box)
        return card

    def _strip_picker(self, doc: PipelineDoc, strip: StripNode) -> QWidget:
        card, lay = _card(
            "Shown on the strip", f"Pick up to {MAX_STRIP_PARAMS} values."
        )
        shown = doc.shown_params(strip, advanced=True)
        boxes: list[tuple[str, QCheckBox]] = []

        def changed() -> None:
            chosen = [name for name, b in boxes if b.isChecked()]
            for _, b in boxes:
                b.setEnabled(b.isChecked() or len(chosen) < MAX_STRIP_PARAMS)
            self.strip_params_changed.emit(strip.id, chosen)

        for spec in doc.manifest(strip)["params"]:
            b = QCheckBox(param_label(spec["name"], spec))
            b.setChecked(spec["name"] in shown)
            b.toggled.connect(lambda _: changed())
            boxes.append((spec["name"], b))
        for _, b in boxes:
            b.setEnabled(b.isChecked() or len(shown) < MAX_STRIP_PARAMS)
        lay.addLayout(_grid([b for _, b in boxes]))
        return card
