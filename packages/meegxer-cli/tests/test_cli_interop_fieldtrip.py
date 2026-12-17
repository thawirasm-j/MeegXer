"""Interoperability (M12.4): FieldTrip reads MeegXer's outputs.

FieldTrip runs in the Octave image (GNU Octave; docs/OCTAVE.md), pinned like
an EEGLAB plugin (decided 2026-12-17: ``meegxer-plugin octave build --with
fieldtrip``), in the sandbox every Octave script runs in. Its own readers
(``ft_read_header``, ``ft_read_data``, ``ft_read_event``) read a recording
MeegXer wrote as ``.set`` (with events, and without), an epoched ``.set``, and
the ``.set`` of a BIDS derivative; what they read is compared with the
recording. FieldTrip reads BIDS sidecars and ``events.tsv`` through MATLAB's
``readtable``, which GNU Octave lacks, so here it reads the derivative's data
file without them (``readbids`` off).

The tests run only when ``MEEGXER_TEST_OCTAVE_IMAGE`` names an image built with
FieldTrip (CI's plugins job builds ``meegxer-octave:ci`` with it).
"""

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import mne
import mne_bids
import numpy as np
import pytest
from typer.testing import CliRunner

from meegxer.cli import app
from meegxer.core.manifest import SPEC_VERSION

IMAGE = os.environ.get("MEEGXER_TEST_OCTAVE_IMAGE", "")
pytestmark = pytest.mark.skipif(
    not IMAGE, reason="set MEEGXER_TEST_OCTAVE_IMAGE to an image built with fieldtrip"
)
CHANNELS = ["Fp1", "Fz", "Cz", "Pz", "O1", "VEOG"]
SFREQ = 250.0
ONSETS = np.arange(2.0, 28.0, 2.0)
LABELS = ["go" if k % 2 == 0 else "stop" for k in range(len(ONSETS))]

READ = r"""
addpath /opt/eeglab/plugins/fieldtrip; ft_defaults;
files = strsplit(fileread('/data/files.txt'), "\n");
for i = 1:numel(files)
  f = strtrim(files{i});
  if isempty(f) continue; endif
  hdr = ft_read_header(f, 'readbids', 'no');
  dat = ft_read_data(f, 'header', hdr);
  evt = ft_read_event(f, 'header', hdr, 'readbids', 'no');
  marks = evt(strcmp({evt.type}, 'trigger'));
  r = struct('file', f, 'fs', hdr.Fs, 'labels', {hdr.label'}, ...
             'nsamples', hdr.nSamples, 'ntrials', hdr.nTrials, ...
             'presamples', hdr.nSamplesPre, 'types', {hdr.chantype'}, ...
             'units', {hdr.chanunit'}, 'sums', sum(sum(dat, 3), 2)', ...
             'values', {{marks.value}}, 'samples', [marks.sample], ...
             'trials', sum(strcmp({evt.type}, 'trial')));
  printf("%s\n", jsonencode(r));
endfor
# MeegXer's contains.m (FieldTrip's ft_senstype calls it with two cell arrays)
printf("%s\n", jsonencode(struct('contains', ...
  {{contains({'Lbx', 'Fz', 'aRy'}, {'bx', 'R'}), contains('Fz', 'z'), ...
    contains({'AB'}, 'b', 'IgnoreCase', true)}})));
"""


def needs_fieldtrip() -> None:
    from meegxer.plugins import octave_image

    if "fieldtrip" not in octave_image.image_plugins(IMAGE):
        pytest.skip(f"{IMAGE} has no FieldTrip: build it --with fieldtrip")


def recording(root: Path) -> mne_bids.BIDSPath:
    """A raw EEG-BIDS recording: five placed EEG channels and an unplaced EOG,
    go/stop events every 2 s."""
    info = mne.create_info(CHANNELS, SFREQ, ["eeg"] * 5 + ["eog"])
    data = np.random.default_rng(7).standard_normal((6, int(SFREQ) * 30)) * 1e-5
    raw = mne.io.RawArray(data, info, verbose="error")
    raw.set_montage("colin27_1020", on_missing="ignore")
    raw.set_annotations(mne.Annotations(ONSETS, 0.0, LABELS))
    raw.info["line_freq"] = 50
    path = mne_bids.BIDSPath(root=root, subject="01", task="flanker",
                             datatype="eeg")  # fmt: skip
    mne_bids.write_raw_bids(raw, path, format="EDF", allow_preload=True,
                            verbose="error")  # fmt: skip
    return path


def pipeline(path: Path, nodes: list[dict[str, Any]]) -> Path:
    path.write_text(json.dumps({"spec_version": SPEC_VERSION, "nodes": [
        {"id": "input", "node": "meegxer.core.synthetic"},
        {"id": "hp", "node": "meegxer.nodes.iir_filter",
         "params": {"kind": "highpass", "low": 1.0}}, *nodes]}))  # fmt: skip
    return path


def run(*args: str) -> None:
    result = CliRunner().invoke(app, ["run", *args])
    assert result.exit_code == 0, result.output


@pytest.fixture(scope="module")
def outputs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """What MeegXer wrote: a recording as ``.set`` with events and without (no
    channel placed), its epochs as ``.set``, and a BIDS derivative."""
    needs_fieldtrip()
    tmp = tmp_path_factory.mktemp("fieldtrip")
    raw_path = recording(tmp / "ds")
    edf = raw_path.fpath
    quiet = tmp / "quiet.edf"
    plain = mne.io.read_raw_edf(edf, preload=True, verbose="error")
    plain.set_annotations(None)
    mne.export.export_raw(quiet, plain, fmt="edf", verbose="error")

    run(str(pipeline(tmp / "set.json", [])), "-i", str(edf), "-o", str(tmp / "out.set"))
    run(str(pipeline(tmp / "set.json", [])), "-i", str(quiet), "-o",
        str(tmp / "quiet.set"))  # fmt: skip
    epochs = pipeline(tmp / "epochs.json", [
        {"id": "ep", "node": "meegxer.nodes.epochs",
         "params": {"tmin": -0.2, "tmax": 0.8}},
        {"id": "w", "node": "meegxer.core.epochs_writer", "input": "ep:epochs",
         "params": {"path": str(tmp / "out_epo.set")}}])  # fmt: skip
    run(str(epochs), "-i", str(edf))
    bids = pipeline(
        tmp / "bids.json", [{"id": "out", "node": "meegxer.core.bids_writer"}]
    )
    run(str(bids), "--bids", str(tmp / "ds"))
    return tmp


def fieldtrip(folder: Path, files: list[str]) -> list[dict[str, Any]]:
    """What FieldTrip reads from ``files`` (relative to ``folder``), in the
    sandboxed Octave image, ``folder`` mounted read-only."""
    from meegxer.plugins import octave_image

    (folder / "files.txt").write_text("\n".join(f"/data/{f}" for f in files))
    (folder / "ft_read.m").write_text(READ)
    for path in [folder, *folder.rglob("*")]:  # the image's user is not ours
        path.chmod(0o755 if path.is_dir() else 0o644)
    *engine, tag = octave_image.sandbox(IMAGE)
    command = [*engine, "-v", f"{folder}:/data:ro", tag, "octave-cli", "--no-gui",
               "--quiet", "--norc", "--no-history", "--path", "/app",
               "--eval", "run('/data/ft_read.m')"]  # fmt: skip
    done = subprocess.run(command, capture_output=True, text=True, timeout=600)
    found = [json.loads(line) for line in done.stdout.splitlines()
             if line.startswith("{")]  # fmt: skip
    assert done.returncode == 0 and len(found) == len(files) + 1, (
        done.stdout[-2000:] + done.stderr[-2000:]
    )
    return found


def as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


def test_fieldtrip_reads_meegxer_outputs(outputs: Path) -> None:
    derivative = ("ds/derivatives/meegxer/sub-01/eeg/"
                  "sub-01_task-flanker_desc-clean_eeg.set")  # fmt: skip
    files = ["out.set", "quiet.set", "out_epo.set", derivative]
    *found, check = fieldtrip(outputs, files)
    read = dict(zip(files, found, strict=True))
    samples = [round(t * SFREQ) + 1 for t in ONSETS]  # 1-based, as EEGLAB

    for name in ("out.set", "quiet.set", derivative):
        got = read[name]
        assert got["fs"] == SFREQ and got["labels"] == CHANNELS, name
        assert got["types"] == ["eeg"] * 5 + ["eog"], name
        assert got["units"][:5] == ["uV"] * 5, name  # EEGLAB stores microvolts
        assert got["nsamples"] == int(SFREQ) * 30 and got["ntrials"] == 1, name
        raw = mne.io.read_raw_eeglab(outputs / name, verbose="error")
        expected = raw.get_data().sum(axis=1) * 1e6
        np.testing.assert_allclose(got["sums"], expected, rtol=1e-4, atol=1e-2)
    for name in ("out.set", derivative):
        assert as_list(read[name]["values"]) == LABELS, name
        assert as_list(read[name]["samples"]) == samples, name
    assert read["quiet.set"]["values"] == []  # an empty event field: no events

    epochs = read["out_epo.set"]
    assert epochs["ntrials"] == len(ONSETS) == epochs["trials"]
    assert epochs["nsamples"] == int(SFREQ) + 1 and epochs["presamples"] == 50
    assert epochs["labels"] == CHANNELS
    read_back = mne.read_epochs_eeglab(outputs / "out_epo.set", verbose="error")
    expected = read_back.get_data().sum(axis=(0, 2)) * 1e6
    np.testing.assert_allclose(epochs["sums"], expected, rtol=1e-4, atol=1e-2)

    assert check["contains"] == [[True, False, True], True, True]
