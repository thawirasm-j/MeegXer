"""A channel's unit in the views (SignalInfo.ch_units): volts in µV, V^2 in
µV², any other unit as it is; an axis over several units says so."""

import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication

from meegxer.gui.erp_view import Erp, ErpView
from meegxer.gui.signal_view import Window, display_unit
from meegxer.gui.theme import load_theme


def test_display_unit_scales_volts_only() -> None:
    assert display_unit("V") == (1e6, "µV")
    assert display_unit("V^2") == (1e12, "µV²")
    assert display_unit("V/s") == (1e6, "µV/s")  # a derivative
    assert display_unit("V*s") == (1e6, "µV·s")  # an integral
    assert display_unit("1") == (1.0, "no unit")  # z-score, min-max
    assert display_unit("dB") == (1.0, "dB")


def window(units: tuple[str, ...]) -> Window:
    mins = np.array([[1e-6, 2e-6], [3.0, 5.0], [1e-6, 1e-6]])
    return Window("p", ("Fz", "EOGabs", "Cz"), np.array([0.0, 0.1]), mins,
                  mins.copy(), np.zeros(2, bool), 10.0, units=units)  # fmt: skip


def test_the_window_draws_each_channel_in_its_unit() -> None:
    plain = window(())
    assert plain.factors() == pytest.approx([1e6, 1e6, 1e6])
    assert plain.axis_unit([0, 1, 2]) == "µV"
    mixed = window(("V", "dB", "V"))
    assert mixed.factors() == pytest.approx([1e6, 1.0, 1e6])
    assert mixed.mid()[1] == pytest.approx([3.0, 5.0])  # as it is
    assert mixed.mid()[0] == pytest.approx([1.0, 2.0])  # µV
    assert mixed.axis_unit([0, 2]) == "µV"
    assert mixed.axis_unit([1]) == "dB"
    assert mixed.axis_unit([0, 1]) == "mixed units"


def test_components_are_in_arbitrary_units_not_microvolts() -> None:
    """Beta B17: the ICs view's axis said µV; a component's scale is
    arbitrary (MNE plots ICA sources in AU). The drawing is as before."""
    mins = np.array([[1e-6, 2e-6], [3e-6, 5e-6]])
    ics = Window("p", ("IC01", "IC02"), np.array([0.0, 0.1]), mins, mins.copy(),
                 np.zeros(2, bool), 10.0)  # fmt: skip
    assert ics.axis_unit([0, 1]) == "a.u."
    assert ics.factors() == pytest.approx([1e6, 1e6])
    classed = Window("p", ("Eye", "Brain"), np.array([0.0, 0.1]), mins,
                     mins.copy(), np.zeros(2, bool), 10.0,
                     classes=("eye", "brain"))  # fmt: skip
    assert classed.axis_unit([1]) == "a.u."
    assert window(()).axis_unit([0, 2]) == "µV"  # sensors as before


def test_the_erp_view_scales_each_channel_by_its_unit(qapp: QApplication) -> None:
    view = ErpView(load_theme("dark"))
    t = np.linspace(-0.1, 0.2, 31)
    values = np.stack([np.full_like(t, 2e-6), np.full_like(t, 4.0)])[np.newaxis]
    erp = Erp(("go",), (5,), ("Cz", "Pow"), t, values, unit="",
              units=("V", "dB"))  # fmt: skip
    view.refresh(erp, "ep:epochs", False)
    view.condition.setCurrentText("go")  # one condition: every channel
    qapp.processEvents()
    means = {c.name: float(c.mean[0]) for c in view.curves()}
    assert means == pytest.approx({"Cz": 2.0, "Pow": 4.0})
    assert view.axis_unit() == "mixed units"
    volts = Erp(("go",), (5,), ("Cz",), t, values[:, :1], unit="V")
    view.refresh(volts, "ep:epochs", False)
    assert view.axis_unit() == "µV"
    assert float(view.curves()[0].mean[0]) == pytest.approx(2.0)
    view.close()
    view.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
