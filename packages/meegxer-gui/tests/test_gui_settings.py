"""Settings: colour maps, the dialog, and settings + remembered state in the
main window."""

import json
import subprocess
from pathlib import Path
from typing import Any

import jsonschema
import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from meegxer.core import settings as core_settings
from meegxer.gui.colormaps import DIVERGING, SEQUENTIAL, Maps, hex_rgb
from meegxer.gui.settings_dialog import SettingsDialog
from meegxer.gui.theme import load_theme

DARK, LIGHT = load_theme("dark"), load_theme("light")


def dispose(qapp: QApplication, *widgets: QWidget) -> None:
    for w in widgets:
        w.close()
        w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()


# -- colour maps --------------------------------------------------------------------


def test_every_map_gives_colours_from_low_to_high() -> None:
    s = np.linspace(0, 1, 5)
    for name in SEQUENTIAL:
        rgb = Maps(sequential=name).sequential_rgb(s, DARK)
        assert rgb.shape == (5, 3) and rgb.dtype == np.uint8
        assert not np.array_equal(rgb[0], rgb[-1])
    viridis = Maps().sequential_rgb([0.0, 1.0], DARK)
    assert viridis.tolist() == [[68, 1, 84], [253, 231, 37]]  # viridis' own ends


def test_maps_stay_fixed_unless_flipped_on_a_light_theme() -> None:
    s = np.array([0.0, 1.0])
    fixed = Maps()
    assert np.array_equal(fixed.sequential_rgb(s, DARK), fixed.sequential_rgb(s, LIGHT))
    flipped = Maps(flip_on_light=True)
    assert np.array_equal(
        flipped.sequential_rgb(s, DARK), fixed.sequential_rgb(s, DARK)
    )
    assert np.array_equal(flipped.sequential_rgb(s, LIGHT),
                          fixed.sequential_rgb(s[::-1], LIGHT))  # fmt: skip
    assert np.array_equal(flipped.peak_rgb(s, LIGHT), fixed.peak_rgb(s[::-1], LIGHT))


def test_diverging_maps_run_blue_to_red_through_their_centre() -> None:
    centres = {"blue-white-red": "white", "blue-black-red": "black", "meegxer": "bg"}
    assert set(centres) == set(DIVERGING)
    for name, centre in centres.items():
        neg, mid, pos = Maps(diverging=name).diverging_rgb([-1.0, 0.0, 1.0], DARK)
        assert neg[2] > neg[0] and pos[0] > pos[2]  # blue, then red
        if centre == "white":
            assert mid.min() > 200
        elif centre == "black":
            assert mid.max() < 60
        else:
            assert np.abs(mid.astype(int) - hex_rgb(DARK.plot_background)).max() <= 2
    # never flipped: that would swap what the colours mean
    flip = Maps(flip_on_light=True)
    assert np.array_equal(flip.diverging_rgb([-1.0], LIGHT),
                          Maps().diverging_rgb([-1.0], LIGHT))  # fmt: skip


def test_the_head_plot_paints_with_the_chosen_map() -> None:
    from meegxer.gui.headplot import HeadInput, HeadMap, render

    labels = ("Fz", "Cz", "Pz", "O1", "O2")
    f = np.arange(0, 60.5, 0.5)
    psd = 1 + np.array([[0], [5], [20], [50], [50]]) * np.exp(
        -0.5 * ((f - 10) / 0.8) ** 2
    )
    data = HeadInput(labels=labels, f=f, psd=psd, band=(8.0, 13.0))
    for name in ("viridis", "magma"):
        m = render(data, DARK, maps=Maps(sequential=name))
        assert isinstance(m, HeadMap)
        n = len(m.scale[2])
        expected = Maps(sequential=name).sequential_rgb((np.arange(n) + 0.5) / n, DARK)
        assert m.scale[2] == [tuple(int(c) for c in rgb) for rgb in expected]


# -- the dialog ---------------------------------------------------------------------


class FakePlugins:
    def __init__(self) -> None:
        self.entries = [
            {"name": "script.notch", "version": "0.1.0", "where": "python -m x",
             "unsandboxed": True, "description": "Notch"},
            {"name": "meegxer.eeglab.asr", "version": "1.0.0", "where": "img:1",
             "unsandboxed": False, "description": "ASR"},
        ]  # fmt: skip
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> tuple[int, str, str]:
        self.calls.append(args)
        if args[0] == "remove":
            self.entries = [e for e in self.entries if e["name"] != args[1]]
            return 0, f"removed {args[1]}", ""
        return 0, json.dumps(self.entries), ""


def dialog(qapp: QApplication, **changes: Any) -> tuple[SettingsDialog, FakePlugins]:
    current = core_settings.defaults()
    for key, value in changes.items():
        core_settings.put(current, key.replace("__", "."), value)
    plugins = FakePlugins()
    return SettingsDialog(current, DARK, plugins=plugins), plugins


def test_changes_preview_at_once_and_cancel_goes_back(qapp: QApplication) -> None:
    d, _ = dialog(qapp)
    seen: list[dict[str, Any]] = []
    d.changed.connect(seen.append)
    assert d.pages.count() == 7
    from PySide6.QtWidgets import QComboBox

    seq = next(c for c in d.findChildren(QComboBox)
               if c.findData("cividis") >= 0
               and "band-power" in c.toolTip())  # fmt: skip
    seq.setCurrentIndex(seq.findData("cividis"))
    assert seen[-1]["visualization"]["sequential"] == "cividis"
    assert d.settings()["visualization"]["sequential"] == "cividis"
    d.reject()
    assert seen[-1]["visualization"]["sequential"] == "viridis"  # back as it was
    dispose(qapp, d)


def test_reset_restores_the_defaults_and_settings_stay_valid(
    qapp: QApplication,
) -> None:
    d, _ = dialog(qapp, appearance__scale=150, general__advanced=True,
                  visualization__spectrum__band=[4.0, 8.0])  # fmt: skip
    from PySide6.QtWidgets import QCheckBox, QDoubleSpinBox

    advanced = next(c for c in d.findChildren(QCheckBox) if "advanced" in c.text())
    assert advanced.isChecked()
    spins = [
        s
        for s in d.findChildren(QDoubleSpinBox)
        if s.suffix() == " Hz" and not s.specialValueText()
    ]  # the band's
    assert [s.value() for s in spins] == [4.0, 8.0]
    d.reset_defaults()
    assert d.settings() == core_settings.defaults()
    assert not advanced.isChecked() and [s.value() for s in spins] == [8.0, 13.0]
    spins[1].setValue(20.0)
    spins[1].editingFinished.emit()
    assert d.settings()["visualization"]["spectrum"]["band"] == [8.0, 20.0]
    jsonschema.validate(d.settings(), core_settings.schema())  # savable
    dispose(qapp, d)


def test_pages_group_their_rows(qapp: QApplication) -> None:
    """Processing holds what shares the computer (workers, plugin CPUs, the
    cache); General keeps starting and closing, the engine address under
    Connection; Visualization's rows come in three titled sections."""
    from PySide6.QtWidgets import QFormLayout, QLabel

    d, _ = dialog(qapp)

    def rows(name: str) -> list[str]:
        names = [d.pages.item(i).text() for i in range(d.pages.count())]
        page = d.stack.widget(names.index(name))
        assert page is not None
        form = page.findChild(QFormLayout)
        assert form is not None
        out = []
        for r in range(form.rowCount()):
            item = (form.itemAt(r, QFormLayout.ItemRole.LabelRole)
                    or form.itemAt(r, QFormLayout.ItemRole.SpanningRole))  # fmt: skip
            widget = item.widget() if item is not None else None
            if isinstance(widget, QLabel) and widget.text():
                out.append(f"## {widget.text()}" if widget.objectName() == "section"
                           else widget.text())  # fmt: skip
        return out

    assert rows("Processing") == ["Workers (all subjects)", "Plugin CPUs (live)",
                                  "Offline cache"]  # fmt: skip
    general = rows("General")
    assert general[-2:] == ["## Connection", "Engine address"]
    assert not {"Workers (all subjects)", "Plugin CPUs (live)"} & set(general)
    assert "Offline cache" not in rows("Data & storage")
    assert [r for r in rows("Visualization") if r.startswith("## ")] == [
        "## Colours",
        "## Signal view",
        "## Spectrum & head plot",
    ]
    dispose(qapp, d)


@pytest.mark.own_process  # restyles the whole application
def test_the_page_list_fits_its_names_at_any_text_size(qapp: QApplication) -> None:
    """At 150 % text the longest page name was wider than the fixed 170-px
    list: a horizontal scroll bar showed under the names (a Windows check,
    D4). The list now fits its names, also when the size changes while the
    dialog is open (Appearance previews at once)."""
    from meegxer.gui.theme import stylesheet

    def fits(d: SettingsDialog) -> bool:
        return d.pages.sizeHintForColumn(0) <= d.pages.viewport().width()

    try:
        for scale in (1.0, 1.5, 2.0):
            qapp.setStyleSheet(stylesheet(DARK, scale))
            d, _ = dialog(qapp)
            d.show()
            qapp.processEvents()
            assert fits(d), scale  # before: 169 px of names in 168 at 150 %
            assert d.pages.width() >= 170
            dispose(qapp, d)
        qapp.setStyleSheet(stylesheet(DARK, 1.0))
        d, _ = dialog(qapp)
        d.show()
        qapp.processEvents()
        qapp.setStyleSheet(stylesheet(DARK, 1.5))  # raised while it is open
        qapp.processEvents()
        assert fits(d)
        dispose(qapp, d)
    finally:
        qapp.setStyleSheet("")


def test_review_rows_follow_the_units(qapp: QApplication) -> None:
    """Sensitivity and speed are for clinical units, channel spacing and page
    for µV units: only the chosen units' rows are enabled, labels too."""
    from PySide6.QtWidgets import QComboBox, QDoubleSpinBox

    d, _ = dialog(qapp, review__units="uv")
    units = next(c for c in d.findChildren(QComboBox) if c.findData("uv") >= 0)
    spins = {s.suffix().strip(): s for s in d.findChildren(QDoubleSpinBox)
             if s.suffix().strip() in ("µV/mm", "mm/s", "µV", "s")}  # fmt: skip

    def enabled() -> dict[str, bool]:
        return {unit: spin.isEnabled() for unit, spin in spins.items()}

    assert enabled() == {"µV/mm": False, "mm/s": False, "µV": True, "s": True}
    units.setCurrentIndex(units.findData("uv_per_mm"))
    assert enabled() == {"µV/mm": True, "mm/s": True, "µV": False, "s": False}
    d.reset_defaults()  # the defaults are clinical
    assert enabled()["µV/mm"] and not enabled()["s"]
    dispose(qapp, d)


def test_the_plugins_page_lists_and_removes(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    d, plugins = dialog(qapp)
    rows = [d.plugin_list.item(i).text() for i in range(d.plugin_list.count())]
    assert rows == ["script.notch  0.1.0  (local, unsandboxed)",
                    "meegxer.eeglab.asr  1.0.0  (container)"]  # fmt: skip
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: QMessageBox.StandardButton.Yes)  # fmt: skip
    d.plugin_list.setCurrentRow(0)
    d._remove_plugin()
    assert ["remove", "script.notch"] in plugins.calls
    assert d.plugin_list.count() == 1
    asked: list[bool] = []
    d.add_script_requested.connect(lambda: asked.append(True))
    from PySide6.QtWidgets import QPushButton

    add = next(b for b in d.findChildren(QPushButton) if b.text().startswith("Add a"))
    add.click()
    assert asked == [True]
    dispose(qapp, d)


def test_the_plugin_list_comes_from_the_plugin_command(tmp_path: Path) -> None:
    from meegxer.gui.settings_dialog import plugin_cli

    code, out, err = plugin_cli(["list", "--json"])
    assert code == 0, err
    assert isinstance(json.loads(out), list)


# -- the main window ----------------------------------------------------------------


def _window(control: str, **kw: Any) -> Any:
    from meegxer.gui.connection import DaemonLink
    from meegxer.gui.main_window import MainWindow

    return MainWindow(DaemonLink(control), **kw)


def test_the_window_starts_from_settings_then_remembered_state(
    qapp: QApplication, daemon: tuple[str, subprocess.Popen[bytes]]
) -> None:
    control, _ = daemon
    s = core_settings.defaults()
    core_settings.put(s, "general.advanced", True)
    core_settings.put(s, "general.start_mode", "offline")
    core_settings.put(s, "visualization.span", 20)
    core_settings.put(s, "visualization.sequential", "magma")
    core_settings.put(s, "visualization.spectrum.scheme", "peak")
    win = _window(control, settings=s, state={})
    try:
        assert win.advanced and win.doc.mode == "offline"
        assert win.view.seconds() == 20.0
        assert win.view.scheme.currentData() == "peak"
        assert win.view.maps.sequential == "magma"
    finally:
        dispose(qapp, win)
    remembered = {"view": {"span": 5, "spectrum": {"band": [4.0, 8.0]}},
                  "advanced": False}  # fmt: skip
    core_settings.put(s, "appearance.theme", "light")
    win = _window(control, settings=s, state=remembered)
    try:
        assert win.view.seconds() == 5.0 and win.view.band_range() == (4.0, 8.0)
        assert not win.advanced and not win.theme.dark
        assert win.view.scheme.currentData() == "peak"  # not remembered: default
    finally:
        dispose(qapp, win)


def test_closing_remembers_the_view_and_settings_replace_it(
    qapp: QApplication,
    daemon: tuple[str, subprocess.Popen[bytes]],
    own_config: Path,
) -> None:
    control, _ = daemon
    win = _window(control)
    try:
        win.view.span.setCurrentIndex(win.view.span.findData(30.0))
        win.toggle_theme()  # the quick switch is a setting
        saved = json.loads((own_config / "settings.json").read_text())
        assert saved["appearance"]["theme"] == "light"
        win.close()
        state = json.loads((own_config / "state.json").read_text())
        assert state["view"]["span"] == 30 and "theme" not in state
        assert isinstance(state["geometry"], str)
    finally:
        dispose(qapp, win)
    win = _window(control)
    try:
        assert win.view.seconds() == 30.0 and not win.theme.dark
        new = core_settings.defaults()
        core_settings.put(new, "visualization.span", 2)
        core_settings.put(new, "appearance.theme", "dark")
        win.accept_settings(new)  # a changed default wins over what was remembered
        assert win.view.seconds() == 2.0 and win.theme.dark
        assert "span" not in win.state["view"]
        saved = json.loads((own_config / "settings.json").read_text())
        assert saved["visualization"]["span"] == 2
        win.view.span.setCurrentIndex(win.view.span.findData(20.0))
        win.forget_view()
        assert win.state == {} and not (own_config / "state.json").exists()
        assert win.view.seconds() == 2.0  # the setting's default again
    finally:
        dispose(qapp, win)


def test_the_last_pipeline_is_reopened_and_dialogs_start_there(
    qapp: QApplication,
    daemon: tuple[str, subprocess.Popen[bytes]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtWidgets import QFileDialog

    control, _ = daemon
    pipeline = {"spec_version": "1.0.0", "nodes": [
        {"id": "input", "node": "meegxer.core.synthetic", "params": {}},
        {"id": "notch", "node": "meegxer.nodes.notch", "params": {}},
    ]}  # fmt: skip
    path = tmp_path / "mine" / "p.json"
    path.parent.mkdir()
    path.write_text(json.dumps(pipeline))
    win = _window(control, state={"last_pipeline": str(path),
                                  "last_dir": str(path.parent)})  # fmt: skip
    try:
        assert [s.node for s in win.doc.strips][-1] == "meegxer.nodes.notch"
        assert "Reopened" in win.logbox.toPlainText()
        starts: list[str] = []

        def pick(_w: object, _t: str, start: str, *_: object) -> tuple[str, str]:
            starts.append(start)
            return "", ""

        monkeypatch.setattr(QFileDialog, "getOpenFileName", pick)
        win.open_pipeline()
        assert starts == [str(path.parent)]
    finally:
        dispose(qapp, win)


def test_closing_while_running_asks_first(
    qapp: QApplication,
    daemon: tuple[str, subprocess.Popen[bytes]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    control, _ = daemon
    win = _window(control)
    try:
        win.settings["general"]["confirm_quit_running"] = True
        win.running = True
        monkeypatch.setattr(win, "stop", lambda: setattr(win, "running", False))
        monkeypatch.setattr(win, "_confirm_close", lambda: "cancel")
        win.close()
        assert win.isVisible() or win.running  # cancelled: still open, still running
        monkeypatch.setattr(win, "_confirm_close", lambda: "stop")
        win.close()
        assert not win.running
    finally:
        dispose(qapp, win)


def test_closing_during_an_offline_run_asks_first(
    qapp: QApplication,
    daemon: tuple[str, subprocess.Popen[bytes]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Beta B6: closing during an all-subjects run asked nothing, and the run
    (with its QC summary) was lost."""
    control, _ = daemon
    win = _window(control)
    try:
        win.settings["general"]["confirm_quit_running"] = True
        win.offline_state = "running"
        calls: list[str] = []
        monkeypatch.setattr(win, "call", lambda name, **kw: calls.append(name))
        monkeypatch.setattr(win, "_confirm_close_offline", lambda: False)
        win.close()
        assert not getattr(win, "_closed", False)  # cancelled: still open
        assert "stop_offline" not in calls
        monkeypatch.setattr(win, "_confirm_close_offline", lambda: True)
        win.close()
        assert calls[0] == "stop_offline"
        win.offline_state = ""
    finally:
        dispose(qapp, win)


def test_no_other_pipeline_opens_during_a_run(
    qapp: QApplication,
    daemon: tuple[str, subprocess.Popen[bytes]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Beta B7: New from template during an all-subjects run was taken."""
    control, _ = daemon
    win = _window(control)
    try:
        win.offline_state = "running"
        asked: list[str] = []

        def keep_changes() -> bool:
            asked.append("x")
            return False

        monkeypatch.setattr(win, "_keep_changes", keep_changes)
        lines: list[str] = []
        monkeypatch.setattr(win, "log", lines.append)
        win.new_from_template()
        win.open_pipeline()
        win.open_recent("x.json")
        assert asked == []
        assert lines == ["Stop the run before starting a new pipeline.",
                         "Stop the run before opening another pipeline.",
                         "Stop the run before opening another pipeline."]  # fmt: skip
        win.offline_state, win._previewing = "running", True  # a preview gives way
        win.open_pipeline()
        assert asked == ["x"]
    finally:
        dispose(qapp, win)


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"spec_version": "9.0.0"}, "newer than this MeegXer reads"),
        ({"spec_version": None}, "'spec_version' is a required property"),
        ({"dup": True}, "duplicate node id 'hp'"),
        ({"cycle": True}, "which is not an earlier node"),
    ],
)
def test_a_pipeline_a_run_refuses_is_not_opened(
    qapp: QApplication,
    daemon: tuple[str, subprocess.Popen[bytes]],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    change: dict[str, Any],
    said: str,
) -> None:
    """Beta B10: the window opened files ``meegxer run`` refuses (a newer
    spec, no spec_version, two nodes with one id, a cycle) without a word."""
    from meegxer.core.manifest import SPEC_VERSION

    nodes: list[dict[str, Any]] = [
        {"id": "input", "node": "meegxer.core.synthetic"},
        {"id": "hp", "node": "meegxer.nodes.iir_filter", "input": "input"},
        {"id": "n", "node": "meegxer.nodes.notch", "input": "hp"},
    ]
    if change.pop("dup", False):
        nodes[2]["id"] = "hp"
    if change.pop("cycle", False):
        nodes[1]["input"] = "n"
    data: dict[str, Any] = {"spec_version": SPEC_VERSION, "nodes": nodes, **change}
    data = {k: v for k, v in data.items() if v is not None}
    file = tmp_path / "bad.json"
    file.write_text(json.dumps(data))
    control, _ = daemon
    win = _window(control)
    try:
        before = [s.id for s in win.doc.strips]
        lines: list[str] = []
        monkeypatch.setattr(win, "log", lines.append)
        win.open_file(str(file))
        assert [s.id for s in win.doc.strips] == before
        assert len(lines) == 1
        assert lines[0].startswith(f"Could not open {file}: ")
        assert said in lines[0]
    finally:
        dispose(qapp, win)


def test_live_notes_are_logged_without_error(
    qapp: QApplication,
    daemon: tuple[str, subprocess.Popen[bytes]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Beta B19: "Error: keys: disarmed by Esc". Notes (status ``notes``)
    are logged as they are, each once, past the five the status keeps."""
    from meegxer.gui.main_window import fresh

    assert fresh([], ["a"]) == ["a"]
    assert fresh(["a", "b"], ["a", "b", "c"]) == ["c"]
    assert fresh(["a", "b", "c", "d", "e"], ["b", "c", "d", "e", "f"]) == ["f"]
    assert fresh(["x", "x"], ["x", "x"]) == []
    control, _ = daemon
    win = _window(control)
    try:
        lines: list[str] = []
        monkeypatch.setattr(win, "log", lines.append)
        win.on_status({"running": False, "notes": ["keys: disarmed by Esc"]})
        win.on_status({"running": False, "notes": ["keys: disarmed by Esc"]})
        assert lines == ["keys: disarmed by Esc"]
    finally:
        dispose(qapp, win)


def test_a_second_start_while_live_says_it_runs(
    qapp: QApplication,
    daemon: tuple[str, subprocess.Popen[bytes]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Beta B20: a second Start while running live logged "Could not load
    the pipeline" (the daemon refused to load one during a run)."""
    control, _ = daemon
    win = _window(control)
    try:
        win.running = True
        lines: list[str] = []
        calls: list[str] = []
        monkeypatch.setattr(win, "log", lines.append)
        monkeypatch.setattr(win, "call", lambda method, **kw: calls.append(method))
        win.start()
        assert lines == ["The pipeline is already running."] and calls == []
    finally:
        win.running = False
        dispose(qapp, win)


def test_reviewer_ones_save_is_no_failed_run(
    qapp: QApplication,
    daemon: tuple[str, subprocess.Popen[bytes]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Beta B18: with two reviewers, reviewer 1's save was logged as
    "Offline run failed"; their review is saved and the next is another's."""
    control, _ = daemon
    win = _window(control)
    try:
        lines: list[str] = []
        monkeypatch.setattr(win, "log", lines.append)
        why = ("rev: needs a second reviewer: A reviewed as reviewer 1; run it "
               "again as another reviewer")  # fmt: skip
        win.offline_state = "running"
        win._offline_status({"state": "error",
                             "error": f"SecondReviewerError: {why}"})  # fmt: skip
        assert lines == [f"Review saved. {why}."]
        lines.clear()
        win.offline_state = "running"
        win._offline_status({"state": "error", "error": "ValueError: bad"})
        assert lines == ["Offline run failed: bad"]
    finally:
        win.offline_state = ""
        dispose(qapp, win)
