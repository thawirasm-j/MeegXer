"""The Epochs strip and the ERP tap against EEGLAB, as ERPLAB uses it (M12.2).

ERPLAB's ``pop_epochbin(EEG, [tmin tmax], 'pre')`` cuts with EEGLAB's
``pop_epoch`` and removes the baseline from the epoch's start to 0 ms with
``pop_rmbase``; its ``pop_averager`` divides each bin's sum by its count.
ERPLAB does not run in GNU Octave, so the references are those EEGLAB calls,
unmodified, run once in the pinned Octave image
(``tools/make_m12_epoch_references.py``, ``tests/data/m12_ref_epochs.npz``),
in double precision (EEGLAB's ``option_single`` off), as MeegXer computes.

One convention differs: EEGLAB's epoch leaves out the sample at ``tmax``
(96 samples for -0.25 to 0.5 s at 128 Hz) where MeegXer's, as MNE's, keeps it
(97); the baseline window (``tmin`` to 0, both included) is the same, so the
96 samples both have are compared.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from meegxer.core.block import Block, Event, FeatureBlock, SignalInfo
from meegxer.core.probes import ErpProbe
from meegxer.core.validation import Recorder
from meegxer.nodes.epochs import cut_epochs

DATA = Path(__file__).resolve().parents[3] / "tests" / "data"
REC = np.load(DATA / "m6_eeg.npz")
REF = np.load(DATA / "m12_ref_epochs.npz")
REFERENCE = "EEGLAB pop_epoch + pop_rmbase (ERPLAB pop_epochbin, baseline 'pre')"
ON = (f"m6 EEG, 8 ch, 128 Hz, 30 s; {len(REF['onsets'])} events of 2 types; "
      "-0.25 to 0.5 s, baseline -0.25 to 0 s")  # fmt: skip


def epochs() -> list[FeatureBlock]:
    info = SignalInfo(tuple(str(s) for s in REC["labels"]), float(REC["sfreq"]))
    block = Block(REC["data"].astype(np.float64), info, 0, 0.0)
    events = [Event(int(at), str(t)) for at, t in zip(REF["onsets"], REF["types"],
                                                       strict=True)]  # fmt: skip
    return cut_epochs(block, events, {
        "events": "1,2", "tmin": -0.25, "tmax": 0.5, "baseline": "pre-stimulus",
        "baseline_start": -0.25, "baseline_end": 0.0, "reject": "BAD"})  # fmt: skip


def test_the_same_events_are_epoched_on_the_same_samples() -> None:
    got = epochs()
    onsets = REF["onsets"][REF["kept"]]
    assert [w.window[0] + 32 for w in got] == onsets.tolist()  # the two at the
    assert len(got) == len(REF["onsets"]) - 2  # ends are left out by both
    n = REF["times"].size
    times = np.asarray(got[0].coords["time"], dtype=float)
    np.testing.assert_allclose(times[:n], REF["times"], atol=1e-12)
    assert len(got[0].coords["time"]) == n + 1  # MeegXer keeps the sample at tmax


def test_the_epochs_match_eeglab(validation: Recorder) -> None:
    got = np.stack([w.data[0] for w in epochs()])
    n = REF["times"].size
    validation.compare(got[..., :n], REF["epochs"], node="meegxer.nodes.epochs",
                       reference=REFERENCE, rtol=1e-12, atol=1e-20,
                       data=f"{ON}; the {n} samples both have")  # fmt: skip


def test_the_erp_matches_eeglab(validation: Recorder) -> None:
    probe = ErpProbe()
    for w in epochs():
        probe.tap(w)
    erp = probe.average()
    assert erp is not None and erp.coords["condition"] == ("1", "2")
    n = REF["times"].size
    for k, label in enumerate(("1", "2")):
        validation.compare(
            erp.data[0, k][:, :n], REF[f"erp_{label}"],
            node="meegxer.core.erp_probe (running mean)",
            reference="mean per type of the EEGLAB epochs (ERPLAB pop_averager)",
            data=f"{ON}; {probe.counts[label]} epochs of type {label}",
            rtol=1e-12, atol=1e-20)  # fmt: skip
