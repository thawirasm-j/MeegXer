"""BIDS-derivatives output (spec/bids-derivatives.md)."""

import csv
import json
from pathlib import Path
from typing import Any

import mne
import mne_bids
import numpy as np
import pytest

from meegxer.core.batch import BatchScheduler
from meegxer.core.graph import Graph
from meegxer.core.manifest import SPEC_VERSION
from meegxer.core.registry import Registry
from meegxer.core.session import load_session, read_session

CHANNELS = ["Fp1", "Fz", "Cz", "Pz", "O1", "VEOG"]


def make_dataset(root: Path, subjects: tuple[str, ...] = ("01",)) -> Path:
    for i, subject in enumerate(subjects):
        info = mne.create_info(CHANNELS, 250.0, ["eeg"] * 5 + ["eog"])
        data = np.random.default_rng(i).standard_normal((6, 250 * 20)) * 1e-5
        raw = mne.io.RawArray(data, info, verbose="error")
        raw.set_montage("colin27_1020", on_missing="ignore")
        raw.set_annotations(mne.Annotations([2.0, 5.0], [0.0, 1.0], ["go", "stop"]))
        raw.info["line_freq"] = 50
        path = mne_bids.BIDSPath(root=root, subject=subject, task="rest",
                                 datatype="eeg")  # fmt: skip
        mne_bids.write_raw_bids(raw, path, format="EDF", allow_preload=True,
                                verbose="error")  # fmt: skip
    return root


def bids_pipeline(root: Path, **writer: Any) -> dict[str, Any]:
    return {"spec_version": SPEC_VERSION, "nodes": [
        {"id": "input", "node": "meegxer.core.bids",
         "params": {"root": str(root), "subject": "01", "task": "rest"},
         "recording": {"channels": {"Pz": {"bad": True}}}},
        {"id": "hp", "node": "meegxer.nodes.iir_filter",
         "params": {"kind": "highpass", "low": 1.0}},
        {"id": "out", "node": "meegxer.core.bids_writer", "params": writer},
        {"id": "bp", "node": "meegxer.nodes.band_power"},
        {"id": "feat", "node": "meegxer.core.bids_features", "params": writer},
    ]}  # fmt: skip


def run(data: dict[str, Any]) -> None:
    BatchScheduler().run(Graph.from_dict(data, Registry.from_entry_points()))


def tsv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def test_derivative_is_readable_by_bids_tools(tmp_path: Path) -> None:
    raw_root = make_dataset(tmp_path / "ds")
    run(bids_pipeline(raw_root))
    deriv = raw_root / "derivatives" / "meegxer"
    folder = deriv / "sub-01" / "eeg"
    stem = "sub-01_task-rest_desc-clean"
    for suffix in ("eeg.set", "eeg.json", "channels.tsv", "channels.json",
                   "events.tsv", "events.json", "bp_features.tsv",
                   "bp_features.json", "meegxer.json"):  # fmt: skip
        assert (folder / f"{stem}_{suffix}").is_file(), suffix
    # positions are the subject's, without task or desc (validator: BIDS 1.10)
    for name in ("electrodes.tsv", "electrodes.json", "coordsystem.json"):
        assert (folder / f"sub-01_{name}").is_file(), name
    for name in ("channels", "events", "electrodes"):
        stemmed = f"sub-01_{name}" if name == "electrodes" else f"{stem}_{name}"
        assert json.loads((folder / f"{stemmed}.json").read_text())["Description"]

    back = mne_bids.read_raw_bids(
        mne_bids.BIDSPath(root=deriv, subject="01", task="rest", description="clean",
                          datatype="eeg", suffix="eeg", extension=".set"),
        verbose="error",
    )  # fmt: skip
    assert back.ch_names == CHANNELS
    assert back.get_channel_types()[-1] == "eog"
    assert [a["description"] for a in back.annotations] == ["go", "stop"]
    assert back.info["bads"] == ["Pz"]  # the recording edit, in channels.tsv
    assert back.info["line_freq"] == 50.0  # from the raw sidecar
    assert back.get_montage() is not None  # electrodes found at subject level

    description = json.loads((deriv / "dataset_description.json").read_text())
    assert description["DatasetType"] == "derivative"
    assert description["GeneratedBy"][0]["Name"] == "MeegXer"
    assert description["DatasetLinks"] == {"raw": "../.."}
    links = description["ReferencesAndLinks"]  # what the pipeline's nodes cite
    assert any("10.3389/fnins.2013.00267" in r for r in links)  # MNE
    assert any("10.1038/s41597-019-0104-8" in r for r in links)  # EEG-BIDS
    assert len(links) == len(set(links))
    ignored = (deriv / ".bidsignore").read_text().split()
    assert {"*_meegxer.json", "*_features.tsv", "*_features.json"} <= set(ignored)
    assert "Authors" in (deriv / "README.md").read_text()
    sidecar = json.loads((folder / f"{stem}_eeg.json").read_text())
    assert sidecar["Sources"] == ["bids:raw:sub-01/eeg/sub-01_task-rest_eeg.edf"]
    assert sidecar["EEGChannelCount"] == 5 and sidecar["EOGChannelCount"] == 1
    assert "meegxer.nodes.iir_filter" in sidecar["Description"]

    rows = tsv(folder / f"{stem}_bp_features.tsv")
    assert rows and {"window_start", "window_stop", "onset"} <= set(rows[0])
    columns = json.loads((folder / f"{stem}_bp_features.json").read_text())
    assert columns["Fz|alpha"]["Units"] == "V^2"  # band power (spec 0.2.19)
    session = read_session(folder / f"{stem}_meegxer.json")
    outputs = {Path(o["path"]).name for o in session["outputs"]}
    assert f"{stem}_eeg.set" in outputs and f"{stem}_bp_features.tsv" in outputs
    load_session(session, Registry.from_entry_points())  # a valid session


def test_rerun_skips_existing_files_and_overwrite_is_byte_identical(
    tmp_path: Path,
) -> None:
    raw_root = make_dataset(tmp_path / "ds")
    run(bids_pipeline(raw_root))
    signal = next((raw_root / "derivatives").rglob("*_eeg.set"))
    first = signal.read_bytes()
    session = next((raw_root / "derivatives").rglob("*_meegxer.json"))
    kept = session.read_bytes()
    graph = Graph.from_dict(bids_pipeline(raw_root), Registry.from_entry_points())
    result = BatchScheduler().run(graph)  # runs to the end, saves nothing
    assert [n.split(":")[0] for n in result.skipped] == ["out", "feat"]
    assert signal.read_bytes() == first and session.read_bytes() == kept
    run(bids_pipeline(raw_root, overwrite=True))
    assert signal.read_bytes() == first


def test_dataset_description_is_merged_not_replaced(tmp_path: Path) -> None:
    raw_root = make_dataset(tmp_path / "ds", ("01", "02"))
    deriv = raw_root / "derivatives" / "meegxer"
    run(bids_pipeline(raw_root))
    path = deriv / "dataset_description.json"
    data = json.loads(path.read_text())
    data["Authors"] = ["TrimLAB"]
    path.write_text(json.dumps(data))
    second = bids_pipeline(raw_root)
    second["nodes"][0]["params"]["subject"] = "02"
    run(second)
    merged = json.loads(path.read_text())
    assert merged["Authors"] == ["TrimLAB"] and len(merged["GeneratedBy"]) == 1
    assert len(merged["ReferencesAndLinks"]) == len(set(merged["ReferencesAndLinks"]))
    assert (deriv / "sub-01").is_dir() and (deriv / "sub-02").is_dir()


def test_dataset_description_inherits_the_raw_credits(tmp_path: Path) -> None:
    raw_root = make_dataset(tmp_path / "ds")
    deriv = raw_root / "derivatives" / "meegxer" / "dataset_description.json"
    run(bids_pipeline(raw_root, overwrite=True))
    placeholder = json.loads(deriv.read_text())  # MNE-BIDS's "[Unspecified]"
    assert "Authors" not in placeholder
    assert placeholder["Name"] == "MeegXer derivatives"
    raw_path = raw_root / "dataset_description.json"
    raw = json.loads(raw_path.read_text())
    raw.update({"Name": "Resting EEG", "Authors": ["A Author", "B Author"],
                "License": "CC0", "Funding": ["Grant 1"],
                "DatasetDOI": "doi:10.18112/openneuro.ds000000.v1.0.0",
                "ReferencesAndLinks": ["https://example.org/paper"]})  # fmt: skip
    raw_path.write_text(json.dumps(raw))
    deriv.unlink()
    run(bids_pipeline(raw_root, overwrite=True))
    data = json.loads(deriv.read_text())
    assert data["Name"] == "Resting EEG (MeegXer derivatives)"
    assert data["Authors"] == ["A Author", "B Author"]
    assert (data["License"], data["Funding"]) == ("CC0", ["Grant 1"])
    assert "DatasetDOI" not in data  # the raw DOI names the source, not this
    assert data["SourceDatasets"] == [
        {"URL": "bids:raw:", "DOI": "doi:10.18112/openneuro.ds000000.v1.0.0"}
    ]
    assert data["ReferencesAndLinks"][0] == "https://example.org/paper"
    data["Authors"] = ["Edited"]  # what the user changes is kept
    deriv.write_text(json.dumps(data))
    run(bids_pipeline(raw_root, overwrite=True))
    again = json.loads(deriv.read_text())
    assert again["Authors"] == ["Edited"] and len(again["SourceDatasets"]) == 1


def test_file_input_takes_entities_from_its_name(tmp_path: Path) -> None:
    raw_root = make_dataset(tmp_path / "ds")
    edf = raw_root / "sub-01" / "eeg" / "sub-01_task-rest_eeg.edf"
    data = {"spec_version": SPEC_VERSION, "nodes": [
        {"id": "input", "node": "meegxer.core.file", "params": {"path": str(edf)}},
        {"id": "out", "node": "meegxer.core.bids_writer", "params": {"desc": "raw2"}},
    ]}  # fmt: skip
    run(data)
    assert (raw_root / "derivatives" / "meegxer" / "sub-01" / "eeg"
            / "sub-01_task-rest_desc-raw2_eeg.set").is_file()  # fmt: skip


def test_inputs_without_entities_or_root_are_explained(tmp_path: Path) -> None:
    raw = mne.io.RawArray(np.zeros((2, 500)), mne.create_info(["a", "b"], 250.0, "eeg"),
                          verbose="error")  # fmt: skip
    loose = tmp_path / "recording_raw.fif"
    raw.save(loose, verbose="error")
    writer: dict[str, Any] = {"id": "out", "node": "meegxer.core.bids_writer"}
    data = {"spec_version": SPEC_VERSION, "nodes": [
        {"id": "input", "node": "meegxer.core.file", "params": {"path": str(loose)}},
        writer,
    ]}  # fmt: skip
    with pytest.raises(ValueError, match="needs subject and task"):
        run(data)
    writer["params"] = {"subject": "07", "task": "rest"}
    with pytest.raises(ValueError, match="set 'root'"):
        run(data)
    writer["params"]["root"] = str(tmp_path / "out")
    run(data)
    assert (tmp_path / "out" / "sub-07" / "eeg"
            / "sub-07_task-rest_desc-clean_eeg.set").is_file()  # fmt: skip


def test_a_features_table_from_a_rail_input(tmp_path: Path) -> None:
    """A features table whose input is a rail output ("ep:epochs") is named
    after it (``ep-epochs``) and its sidecar describes the rail's node: the
    file name was looked up as a node id (KeyError: 'ep-epochs';
    docs/dev/SPEC_FREEZE.md, bugs)."""
    raw_root = make_dataset(tmp_path / "ds")
    run({"spec_version": SPEC_VERSION, "nodes": [
        {"id": "input", "node": "meegxer.core.bids",
         "params": {"root": str(raw_root), "subject": "01", "task": "rest"}},
        {"id": "ep", "node": "meegxer.nodes.epochs", "params": {"events": "go"}},
        {"id": "feat", "node": "meegxer.core.bids_features", "input": "ep:epochs"},
    ]})  # fmt: skip
    folder = raw_root / "derivatives" / "meegxer" / "sub-01" / "eeg"
    stem = "sub-01_task-rest_desc-clean_ep-epochs_features"
    assert len(tsv(folder / f"{stem}.tsv")) == 1  # the one "go" epoch
    sidecar = json.loads((folder / f"{stem}.json").read_text())
    assert sidecar["Description"].startswith("meegxer.nodes.epochs ")


def test_any_task_is_the_datasets_only_task(tmp_path: Path) -> None:
    """A BIDS input with the subject picked and the task left at "any task"
    reads the dataset's only task, and the BIDS writer names its output
    after it: it read the input's empty parameter and refused ("BIDS output
    needs task": the GUI's Subject picked, its Task left at "Any task")."""
    raw_root = make_dataset(tmp_path / "ds")
    data = bids_pipeline(raw_root)
    data["nodes"][0]["params"]["task"] = ""
    run(data)
    folder = raw_root / "derivatives" / "meegxer" / "sub-01" / "eeg"
    assert (folder / "sub-01_task-rest_desc-clean_eeg.set").is_file()


def add_hed(raw_root: Path) -> None:
    """HED in the raw dataset: a HED and a response_time column in the
    recording's events.tsv, trial_type's HED map in its events.json,
    response_time's description at the top (inherited), and HEDVersion in
    dataset_description.json."""
    events = raw_root / "sub-01" / "eeg" / "sub-01_task-rest_events.tsv"
    rows = tsv(events)
    hed = {"go": "Sensory-event, Visual-presentation",
           "stop": "Sensory-event, Auditory-presentation"}  # fmt: skip
    with events.open("w", encoding="utf-8", newline="") as fh:
        out = csv.DictWriter(fh, [*rows[0], "response_time", "HED"], delimiter="\t")
        out.writeheader()
        for k, row in enumerate(rows):
            out.writerow({**row, "response_time": f"0.{k + 3}",
                          "HED": hed[row["trial_type"]]})  # fmt: skip
    # the recording's own sidecar (mne-bids wrote it) has trial_type: the
    # nearer file wins a key whole (BIDS inheritance), so its map goes there
    sidecar = events.with_suffix(".json")
    data = json.loads(sidecar.read_text())
    data["trial_type"].update(
        {
            "Levels": {"go": "Press", "stop": "Withhold"},
            "HED": {"go": "Agent-action", "stop": "Agent-action"},
        }
    )
    sidecar.write_text(json.dumps(data))
    (raw_root / "task-rest_events.json").write_text(json.dumps({
        "trial_type": {"Description": "overridden by the recording's"},
        "response_time": {"Units": "s"},
    }))  # fmt: skip
    description = raw_root / "dataset_description.json"
    data = json.loads(description.read_text())
    description.write_text(json.dumps({**data, "HEDVersion": "8.4.0"}))


def test_hed_and_other_event_columns_are_carried(tmp_path: Path) -> None:
    """bids-derivatives 1.1: the raw events.tsv's further columns reach the
    derivative's, a renamed event keeping its row's values; events.json
    carries their descriptions, trial_type's maps following the rename."""
    raw_root = make_dataset(tmp_path / "ds")
    add_hed(raw_root)
    data = bids_pipeline(raw_root)
    data["nodes"][0]["recording"]["events"] = {"rename": {"go": "target"}}
    run(data)
    deriv = raw_root / "derivatives" / "meegxer"
    folder = deriv / "sub-01" / "eeg"
    rows = tsv(folder / "sub-01_task-rest_desc-clean_events.tsv")
    assert list(rows[0]) == [
        "onset",
        "duration",
        "trial_type",
        "value",
        "response_time",
        "HED",
    ]  # sample is not carried
    assert [(r["trial_type"], r["response_time"], r["HED"]) for r in rows] == [
        ("target", "0.3", "Sensory-event, Visual-presentation"),
        ("stop", "0.4", "Sensory-event, Auditory-presentation"),
    ]
    sidecar = json.loads((folder / "sub-01_task-rest_desc-clean_events.json")
                         .read_text())  # fmt: skip
    assert sidecar["Description"].startswith("Events of the raw recording")
    assert sidecar["trial_type"]["Levels"] == {"target": "Press", "stop": "Withhold"}
    assert sidecar["trial_type"]["HED"] == {"target": "Agent-action",
                                            "stop": "Agent-action"}  # fmt: skip
    assert "overridden" not in sidecar["trial_type"]["Description"]
    assert sidecar["response_time"] == {"Units": "s"}
    description = json.loads((deriv / "dataset_description.json").read_text())
    assert description["HEDVersion"] == "8.4.0"  # HED tools read the schema from it


def test_an_event_the_pipeline_added_has_no_columns() -> None:
    from meegxer.core.bids_out import _events_rows, _extra_columns
    from meegxer.core.block import Block, SignalInfo

    pieces = [Block(np.zeros((1, 500)), SignalInfo(("Cz",), 100.0), 0, 0.0)]
    events = [
        {"onset": 1.0, "label": "go", "columns": {"HED": "Agent-action"}},
        {"onset": 2.0, "label": "BAD_blink"},  # a review's mark
    ]
    extras = _extra_columns(events)
    assert extras == ["HED"]
    assert _events_rows(events, pieces, extras) == [
        ["1.0", "0.0", "go", "Agent-action"],
        ["2.0", "0.0", "BAD_blink", "n/a"],
    ]
