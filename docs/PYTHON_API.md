# Python API

For MNE users: run a MeegXer pipeline from Python, on an `mne.io.Raw` in
memory or a recording file, and get MNE objects back.

```python
import mne
from meegxer.api import run

raw = mne.io.read_raw("sub-01.set", preload=True)
clean = run("pipeline.json", raw)  # mne.io.Raw: the chain's end
epochs = run("erp.json", raw, output="ep1")  # mne.Epochs: an Epochs strip's
ics = run("ica.json", raw, output="ica1:ics")  # the ICA strip's components
```

`run` is a thin layer over the batch scheduler (architecture rule 4: the same
node code as the GUI's offline runs and `meegxer run`). It ships with
`meegxer-core` as the `meegxer.api` module and, like the core, imports no GUI
and no node package (an import-linter contract): the strips come through the
node registry.

## `run(pipeline, raw, *, output=None, ica=None, block_size=None, allow_version_mismatch=False, sterile=None)`

| Argument | What it takes |
|---|---|
| `pipeline` | A pipeline file (`.json`) or session file (`.meegxer.json`), or the same as a dict. A session's calibrated models are used where they fit this input; otherwise they are refitted (with a warning). |
| `raw` | An `mne.io.Raw`, or a recording file the File input reads (`.set`, `.edf`, `.bdf`, `.vhdr`, `.fif`, `.xdf`, …). |
| `output` | Where the result is read; see below. |
| `ica` | An `mne.preprocessing.ICA` of `raw`, or its file (`-ica.fif`): its components start the ICs rail at the input (`output="input:ics"`, or an ICA-reading strip), instead of a `.set`'s own. |
| `block_size` | Feed the strips in blocks of this many samples (as `meegxer run --block-size`). |
| `allow_version_mismatch` | Run a session whose node versions or plugin images differ (their models are refitted). |
| `sterile` | Run the processing in the Sterile container (`docs/STERILE.md`). None: the `general.sterile` setting (`MEEGXER_STERILE`). |

**The input.** The pipeline's input strip is replaced by `raw`.
- An `mne.io.Raw` is read as a copy, so yours is left as it is. Its annotations are the input's events, on the Events rail. It has no review at import, since that belongs to a file.
- A file is read as the File input reads it, with what it carries, e.g. a `.set`'s ICA on the ICs rail (`docs/RAILS.md`).

**The output.**

| `output` | Returns |
|---|---|
| `None` | The signal at the chain's end, as `mne.io.Raw`. |
| a strip's id, e.g. `"bp1"` | That strip's signal, as `mne.io.Raw`. |
| an Epochs, Review epochs or epochs-script strip's id, e.g. `"ep1"` | Its epochs, as `mne.Epochs` (`EpochsArray`, as the epochs writer makes them); None when no event was cut. |
| `"strip:port"`, e.g. `"ica1:ics"` or `"input:ics"` | That rail output: the ICs as `mne.io.Raw` with `misc` channels, or an epochs rail as `mne.Epochs`. |

A feature strip's output (spectra, band power, …) is not returned; write it
with the feature writer (`.tsv`) in the pipeline.

**What the Raw holds.** It holds what a `.set` written at the same place would hold (`make_raw`, shared with the file writers):
- the events on the Events rail there, as annotations: the input's, a review's marks, a detector's spans;
- a `boundary` annotation at each cut a Reject segments strip made;
- the channels' types and positions, and the bad channels;
- no measurement date and no subject information.

**The run** goes as `meegxer run` goes:
- The strips fit on the whole recording.
- The pipeline's own writers write their files (a shared session's writers without a file name are left out).
- A BIDS writer that cannot name where it writes is left out with a warning. This happens when a pipeline made for a BIDS input, such as the *ERP study* template, runs on a Raw in memory or on a file not named like `sub-01_task-erp_eeg.set`; `output` still returns the result.
- A Review strip not yet reviewed stops the run (`meegxer.core.review.ReviewNeeded`).
- What the run noted goes to the `meegxer` logger (`logging`). Saves it skipped, and models it could not reuse, are Python warnings.

## `export_script(pipeline, path=None)`: the pipeline as a script

```python
from meegxer.api import export_script

export_script("erp.json", "erp.py")  # or a session, with its fitted models
```

```bash
python erp.py sub-01.set -o clean.set              # the chain's end
python erp.py sub-01.set --output ep1 -o ep-epo.fif  # an Epochs strip's epochs
```

The script embeds the pipeline (a session with its fitted models), runs it
with `run`, and writes the result (`.fif`, `.set`, `.edf`; `-epo.fif` or
`.set` for epochs): exactly what MeegXer computes (decided 2026-11-27).
Its docstring lists the strips and the plugins or custom scripts it needs,
which must be added on the computer that runs it (`meegxer-plugin add …`); it
needs MeegXer (the version that exported it). Also `meegxer export PIPELINE
[-o SCRIPT]`, and *Save → Export as Python script…* in the GUI (with the
models the last offline run fitted, or calibrated live).

## `export_mne(pipeline, path=None)`: as MNE code, no MeegXer

```python
from meegxer.api import export_mne

export_mne("erp.json", "erp_mne.py")
```

```bash
python erp_mne.py sub-01.set -o clean.fif --epochs erp-epo.fif
```

A standalone script: MNE, NumPy, SciPy and the libraries its strips call
(its docstring says what to `pip install`: mne-icalabel, onnxruntime and
python-picard for ICA, a script's `REQUIRES`), no MeegXer (decided
2026-11-27). Each
strip writes its own code, next to the code it reproduces in MeegXer, and a
test per strip checks that it gives the strip's offline output; fitted models
are fitted again on the recording the script reads. Its `pipeline(path)`
returns `(raw, epochs, features)`: the signal at the chain's end, the
epochs (or None), and each feature strip's windows by its id (decided
2026-11-27: NumPy arrays): `windows` (start and stop samples), `timestamps`,
`values` (windows x channels x features), `dims`, `coords` and `unit`; a
feature TSV writer writes them as MeegXer's, byte for byte. Strips with such
code so far: the File input, the BIDS input (the
script then reads one recording file of a BIDS dataset, with mne-bids and
its `events.tsv`), the
IIR and FIR filters (causal and zero-phase), notch, re-reference, pick
channels, resample, interpolate bad channels, CSD, ICA with ICLabel (fitted
again on the recording; a `.set` writer after it stores the decomposition,
less the removed components, as MeegXer's does), the detectors (jumps and
flat signal, muscle, blinks: MNE's, their events added to the recording's
annotations, a channel proposed as bad printed and marked `bad_channel`, not
applied), the spectral feature strips (PSD, band power, Morlet power,
specparam; Welch or multitaper; specparam's *fit unfiltered* not yet),
connectivity (mne-connectivity), complexity (antropy), SSVEP CCA and
filter-bank CCA (with its detection events), CSP and LDA (fitted again on the
recording's trials, as MeegXer fits them; LDA's class events), the
Hilbert envelope (the analytic signal, offline; its FIR method not yet),
Epochs, the Review strip (the marks MeegXer saved for the recording, read
from its marks file, next to it or in its BIDS derivatives, or the strip's
own *file*: its spans as annotations, its verdicts for the labels it takes
over, its bad channels marked; used as saved, so review the recording with
MeegXer first: MeegXer also checks they were made on the same input, the
script does not), the Epoch review strip (its saved verdicts, read the same
way: rejected epochs dropped, each a `rejected_epoch` span, the others
relabelled), Reject segments (the marked spans cut and the pieces joined
with a `boundary` at each cut, the events shifted over the cuts, as
MeegXer's output; an epoch across a cut left out; only strips that take
each sample on its own may follow it: Epochs, the review strips,
re-reference, pick channels, interpolate bad channels, CSD, the
writers, and the PSD, band power, Morlet, specparam, connectivity and
complexity strips, whose windows start again at each piece, on the
recording's clock, as MeegXer's; any other is named), the `.set`, `.edf`, feature TSV
and epochs writers, the BIDS writer (the signal as
`…_desc-clean_eeg.set` where MeegXer's writer puts it, in the recording's
dataset's `derivatives/meegxer`; not the sidecars MeegXer adds) and the
BIDS epochs writer (`…_epo.fif` and each label's ERP in `…_ave.fif`, there
too), the BIDS feature writer (MeegXer's `…_<strip>_features.tsv`, its
sidecar with the units only), and custom Python scripts: a script's source is
inlined (as a module of its own, with its SHA-256) and called as MeegXer
calls it, `process(raw, ...)`, `process_epochs(epochs, ...)`,
`features(data, ...)` on MeegXer's windows (its `UNITS` in the sidecar), and
a live `transform(data, state, ...)` once on the whole recording, its
`fit(raw, ...)` fitted again first as MeegXer fits it offline (MeegXer sends a
plugin single precision; the script keeps double, so the two agree to single
precision). More come strip by strip (`docs/dev/ROADMAP.md`, M11.7). Any other
strip (a script folder, an Octave script, a
plugin image, a strip reading the ICs rail, a strip carrying samples
over after a Reject segments strip) is named and the script is not
written:
`export_script` runs any pipeline. The ICA a `.set` recording already holds
is read as MeegXer reads it (with the file's ICLabel classes, or ICLabel's)
when a `.set` writer is there to store it again. Also `meegxer export
PIPELINE --standalone`, and *Save → Export as standalone MNE script…* in the
GUI.

## MNE ICA files

An MNE ICA (`-ica.fif`) goes both ways (`meegxer.core.mne_ica`, `docs/RAILS.md`):
- **In:** `run(..., ica=ica)` here, or the File input's *MNE ICA file* in the GUI and pipelines (`ica`), starts the ICs rail with MNE's own sources.
- **Out:** the *MNE ICA (.fif)* writer stores the ICs rail's decomposition for `mne.preprocessing.read_ica`. The components an ICA strip removed are marked `exclude`, and ICLabel's classes go in `labels_`.

```python
ica = mne.preprocessing.read_ica("sub-01-ica.fif")
ics = run("pipeline.json", raw, ica=ica, output="input:ics")
```
