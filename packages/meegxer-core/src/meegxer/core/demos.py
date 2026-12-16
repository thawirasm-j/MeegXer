"""Demos that need no amplifier or download: ``meegxer demo ssvep OUT``.

The SSVEP → keypress demo (M11's exit criterion, ``docs/dev/TESTING.md``) writes

- ``OUT/ssvep.edf``: a synthetic SSVEP recording. 24 trials, each 5 s looking
  at one of four targets flickering at 8, 10, 12 or 15 Hz (cue ``target_8`` …
  at its start), then 2 s of rest. The SSVEP (fundamental and 2nd harmonic)
  is on the occipital channels over background noise, at 250 Hz.
- ``OUT/ssvep_keys.json``: the SSVEP BCI template, reading this recording
  instead of an LSL amplifier. SSVEP detection (filter-bank CCA, detections
  on) feeds the keyboard strip (``ssvep_8=left``, ``ssvep_10=right``,
  ``ssvep_12=up``, ``ssvep_15=down``), and *Save as .set* writes
  ``OUT/ssvep_out.set`` (the cues and the detections).

The live run plays the file at its own rate, as if it were a stream; it is
not an LSL stream, so nothing else needs to run.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

CHANNELS = ["PO7", "PO3", "POz", "PO4", "PO8", "O1", "Oz", "O2", "Cz"]
SFREQ = 250.0
TARGETS = (8.0, 10.0, 12.0, 15.0)
TRIALS, LOOK, REST = 24, 5.0, 2.0


def ssvep_recording(path: Path, seed: int = 0) -> None:
    """Write the synthetic SSVEP recording to ``path`` (EDF)."""
    import mne
    import numpy as np

    rng = np.random.default_rng(seed)
    period = LOOK + REST
    n = int(TRIALS * period * SFREQ)
    t = np.arange(n) / SFREQ
    data = rng.standard_normal((len(CHANNELS), n)) * 5e-6
    order = rng.permutation(np.repeat(TARGETS, TRIALS // len(TARGETS)))
    onsets = []
    for k, freq in enumerate(order):
        onset = k * period + 1.0
        onsets.append(onset)
        span = slice(int(onset * SFREQ), int((onset + LOOK) * SFREQ))
        for ch, name in enumerate(CHANNELS):
            if name == "Cz":
                continue  # far from the visual cortex
            phase = rng.uniform(0, 2 * np.pi)
            wave = (np.sin(2 * np.pi * freq * t[span] + phase)
                    + 0.5 * np.sin(4 * np.pi * freq * t[span] + 2 * phase))  # fmt: skip
            data[ch, span] += 2e-6 * wave
    raw = mne.io.RawArray(data, mne.create_info(CHANNELS, SFREQ, "eeg"),
                          verbose="error")  # fmt: skip
    raw.set_montage("standard_1020", verbose="error")
    labels = [f"target_{f:g}" for f in order]
    raw.set_annotations(mne.Annotations(onsets, [LOOK] * TRIALS, labels))
    mne.export.export_raw(path, raw, fmt="edf", overwrite=True, verbose="error")


def ssvep_pipeline(out: Path) -> dict[str, Any]:
    """The SSVEP BCI template reading ``out/ssvep.edf``."""
    from meegxer.core.templates import template_pipeline

    spec = template_pipeline("ssvep_bci")
    nodes: list[dict[str, Any]] = spec["nodes"]
    nodes[0] = {"id": "input", "node": "meegxer.core.file",
                "params": {"path": str((out / "ssvep.edf").resolve())}}  # fmt: skip
    nodes.append({"id": "out", "node": "meegxer.core.set_writer", "input": "input",
                  "params": {"path": str((out / "ssvep_out.set").resolve()),
                             "overwrite": True}})  # fmt: skip
    return spec


def write_ssvep_demo(out: Path) -> tuple[Path, Path]:
    """Write the demo into ``out``; return (recording, pipeline)."""
    out.mkdir(parents=True, exist_ok=True)
    recording = out / "ssvep.edf"
    ssvep_recording(recording)
    pipeline = out / "ssvep_keys.json"
    pipeline.write_text(json.dumps(ssvep_pipeline(out), indent=2) + "\n",
                        encoding="utf-8")  # fmt: skip
    return recording, pipeline
