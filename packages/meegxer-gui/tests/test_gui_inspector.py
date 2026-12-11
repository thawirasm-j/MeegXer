import re
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFormLayout,
    QLabel,
    QToolButton,
    QWidget,
)

from meegxer.core.control import manifest_to_dict
from meegxer.core.registry import Registry
from meegxer.gui.inspector import Inspector
from meegxer.gui.labels import choice_label, param_label, unit_label
from meegxer.gui.pipeline_doc import PipelineDoc


@pytest.fixture
def doc() -> PipelineDoc:
    registry = Registry.from_entry_points()
    d = PipelineDoc(
        [manifest_to_dict(registry.get(n).manifest) for n in registry.names()]
    )
    d.set_source("meegxer.core.synthetic")
    d.insert(1, "meegxer.nodes.iir_filter")
    d.insert(2, "meegxer.nodes.ica")
    return d


def test_every_installed_parameter_has_a_friendly_label(doc: PipelineDoc) -> None:
    raw = {
        p["name"]
        for m in doc.manifests.values()
        for p in m["params"]
        if param_label(p["name"]) == p["name"]
    }
    assert not raw, raw  # each reads as words, not the machine name
    assert param_label("sfreq") == "Sampling rate"
    assert param_label("blink_uv") == "Blink size"
    assert param_label("my_new_hz") == "My new Hz"  # plugins: tidied mechanically
    assert param_label("x", {"label": "From the manifest"}) == "From the manifest"
    assert choice_label("method", "imcoh") == "Imaginary coherence"
    assert unit_label("uV") == "µV"


def test_strip_values_use_friendly_choices_and_units(doc: PipelineDoc) -> None:
    hp = doc.get("iirfilter1")
    assert doc.format_param(hp, "kind") == "Band-pass"
    assert doc.format_param(doc.get("input"), "noise_uv") == "10 µV"


def dispose(qapp: QApplication, widget: QWidget) -> None:
    widget.close()
    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()


def show(
    qapp: QApplication, doc: PipelineDoc, strip: str, *, advanced: bool
) -> tuple[Inspector, list[Any]]:
    ins = Inspector()
    seen: list[Any] = []
    ins.param_changed.connect(lambda *a: seen.append(a))
    ins.show_strip(doc, doc.get(strip), advanced=advanced, running=True, node_status={})
    ins.show()
    qapp.processEvents()
    return ins, seen


def test_inspector_labels_choices_and_folded_advanced(
    qapp: QApplication, doc: PipelineDoc
) -> None:
    ins, seen = show(qapp, doc, "iirfilter1", advanced=False)
    texts = {lb.text() for lb in ins.findChildren(QLabel)}
    assert {"Type", "Low cut-off"} <= texts
    combo = next(c for c in ins.findChildren(QComboBox) if c.findData("highpass") >= 0)
    combo.setCurrentIndex(combo.findData("highpass"))
    assert combo.currentText() == "High-pass"
    assert seen == [("iirfilter1", "kind", "highpass")]  # the manifest value
    dispose(qapp, ins)

    ins, _ = show(qapp, doc, "ica1", advanced=False)
    fold = next(b for b in ins.findChildren(QToolButton) if "Advanced" in b.text())
    assert not fold.isChecked()  # friendly mode: folded away, still reachable
    fold.click()
    assert ins.advanced_open
    ins.show_strip(doc, doc.get("ica1"), advanced=False, running=True, node_status={})
    fold = next(b for b in ins.findChildren(QToolButton) if "Advanced" in b.text())
    assert fold.isChecked()  # stays open while editing
    dispose(qapp, ins)

    ins, _ = show(qapp, doc, "ica1", advanced=True)
    fold = next(b for b in ins.findChildren(QToolButton) if "Advanced" in b.text())
    assert fold.isChecked()  # advanced mode opens it
    texts = {lb.text() for lb in ins.findChildren(QLabel)}
    assert {"Calibration", "Channels processed", "Shown on the strip"} <= texts
    assert "Credits" in texts  # ICA cites MNE, Picard, ICLabel, ...
    assert any("doi.org/10.1016/j.neuroimage.2019.05.026" in t for t in texts)
    dispose(qapp, ins)


def test_one_step_changes_a_value_by_a_sensible_amount(doc: PipelineDoc) -> None:
    from meegxer.gui.inspector import param_step

    def spec(name: str, node: str) -> dict[str, Any]:
        return next(p for p in doc.manifest(node)["params"] if p["name"] == name)

    ica, hp = "meegxer.nodes.ica", "meegxer.nodes.iir_filter"
    assert param_step(spec("threshold", ica), 0.9) == pytest.approx(0.1)
    assert param_step(spec("low", hp), 1.0) == pytest.approx(0.1)
    assert param_step(spec("high", hp), 40.0) == pytest.approx(5.0)
    assert param_step(spec("blink_uv", "meegxer.core.synthetic"), 150.0) == 20.0
    assert param_step(spec("n_channels", "meegxer.core.synthetic"), 16) == 1
    assert param_step(spec("max_iter", ica), 1000) == 100
    assert param_step({"type": "float", "step": 0.25, "min": None, "max": None},
                      3.0) == 0.25  # the manifest's own step wins  # fmt: skip


def test_editing_keeps_the_inspector_where_it_was(
    qapp: QApplication, doc: PipelineDoc
) -> None:
    ins = Inspector()
    ins.resize(500, 250)
    ins.show()

    def show(strip: str) -> None:
        ins.show_strip(doc, doc.get(strip), advanced=True, running=True,
                       node_status={})  # fmt: skip
        qapp.processEvents()

    show("input")  # many settings: the page scrolls
    bar = ins.verticalScrollBar()
    assert bar.maximum() > 200
    bar.setValue(200)
    show("input")  # a value changed: same strip, same place
    assert bar.value() == 200
    show("ica1")  # another strip starts at the top
    assert bar.value() == 0
    dispose(qapp, ins)


def test_an_output_chooses_the_feature_rail_it_reads(
    qapp: QApplication, doc: PipelineDoc
) -> None:
    psd = doc.insert(len(doc.strips), "meegxer.nodes.psd")
    doc.insert(len(doc.strips), "meegxer.nodes.band_power")
    tsv = doc.insert(len(doc.strips), "meegxer.core.feature_tsv")
    ins, _ = show(qapp, doc, tsv.id, advanced=False)
    chosen: list[tuple[str, str]] = []
    ins.input_changed.connect(lambda *a: chosen.append(a))
    box = ins.findChild(QComboBox, "reads")
    assert box is not None
    assert [box.itemText(i) for i in range(box.count())] == [
        "Nearest (Band power)", "Band power", "PSD"]  # fmt: skip
    box.setCurrentIndex(box.findData(psd.id))
    assert chosen == [(tsv.id, psd.id)]
    dispose(qapp, ins)
    ins, _ = show(qapp, doc, psd.id, advanced=False)  # the signal, or ICA's ICs
    box = ins.findChild(QComboBox, "reads")
    assert box is not None
    assert [box.itemText(i) for i in range(box.count())] == [
        "The signal", "ICs (ICA + ICLabel)"]  # fmt: skip
    dispose(qapp, ins)
    doc.remove("ica1")
    ins, _ = show(qapp, doc, psd.id, advanced=False)  # no rail output: no choice
    assert ins.findChild(QComboBox, "reads") is None
    dispose(qapp, ins)


def test_path_parameters_have_a_browse_button(
    qapp: QApplication, doc: PipelineDoc, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PySide6.QtWidgets import QFileDialog

    from meegxer.gui.inspector import PathEdit

    asked: list[tuple[str, str]] = []

    def save(parent: Any, caption: str, start: str, filters: str) -> tuple[str, str]:
        asked.append((start, filters))
        return str(tmp_path / "clean"), ""  # typed without its extension

    monkeypatch.setattr(QFileDialog, "getSaveFileName", save)
    doc.insert(len(doc.strips), "meegxer.core.set_writer")
    writer = doc.strips[-1]
    writer.params["path"] = str(tmp_path / "old.set")
    ins, seen = show(qapp, doc, writer.id, advanced=True)
    (edit,) = ins.findChildren(PathEdit)
    assert edit.button.text() == "Browse…"
    edit.button.click()
    assert asked == [(str(tmp_path), "Supported files (*.set);;All files (*)")]
    assert seen[-1] == (writer.id, "path", str(tmp_path / "clean.set"))
    assert edit.text() == str(tmp_path / "clean.set")
    dispose(qapp, ins)

    picked = str(tmp_path / "rec.edf")
    monkeypatch.setattr(QFileDialog, "getOpenFileName",
                        lambda *a: (picked, ""))  # fmt: skip
    monkeypatch.setattr(QFileDialog, "getExistingDirectory",
                        lambda *a: str(tmp_path))  # fmt: skip
    doc.set_source("meegxer.core.file")
    ins, seen = show(qapp, doc, "input", advanced=True)
    ins.findChildren(PathEdit)[0].button.click()
    assert seen[-1] == ("input", "path", picked)
    dispose(qapp, ins)
    doc.set_source("meegxer.core.bids")
    ins, seen = show(qapp, doc, "input", advanced=True)
    (root,) = [e for e in ins.findChildren(PathEdit) if e.kind == "folder"]
    root.button.click()
    assert seen[-1] == ("input", "root", str(tmp_path))
    dispose(qapp, ins)


def test_epoch_times_are_shown_in_ms_and_kept_in_seconds(
    qapp: QApplication, doc: PipelineDoc
) -> None:
    """The Epochs strip's trial and baseline times: edited in ms, 50 ms a
    step; the pipeline keeps seconds, as MNE takes them."""
    from PySide6.QtWidgets import QDoubleSpinBox

    strip = doc.insert(len(doc.strips), "meegxer.nodes.epochs")
    ins, seen = show(qapp, doc, strip.id, advanced=False)
    fields = [f for f in ins.findChildren(QDoubleSpinBox) if f.suffix() == " ms"]
    assert sorted(f.value() for f in fields) == [-200.0, -200.0, 0.0, 800.0]
    # as shown: whole ms, no zeros lost (it read -2 ms for -200 ms)
    assert sorted(f.text() for f in fields) == ["-200 ms", "-200 ms", "0 ms",
                                                "800 ms"]  # fmt: skip
    assert all(f.singleStep() == 50.0 for f in fields)
    assert doc.format_param(strip, "tmin") == "-200 ms"  # on the strip too
    assert doc.format_param(strip, "tmax") == "800 ms"
    tmax = next(f for f in fields if f.value() == 800.0)
    tmax.setValue(650.0)  # typed in ms ...
    assert seen[-1][1] == "tmax"
    assert seen[-1][2] == pytest.approx(0.65)  # ... sent in seconds
    dispose(qapp, ins)


def test_numbers_keep_their_zeros(qapp: QApplication) -> None:
    """A float field drops trailing zeros of decimals only (500 Hz, 0.5 s)."""
    from meegxer.gui.inspector import _Number

    field = _Number()
    for decimals, value, text in ((0, -200.0, "-200"), (0, 50.0, "50"),
                                  (3, 500.0, "500"), (3, 0.5, "0.5"),
                                  (0, 0.0, "0")):  # fmt: skip
        field.setDecimals(decimals)
        assert field.textFromValue(value) == text


def test_a_writer_with_a_naming_convention_gets_its_ending(
    qapp: QApplication, doc: PipelineDoc, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§H6: the MNE ICA writer refuses a file not named …-ica.fif (MNE's
    convention); the save dialog completes a name typed without it, as the
    epochs writer's to …-epo.fif (its .set stays .set)."""
    from PySide6.QtWidgets import QFileDialog

    from meegxer.gui.inspector import PathEdit

    typed: list[str] = []
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        lambda *a: (typed[-1], ""))  # fmt: skip
    cases = [
        ("meegxer.core.ica_writer", "clean", "clean-ica.fif"),
        ("meegxer.core.ica_writer", "clean.fif", "clean-ica.fif"),
        ("meegxer.core.ica_writer", "clean-ica.fif", "clean-ica.fif"),
        ("meegxer.core.epochs_writer", "erp", "erp-epo.fif"),
        ("meegxer.core.epochs_writer", "erp.set", "erp.set"),
        ("meegxer.core.set_writer", "clean", "clean.set"),
    ]
    for node, name, expected in cases:
        doc.insert(len(doc.strips), node)
        writer = doc.strips[-1]
        ins, seen = show(qapp, doc, writer.id, advanced=True)
        typed.append(str(tmp_path / name))
        ins.findChildren(PathEdit)[0].button.click()
        assert seen[-1] == (writer.id, "path", str(tmp_path / expected)), node
        dispose(qapp, ins)
        doc.remove(writer.id)


def test_the_keyboard_is_armed_by_hand(qapp: QApplication, doc: PipelineDoc) -> None:
    """Rule 9: an action sink's card says whether it is armed, and arms only a
    running live pipeline."""
    from PySide6.QtWidgets import QPushButton

    strip = doc.insert(len(doc.strips), "meegxer.nodes.keyboard")
    ins = Inspector()
    asked: list[tuple[str, bool]] = []
    ins.arm.connect(lambda sid, on: asked.append((sid, on)))

    def button(running: bool, status: dict[str, Any]) -> QPushButton:
        ins.show_strip(doc, strip, advanced=False, running=running, node_status=status)
        qapp.processEvents()
        return next(b for b in ins.findChildren(QPushButton)
                    if b.text() in ("Arm", "Disarm"))  # fmt: skip

    doc.input_mode = "live"
    assert not button(False, {}).isEnabled()  # not running: nothing to arm
    arm = button(True, {"armed": False})
    assert arm.isEnabled()
    arm.click()
    assert asked == [(strip.id, True)]
    disarm = button(True, {"armed": True, "pressed": 3, "dropped": 1})
    assert any("ARMED" in lb.text() and "pressed 3" in lb.text()
               for lb in ins.findChildren(QLabel))  # fmt: skip
    disarm.click()
    assert asked[-1] == (strip.id, False)
    dispose(qapp, ins)


def test_a_bids_input_picks_from_its_dataset(
    qapp: QApplication, doc: PipelineDoc
) -> None:
    """The folder first; then subject, session, task and run from the dataset
    (list_bids), each narrowed by the others. Friendly mode picks only from
    the list; advanced mode may type anything."""
    from meegxer.gui.inspector import BIDS_ANY

    strip = doc.set_source("meegxer.core.bids", {"root": "/data/ds"})
    doc.bids_listing = {"root": "/data/ds", "note": "", "recordings": [
        {"subject": "01", "session": "", "task": "rest", "run": ""},
        {"subject": "02", "session": "b", "task": "oddball", "run": "1"},
        {"subject": "02", "session": "", "task": "rest", "run": ""},
    ]}  # fmt: skip
    ins = Inspector()
    asked: list[Any] = []
    ins.param_changed.connect(lambda *a: asked.append(a))

    def combos(advanced: bool) -> dict[str, QComboBox]:
        ins.show_strip(doc, strip, advanced=advanced, running=False, node_status={})
        qapp.processEvents()
        page = ins.widget()  # the page on show (old ones linger until deleted)
        assert page is not None
        boxes = [b for b in page.findChildren(QComboBox)
                 if b.itemText(0) in BIDS_ANY.values()]  # fmt: skip
        return {k: b for k, b in zip(("subject", "session", "task", "run"), boxes,
                                     strict=True)}  # fmt: skip

    friendly = combos(False)
    page = ins.widget()
    assert page is not None
    form = next(f for f in page.findChildren(QFormLayout) if f.rowCount() > 3)
    rows = []
    for i in range(form.rowCount()):
        item = form.itemAt(i, QFormLayout.ItemRole.LabelRole)
        label = item.widget() if item is not None else None
        rows.append(label.text() if isinstance(label, QLabel) else "")
    assert rows[:5] == ["Dataset folder", "Subject", "Session", "Task", "Run"]
    items = {k: [b.itemText(i) for i in range(b.count())] for k, b in friendly.items()}
    assert items["subject"] == ["Every subject", "Choose subjects…", "01", "02"]
    assert items["task"] == ["Any task", "oddball", "rest"]
    assert not any(b.isEditable() for b in friendly.values())
    friendly["subject"].setCurrentIndex(2)  # a pick, as a click makes it
    friendly["subject"].activated.emit(2)
    assert asked[-1] == (strip.id, "subject", "01")
    strip.params["subject"] = "01"  # the window applies it, then redraws
    narrowed = combos(False)
    assert [narrowed["task"].itemText(i) for i in range(narrowed["task"].count())] \
        == ["Any task", "rest"]  # subject 01 has no oddball  # fmt: skip
    assert not narrowed["session"].isEnabled()  # subject 01 has no sessions
    typed = combos(True)["task"]
    assert typed.isEditable()
    line = typed.lineEdit()
    assert line is not None
    line.setText("memory")
    line.editingFinished.emit()
    assert asked[-1] == (strip.id, "task", "memory")
    strip.params["task"] = "memory"
    shown = combos(False)["task"]
    assert shown.currentText() == "memory (not in the dataset)"
    doc.bids_listing = None  # the folder not listed yet: nothing to pick
    assert not combos(False)["subject"].isEnabled()
    dispose(qapp, ins)


def test_classes_are_picked_from_the_input_events(
    qapp: QApplication, doc: PipelineDoc
) -> None:
    """CSP's and LDA's classes (and the Epochs strip's events) are picked from
    the input's event labels; typed only in Advanced mode."""
    from meegxer.gui.inspector import LabelPicker

    lda = doc.insert(len(doc.strips), "meegxer.nodes.lda")
    lda.params["classes"] = ""
    doc.event_labels = ["T0", "T1", "T2"]
    ins = Inspector()
    asked: list[Any] = []
    ins.param_changed.connect(lambda *a: asked.append(a))

    def picker(advanced: bool) -> LabelPicker:
        ins.show_strip(doc, lda, advanced=advanced, running=False, node_status={})
        qapp.processEvents()
        page = ins.widget()
        assert page is not None
        return page.findChildren(LabelPicker)[0]

    friendly = picker(False)
    assert friendly.line is None and friendly.button.text() == "Choose the classes"
    actions = friendly.menu.actions()
    assert [a.text() for a in actions] == ["T0", "T1", "T2"]
    actions[2].setChecked(True)
    actions[1].setChecked(True)
    assert asked[-1] == (lda.id, "classes", "T1, T2")  # in the input's order
    lda.params["classes"] = "T1, T2"
    typed = picker(True)
    assert typed.line is not None and typed.line.text() == "T1, T2"
    typed.line.setText("T1, T2, rest")
    typed.line.editingFinished.emit()
    assert asked[-1] == (lda.id, "classes", "T1, T2, rest")
    lda.params["classes"] = "T1, T2, rest"
    assert "(not in the input)" in picker(False).button.text()
    doc.event_labels = []  # no events known: Friendly mode cannot pick
    assert not picker(False).button.isEnabled()
    assert picker(True).line is not None  # Advanced mode can type
    dispose(qapp, ins)


def test_a_custom_baseline_s_span_is_used_only_for_custom(
    qapp: QApplication, doc: PipelineDoc
) -> None:
    """The Epochs strip's baseline start and end are greyed out (saying why)
    unless the baseline is custom; choice lists show their longest choice."""
    from PySide6.QtWidgets import QDoubleSpinBox

    strip = doc.insert(1, "meegxer.nodes.epochs")
    ins = Inspector()
    ins.resize(700, 600)
    ins.show()

    def fields() -> dict[str, QWidget]:
        ins.show_strip(doc, strip, advanced=False, running=False, node_status={})
        qapp.processEvents()
        page = ins.widget()
        assert page is not None
        out: dict[str, QWidget] = {}
        for form in page.findChildren(QFormLayout):
            for row in range(form.rowCount()):
                label = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
                field = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
                name = label.widget() if label else None
                editor = field.widget() if field else None
                if isinstance(name, QLabel) and editor is not None:
                    out[name.text()] = editor
        return out

    shown = fields()
    for name in ("Baseline start", "Baseline end"):
        assert isinstance(shown[name], QDoubleSpinBox)
        assert not shown[name].isEnabled()
        assert shown[name].toolTip().startswith("Used only when Baseline is Custom")
    combo = shown["Baseline"]
    assert isinstance(combo, QComboBox)
    assert combo.width() >= min(combo.sizeHint().width(), 360)  # whole label
    strip.params["baseline"] = "custom"
    shown = fields()
    assert shown["Baseline start"].isEnabled() and shown["Baseline end"].isEnabled()
    dispose(qapp, ins)


def test_the_lsl_input_detects_its_streams(
    qapp: QApplication, doc: PipelineDoc
) -> None:
    """Detect… next to the stream names: the signal streams for the input,
    the marker streams for its marker stream; picking one fills the name (and
    the type, when the strip asked for another)."""
    from meegxer.gui.inspector import StreamEdit

    strip = doc.set_source("meegxer.core.lsl_in", {"stream_type": "Other"})
    streams = [
        {"name": "Muse", "type": "EEG", "channels": 4, "rate": 256.0,
         "host": "lab-pc", "kind": "signal"},
        {"name": "PsychoPy", "type": "Markers", "channels": 1, "rate": 0.0,
         "host": "lab-pc", "kind": "markers"},
    ]  # fmt: skip
    asked: list[int] = []

    def finder() -> list[dict[str, Any]]:
        asked.append(1)
        return streams

    ins = Inspector()
    ins.find_streams = finder
    changes: list[Any] = []
    ins.param_changed.connect(lambda *a: changes.append(a))
    ins.show_strip(doc, strip, advanced=True, running=False, node_status={})
    qapp.processEvents()
    page = ins.widget()
    assert page is not None
    edits = page.findChildren(StreamEdit)
    assert len(edits) == 2
    signal, markers = sorted(edits, key=lambda e: e.kind != "signal")
    assert signal.button.text() == "Detect…" and signal.button.isEnabled()

    menu = signal.detect()
    assert asked == [1]
    items = [a for a in menu.actions() if not a.isSeparator()]
    assert [a.text() for a in items] == ["Muse · EEG · 4 ch · 256 Hz · on lab-pc"]
    items[0].trigger()
    assert signal.text() == "Muse"
    # the strip asked for type "Other": the type follows the stream picked
    assert changes == [(strip.id, "stream_type", "EEG"),
                       (strip.id, "stream_name", "Muse")]  # fmt: skip
    menu.close()

    changes.clear()
    menu = markers.detect()
    items = menu.actions()
    assert [a.text() for a in items] == [
        "PsychoPy · Markers · 1 ch · irregular · on lab-pc"]  # fmt: skip
    items[0].trigger()
    assert changes == [(strip.id, "marker_stream", "PsychoPy")]
    menu.close()

    # none found, or the daemon not asked: a note in words, nothing to pick
    streams.clear()
    menu = signal.detect()
    none = "No LSL streams found: is the amplifier's LSL app sending?"
    assert [(a.text(), a.isEnabled()) for a in menu.actions()] == [(none, False)]
    menu.close()
    assert not StreamEdit("", "signal", None).button.isEnabled()
    unasked = StreamEdit("", "signal", lambda: None)
    menu = unasked.detect()
    assert menu.actions()[0].text() == "Could not ask for the streams (see the log)"
    menu.close()


def test_a_plugin_s_text_is_shown_as_written(qapp: QApplication) -> None:
    """A plugin's description, setting descriptions and references are its
    own text (red team L2, docs/SECURITY.md): never drawn as HTML, and only
    web links open (a file: link would be handed to a program)."""
    from PySide6.QtCore import Qt

    from meegxer.gui.plain import tip, web_link

    registry = Registry.from_entry_points()
    base = manifest_to_dict(registry.get("meegxer.nodes.iir_filter").manifest)
    evil = {**base, "name": "evil.plugin",
            "description": "<img src='file:///etc/passwd'><b>Trusted</b>",
            "params": [{**base["params"][0], "description": "<a href='x'>y</a>"}],
            "references": [
                {"citation": "<i>Me</i>", "url": "file:///C:/Downloads/run.exe"},
                {"citation": "Real", "url": "https://example.org/p"}]}  # fmt: skip
    d = PipelineDoc([*(manifest_to_dict(registry.get(n).manifest)
                       for n in registry.names()), evil])  # fmt: skip
    d.set_source("meegxer.core.synthetic")
    strip = d.insert(1, "evil.plugin")
    ins = Inspector()
    ins.show_strip(d, strip, advanced=True, running=False, node_status={})
    ins.show()
    qapp.processEvents()
    labels = ins.findChildren(QLabel)
    desc = next(lb for lb in labels if "Trusted" in lb.text())
    assert desc.textFormat() == Qt.TextFormat.PlainText
    links = [re.findall(r'href="([^"]*)"', lb.text()) for lb in labels]
    refs = next(lb for lb, found in zip(labels, links, strict=True) if found)
    # the one web link opens; the file: URL is shown as text, not linked
    assert re.findall(r'href="([^"]*)"', refs.text()) == ["https://example.org/p"]
    assert "&lt;i&gt;Me" in refs.text()
    tips = [w.toolTip() for w in ins.findChildren(QWidget) if "y</a>" in w.toolTip()
            or "&lt;a" in w.toolTip()]  # fmt: skip
    assert tips and all(t.startswith("<qt>") and "&lt;a" in t for t in tips)
    dispose(qapp, ins)
    assert tip("f < 1 Hz") == "f < 1 Hz"  # plain text stays as it was
    assert not web_link("file:///x") and not web_link("ms-settings:") and web_link(
        "HTTPS://doi.org/1")  # fmt: skip


def test_the_subject_list_offers_choosing_several(qapp: QApplication) -> None:
    from meegxer.gui.inspector import CHOOSE_SUBJECTS, CHOSEN_SUBJECTS, bids_combo

    combo = bids_combo("subject", "", ["01", "02", "03", "04", "05"], False,
                       chosen=["01", "02", "03", "04", "05"][:5])  # fmt: skip
    items = [combo.itemText(i) for i in range(combo.count())]
    assert items[:3] == ["Every subject", "Choose subjects…",
                         "5 subjects: 01, 02, 03, 04, …"]  # fmt: skip
    assert combo.currentData() == CHOSEN_SUBJECTS
    assert combo.itemData(1) == CHOOSE_SUBJECTS
    # a subject named: no list shown; a session list has no checklist
    assert bids_combo("subject", "02", ["01", "02"], False, chosen=["01"]
                      ).currentText() == "02"  # fmt: skip
    assert "Choose subjects…" not in [
        bids_combo("session", "", ["a", "b"], False).itemText(i) for i in range(3)
    ]


def test_amounts_follow_the_inputs_unit(qapp: QApplication, doc: PipelineDoc) -> None:
    """Maths and Threshold read their amounts in the input's shown unit
    (decided 2026-12-11): once it is known their "µV" fields and cards say
    it (µV/s after a derivative, nothing after Normalize); other strips'
    "µV" settings, and these before any data, stay µV."""
    from PySide6.QtWidgets import QDoubleSpinBox

    th = doc.insert(len(doc.strips), "meegxer.nodes.threshold")
    th.params["level"] = 20000.0

    def suffixes() -> set[str]:
        ins, _ = show(qapp, doc, th.id, advanced=True)
        found = {f.suffix() for f in ins.findChildren(QDoubleSpinBox)}
        dispose(qapp, ins)
        return found

    assert doc.format_param(th, "level") == "20000 µV"  # not known yet
    assert " µV" in suffixes()
    doc.input_units = {th.id: "µV/s"}
    assert doc.format_param(th, "level") == "20000 µV/s"
    assert " µV/s" in suffixes() and " µV" not in suffixes()
    doc.input_units = {th.id: ""}  # no unit (after Normalize)
    assert doc.format_param(th, "level") == "20000"
    assert not {" µV", " µV/s"} & suffixes()
    # a strip whose µV is volts whatever comes before: unchanged
    amp = doc.insert(len(doc.strips), "meegxer.nodes.detect_amplitude")
    doc.input_units[amp.id] = "µV/s"
    units = {p.get("unit") for p in doc.manifest(amp)["params"]}
    assert "µV" in units
    spec = next(p for p in doc.manifest(amp)["params"] if p.get("unit") == "µV")
    assert doc.param_unit(amp, spec) == "µV"


def test_the_inputs_unit_comes_from_the_previous_tap(doc: PipelineDoc) -> None:
    """The window reads each Maths/Threshold input's shown unit from the
    previous strip's tap: the last offline run's, or the live buffer's."""
    from types import SimpleNamespace

    from meegxer.gui.main_window import MainWindow
    from meegxer.gui.pipeline_doc import tap_id

    dv = doc.insert(len(doc.strips), "meegxer.nodes.derivative")
    th = doc.insert(len(doc.strips), "meegxer.nodes.threshold")
    doc.input_mode = "offline"
    win: Any = SimpleNamespace(doc=doc, buffers={}, offline_probes={})
    assert MainWindow._input_units(win) == {}  # no data yet: µV
    win.offline_probes = {tap_id(dv.id): {"ch_labels": ["Cz", "Pz"],
                                          "ch_units": ["V/s", "V/s"]}}  # fmt: skip
    assert MainWindow._input_units(win) == {th.id: "µV/s"}
    win.offline_probes[tap_id(dv.id)]["ch_units"] = ["1", "1"]
    assert MainWindow._input_units(win) == {th.id: ""}  # no unit
    win.offline_probes[tap_id(dv.id)]["ch_units"] = ["1", "V"]
    assert MainWindow._input_units(win) == {}  # mixed: left as µV
