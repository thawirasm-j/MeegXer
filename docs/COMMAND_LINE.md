# MeegXer from the command line and Python

Everything the window does with a pipeline also runs without it, from the
`meegxer` command or from Python. A pipeline is the JSON file *Save…* writes
(format: [`spec/pipeline.schema.json`](https://github.com/thawirasm-j/MeegXer/blob/main/spec/pipeline.schema.json)); the
strips it can use are listed by `meegxer nodes`.

## Run a pipeline

```bash
meegxer nodes                                                  # installed strips
meegxer run pipeline.json -i sub-01.set -o sub-01_clean.set    # one recording
meegxer run pipeline.json --bids ds --task rest                # a BIDS dataset
meegxer run pipeline.json --bids ds --jobs 4                   # 4 at once
```

Inputs: EEGLAB `.set`, EDF/BDF, BrainVision, FIF, XDF and BIDS. Outputs:
`.set`, EDF, epoch files (`-epo.fif`, epoched `.set`) and BIDS derivatives.

`-o` says where the processed recording goes: the pipeline's own recording
writers (`.set`, EDF, BIDS) are left out, with a note naming each. With
`--bids-out` its BIDS writers write there and its `.set`/EDF writers are left
out. Feature tables, LSL outputs and device sinks still write.

## Start from a template

```bash
meegxer templates                        # the templates and sample datasets
meegxer new rest rest.json --sample      # a pipeline over the EEGBCI sample
meegxer run rest.json --bids ~/mne_data/meegxer-samples/eegbci --subjects 001,002
```

Each sample subject is downloaded (with MNE's fetchers, then written as BIDS)
the first time a run reads it.

## BIDS derivatives

Write processed recordings into a BIDS derivatives dataset
(`<dataset>/derivatives/meegxer`, layout in
[`spec/bids-derivatives.md`](https://github.com/thawirasm-j/MeegXer/blob/main/spec/bids-derivatives.md)), one recording or a
whole dataset. Finished recordings are skipped on a rerun, so an interrupted
run continues; a recording another pipeline finished fails, its files kept,
until `--overwrite`:

```bash
meegxer run pipeline.json -i ds/sub-01/eeg/sub-01_task-rest_eeg.set --bids-out ds/derivatives/meegxer
meegxer run pipeline.json --bids ds --task rest            # every subject
meegxer run pipeline.json --bids ds --subjects 01,02,05    # some of them
```

Each recording gets a QC report; the derivatives get `qc.tsv` and `qc.html`.
`--jobs N` runs N recordings at once (0: one per CPU).

## Sessions: the same output again

A session file keeps what a run used (the pipeline, node versions, fitted models
such as ICA, file hashes, software versions), so a rerun later or elsewhere gives
identical output (format: [`spec/session.md`](https://github.com/thawirasm-j/MeegXer/blob/main/spec/session.md)):

```bash
meegxer run pipeline.json -i sub-01.set -o sub-01_clean.set --session sub-01.meegxer.json
meegxer session check sub-01.meegxer.json   # what would be reused or refitted
meegxer run sub-01.meegxer.json             # same output, byte for byte
```

To send a session to someone else, share a copy that names no files or folders
([`DEIDENTIFICATION.md`](DEIDENTIFICATION.md)); they rerun it on their own
recording:

```bash
meegxer session share sub-01.meegxer.json shared.meegxer.json
meegxer run shared.meegxer.json -i their.set -o their_clean.set
```

In the window, *Save session…* (on *Save*'s arrow) saves the chain with the
models fitted by the last offline run (or calibrated live), and *Open…* reads
sessions as well as pipelines.

## Live, headless

Run live in the daemon and control it (protocol:
[`spec/control-api.md`](https://github.com/thawirasm-j/MeegXer/blob/main/spec/control-api.md)):

```bash
meegxer daemon --pipeline live.json --start   # terminal 1
meegxer status                                # terminal 2
meegxer set hp low=0.5
meegxer calibrate ica --seconds 60
meegxer stop
```

A live recording to `.set` or EDF is spooled to disk as it comes
(`rec.set.part`) and written when the run ends. If the run crashes,
`meegxer recover rec.set` writes the file from the spool.

## Python

The same pipeline gives MNE objects back ([`PYTHON_API.md`](PYTHON_API.md)):

```python
from meegxer.api import run

clean = run("pipeline.json", raw)  # mne.io.Raw in, mne.io.Raw out
epochs = run("erp.json", raw, output="ep1")  # an Epochs strip's mne.Epochs
```

`meegxer export PIPELINE -o run.py` writes the pipeline as a Python script that
calls `run`; `meegxer export PIPELINE --standalone -o run.py` writes it as
MNE/SciPy code that needs no MeegXer (when every strip has such code;
otherwise it names those that do not).
