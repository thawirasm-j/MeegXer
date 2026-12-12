"""Beta B24: the window's wording, from the Windows beta's list."""

from PySide6.QtWidgets import QApplication

from meegxer.core.control import manifest_to_dict
from meegxer.core.registry import Registry
from meegxer.core.templates import TEMPLATES
from meegxer.gui.pipeline_doc import PipelineDoc
from meegxer.gui.template_dialog import TemplateDialog
from meegxer.gui.theme import load_theme


def test_a_live_template_is_not_told_to_set_a_bids_dataset(
    qapp: QApplication,
) -> None:
    dialog = TemplateDialog()
    dialog.templates.setCurrentRow(list(TEMPLATES).index("ssvep_bci"))
    assert "BIDS" not in dialog.note.text()  # it reads a stream
    assert "replaces the current one" in dialog.note.text()
    dialog.templates.setCurrentRow(list(TEMPLATES).index("rest"))
    assert "set the BIDS dataset on the Input strip" in dialog.note.text()


def test_a_fir_high_pass_shows_no_high_cut_off() -> None:
    registry = Registry.from_entry_points()
    doc = PipelineDoc([manifest_to_dict(registry.get(n).manifest)
                       for n in registry.names()])  # fmt: skip
    doc.set_source("meegxer.core.synthetic")
    for node in ("meegxer.nodes.fir_filter", "meegxer.nodes.fir_filter_zerophase"):
        strip = doc.insert(1, node)
        strip.params["kind"] = "highpass"
        assert "high" not in doc.primary_params(strip)
        strip.params["kind"] = "lowpass"
        assert "low" not in doc.primary_params(strip)


def test_the_review_tables_fit_their_headers(qapp: QApplication) -> None:
    from meegxer.gui.review_window import ReviewWindow

    request = {"node": "rev", "reason": "not reviewed", "labels": ["BAD"],
               "duration_s": 60.0, "reject": ["BAD"], "marks": [],
               "viewed": []}  # fmt: skip
    window = ReviewWindow(request, load_theme("dark"),
                          submit=lambda *a: None, cancel=lambda: None)  # fmt: skip
    font = window.table.horizontalHeader().font()
    font.setPointSizeF(font.pointSizeF() * 1.5)  # 150 % text
    window.table.horizontalHeader().setFont(font)
    window.show()
    qapp.processEvents()
    try:
        header = window.table.horizontalHeader()
        need = header.fontMetrics().horizontalAdvance("Duration (s)")
        assert header.sectionSize(1) > need  # was cut to ")uration (s"
    finally:
        window.answered = True
        window.close()
