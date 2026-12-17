# BIDS-derivatives output (spec 1.x)

How MeegXer writes processed recordings into a BIDS **derivatives** dataset
([BIDS derivatives](https://bids-specification.readthedocs.io/en/stable/derivatives/introduction.html)),
so BIDS tools (EEGLAB's BIDS plugin, MNE-BIDS, the BIDS validator) find them, and
how every output records how it was made. The EEG-derivatives extension of BIDS
(BEP021) is still a draft; this layout follows the general derivatives rules with
the `desc-` entity, as BEP021 does.

## Nodes

| Node | Input | Writes |
|---|---|---|
| `meegxer.core.bids_writer` | Signal | the processed recording and its sidecars |
| `meegxer.core.bids_features` | Features | one feature table and its sidecar |
| `meegxer.core.bids_epochs` | Features (an epochs rail) | the epochs, their ERPs and a sidecar |

All are offline only (they need the whole recording) and take these parameters:

| Parameter | Default | Meaning |
|---|---|---|
| `root` | `<raw dataset>/derivatives/meegxer` | the derivatives dataset folder; required when the input is not inside a BIDS dataset |
| `desc` | `clean` | the `desc-` label of the outputs (letters and digits) |
| `subject`, `session`, `task`, `run` | from the input | override the entities (for inputs whose names carry none) |
| `overwrite` | `false` | replace this recording's files if they exist; otherwise the run still goes to the end and only this save is skipped (noted) |

Entities come from the input: the parameters of a `meegxer.core.bids` source, or
the BIDS-style file name of a `meegxer.core.file` source
(`sub-01_ses-a_task-rest_acq-hd_run-1_eeg.set`). `subject` and `task` are
required. Names carry `sub-`, `ses-`, `task-`, `acq-` and `run-`, in that order,
then `desc-`; `acq-` comes only from a `meegxer.core.file` source's file name
(neither the BIDS source nor the writer has a parameter for it).

## Layout

For `sub-01_task-rest_eeg.set` and `desc` `clean`:

```
<root>/
├── dataset_description.json
├── README.md                                           (when there is none)
├── .bidsignore
├── qc.tsv                                              (QC summary, one row per recording)
├── qc.html
└── sub-01/eeg/
    ├── sub-01_task-rest_desc-clean_eeg.set
    ├── sub-01_task-rest_desc-clean_eeg.json
    ├── sub-01_task-rest_desc-clean_channels.tsv
    ├── sub-01_task-rest_desc-clean_channels.json
    ├── sub-01_task-rest_desc-clean_events.tsv          (when there are events)
    ├── sub-01_task-rest_desc-clean_events.json
    ├── sub-01_electrodes.tsv                           (when positions are known)
    ├── sub-01_electrodes.json
    ├── sub-01_coordsystem.json                         (with electrodes.tsv)
    ├── sub-01_task-rest_desc-clean_<node>_features.tsv (bids_features, per node)
    ├── sub-01_task-rest_desc-clean_<node>_features.json
    ├── sub-01_task-rest_desc-clean_epo.fif             (bids_epochs)
    ├── sub-01_task-rest_desc-clean_epo.json
    ├── sub-01_task-rest_desc-clean_ave.fif
    ├── sub-01_task-rest_desc-clean_report.html         (QC report, --bids runs)
    ├── sub-01_task-rest_desc-clean_qc.json
    └── sub-01_task-rest_desc-clean_meegxer.json        (the run's session file)
```

With `ses-` the files go under `sub-01/ses-a/eeg/` and every name carries `ses-a`.
Electrodes and the coordinate system belong to the subject (or session), as BIDS
1.10 expects, so they carry only `sub-` and `ses-`; recordings of the same subject
and session share them. Every table has a JSON sidecar with a `Description`, as
BIDS derivatives recommend.

- **Signal:** EEGLAB `.set`, float32, in volts, written deterministically (the same
  data give the same bytes). EDF is not used: its 16-bit samples would lose detail
  in cleaned data.
- **`_eeg.json`:** the raw recording's sidecar when there is one (task name,
  manufacturer, power line frequency, …), with `SamplingFrequency`, the channel
  counts per type and `RecordingDuration` of the output, `Sources` (the raw file
  as a BIDS URI, `bids:raw:sub-01/eeg/sub-01_task-rest_eeg.set`), `Description`
  (the chain, node by node) and `MeegXerSession` (the session file's name).
  `EEGReference`, `PowerLineFrequency` and `SoftwareFilters`, which BIDS
  requires, are `n/a` when the raw sidecar does not give them.
- **`_channels.tsv`:** `name`, `type` (BIDS upper case: `EEG`, `EOG`, `ECG`, `EMG`,
  `MISC`, `RESP`, `TRIG`), `units` (`V`), `status` (`good`/`bad`), after the edits
  of the Recording window.
- **`_events.tsv`:** `onset`, `duration` (seconds), `trial_type`: the input's
  events (after renaming and dropping) and those the strips before the writer
  put on the Events rail (a review's marks, a detector's), on the processed
  recording's time. Where the recording was cut (a review's bad spans), the
  pieces are joined and a `boundary` row (`duration` 0) marks each join, as
  EEGLAB does; events inside a cut are left out. The `.set` file carries the
  same events. *(1.1)* Then the raw `events.tsv`'s further columns (a BIDS
  input's): `HED`, `value`, `response_time` and any other, in the raw file's
  order, each row's values as written there. An event keeps its row's values
  when it is renamed (it is the same event); an event the pipeline added, and
  a `boundary` row, have `n/a`. `sample` is not carried: it counts the raw
  recording's samples. **`_events.json`:** a `Description`, then *(1.1)* the
  raw recording's events sidecar entries for `trial_type` and each carried
  column, as BIDS inheritance gives them (the nearest file wins a column
  whole); in `trial_type`'s `Levels` and `HED` maps a renamed label takes its
  new name and a dropped one goes.
- **`_electrodes.tsv`:** `name`, `x`, `y`, `z` in metres (`n/a` where unknown);
  **`_coordsystem.json`:** `EEGCoordinateSystem` `CapTrak`, `EEGCoordinateUnits`
  `m` (MNE head coordinates).
- **`_features.tsv`:** one row per window: `window_start`, `window_stop` (sample
  indices), `onset` (seconds), then one column per feature value named by its
  coordinates (`Fz|alpha`). Its sidecar describes every column, the node and its
  parameters, and gives each value column's `Units` when the node states them
  (spec 0.2.19; `V^2/Hz`, `dB`, `1` for dimensionless).
- **`_epo.fif`:** the epochs of the nearest epochs rail (`docs/RAILS.md`), the
  kept ones after a Review epochs strip, as MNE epochs: each event at its
  sample, labelled as on the rail, channel types and positions from the
  recording.
  **`_ave.fif`:** their average per label (the ERPs, one MNE evoked each,
  named by the label). **`_epo.json`:** `Description` (with the chain),
  `Conditions` (the number of epochs per label) and `tmin` (seconds).
- **`_meegxer.json`:** the session of the run (`session.md`): pipeline, node
  versions and plugin images, fitted models, input and output hashes. Listed in
  `.bidsignore`, so the validator skips it, as are feature tables
  (`*_features.tsv`, `*_features.json`), epochs (`*_epo.fif`,
  `*_epo.json`, `*_ave.fif`) and QC reports (`*_report.html`, `*_qc.json`,
  `qc.tsv`, `qc.html`), which BIDS does not cover yet.
- **QC report** (`--bids` runs and the GUI's all-subjects run; `--no-report`
  leaves it out): **`_report.html`**, an MNE report (`mne.Report`) with a
  MeegXer table (the chain, `duration_s`, `kept_percent` of the input after
  cuts, `bad_channels`, what each fitted model does, e.g. `ica_removed` with
  each component's ICLabel class and probability, and `epochs` kept per
  label), the power spectra of the input and of the processed recording, and
  the epochs and ERPs when written. **`_qc.json`** holds the same table.
  **`qc.tsv`** and **`qc.html`** at the root list every recording, with a
  `status` (`done`, `failed` or `unreviewed`, with its `message`) and the
  report's path; a recording a later run did not touch keeps its row. All
  are listed in `.bidsignore`.
- **`README.md`:** written once if the folder has no README: what made the
  dataset and where its credits come from.

The BIDS validator (schema 1.2.7) then reports no errors and, when the raw
dataset lists its `Authors`, no warnings (otherwise TOO_FEW_AUTHORS).

## `dataset_description.json`

Created on the first write and updated after:

```json
{
  "Name": "MeegXer derivatives",
  "BIDSVersion": "1.10.0",
  "DatasetType": "derivative",
  "GeneratedBy": [{"Name": "MeegXer", "Version": "0.5.0b4",
                   "CodeURL": "https://github.com/thawirasm-j/MeegXer"}],
  "SourceDatasets": [{"URL": "bids:raw:"}],
  "DatasetLinks": {"raw": "../.."},
  "ReferencesAndLinks": [
    "Gramfort A, Luessi M, Larson E, et al. (2013). MEG and EEG data analysis with MNE-Python. Front Neurosci 7:267. https://doi.org/10.3389/fnins.2013.00267"
  ]
}
```

`DatasetLinks.raw` is the raw dataset relative to the derivatives folder (absent
when the input is not in a BIDS dataset). Existing fields are kept; MeegXer's
`GeneratedBy` entry is replaced with the current version.

**Inherited from the raw dataset** (its `dataset_description.json`), when the
derivative does not have them yet: `Authors`, `License`, `Acknowledgements`,
`HowToAcknowledge`, `Funding`, `EthicsApprovals` and *(1.1)* `HEDVersion` (HED
tools read the schema version from it); `Name` becomes
"<raw Name> (MeegXer derivatives)"; the raw `ReferencesAndLinks` come before the
pipeline's; the raw `DatasetDOI` goes into the `bids:raw:` entry of
`SourceDatasets` as its `DOI` (never this dataset's `DatasetDOI`). Placeholders
(MNE-BIDS's "[Unspecified]") are not inherited. What you change later is kept.

`ReferencesAndLinks` gathers the `references` of every node in the pipeline
(manifest, spec 0.2.12), each once, as text with its DOI link; references already
listed are kept. Plugins and custom scripts in the pipeline get their own
`GeneratedBy` entries (`Name`, `Version`, `Description`, and `Container` for a
plugin image), after MeegXer's. A custom script's `Description` starts "Custom
script (unsandboxed)", a plugin's "Plugin"; the label is the same in Sterile
mode, where the script runs in a container.
`Container` is `{"Type": "docker", "Tag": IMAGE}`, also when Podman ran it (the
image format is the same).

## Many recordings

`meegxer run PIPELINE --bids RAW_ROOT [--subjects 01,02] [--task T] [--ses S]
[--run-label R] [--jobs N] [--overwrite] [--no-report] [--bids-out DIR]` runs the
pipeline on every matching EEG recording, each with a fresh graph (models are
fitted per recording). Each filter takes a comma-separated list or is repeated
(`--subjects 01 --subjects 02`). `--jobs` runs that many recordings at once, each
in its own process (`0`: one per CPU; default 1, one after another);
`--bids-out` writes the derivatives elsewhere than `RAW_ROOT/derivatives/meegxer`. The pipeline input's
Recording settings (channel renames, types, montage, bad channels) apply to every
recording. A recording whose session file (`_meegxer.json`, written last) exists is
skipped unless `--overwrite` (or the BIDS writer's own `overwrite`, which replaces
this recording's files), so rerunning the same command continues an
interrupted run; a recording interrupted while being written is done again. A
session file made by another pipeline (other processors, settings or order)
fails that recording, its files kept: it is replaced only with `--overwrite`. A
failing recording is reported and the others still run. The command exits with
status 1 if any failed, else 2 if any stopped at a review strip not yet reviewed
(listed last, status `unreviewed` in `qc.tsv`), else 0.
