"""Basic operations (CLAUDE.md, decided 2026-12-09): Channel maths."""

from __future__ import annotations

import numpy as np
import pytest

from meegxer.core.block import Block, ChannelMismatchError, SignalInfo
from meegxer.core.conformance import check_blockwise_equivalence
from meegxer.core.stage import Stage, signal_fingerprint
from meegxer.core.validation import Recorder
from meegxer.nodes.basic import ChannelMaths, parse_expressions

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
