"""Remove components (M12.3): the chosen components of the ICs rail's
decomposition removed from the signal, as EEGLAB's ``pop_subcomp``.

The references are ``pop_subcomp``, unmodified, run once in the pinned Octave
image (``tools/make_m12_subcomp_references.py``,
``tests/data/m12_ref_subcomp.npz``) in double precision, on the first 4 s of
the M6 recording: with its EEGLAB decomposition (18 components on 19
average-referenced channels, the data's rank), and with a square one on 18 of
the channels, so one channel is outside it. EEGLAB rebuilds the data from the
components it keeps (``icawinv(:, keep) * icaact(keep)``) and the strip
subtracts those it removes (``x - icawinv(:, r) * icaact(r)``, as MNE's
``ICA.apply`` and the ICA strip): the same wherever the decomposition spans the
data, as both of these do.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import mne
import numpy as np
import pytest

from meegxer.core.batch import BatchScheduler
from meegxer.core.block import Block, SignalInfo
from meegxer.core.conformance import check_blockwise_equivalence
from meegxer.core.eeglab_ica import (
    Decomposition,
    decomposition_for,
    parse_components,
    read_decomposition,
    write_decomposition,
)
from meegxer.core.graph import Graph
from meegxer.core.manifest import SPEC_VERSION
from meegxer.core.probes import MemoryProbe
from meegxer.core.registry import Registry
from meegxer.core.stage import Stage
from meegxer.core.validation import Recorder
from meegxer.nodes.ica import ICAClean, RemoveComponents, component_names, rejected

DATA = Path(__file__).resolve().parents[3] / "tests" / "data"
REC = np.load(DATA / "m6_ica.npz")
REF = np.load(DATA / "m12_ref_subcomp.npz")
LABELS = tuple(str(s) for s in REC["labels"])
SFREQ = float(REC["sfreq"])
N = int(float(REF["seconds"]) * SFREQ)
X = REC["data"][:, :N].astype(np.float64)
REMOVED = ", ".join(str(int(k)) for k in REF["removed"])  # "2, 5, 9"
REFERENCE = "EEGLAB pop_subcomp"
ON = f"m6 EEG, 19 ch, {SFREQ:g} Hz, the first {N} samples; components {REMOVED} removed"


def rail(w: np.ndarray, channels: int) -> Block:
    """The ICs rail as the input writes it: ``w @ x`` (x in volts)."""
    names = component_names(w.shape[0])
    return Block(w @ X[:channels], SignalInfo(names, SFREQ), 0, 0.0)


def remove(w: np.ndarray, channels: int, components: str = REMOVED) -> np.ndarray:
    strip = RemoveComponents()
    params = {"components": components}
    block = Block(X, SignalInfo(LABELS, SFREQ), 0, 0.0)
    model = strip.fit_rails(block, params, {"ics": rail(w, channels)})
    out = strip.transform_rails(block, model, None, params, {"ics": rail(w, channels)})
    assert isinstance(out.block, Block)
    return out.block.data


def test_against_eeglab_with_the_recordings_decomposition(validation: Recorder) -> None:
    got = remove(REF["w_rank"], 19)
    validation.compare(got, REF["rank"], node="meegxer.nodes.remove_components",
                       reference=REFERENCE, rtol=1e-6, atol=1e-12,
                       data=f"{ON}; EEGLAB's decomposition, 18 components on "
                       "19 average-referenced channels")  # fmt: skip


def test_against_eeglab_with_a_channel_outside_it(validation: Recorder) -> None:
    got = remove(REF["w_square"], 18)
    validation.compare(got, REF["square"], node="meegxer.nodes.remove_components",
                       reference=REFERENCE, rtol=1e-9, atol=1e-13,
                       data=f"{ON}; a square decomposition of channels "
                       "1-18")  # fmt: skip
    np.testing.assert_array_equal(got[18], X[18])  # outside it: unchanged


def test_the_model_finds_the_decompositions_channels() -> None:
    strip = RemoveComponents()
    block = Block(X, SignalInfo(LABELS, SFREQ), 0, 0.0)
    model = strip.fit_rails(block, {"components": "2"},
                            {"ics": rail(REF["w_square"], 18)})  # fmt: skip
    assert model["channels"] == list(LABELS[:18])
    winv = np.asarray(model["winv"])  # EEGLAB's icawinv
    np.testing.assert_allclose(winv, np.linalg.pinv(REF["w_square"]), rtol=1e-6,
                               atol=1e-12)  # fmt: skip
    assert strip.describe_model(model, {"components": "IC02, 5"}) == {
        "components": "18",
        "channels": "18",
        "removed": "IC02, IC05",
    }


def test_which_components_is_a_live_setting() -> None:
    """Changing the components needs no refit: the model is the whole
    decomposition."""
    strip = RemoveComponents()
    block = Block(X, SignalInfo(LABELS, SFREQ), 0, 0.0)
    w = REF["w_square"]
    model = strip.fit_rails(block, {"components": ""}, {"ics": rail(w, 18)})
    out = strip.transform(block, model, None, {"components": ""})
    assert out.block is block  # none: the signal goes on unchanged
    assert "components" in RemoveComponents.manifest.live_params
    again = strip.transform(block, model, None, {"components": REMOVED})
    assert isinstance(again.block, Block)
    np.testing.assert_allclose(again.block.data, REF["square"], rtol=1e-9, atol=1e-13)


def test_block_by_block_as_on_the_whole() -> None:
    """Acceptance test 1: a fixed spatial filter, the same in any blocks."""
    block = Block(X, SignalInfo(LABELS, SFREQ), 0, 0.0)
    ics = {"ics": rail(REF["w_rank"], 19)}
    check_blockwise_equivalence(RemoveComponents(), block, {"components": REMOVED},
                                rails=ics)  # fmt: skip


@pytest.mark.parametrize("text, message", [
    ("0", "not a component number"), ("IC", "not a component number"),
    ("x3", "not a component number"), ("19", "there is no component 19"),
])  # fmt: skip
def test_component_numbers_are_checked(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_components(text, 18)


def test_component_numbers() -> None:
    assert parse_components("IC05, 2; 5,,ic09 ") == [1, 4, 8]
    assert parse_components("") == []


# --- through a run: an EEGLAB file's own decomposition starts the ICs rail ---


def write_set(path: Path) -> Path:
    info = mne.create_info(list(LABELS), SFREQ, "eeg")
    mne.io.RawArray(X, info, verbose="error").export(path, fmt="eeglab",
                                                     verbose="error")  # fmt: skip
    w = REF["w_rank"]
    write_decomposition(path, Decomposition(LABELS, w, np.linalg.pinv(w)), LABELS)
    return path


def run(tmp_path: Path, *strips: dict[str, Any]) -> tuple[Graph, Any, Path]:
    out = tmp_path / "out.set"
    graph = Graph.from_dict({"spec_version": SPEC_VERSION, "nodes": [
        {"id": "input", "node": "meegxer.core.file",
         "params": {"path": str(write_set(tmp_path / "rec.set"))}},
        *strips,
        {"id": "set", "node": "meegxer.core.set_writer", "params": {"path": str(out)}},
    ]}, Registry.from_entry_points())  # fmt: skip
    return graph, BatchScheduler(block_size=300).run(graph), out


REMOVE_STRIP = {"id": "rc1", "node": "meegxer.nodes.remove_components",
                "params": {"components": REMOVED}}  # fmt: skip


def test_through_a_run_as_mne_applies_the_files_ica(
    tmp_path: Path, validation: Recorder
) -> None:
    graph, result, out = run(tmp_path, REMOVE_STRIP)
    got = mne.io.read_raw_eeglab(out, preload=True, verbose="error").get_data()
    raw = mne.io.read_raw_eeglab(tmp_path / "rec.set", preload=True, verbose="error")
    ica = mne.preprocessing.read_ica_eeglab(str(tmp_path / "rec.set"), verbose="error")
    removed = [int(k) - 1 for k in REF["removed"]]
    ica.apply(raw, exclude=removed, verbose="error")
    validation.compare(got, raw.get_data(), node="meegxer.nodes.remove_components",
                       reference="MNE ICA.apply(exclude) of the file's decomposition",
                       rtol=1e-6, atol=1e-12,
                       data=f"{ON}; a .set with EEGLAB's decomposition, run in "
                       "300-sample blocks, written as .set")  # fmt: skip
    # the .set written keeps the components left, as after pop_subcomp (rows
    # of icaweights, columns of icawinv; MNE then reads icawinv)
    dec = read_decomposition(out)
    assert dec is not None and dec.n_components == 18 - len(removed)
    keep = [k for k in range(18) if k not in removed]
    np.testing.assert_allclose(dec.winv, np.linalg.pinv(REF["w_rank"])[:, keep],
                               rtol=1e-4, atol=1e-9)  # fmt: skip
    assert "set: stored the ICA decomposition (15 components)" in result.notes
    # an MNE ICA file keeps them all, those removed marked excluded
    mne_dec, _ = decomposition_for(graph, "set", drop_removed=False)
    assert mne_dec is not None and mne_dec.excluded == tuple(removed)


def test_an_offline_run_reports_the_writers_note(tmp_path: Path) -> None:
    """The window's offline run (the daemon's job) carries the strips' notes
    in its status, as ``meegxer run`` prints them ("note: …")."""
    from meegxer.core.offline import OfflineJob

    graph = Graph.from_dict({"spec_version": SPEC_VERSION, "nodes": [
        {"id": "input", "node": "meegxer.core.file",
         "params": {"path": str(write_set(tmp_path / "rec.set"))}},
        REMOVE_STRIP,
        {"id": "set", "node": "meegxer.core.set_writer",
         "params": {"path": str(tmp_path / "out.set")}},
    ]}, Registry.from_entry_points())  # fmt: skip
    job = OfflineJob(graph, folder=tmp_path / "job")
    job.start()
    job.join(60)
    assert job.state == "done", job.error
    assert "set: stored the ICA decomposition (15 components)" in job.status()["notes"]


def test_eog_channels_in_the_decomposition_are_cleaned_too(tmp_path: Path) -> None:
    """EEGLAB decomposes any channel it is given (ERP CORE: the EOG
    electrodes too); the strip sees every channel type."""
    eog = {lb: {"type": "eog"} for lb in LABELS[:2]}
    graph = Graph.from_dict({"spec_version": SPEC_VERSION, "nodes": [
        {"id": "input", "node": "meegxer.core.file",
         "params": {"path": str(write_set(tmp_path / "rec.set"))},
         "recording": {"channels": eog}},
        REMOVE_STRIP,
        {"id": "tap", "node": "meegxer.core.probe", "params": {"keep_seconds": 0}},
    ]}, Registry.from_entry_points())  # fmt: skip
    BatchScheduler(block_size=300).run(graph)
    probe = graph["tap"].impl
    assert isinstance(probe, MemoryProbe)
    out = probe.signal()
    assert out.info.ch_types[:3] == ("eog", "eog", "eeg")
    stage = graph["rc1"].impl
    assert isinstance(stage, Stage) and stage.model is not None
    assert stage.model.data["channels"] == list(LABELS)
    raw = mne.io.read_raw_eeglab(tmp_path / "rec.set", preload=True, verbose="error")
    ica = mne.preprocessing.read_ica_eeglab(str(tmp_path / "rec.set"), verbose="error")
    ica.apply(raw, exclude=[int(k) - 1 for k in REF["removed"]], verbose="error")
    np.testing.assert_allclose(out.data, raw.get_data(), rtol=1e-6, atol=1e-12)


def test_a_filter_between_the_rail_and_the_strip_is_refused(tmp_path: Path) -> None:
    high = {"id": "hp1", "node": "meegxer.nodes.iir_filter_zerophase",
            "params": {"kind": "highpass", "low": 5.0}}  # fmt: skip
    with pytest.raises(Exception, match="not a spatial filter"):
        run(tmp_path, high, REMOVE_STRIP)


def test_without_a_decomposition_it_says_what_it_needs(tmp_path: Path) -> None:
    plain = tmp_path / "plain.set"
    info = mne.create_info(list(LABELS), SFREQ, "eeg")
    mne.io.RawArray(X, info, verbose="error").export(plain, fmt="eeglab",
                                                     verbose="error")  # fmt: skip
    graph = Graph.from_dict({"spec_version": SPEC_VERSION, "nodes": [
        {"id": "input", "node": "meegxer.core.file", "params": {"path": str(plain)}},
        REMOVE_STRIP,
    ]}, Registry.from_entry_points())  # fmt: skip
    with pytest.raises(
        Exception, match="rc1 reads the 'ics' rail, but input wrote nothing on it"
    ):
        BatchScheduler(block_size=300).run(graph)


# --- after an ICA strip: its decomposition, components chosen here ---


def test_after_an_ica_strip_as_the_strip_removes_them() -> None:
    """ICA strip (classes off: it removes nothing) then Remove components with
    the components ICLabel would have removed: the ICA strip's own output."""
    rec = Block(REC["data"].astype(np.float64),
                SignalInfo(LABELS, SFREQ, "m6", positions=tuple(
                    tuple(p) for p in REC["positions"])), 0, 0.0)  # fmt: skip
    ica = Stage(ICAClean())
    ica.fit(rec, "m6")
    assert ica.model is not None
    drop = rejected(ica.model.data, ica.params)
    assert drop  # the recording's eye and muscle components
    removed = ica.transform(rec, "m6").block
    off = {
        f"reject_{c}": False
        for c in ("eye", "muscle", "heart", "line_noise", "channel_noise")
    }
    ica.set_params(**off)
    kept = ica.transform(rec, "m6")
    assert kept.block is rec  # nothing removed: the rail is exact
    strip = RemoveComponents()
    params = {"components": ", ".join(str(k + 1) for k in drop)}
    model = strip.fit_rails(rec, params, kept.rails)
    out = strip.transform(rec, model, None, params)
    assert isinstance(out.block, Block) and isinstance(removed, Block)
    np.testing.assert_allclose(out.block.data, removed.data, rtol=1e-6, atol=1e-12)
    # after an ICA strip that removed components itself: refused, saying so
    ica.set_params(**dict.fromkeys(off, True))
    after = ica.transform(rec, "m6")
    assert isinstance(after.block, Block)
    with pytest.raises(ValueError, match="removed components itself"):
        strip.fit_rails(after.block, params, after.rails)
