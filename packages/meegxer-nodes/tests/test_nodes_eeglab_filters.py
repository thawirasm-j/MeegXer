"""The zero-phase FIR strip against EEGLAB's ``pop_eegfiltnew`` (firfilt), M12.2.

Both implement Widmann et al. (2015): a Hamming-windowed sinc, zero phase by
removing the delay, its length set by the transition band (3.3 / width). The
references were made once in the pinned Octave image
(``tools/make_m12_filter_references.py``, ``tests/data/m12_ref_filters.npz``).

The designs differ only in their defaults, and these tests are written to that:

- EEGLAB rounds the order up to even (``ceil(3.3 fs / df / 2) * 2``) where MNE
  rounds the length to odd, so a design may have two taps more (425 against
  423 for a 1 Hz high-pass at 128 Hz): the outputs agree closely, not exactly.
- For a band-pass or band-stop EEGLAB takes one transition width, the
  narrower edge's, for both edges, where MNE (MeegXer's) sets each edge's own:
  their responses agree in the bands both designs pass or stop, and differ in
  between. With MNE's widths a 15-25 Hz band-stop at 128 Hz stops fully only
  near 19 Hz (its two transition bands fill the 10 Hz); EEGLAB's stops 17-23 Hz.
- Each pads the recording's ends its own way, so outputs are compared away
  from the ends (one filter length).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import numpy.typing as npt
import pytest
from scipy import signal

from meegxer.core.block import Block, SignalInfo
from meegxer.core.stage import Stage, signal_fingerprint
from meegxer.core.validation import Recorder
from meegxer.nodes.filters import FIRFilterZeroPhase

DATA = Path(__file__).resolve().parents[3] / "tests" / "data"
REC = np.load(DATA / "m6_eeg.npz")
REF = np.load(DATA / "m12_ref_filters.npz")
SFREQ = float(REC["sfreq"])
NODE = "meegxer.nodes.fir_filter_zerophase"
EEGLAB = "EEGLAB pop_eegfiltnew (firfilt), default transition bands"
ON = "m6 EEG, 8 ch, 128 Hz, 30 s"

# case: MeegXer's params, then the bands both designs pass or stop (Hz).
# The stop bands start past the wider transition (MNE's 7.5 Hz above 30 Hz);
# a high-pass stops only at 0 Hz (its transition is the whole 0-1 Hz).
CASES: dict[str, tuple[dict[str, object], list[tuple[float, float]]]] = {
    "highpass": ({"kind": "highpass", "low": 1.0},
                 [(0.0, 0.0), (1.0, SFREQ / 2)]),
    "lowpass": ({"kind": "lowpass", "high": 30.0},
                [(0.0, 30.0), (37.5, SFREQ / 2)]),
    "bandpass": ({"kind": "bandpass", "low": 1.0, "high": 30.0},
                 [(0.0, 0.0), (1.0, 30.0), (37.5, SFREQ / 2)]),
    "bandstop": ({"kind": "bandstop", "low": 15.0, "high": 25.0},
                 [(0.0, 15.0), (25.0, SFREQ / 2)]),
}  # fmt: skip


def filtered(x: npt.NDArray[np.float64], params: dict[str, object]) -> np.ndarray:
    info = SignalInfo(tuple(f"E{i}" for i in range(x.shape[0])), SFREQ)
    stage = Stage(FIRFilterZeroPhase(), params)
    out = stage.transform(Block(x, info, 0, 0.0), signal_fingerprint(info)).block
    assert isinstance(out, Block)
    return np.asarray(out.data)


def magnitude(h: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    w, response = signal.freqz(h, worN=8192, fs=SFREQ)
    return w, np.abs(response)


@pytest.mark.parametrize("case", ["highpass", "lowpass"])
def test_the_output_matches_eeglab(case: str, validation: Recorder) -> None:
    """Same transition bands (MNE's and EEGLAB's rule agree for one edge):
    the outputs differ only by the designs' lengths (two taps)."""
    x = REC["data"].astype(np.float64)
    y = filtered(x, CASES[case][0])
    expected = REF[case].astype(np.float64)
    n = REF[f"{case}_b"].size  # away from the ends, each library's padding
    scale = float(np.abs(expected[:, n:-n]).max())
    tol = {"highpass": 1e-3, "lowpass": 5e-3}[case]
    validation.compare(y[:, n:-n], expected[:, n:-n], node=f"{NODE} ({case})",
                       reference=EEGLAB, rtol=0, atol=tol * scale,
                       data=f"{ON}; {case} {param_text(case)}; one filter "
                       f"length from each end; atol {tol:.1%} of max "
                       "|reference|")  # fmt: skip


@pytest.mark.parametrize("case", list(CASES))
def test_the_response_matches_eeglab_where_both_pass_or_stop(
    case: str, validation: Recorder
) -> None:
    """MeegXer's response (the strip's own, from an impulse) against EEGLAB's
    filter coefficients, in the bands both designs pass or stop."""
    impulse = np.zeros((1, 4096))
    impulse[0, 2048] = 1.0
    w, ours = magnitude(filtered(impulse, CASES[case][0])[0])
    _, theirs = magnitude(REF[f"{case}_b"])
    shared = np.zeros(w.shape, dtype=bool)
    for lo, hi in CASES[case][1]:
        shared |= (w >= lo - 1e-9) & (w <= hi + 1e-9)
    err = float(np.abs(ours - theirs)[shared].max())
    bands = ", ".join(f"{lo:g}-{hi:g}" if hi > lo else f"{lo:g}"
                      for lo, hi in CASES[case][1])  # fmt: skip
    validation.bound(err, 0.01, node=f"{NODE} ({case} response)",
                     reference=EEGLAB, measure="max ||H| - |H_EEGLAB||",
                     data=f"{case} {param_text(case)} at 128 Hz; {bands} Hz "
                     "(both pass or stop)")  # fmt: skip


def test_the_references_are_pop_eegfiltnews_designs() -> None:
    """The stored filters: the lengths pop_eegfiltnew printed, linear phase
    (symmetric), at the pinned commit; outputs the recording's shape."""
    for case, taps in {"highpass": 425, "lowpass": 59, "bandpass": 425,
                       "bandstop": 213}.items():  # fmt: skip
        b = REF[f"{case}_b"]
        assert b.size == taps
        np.testing.assert_allclose(b, b[::-1], atol=1e-15)  # linear phase
    for case in CASES:
        assert REF[case].shape == REC["data"].shape
    assert "eeglab bcc710a8" in str(REF["commits"])


def param_text(case: str) -> str:
    params = CASES[case][0]
    edges = [float(params[k]) for k in ("low", "high") if k in params]  # type: ignore[arg-type]
    return "-".join(f"{e:g}" for e in edges) + " Hz"
