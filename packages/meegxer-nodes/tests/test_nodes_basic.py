"""Basic operations (CLAUDE.md, decided 2026-12-09): Channel maths, Maths,
Smooth, Detrend,
Normalize, Derivative / integral and Threshold → events."""

from __future__ import annotations

import numpy as np
import pytest

from meegxer.core.block import Block, ChannelMismatchError, Event, SignalInfo
from meegxer.core.conformance import check_blockwise_equivalence
from meegxer.core.stage import Stage, signal_fingerprint
from meegxer.core.validation import Recorder
from meegxer.nodes.basic import (
    CALCULUS,
    NORMALIZERS,
    SMOOTHERS,
    Calculus,
    ChannelMaths,
    Detrend,
    Maths,
    Normalize,
    Smooth,
    Threshold,
    maths_unit,
    parse_expressions,
)

LABELS = ("F7", "F8", "P3", "Pz", "P4", "C3-A2", "EOG1")
INFO = SignalInfo(LABELS, 100.0, bads=("P4",),
                  ch_types=("eeg",) * 6 + ("eog",),
                  positions=tuple((0.01 * i, 0.0, 0.0) for i in range(7)))  # fmt: skip
DATA = np.random.default_rng(0).standard_normal((7, 300)) * 1e-5
BLOCK = Block(DATA, INFO, 0, 0.0)


def run(block: Block = BLOCK, **params: object) -> Block:
    out = Stage(ChannelMaths(), params).transform(block, signal_fingerprint(block.info))
    assert isinstance(out.block, Block)
    return out.block


def row(block: Block, label: str) -> np.ndarray:
    return np.asarray(block.data[block.info.ch_labels.index(label)])


def test_bipolar_mean_and_scaled_channels_are_added_after_the_input() -> None:
    out = run(expressions="HEOG = F7 - F8; ROI = mean(P3, Pz, P4); half = "
                          "-'C3-A2' / 2 + 0.5 * F7; s = sum(P3, 1e-6)")  # fmt: skip
    assert out.info.ch_labels == (*LABELS, "HEOG", "ROI", "half", "s")
    np.testing.assert_allclose(out.data[:7], DATA)
    np.testing.assert_allclose(row(out, "HEOG"), DATA[0] - DATA[1])
    np.testing.assert_allclose(row(out, "ROI"), DATA[2:5].mean(axis=0))
    np.testing.assert_allclose(row(out, "half"), -DATA[5] / 2 + 0.5 * DATA[0])
    np.testing.assert_allclose(row(out, "s"), DATA[2] + 1e-6)
    # types: the channels it reads (all EEG); positions: none for a new one
    assert out.info.ch_types == ("eeg",) * 6 + ("eog",) + ("eeg",) * 4
    assert out.info.positions[7:] == (None,) * 4
    # a made channel reading a bad one is bad
    assert out.info.bads == ("P4", "ROI")


def test_a_name_the_input_has_is_replaced_in_place() -> None:
    out = run(expressions="F7 = F7 - (P3 + Pz) / 2; HEOG = F7 - F8")
    assert out.info.ch_labels == (*LABELS, "HEOG")
    np.testing.assert_allclose(row(out, "F7"), DATA[0] - (DATA[2] + DATA[3]) / 2)
    # every expression reads the input, not another expression's result
    np.testing.assert_allclose(row(out, "HEOG"), DATA[0] - DATA[1])
    assert out.info.positions[0] == INFO.positions[0]


def test_kind_and_keep() -> None:
    mixed = run(expressions="d = EOG1 - F7")
    assert mixed.info.ch_types[-1] == "misc"  # reads EOG and EEG
    eog = run(expressions="HEOG = F7 - F8; VEOG = EOG1 - P3", kind="eog", keep=False)
    assert eog.info.ch_labels == ("HEOG", "VEOG")
    assert eog.info.ch_types == ("eog", "eog")
    np.testing.assert_allclose(eog.data, [DATA[0] - DATA[1], DATA[6] - DATA[2]])
    assert eog.info.positions == ()


@pytest.mark.parametrize(("text", "message"), [
    ("HEOG = F7 * F8", "multiply a channel by a number"),
    ("x = 1 / F7", "divide by a number"),
    ("x = F7 ** 2", r"only \+ - \* / are allowed"),
    ("x = __import__('os').system('true')", "the functions are"),
    ("x = F7.real", "Attribute is not allowed"),
    ("x = [F7][0]", "is not allowed"),
    ("x = mean()", "needs values"),
    ("x = abs(F7, F8)", "needs one value"),
    ("x = 3", "reads no channel"),
    ("F7 - F8", "write NAME = EXPRESSION"),
    ("x = F7 -", "invalid syntax"),
    ("x = F7; x = F8", "made twice"),
    ("", "no expression"),
    ("x = True + F7", "is not a number"),
    ("x = F7" + " + F7" * 2000, "longer than"),
])  # fmt: skip
def test_anything_else_is_refused_with_its_reason(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_expressions(text)


def test_with_no_expression_yet_the_data_passes_through() -> None:
    out = run()
    np.testing.assert_array_equal(out.data, DATA)
    assert out.info == INFO


def test_a_missing_channel_is_named() -> None:
    with pytest.raises(ChannelMismatchError, match="Oz"):
        run(expressions="x = Oz - F7")


def test_parsing_never_runs_code(tmp_path: object) -> None:
    """The text is parsed, never compiled: no call reaches Python."""
    with pytest.raises(ValueError):
        parse_expressions("x = exec('raise SystemExit')")
    with pytest.raises(ValueError):
        parse_expressions("x = (lambda: F7)()")


@pytest.mark.parametrize("params", [
    {"expressions": "HEOG = F7 - F8; ROI = mean(P3, Pz, P4)"},
    {"expressions": "F7 = F7 - F8; a = abs(EOG1)", "keep": False, "kind": "eog"},
])  # fmt: skip
def test_channel_maths_is_blockwise_equivalent(params: dict[str, object]) -> None:
    check_blockwise_equivalence(ChannelMaths(), BLOCK, params)


def test_matches_mne_set_bipolar_reference_and_numpy(validation: Recorder) -> None:
    """A bipolar channel as MNE makes it; an ROI mean as NumPy makes it."""
    import mne

    raw = mne.io.RawArray(DATA, mne.create_info(list(LABELS), INFO.sfreq, "eeg"),
                          verbose="error")  # fmt: skip
    bipolar = mne.set_bipolar_reference(raw, "F7", "F8", ch_name="HEOG",
                                        drop_refs=False, copy=True,
                                        verbose="error")  # fmt: skip
    out = run(expressions="HEOG = F7 - F8; ROI = mean(P3, Pz, P4)")
    validation.compare(row(out, "HEOG"), bipolar.get_data(picks="HEOG")[0],
                       node="meegxer.nodes.channel_maths",
                       reference="mne.set_bipolar_reference (F7 - F8)",
                       data="noise, 7 ch, 100 Hz, 3 s",
                       rtol=1e-12, atol=1e-18)  # fmt: skip
    validation.compare(row(out, "ROI"), np.mean(DATA[2:5], axis=0),
                       node="meegxer.nodes.channel_maths",
                       reference="numpy.mean (mean(P3, Pz, P4))",
                       data="noise, 7 ch, 100 Hz, 3 s",
                       rtol=1e-12, atol=1e-18)  # fmt: skip


def maths(block: Block = BLOCK, channel_types: tuple[str, ...] | None = None,
          **params: object) -> Block:  # fmt: skip
    stage = Stage(Maths(), params, channel_types=channel_types)
    out = stage.transform(block, signal_fingerprint(block.info))
    assert isinstance(out.block, Block)
    return out.block


def test_maths_on_each_sample_with_amounts_in_microvolts() -> None:
    eeg = DATA[:6]
    cases = {
        "abs": np.abs(eeg),
        "square": eeg**2,
        "sqrt": np.sqrt(np.maximum(eeg, 0.0)),  # a negative sample is 0
        "log10": np.log10(np.maximum(eeg * 1e6, 1e-12)),  # of µV, floored
        "gain": eeg * 2.5,
        "offset": eeg + 10e-6,  # 10 µV
        "clip": np.clip(eeg, -5e-6, 3e-6),
    }
    for operation, want in cases.items():
        out = maths(operation=operation, gain=2.5, offset=10.0, clip_low=3.0,
                    clip_high=-5.0)  # fmt: skip
        np.testing.assert_allclose(out.data[:6], want, rtol=1e-12, atol=0)
        np.testing.assert_array_equal(out.data[6], DATA[6])  # EOG: not its type
    assert not np.isnan(maths(operation="log10").data).any()


def test_the_unit_follows_and_the_others_keep_theirs() -> None:
    squared = maths(operation="square")
    assert squared.info.ch_units == ("V^2",) * 6 + ("V",)
    rms = maths(squared, operation="sqrt")
    assert rms.info.ch_units == ()  # back to volts everywhere
    np.testing.assert_allclose(rms.data[:6], np.abs(DATA[:6]), rtol=1e-12)
    logged = maths(squared, operation="log10")
    assert logged.info.unit(0) == "log10(µV^2)"
    np.testing.assert_allclose(logged.data[0], np.log10(DATA[0] ** 2 * 1e12))
    # amounts on V^2 are in µV²; on another unit, in that unit
    shifted = maths(squared, operation="offset", offset=4.0)
    np.testing.assert_allclose(shifted.data[0], DATA[0] ** 2 + 4e-12)
    assert maths(logged, operation="offset", offset=1.0).data[0] == \
        pytest.approx(logged.data[0] + 1.0)  # fmt: skip
    assert [maths_unit(op, "1") for op in ("square", "sqrt", "abs")] == ["1"] * 3
    assert maths_unit("square", "log10(µV)") == "(log10(µV))^2"
    assert maths_unit("sqrt", "V") == "sqrt(V)"


def test_channel_maths_keeps_units_and_refuses_to_mix_them() -> None:
    squared = maths(operation="square")
    out = run(squared, expressions="P = mean(P3, Pz); E = 2 * EOG1")
    assert out.info.unit(out.info.ch_labels.index("P")) == "V^2"
    assert out.info.unit(out.info.ch_labels.index("E")) == "V"
    assert out.info.unit(0) == "V^2"
    with pytest.raises(ValueError, match="different units"):
        run(squared, expressions="d = F7 - EOG1")


@pytest.mark.parametrize("operation", ["abs", "square", "log10", "offset", "clip"])
def test_maths_is_blockwise_equivalent(operation: str) -> None:
    check_blockwise_equivalence(Maths(), BLOCK, {"operation": operation})


def test_maths_matches_numpy(validation: Recorder) -> None:
    """Each operation as NumPy computes it (Smith's DSP Guide, ch. 2)."""
    want = {"abs": np.abs(DATA[0]), "square": np.square(DATA[0]),
            "sqrt": np.sqrt(np.square(DATA[0])),
            "log10": np.log10(np.square(DATA[0]) * 1e12),
            "clip": np.clip(DATA[0], -1e-5, 1e-5)}  # fmt: skip
    squared = maths(operation="square")
    got = {"abs": maths(operation="abs").data[0], "square": squared.data[0],
           "sqrt": maths(squared, operation="sqrt").data[0],
           "log10": maths(squared, operation="log10").data[0],
           "clip": maths(operation="clip", clip_low=-10.0,
                         clip_high=10.0).data[0]}  # fmt: skip
    for operation, values in got.items():
        validation.compare(values, want[operation], node="meegxer.nodes.maths",
                           reference=f"numpy ({operation})",
                           data="noise, 1 ch, 100 Hz, 3 s",
                           rtol=1e-12, atol=1e-30)  # fmt: skip


def smooth(block: Block = BLOCK, **params: object) -> Block:
    """A whole block through Smooth, its delayed end flushed."""
    stage = Stage(Smooth(), params)
    out = stage.transform(block, signal_fingerprint(block.info))
    assert isinstance(out.block, Block)
    parts = [out.block]
    tail = stage.flush(signal_fingerprint(block.info))
    if tail is not None:
        assert isinstance(tail.block, Block)
        parts.append(tail.block)
    data = np.concatenate([p.data for p in parts], axis=1)
    return Block(data, parts[0].info, parts[0].sample_index, parts[0].timestamp)


def test_smooth_matches_scipy_over_the_whole_recording(validation: Recorder) -> None:
    """Centred windows with the ends repeated (SciPy's mode="nearest"); the
    exponential average causal, from the first sample."""
    from scipy import ndimage
    from scipy import signal as sps

    x = DATA[:6]
    a = 1.0 - np.exp(-1.0 / (0.05 * 100.0))
    zi = sps.lfilter_zi([a], [1.0, a - 1.0])[None, :] * x[:, :1]
    want = {
        "moving_average": ndimage.uniform_filter1d(x, 21, axis=1, mode="nearest"),
        "moving_rms": np.sqrt(ndimage.uniform_filter1d(x**2, 21, axis=1,
                                                       mode="nearest")),
        "savgol": sps.savgol_filter(x, 21, 3, axis=1, mode="nearest"),
        "exponential": sps.lfilter([a], [1.0, a - 1.0], x, axis=1, zi=zi)[0],
    }  # fmt: skip
    for method, values in want.items():
        out = smooth(method=method, window=0.2, polyorder=3, tau=0.05)
        assert out.sample_index == 0 and out.n_samples == DATA.shape[1]
        np.testing.assert_array_equal(out.data[6], DATA[6])  # EOG: not its type
        validation.compare(out.data[:6], values, node="meegxer.nodes.smooth",
                           reference=f"scipy ({method})",
                           data="noise, 6 ch, 100 Hz, 3 s, 0.2 s window",
                           rtol=1e-9, atol=1e-18)  # fmt: skip


def test_a_window_far_longer_than_the_recording_ends_soon() -> None:
    """Beta B11: a 1000 s window on 61 s at 160 Hz (160,001 taps) ran for
    minutes at one full core (a direct convolution, every tap at every
    sample); now it takes under a second, and is still SciPy's."""
    import time

    from scipy import ndimage

    sfreq = 160.0
    info = SignalInfo(tuple(f"c{i}" for i in range(32)), sfreq)
    x = np.random.default_rng(3).standard_normal((32, int(61 * sfreq))) * 1e-5
    params = {"method": "moving_average", "window": 1000.0}
    started = time.perf_counter()
    stage = Stage(Smooth(), params)
    first = stage.transform(Block(x, info, 0, 0.0), signal_fingerprint(info))
    last = stage.flush(signal_fingerprint(info))
    took = time.perf_counter() - started
    assert last is not None
    blocks = [first.block, last.block]
    out = np.concatenate([b.data for b in blocks if isinstance(b, Block)], axis=1)
    want = ndimage.uniform_filter1d(x, 160_001, axis=1, mode="nearest")
    np.testing.assert_allclose(out, want, rtol=1e-6, atol=1e-18)
    assert took < 20  # before: minutes


def test_live_the_centred_windows_come_half_a_window_late() -> None:
    stage = Stage(Smooth(), {"window": 0.2})  # 21 samples: 10 late
    first = stage.transform(BLOCK.slice(0, 50), signal_fingerprint(INFO)).block
    assert isinstance(first, Block)
    assert (first.sample_index, first.n_samples) == (0, 40)
    later = stage.transform(BLOCK.slice(50, 55), signal_fingerprint(INFO)).block
    assert isinstance(later, Block)
    assert (later.sample_index, later.n_samples) == (40, 5)
    exp = Stage(Smooth(), {"method": "exponential"})
    out = exp.transform(BLOCK.slice(0, 50), signal_fingerprint(INFO)).block
    assert isinstance(out, Block) and out.n_samples == 50  # no delay


def test_a_polynomial_as_long_as_its_window_is_refused() -> None:
    with pytest.raises(ValueError, match="polynomial order"):
        smooth(method="savgol", window=0.02, polyorder=3)


@pytest.mark.parametrize("method", list(SMOOTHERS))
def test_smooth_is_blockwise_equivalent(method: str) -> None:
    check_blockwise_equivalence(Smooth(), BLOCK, {"method": method, "window": 0.15})


TREND = DATA + np.linspace(0, 1, DATA.shape[1]) * 3e-5 + 2e-5  # drift and offset
DRIFTING = Block(TREND, INFO, 0, 0.0)


def detrended(calibration: Block, block: Block = DRIFTING, **params: object
              ) -> Block:  # fmt: skip
    stage = Stage(Detrend(), params)
    stage.fit(calibration, signal_fingerprint(calibration.info))
    out = stage.transform(block, signal_fingerprint(block.info)).block
    assert isinstance(out, Block)
    return out


def test_detrend_over_the_whole_recording_is_scipys(validation: Recorder) -> None:
    from scipy import signal as sps

    x = TREND[:6]
    for method in ("constant", "linear"):
        out = detrended(DRIFTING, method=method)
        np.testing.assert_array_equal(out.data[6], TREND[6])  # EOG: not its type
        validation.compare(out.data[:6], sps.detrend(x, axis=1, type=method),
                           node="meegxer.nodes.detrend",
                           reference=f"scipy.signal.detrend ({method})",
                           data="noise + line, 6 ch, 100 Hz, 3 s",
                           rtol=1e-9, atol=1e-18)  # fmt: skip
    base = detrended(DRIFTING, method="baseline", baseline_start=0.5,
                     baseline_end=1.2)  # fmt: skip
    validation.compare(base.data[:6], x - x[:, 50:120].mean(axis=1, keepdims=True),
                       node="meegxer.nodes.detrend",
                       reference="numpy.mean (baseline 0.5-1.2 s)",
                       data="noise + line, 6 ch, 100 Hz, 3 s",
                       rtol=1e-12, atol=1e-18)  # fmt: skip


def test_live_the_calibrations_line_goes_on_by_sample_index() -> None:
    calibration = DRIFTING.slice(0, 100)
    later = DRIFTING.slice(200, 300)
    out = detrended(calibration, later, method="linear")
    t = np.arange(100.0)
    slope, offset = np.polyfit(t, TREND[0, :100], 1)
    line = offset + slope * (t + 200)
    np.testing.assert_allclose(out.data[0], TREND[0, 200:] - line)
    with pytest.raises(ValueError, match="not inside the calibration"):
        detrended(calibration, method="baseline", baseline_start=0.5,
                  baseline_end=2.0)  # fmt: skip
    with pytest.raises(ValueError, match="after its start"):
        detrended(calibration, method="baseline", baseline_start=0.5,
                  baseline_end=0.5)  # fmt: skip


@pytest.mark.parametrize("method", ["constant", "linear", "baseline"])
def test_detrend_is_blockwise_equivalent(method: str) -> None:
    check_blockwise_equivalence(
        Detrend(), DRIFTING,
        {"method": method, "baseline_start": 0.2, "baseline_end": 0.8},
        calibration=DRIFTING,
    )  # fmt: skip


def normalized(calibration: Block, block: Block = DRIFTING, **params: object
               ) -> Block:  # fmt: skip
    stage = Stage(Normalize(), params)
    stage.fit(calibration, signal_fingerprint(calibration.info))
    out = stage.transform(block, signal_fingerprint(block.info)).block
    assert isinstance(out, Block)
    return out


def test_normalize_over_the_whole_recording(validation: Recorder) -> None:
    import scipy.stats

    x = TREND[:6]
    z = normalized(DRIFTING)
    np.testing.assert_array_equal(z.data[6], TREND[6])  # EOG: not its type
    assert z.info.ch_units == ("1",) * 6 + ("V",)  # no unit; the EOG keeps V
    validation.compare(z.data[:6], scipy.stats.zscore(x, axis=1),
                       node="meegxer.nodes.normalize",
                       reference="scipy.stats.zscore",
                       data="noise + line, 6 ch, 100 Hz, 3 s",
                       rtol=1e-9, atol=1e-12)  # fmt: skip
    m = normalized(DRIFTING, method="minmax")
    low, high = x.min(axis=1, keepdims=True), x.max(axis=1, keepdims=True)
    validation.compare(m.data[:6], (x - low) / (high - low),
                       node="meegxer.nodes.normalize",
                       reference="numpy (x - min) / (max - min)",
                       data="noise + line, 6 ch, 100 Hz, 3 s",
                       rtol=1e-12, atol=1e-15)  # fmt: skip


def test_live_the_calibrations_scale_is_kept_and_a_flat_channel_is_zero() -> None:
    calibration = DRIFTING.slice(0, 100)
    out = normalized(calibration, DRIFTING.slice(200, 300))
    want = (TREND[0, 200:] - TREND[0, :100].mean()) / TREND[0, :100].std()
    np.testing.assert_allclose(out.data[0], want)
    flat = Block(np.zeros_like(DATA), INFO, 0, 0.0)
    for method in NORMALIZERS:
        got = normalized(flat, flat, method=method)
        assert not np.isnan(got.data).any() and not got.data[:6].any()


@pytest.mark.parametrize("method", list(NORMALIZERS))
def test_normalize_is_blockwise_equivalent(method: str) -> None:
    check_blockwise_equivalence(Normalize(), DRIFTING, {"method": method},
                                calibration=DRIFTING)  # fmt: skip


def calculus(block: Block = BLOCK, **params: object) -> Block:
    """A whole block through Derivative / integral, its delayed end flushed."""
    stage = Stage(Calculus(), params)
    out = stage.transform(block, signal_fingerprint(block.info))
    assert isinstance(out.block, Block)
    parts = [out.block]
    tail = stage.flush(signal_fingerprint(block.info))
    if tail is not None:
        assert isinstance(tail.block, Block)
        parts.append(tail.block)
    data = np.concatenate([p.data for p in parts], axis=1)
    return Block(data, parts[-1].info, parts[0].sample_index, parts[0].timestamp)


def test_derivative_and_integral_are_numpys_and_scipys(validation: Recorder) -> None:
    from scipy import integrate

    x, dt = DATA[:6], 1 / INFO.sfreq
    d = calculus()
    assert d.sample_index == 0 and d.n_samples == DATA.shape[1]
    np.testing.assert_array_equal(d.data[6], DATA[6])  # EOG: not its type
    assert d.info.ch_units == ("V/s",) * 6 + ("V",)
    validation.compare(d.data[:6], np.gradient(x, dt, axis=1),
                       node="meegxer.nodes.derivative",
                       reference="numpy.gradient", data="noise, 6 ch, 100 Hz, 3 s",
                       rtol=1e-12, atol=1e-15)  # fmt: skip
    i = calculus(operation="integral")
    assert i.info.unit(0) == "V*s"
    validation.compare(i.data[:6],
                       integrate.cumulative_trapezoid(x, dx=dt, axis=1, initial=0),
                       node="meegxer.nodes.derivative",
                       reference="scipy.integrate.cumulative_trapezoid",
                       data="noise, 6 ch, 100 Hz, 3 s",
                       rtol=1e-9, atol=1e-18)  # fmt: skip


def test_live_the_derivative_comes_one_sample_late() -> None:
    stage = Stage(Calculus(), {})
    fp = signal_fingerprint(INFO)
    sizes = []
    for start, stop in ((0, 1), (1, 5), (5, 5), (5, 9)):
        out = stage.transform(BLOCK.slice(start, stop), fp).block
        assert isinstance(out, Block)
        sizes.append((out.sample_index, out.n_samples))
    assert sizes == [(0, 0), (0, 4), (4, 0), (4, 4)]
    one = calculus(BLOCK.slice(0, 1))
    assert one.n_samples == 1 and not one.data[:6].any()  # one sample: 0
    assert calculus(maths(operation="square")).info.unit(0) == "(V^2)/s"


@pytest.mark.parametrize("operation", list(CALCULUS))
def test_derivative_and_integral_are_blockwise_equivalent(operation: str) -> None:
    check_blockwise_equivalence(Calculus(), BLOCK, {"operation": operation})


def thresholded(block: Block = BLOCK, sizes: tuple[int, ...] = (), /,
                **params: object) -> list[tuple[Event, int]]:  # fmt: skip
    """The events, each with the sample at which its block ended (when it was
    sent), block by block (``sizes``; default one block), then the flush."""
    stage = Stage(Threshold(), params)
    fp = signal_fingerprint(block.info)
    out, start = [], block.sample_index
    for size in sizes or (block.n_samples,):
        result = stage.transform(block.slice(start, start + size), fp)
        assert result.block is not None
        start += size
        out += [(e, start) for e in result.events]
    tail = stage.flush(fp)
    out += [(e, start) for e in (tail.events if tail else ())]
    return out


def spans(found: list[tuple[Event, int]]) -> list[tuple[str, int, int]]:
    return [(str(e.payload["channel"]), e.sample_index, e.duration)
            for e, _ in found]  # fmt: skip


def test_threshold_spans_are_numpys_runs_above_the_level(
    validation: Recorder,
) -> None:
    """With no hysteresis, shortest span or refractory period, the spans are
    the runs of samples above the level, as NumPy finds them."""
    found = thresholded(level=10.0)
    assert {e.label for e, _ in found} == {"threshold"}
    for i, label in enumerate(LABELS[:6]):  # EEG only: not the EOG
        above = np.r_[0, (DATA[i] * 1e6 > 10.0).astype(int), 0]
        edges = np.flatnonzero(np.diff(above))
        want = np.column_stack([edges[::2], edges[1::2] - edges[::2]])
        got = np.array([(at, n) for ch, at, n in spans(found) if ch == label])
        validation.compare(got, want, node="meegxer.nodes.threshold",
                           reference="numpy (runs of x > level)",
                           data=f"noise, {label}, 100 Hz, 3 s",
                           rtol=0, atol=0)  # fmt: skip
    assert "EOG1" not in {ch for ch, _, _ in spans(found)}


ONE = SignalInfo(("Cz",), 100.0, ch_types=("eeg",))
#         0  1   2   3   4  5  6   7  8   9  10  11 12  13
SHAPE: list[float] = [0, 60, 45, 60, 0, 0, 60, 0, 70, 70, 70, 0, 0, 60]


def shaped(values: list[float] = SHAPE) -> Block:
    return Block(np.array([values], dtype=float) * 1e-6, ONE, 100, 1.0)


def test_hysteresis_shortest_span_and_refractory_period() -> None:
    def got(**params: object) -> list[tuple[int, int]]:
        return [(at, n) for _, at, n in spans(thresholded(shaped(), **params))]

    # each run above 50 µV; the last one still open at the end lasts to it
    assert got(level=50.0) == [(101, 1), (103, 1), (106, 1), (108, 3), (113, 1)]
    # hysteresis: a span ends at or below 30 µV, so 45 µV does not split it
    assert got(level=50.0, hysteresis=20.0) == [(101, 3), (106, 1), (108, 3),
                                                (113, 1)]  # fmt: skip
    # shortest span 0.02 s (2 samples): the one-sample spans are dropped
    assert got(level=50.0, min_span=0.02) == [(108, 3)]
    # refractory 0.03 s after a kept span's end: 101 ends at 102, so 103 is
    # skipped; 106 ends at 107, so 108 (skipped whole, though still above
    # at 110) is too; 113 is past 110
    assert got(level=50.0, refractory=0.03) == [(101, 1), (106, 1), (113, 1)]
    # below: spans under the level, with the hysteresis above it
    assert got(level=10.0, direction="below", hysteresis=40.0) == [
        (100, 1), (104, 2), (107, 1), (111, 2)]  # fmt: skip
    assert got(level=50.0, event_label=" burst ")[0] == (101, 1)
    found = thresholded(shaped(), level=50.0, event_label="burst")
    assert found[0][0].label == "burst"


def test_live_an_event_is_sent_once_its_span_ends() -> None:
    found = thresholded(shaped(), (2, 3, 4, 5), level=50.0, hysteresis=20.0)
    # ended at: 104 (block to 105), 107 (to 109), 111 (to 114), the end (flush)
    assert [(e.sample_index, sent) for e, sent in found] == [
        (101, 105), (106, 109), (108, 114), (113, 114)]  # fmt: skip


def test_only_the_channels_watched_and_a_name_needed() -> None:
    found = thresholded(level=10.0, on_channels="Pz, F8")
    assert {ch for ch, _, _ in spans(found)} == {"Pz", "F8"}
    with pytest.raises(ValueError, match="no channel Oz"):
        thresholded(level=10.0, on_channels="Pz, Oz")
    with pytest.raises(ValueError, match="need a name"):
        thresholded(level=10.0, event_label=" ")
    out = Stage(Threshold(), {"level": 10.0}).transform(
        BLOCK, signal_fingerprint(INFO))  # fmt: skip
    assert isinstance(out.block, Block)
    np.testing.assert_array_equal(out.block.data, DATA)  # passed on unchanged


@pytest.mark.parametrize("direction", ["above", "below"])
def test_threshold_is_blockwise_equivalent(direction: str) -> None:
    check_blockwise_equivalence(Threshold(), BLOCK, {
        "level": 5.0 if direction == "above" else -5.0, "direction": direction,
        "hysteresis": 4.0, "min_span": 0.02, "refractory": 0.05})  # fmt: skip


def test_after_a_derivative_amounts_are_in_the_shown_uv_per_s() -> None:
    """The window shows V/s as µV/s (and V*s as µV·s): Threshold's level and
    Maths' log10 take that unit, as they take µV for volts."""
    d = calculus()
    assert maths_unit("log10", "V/s") == "log10(µV/s)"
    assert maths_unit("log10", "V*s") == "log10(µV*s)"
    level = float(np.percentile(np.abs(d.data[0]), 99)) * 1e6  # µV/s
    found = thresholded(d, level=level, on_channels="F7")
    above = np.r_[0, (d.data[0] * 1e6 > level).astype(int), 0]
    assert len(found) == len(np.flatnonzero(np.diff(above))) // 2 > 0
