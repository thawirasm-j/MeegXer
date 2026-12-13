"""Beta B16: at 150 % text size the Review window's channel names piled up and
the ERP key covered the traces. Names never cover each other, and the key
sits beside the traces, in columns when it is long."""

from itertools import pairwise

import numpy as np
from PySide6.QtWidgets import QApplication

from meegxer.gui.colors import ChannelStyle
from meegxer.gui.erp_view import Erp, ErpView
from meegxer.gui.theme import load_theme


def test_the_review_window_s_channel_names_never_overlap(qapp: QApplication) -> None:
    from meegxer.gui.review_window import ReviewWindow

    request = {"node": "rev", "reason": "not reviewed", "labels": ["BAD"],
               "duration_s": 60.0, "reject": ["BAD"], "marks": [],
               "viewed": []}  # fmt: skip
    window = ReviewWindow(request, load_theme("dark"),
                          submit=lambda *a: None, cancel=lambda: None)  # fmt: skip
    window.resize(1000, 600)
    window.show()
    qapp.processEvents()
    try:
        for n in (4, 64):
            window.plot.setYRange(-1, n, padding=0)
            style = ChannelStyle((200, 200, 200))
            window.rows_drawn([(f"Ch{i}", float(n - 1 - i), style) for i in range(n)])
            qapp.processEvents()
            shown = [t for t in window._channel_tags if t.isVisible()]
            assert shown and shown[0].label == "Ch0"
            if n == 4:  # room for each
                assert [t.label for t in shown] == ["Ch0", "Ch1", "Ch2", "Ch3"]
            boxes = sorted(
                (t.sceneBoundingRect() for t in shown), key=lambda r: r.top()
            )
            assert all(a.bottom() <= b.top() + 2 for a, b in pairwise(boxes))
    finally:
        window.answered = True  # closes without asking to stop a run
        window.close()


def erp(n_channels: int) -> Erp:
    times = np.linspace(-0.2, 0.8, 101)
    channels = tuple(f"E{i}" for i in range(n_channels))
    values = np.stack([[np.sin(2 * np.pi * 3 * times + c) * 5e-6
                        for c in range(n_channels)] for _ in range(2)])  # fmt: skip
    return Erp(("target/left_hand", "standard"), (40, 120), channels, times, values)


def test_the_erp_key_is_beside_the_traces(qapp: QApplication) -> None:
    view = ErpView(load_theme("dark"))
    view.resize(1000, 320)
    view.show()
    try:
        view.refresh(erp(32), "ep1", False)
        qapp.processEvents()
        box = view.plot.getViewBox().sceneBoundingRect()
        key = view.key.sceneBoundingRect()
        assert len(view.key.items) == 2
        assert key.left() >= box.right() - 1  # not over the traces
        view.condition.setCurrentIndex(1)  # one condition: a butterfly of 32
        view.channels._set(set())
        view._picked()
        qapp.processEvents()
        box = view.plot.getViewBox().sceneBoundingRect()
        key = view.key.sceneBoundingRect()
        assert len(view.key.items) == 32
        assert key.left() >= box.right() - 1
        assert key.height() <= view.plot.height()  # in columns, not cut off
        assert box.width() > view.width() / 2  # the traces keep the room
    finally:
        view.close()


def test_the_erp_key_is_at_the_window_s_text_size(qapp: QApplication) -> None:
    """At 150 % the key read 8-9 pt beside 15 pt text (B16 on Windows): its
    size was read before the stylesheet applied."""
    from PySide6.QtWidgets import QLabel

    from meegxer.gui.theme import stylesheet

    theme = load_theme("dark")
    qapp.setStyleSheet(stylesheet(theme, 1.5))
    view = ErpView(theme)
    view.resize(1000, 320)
    view.show()
    try:
        view.refresh(erp(2), "ep1", False)
        qapp.processEvents()
        text = QLabel("text")
        text.ensurePolished()
        size = text.font().pointSizeF()
        assert size > 12  # the stylesheet's, not the default
        label = view.key.items[0][1]
        assert label.opts["size"] == f"{size:g}pt"
    finally:
        view.close()
        qapp.setStyleSheet("")
        qapp.processEvents()
