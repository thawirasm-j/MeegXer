"""Interoperability (M12.4): MeegXer's BIDS derivatives pass the BIDS
validator, and the HED annotations of the raw events reach them valid.

The validator is the BIDS project's own (the schema-based one, run with Deno;
it checks HED too): its tests run only when ``MEEGXER_TEST_BIDS_VALIDATOR``
names its command, e.g. ``deno run -A jsr:@bids/validator@3.1.1``. The HED
tests need hedtools (``uv sync --all-packages --group interop``). Both are in
CI's Interoperability job.
"""

import csv
import io
import json
import os
import shlex
import shutil
import subprocess
from pathlib import Path

import mne
import mne_bids
import numpy as np
import pytest
from typer.testing import CliRunner

from meegxer.cli import app
from meegxer.core.manifest import SPEC_VERSION

VALIDATOR = os.environ.get("MEEGXER_TEST_BIDS_VALIDATOR", "")
needs_validator = pytest.mark.skipif(
    not VALIDATOR, reason="set MEEGXER_TEST_BIDS_VALIDATOR to the validator command"
)
HED = {"go": "Sensory-event, Visual-presentation, (Agent-action, Press)",
       "stop": "Sensory-event, Auditory-presentation"}  # fmt: skip
CHANNELS = ["Fp1", "Fz", "Cz", "Pz", "O1", "VEOG"]


def dataset(root: Path, subjects: tuple[str, ...]) -> Path:
    """A raw EEG-BIDS dataset with events, positions and a line frequency, its
    events annotated in HED: a HED column, and trial_type's HED map in each
    recording's events.json (HED schema 8.4.0)."""
    for i, subject in enumerate(subjects):
        info = mne.create_info(CHANNELS, 250.0, ["eeg"] * 5 + ["eog"])
        data = np.random.default_rng(i).standard_normal((6, 250 * 30)) * 1e-5
        raw = mne.io.RawArray(data, info, verbose="error")
        raw.set_montage("colin27_1020", on_missing="ignore")
        onsets = np.arange(2.0, 28.0, 2.0)
        labels = ["go" if k % 2 else "stop" for k in range(len(onsets))]
        raw.set_annotations(mne.Annotations(onsets, 0.0, labels))
        raw.info["line_freq"] = 50
        path = mne_bids.BIDSPath(root=root, subject=subject, task="flanker",
                                 datatype="eeg")  # fmt: skip
        mne_bids.write_raw_bids(raw, path, format="EDF", allow_preload=True,
                                verbose="error")  # fmt: skip
        annotate(path.copy().update(suffix="events", extension=".tsv").fpath)
    description = root / "dataset_description.json"
    data = json.loads(description.read_text())
    description.write_text(json.dumps({**data, "HEDVersion": "8.4.0"}))
    return root


def annotate(events: Path) -> None:
    with events.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh, delimiter="\t"))
    with events.open("w", encoding="utf-8", newline="") as fh:
        out = csv.DictWriter(fh, [*rows[0], "HED"], delimiter="\t")
        out.writeheader()
        out.writerows({**r, "HED": HED[r["trial_type"]]} for r in rows)
    sidecar = events.with_suffix(".json")
    data = json.loads(sidecar.read_text())
    data["trial_type"]["HED"] = {"go": "Experimental-stimulus",
                                 "stop": "Experimental-stimulus"}  # fmt: skip
    sidecar.write_text(json.dumps(data))


def pipeline(path: Path) -> Path:
    """Every BIDS writer: the cleaned recording, epochs and ERPs, features."""
    path.write_text(json.dumps({"spec_version": SPEC_VERSION, "nodes": [
        {"id": "input", "node": "meegxer.core.synthetic"},
        {"id": "hp", "node": "meegxer.nodes.iir_filter",
         "params": {"kind": "highpass", "low": 1.0}},
        {"id": "out", "node": "meegxer.core.bids_writer"},
        {"id": "bp", "node": "meegxer.nodes.band_power"},
        {"id": "feat", "node": "meegxer.core.bids_features"},
        {"id": "ep", "node": "meegxer.nodes.epochs", "input": "hp",
         "params": {"tmin": -0.2, "tmax": 0.8}},
        {"id": "erp", "node": "meegxer.core.bids_epochs", "input": "ep:epochs"},
    ]}))  # fmt: skip
    return path


def validate(folder: Path, out: Path) -> list[dict[str, str]]:
    """The validator's issues for one dataset folder (its ``--recursive``
    leaves the derivatives unchecked, so they are given as the dataset)."""
    command = [*shlex.split(VALIDATOR), str(folder), "--max-rows", "-1",
               "--format", "json", "--outfile", str(out)]  # fmt: skip
    done = subprocess.run(command, capture_output=True, text=True, timeout=600)
    assert out.is_file(), done.stdout + done.stderr
    issues: list[dict[str, str]] = json.loads(out.read_text())["issues"]["issues"]
    return issues


def errors(issues: list[dict[str, str]]) -> list[dict[str, str]]:
    return [i for i in issues if i["severity"] == "error"]


@pytest.fixture(scope="module")
def derivatives(tmp_path_factory: pytest.TempPathFactory) -> Path:
    tmp = tmp_path_factory.mktemp("interop")
    root = dataset(tmp / "ds", ("01", "02"))
    result = CliRunner().invoke(
        app, ["run", str(pipeline(tmp / "p.json")), "--bids", str(root)]
    )
    assert result.exit_code == 0, result.output
    return root / "derivatives" / "meegxer"


@needs_validator
def test_derivatives_pass_the_bids_validator(derivatives: Path, tmp_path: Path) -> None:
    stem = "sub-01_task-flanker_desc-clean"
    for name in (f"{stem}_eeg.set", f"{stem}_epo.fif", f"{stem}_bp_features.tsv"):
        assert (derivatives / "sub-01" / "eeg" / name).is_file(), name
    assert (derivatives / "qc.tsv").is_file()  # the QC reports are checked too

    issues = validate(derivatives, tmp_path / "validator.json")
    assert not errors(issues), json.dumps(errors(issues), indent=1)


@needs_validator
def test_the_validator_reads_the_derivatives(derivatives: Path, tmp_path: Path) -> None:
    """A broken file in the derivatives is an error: the check checks them."""
    copy = tmp_path / "meegxer"
    shutil.copytree(derivatives, copy)
    channels = copy / "sub-01" / "eeg" / "sub-01_task-flanker_desc-clean_channels.tsv"
    channels.write_text(channels.read_text().replace("name\t", "label\t", 1))
    found = errors(validate(copy, tmp_path / "validator.json"))
    assert {i["location"] for i in found} == {f"/{channels.relative_to(copy)}"}


def hed_errors(events: Path) -> list[str]:
    """hedtools' HED errors for an events.tsv with its sidecar's columns (the
    sidecar's string Description is left out: hedtools 1.3 reads every
    top-level key as a column, so its dataset validator stops on it)."""
    hed = pytest.importorskip("hed", reason="hedtools: uv sync --group interop")
    from hed.errors import ErrorSeverity

    root = next(p for p in events.parents if (p / "dataset_description.json").is_file())
    version = json.loads((root / "dataset_description.json").read_text())["HEDVersion"]
    schema = hed.load_schema_version(version)
    side = json.loads(events.with_suffix(".json").read_text())
    columns = {k: v for k, v in side.items() if isinstance(v, dict)}
    sidecar = hed.Sidecar(io.StringIO(json.dumps(columns)), name=events.name)
    table = hed.TabularInput(str(events), sidecar=sidecar, name=events.name)
    return [str(i.get("message")) for i in table.validate(schema)
            if i.get("severity") == ErrorSeverity.ERROR]  # fmt: skip


def test_hed_reaches_the_derivatives_valid(derivatives: Path) -> None:
    files = sorted(derivatives.rglob("*_desc-clean_events.tsv"))
    assert len(files) == 2
    for events in files:
        with events.open(encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh, delimiter="\t"))
        assert {r["HED"] for r in rows} == set(HED.values())
        assert all(r["HED"] == HED[r["trial_type"]] for r in rows)
        side = json.loads(events.with_suffix(".json").read_text())
        assert side["trial_type"]["HED"]["go"] == "Experimental-stimulus"
        assert not hed_errors(events), events.name


def test_hed_checks_find_a_bad_tag(derivatives: Path, tmp_path: Path) -> None:
    """A tag the schema does not have is an error: the check checks."""
    copy = tmp_path / "meegxer"
    shutil.copytree(derivatives, copy)
    events = copy / "sub-01" / "eeg" / "sub-01_task-flanker_desc-clean_events.tsv"
    events.write_text(events.read_text().replace("Visual-presentation",
                                                 "Visual-presentaton"))  # fmt: skip
    assert hed_errors(events)
