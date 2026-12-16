"""The MeegXer window: top bar, signal view, chain of strips, inspector and log.

A pure client of the daemon (docs/DESIGN.md §3.7): every action is a control
call; the signal view draws what arrives on the display stream (live) or what the
daemon serves from an offline run.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
import warnings
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
from PySide6.QtCore import QByteArray, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QCloseEvent,
    QDesktopServices,
    QGuiApplication,
    QKeySequence,
    QResizeEvent,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QProgressDialog,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from meegxer.core import settings as core_settings
from meegxer.core.bids_out import find_recordings
from meegxer.core.block import units_from_wire
from meegxer.core.control import RpcError
from meegxer.core.display import DisplayFrame, FeatureFrame
from meegxer.core.epoch_review import EPOCH_REVIEW_NODE
from meegxer.core.graph import check_document, positions_message
from meegxer.core.manifest import SPEC_VERSION, SpecVersionWarning
from meegxer.core.notices import LOCAL_CODE_NOTICE
from meegxer.core.passband import filters_from_wire
from meegxer.core.review import REVIEW_NODE
from meegxer.core.samples import ensure_recording
from meegxer.core.session import (
    free_text,
    is_placeholder,
    is_session,
    read_session,
    share_safe,
    state_from_json,
    write_session,
)
from meegxer.core.templates import TEMPLATES, template_pipeline
from meegxer.gui.buffers import FeatureBuffer, ProbeBuffer
from meegxer.gui.chain import ChainView
from meegxer.gui.colormaps import Maps
from meegxer.gui.colors import wheel_positions
from meegxer.gui.connection import DaemonLink
from meegxer.gui.elided import ElidedLabel
from meegxer.gui.epoch_review_window import EpochReviewWindow
from meegxer.gui.erp_view import Erp, ErpView
from meegxer.gui.feature_view import FeatureSeries, FeatureView
from meegxer.gui.focus import install as install_focus_mark
from meegxer.gui.fold import folding_bar
from meegxer.gui.history import (
    EditHistory,
    changed_params,
    describe_edit,
    same_structure,
)
from meegxer.gui.inspector import (
    CHOOSE_SUBJECTS,
    CHOSEN_SUBJECTS,
    Inspector,
)
from meegxer.gui.labels import param_label
from meegxer.gui.names import title
from meegxer.gui.pipeline_doc import (
    BIDS_SOURCE,
    ERP_PROBE,
    INPUT_UNIT_NODES,
    LIVE_ONLY_SOURCES,
    PipelineDoc,
    subjects_text,
    tap_id,
)
from meegxer.gui.recording_window import RecordingWindow
from meegxer.gui.review_window import ReviewWindow
from meegxer.gui.settings_dialog import SettingsDialog
from meegxer.gui.signal_view import (
    NO_UNIT,
    Panner,
    SignalView,
    StackedWindow,
    Window,
    display_unit,
)
from meegxer.gui.template_dialog import TemplateDialog
from meegxer.gui.theme import Theme, load_theme, stylesheet
from meegxer.gui.wheel import install_wheel_guard

DEFAULT_CHAIN: list[tuple[str, dict[str, Any]]] = [
    ("meegxer.nodes.iir_filter", {"kind": "highpass", "low": 1.0}),
    ("meegxer.nodes.notch", {}),
]

EPOCH_POINTS = 400  # samples per epoch and channel the epoch review draws
RECENT = 8  # pipelines and sessions on the Open button's menu
VIEW_KEEPS = 200  # the signal view's panel keeps this much height
VIEW_KEEPS_SHORT = 140  # ... on a window shorter than SHORT_WINDOW (beta B15)
SHORT_WINDOW = 600  # px: a laptop at 125 % (1366x768) has about 570
IMPORT_TAP = "import_review"  # the tap of a review at import's run


def resolve_theme(name: str) -> Theme:
    """A theme setting: a built-in theme's name, ``system`` (the operating
    system's choice: light or dark, and its high-contrast version when the
    system asks for more contrast) or a theme file (dark when it cannot be
    read)."""
    if name == "system":
        hints = QGuiApplication.styleHints()
        name = "light" if hints.colorScheme() == Qt.ColorScheme.Light else "dark"
        contrast = hints.accessibility().contrastPreference()
        if contrast == Qt.ContrastPreference.HighContrast:
            name = f"high-contrast-{name}"
    try:
        return load_theme(name)
    except (OSError, ValueError, KeyError, TypeError):
        return load_theme("dark")


NOT_A_MEDICAL_DEVICE = (
    "MeegXer is research software. It is not a medical device: it is not meant "
    "to diagnose, treat or monitor any condition, and its outputs (including "
    "key presses from the keyboard strip) must not be relied on for safety."
)


def about_text() -> str:
    """The About box: version, licence and the medical-device statement."""
    from meegxer.gui import __version__

    return (
        f"<b>MeegXer</b> {__version__}<br>A user-friendly mixer for EEG "
        "processing.<br>Licence: GPL-3.0.<br><br>"
        f"<b>Not a medical device.</b> {NOT_A_MEDICAL_DEVICE}"
    )


# what a failed control call was doing, in words (the log's start of line)
STERILE_TIP = (
    "Sterile mode: run the processing in a container with no network "
    "and a read-only filesystem (needs Docker or Podman). Isolation "
    "only: which code runs stays your choice."
)
FAILED_CALL = {
    "describe_source": "Could not read the input",
    "run_offline": "Could not run offline",
    "load_pipeline": "Could not load the pipeline",
    "start": "Could not start",
    "list_bids": "Could not read the BIDS dataset",
    "list_lsl": "Could not look for LSL streams",
    "sterile_status": "Could not check Sterile mode",
    "sterile_build": "Could not build the Sterile image",
}
_EXCEPTION_NAME = re.compile(r"^(?:[A-Za-z_][\w.]*\.)?[A-Z]\w*(?:Error|Exception): ")


def input_summary(info: dict[str, Any] | None) -> str:
    """What reading the input found, for its strip: channels, rate, length
    ("32 ch · 250 Hz · 2:00")."""
    if not info or not info.get("channels"):
        return ""
    parts = [f"{len(info['channels'])} ch", f"{float(info['sfreq']):g} Hz"]
    seconds = info.get("duration_s")
    if seconds:
        minutes, secs = divmod(round(float(seconds)), 60)
        hours, minutes = divmod(minutes, 60)
        parts.append(f"{hours}:{minutes:02d}:{secs:02d}" if hours
                     else f"{minutes}:{secs:02d}")  # fmt: skip
    return " · ".join(parts)


def plain_error(text: str) -> str:
    """An error as a person reads it: a traceback's last line, without the
    Python exception's name (``FileNotFoundError: input file not found: x``
    -> ``input file not found: x``)."""
    lines = [line.strip() for line in str(text).strip().splitlines() if line.strip()]
    last = lines[-1] if lines else str(text)
    while _EXCEPTION_NAME.match(last):
        last = _EXCEPTION_NAME.sub("", last, count=1)
    return last


_EXISTS = " exists, not saved (overwrite replaces it)"  # a sink's note (core)


def fresh(before: list[str], now: list[str]) -> list[str]:
    """The entries of ``now`` not in ``before``: both are the last few of one
    growing list, so the longest end of ``before`` that starts ``now`` was
    seen already."""
    for k in range(min(len(before), len(now)), 0, -1):
        if before[-k:] == now[:k]:
            return now[k:]
    return now


class MainWindow(QMainWindow):
    def __init__(
        self,
        link: DaemonLink,
        theme: Theme | None = None,
        *,
        owns_daemon: bool = False,
        settings: dict[str, Any] | None = None,
        state: dict[str, Any] | None = None,
    ) -> None:
        super().__init__()
        self.link = link
        self.owns_daemon = owns_daemon
        # preferences (settings.json) and what was remembered (state.json)
        self.settings = (
            settings if settings is not None else core_settings.load_settings()
        )
        self.state = state if state is not None else core_settings.load_state()
        self.scale = self.settings["appearance"]["scale"] / 100
        self.theme = theme or resolve_theme(self.settings["appearance"]["theme"])
        self.doc = PipelineDoc(link.call("list_nodes"))
        self.buffers: dict[str, ProbeBuffer] = {}
        self.feature_buffers: dict[str, FeatureBuffer] = {}
        self.erp_frames: dict[str, FeatureFrame] = {}  # an ERP tap's newest
        self.taps: dict[str, str] = {}
        # a tapped feature strip or rail output (e.g. "ica1:ics"): shown alone,
        # in place of the signal taps, until tapped again or a signal tap is
        self.view_tap: str | None = None
        self.selected: str | None = None
        self.advanced = False
        self.running = False
        self.statuses: dict[str, str] = {}
        self.node_status: dict[str, dict[str, Any]] = {}
        self.offline_probes: dict[str, dict[str, Any]] = {}
        self.offline_features: dict[str, dict[str, Any]] = {}
        self.offline_sfreq = 0.0
        self.offline_total = 0
        self.offline_state = ""
        self.offline_unsaved = 0  # files the last offline run did not save (existed)
        self._previewing = False  # the offline run under way only shows the input
        self._run_after_preview = False  # Run offline pressed during the preview
        # another pipeline was opened since the daemon's last offline run: its
        # results (another chain's) are not shown, until a run starts again
        self._offline_dropped = False
        self.history = EditHistory()  # undo and redo of the chain (M10.10)
        self._restoring = False  # an undo or redo is being applied
        self.offline_stopping = False  # stop_offline asked; the strip finishes
        self._unseen = 0  # log lines written while the log is hidden
        self.review_window: ReviewWindow | None = None  # a review strip waits
        self.epoch_window: EpochReviewWindow | None = None  # an epoch review waits
        self._input_notes: tuple[str, ...] = ()  # logged once per input
        self.import_window: ReviewWindow | None = None  # a review at import
        self._answered: dict[str, Any] | None = None  # until the run moves on
        self.offline_recordings: dict[str, Any] = {}  # an all-subjects BIDS run
        self._feature_cache: dict[str, tuple[tuple[Any, ...], FeatureSeries]] = {}
        self._erp_cache: dict[str, tuple[Any, float, Erp | None]] = {}
        self._offline_cache: dict[str, tuple[tuple[Any, ...], Window | None]] = {}
        self._offline_retry: dict[str, float] = {}  # when a failed reply is asked again
        # node -> (what it was read for, when, its sensors and mixing matrix)
        self._mixing: dict[str, tuple[tuple[Any, ...], float, Any]] = {}
        app = QApplication.instance()
        if isinstance(app, QApplication):
            install_wheel_guard(app)  # wheel scrolls panels, not unfocused values
        self.setWindowTitle("MeegXer")
        self.resize(1440, 900)
        self._build()
        shown = bool(self.state.get("log_visible", True))
        self.log_btn.setChecked(shown)
        self.show_log(shown)
        self._apply_view_settings()
        self._fill_recent()
        self._load_initial()
        self._mark_saved(new_history=True)  # what it starts with has nothing unsaved
        # recordings being recovered in the daemon, watched until written
        self._recovering: set[str] = set()
        self._build_timer = QTimer(self)  # follows a Sterile image build
        self._build_timer.timeout.connect(self._poll_sterile_build)
        self._build_shown = 0
        self._run_sterile = False  # the run being started is Sterile
        self._recovery_timer = QTimer(self)
        self._recovery_timer.timeout.connect(self._check_recoveries)
        self._closed = False  # the link is closed: nothing more to ask the daemon
        QTimer.singleShot(0, self.offer_recovery)  # once the window is up
        link.status.connect(self.on_status)
        link.frame.connect(self.on_frame)
        link.lost.connect(self._engine_lost)
        self._render = QTimer(self)
        self._render.timeout.connect(self.redraw)
        self._render.start(50)
        self.apply_theme(self.theme)

    # -- layout ---------------------------------------------------------------------

    def _build(self) -> None:
        root = QWidget()
        lay = QVBoxLayout(root)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(8)
        lay.addWidget(self._top_bar())

        splitter = QSplitter(Qt.Orientation.Vertical)
        signal_panel = QFrame()
        signal_panel.setObjectName("panel")
        sp = QVBoxLayout(signal_panel)
        sp.setContentsMargins(10, 8, 10, 8)
        self.view = SignalView(self.theme)
        self.view.stacked_requested.connect(self.show_stacked)
        self.feature_view = FeatureView(self.theme)
        self.erp_view = ErpView(self.theme)
        self.erp_view.reset_requested.connect(self._reset_erp)
        self.views = QStackedWidget()  # the signal view, or a feature/ERP tap's
        self.views.addWidget(self.view)
        self.views.addWidget(self.feature_view)
        self.views.addWidget(self.erp_view)
        sp.addWidget(self.views, 1)
        self.timeline = self.view.panner
        splitter.addWidget(signal_panel)

        self.chain = ChainView()
        self.chain.setAccessibleName("Processing chain")
        self.chain.strip_size = self.settings["appearance"]["strip_width"]
        self.chain.selected.connect(self.select)
        self.chain.remove_requested.connect(self.remove_strip)
        self.chain.insert_requested.connect(self.insert_strip)
        self.chain.script_requested.connect(self.add_script)
        self.chain.script_folder_requested.connect(
            lambda index: self.add_script(index, folder=True)
        )
        self.chain.move_requested.connect(self.move_strip)
        self.chain.tap_clicked.connect(self.click_tap)
        self.chain.calibrate_requested.connect(lambda sid: self.calibrate(sid, 60.0))
        self.chain.source_changed.connect(self.change_source)
        self.chain.mode_toggled.connect(self.toggle_mode)
        self.chain.recording_requested.connect(self.open_recording)
        splitter.addWidget(self.chain)

        bottom = QSplitter(Qt.Orientation.Horizontal)
        self.inspector = Inspector()
        self.inspector.setAccessibleName("Strip settings")
        self.inspector.param_changed.connect(self.change_param)
        self.inspector.strip_params_changed.connect(self.change_strip_params)
        self.inspector.input_changed.connect(self.change_input)
        self.inspector.channel_types_changed.connect(self.change_channel_types)
        self.inspector.pass_uncalibrated_changed.connect(self.change_passthrough)
        self.inspector.clear_calibration.connect(self.clear_calibration)
        self.inspector.calibrate.connect(self.calibrate)
        self.inspector.arm.connect(self.arm)
        self.inspector.find_streams = self.find_streams
        bottom.addWidget(self.inspector)
        self.logbox = QPlainTextEdit()
        self.logbox.setAccessibleName("Log")
        self.logbox.setReadOnly(True)
        self.logbox.setMaximumBlockCount(500)
        bottom.addWidget(self.logbox)
        bottom.setSizes([860, 420])  # the settings first, the log beside them
        bottom.setStretchFactor(0, 2)
        bottom.setStretchFactor(1, 1)
        splitter.addWidget(bottom)
        # the view first: it takes most of a window's height and keeps 200 px;
        # 140 on a short window (a laptop at 125 %: beta B15, resizeEvent)
        self.signal_panel = signal_panel
        signal_panel.setMinimumHeight(VIEW_KEEPS_SHORT)  # its least
        self.view_keeps = VIEW_KEEPS  # what it keeps on a tall window
        splitter.setChildrenCollapsible(False)
        splitter.setSizes([430, 240, 200])
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(2, 1)
        lay.addWidget(splitter, 1)
        self.splitter = splitter
        self.bottom_panel = bottom  # the strip settings and the log
        self._chain_need = 0  # the strip row's height when last fitted
        self.setCentralWidget(root)
        self.stacked = StackedWindow(self.theme)
        self.stacked.closed.connect(self._stacked_closed)
        self.recording_window = RecordingWindow(self.call, self.theme)
        self.recording_window.start_dir = lambda: self._start_dir("data_dir")
        # the system's light or dark and its contrast, followed while open
        hints = QGuiApplication.styleHints()
        hints.colorSchemeChanged.connect(self._system_look_changed)
        hints.accessibility().contrastPreferenceChanged.connect(
            self._system_look_changed
        )
        app = QApplication.instance()
        if isinstance(app, QApplication):  # keyboard focus is marked (2.4.7)
            install_focus_mark(app)
        QShortcut(QKeySequence("Ctrl+,"), self, self.open_settings)
        QShortcut(QKeySequence("Ctrl+N"), self, self.new_from_template)
        QShortcut(QKeySequence("Ctrl+O"), self, self.open_pipeline)
        QShortcut(QKeySequence("Ctrl+S"), self, self.save_pipeline)
        QShortcut(QKeySequence("Ctrl+Z"), self, self.undo)
        QShortcut(QKeySequence("Ctrl+Shift+Z"), self, self.redo)
        QShortcut(QKeySequence("Ctrl+Y"), self, self.redo)
        # a text field keeps its spaces: it takes the key before the shortcut
        QShortcut(QKeySequence("Space"), self, self.start_or_stop)
        self.recording_window.applied.connect(self.apply_recording)
        self.recording_window.review_requested.connect(self.review_at_import)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        screen = self.screen()  # a laptop's screen: short from the start
        room = screen.availableGeometry().height() if screen else SHORT_WINDOW
        short = min(event.size().height(), room) < SHORT_WINDOW
        # the view's 200 px are kept as the window lays out its rows, not as
        # its least height: Windows reads that once, as a drag begins, so a
        # floor that gave way under 600 px stopped the first drag at the
        # tall floor's (B15 on Windows: 426 px, and 366 only on a second)
        self.view_keeps = VIEW_KEEPS_SHORT if short else VIEW_KEEPS
        self._fit_chain()

    def _fit_chain(self, *, changed_only: bool = False) -> None:
        """The strip row first: its whole height while the window has room,
        taken from the strip settings and log down to their least height,
        then from the view down to its own (a laptop at 125 % hid the
        strips' last rows behind a scroll: B15 on Windows). The view and
        the settings share the rest as they did (as the user dragged them).
        With ``changed_only``, only when the strip row's height changed."""
        need = self.chain.sizeHint().height()
        if changed_only and need == self._chain_need:
            return
        self._chain_need = need
        sizes = self.splitter.sizes()
        total = sum(sizes)
        if len(sizes) != 3 or total <= 0:
            return
        view_min = self.view_keeps
        bottom = self.bottom_panel
        bottom_min = max(bottom.minimumHeight(), bottom.minimumSizeHint().height())
        chain_min = self.chain.minimumSizeHint().height()
        chain = max(chain_min, min(need, total - view_min - bottom_min))
        rest = total - chain
        share = sizes[0] / max(1, sizes[0] + sizes[2])
        view = min(rest - bottom_min, max(view_min, round(rest * share)))
        self.splitter.setSizes([view, chain, rest - view])

    def _top_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("panel")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(10, 6, 10, 6)
        # (the name is the window's title: the bar keeps its room for the
        # buttons and the run's state on a laptop screen)
        self.start_btn = QPushButton("▶  Start")
        self.start_btn.setObjectName("primary")
        self.start_btn.clicked.connect(self.start)
        self.stop_btn = QPushButton("■  Stop")
        self.stop_btn.clicked.connect(self.stop)
        lay.addWidget(self.start_btn)
        lay.addWidget(self.stop_btn)
        self.progress_bar = QProgressBar()
        self.progress_bar.setMaximumWidth(260)
        self.progress_bar.setVisible(False)
        lay.addWidget(self.progress_bar)
        self.qc_btn = QPushButton("QC summary")
        self.qc_btn.setToolTip("Open the QC summary of the last all-subjects run "
                               "(qc.html, one row per recording)")  # fmt: skip
        self.qc_btn.clicked.connect(self.open_qc_summary)
        self.qc_btn.setVisible(False)
        lay.addWidget(self.qc_btn)
        lay.addSpacing(4)
        # files, undo and the mode: what does not fit (a laptop, Windows' wider
        # text) folds into the » button at the toolbar's end; Start and Stop,
        # the run's state, Log and the settings always show
        self.tools = folding_bar()
        new = QPushButton("New…")
        new.setToolTip("A pipeline from a template (Ctrl+N)")
        new.clicked.connect(lambda _=False: self.new_from_template())
        self.tools.addWidget(new)
        # Open lists the recent files on its arrow; Save the session commands
        # (they fold into the arrow so the bar fits a laptop screen)
        tool = QToolButton()
        tool.setText("Open…")
        tool.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.recent_menu = QMenu("Recent files", tool)
        tool.setMenu(self.recent_menu)
        tool.clicked.connect(lambda _=False: self.open_pipeline())
        tool.setToolTip("Open a pipeline or session (Ctrl+O); the arrow lists "
                        "recent files")  # fmt: skip
        self.tools.addWidget(tool)
        self.save_btn = QToolButton()
        self.save_btn.setText("Save…")
        self.save_btn.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.save_btn.setToolTip("Save the pipeline (Ctrl+S); the arrow saves or "
                                 "shares a session")  # fmt: skip
        self.save_btn.clicked.connect(lambda _=False: self.save_pipeline())
        save_menu = QMenu("Save or share a session", self.save_btn)
        save_menu.addAction("Save pipeline…\tCtrl+S", self.save_pipeline)
        save_menu.addAction("Save session…", lambda: self.save_session())
        save_menu.addAction("Share session…", self.share_session)
        save_menu.addAction("Export as Python script…", self.export_script)
        save_menu.addAction(
            "Export as standalone MNE script…", lambda: self.export_script(mne=True)
        )
        self.save_btn.setMenu(save_menu)
        self.tools.addWidget(self.save_btn)
        self.tools.addSeparator()
        self.undo_btn = QPushButton("↶")
        self.undo_btn.setToolTip("Undo the last change to the chain or a setting "
                                 "(Ctrl+Z)")  # fmt: skip
        self.undo_btn.setAccessibleName("Undo")  # "↶" is not a word
        self.undo_btn.clicked.connect(lambda _=False: self.undo())
        self.redo_btn = QPushButton("↷")
        self.redo_btn.setToolTip("Redo the change last undone (Ctrl+Shift+Z or "
                                 "Ctrl+Y)")  # fmt: skip
        self.redo_btn.setAccessibleName("Redo")
        self.redo_btn.clicked.connect(lambda _=False: self.redo())
        for b in (self.undo_btn, self.redo_btn):
            b.setEnabled(False)
            self.tools.addWidget(b)
        self.tools.addSeparator()
        self.mode_group = QButtonGroup(self)
        for i, text in enumerate(("Friendly", "Advanced")):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.clicked.connect(lambda _=False, adv=bool(i): self.set_advanced(adv))
            self.mode_group.addButton(b)
            self.tools.addWidget(b)
        self.tools.addSeparator()
        # Sterile mode (docs/STERILE.md): the general.sterile setting; on the
        # folding bar, so a narrow window moves it into » (a checkable item)
        self.sterile_btn = QPushButton("Sterile")
        self.sterile_btn.setObjectName("sterile")
        self.sterile_btn.setCheckable(True)
        self.sterile_btn.setChecked(bool(self.settings["general"].get("sterile")))
        self.sterile_btn.setToolTip(STERILE_TIP)
        self.sterile_btn.toggled.connect(self.set_sterile)
        self.tools.addWidget(self.sterile_btn)
        lay.addWidget(self.tools)
        # the state first (running, stopped, offline: …), then load, delay,
        # late blocks, skipped frames: one line, cut short at its end with "…"
        # on a narrow window (never widening it), whole in its tooltip
        self.status_line = ElidedLabel(keep="● running")  # the state: never cut
        self.status_line.setObjectName("meter")
        lay.addWidget(self.status_line, 1)
        self.log_btn = QPushButton("Log")
        self.log_btn.setCheckable(True)
        self.log_btn.setToolTip("Show or hide the log")
        self.log_btn.toggled.connect(self.show_log)
        lay.addWidget(self.log_btn)
        self.theme_btn = QPushButton("☀")
        self.theme_btn.setToolTip("Switch between dark and light themes")
        self.theme_btn.clicked.connect(self.toggle_theme)
        lay.addWidget(self.theme_btn)
        settings_btn = QPushButton("⚙")
        settings_btn.setToolTip("Settings (Ctrl+,)")
        settings_btn.setAccessibleName("Settings")
        settings_btn.clicked.connect(self.open_settings)
        lay.addWidget(settings_btn)
        about_btn = QPushButton("?")
        about_btn.setToolTip("About MeegXer")
        about_btn.setAccessibleName("About MeegXer")
        about_btn.clicked.connect(self.show_about)
        lay.addWidget(about_btn)
        return bar

    # -- helpers ----------------------------------------------------------------------

    def log(self, text: str) -> None:
        self.logbox.appendPlainText(f"{time.strftime('%H:%M:%S')}  {text}")
        if not self.log_btn.isChecked():  # hidden: count what has not been seen
            self._unseen += 1
            self.log_btn.setText(f"Log ({self._unseen})")

    def show_log(self, shown: bool) -> None:
        """Show or hide the log (the inspector then takes its width)."""
        self.logbox.setVisible(shown)
        if shown:
            self._unseen = 0
            self.log_btn.setText("Log")
        self.state["log_visible"] = shown

    def open_qc_summary(self) -> None:
        path = self.offline_recordings.get("summary", "")
        if path and Path(path).is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        else:
            self.log(f"No QC summary to open{f' ({path} is gone)' if path else ''}.")

    def call(self, method: str, **params: Any) -> Any:
        try:
            return self.link.call(method, **params)
        except (RpcError, TimeoutError) as exc:
            what = FAILED_CALL.get(method, f"{method} failed")
            self.log(f"{what}: {plain_error(str(exc))}")
            return None

    def apply_theme(self, theme: Theme) -> None:
        self.theme = theme
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setStyleSheet(stylesheet(theme, self.scale))
        self.view.apply_theme(theme)
        self.feature_view.apply_theme(theme)
        self.erp_view.apply_theme(theme)
        self.inspector.apply_theme(theme)
        self.stacked.apply_theme(theme)
        self.stacked.setStyleSheet(stylesheet(theme, self.scale))
        self.recording_window.theme = theme
        self.recording_window.setStyleSheet(stylesheet(theme, self.scale))
        self.theme_btn.setText("☀" if theme.dark else "☾")
        self.theme_btn.setAccessibleName(
            "Switch to a light theme" if theme.dark else "Switch to a dark theme"
        )
        self.refresh_chain()

    def set_sterile(self, on: bool) -> None:
        """The Sterile switch: the general.sterile setting (the next run, and
        the daemon's own runs unless it was started with --sterile or
        --no-sterile); switched on, the image is checked at once."""
        self.settings["general"]["sterile"] = bool(on)
        try:
            core_settings.save_settings(self.settings)
        except (OSError, ValueError) as exc:
            self.log(f"Could not save Sterile mode: {exc}")
        self.log("Sterile mode on: the next run's processing runs in its "
                 "container." if on else "Sterile mode off: the next run's "
                 "processing runs on this computer.")  # fmt: skip
        if on:
            self.sterile_ready()

    def sterile_ready(self) -> bool:
        """Whether a run may start as the Sterile switch says. Sterile with no
        image (or one built from other code, after an upgrade) offers to build
        it; the run is started again once it is built."""
        self._run_sterile = False
        if not self.sterile_btn.isChecked():
            return True
        status: dict[str, Any] | None = self.call("sterile_status")
        if status is None:
            return False
        if status.get("problem"):
            self.log(f"Sterile mode: {status['problem']}")
            return False
        if not status.get("enabled"):
            self.log("Sterile mode: the daemon was started with --no-sterile, so "
                     "its runs stay on this computer")  # fmt: skip
            return True
        if status.get("image") == "ready" or "local worker" in str(status.get("image")):
            self._run_sterile = True
            return True
        if status.get("build") == "running":
            self.log("Sterile mode: its image is still being built (see the log)")
            return False
        image = str(status.get("image"))
        if "not running" in image or "needs Docker or Podman" in image:
            self.log(f"Sterile mode: {image}")  # a build would fail the same way
            return False
        answer = QMessageBox.question(
            self,
            "Build the Sterile image?",
            f"{plain_error(str(status.get('image')))}.\n\nSterile mode runs the "
            "processing in a container built from this MeegXer. Building it "
            "takes a few minutes and needs the network once; runs never do.\n\n"
            "Build it now?",
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.build_sterile_image()
        return False

    def build_sterile_image(self) -> None:
        """Build the Sterile image in the daemon; its lines go to the log."""
        if self.call("sterile_build") is None:
            return
        self.show_log(True)
        self.log("Building the Sterile image…")
        self._build_shown = 0
        self._build_timer.start(1000)

    def _poll_sterile_build(self) -> None:
        status: dict[str, Any] | None = self.call("sterile_status")
        if status is None:
            self._build_timer.stop()
            return
        lines = list(status.get("lines") or [])
        for line in lines[self._build_shown :]:
            if line.strip():
                self.log(f"  {line}")
        self._build_shown = len(lines)
        state = status.get("build")
        if state == "done":
            self._build_timer.stop()
            self.log("The Sterile image is built: press Start to run in Sterile mode.")
        elif state == "failed":
            self._build_timer.stop()
            self.log(f"Building the Sterile image failed: {status.get('error')}")

    def _system_look_changed(self, *_: object) -> None:
        """The system changed light or dark, or its contrast: a window that
        follows the system (the ``system`` theme) follows it."""
        if self.settings["appearance"]["theme"] == "system":
            self.apply_theme(resolve_theme("system"))

    def toggle_theme(self) -> None:
        """The quick switch: the same as choosing the theme in Settings; a
        high-contrast theme switches to the other high-contrast one."""
        name = "light" if self.theme.dark else "dark"
        if self.theme.name.startswith("High contrast"):
            name = f"high-contrast-{name}"
        self.settings["appearance"]["theme"] = name
        try:
            core_settings.save_settings(self.settings)
        except (OSError, ValueError) as exc:
            self.log(f"Could not save the theme: {exc}")
        self.apply_theme(load_theme(name))

    # -- settings ---------------------------------------------------------------------

    def _apply_view_settings(self) -> None:
        """Defaults from the settings, then what was remembered on top."""
        vis = self.settings["visualization"]
        self.view.channel_rule = vis["channels"]
        self._apply_y_range(vis["y_range"])
        self.view.maps = Maps.from_settings(vis)
        self.feature_view.maps = self.view.maps
        self.view.set_view_state({"span": vis["span"], "spectrum": vis["spectrum"]})
        self.view.set_view_state(self.state.get("view", {}))
        self.set_advanced(
            bool(self.state.get("advanced", self.settings["general"]["advanced"]))
        )
        geometry = self.state.get("geometry")
        if isinstance(geometry, str):
            self.restoreGeometry(QByteArray.fromBase64(geometry.encode()))

    def _apply_y_range(self, mode: str) -> None:
        """visualization.y_range on every amplitude plot (the epoch review's
        ERP too, when its window is open)."""
        boxes = [self.view.plot.box, self.feature_view.plot.box, self.erp_view.box]
        if self.epoch_window is not None:
            boxes.append(self.epoch_window.erp_box)
        for box in boxes:
            box.set_y_range(mode)

    def show_about(self) -> None:
        QMessageBox.about(self, "About MeegXer", about_text())

    def open_settings(self) -> None:
        dialog = SettingsDialog(self.settings, self.theme, self)
        dialog.setStyleSheet(stylesheet(self.theme, self.scale))
        dialog.changed.connect(self._preview_settings)
        dialog.forget_requested.connect(self.forget_view)
        dialog.add_script_requested.connect(
            lambda: self.add_script(len(self.doc.strips))
        )
        if dialog.exec():
            self.accept_settings(dialog.settings())

    def _preview_settings(self, settings: dict[str, Any]) -> None:
        """Show appearance and colour choices while the dialog is open."""
        self.scale = settings["appearance"]["scale"] / 100
        self.chain.strip_size = settings["appearance"]["strip_width"]
        self.apply_theme(resolve_theme(settings["appearance"]["theme"]))
        self.view.maps = Maps.from_settings(settings["visualization"])
        self.feature_view.maps = self.view.maps

    def accept_settings(self, settings: dict[str, Any]) -> None:
        """Keep new settings: save them, and let a changed default replace what
        was remembered for it."""
        old, self.settings = self.settings, settings
        try:
            path = core_settings.save_settings(settings)
            self.log(f"Settings saved to {path}.")
        except (OSError, ValueError) as exc:
            self.log(f"Could not save the settings: {exc}")
        self._preview_settings(settings)
        if settings["general"]["advanced"] != old["general"]["advanced"]:
            self.state.pop("advanced", None)
            self.set_advanced(settings["general"]["advanced"])
        vis, before = settings["visualization"], old["visualization"]
        # a new rule shows its channels at the next frame (new defaults)
        self.view.channel_rule = vis["channels"]
        self._apply_y_range(vis["y_range"])
        view = self.state.setdefault("view", {})
        if vis["span"] != before["span"]:
            view.pop("span", None)
            self.view.set_view_state({"span": vis["span"]})
        changed = {k: v for k, v in vis["spectrum"].items()
                   if before["spectrum"].get(k) != v}  # fmt: skip
        if changed:
            for key in changed:
                view.get("spectrum", {}).pop(key, None)
            self.view.set_view_state({"spectrum": changed})

    def forget_view(self) -> None:
        """Forget what was remembered and go back to the settings' defaults."""
        self.state = {}
        core_settings.clear_state()
        vis = self.settings["visualization"]
        self.view.set_view_state({"span": vis["span"], "spectrum": vis["spectrum"],
                                  "head": True})  # fmt: skip
        self.set_advanced(self.settings["general"]["advanced"])
        self.log("Forgot the remembered view; using the settings' defaults.")

    def _start_dir(self, kind: str = "output_dir") -> str:
        """Where a file dialog opens: the last folder used, else the setting."""
        storage = self.settings["storage"]
        if kind == "data_dir" and storage.get("data_dir"):
            return str(self.state.get("last_data_dir") or storage["data_dir"])
        return str(self.state.get("last_dir") or storage.get("output_dir") or "")

    def _remember_file(self, path: str, pipeline: bool = False) -> None:
        self.state["last_dir"] = str(Path(path).parent)
        if pipeline:
            full = str(Path(path).resolve())
            self.state["last_pipeline"] = full
            recent = [p for p in self.state.get("recent_pipelines", []) if p != full]
            self.state["recent_pipelines"] = [full, *recent][:RECENT]
            self._fill_recent()

    def _fill_recent(self) -> None:
        """The Open button's menu: the pipelines and sessions opened or saved
        lately, newest first (those still there)."""
        menu = self.recent_menu
        menu.clear()
        remembered = self.state.get("recent_pipelines", [])
        recent = [p for p in remembered if Path(p).is_file()]
        for path in recent:
            action = menu.addAction(Path(path).name)
            action.setToolTip(path)
            action.triggered.connect(lambda _=False, p=path: self.open_recent(p))
        if not recent:
            menu.addAction("No recent files").setEnabled(False)

    def save_state(self) -> None:
        self.state["view"] = self.view.view_state()
        self.state["advanced"] = self.advanced
        self.state["geometry"] = bytes(self.saveGeometry().toBase64().data()).decode()
        try:
            core_settings.save_state(self.state)
        except OSError as exc:
            print(f"MeegXer: could not remember the view: {exc}", file=sys.stderr)

    def chain_taps(self) -> dict[str, str]:
        """Taps as the chain shows them: a tapped feature strip or rail output
        is Main and the signal taps rest meanwhile."""
        if self.view_tap is None:
            return dict(self.taps)
        return {**{k: "off" for k in self.taps}, self.view_tap: "main"}

    def refresh_chain(self) -> None:
        self.chain.rebuild(
            self.doc,
            self.theme,
            statuses=self.statuses,
            taps=self.chain_taps(),
            advanced=self.advanced,
            selected=self.selected,
        )
        self._fit_chain(changed_only=True)  # strips added, removed, restyled
        self.view.names = self._probe_names()
        self.refresh_inspector()
        self._transport()
        self._record_edit()

    def _probe_names(self) -> dict[str, str]:
        """Legend names: "Input", "after Notch" (the id is added when two strips
        share a title, or in advanced mode); a rail output as the chain labels
        it ("Epochs·2")."""
        titles = {s.id: self._name(s.id) for s in self.doc.tappable()}
        repeated = {t for t in titles.values() if list(titles.values()).count(t) > 1}
        names = {}
        for sid, name in titles.items():
            text = "Input" if name == "the input" else f"after {name}"
            if self.advanced or name in repeated:
                text += f" ({sid})"
            names[tap_id(sid)] = text
        for strip in self.doc.feature_taps():
            text = self.doc.rail_name(strip)
            names[tap_id(strip.id)] = text + (f" ({strip.id})" if self.advanced else "")
        for key in self.doc.rail_taps():
            names[tap_id(key)] = self.doc.choice_label(key)
        for rail in self.doc.rails()[0]:  # an epochs rail: as the chain labels it
            key = tap_id(rail.id)
            if ":" in rail.id and key not in names:
                sid = rail.id.partition(":")[0]
                names[key] = rail.label + (f" ({sid})" if self.advanced else "")
        return names

    def refresh_inspector(self) -> None:
        if self.selected is None:
            self.inspector.show_empty()
            return
        try:
            strip = self.doc.get(self.selected)
        except KeyError:
            self.selected = None
            self.inspector.show_empty()
            return
        self.inspector.show_strip(
            self.doc,
            strip,
            advanced=self.advanced,
            running=self.running,
            node_status=self.node_status.get(strip.id, {}),
        )

    def _transport(self) -> None:
        live = self.doc.mode == "live"
        self.start_btn.setText("▶  Start" if live else "▶  Run offline")
        busy = self.offline_state in ("running", "review")
        # a file's preview gives way to Run offline (it stops it, then runs)
        startable = not busy or self._previewing
        self.start_btn.setEnabled(
            not self.running and startable and not self._run_after_preview
        )
        self.stop_btn.setEnabled(self.running if live else busy)
        rec = self.offline_recordings
        many = not live and busy and int(rec.get("total") or 0) > 1
        self.progress_bar.setVisible(many)
        self.qc_btn.setVisible(not live and not busy
                               and bool(rec.get("summary")))  # fmt: skip
        if many:  # an all-subjects run: recordings finished of how many
            self.progress_bar.setRange(0, int(rec["total"]))
            self.progress_bar.setValue(max(int(rec.get("index") or 1) - 1, 0))
            self.progress_bar.setFormat(f"recording %v of %m: {rec.get('current', '')}")

    def _default_taps(self) -> None:
        self.view_tap = None
        tappable = [s.id for s in self.doc.tappable()]
        self.taps = {sid: "off" for sid in tappable}
        if tappable:
            self.taps[tappable[-1]] = "main"
        if len(tappable) > 1:
            self.taps[tappable[0]] = "comparison"

    def _load_initial(self) -> None:
        pipeline = self.call("get_pipeline")
        if pipeline:
            try:
                self.doc.load_pipeline(pipeline)
                self.log("Showing the pipeline loaded in the daemon.")
            except (KeyError, ValueError) as exc:
                self.log(f"Could not show the daemon's pipeline: {exc}")
                pipeline = None
        if not pipeline:
            last = self.state.get("last_pipeline")
            if (
                self.settings["general"]["reopen_last"]
                and last
                and Path(last).is_file()
            ):
                try:
                    data = json.loads(Path(last).read_text(encoding="utf-8"))
                    self.doc.load_pipeline(data.get("pipeline", data)
                                           if is_session(data) else data)  # fmt: skip
                    pipeline = data
                    self.log(f"Reopened {last}.")
                except (OSError, ValueError, KeyError) as exc:
                    self.log(f"Could not reopen {last}: {exc}")
        if not pipeline:
            self.doc.set_source("meegxer.core.synthetic")
            for node, params in DEFAULT_CHAIN:
                self.doc.insert(len(self.doc.strips), node).params.update(params)
            self.doc.input_mode = self.settings["general"]["start_mode"]
        self._default_taps()
        self.refresh_chain()

    # -- chain edits ------------------------------------------------------------------

    def _structure_changed(self, what: str) -> None:
        for sid in [s.id for s in self.doc.tappable()]:
            self.taps.setdefault(sid, "off")
        self.taps = {
            k: v
            for k, v in self.taps.items()
            if k in {s.id for s in self.doc.tappable()}
        }
        if "main" not in self.taps.values() and self.taps:
            self.taps[list(self.taps)[-1]] = "main"
        views = {s.id for s in self.doc.feature_taps()} | set(self.doc.rail_taps())
        if self.view_tap not in views:
            self.view_tap = None
        self.log(what)
        self.refresh_chain()
        if self.running:
            self.log("Restarting to apply the change (fitted models are kept).")
            self.restart()

    def _fresh_document(self, preview: bool = True) -> None:
        """Another pipeline: the last one's offline results, events and state
        go (they were of another chain, often another recording); its input
        is read, and shown at once when it names a recording (offline)."""
        if self.running:
            return
        self._offline_dropped = True
        self.offline_state = ""
        self._previewing = False
        self._run_after_preview = False
        self.offline_probes.clear()
        self.offline_features.clear()
        self._offline_cache.clear()
        self._feature_cache.clear()
        self._erp_cache.clear()
        self.offline_recordings = {}
        self.view_tap = None
        self._input_notes = ()
        self.use_recording_info(None)
        if self._describe_input() is not None and preview:
            self._preview_input()
        self._meters({})
        self.redraw()

    def _name(self, strip_id: str) -> str:
        """A strip's title for messages (its id when it is no longer there)."""
        try:
            strip = self.doc.get(strip_id)
        except KeyError:
            return strip_id
        if self.doc.role(strip) == "source":
            return "the input"
        return title(strip.node, strip.params)

    def select(self, strip_id: str) -> None:
        self.selected = strip_id
        self.refresh_chain()

    def add_script(
        self, index: int, path: str | None = None, *, folder: bool = False
    ) -> None:
        """Add a custom script as a strip: pick the file (or, ``folder``, a
        script folder), accept the local-code notice, install it with
        ``meegxer-plugin`` (a separate process: the GUI never imports plugin
        code, rule 9), then insert it at ``index``."""
        if path is None and folder:
            path = QFileDialog.getExistingDirectory(
                self, "Add a script folder", self._start_dir()
            )
            if not path:
                return
            self._remember_file(path)
        elif path is None:
            path, _ = QFileDialog.getOpenFileName(
                self,
                "Add a custom script",
                self._start_dir(),
                "Scripts (*.py *.m);;Python scripts (*.py);;"
                "Octave/EEGLAB scripts (*.m)",
            )
            if not path:
                return
            self._remember_file(path)
        octave = Path(path).suffix.lower() == ".m"  # sandboxed in the Octave image
        if not octave and not self._accept_local_code(Path(path).name):
            self.log("Custom script not added (the notice was not accepted).")
            return
        before = set(self.doc.manifests)
        result = subprocess.run(
            [sys.executable, "-m", "meegxer.plugins.cli", "add", "--script", path,
             "--accept-risk"],
            capture_output=True, text=True, check=False, timeout=120,
        )  # fmt: skip
        if result.returncode != 0:
            # the last line that says something (not the border of a box
            # the command line draws around a usage error)
            said = [ln.strip(" │╭╮╰╯─") for ln in result.stderr.splitlines()]
            reason = ([ln for ln in said if ln] or ["unknown error"])[-1]
            self.log(f"Could not add {Path(path).name}: {reason}")
            # the dialog in plain words: without the command line's "error: "
            # and its backticks around a command to run
            plain = reason.removeprefix("error: ").replace("`", "")
            QMessageBox.warning(self, "Custom script", f"Could not add it:\n{plain}")
            return
        nodes = self.call("rescan_nodes")
        if nodes is None:
            return
        self.doc.set_manifests(nodes)
        added = [n for n in self.doc.manifests if n not in before]
        name = added[0] if added else result.stdout.split()[1]
        how = "Octave, sandboxed" if octave else "unsandboxed"
        self.log(f"Added custom script {Path(path).name} as {name} ({how}).")
        if name in self.doc.manifests:
            self.insert_strip(index, name)

    def _accept_local_code(self, what: str) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Run code outside the sandbox?")
        box.setText(f"<b>{what}</b> will run on your computer.")
        box.setInformativeText(LOCAL_CODE_NOTICE)
        accept = box.addButton(
            "I understand, add it", QMessageBox.ButtonRole.AcceptRole
        )
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        return box.clickedButton() is accept

    def insert_strip(self, index: int, node: str) -> None:
        strip = self.doc.insert(index, node)
        self.selected = strip.id
        self._structure_changed(f"Added {self._name(strip.id)}.")

    def remove_strip(self, strip_id: str) -> None:
        name = self._name(strip_id)
        self.doc.remove(strip_id)
        self._structure_changed(f"Removed {name}.")

    def move_strip(self, strip_id: str, index: int) -> None:
        try:
            self.doc.move(strip_id, index)
        except (KeyError, ValueError) as exc:
            self.log(str(exc))
            return
        self._structure_changed(f"Moved {self._name(strip_id)}.")

    def open_recording(self) -> None:
        if self.recording_window.load(self.doc.source_entry()):
            self.recording_window.show()
            self.recording_window.raise_()

    def apply_recording(self, recording: dict[str, Any]) -> None:
        assert self.doc.source is not None
        self.doc.source.recording = recording
        self.use_recording_info(self.recording_window.current)
        self._structure_changed("Recording settings changed.")

    def use_recording_info(self, info: dict[str, Any] | None) -> None:
        """Colour channels by the recording's positions; mark its events on the
        offline view (live views have no absolute time axis) and start the
        chain's Events rail with them (live playback carries them too)."""
        events = len(info["events"]) if info else 0
        carries = tuple(info.get("carries", ())) if info else ()
        labels = list(dict.fromkeys(
            e["label"] for e in (info["events"] if info else ())
            if e["label"] != "boundary"
        ))  # fmt: skip
        if labels != self.doc.event_labels:
            self.doc.event_labels = labels
            self.refresh_chain()
        summary = input_summary(info)
        if (events, carries, summary) != (self.doc.input_events, self.doc.input_rails,
                                          self.doc.input_summary):  # fmt: skip
            self.doc.input_events, self.doc.input_rails = events, carries
            self.doc.input_summary = summary
            self.refresh_chain()
        if info is None:
            self.view.set_wheel({})
            self.feature_view.wheel = {}
            self.view.types = {}
            self.view.events = []
            return
        self.view.types = {c["label"]: c["type"] for c in info["channels"]}
        positions = {
            c["label"]: tuple(c["position"]) for c in info["channels"] if c["position"]
        }
        self.view.set_wheel(wheel_positions(positions))
        self.feature_view.wheel = self.view.wheel
        self.view.events = list(info["events"]) if self.doc.mode == "offline" else []

    def find_streams(self) -> list[dict[str, Any]] | None:
        """The LSL streams the daemon's machine can see (the LSL input's
        Detect…); None when the daemon could not be asked (the log says why)."""
        found: list[dict[str, Any]] | None = self.call("list_lsl", wait=1.0)
        if found is not None:
            self.log(f"Input: {len(found)} LSL stream(s) found")
        return found

    def _list_bids(self) -> None:
        """A BIDS input's dataset, listed once per folder: its subjects,
        sessions, tasks and runs become the input's choices."""
        src = self.doc.source
        if src is None or src.node != BIDS_SOURCE:
            self.doc.bids_listing = None
            return
        root = str(src.params.get("root") or "")
        if self.doc.bids_listing is not None and self.doc.bids_listing["root"] == root:
            return
        listing = self.call("list_bids", root=root) if root else None
        none = {"root": root, "recordings": [], "note": "Choose the dataset's folder"}
        self.doc.bids_listing = listing or none
        if root and listing and listing.get("note"):
            self.log(f"Input: {listing['note']}")
        # the subjects chosen for this dataset last time, while it names none
        remembered = list(self.state.get("run_subjects", {}).get(root) or [])
        known = self.doc.bids_choices(src, "subject") or []
        self.doc.run_subjects = []
        if (remembered and not src.params.get("subject")
                and all(s in known for s in remembered)):  # fmt: skip
            self.doc.run_subjects = remembered
            self.log(f"Input: Run offline runs {subjects_text(remembered)}, as "
                     "chosen last time (Subject: Every subject runs all).")  # fmt: skip

    def _describe_input(self) -> dict[str, Any] | None:
        """Read the input's description before a run (not for LSL, whose stream
        the run itself opens; the daemon checks it then)."""
        self._list_bids()
        src = self.doc.source
        if src is None or src.node in LIVE_ONLY_SOURCES or self.doc.input_missing():
            self.use_recording_info(None)  # nothing to read yet: no error
            return None
        info: dict[str, Any] | None = self.call(
            "describe_source", node=self.doc.source_entry()
        )
        notes = tuple(info.get("notes", ())) if info else ()
        if notes and notes != self._input_notes:  # e.g. an XDF's assumed unit
            for note in notes:
                self.log(f"Input: {note}")
        self._input_notes = notes
        self.use_recording_info(info)
        return info

    def _positions_ready(self, info: dict[str, Any] | None) -> bool:
        """Strips that need electrode positions (ICA's ICLabel) get them before
        anything runs: if the input lacks some, say which and open the Recording
        window on its Channels tab instead of starting."""
        missing = self.doc.missing_positions(info["channels"]) if info else {}
        if not missing:
            return True
        self.log("Cannot start: " + positions_message(missing))
        self.open_recording()
        self.recording_window.tabs.setCurrentIndex(0)  # Channels
        return False

    def change_source(self, node: str) -> None:
        if self.doc.source is not None and node == self.doc.source.node:
            return
        self.doc.set_source(node)
        self.use_recording_info(None)
        self.offline_probes.clear()
        self._structure_changed(f"Input is now {title(node)} ({self.doc.mode}).")

    def toggle_mode(self) -> None:
        if self.running:
            self.stop()
        self.doc.input_mode = "offline" if self.doc.mode == "live" else "live"
        self.log(f"Mode: {self.doc.mode}.")
        self.refresh_chain()

    def click_tap(self, strip_id: str, make_main: bool) -> None:
        """A signal tap is Main, a comparison or off. A feature strip's or a
        rail output's tap (``ica1:ics``) is shown alone, or off."""
        if self.doc.tap_kind(strip_id) != "signal":
            self.view_tap = None if self.view_tap == strip_id else strip_id
            self.refresh_chain()
            return
        if self.view_tap is not None:  # back to the signal: this tap is Main
            self.view_tap = None
            make_main = True
        state = self.taps.get(strip_id, "off")
        if make_main or (state == "off" and "main" not in self.taps.values()):
            for k, v in self.taps.items():
                if v == "main":
                    self.taps[k] = "comparison"
            self.taps[strip_id] = "main"
        elif state == "off":
            self.taps[strip_id] = "comparison"
        else:
            self.taps[strip_id] = "off"
        self.refresh_chain()

    def set_advanced(self, advanced: bool) -> None:
        self.advanced = advanced
        self.mode_group.buttons()[int(advanced)].setChecked(True)
        self.refresh_chain()

    # -- parameters -------------------------------------------------------------------

    def change_param(self, strip_id: str, name: str, value: Any) -> None:
        strip = self.doc.get(strip_id)
        if strip.node == BIDS_SOURCE and name == "subject":
            if value == CHOOSE_SUBJECTS:
                self.choose_subjects()
                return
            if value == CHOSEN_SUBJECTS:  # the subjects chosen: nothing changed
                return
            if "," in str(value):  # typed (advanced): several
                self.set_run_subjects([s.strip() for s in str(value).split(",")])
                return
            self._remember_subjects([])  # one subject, or every one
        old = strip.params.get(name)
        if old == value:
            return
        strip.params[name] = value
        if self.running:
            if self.doc.role(strip) == "processor":
                if self.call("set_params", node=strip_id, params={name: value}) is None:
                    strip.params[name] = old  # refused (e.g. zero-phase live)
            else:
                self.log(
                    f"{self._name(strip_id)}: {param_label(name)} changed, restarting."
                )
                self.restart()
        elif self.doc.role(strip) == "source" and self._describe_input() is not None:
            self._preview_input()  # a new file: what it carries, and its signal
        self.refresh_chain()

    def choose_subjects(self) -> None:
        """*Choose subjects…*: the subjects of the BIDS input's dataset that
        Run offline runs (a run option, as ``meegxer run --subjects``)."""
        from meegxer.gui.subjects_dialog import SubjectsDialog

        src = self.doc.source
        choices = self.doc.bids_choices(src, "subject") if src is not None else None
        dialog = SubjectsDialog(choices or [], self.doc.run_subjects, self)
        if dialog.exec() == SubjectsDialog.DialogCode.Accepted:
            self.set_run_subjects(dialog.chosen())
        else:
            self.refresh_chain()  # the list shows what it showed before

    def set_run_subjects(self, subjects: list[str]) -> None:
        """Run the BIDS input's ``subjects`` (none or all: every subject; one:
        that subject, as picked from the list)."""
        src = self.doc.source
        if src is None or src.node != BIDS_SOURCE:
            return
        known = self.doc.bids_choices(src, "subject") or []
        wanted = [s for s in dict.fromkeys(subjects) if s]
        unknown = [s for s in wanted if s not in known]
        if unknown:
            self.log(f"Input: not in the dataset, left out: {', '.join(unknown)}")
        wanted = [s for s in known if s in wanted]  # the dataset's order
        if len(wanted) == len(known):
            wanted = []  # all of them: every subject
        if len(wanted) == 1:
            self._remember_subjects([])
            self.change_param(src.id, "subject", wanted[0])
            return
        self._remember_subjects(wanted)
        if src.params.get("subject"):
            self.change_param(src.id, "subject", "")
        self.log(f"Input: Run offline runs {subjects_text(wanted)}."
                 if wanted else "Input: Run offline runs every subject.")  # fmt: skip
        self.refresh_chain()

    def _remember_subjects(self, subjects: list[str]) -> None:
        """The subjects to run, kept per dataset folder (state.json) so the
        next session's run of that dataset offers them again."""
        self.doc.run_subjects = list(subjects)
        src = self.doc.source
        root = str(src.params.get("root") or "") if src is not None else ""
        if root:
            remembered = self.state.setdefault("run_subjects", {})
            if subjects:
                remembered[root] = list(subjects)
            else:
                remembered.pop(root, None)

    def _preview_input(self) -> None:
        """Offline, a recording just chosen is read and shown at once (its
        signal and events on the input's tap), before anything is run: an
        offline run of the input alone. Run offline then runs the chain. An
        epochs file opens on its ERP (the epochs rail the input starts)."""
        src = self.doc.source
        if (
            src is None or self.doc.mode != "offline" or self.running
            or self.offline_state in ("running", "review")
            or src.node in LIVE_ONLY_SOURCES
            or (src.node == BIDS_SOURCE and not src.params.get("subject"))
        ):  # fmt: skip
            return
        probe = tap_id(src.id)
        tap = {"id": probe, "node": "meegxer.core.probe", "input": src.id,
               "params": {"keep_seconds": 0.0}}  # fmt: skip
        entry = {**self.doc.source_entry(), "id": src.id}
        nodes = [entry, tap]
        epochs = f"{src.id}:epochs" if "epochs" in self.doc.input_rails else None
        if epochs is not None:
            nodes.append({"id": tap_id(epochs), "node": ERP_PROBE, "input": epochs,
                          "params": {"label": epochs}})  # fmt: skip
        pipeline = {"spec_version": SPEC_VERSION, "nodes": nodes}
        if self.call("run_offline", pipeline=pipeline) is None:
            return
        self._offline_dropped = False
        self.offline_state = "running"
        self._previewing = True
        self.offline_probes.clear()
        self.offline_features.clear()
        self._offline_cache.clear()
        self._feature_cache.clear()
        self._erp_cache.clear()
        self.offline_recordings = {}
        self.view_tap = epochs
        self.taps = {k: ("main" if k == src.id else "off") for k in self.taps}
        self.taps[src.id] = "main"
        self._transport()

    def change_strip_params(self, strip_id: str, names: list[str]) -> None:
        self.doc.get(strip_id).strip_params = names
        if self.running:
            self.call("set_strip_params", node=strip_id, params=names)
        self._record_edit()
        self.chain.rebuild(
            self.doc,
            self.theme,
            statuses=self.statuses,
            taps=self.chain_taps(),
            advanced=self.advanced,
            selected=self.selected,
        )
        self._fit_chain(changed_only=True)  # more or fewer settings shown

    def change_input(self, strip_id: str, source: str) -> None:
        """What a strip reads: a feature rail (its strip), a rail output
        (``ica1:ics``, ``input:ics``), or "" (the nearest, or the signal)."""
        strip = self.doc.get(strip_id)
        if strip.input == source:
            return
        self.doc.set_input(strip_id, source)
        what = self.doc.choice_label(source) if source else "the nearest"
        self._structure_changed(f"{self._name(strip_id)} reads {what}.")

    def change_channel_types(self, strip_id: str, types: list[str]) -> None:
        strip = self.doc.get(strip_id)
        if self.doc.processed_types(strip) == types:
            return
        strip.channel_types = [] if types == self.doc.default_types(strip) else types
        self._structure_changed(
            f"{self._name(strip_id)} processes: "
            f"{', '.join(t.upper() for t in types)} channels."
        )

    def change_passthrough(self, strip_id: str, enabled: bool) -> None:
        self.doc.get(strip_id).pass_uncalibrated = enabled
        if self.running:
            self.call("set_pass_uncalibrated", node=strip_id, enabled=enabled)
        self.log(
            f"{self._name(strip_id)}: pass data through while uncalibrated "
            f"{'on' if enabled else 'off'}."
        )

    def arm(self, strip_id: str, on: bool) -> None:
        """Arm an action sink for this run, or disarm it (rule 9: by hand)."""
        if on and not self.running:
            self.log("Start the live run before arming.")
            return
        confirm = False
        if on:  # say what it will do; a map that can type text asks first
            check = self.call("arm_check", node=strip_id)
            if check is None:
                return
            summary, warning = check.get("summary", ""), check.get("warning")
            if summary:
                self.log(f"{self._name(strip_id)}: {summary}.")
            if warning:
                answer = QMessageBox.question(
                    self, "Arm it?", f"{warning}\n\nIt {summary}."
                )
                if answer != QMessageBox.StandardButton.Yes:
                    self.log(f"{self._name(strip_id)}: not armed.")
                    self.refresh_chain()
                    return
                confirm = True
        if self.call("arm", node=strip_id, on=on, confirm=confirm) is None:
            return  # the failure (e.g. no keyboard) is in the log
        self.log(f"{self._name(strip_id)}: {'ARMED' if on else 'disarmed'}.")
        self.refresh_chain()

    def calibrate(self, strip_id: str, seconds: float) -> None:
        if not self.running:
            self.log("Start the pipeline before calibrating.")
            return
        if self.call("calibrate", node=strip_id, seconds=seconds) is not None:
            self.log(f"Calibrating {self._name(strip_id)} on {seconds:g} s of input…")

    def clear_calibration(self, strip_id: str) -> None:
        if self.call("clear_calibration", node=strip_id) is not None:
            self.log(f"Cleared the calibration of {self._name(strip_id)}.")

    # -- transport --------------------------------------------------------------------

    def ask_reviewer(self) -> str | None:
        """Who reviews at the pipeline's review strips, asked once per run and
        saved with each review (None: the run is not started)."""
        name, ok = QInputDialog.getText(
            self, "Review", "This pipeline has a review step. Your name, saved "
            "with each review:", text=str(self.state.get("reviewer", "")),
        )  # fmt: skip
        if not ok:
            return None
        self.state["reviewer"] = name.strip()
        return name.strip()

    def start(self) -> None:
        if self.running:  # a second Start (beta B20): not a failed load
            self.log("The pipeline is already running.")
            return
        problems = self.doc.problems()
        if problems:
            self.log("Cannot start: " + "; ".join(problems))
            return
        if not self.sterile_ready():
            return
        if not self._positions_ready(self._describe_input()):
            return
        if self.doc.mode == "offline":
            if self._previewing and self.offline_state == "running":
                # the file's preview still reads it: stop it, then run the chain
                if self.call("stop_offline") is not None:
                    self._run_after_preview = True
                    self.log("Stopping the preview to run the chain…")
                    self._transport()  # pressed once: not again meanwhile
                return
            reviewer = ""
            if any(s.node in (REVIEW_NODE, EPOCH_REVIEW_NODE) for s in self.doc.strips):
                asked = self.ask_reviewer()
                if asked is None:
                    return
                reviewer = asked
            pipeline = self.doc.to_pipeline(tap_keep_seconds=0.0)
            src = self.doc.source
            chosen = (self.doc.run_subjects if src is not None
                      and src.node == BIDS_SOURCE and not src.params.get("subject")
                      else [])  # fmt: skip
            extra = {"subjects": chosen} if chosen else {}
            result = self.call("run_offline", pipeline=pipeline, reviewer=reviewer,
                               **extra)  # fmt: skip
            if result is not None:
                self._offline_dropped = False
                self.offline_state = "running"
                self._previewing = False
                self.offline_probes.clear()
                self.offline_features.clear()
                self._offline_cache.clear()
                self._feature_cache.clear()
                self._erp_cache.clear()
                self.offline_recordings = {}
                self.log("Offline run started" + (" (Sterile)." if self._run_sterile
                                                  else "."))  # fmt: skip
            self._transport()
            return
        if self.call("load_pipeline", pipeline=self.doc.to_pipeline()) is None:
            return
        self.buffers.clear()
        self.feature_buffers.clear()
        self.erp_frames.clear()
        if self.call("start") is not None:
            self.running = True
            self.log("Started (Sterile)." if self._run_sterile else "Started.")
        self.refresh_chain()

    def stop(self) -> None:
        if self.doc.mode == "offline":
            if self.call("stop_offline") is not None:
                self.log("Stopping the offline run after the strip it is on…")
            return
        self.call("stop")
        self.running = False
        self.log("Stopped.")
        self.refresh_chain()

    def start_or_stop(self) -> None:
        """Space: start (or run offline) when idle, stop when running. On a
        focused button or list, Space keeps its usual meaning."""
        focus = QApplication.focusWidget()
        if isinstance(focus, QAbstractButton):
            # click, not animateClick: that holds the button down, and the
            # Space key's release then clicks a held-down button once more
            # (one Space opened Add strip's menu twice)
            focus.click()
            return
        if isinstance(focus, QComboBox):
            focus.showPopup()
            return
        busy = self.running or (
            self.offline_state in ("running", "review") and not self._previewing
        )  # a file's preview gives way to Run offline
        (self.stop if busy else self.start)()

    def restart(self) -> None:
        self.call("stop")
        self.running = False
        self.start()

    def _offline_busy(self) -> bool:
        """An offline run (or its review) is going: not a file's preview,
        which gives way to whatever comes next."""
        return self.offline_state in ("running", "review") and not self._previewing

    def _busy_elsewhere(self, what: str) -> bool:
        """Running (live or offline): ``what`` waits, and the log says so
        (beta B7: a template opened during an all-subjects run left the
        window out of step with the engine)."""
        if not (self.running or self._offline_busy()):
            return False
        self.log(f"Stop the run before {what}.")
        return True

    def open_pipeline(self) -> None:
        """Open a pipeline, or a session (``*.meegxer.json``) with its models."""
        if self._busy_elsewhere("opening another pipeline"):
            return
        if not self._keep_changes():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Open pipeline or session", self._start_dir(),
            "Pipeline or session (*.json);;MeegXer session (*.meegxer.json)",
        )  # fmt: skip
        if path:
            self.open_file(path)

    def open_recent(self, path: str) -> None:
        if self._busy_elsewhere("opening another pipeline"):
            return
        if self._keep_changes():
            self.open_file(path)

    def open_file(self, path: str) -> None:
        """Open the pipeline or session at ``path`` (no question asked)."""
        self._remember_file(path, pipeline=True)
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if is_session(data):
                self.open_session(path)
                return
            # what a run refuses is not opened (beta B10)
            with warnings.catch_warnings(record=True) as found:
                warnings.simplefilter("always", SpecVersionWarning)
                check_document(data)
            self.doc.load_pipeline(data)
        except (OSError, ValueError, KeyError) as exc:
            self.log(f"Could not open {path}: {exc}")
            return
        for warning in found:
            self.log(str(warning.message))
        self._default_taps()
        self._structure_changed(f"Opened {path}.")
        self._mark_saved(new_history=True)
        self._fresh_document()

    def new_from_template(self) -> None:
        """A pipeline from a template (``meegxer.core.templates``); with its
        sample dataset, the first subject is fetched now (in the background),
        the others when a run reads them."""
        if self._busy_elsewhere("starting a new pipeline"):
            return
        if not self._keep_changes():
            return
        dialog = TemplateDialog(self)
        dialog.setStyleSheet(stylesheet(self.theme, self.scale))
        if not dialog.exec():
            return
        name, sample = dialog.choice()
        label = TEMPLATES[name].title
        if not sample:
            self._load_template(label, template_pipeline(name))
            return
        job: dict[str, Any] = {}

        def fetch() -> None:
            try:
                pipeline = template_pipeline(name, sample=True)
                root = Path(next(n for n in pipeline["nodes"]
                                 if n["id"] == "input")["params"]["root"])  # fmt: skip
                first = find_recordings(root)
                if first:
                    ensure_recording(first[0])
                job["pipeline"] = pipeline
            except Exception as exc:  # no network, a full disk, …
                job["error"] = exc

        thread = threading.Thread(target=fetch, daemon=True)
        progress = QProgressDialog(
            f"Getting the sample data for {label} (the first subject)…", "", 0, 0, self
        )
        progress.setCancelButton(None)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.show()
        timer = QTimer(self)

        def poll() -> None:
            if thread.is_alive():
                return
            timer.stop()
            progress.close()
            if "error" in job:
                self.log(f"Could not get the sample data: {job['error']}")
                return
            self._load_template(f"{label} on the sample data", job["pipeline"])

        timer.timeout.connect(poll)
        thread.start()
        timer.start(100)

    def _load_template(self, label: str, pipeline: dict[str, Any]) -> None:
        try:
            self.doc.load_pipeline(pipeline)
        except (ValueError, KeyError) as exc:
            self.log(f"Could not open the template: {exc}")
            return
        self._default_taps()
        self._structure_changed(f"New from template: {label}.")
        self._mark_saved(new_history=True)  # nothing of the user's to lose yet
        self._fresh_document()

    def open_session(self, path: str) -> None:
        """Load a session: its pipeline here, its fitted models in the daemon
        (used while they match the input; otherwise the node needs calibrating)."""
        if self.running:
            self.log("Stop the pipeline before opening a session.")
            return
        session = read_session(path)
        if not self._give_shared_files(session):
            return
        try:
            reply = self.link.call("load_session", session=session)
        except (RpcError, TimeoutError) as exc:
            if "allow the mismatch" not in str(exc) or not self._ask(
                "Different node versions",
                f"{exc}\n\nLoad it anyway? Those nodes' models are refitted.",
            ):
                self.log(f"Could not open {path}: {exc}")
                return
            reply = self.call("load_session", session=session,
                              allow_version_mismatch=True)  # fmt: skip
            if reply is None:
                return
        try:
            self.doc.load_pipeline(session["pipeline"])
        except (ValueError, KeyError) as exc:
            self.log(f"Could not show the session's pipeline: {exc}")
            return
        self._default_taps()
        for warning in reply.get("warnings", []):
            self.log(f"Session: {warning}")
        models = ", ".join(reply.get("models", [])) or "none"
        self._structure_changed(f"Opened session {path} (fitted models: {models}).")
        self._mark_saved(new_history=True)
        self._fresh_document(preview=False)  # its models stay as loaded

    def _give_shared_files(self, session: dict[str, Any]) -> bool:
        """A shared session names no file (docs/DEIDENTIFICATION.md): its
        recording (or BIDS dataset) is asked for here, and a writer that lost
        its file name is left out with a note, as ``meegxer run`` does (beta
        B21: it failed later with "input file not found: <input>.set"). False:
        none was chosen, and the session is not opened."""
        nodes = session["pipeline"].get("nodes", [])
        if not nodes:
            return True
        params = nodes[0].setdefault("params", {})
        shared = "This session was shared without file names"
        if is_placeholder(params.get("path")):
            suffix = Path(params["path"]).suffix
            chosen, _ = QFileDialog.getOpenFileName(
                self, f"{shared}: choose its recording", self._start_dir("data_dir"),
                (f"Recording (*{suffix});;" if suffix else "") + "All files (*)",
            )  # fmt: skip
            what = "recording"
        elif is_placeholder(params.get("root")):
            chosen = QFileDialog.getExistingDirectory(
                self, f"{shared}: choose its BIDS dataset", self._start_dir("data_dir")
            )
            what = "BIDS dataset"
        else:
            chosen = what = ""
        if what and not chosen:
            self.log(f"Session not opened: {shared[5:]}; open it again and "
                     f"choose its {what}.")  # fmt: skip
            return False
        if what:
            params["path" if what == "recording" else "root"] = chosen
            self.log(f"{shared}: it runs on {chosen}.")
        kept = [nodes[0]]
        for node in nodes[1:]:
            if is_placeholder(node.get("params", {}).get("path")):
                self.log(f"{node['id']} left out: the session was shared "
                         "without its file name (add a writer to save the "
                         "output).")  # fmt: skip
            else:
                kept.append(node)
        nodes[:] = kept
        return True

    def _engine_lost(self, message: str) -> None:
        """The engine stopped answering. Busy for a moment: said, and the
        window waits. Gone (killed, crashed): a new one is started, so Start
        and Stop work again without reopening the window (beta B5); the run
        it held is lost, and a recording it was writing is offered for
        recovery."""
        if self._closed:
            return
        self.log(f"The processing engine is not answering: {message}")
        if not self.link.gone():
            return
        self.log("The processing engine has stopped; starting a new one…")
        try:
            self.link.restart()
        except (RuntimeError, TimeoutError) as exc:
            self.log(f"Could not start a new processing engine: {exc}. Close "
                     "and reopen MeegXer.")  # fmt: skip
            return
        self.owns_daemon = True  # this window started it: closing shuts it down
        held = self.running or self._offline_busy()
        was = "The run it held was lost. " if held else ""
        self.running = False
        self.offline_state = ""
        self._previewing = False
        self.statuses = {}
        self.log(f"Started a new processing engine. {was}Start runs the pipeline "
                 "again.")  # fmt: skip
        self.refresh_chain()
        self.offer_recovery()

    def offer_recovery(self) -> None:
        """Offer to save each recording a crashed run left unfinished (the file
        writers spool to disk until the run ends; control API 0.2.6). Not
        once the window has closed before its turn came (its link is closed)."""
        if self._closed:
            return
        for rec in self.call("unfinished_recordings") or []:
            choice = self.recovery_choice(rec)
            if choice == "later":
                self.log(f"Unfinished recording {rec['path']} kept for later "
                         "(or: meegxer recover).")  # fmt: skip
                continue
            reply = self.call("recover_recording", path=rec["path"],
                              discard=choice == "discard")  # fmt: skip
            if reply is None:
                continue
            if reply["path"] is None:
                self.log(f"Deleted the unfinished recording {rec['path']}.")
            else:  # written in the background: a long recording takes a while
                self.log(f"Recovering the unfinished recording to {reply['path']}…")
                self._recovering.add(rec["path"])
                self._recovery_timer.start(500)

    def _check_recoveries(self) -> None:
        """Log each recovery the daemon has finished writing."""
        if self._closed:
            return
        for rec in self.call("recoveries") or []:
            if rec["path"] not in self._recovering or rec["state"] == "running":
                continue
            self._recovering.discard(rec["path"])
            if rec["state"] == "done":
                self.log(f"Recovered the unfinished recording to {rec['output']}.")
            else:
                self.log(f"Could not recover {rec['path']}: {rec['error']} (it is "
                         "offered again next time, or: meegxer recover).")  # fmt: skip
        if not self._recovering:
            self._recovery_timer.stop()

    def recovery_choice(self, rec: dict[str, Any]) -> str:
        """Asks what to do with an unfinished recording: ``recover``,
        ``discard`` or ``later``."""
        minutes, seconds = divmod(round(rec["seconds"]), 60)
        when = datetime.fromisoformat(rec["modified"]).astimezone()
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Unfinished recording")
        box.setText(
            f"A run ended before it saved {Path(rec['path']).name}.\n\n"
            f"{rec['channels']} channels, {minutes} min {seconds} s, last written "
            f"{when:%d %b %Y %H:%M}\nin {Path(rec['path']).parent}\n\n"
            "Recover it now? (A file already there is kept: the recording is "
            "saved next to it as …_recovered.)"
        )
        recover = box.addButton("Recover", QMessageBox.ButtonRole.AcceptRole)
        discard = box.addButton("Delete it", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Ask me later", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(recover)
        box.exec()
        clicked = box.clickedButton()
        return (
            "recover"
            if clicked is recover
            else "discard"
            if clicked is discard
            else "later"
        )

    def _ask(self, title: str, text: str) -> bool:
        answer = QMessageBox.question(self, title, text)
        return answer == QMessageBox.StandardButton.Yes

    def share_session(self) -> None:
        """Save a session that names no files or folders (``share_safe``), to
        send to others; asks about the free text it would keep."""
        self.save_session(share=True)

    def keep_free_text(self, text: dict[str, str]) -> bool:
        """Whether a shared session keeps the text the user wrote (asked)."""
        shown = "\n".join(f"{k.capitalize()}: {v}" for k, v in text.items())
        box = QMessageBox(self)
        box.setWindowTitle("Share session")
        box.setText("The shared session keeps the text you wrote. Check that it "
                    "names no one:\n\n" + shown)  # fmt: skip
        keep = box.addButton("Keep it", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Remove it", QMessageBox.ButtonRole.DestructiveRole)
        box.exec()
        return box.clickedButton() is keep

    def save_session(self, share: bool = False, path: str | None = None) -> None:
        """Save what is shown as a session, with the models fitted by the last
        offline run (offline mode) or calibrated live; with ``share``, without
        any file or folder names (``meegxer.core.session.share_safe``)."""
        title = "Share session" if share else "Save session"
        default = "shared.meegxer.json" if share else "session.meegxer.json"
        if path is None:
            path, _ = QFileDialog.getSaveFileName(
                self, title, str(Path(self._start_dir()) / default),
                "MeegXer session (*.meegxer.json)",
            )  # fmt: skip
        if not path:
            return
        self._remember_file(path, pipeline=True)
        if path.endswith(".meegxer"):
            path += ".json"
        elif not path.endswith(".json"):
            path += ".meegxer.json"
        offline = self.doc.mode == "offline" and self.offline_state == "done"
        session = self.call(
            "get_session",
            name=Path(path).name.removesuffix(".json").removesuffix(".meegxer"),
            pipeline=self.doc.to_pipeline(taps=False),
            offline=offline,
        )
        if session is None:
            return
        if share:
            session = share_safe(session)
            text = free_text(session)
            if text and not self.keep_free_text(text):
                for key in text:
                    session.pop(key, None)
        try:
            write_session(path, session)
        except OSError as exc:
            self.log(f"Could not save {path}: {exc}")
            return
        models = ", ".join(session.get("models", {})) or "none"
        outputs = len(session.get("outputs", []))
        shared = "; no file or folder names" if share else ""
        self.log(f"Saved session {path} (fitted models: {models}; "
                 f"output files: {outputs}{shared}).")  # fmt: skip

    def export_script(self, path: str | None = None, *, mne: bool = False) -> None:
        """Write what is shown as a Python script that runs it exactly as
        MeegXer does (``meegxer.api.export_script``), with the models the last
        offline run fitted (offline mode) or calibrated live; with ``mne``, as
        standalone MNE/SciPy code (``meegxer.api.export_mne``: no MeegXer
        needed, models fitted again; a strip without such code yet is named)."""
        from meegxer.api import export_mne, export_script
        from meegxer.core.mne_export import NotExportable

        title = "Export as standalone MNE script" if mne else "Export as Python script"
        default = "pipeline_mne.py" if mne else "pipeline.py"
        if path is None:
            path, _ = QFileDialog.getSaveFileName(
                self, title, str(Path(self._start_dir()) / default),
                "Python script (*.py)",
            )  # fmt: skip
        if not path:
            return
        if not path.endswith(".py"):
            path += ".py"
        document: dict[str, Any] = self.doc.to_pipeline(taps=False)
        offline = self.doc.mode == "offline" and self.offline_state == "done"
        if offline or self.running:  # models may be fitted: the session's
            session = self.call("get_session", name=Path(path).stem,
                                pipeline=document, offline=offline)  # fmt: skip
            if session is None:
                return
            document = session
        try:
            (export_mne if mne else export_script)(document, path)
        except NotExportable as exc:
            self.log(f"Not exported: {exc}.")
            return
        except (OSError, ValueError) as exc:
            self.log(f"Could not export {path}: {exc}")
            return
        models = ", ".join(document.get("models", {})) or "none"
        self.log(f"Exported {path} (fitted models: {models}): "
                 f"python {Path(path).name} RECORDING -o OUT.")  # fmt: skip

    def save_pipeline(self) -> bool:
        """Save the chain as a pipeline file; False if no file was chosen."""
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save pipeline",
            str(Path(self._start_dir()) / "pipeline.json"),
            "Pipeline (*.json)",
        )
        if not path:
            return False
        self._remember_file(path, pipeline=True)
        text = json.dumps(self.doc.to_pipeline(taps=False), indent=2)
        Path(path).write_text(text + "\n", encoding="utf-8")
        self.log(f"Saved {path}.")
        self._mark_saved()
        return True

    # -- unsaved changes --------------------------------------------------------------

    def _pipeline_text(self) -> str:
        try:
            return json.dumps(self.doc.to_pipeline(taps=False), sort_keys=True)
        except (KeyError, ValueError):
            return ""

    def _mark_saved(self, new_history: bool = False) -> None:
        """The chain as it is now has nothing unsaved (opened, saved, new);
        ``new_history``: it was opened or made, so undo starts afresh."""
        self._saved_text = self._pipeline_text()
        if new_history:
            self.history.reset(self._saved_text)
            self._update_undo()

    # -- undo and redo (M10.10) -------------------------------------------------------

    def _record_edit(self) -> None:
        """After anything that may have changed the chain: a step to undo."""
        if not self._restoring and self.history.record(self._pipeline_text()):
            self._update_undo()

    def _update_undo(self) -> None:
        if not hasattr(self, "redo_btn"):  # edits while the window is built
            return
        self.undo_btn.setEnabled(bool(self.history.undo_stack))
        self.redo_btn.setEnabled(bool(self.history.redo_stack))

    def undo(self) -> None:
        """Back to the chain before the last edit (Ctrl+Z)."""
        before = self.history.current
        text = self.history.undo()
        if text is not None:
            self._restore(text, "Undo", describe_edit(text, before))

    def redo(self) -> None:
        """The edit last undone, again (Ctrl+Shift+Z or Ctrl+Y)."""
        before = self.history.current
        text = self.history.redo()
        if text is not None:
            self._restore(text, "Redo", describe_edit(before, text))

    def _restore(self, text: str, verb: str, what: str) -> None:
        """Make the chain ``text`` again. Running live, settings alone go to
        the daemon as edits of them do (no restart); any other change
        restarts the run, as the edit did."""
        after = json.loads(text)
        before = self.doc.to_pipeline(taps=False)
        message = f"{verb}: {what}."
        self._restoring = True
        try:
            if self.running and same_structure(before["nodes"], after["nodes"]):
                self.log(message)
                for sid, name, value in changed_params(before["nodes"], after["nodes"]):
                    self.change_param(sid, name, value)
            else:
                mode, source = self.doc.input_mode, self.doc.source_entry()
                self.doc.load_pipeline(after)
                if (
                    self.doc.source is not None
                    and after["nodes"][0]["node"] == source["node"]
                ):
                    self.doc.input_mode = (
                        mode  # the mode is the window's, not the chain's
                    )
                if self.selected not in {s.id for s in self.doc.strips}:
                    self.selected = None
                self._structure_changed(message)
                if not self.running and self.doc.source_entry() != source:
                    self._describe_input()  # another file: what it carries
        finally:
            self._restoring = False
        self.history.current = self._pipeline_text()
        self._update_undo()

    def modified(self) -> bool:
        """Whether the chain changed since it was opened, saved or made."""
        return self._pipeline_text() != self._saved_text

    def _keep_changes(self) -> bool:
        """Before the chain is replaced: True to go on. With unsaved changes,
        asks to save them (Save, Discard, or Cancel to stay)."""
        if not self.modified():
            return True
        box = QMessageBox(self)
        box.setWindowTitle("Unsaved changes")
        box.setText("The pipeline has changes that are not saved. Save them first?")
        box.setStandardButtons(QMessageBox.StandardButton.Save
                               | QMessageBox.StandardButton.Discard
                               | QMessageBox.StandardButton.Cancel)  # fmt: skip
        box.setDefaultButton(QMessageBox.StandardButton.Save)
        answer = box.exec()
        if answer == QMessageBox.StandardButton.Save:
            return self.save_pipeline()
        return answer == QMessageBox.StandardButton.Discard

    # -- daemon events ----------------------------------------------------------------

    def on_status(self, status: dict[str, Any]) -> None:
        running = bool(status.get("running"))
        statuses: dict[str, str] = {}
        before = self.node_status
        self.node_status = {n["id"]: n for n in status.get("nodes", [])}
        for nid, n in self.node_status.items():  # a live calibration done
            if (before.get(nid, {}).get("status") == "calibrating"
                    and n.get("status") == "ready"):  # fmt: skip
                self.log(f"{self._name(nid)}: calibrated.")
        for n in status.get("nodes", []):
            s = n.get("status", "stopped")
            fits = "pass_uncalibrated" in n  # only nodes that need calibration
            if not running:
                if fits:
                    s = (
                        "ready"
                        if n.get("calibrated") or s == "ready"
                        else "uncalibrated"
                    )
                else:
                    s = "stopped"
            elif n.get("armed"):  # an action sink acting (rule 9): shown in red
                s = "armed"
            elif n.get("role") != "processor":
                s = "ready"
            elif n.get("pass_uncalibrated") and s != "ready":
                s = "bypassed"
            statuses[n["id"]] = s
        offline = None if self._offline_dropped else status.get("offline")
        if self.doc.mode == "offline":  # the last offline run, not the live graph
            fitted = set((offline or {}).get("models", []))
            statuses = {s.id: "ready" for s in self.doc.strips if s.id in fitted}
        seen = len(getattr(self, "_errors", []))
        new = [plain_error(e) for e in status.get("errors", [])[seen:]]
        self._errors = list(status.get("errors", []))
        stopped = not running and self.running
        for err in new if not stopped else []:
            self.log(f"Error: {err}")
        notes = list(status.get("notes", []))  # no failure: no "Error:" (B19)
        for note in fresh(getattr(self, "_notes", []), notes):
            self.log(note)
        self._notes = notes
        if offline:
            self._offline_status(offline)
        if stopped and new:  # why it stopped, in the same line
            self.log("The pipeline stopped: " + "; ".join(new))
        elif stopped:
            self.log("The pipeline stopped: the input ended.")
        changed = running != self.running or statuses != self.statuses
        units = self._input_units()
        if units != self.doc.input_units:  # the "µV" settings that follow it
            self.doc.input_units, changed = units, True
        self.running, self.statuses = running, statuses
        self._meters(status)
        self.view.delays, self.view.delay_note = self._tap_delays(status)
        if changed:
            self.refresh_chain()

    def _input_units(self) -> dict[str, str]:
        """The shown unit of each INPUT_UNIT_NODES strip's input, from the
        data its previous strip's tap holds (live, or the last offline run):
        known when every channel shows the same unit ("" for no unit)."""
        out: dict[str, str] = {}
        strips = self.doc.strips
        for prev, strip in pairwise(strips):
            if strip.node not in INPUT_UNIT_NODES:
                continue
            probe = tap_id(prev.id)
            if self.doc.mode == "live":
                buf = self.buffers.get(probe)
                if buf is None or not buf.labels:
                    continue
                units: Sequence[str] = buf.units or ("V",) * len(buf.labels)
            else:
                info = self.offline_probes.get(probe)
                if info is None:
                    continue
                units = info.get("ch_units") or ("V",) * len(info["ch_labels"])
            shown = {display_unit(str(u) or "V")[1] for u in units}
            if len(shown) == 1:
                unit = shown.pop()
                out[strip.id] = "" if unit == NO_UNIT else unit
        return out

    def _tap_delays(self, status: dict[str, Any]) -> tuple[dict[str, float], str]:
        """Live only: how far each tap runs behind the input tap (ms), estimated
        from the strips on its path: their measured computing time plus any
        built-in delay their manifests declare (``latency_samples``). Display
        only: probes still line up by sample index (rule 8)."""
        if self.doc.mode != "live" or not status.get("running"):
            return {}, ""
        timing = {
            n["id"]: (n.get("timing") or {}).get("mean_ms", 0.0)
            for n in status.get("nodes", [])
        }
        sfreq = next((b.sfreq for b in self.buffers.values() if b.sfreq), 0.0)
        delays = {
            tap_id(sid): ms for sid, ms in self.doc.tap_delays(timing, sfreq).items()
        }
        blocks, samples = status.get("blocks") or 0, status.get("samples") or 0
        note = (
            "Estimated delay behind the input: computing time of the strips "
            "before each tap, plus any built-in delay (e.g. look-ahead) they "
            "declare. Traces still line up by sample."
        )
        if blocks and samples and sfreq:
            per_block = samples / blocks
            note += (
                f"\nEvery tap also waits for its block of data: about "
                f"{1000 * per_block / sfreq:.0f} ms ({per_block:.0f} samples)."
            )
        p95 = (status.get("latency") or {}).get("p95_ms")
        if p95 is not None:
            note += f"\nInput to output, 95% of blocks: {p95:.0f} ms."
        return delays, note

    def _offline_status(self, offline: dict[str, Any]) -> None:
        """Probes become scrollable as soon as they have data (the run writes
        them as it goes); the scrollbar spans the whole recording."""
        self.offline_probes = offline.get("probes", {})
        self.offline_features = offline.get("features", {})
        self.offline_sfreq = float(offline.get("sfreq") or 0.0)
        total = self.offline_total = int(offline.get("n_samples") or 0)
        # the scrollbar counts the input's samples (taps after a resampler map)
        sfreq = self.offline_sfreq or next(
            (p["sfreq"] for p in self.offline_probes.values()), 0.0
        )
        span = int(self.view.seconds() * sfreq)
        self.timeline.set_extent(0, max(0, total - span), span, live=False)
        recordings = offline.get("recordings") or {}
        if recordings.get("index") != self.offline_recordings.get("index"):
            self._offline_cache.clear()  # the views now show another recording
            self._feature_cache.clear()
            self._erp_cache.clear()
            if recordings.get("current"):
                self.log(f"Recording {recordings['index']}/{recordings['total']}: "
                         f"{recordings['current']}")  # fmt: skip
        moved = recordings.get("index") != self.offline_recordings.get("index")
        self.offline_recordings = recordings
        self.offline_stopping = bool(offline.get("stopping"))
        state = offline.get("state", "")
        self._review(offline.get("review") if state == "review" else None)
        if state == self.offline_state:
            if moved:
                self._transport()  # the progress bar follows the recordings
            return
        self.offline_state = state
        self.offline_unsaved = sum(str(note).endswith(_EXISTS)
                                   for note in offline.get("skipped", []))  # fmt: skip
        if state in ("done", "review"):  # the strips' events too (a review's)
            reply = self.call("offline_events")
            if reply is not None:
                self.view.events = list(reply["events"])
        previewed = self._previewing
        self._previewing = previewed and state == "running"
        run_next = self._run_after_preview and state != "running"
        if run_next:
            self._run_after_preview = False
        if state == "done" and previewed:
            self.log("The recording, as read (Run offline runs the chain).")
        elif state == "done":
            self.log(f"Offline run done in {offline.get('elapsed_s', 0):.1f} s.")
            if recordings:
                done, skipped = recordings["done"], recordings["skipped"]
                self.log(f"Recordings: done {len(done)}, skipped {len(skipped)} "
                         f"(already done), failed {len(recordings['failed'])}. "
                         f"Showing {recordings['current']}.")  # fmt: skip
                for failure in recordings["failed"]:
                    self.log(f"Failed: {failure}")
                if skipped:
                    self.log("The recordings skipped were done by an earlier run: "
                             "turn on Overwrite on the BIDS writer to run them "
                             "again.")  # fmt: skip
                if recordings.get("summary"):
                    self.log(f"QC summary: {recordings['summary']}")
            verb = "Saved to" if recordings else "Saved"  # all subjects: the folders
            for path in offline.get("saved", []):
                self.log(f"{verb} {path}")
            for note in offline.get("notes", []):  # as `meegxer run`'s "note:"
                self.log(self._strip_note(str(note)))
            for note in offline.get("skipped", []):
                self.log(self._not_saved(str(note)))
        elif state == "error" and "SecondReviewerError: " in str(offline.get("error")):
            # reviewer 1 of 2 saved: no failure (beta B18)
            self.log(f"Review saved. {plain_error(str(offline.get('error')))}.")
        elif state == "error":
            self.log(f"Offline run failed: {plain_error(str(offline.get('error')))}")
        elif state == "stopped" and previewed:
            pass  # stopped to run the chain (start, below)
        elif state == "stopped":
            if recordings:
                self.log(f"Offline run stopped: done {len(recordings['done'])}, "
                         f"skipped {len(recordings['skipped'])}, failed "
                         f"{len(recordings['failed'])}; the one being run is "
                         "done again next time.")  # fmt: skip
            else:
                self.log("Offline run stopped (nothing was saved).")
        self._transport()
        if run_next and state in ("done", "stopped"):
            self.start()  # Run offline, pressed while the preview read the file

    def _review(self, request: dict[str, Any] | None) -> None:
        """Open the review window while the offline run waits at a review strip
        (docs/dev/REVIEW.md), or the epoch review window at a Review epochs strip;
        close it when the run no longer waits."""
        window: ReviewWindow | EpochReviewWindow | None = (
            self.review_window or self.epoch_window)  # fmt: skip
        if request is not None and request == self._answered:
            return  # answered; the run has not picked the answer up yet
        if request is None:
            self._answered = None
            if window is not None:
                window.answered = True  # answered elsewhere, or the run ended
                window.close()
                self.review_window = self.epoch_window = None
            return
        if window is not None and window.request == request:
            return
        if window is not None:  # the next strip, or the next recording
            window.answered = True
            window.close()
            self.review_window = self.epoch_window = None
        current = self.offline_recordings.get("current", "")
        self.log(f"Review needed at {request['node']!r}"
                 + (f" for {current}" if current else "")
                 + f" ({request['reason']}); the run waits.")  # fmt: skip
        if request.get("kind") == "epochs":
            epochs = self.epoch_window = EpochReviewWindow(
                request, self.theme,
                submit=lambda verdicts: self._answer_review(
                    "submit_review", marks=[], epochs=verdicts),
                cancel=lambda: self._answer_review("cancel_review"),
                fetch=lambda indices, reduce: self.call(
                    "offline_review_epochs", indices=indices, reduce=reduce,
                    max_samples=EPOCH_POINTS if reduce == "none" else 1000),
                recording=current,
            )  # fmt: skip
            epochs.erp_box.set_y_range(self.settings["visualization"]["y_range"])
            epochs.setStyleSheet(stylesheet(self.theme, self.scale))
            epochs.show()
            epochs.raise_()
            return
        window = self.review_window = ReviewWindow(
            request, self.theme,
            submit=lambda marks, viewed, bads: self._answer_review(
                "submit_review", marks=marks, viewed=viewed, bads=bads),
            cancel=lambda: self._answer_review("cancel_review"),
            recording=current,
            settings=self.settings.get("review"),
        )  # fmt: skip
        window.on_display = self.redraw
        window.setStyleSheet(stylesheet(self.theme, self.scale))
        window.show()
        window.raise_()

    def review_at_import(self, entry: dict[str, Any]) -> None:
        """Review the recording itself, before any pipeline (docs/dev/REVIEW.md):
        an offline run of the raw input shows it; the review is saved with the
        recording and every pipeline reading it uses it."""
        if self.running or self.offline_state in ("running", "review"):
            self.log("Stop the running pipeline before reviewing at import.")
            return
        node = {"node": entry["node"], "params": dict(entry.get("params", {}))}
        request = self.call("import_review_open", node=node)
        if request is None:
            return
        reviewer = self.ask_reviewer()
        if reviewer is None:
            return
        raw = {"id": "input", "node": node["node"],
               "params": {**node["params"], "import_review": False}}  # fmt: skip
        tap = {"id": IMPORT_TAP, "node": "meegxer.core.probe", "input": "input",
               "params": {"keep_seconds": 0.0}}  # fmt: skip
        pipeline = {"spec_version": SPEC_VERSION, "nodes": [raw, tap]}
        if self.call("run_offline", pipeline=pipeline) is None:
            return
        self._offline_dropped = False
        self.offline_state = "running"
        self.offline_probes.clear()
        self._offline_cache.clear()
        if self.import_window is not None:
            self.import_window.answered = True
            self.import_window.close()
        name = Path(str(node["params"].get("path") or request["file"])).name
        window = self.import_window = ReviewWindow(
            request, self.theme,
            submit=lambda marks, viewed, bads: self._save_import_review(
                node, marks, viewed, bads, reviewer),
            cancel=lambda: None, recording=name,
            settings=self.settings.get("review"), import_mode=True,
        )  # fmt: skip
        window.probe = IMPORT_TAP
        window.on_display = self.redraw
        window.setStyleSheet(stylesheet(self.theme, self.scale))
        window.show()
        window.raise_()
        self.log(f"Reviewing {name} at import (the raw recording).")

    def _save_import_review(self, node: dict[str, Any], marks: list[dict[str, Any]],
                            viewed: list[list[float]], bads: list[str],
                            reviewer: str) -> None:  # fmt: skip
        window = self.import_window
        crop = window.crop_span() if window is not None else None
        reply = self.call("save_import_review", node=node, marks=marks, bads=bads,
                          crop=None if crop is None else list(crop),
                          viewed=viewed, reviewer=reviewer)  # fmt: skip
        if reply is None:
            return
        self.log(f"Review at import saved to {reply['file']}; every pipeline "
                 "reading this recording uses it.")  # fmt: skip
        if self.recording_window.isVisible():
            self.recording_window.load(self.recording_window.entry)
        self.use_recording_info(self._describe_input())

    def _answer_review(self, method: str, **params: Any) -> None:
        window = self.review_window or self.epoch_window
        if window is not None:
            self._answered = window.request
        self.review_window = self.epoch_window = None
        if self.call(method, **params) is not None:
            n = len(params.get("marks", []))
            saved = f"Review saved ({n} mark{'s' if n != 1 else ''}); the run goes on."
            if "epochs" in params:
                kept = sum(bool(v.get("keep", True)) for v in params["epochs"])
                saved = (f"Epoch review saved ({kept} of {len(params['epochs'])} "
                         "kept); the run goes on.")  # fmt: skip
            self.log(saved if method == "submit_review" else "Review cancelled.")

    def _strip_note(self, note: str) -> str:
        """A strip's note on the run (``node: text``; all subjects:
        ``recording: node: text``) with the strip's name for its id."""
        who, _, text = note.partition(": ")
        label, node_id = "", who
        if text and who not in {s.id for s in self.doc.strips}:  # a recording
            node_id, _, text = text.partition(": ")
            label = f"{who}: "
        strip = next((s for s in self.doc.strips if s.id == node_id), None)
        if strip is None or not text:
            return f"Note: {note}"
        return f"{label}{title(strip.node, strip.params)}: {text}"

    def _not_saved(self, note: str) -> str:
        """A skipped save in words: an existing file kept names its strip's
        Overwrite (a rerun with new settings otherwise keeps the old file)."""
        if not note.endswith(_EXISTS):
            return f"Not saved: {note}"
        who, _, path = note.removesuffix(_EXISTS).rpartition(": ")
        strip_id = who.rpartition(": ")[2]  # all subjects: "recording: strip"
        strip = next((s for s in self.doc.strips if s.id == strip_id), None)
        name = f"the {title(strip.node, strip.params)} strip" if strip else "its strip"
        return (
            f"Not saved: {path} exists, so the file from before is kept. "
            f"Turn on Overwrite on {name} to replace it."
        )

    def _meters(self, status: dict[str, Any]) -> None:
        if self.doc.mode == "offline":
            rec = self.offline_recordings
            where = (f" {rec['index']}/{rec['total']} {rec['current']}"
                     if rec.get("current") and self.offline_state == "running"
                     else "")  # fmt: skip
            state = "stopping…" if self.offline_stopping else self.offline_state
            if self._previewing and state == "running":
                state = "reading the recording…"
            unsaved = self.offline_unsaved if state == "done" else 0
            if unsaved:  # an earlier run's file kept: easy to miss in the log
                where += (f" · {unsaved} file{'s' if unsaved != 1 else ''} not saved: "
                          "existed (see the log)")  # fmt: skip
            self.status_line.setText(f"offline: {state or 'ready'}{where}")
            return
        running = status.get("running")
        parts = ["● running" if running else "○ stopped"]
        if running and status.get("sterile"):  # the processing in its container
            parts[0] += " (Sterile)"
        blocks = status.get("blocks") or 0
        uptime = status.get("uptime_s") or 0
        if running and blocks and uptime:
            busy = sum(
                (n.get("timing") or {}).get("mean_ms", 0.0)
                for n in status.get("nodes", [])
            )
            parts.append(
                f"processing load {100 * busy / (1000 * uptime / blocks):.0f}%"
            )
        p95 = (status.get("latency") or {}).get("p95_ms")
        if running and p95 is not None:
            parts.append(f"delay {p95:.0f} ms (95% of blocks)")
        if running and "overruns" in status:
            parts.append(f"late blocks {status['overruns']}")
        if running and self.buffers:
            shown = sum(b.dropped for b in self.buffers.values())
            shown += sum(b.dropped for b in self.feature_buffers.values())
            parts.append(f"display frames skipped {shown}")
        self.status_line.setText(" · ".join(parts))

    def on_frame(self, frame: DisplayFrame | FeatureFrame) -> None:
        if isinstance(frame, FeatureFrame) and "condition" in frame.dims:
            self.erp_frames[frame.probe] = frame  # an ERP tap: the newest whole
            return
        if isinstance(frame, FeatureFrame):
            features = self.feature_buffers.get(frame.probe)
            if features is None:
                features = self.feature_buffers[frame.probe] = FeatureBuffer()
            features.add(frame)
            return
        buf = self.buffers.get(frame.probe)
        if buf is None:
            buf = self.buffers[frame.probe] = ProbeBuffer()
        buf.add(frame)

    # -- drawing ----------------------------------------------------------------------

    def _shown(self) -> tuple[str | None, list[str]]:
        if self.view_tap is not None:  # a rail output (features have their view)
            return tap_id(self.view_tap), []
        main = next((tap_id(k) for k, v in self.taps.items() if v == "main"), None)
        comps = [tap_id(k) for k, v in self.taps.items() if v == "comparison"]
        return main, comps

    def _live_reference(self, buf: ProbeBuffer) -> ProbeBuffer:
        """The Main probe's buffer, so all probes line up by index (a tap after
        a resampler counts other bins: its own)."""
        main, _ = self._shown()
        ref = self.buffers.get(main) if main else None
        same = ref is not None and ref.bin_size == buf.bin_size
        if ref is not None and same and ref.bin_rate == buf.bin_rate:
            return ref
        return buf

    def _live_window(
        self, probe: str, seconds: float, end: int | None = None
    ) -> Window | None:
        """The window ending at bin ``end`` (default: the newest); time in
        seconds before the newest data, or since the stream started (setting
        ``visualization.time_axis``). Always the full span: while the history
        is shorter, the part before the first data stays blank."""
        buf = self.buffers.get(probe)
        if buf is None or not buf.labels or not buf.bin_rate:
            return None
        ref = self._live_reference(buf)
        if end is not None:  # the panner counts the Main probe's bins
            main, _ = self._shown()
            panned = self.buffers.get(main) if main else None
            if panned is not None and panned.bin_rate != buf.bin_rate:
                end = round(end * buf.bin_rate / panned.bin_rate)  # the same time
        newest = ref.end_bin
        end = newest if end is None else min(end, newest)
        n = max(2, int(seconds * buf.bin_rate))
        mins, maxs, bypassed = buf.window(end, n)
        origin = 0 if self._since_start() else newest  # bin 0 = the source's sample 0
        t = (np.arange(end - n, end) - origin) / buf.bin_rate
        return Window(probe, buf.labels, t, mins, maxs, bypassed, buf.bin_rate,
                      buf.classes, buf.scores, buf.filters, buf.units)  # fmt: skip

    def _offline_window(
        self,
        probe: str,
        seconds: float,
        offset: int | None = None,
        rate: float | None = None,
        display: dict[str, Any] | None = None,
        full_rate: bool = False,
    ) -> Window | None:
        """The window starting ``offset`` samples, counted at ``rate``, into the
        recording (default: where the panner is, at the input's rate). A tap
        after a resampler is at another rate: the same time (rule 8). With
        ``display`` (the review window's), through a display montage and
        filter computed in the core. With ``full_rate`` (the spectrum's),
        every sample, not min/max bins: a spectrum of the bins' mid-lines
        folds what lies above their rate's half back into the band."""
        info = self.offline_probes.get(probe)
        if info is None or not info.get("n_filled"):
            return None
        n = max(2, int(seconds * info["sfreq"]))
        if offset is None:
            offset, rate = self.timeline.position(), self.offline_sfreq
        if rate and rate != info["sfreq"]:
            offset = round(offset * info["sfreq"] / rate)
        start = info["first_sample"] + offset
        key = (start, n, int(info["n_filled"]), repr(display))
        slot = probe if display is None else f"{probe}#review"  # apart from the view
        if full_rate:
            slot += "#full"
        cached = self._offline_cache.get(slot)
        retry = self._offline_retry.get(slot, 0.0)  # a failed reply: a second later
        if (cached is not None and cached[0] == key
                and (cached[1] is not None or time.monotonic() < retry)):  # fmt: skip
            return cached[1]
        options = {"display": display} if display else {}
        reply = self.call("offline_window", probe=probe, start=start, n_samples=n,
                          max_bins=n if full_rate else 2000, **options)  # fmt: skip
        if reply is None:
            self._offline_cache[slot] = (key, None)  # not asked each redraw,
            self._offline_retry[slot] = time.monotonic() + 1.0  # but soon again
            return None
        mins = np.array(reply["mins"], dtype=float).reshape(len(reply["ch_labels"]), -1)
        maxs = np.array(reply["maxs"], dtype=float).reshape(mins.shape)
        size = reply["bin_size"]
        t = (reply["start_bin"] + np.arange(mins.shape[1])) * size / info["sfreq"]
        bypassed = np.full(mins.shape[1], bool(info.get("bypassed")))
        win = Window(
            probe,
            tuple(reply["ch_labels"]),
            t,
            mins,
            maxs,
            bypassed,
            info["sfreq"] / size,
            tuple(info.get("ch_classes", ())),
            tuple(info.get("ch_scores", ())),
            filters_from_wire(info.get("filters")),
            tuple(str(u) for u in info.get("ch_units", ())),
        )
        self._offline_cache[slot] = (key, win)
        return win

    def redraw(self) -> None:
        kind = self.doc.tap_kind(self.view_tap) if self.view_tap else "signal"
        self.views.setCurrentIndex({"features": 1, "erp": 2}.get(kind, 0))
        if kind == "features":
            self._draw_features()
            return
        if kind == "erp":
            self._draw_erp()
            return
        main, comps = self._shown()
        review = self.review_window
        if review is None or not review.isVisible():  # else a review at import
            review = self.import_window
            if review is not None and review.probe:
                main, comps = review.probe, []
        if review is not None and review.isVisible():  # the run waits for it
            info = self.offline_probes.get(main) if main else None
            info = info or next(iter(self.offline_probes.values()), None)
            review.seek_rate = float(info["sfreq"]) if info else 0.0
            review.source_labels = tuple(info.get("ch_labels", ())) if info else ()
            provider = self._panned_provider(review.panner, review.seconds(), main,
                                             review.display())  # fmt: skip
            review.refresh(self.view, provider, main, comps)
        if self.stacked.isVisible():  # the signal view rests meanwhile
            self.stacked.refresh(self.view, self._stacked_provider(main), main, comps)
            return
        full = self.view.mode == "spectrum"  # a spectrum needs every sample
        provider = self._panned_provider(self.timeline, self.view.seconds(), main,
                                         full_rate=full)  # fmt: skip
        self.view.empty_text = self._empty_text()
        self.view.mixing = self._mixing_for(self.view_tap)
        self.view.refresh(provider, main, comps)

    def _empty_text(self) -> str:
        """What the signal view says while it has nothing to show: the next
        step, not just "nothing"."""
        missing = self.doc.input_missing()
        if self._previewing and self.offline_state == "running":
            return "Reading the recording…"
        if self.doc.mode == "offline":
            if missing:
                return f"Nothing to show yet: {missing}"
            if self.offline_state == "running":
                return "Running…"
            if not self.offline_state:
                return "Press Run offline to process the recording"
        elif not self.running:
            if missing:
                return f"Nothing to show yet: {missing}, then press Start"
            return "Press Start to see the signal"
        return "Nothing shown: click a ◇ tap in the chain"

    def _mixing_for(
        self, tap: str | None
    ) -> tuple[tuple[str, ...], npt.NDArray[np.float64]] | None:
        """For a rail of components in the spectrum view (``ica1:ics``): the
        sensors and mixing matrix of the node writing it (ICA's ``winv``), so
        the head plot maps the selected components back on the electrodes.
        Read from the core when the run changes, and live every 2 s (a
        calibration replaces the model)."""
        if tap is None or ":" not in tap or self.view.mode != "spectrum":
            return None
        node = tap.split(":", 1)[0]
        offline = self.doc.mode == "offline"
        key = (offline, self.offline_state if offline else "")
        now = time.monotonic()
        cached = self._mixing.get(node)
        if cached is not None and cached[0] == key and (offline or now - cached[1] < 2):
            return cached[2]  # type: ignore[no-any-return]
        mixing = None
        try:
            reply = self.link.call("get_model", node=node, offline=offline)
        except (RpcError, TimeoutError):
            reply = None  # e.g. nothing loaded yet: no map until there is a model
        model = state_from_json(reply["model"]) if reply and reply["model"] else None
        if isinstance(model, dict) and "winv" in model and "channels" in model:
            mixing = (tuple(model["channels"]), np.asarray(model["winv"], dtype=float))
        self._mixing[node] = (key, now, mixing)
        return mixing

    def _draw_features(self) -> None:
        """The tapped feature strip's windows over the feature view's span:
        live from the display stream, offline from the run's feature store."""
        assert self.view_tap is not None
        probe = tap_id(self.view_tap)
        view = self.feature_view
        name = self.view.names.get(probe, self.view_tap)
        seconds = view.seconds()
        if self.doc.mode == "live":
            series, t0, t1 = self._live_features(probe, seconds)
        else:
            series, t0, t1 = self._offline_features(probe, seconds)
        view.truth = self._true_classes(self.view_tap)
        view.refresh(series, name, t0, t1)

    def _true_classes(self, strip_id: str) -> list[tuple[float, float, str]]:
        """A classifier's trials (CSP, LDA: its classes, from Trial start to
        Trial end after each cue), from the input's events, offline: the
        ground truth its view shows behind the lines."""
        try:
            strip = self.doc.get(strip_id.partition(":")[0])
        except KeyError:
            return []
        params = strip.params
        if "classes" not in params or self.doc.mode != "offline":
            return []
        classes = {c.strip() for c in str(params["classes"]).split(",") if c.strip()}
        lo, hi = float(params.get("tmin", 0.0)), float(params.get("tmax", 0.0))
        return [(float(e["onset"]) + lo, float(e["onset"]) + hi, str(e["label"]))
                for e in self.view.events if e["label"] in classes]  # fmt: skip

    def _draw_erp(self) -> None:
        """The tapped epochs rail's running ERP: live from the display stream
        (the newest frame holds it whole), offline from the run's ERP tap."""
        assert self.view_tap is not None
        probe = tap_id(self.view_tap)
        name = self.view.names.get(probe, self.view_tap)
        live = self.doc.mode == "live"
        erp = self._live_erp(probe) if live else self._offline_erp(probe)
        self.erp_view.refresh(erp, name, live)

    def _live_erp(self, probe: str) -> Erp | None:
        frame = self.erp_frames.get(probe)
        if frame is None:
            return None
        units = frame.units if frame.unit_dim == "channel" else ()
        return _erp(frame.dims, frame.coords, frame.counts, frame.values, frame.unit,
                    units)  # fmt: skip

    def _offline_erp(self, probe: str) -> Erp | None:
        """Read again when the run moves on (at most once a second while it
        runs: the ERP grows with each recording's epochs)."""
        key = (self.offline_state, self.offline_recordings.get("index"))
        cached = self._erp_cache.get(probe)
        now = time.monotonic()
        if (
            cached is not None
            and cached[0] == key
            and (self.offline_state != "running" or now - cached[1] < 1.0)
        ):
            return cached[2]
        erp = None
        if self.offline_state:
            reply = self.call("offline_erp", probe=probe)
            if reply is not None and reply["dims"]:
                values = np.array(reply["values"], dtype=float)  # null: NaN
                erp = _erp(tuple(reply["dims"]), reply["coords"],
                           tuple(reply["counts"]), values,
                           str(reply.get("unit", "")),
                           tuple(str(u) for u in reply.get("units", ())))  # fmt: skip
        self._erp_cache[probe] = (key, now, erp)
        return erp

    def _reset_erp(self) -> None:
        if self.view_tap is not None and self.running:
            self.call("reset_probe", probe=tap_id(self.view_tap))

    def _live_features(
        self, probe: str, seconds: float
    ) -> tuple[FeatureSeries | None, float, float]:
        buf = self.feature_buffers.get(probe)
        panner = self.feature_view.panner
        if buf is None or not buf.windows or not buf.sfreq:
            panner.set_extent(0, 0, 1, live=True)
            return None, -seconds, 0.0
        ends = np.array([w[1] for w in buf.windows])
        newest, n = int(ends[-1]), max(1, int(seconds * buf.sfreq))
        panner.since_start = self._since_start()
        panner.set_extent(min(int(ends[0]) + n, newest), newest, n, live=True)
        end = panner.position()
        idx = np.flatnonzero((ends > end - n) & (ends <= end))
        if FeatureView.spectral(buf.dims) and idx.size:
            idx = idx[-1:]  # live spectrum: the newest window shown
        origin = 0 if self._since_start() else newest
        t0, t1 = (end - n - origin) / buf.sfreq, (end - origin) / buf.sfreq
        if not idx.size:
            return None, t0, t1
        values = np.stack([buf.values[i] for i in idx])
        t = (ends[idx] - origin) / buf.sfreq
        series = FeatureSeries(probe, buf.dims, buf.coords, t, values, 0, *buf.units)
        return series, t0, t1

    def _offline_features(
        self, probe: str, seconds: float
    ) -> tuple[FeatureSeries | None, float, float]:
        info = self.offline_features.get(probe)
        panner, sfreq = self.feature_view.panner, self.offline_sfreq
        if info is None or not sfreq:
            return None, 0.0, seconds
        n = max(1, int(seconds * sfreq))
        panner.set_extent(0, max(0, self.offline_total - n), n, live=False)
        start = panner.position()
        t0, t1 = start / sfreq, (start + n) / sfreq
        dims = tuple(info["dims"])
        reduce = "mean" if FeatureView.spectral(dims) else "none"
        key = (start, n, reduce, int(info["n_windows"]))
        cached = self._feature_cache.get(probe)
        if cached is not None and cached[0] == key:
            return cached[1], t0, t1
        reply = self.call("offline_features", probe=probe, start=start,
                          stop=start + n, max_windows=2000, reduce=reduce)  # fmt: skip
        if reply is None or not reply["windows"]:
            return None, t0, t1
        coords = {k: tuple(v) for k, v in reply["coords"].items()}
        values = np.array(reply["values"], dtype=float)
        stops = np.array([w[1] for w in reply["windows"]], dtype=float)
        series = FeatureSeries(probe, dims, coords, stops / sfreq, values,
                               int(reply["n_windows"]),
                               *units_from_wire(reply))  # fmt: skip
        self._feature_cache[probe] = (key, series)
        return series, t0, t1

    def _stacked_provider(self, main: str | None) -> Callable[..., Window | None]:
        return self._panned_provider(self.stacked.panner, self.stacked.seconds(), main)

    def _since_start(self) -> bool:
        return bool(self.settings["visualization"].get("time_axis") == "since_start")

    def _panned_provider(
        self,
        panner: Panner,
        seconds: float,
        main: str | None,
        display: dict[str, Any] | None = None,
        full_rate: bool = False,
    ) -> Callable[..., Window | None]:
        """Windows at a panner's position, after setting its range: the whole
        recording offline, the kept history live; ``full_rate``: offline,
        every sample (for a spectrum)."""
        if self.doc.mode == "live":
            buf = self.buffers.get(main) if main else None
            buf = buf or next(iter(self.buffers.values()), None)
            if buf is None or not buf.bin_rate:
                return self._live_window
            ref = self._live_reference(buf)
            newest, oldest = ref.end_bin, ref.oldest_bin
            n = int(seconds * buf.bin_rate)
            panner.since_start = self._since_start()
            panner.set_extent(min(oldest + n, newest), newest, n, live=True)
            end = panner.position()
            return lambda p, s: self._live_window(p, s, end=end)
        info = self.offline_probes.get(main) if main else None
        info = info or next(iter(self.offline_probes.values()), None)
        if info is None:
            return self._offline_window
        span = int(seconds * info["sfreq"])
        total = int(info.get("n_samples") or 0)
        panner.set_extent(0, max(0, total - span), span, live=False)
        offset, rate = panner.position(), info["sfreq"]
        return lambda p, s: self._offline_window(p, s, offset=offset, rate=rate,
                                                 display=display,
                                                 full_rate=full_rate)  # fmt: skip

    def show_stacked(self) -> None:
        self.stacked.show()
        self.stacked.raise_()
        self.view.set_active(False)
        self.timeline.setEnabled(False)

    def _stacked_closed(self) -> None:
        self.view.set_active(True)
        self.timeline.setEnabled(True)

    def _confirm_close(self) -> str:
        """While running: "stop", "keep" (running in the daemon) or "cancel"."""
        box = QMessageBox(self)
        box.setWindowTitle("Close MeegXer")
        box.setText("The pipeline is running.")
        box.setInformativeText("Stop it, or keep it running in the processing "
                               "engine after the window closes?")  # fmt: skip
        stop = box.addButton("Stop and close", QMessageBox.ButtonRole.AcceptRole)
        keep = box.addButton("Keep running", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        clicked = box.clickedButton()
        return "stop" if clicked is stop else "keep" if clicked is keep else "cancel"

    def _confirm_close_offline(self) -> bool:
        """While an offline run goes: whether to stop it and close."""
        box = QMessageBox(self)
        box.setWindowTitle("Close MeegXer")
        box.setText("An offline run is going.")
        rec = self.offline_recordings
        done = (f" {len(rec.get('done', []))} of {rec.get('total')} recordings are "
                "done; the one being run is done again next time."
                if rec.get("total") else "")  # fmt: skip
        box.setInformativeText(f"Closing stops it.{done} Stop it and close?")
        stop = box.addButton("Stop and close", QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        return box.clickedButton() is stop

    def closeEvent(self, event: QCloseEvent) -> None:
        confirm = self.settings["general"]["confirm_quit_running"]
        if confirm and not self.running and self._offline_busy():
            # beta B6: the run was lost (the engine shut down) without a word
            if not self._confirm_close_offline():
                event.ignore()
                return
            self.call("stop_offline")
        if self.running and confirm:
            choice = self._confirm_close()
            if choice == "cancel":
                event.ignore()
                return
            if choice == "stop":
                self.stop()
        self.save_state()
        self._render.stop()
        self._recovery_timer.stop()
        self.stacked.close()
        self.recording_window.close()
        if self.owns_daemon and not self.running:
            self.call("shutdown")
        elif self.running:
            print(
                "MeegXer: the pipeline keeps running in the daemon "
                "(stop it with `meegxer stop`)."
            )
        self.link.close()
        self._closed = True
        super().closeEvent(event)


def _erp(
    dims: tuple[str, ...],
    coords: Mapping[str, Sequence[object]],
    counts: tuple[int, ...],
    values: npt.NDArray[np.float64],
    unit: str,
    units: tuple[str, ...] = (),
) -> Erp:
    """An ERP tap's frame or offline reply: ``(stat, condition, channel,
    time)``, the means and their SEM (display protocol 0.4)."""
    shape = tuple(len(coords.get(d, ())) for d in dims)
    values = np.asarray(values, dtype=float).reshape(shape)
    stats = [str(s) for s in coords.get("stat", ("mean",))]
    if "stat" not in dims:
        values = values[np.newaxis]
    sem = values[stats.index("sem")] if "sem" in stats else None
    return Erp(tuple(str(c) for c in coords.get("condition", ())), counts,
               tuple(str(c) for c in coords.get("channel", ())),
               np.asarray(coords.get("time", ()), dtype=float),
               values[stats.index("mean")], unit, sem, units)  # fmt: skip
