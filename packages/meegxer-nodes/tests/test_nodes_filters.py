from typing import Literal, cast

import numpy as np
import pytest
from scipy import signal

from meegxer.core.batch import BatchScheduler
from meegxer.core.block import Block, SignalInfo, concat_blocks
from meegxer.core.conformance import check_blockwise_equivalence
from meegxer.core.graph import Graph
from meegxer.core.node import Processor
from meegxer.core.ports import PortType
from meegxer.core.probes import MemoryProbe
from meegxer.core.registry import Registry
from meegxer.core.sources import SyntheticSource
from meegxer.core.stage import Stage, signal_fingerprint
from meegxer.core.validation import Recorder
from meegxer.nodes.filters import (
    IIRFilter,
    IIRFilterZeroPhase,
    NotchFilter,
    NotchFilterZeroPhase,
)


def recording(seconds: float = 8.0, sfreq: float = 250.0) -> Block:
    src = SyntheticSource({"duration": seconds, "n_channels": 8, "sfreq": sfreq})
    block = src.read(10**7)
    assert block is not None
    return block


def run(processor: Processor, block: Block, **params: object) -> Block:
    out = Stage(processor, params).transform(block, signal_fingerprint(block.info))
    assert isinstance(out.block, Block)
    return out.block


def band_power(block: Block, f: float, width: float = 1.0) -> float:
    freqs, psd = signal.welch(block.data, fs=block.info.sfreq, nperseg=1024)
    return float(psd[:, np.abs(freqs - f) <= width].mean())


def case(params: dict[str, object]) -> str:
    """The validation report's description of a filter test's data."""
    return "SyntheticSource, 8 ch, 250 Hz, 8 s; " + ", ".join(
        f"{k}={v}" for k, v in params.items()
    )


def butter(params: dict[str, object], sfreq: float) -> np.ndarray:
    """The Butterworth design, from SciPy directly (not the node's design)."""
    p = IIRFilter.manifest.resolve_params(params)
    kind = cast(Literal["highpass", "lowpass", "bandpass", "bandstop"], p["kind"])
    low, high = float(cast(float, p["low"])), float(cast(float, p["high"]))
    cutoff: float | list[float] = [low, high]
    if kind != "bandpass" and kind != "bandstop":
        cutoff = low if kind == "highpass" else high
    order = int(cast(int, p["order"]))
    sos: np.ndarray = signal.butter(order, cutoff, btype=kind, fs=sfreq, output="sos")
    return sos


def notch(params: dict[str, object], sfreq: float) -> np.ndarray:
    """SciPy's second-order notch at the frequency and each harmonic below
    Nyquist, in cascade."""
    resolved = NotchFilter.manifest.resolve_params(params)
    f0, q = float(resolved["freq"]), float(resolved["quality"])
    return np.vstack([signal.tf2sos(*signal.iirnotch(f0 * k, q, fs=sfreq))
                      for k in range(1, int(resolved["harmonics"]) + 1)
                      if f0 * k < sfreq / 2])  # fmt: skip


NOTCH_CASES = [
    {"freq": 50.0},
    {"freq": 60.0, "quality": 10.0},
    {"freq": 50.0, "harmonics": 2},
]


IIR_CASES = [
    {"kind": "highpass", "low": 1.0, "order": 4},
    {"kind": "lowpass", "high": 30.0, "order": 6},
    {"kind": "bandpass", "low": 1.0, "high": 40.0, "order": 4},
    {"kind": "bandstop", "low": 45.0, "high": 55.0, "order": 2},
]


@pytest.mark.parametrize("params", IIR_CASES)
def test_iir_blockwise_equals_one_pass(params: dict[str, object]) -> None:
    """Acceptance test 1 for the IIR filter."""
    check_blockwise_equivalence(IIRFilter(), recording(), params, trials=5)


@pytest.mark.parametrize(
    "params", [{"freq": 50.0}, {"freq": 50.0, "harmonics": 3, "quality": 20.0}]
)
def test_notch_blockwise_equals_one_pass(params: dict[str, object]) -> None:
    """Acceptance test 1 for the notch filter."""
    check_blockwise_equivalence(NotchFilter(), recording(), params, trials=5)


@pytest.mark.parametrize("params", IIR_CASES)
def test_iir_matches_scipy_reference(
    params: dict[str, object], validation: Recorder
) -> None:
    block = recording()
    sos = butter(params, block.info.sfreq)
    zi = signal.sosfilt_zi(sos)[:, None, :] * block.data[None, :, :1]
    expected, _ = signal.sosfilt(sos, block.data, axis=-1, zi=zi)
    validation.compare(run(IIRFilter(), block, **params).data, expected,
                       node="meegxer.nodes.iir_filter",
                       reference="scipy.signal.butter + sosfilt "
                                 "(steady-state start)",
                       data=case(params), rtol=1e-12, atol=1e-18)  # fmt: skip


@pytest.mark.parametrize("params", NOTCH_CASES)
def test_notch_matches_scipy_iirnotch(
    params: dict[str, object], validation: Recorder
) -> None:
    block = recording()
    sos = notch(params, block.info.sfreq)
    zi = signal.sosfilt_zi(sos)[:, None, :] * block.data[None, :, :1]
    expected, _ = signal.sosfilt(sos, block.data, axis=-1, zi=zi)
    validation.compare(run(NotchFilter(), block, **params).data, expected,
                       node="meegxer.nodes.notch",
                       reference="scipy.signal.iirnotch + sosfilt "
                                 "(steady-state start)",
                       data=case(params), rtol=1e-12, atol=1e-18)  # fmt: skip
    expected = signal.sosfiltfilt(sos, block.data, axis=-1)
    validation.compare(run(NotchFilterZeroPhase(), block, **params).data, expected,
                       node="meegxer.nodes.notch_zerophase",
                       reference="scipy.signal.iirnotch + sosfiltfilt",
                       data=case(params), rtol=1e-12, atol=1e-18)  # fmt: skip


def test_filters_do_what_they_say() -> None:
    block = recording(30.0)
    hp = run(IIRFilter(), block, kind="highpass", low=5.0)
    assert band_power(hp, 1.0, 0.5) < 0.01 * band_power(block, 1.0, 0.5)
    lp = run(IIRFilter(), block, kind="lowpass", high=20.0)
    assert band_power(lp, 50.0) < 1e-3 * band_power(block, 50.0)
    assert band_power(lp, 10.0) == pytest.approx(band_power(block, 10.0), rel=0.1)
    notched = run(NotchFilter(), block, freq=50.0)
    assert band_power(notched, 50.0, 0.5) < 0.01 * band_power(block, 50.0, 0.5)
    assert band_power(notched, 12.0) == pytest.approx(band_power(block, 12.0), rel=0.05)


def test_steady_state_start_has_no_step() -> None:
    info = SignalInfo(("Cz",), 250.0)
    dc = Block(np.full((1, 500), 1e-4), info, 0, 0.0)
    out = run(IIRFilter(), dc, kind="lowpass", high=30.0)
    np.testing.assert_allclose(out.data, 1e-4, rtol=1e-9)


def test_notch_harmonics_stop_below_nyquist() -> None:
    params = NotchFilter.manifest.resolve_params({"freq": 50.0, "harmonics": 10})
    sos = NotchFilter.design(params, 250.0)
    assert sos.shape[0] == 2  # 50 and 100 Hz; 150+ Hz is above Nyquist (125 Hz)


@pytest.mark.parametrize(
    ("processor", "params"),
    [
        (IIRFilter(), {"kind": "lowpass", "high": 200.0}),
        (IIRFilter(), {"kind": "bandpass", "low": 30.0, "high": 10.0}),
        (IIRFilter(), {"kind": "highpass", "low": 0.0}),
        (NotchFilter(), {"freq": 130.0}),
    ],
)
def test_invalid_frequencies_raise(
    processor: IIRFilter | NotchFilter, params: dict[str, object]
) -> None:
    with pytest.raises(ValueError, match=r"must be (above 0 and )?below"):
        run(processor, recording(1.0), **params)  # 0 is not "between" (beta B24)


def test_zero_phase_variants_are_offline_only_with_same_params() -> None:
    for causal, zero in (
        (IIRFilter, IIRFilterZeroPhase),
        (NotchFilter, NotchFilterZeroPhase),
    ):
        assert zero.manifest.availability == "offline"
        assert causal.manifest.availability == "both"
        # the band-pass's ``phase`` picks the variant, so the variant lacks it
        shared = tuple(p for p in causal.manifest.params if p.name != "phase")
        assert zero.manifest.params == shared


@pytest.mark.parametrize("params", IIR_CASES)
def test_zero_phase_matches_scipy_sosfiltfilt(
    params: dict[str, object], validation: Recorder
) -> None:
    block = recording()
    expected = signal.sosfiltfilt(butter(params, block.info.sfreq), block.data, axis=-1)
    validation.compare(run(IIRFilterZeroPhase(), block, **params).data, expected,
                       node="meegxer.nodes.iir_filter_zerophase",
                       reference="scipy.signal.butter + sosfiltfilt",
                       data=case(params), rtol=1e-12, atol=1e-18)  # fmt: skip


def lag_of_peak(a: np.ndarray, b: np.ndarray) -> int:
    corr = signal.correlate(a - a.mean(), b - b.mean(), mode="full")
    return int(np.argmax(corr)) - (len(b) - 1)


def test_zero_phase_has_no_delay_unlike_causal() -> None:
    sfreq = 250.0
    t = np.arange(5000) / sfreq
    x = np.sin(2 * np.pi * 8.0 * t)[None, :] * 1e-5
    block = Block(x, SignalInfo(("Cz",), sfreq), 0, 0.0)
    params = {"kind": "bandpass", "low": 4.0, "high": 12.0}
    zero = run(IIRFilterZeroPhase(), block, **params).data[0, 500:-500]
    causal = run(IIRFilter(), block, **params).data[0, 500:-500]
    ref = x[0, 500:-500]
    assert lag_of_peak(zero, ref) == 0
    assert lag_of_peak(causal, ref) > 0  # causal output lags the input


def test_zero_phase_runs_in_batch_regardless_of_block_size() -> None:
    probe = MemoryProbe()
    src = SyntheticSource({"duration": 8.0, "n_channels": 8, "sfreq": 250.0})
    graph = Graph.chain([src, Stage(NotchFilterZeroPhase()), probe])
    BatchScheduler(block_size=32).run(graph)
    out = probe.signal()
    expected = run(NotchFilterZeroPhase(), recording())
    np.testing.assert_allclose(out.data, expected.data, rtol=1e-12, atol=1e-18)
    assert band_power(out, 50.0, 0.5) < 0.01 * band_power(recording(), 50.0, 0.5)


def test_notch_phase_causal_by_default_auto_or_zero_is_zero_phase_offline() -> None:
    """The notch's phase (as the band-pass's): causal by default, so a pipeline
    from before it was added gives the same output; auto and zero pick the
    zero-phase notch offline, the strip the Add strip menu no longer lists."""
    notch = NotchFilter()
    defaults = NotchFilter.manifest.resolve_params({})
    assert defaults["phase"] == "causal"
    assert notch.for_mode(defaults, "offline") is notch
    assert notch.for_mode({"phase": "auto"}, "online") is notch
    assert isinstance(notch.for_mode({"phase": "auto"}, "offline"),
                      NotchFilterZeroPhase)  # fmt: skip
    assert isinstance(notch.for_mode({"phase": "zero"}, "offline"),
                      NotchFilterZeroPhase)  # fmt: skip
    with pytest.raises(ValueError, match="whole recording"):
        notch.for_mode({"phase": "zero"}, "online")
    # offline through the batch scheduler: the default is the causal notch, as
    # before; phase zero gives the zero-phase notch's output
    block = recording()
    for phase, expected in (("causal", run(NotchFilter(), block)),
                            ("zero", run(NotchFilterZeroPhase(), block))):  # fmt: skip
        probe = MemoryProbe()
        src = SyntheticSource({"duration": 8.0, "n_channels": 8, "sfreq": 250.0})
        stage = Stage(NotchFilter(), {"phase": phase})
        BatchScheduler(block_size=10**7).run(Graph.chain([src, stage, probe]))
        np.testing.assert_allclose(probe.signal().data, expected.data,
                                   rtol=1e-12, atol=1e-18)  # fmt: skip


def test_zero_phase_needs_enough_samples() -> None:
    short = Block(np.zeros((1, 10)), SignalInfo(("Cz",), 250.0), 0, 0.0)
    with pytest.raises(ValueError, match="longer recording"):
        run(IIRFilterZeroPhase(), short)


def _stream(stage: Stage, block: Block, sizes: list[int]) -> Block:
    fp = signal_fingerprint(block.info)
    outs, start = [], block.sample_index
    for size in sizes:
        piece = block.slice(start, start + size)
        rails = {p.name: piece if p.type is PortType.SIGNAL else ()
                 for p in stage.manifest.rail_inputs}  # fmt: skip
        result = stage.transform(piece, fp, rails)
        assert isinstance(result.block, Block)
        outs.append(result.block)
        start += size
    tail = stage.flush(fp)
    if tail is not None:
        assert isinstance(tail.block, Block)
        outs.append(tail.block)
    return concat_blocks([b for b in outs if b.n_samples])


def _online_signal_processors() -> list[str]:
    registry = Registry.from_entry_points()
    return [
        name
        for name in registry.names()
        if name.startswith("meegxer.nodes.")
        and (m := registry.get(name).manifest).role == "processor"
        and m.kind != "analysis"
        and m.runs_online
        and not m.requires_fit
        and not m.requires_positions  # the synthetic recording has none
    ]


@pytest.mark.parametrize("name", _online_signal_processors())
def test_empty_blocks_from_a_delaying_node_upstream_change_nothing(name: str) -> None:
    """A delaying node (envelope, ASR) may emit empty blocks, the first one
    included (spec 0.2.5); the band-pass and notch crashed on them."""
    factory = Registry.from_entry_points().get(name)
    block = recording(4.0)

    def stage() -> Stage:
        processor = factory()
        assert isinstance(processor, Processor)
        return Stage(processor)

    plain = _stream(stage(), block, [100] * 10)
    gappy = _stream(stage(), block, [0, 100, 0, 0] + [100] * 9 + [0])
    np.testing.assert_array_equal(gappy.data, plain.data)
    assert gappy.sample_index == plain.sample_index


def test_filters_leave_their_mark_on_the_stream() -> None:
    """Spec 0.2.19: each filter adds what it did to ``SignalInfo.filters`` (a
    band-pass as a high- and a low-pass, notches only below Nyquist), causal
    and zero-phase alike, and the marks add up along a chain."""
    from meegxer.nodes.filters import FIRFilter

    x = recording(sfreq=250.0)
    bp = run(IIRFilter(), x, kind="bandpass", low=1.0, high=40.0)
    assert bp.info.filters == (("highpass", 1.0, 0.0), ("lowpass", 0.0, 40.0))
    hp = run(IIRFilterZeroPhase(), x, kind="highpass", low=0.5)
    assert hp.info.filters == (("highpass", 0.5, 0.0),)
    notch = run(NotchFilter(), bp, freq=50.0, harmonics=3)  # 150 Hz > Nyquist
    assert notch.info.filters == (
        *bp.info.filters, ("notch", 50.0, 0.0), ("notch", 100.0, 0.0))  # fmt: skip
    zp = run(NotchFilterZeroPhase(), x, freq=60.0)
    assert zp.info.filters == (("notch", 60.0, 0.0),)
    stop = run(IIRFilter(), x, kind="bandstop", low=8.0, high=12.0)
    assert stop.info.filters == (("bandstop", 8.0, 12.0),)
    fir = run(FIRFilter(), x, kind="lowpass", high=40.0)
    assert fir.info.filters == (("lowpass", 0.0, 40.0),)


def test_a_filter_on_eeg_only_marks_the_merged_stream() -> None:
    """A stage that filters the EEG channels and passes the EOG through keeps
    the EEG's filters on the merged stream."""
    x = recording()
    types = ("eeg",) * 7 + ("eog",)
    info = SignalInfo(x.info.ch_labels, x.info.sfreq, ch_types=types)
    out = run(IIRFilter(), Block(x.data, info, 0, 0.0), kind="highpass", low=1.0)
    assert out.info.ch_labels == x.info.ch_labels
    assert out.info.filters == (("highpass", 1.0, 0.0),)
