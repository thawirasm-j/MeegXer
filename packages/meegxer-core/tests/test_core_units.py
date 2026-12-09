"""A signal's unit (decided 2026-12-09): a strip that takes channels out of
volts says so in ``SignalInfo.ch_units``; the unit travels with the data (the
offline cache, the display) and the files write such channels as misc, with
the unit where the format has a field for it."""

from __future__ import annotations

from pathlib import Path

import mne
import numpy as np
import pytest

from meegxer.core.block import Block, ChannelMismatchError, SignalInfo
from meegxer.core.cache import CachedOutput, DirectoryCache
from meegxer.core.display import DisplayFrame, Envelope, decode_frame, encode_frame
from meegxer.core.sinks import make_raw, write_raw

LABELS = ("Fz", "Cz", "EOG1")
UNITS = ("V^2", "V", "1")
INFO = SignalInfo(LABELS, 100.0, ch_types=("eeg", "eeg", "eog"), ch_units=UNITS)


def test_units_are_per_channel_and_volts_unless_said() -> None:
    plain = SignalInfo(LABELS, 100.0)
    assert plain.ch_units == () and plain.unit(0) == "V" and plain.in_volts(2)
    assert [INFO.unit(i) for i in range(3)] == list(UNITS)
    assert not INFO.in_volts(0) and INFO.in_volts(1)
    # all in volts is the same signal as no units given
    assert SignalInfo(LABELS, 100.0, ch_units=("V",) * 3) == plain
    assert plain != INFO  # a changed unit is a different stream
    assert INFO.subset(["EOG1", "Fz"]).ch_units == ("1", "V^2")
    assert INFO.subset(["Cz"]).ch_units == ()
    with pytest.raises(ChannelMismatchError, match="ch_units"):
        SignalInfo(LABELS, 100.0, ch_units=("V^2",))
    with pytest.raises(ValueError, match="non-empty"):
        SignalInfo(LABELS, 100.0, ch_units=("V", "", "V"))


def test_the_display_frame_carries_them() -> None:
    env = Envelope(0, 2, np.zeros((3, 4)), np.ones((3, 4)))
    frame = decode_frame(encode_frame(DisplayFrame("p", 1, LABELS, 100.0, env,
                                                   ch_units=UNITS)))  # fmt: skip
    assert isinstance(frame, DisplayFrame) and frame.ch_units == UNITS
    parts = encode_frame(DisplayFrame("p", 1, LABELS, 100.0, env))
    assert b"ch_units" not in parts[1]  # volts: nothing added


def test_the_offline_cache_keeps_them(tmp_path: Path) -> None:
    cache = DirectoryCache(tmp_path)
    block = Block(np.zeros((3, 5)), INFO, 0, 0.0)
    cache.put("k", CachedOutput(block))
    got = cache.get("k")
    assert got is not None and got.block.info.ch_units == UNITS


def test_files_write_them_as_misc_with_the_unit(tmp_path: Path) -> None:
    """Values as they are; the type misc (no reader takes them for EEG); EDF's
    physical dimension the unit (MNE writes a misc channel with none)."""
    data = np.array([[4e-10, 1e-10, 9e-10, 0.0], [1e-5, -1e-5, 2e-5, 0.0],
                     [1.5, -0.5, 2.0, 0.0]])  # fmt: skip
    header = {"ch_labels": list(LABELS), "sfreq": 100.0, "bads": [],
              "ch_units": list(UNITS)}  # fmt: skip
    raw = make_raw(data, header, ["eeg", "eeg", "eog"])
    assert raw.get_channel_types() == ["misc", "eeg", "misc"]
    np.testing.assert_array_equal(raw.get_data(), data)
    path = tmp_path / "out.edf"
    write_raw(path, "edf", np.tile(data, 50), header, overwrite=False)
    import edfio

    dims = {s.label: s.physical_dimension for s in edfio.read_edf(path).signals}
    assert dims == {"Fz": "V^2", "Cz": "uV", "EOG1": "1"}
    back = mne.io.read_raw_edf(path, verbose="error")
    np.testing.assert_allclose(back.get_data()[2, :4], data[2], atol=1e-3)
    # a .set (no unit field): the type
    set_path = tmp_path / "out.set"
    write_raw(set_path, "eeglab", np.tile(data, 50), header, overwrite=False)
    assert mne.io.read_raw_eeglab(set_path, verbose="error").n_times == 200


def test_bids_channels_tsv_types_follow_them() -> None:
    from meegxer.core.bids_out import _bids_types

    assert _bids_types(INFO) == ["MISC", "EEG", "MISC"]
    assert _bids_types(SignalInfo(LABELS, 100.0, ch_types=("eeg", "eeg", "eog"))
                       ) == ["EEG", "EEG", "EOG"]  # fmt: skip


def test_a_0_4_frame_still_reads_as_volts() -> None:
    import json

    env = Envelope(0, 2, np.zeros((3, 4)), np.ones((3, 4)))
    parts = encode_frame(DisplayFrame("p", 1, LABELS, 100.0, env))
    header = json.loads(parts[1])
    header["protocol"] = "meegxer.display/0.4"
    frame = decode_frame([parts[0], json.dumps(header).encode(), parts[2]])
    assert isinstance(frame, DisplayFrame) and frame.ch_units == ()
