"""The resting-state replication tool (M12.3, ds004148), on made-up data.

Nothing of ds004148 is used here (the tool fetches it when it runs): a small
local copy with its file names and layout holds five made-up people, eyes
open (little alpha) and closed (more), each recording written as the raw
BrainVision file and as the authors' preprocessed ``.set`` (the same
signal, referenced to FCz as theirs are), with a made-up ``Rhythm.mat``. The
test checks the tool's plumbing: MeegXer's run and the reference agree on
each person's eyes-closed minus eyes-open alpha, and the report's checks
pass. A sixth person's preprocessed file is cut short, as three of theirs
are on OpenNeuro: that person is listed and left out, and the run passes.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import mne
import numpy as np
from scipy.io import savemat

ROOT = Path(__file__).resolve().parents[1]
LABELS = ["Fz", "Cz", "Pz", "Oz", "C3", "C4", "Cpz"]  # their "Cpz", raw "CPz"
FS = 500.0
SECONDS = 300.0


def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "resting_replication", ROOT / "tools" / "resting_replication.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def signal(person: int, state: str) -> np.ndarray:
    """Pink-ish noise per channel plus a 10 Hz rhythm, strongest at the
    back; eyes closed has 3 times the alpha amplitude. Volts."""
    rng = np.random.default_rng(100 * person + (state == "EC"))
    n = int(SECONDS * FS)
    t = np.arange(n) / FS
    noise = np.cumsum(rng.standard_normal((len(LABELS), n)), axis=1)
    noise -= noise.mean(axis=1, keepdims=True)
    noise = noise * 0.02 + rng.standard_normal((len(LABELS), n))
    weight = np.array([0.4, 0.6, 1.0, 1.2, 0.5, 0.5, 0.8])[:, None]
    gain = 3.0 if state == "EC" else 1.0
    alpha = gain * weight * np.sin(2 * np.pi * 10.0 * t + rng.uniform(0, 6.28))
    return (noise + 4.0 * alpha) * 1e-6


def write_brainvision(stem: Path, data: np.ndarray) -> None:
    """A minimal BrainVision recording (float32, microvolts)."""
    stem.parent.mkdir(parents=True, exist_ok=True)
    name = stem.name
    raw_names = [c if c != "Cpz" else "CPz" for c in LABELS]
    chans = "\n".join(f"Ch{i + 1}={c},,1,µV" for i, c in enumerate(raw_names))
    stem.with_suffix(".vhdr").write_text(
        "Brain Vision Data Exchange Header File Version 1.0\n\n[Common Infos]\n"
        f"Codepage=UTF-8\nDataFile={name}.eeg\nMarkerFile={name}.vmrk\n"
        "DataFormat=BINARY\nDataOrientation=MULTIPLEXED\n"
        f"NumberOfChannels={len(LABELS)}\nSamplingInterval={1e6 / FS:g}\n\n"
        "[Binary Infos]\nBinaryFormat=IEEE_FLOAT_32\n\n[Channel Infos]\n"
        f"{chans}\n",
        encoding="utf-8",
    )
    stem.with_suffix(".vmrk").write_text(
        "Brain Vision Data Exchange Marker File, Version 1.0\n\n[Common Infos]\n"
        f"Codepage=UTF-8\nDataFile={name}.eeg\n\n[Marker Infos]\n"
        "Mk1=New Segment,,1,1,0\n",
        encoding="utf-8",
    )
    (data.T * 1e6).astype("<f4").tofile(stem.with_suffix(".eeg"))


def dataset(root: Path, module: ModuleType, people: list[str]) -> None:
    info = mne.create_info(LABELS, FS, "eeg")
    for s in people:
        for state in ("EO", "EC"):
            data = signal(int(s), state)
            write_brainvision(root / module.recording(s, 1, state), data)
            theirs = root / module.preprocessed(s, 1, state).replace("%20", " ")
            theirs.parent.mkdir(parents=True, exist_ok=True)
            raw = mne.io.RawArray(data, info, verbose=False)
            raw.set_montage("colin27_1005", match_case=False, on_missing="ignore")
            mne.export.export_raw(theirs, raw, fmt="eeglab", verbose=False)
    derivatives = root / "derivatives" / "preprocessed data"
    rng = np.random.default_rng(0)
    savemat(derivatives / "Rhythm.mat",
            {"Rhythm": rng.normal(size=(len(LABELS), 5, 3, 60, 7))})  # fmt: skip
    locs = np.zeros((len(LABELS),), dtype=[("labels", object)])
    locs["labels"] = LABELS
    savemat(derivatives / "chanlocs62.mat", {"chanlocs": locs})


def result(cache: Path, subject: str, state: str) -> Path:
    return cache / "results" / f"sub-{subject}_ses-1_{state}.json"


def test_the_tool_measures_each_recording_and_checks_the_group(
    tmp_path: Path,
) -> None:
    module = tool()
    people = ["01", "02", "03", "04", "05"]
    data, cache = tmp_path / "ds004148", tmp_path / "cache"
    dataset(data, module, [*people, "06"])
    cut = data / module.preprocessed("06", 1, "EO").replace("%20", " ")
    cut.write_bytes(cut.read_bytes()[: cut.stat().st_size // 2])
    out = tmp_path / "report.md"
    args = ["--data", str(data), "--cache", str(cache), "--subjects", "1,2,3,4,5,6",
            "--sessions", "1"]  # fmt: skip
    code = module.main([*args, "-o", str(out)])
    text = out.read_text(encoding="utf-8")
    assert "Not measured" not in text, text
    for s in people:
        diffs = {}
        for who in ("ours", "theirs"):
            closed, opened = (
                json.loads(result(cache, s, st).read_text("utf-8"))[who]
                for st in ("EC", "EO")
            )
            pz = [c.upper() for c in closed["channels"]].index("PZ")
            diffs[who] = closed["bands"]["alpha"][pz] - opened["bands"]["alpha"][pz]
        # three times the amplitude of a 10 Hz sine, averaged in dB over the
        # 8-13 Hz bins: clearly above zero, and the same both ways
        assert diffs["ours"] > 1.0
        assert abs(diffs["ours"] - diffs["theirs"]) < 0.5, diffs
    for row in ("eyes open lower", "within the reference's 95% CI",
                "per person", "eyes-closed alpha topography"):  # fmt: skip
        assert row in text
    assert "Their table (Rhythm.mat), not judged" in text
    assert "## Not compared: their file unreadable" in text
    assert "- sub-06 session 1 EO: OSError" in text
    assert "| 06 | 1 |" not in text  # not in the per-person table
    assert json.loads(result(cache, "06", "EO").read_text("utf-8"))["ours"]
    assert code == 0, text
    # a second run reads the kept results and measures nothing again
    stamp = {p: p.stat().st_mtime for p in (cache / "results").iterdir()}
    assert module.main(args) == 0
    assert stamp == {p: p.stat().st_mtime for p in (cache / "results").iterdir()}
