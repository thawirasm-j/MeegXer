# Manual release checks

Two checks that need a real machine and real data, done before tagging the first
beta, 0.3.0b1, and again before 1.0.0 (`docs/DESIGN.md` §6, `docs/dev/WORKPLAN.md` M7). Tick each box; write down what you
see in the *Notes* column of the result tables, especially anything unexpected.

---

## A. Acceptance test 5: the full suite on Windows, Docker plugins included

**Pass criterion:** every step below passes on Windows 10/11 with Docker Desktop
(WSL 2 backend). CI already runs the test suite on Windows without Docker; this
adds the containerized plugins, the stability run and the GUI with a plugin.

**Runs every night (M12.7):** the workflow *Windows with Docker (nightly, weekly soak)*
runs A2–A8 on the maintainer's self-hosted Windows runner
(`WINDOWS_RUNNER.md`); A8 is the test `test_gui_plugin_image.py`. Before a
release, a green night on the release commit (or later) stands for this
section: link it in A9. Run the steps below by hand only when the runner is
not available, or to look at the GUI yourself.

Use PowerShell. Work on a **local disk**: a project or uv folder on a network share
fails with "DLL load failed … The parameter is incorrect".

### A1. Set up (once)

- [x] **Docker Desktop** installed with the WSL 2 backend and running
      (<https://docs.docker.com/desktop/setup/install/windows-install/>). Check:
      `docker run --rm hello-world` prints "Hello from Docker!".
- [x] **uv** and **Git**:
      ```powershell
      powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
      winget install --id Git.Git -e
      ```
      Close and reopen PowerShell.
- [x] If your user folder is on a network drive:
      ```powershell
      $env:UV_PYTHON_INSTALL_DIR = "$env:LOCALAPPDATA\uv\python"
      $env:UV_CACHE_DIR = "$env:LOCALAPPDATA\uv\cache"
      ```
- [x] Get the code on a local disk and install every package:
      ```powershell
      mkdir C:\dev -Force; cd C:\dev
      git clone https://github.com/thawirasm-j/MeegXer.git
      cd MeegXer
      uv sync --all-packages --locked
      ```
      Note the commit for the result table: `git log --oneline -1`.

### A2. Static checks

- [x] `uv run ruff check .` prints "All checks passed!"
- [x] `uv run ruff format --check .` reports all files formatted
- [x] `uv run mypy` prints "Success: no issues found"
- [x] `uv run lint-imports` prints "Contracts: 3 kept, 0 broken."

### A3. Test suite without Docker

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
uv run pytest
```

- [x] Ends with `N passed, M skipped` and **no failures or errors**.
- [x] The skips are only these (`uv run pytest -rs` lists the reasons):
      "set MEEGXER_TEST_IMAGES …", "needs the meegxer/eeglab-asr image …",
      "GNU Octave not installed", and on Windows "POSIX signals" (a Linux/macOS
      test that hard-kills the GUI; CI runs it there). Any other skip reason:
      note it.

### A4. Build the reference plugin images

```powershell
cd packages\meegxer-plugins
docker build -f plugins/average_reference/Dockerfile -t meegxer/example-average-reference:0.1.0 .
docker build -f plugins/octave_iir_bandpass/Dockerfile -t meegxer/example-octave-iir-bandpass:0.1.0 .
docker build -f plugins/eeglab_asr/Dockerfile -t meegxer/eeglab-asr:0.1.0 .
cd ..\..
```

- [x] All three builds finish. The ASR image downloads EEGLAB and takes several
      minutes; it needs internet.
- [x] `docker images meegxer/*` lists the three images.

### A5. Plugin conformance inside Docker

```powershell
uv run meegxer-plugin check meegxer/example-average-reference:0.1.0
uv run meegxer-plugin check meegxer/example-octave-iir-bandpass:0.1.0
uv run meegxer-plugin check meegxer/eeglab-asr:0.1.0
```

- [x] Each one passes (protocol, acceptance test 1, restart).

### A6. Plugin tests and ASR concordance in the sandbox

```powershell
$env:MEEGXER_TEST_IMAGES = "meegxer/example-average-reference:0.1.0,meegxer/example-octave-iir-bandpass:0.1.0,meegxer/eeglab-asr:0.1.0"
uv run pytest packages/meegxer-plugins -rs
```

- [x] No failures. The "set MEEGXER_TEST_IMAGES" and "needs the meegxer/eeglab-asr
      image" skips are gone (ASR concordance against EEGLAB ran). "GNU Octave not
      installed" may remain: that test runs the Octave plugin with Octave on the
      host, and the same plugin was just checked inside its image.

### A7. Stability and latency with a plugin (acceptance tests 2 and 3 on Windows)

Start with 2 minutes; if that passes, run the full 30.

```powershell
uv run python tools/stability_test.py --minutes 2 --plugin-image meegxer/example-average-reference:0.1.0
uv run python tools/stability_test.py --minutes 30 --plugin-image meegxer/example-average-reference:0.1.0 --report stability-windows.json
```

- [x] The report ends with `"passed": true` (zero dropped or duplicated samples at
      64 ch / 1 kHz).
- [x] Note the latency p95 (target < 150 ms). Docker Desktop's file and pipe
      overhead on Windows is a known risk (`docs/dev/WORKPLAN.md`); if it is close
      to the target, note the number.
- [ ] The report's `passed` also covers the closed-loop target (p95 < 50 ms) and
      memory (`daemon_resources.growth_mb` under 32 MB after the warm-up;
      decided 2026-12-17, M12.5). The weekly 8-hour soak runs the same check
      for 480 minutes (*Windows with Docker*, job *8-hour soak*).

### A8. GUI with a plugin

```powershell
uv run meegxer-plugin add meegxer/example-average-reference:0.1.0
uv run meegxer-gui
```

- [x] The GUI opens; Start shows the synthetic signal.
- [x] *+* (Add strip) lists the plugin (`examples.average_reference`) under
      Processing; insert it while running: the chain restarts and the signal keeps
      flowing through the plugin.
- [x] Click its strip, change nothing, Stop, Start: no errors in the log.
- [x] Close the GUI, then `uv run meegxer shutdown`; afterwards
      `uv run meegxer-plugin remove examples.average_reference`.

### A9. Result

| Item | Value / result | Notes |
|---|---|---|
| Windows version (`winver`) | OK | |
| Docker Desktop version | OK | |
| Commit (`git log --oneline -1`) | OK | |
| A2 static checks | pass | |
| A3 tests (passed / skipped) | pass | |
| A5 conformance ×3 | pass | |
| A6 plugin tests | pass | |
| A7 30 min stability, latency p95 | pass | daemon 5.6549 ms, end-to-end 15.4378 ms |
| A8 GUI with plugin | pass | |

### A10. Online benchmark on a modest laptop (M12.5)

The online benchmark is 16 ch / 500 Hz (`CLAUDE.md`, *Benchmarks*) on a modest
laptop: a few years old, on battery power settings, other programs closed.
Note the laptop (CPU, cores, RAM) in the notes.

```powershell
uv run python tools/stability_test.py --minutes 10 --channels 16 --sfreq 500 --report bench.json
uv run python tools/stability_test.py --minutes 10 --channels 16 --sfreq 500 --plugin-image meegxer/example-average-reference:0.1.0 --report bench-plugin.json
```

- [ ] Both reports end with `"passed": true`: no dropped samples, end-to-end
      p95 under 150 ms and under 50 ms, no memory growth.
- [ ] Note `end_to_end_latency_ms.p95` and
      `daemon_resources.cpu_percent_of_one_core` for each.

| Item | Value / result | Notes |
|---|---|---|
| Laptop (CPU, cores, RAM) | | |
| Without plugin: p95, CPU % | | |
| With plugin: p95, CPU % | | |

---

## B. BIDS data: real recordings through the derivatives output

**Goal:** a real BIDS EEG dataset goes through a cleaning pipeline into
`derivatives/meegxer`, the outputs open in EEGLAB and MNE, and an interrupted run
continues. Use the checkout from part A (`git pull` first), so commands run as
`uv run meegxer …`; with v0.1.0a6 or later from PyPI, drop the `uv run`.

### B1. Choose and check the dataset

- [x] A BIDS EEG dataset on a local disk: your own, or a small one from
      [OpenNeuro](https://openneuro.org) (search "EEG"; a few subjects is enough
      for the first pass). Write its path below as `DS`.
- [x] The raw dataset validates: <https://bids-standard.github.io/bids-validator/>
      (runs in your browser, nothing is uploaded). Note warnings; errors in the raw
      data are not MeegXer's, but note them.
- [x] Note: task name(s), number of subjects, file format (.set/.edf/.vhdr/.bdf),
      whether there is an `electrodes.tsv` (positions; ICLabel needs them).

### B2. The pipeline

Save as `clean.json` (set the notch to your mains frequency, 50 or 60 Hz):

```json
{"spec_version": "1.0.0", "nodes": [
  {"id": "input", "node": "meegxer.core.synthetic"},
  {"id": "hp", "node": "meegxer.nodes.iir_filter", "params": {"kind": "highpass", "low": 1.0}},
  {"id": "notch", "node": "meegxer.nodes.notch", "params": {"freq": 50.0}},
  {"id": "car", "node": "meegxer.nodes.rereference"},
  {"id": "out", "node": "meegxer.core.bids_writer"},
  {"id": "bp", "node": "meegxer.nodes.band_power"},
  {"id": "feat", "node": "meegxer.core.bids_features"}
]}
```

The input is replaced by each recording of the dataset; its *Recording* settings
(channel renames, types, montage, bad channels) apply to all of them. A dataset
without `electrodes.tsv` needs a montage there before ICA (step B6).

### B3. One recording

```powershell
uv run meegxer run clean.json -i DS\sub-01\eeg\sub-01_task-TASK_eeg.EXT --bids-out DS\derivatives\meegxer
```

- [x] Ends with "computed: …" and no error.
- [x] `DS\derivatives\meegxer\sub-01\eeg\` holds `…_desc-clean_eeg.set`,
      `_eeg.json`, `_channels.tsv`, `_events.tsv` (if the recording has events),
      `_electrodes.tsv` + `_coordsystem.json` (if positions are known),
      `_bp_features.tsv` + `.json` and `_meegxer.json`.
- [x] `dataset_description.json` and `.bidsignore` exist in `derivatives\meegxer`.

### B4. Open the outputs elsewhere

- [x] **EEGLAB:** `EEG = pop_loadset('…_desc-clean_eeg.set');` loads; channel
      names and count match; `pop_eegplot(EEG)` looks filtered (no slow drift,
      no mains line); events are present.
- [x] **MNE-BIDS** (Python):
      ```python
      import mne_bids

      p = mne_bids.BIDSPath(
          root=r"DS\derivatives\meegxer",
          subject="01",
          task="TASK",
          description="clean",
          datatype="eeg",
          suffix="eeg",
          extension=".set",
      )
      raw = mne_bids.read_raw_bids(p)
      print(raw, raw.info["bads"], raw.annotations)
      raw.compute_psd().plot()  # mains peak gone, below 1 Hz attenuated
      ```
- [x] `_eeg.json`: `Sources` points at the raw file; `Description` lists the
      chain; `PowerLineFrequency` and other fields came over from the raw sidecar.
- [x] `_channels.tsv`: types (EEG/EOG/…) and `status` as expected.
- [x] `_bp_features.tsv`: one row per window, plausible band-power values.
- [x] Validate the derivatives folder with the BIDS validator: no errors and no
      warnings when the raw dataset lists its `Authors` (they are inherited;
      otherwise TOO_FEW_AUTHORS remains). Send me anything else.

### B5. The whole dataset, then an interrupted run

```powershell
uv run meegxer run clean.json --bids DS --task TASK
```

- [x] Each recording prints `[i/N] sub-XX_task-…: wrote …`; it ends with
      `done N, skipped 0, failed 0` (sub-01 shows as skipped if B3's output is
      still there).
- [x] Note the time per recording.
- [x] Run it again: `done 0, skipped N`.
- [x] Delete one subject's derivative folder, start the loop and press **Ctrl+C**
      while that subject is being written; run the same command again: it redoes
      the interrupted subject and skips the rest.
- [x] If any recording failed, the summary names it and the exit status is 1
      (`echo $LASTEXITCODE`); note the error message.

### B6. ICA on real data

Insert after `car` (positions needed: from `electrodes.tsv`, or a montage in the
input's `recording`, e.g. `"recording": {"montage": "colin27_1005"}`):

```json
  {"id": "ica", "node": "meegxer.nodes.ica"},
```

```powershell
uv run meegxer run clean.json --bids DS --subjects 01 --task TASK --overwrite
```

- [x] Finishes with `fitted: ica`.
- [x] `_meegxer.json` holds `models.ica` (readable JSON arrays).
- [x] Eye blinks are visibly reduced in the cleaned data (EEGLAB/MNE plot).
- [x] `uv run meegxer session check DS\derivatives\meegxer\sub-01\eeg\sub-01_task-TASK_desc-clean_meegxer.json`
      reports `model ica: reused`.

### B7. In the GUI

- [x] `uv run meegxer-gui`; Input → *File*; set the path to a raw recording of the
      dataset; mode shows OFFLINE.
- [x] *+* → Outputs → *BIDS writer*; Run offline: the derivative appears in
      `DS\derivatives\meegxer` with its `_meegxer.json`.

### B8. Result

| Item | Value / result | Notes |
|---|---|---|
| Dataset (name / source), subjects, task, format | ds004504 (OpenNeuro), sub-001 to sub-009, eyesclosed, EEGLAB .set | |
| B3 single recording | pass | |
| B4 EEGLAB / MNE-BIDS read-back | pass | 0.3.1 (main after M9.8), Linux, sub-001: EEGLAB (Octave, `pop_loadset` + `eeg_checkset`) loads 19 ch, labels in order, 500 Hz, 599.8 s; it notes "xmax adjusted" (eeglabio 0.1.4 writes xmax = n/srate, one sample late; harmless). MNE-BIDS reads it, 19 ch; PSD below 0.6 Hz 3e-9 → 1e-14 V²/Hz, 49–51 Hz at its neighbours' level |
| B4 validator on derivatives (errors / warnings) | pass | no errors; TOO_FEW_AUTHORS only (after PR #54) |
| B5 whole dataset: done / failed, time per recording | done | not measured |
| B5 rerun skip, interrupt and resume | pass | |
| B6 ICA (blinks reduced, session check) | pass | Same run: ICA removed 3 components, all ICLabel eye (≥ 0.92); frontal (Fp1/Fp2, 0.5–8 Hz) events over 75 µV 15 → 0, p99.9 86 → 17 µV. Alpha (8–12 Hz, all channels) 35 % lower than without ICA: eye-component content in frontal channels |
| B7 GUI offline BIDS writer | pass | |

## C. Templates and sample data (needs the internet)

The tests use fake fetchers; this checks the real downloads (ERP CORE from
osf.io, EEGBCI from physionet.org). Use an empty sample folder:
`set MEEGXER_SAMPLE_DIR=C:\meegxer-samples` (or `export` on macOS/Linux).

1. `uv run meegxer templates` lists three templates and both samples, with
   0 of 1 and 0 of 109 subjects fetched.
2. `uv run meegxer new erp erp.json --sample`, then the `meegxer run …` line it
   prints without `--subjects`. Expect sub-001 downloaded once, then
   `derivatives\meegxer\sub-001\eeg\sub-001_task-flanker_desc-clean_epo.fif` and
   `_ave.fif`. In MNE: `mne.read_evokeds(…)` gives four ERPs (compatible and
   incompatible flankers, target left and right); no response epochs.
3. `uv run meegxer new rest rest.json --sample`, then run it with
   `--subjects 001,002`: two subjects downloaded, four recordings done
   (`resteyesopen`, `resteyesclosed`), each with `_psd_features.tsv` and
   `_bands_features.tsv`. Run it again with `--subjects 001,002,003`: only 003
   is downloaded; 001 and 002 are skipped as done.
4. GUI: *New…* → *ICA cleaning*, tick *Use the sample data*: a progress box
   while subject 001 downloads, then the chain (Input on the sample, high-pass,
   reference, ICA, BIDS writer). *Recording…* shows 64 channels with positions.
   *▶ Run offline* with *Subject* `001` runs it; with *Subject* empty it runs
   every subject, downloading each in turn (stop it after a few).
5. The BIDS validator on the sample folder: no errors.

| Item | Value / result | Notes |
|---|---|---|
| C1 listing | pass | |
| C2 ERP CORE ERPs (labels, count) | pass | 98/100/99/100 |
| C3 EEGBCI per-subject fetch, rerun | pass | |
| C4 GUI New from template with the sample | pass | no button to terminate the run, no downloading progress bar |
| C5 validator on the sample dataset | pass | with warnings |

## D. Batch workers and QC reports

1. On a BIDS dataset of at least four subjects (e.g. the EEGBCI sample after
   §C): `uv run meegxer run rest.json --bids DS --jobs 4 --overwrite`. Expect
   the recordings to finish out of order, faster than with `--jobs 1`, and
   `QC summary: …\qc.html` at the end.
2. Open `qc.html`: one row per recording, each linking to its report. A
   report shows the MeegXer table, the input and processed power spectra, and
   (ERP template) the epochs and ERPs with topographies.
3. GUI: *Settings → General → Workers* 4, then an all-subjects offline run:
   the log ends with `QC summary: …`; the views show the last recording.

| Item | Value / result | Notes |
|---|---|---|
| D1 time with --jobs 1 / --jobs 4 (recordings, CPU) | 17.54s, 8.85s | |
| D2 summary and reports | pass | |
| D3 GUI all-subjects run with workers | pass | |

## E. Live ERP view (M10.3)

1. `uv run python tools/live_erp_demo.py C:\meegxer-erp` writes `live_erp.json`
   (a synthetic input played live with `go` and `stop` markers every 1.2 s, and
   an Epochs strip) and its `events.tsv`.
2. `uv run meegxer-gui`, open `live_erp.json`, *Start*. Click the Epochs
   strip's `epochs` rail name: the ERP view replaces the signal view. Within a
   few seconds it shows `go (n=…)` and `stop (n=…)` on Cz, the counts
   growing by one each 2.4 s, the curves flattening toward 0 µV (the
   synthetic input has no evoked response).
3. *Show* `go`: the channels overlaid (butterfly); clicks on the head under
   *Channels* hide some. *Show* `All conditions`: *Channel* opens the head,
   and a click picks the one channel every condition is drawn on.
4. *Reset*: the legend reads `0 epochs`, then the counts start again at 1.
   Change the Epochs strip's `tmax` while it runs: it starts over too.
5. Offline: the ERP template on the ERP CORE sample (§C), *Start*, then the
   epochs rail: four conditions with the counts of C2.
6. The time axis reads ms (-200 … 800). Tick *SEM*: each curve gets a shaded
   band (mean ± SEM) in its colour, narrowing as epochs add up; a condition
   with a single epoch has none.
7. Set the Epochs strip's *baseline* to `custom`, *baseline start* 0.1 and
   *baseline end* 0.3: the live ERP starts over, and each curve now averages
   to zero between 100 and 300 ms. An end before the start, or a period
   outside the epoch, is refused at once with the reason (in the log).

| Item | Value / result | Notes |
|---|---|---|
| E2 live ERP view, counts growing | pass | |
| E3 butterfly and channel choice | pass | |
| E4 reset, and a change upstream | pass | |
| E5 offline ERP view (counts as C2) | pass | |
| E3b head picker: one channel, then the butterfly's channels | pass | |
| E6 ms axis and SEM band | pass | |
| E7 custom baseline (zero over 100–300 ms; refusals) | pass | |
| E8 head picker in the feature view and both review windows | pass | |
| E9 epoch times in ms (50 ms steps); long labels whole; picker buttons readable | passed | |
| E10 amplitude range: zero-centred by default, data range in Settings; y = 0 line | passed | |

## F. XDF input (M10.5)

With the XDF example files (MIT): `git clone
https://github.com/xdf-modules/example-files`, then `clock_resets.xdf`. It
holds a BioSemi EEG stream (8 channels, 100 Hz, 278 s of samples, no units
stated) and a marker stream, recorded across a clock reset: no samples for
274 s at 128.8 s. Your own LabRecorder file works too.

Before you start: `uv run meegxer shutdown`. The GUI uses a daemon that is
already running, so one started before `git pull` would still read XDF files
with the old code; after the shutdown the GUI starts a new one.

1. GUI: *Input → File*, choose `clock_resets.xdf`. The log says `Input: XDF:
   signal stream 'BioSemi', markers from 'MyMarkerStream'`, `8 of 8 channels
   state no unit: taken to be in uV`, `273.869 s of samples lost at 128.760 s
   (marked BAD_gap)` and `10 markers left out` (sent while nothing was
   recorded). The Recording window lists Ch1–Ch8 and the events: Test-1-2-3
   38, XXX 28, Testtest 28, Marker 27, Blah 24, Test 20, BAD_gap 1.
2. *Start* (offline): 278 s of signal (values up to about 1 µV: the file's
   test data), the markers as event lines, a BAD_gap mark at 128.76 s.
3. An Epochs strip on `Marker` (-200 to 800 ms): 27 epochs; the ERP view
   shows them.
4. and 5. CLI (`tools/xdf_check.py`), from the MeegXer folder, with
   `XDF` the path to `clock_resets.xdf` and `OUT` a new folder:
   - `uv run python tools/xdf_check.py write XDF OUT` writes
     `OUT/xdf_epochs.json` (the file as the input, an Epochs strip on
     `Marker`, the recording to `out.set`, the epochs to `out-epo.fif`).
   - `uv run meegxer run OUT/xdf_epochs.json` runs it (F5).
   - `uv run python tools/xdf_check.py check XDF OUT` prints
     `F4: 27 epochs; gaps at 128.76 s; epochs across a gap: 0 (PASS)` and
     `F5: out.set holds 166 events (166 in the XDF file, BAD_gap included)`.

| Item | Value / result | Notes |
|---|---|---|
| F1 streams and notes in the log; channels and events listed | passed | |
| F2 278 s of signal, events in place, BAD_gap at 128.76 s | passed | |
| F3 27 epochs on Marker; ERP view | passed | |
| F4 no epoch across the gap | passed | |
| F5 CLI run with -i clock_resets.xdf | passed | |

## G. EEGLAB decompositions (M10.6)

`uv run python tools/eeglab_ica_demo.py OUT` writes `OUT/ica_demo.set` (the
ICA test recording, 19 channels, with EEGLAB's decomposition and ICLabel
classes) and `OUT/ica_demo_unclassified.set` (without the classes). An EEGLAB
`.set` of your own with ICA works too. First `uv run meegxer shutdown`.

1. GUI: *Input → File*, `ica_demo.set`. At once (before *Start*), the log says
   `EEGLAB decomposition: 18 components on 19 channels start the ICs rail;
   ICLabel classes from the file`; the chain shows an ICs rail starting at the
   Input strip.
2. *Start* (offline), then click the ICs rail's name: 18 components IC01 to
   IC18, coloured by class, each named with its class and probability in
   *Channels*. *Spectrum*: the head plot maps them back on the electrodes.
3. Add an ICA strip: the file's ICs rail ends at its left edge (a bar) and
   ICA's ICs rail goes on from it along the same row.
4. `ica_demo_unclassified.set`: at once, the log says `ICLabel classes
   computed when a run first reads them`; after *Start*, the components have classes too.
5. Writing: `ica_demo.set`, an ICA strip, then *Output → Save as .set*
   `OUT/clean.set`; *Start*. Open `clean.set` in EEGLAB if you have it
   (*Tools → Inspect/label components*: N components with their classes, N =
   18 less the components the ICA strip removed: the eye and muscle
   components at or above its removal threshold, 0.9),
   or `uv run python -c "import mne; print(mne.preprocessing.read_ica_eeglab(r'OUT/clean.set'))"`
   (`N ICA components`). Add a re-reference strip before the writer and run
   again: the log says `ICA decomposition not stored: … transforms the
   channels after it`.

| Item | Value / result | Notes |
|---|---|---|
| G1 the log note; the ICs rail from the Input strip | passed | |
| G2 components with classes; the head plot | passed | |
| G3 an ICA strip ends the file's rail | passed | |
| G4 classes computed for the unclassified file | passed | |
| G5 the written `.set` keeps the ICA (EEGLAB or MNE); none after a re-reference | passed | |

## H. Python API (M10.7)

In the MeegXer folder after `git pull` and `uv sync --all-packages`:

```bash
uv run python tools/api_check.py --plot
```

With no recording named, it uses the ERP CORE flanker sample (downloaded the
first time, unless §C already did) and its most frequent event. For your own recording
with events (a `.set`, `.edf`, `.fif`, …), name it, and optionally one of its
event labels (the script lists them):
`uv run python tools/api_check.py C:\data\sub-01.set [LABEL] --plot`. The
script band-passes (1 to 30 Hz) and cuts epochs on the event (-200 to 800 ms)
with `meegxer.api.run`, from an `mne.io.Raw` and from the file.

1. It prints `H1 Raw: … annotations (the input: …)`: as many annotations as
   the input has; MNE's browser shows the cleaned recording with them.
2. `H2 Epochs: N on 'EVENT', -200 to 800 ms`; MNE's ERP figure looks like
   an ERP of that event.
3. `H3 from the file: N epochs (the same)`.
4. In your own Python (IPython or Jupyter, in the same environment):
   `from meegxer.api import run` and a pipeline of yours saved from the GUI
   (*Save*), e.g. `run("my_pipeline.json", raw)`: it returns an `mne.io.Raw`.

MNE ICA files: `uv run python tools/mne_ica_demo.py OUT` writes
`OUT/ica_demo_raw.fif` (the ICA test recording) and `OUT/ica_demo-ica.fif`
(MNE's own ICA of it: 15 components, component 1 marked excluded). An MNE ICA
of your own recording works too. First `uv run meegxer shutdown`.

5. GUI: *Input → File*; in the input's settings, *File* `ica_demo_raw.fif`
   (the recording), then *MNE ICA file* `ica_demo-ica.fif` (the field below
   it; both take `.fif`, and an ICA file chosen as *File* says so). At once the log says `MNE
   ICA decomposition: 15 components on 19 channels start the ICs rail; ICLabel
   classes computed when a run first reads them` and that the file marks
   component 1 for removal; the chain shows the ICs rail from the Input strip.
   After *Start*, its tap shows IC01 to IC15 with classes, one readable row
   each in *Channels*. Add a *Power spectrum* strip and set its *Reads* to
   *ICs (Recording file)*: the log says `Power spectrum reads ICs (Recording
   file).`; remove it again. A re-reference or the MNE ICA writer has no
   *Reads* box: the signal is all they read (spec 0.2.22).
6. Add an ICA strip after the input and *Output → MNE ICA file (.fif)*; in
   its *File*, *Browse…* and type `clean`: it becomes `clean-ica.fif` (MNE's
   convention). *Start*. In Python:
   `mne.preprocessing.read_ica(r"OUT/clean-ica.fif")` shows the ICA strip's
   18 components with the removed ones marked for exclusion (`ica.exclude`:
   those `ica.labels_` names eye blink or muscle artifact at or above the
   strip's removal threshold, 0.9) and ICLabel's classes in `ica.labels_`. Without an ICA strip (and no ICA on the input) the log
   says `no ICA decomposition before it`.
7. Python: `run(PIPELINE, raw, ica=r"OUT/ica_demo-ica.fif",
   output="input:ics")` returns the 15 components as an `mne.io.Raw`.

| Item | Value / result | Notes |
|---|---|---|
| H1 Raw back, with the input's annotations | passed | |
| H2 Epochs on the event; the ERP | passed | |
| H3 the same from the file | passed | |
| H4 a GUI pipeline from your own Python | passed | |
| H5 an MNE ICA file starts the ICs rail (GUI) | passed | |
| H6 the MNE ICA writer; `read_ica` reads it | passed | |
| H7 `ica=` in Python | passed | run by Claude (script; the maintainer ran H1–H6) |

## I. Undo and redo (M10.10)

Already run by Claude, offscreen through the real window
(`test_gui_undo.py` and a driven window): Undo and Redo of an added strip, three quick
steps of a value as one undo, the shortcuts, *Open…* starting a new history,
and a live run where an undone setting reaches the pipeline without a
restart. On your machine (Windows), in the GUI:

1. Add a strip, then *↶ Undo*: it goes; *↷ Redo*: it is back. The log says
   `Undo: added …` and `Redo: added …`.
2. Click the high-pass's *Low cut-off* and scroll it a few steps; Ctrl+Z
   once: it is back to its first value. Ctrl+Y (or Ctrl+Shift+Z) redoes it.
3. Type in a text field (e.g. an Epochs strip's events) and press Ctrl+Z
   while it has the focus: the text's own undo, not the chain's.
4. *Start* live, change the high-pass, Ctrl+Z: the pipeline keeps running
   (no "Restarting" in the log) with the old value.

| Item | Value / result | Notes |
|---|---|---|
| I1 Undo and Redo of a strip | passed | |
| I2 a scrolled value undoes in one step; Ctrl+Y | passed | |
| I3 Ctrl+Z in a text field undoes its text | passed | |
| I4 live: a setting undone without a restart | passed | |

## J. Review report (review step 6a)

Already run by Claude, offscreen through the real window, with the data
below: both subjects reviewed, `qc.tsv` with the reviewer, marks, verdicts
and viewed %, and *QC summary* shown. On your machine (Windows):

`uv run python tools/review_demo.py OUT` writes two small BIDS datasets (2
subjects, 60 s, an EOG channel with 4 blinks each) and a pipeline next to
each: `OUT/j/review.json` (blink detector → Review asking about its blinks →
BIDS writer, every subject) and `OUT/k/two_reviewers.json` (§K). First
`uv run meegxer shutdown`.

1. GUI: *Open…* `OUT/j/review.json`; *Run offline*; give your name. Each
   subject's review window opens in turn: answer its blink suggestions (Y or
   N), mark a span or two (drag, then *Reject* or *Annotate*), page through
   to the end, *Save marks and continue*.
2. When the run is done, *QC summary* opens `qc.html`: a row per subject with
   `review1_reviewer`, `review1_marks`, `review1_verdicts`,
   `review1_viewed_percent`. Its report link (or
   `OUT/j/ds/derivatives/meegxer/sub-01/eeg/sub-01_task-rest_desc-clean_report.html`)
   has a *Review (review1)* section with the same, and the marks per label.

| Item | Value / result | Notes |
|---|---|---|
| J1 the report's Review section | passed | run by Claude offscreen (tools/review_demo.py data); how it looks on Windows unchecked |
| J2 the review columns in the QC summary | passed | run by Claude offscreen; qc.html rendered |

## K. Two reviewers (review step 6b)

Already run by Claude, offscreen through the real window, with the data of
§J's tool: A's run reviewed both subjects as reviewer 1 and stopped ("needs a
second reviewer"); B's run asked "Reviewer 2 of 2" (A's marks hidden), then
"Resolve" with only the disagreements; `qc.tsv` has `review1_raters` "A, B"
and `review1_kappa`. On your machine (Windows), one person can play both
reviewers by giving a different name each run:

1. *Open…* `OUT/k/two_reviewers.json`; *Run offline*; name **A**. Each
   subject's window says *Reviewer 1 of 2*: answer the blinks, mark a BAD
   span (e.g. 25–27 s), save. The run then ends with "needs a second
   reviewer: A reviewed as reviewer 1" for each subject (expected: listed as
   failed).
2. *Run offline* again; name **A** again: the same message (A cannot be
   reviewer 2).
3. *Run offline*; name **B**. *Reviewer 2 of 2*: none of A's marks are shown.
   Answer the blinks, mark BAD at 25–27 s (as A) and at 44–46 s (A did not),
   save. Then *Resolve*: the heading gives Cohen's kappa; the suggestions list
   only the 44–46 s span, *From* reviewer 2 (B). Answer it, save.
4. *QC summary*: `review1_raters` "A, B" and `review1_kappa` per label.

| Item | Value / result | Notes |
|---|---|---|
| K1 reviewer 1, then refused as reviewer 2 | passed | run by Claude offscreen, A twice |
| K2 reviewer 2 blind | passed | run by Claude offscreen |
| K3 the resolve window: disagreements, kappa | passed | run by Claude offscreen; raters A, B, kappa BAD 0.65 in qc.tsv |


## L. LDA classifier (M11.3)

Already run by Claude: the CLI run, the GUI offline run (offscreen, through
the real window) and the live run through the daemon. Steps 1 and 2 need
nothing but the repository. Step 3 plays the recording in real time (about
2 minutes).

1. `uv run python tools/lda_demo.py OUT`, then
   `uv run meegxer run OUT/csp_lda.json`: "fitted: csp1, lda1".
   `OUT/mi_lda.set` has the cues (`left`, `right`) and LDA's `pred_left` and
   `pred_right` events, one per CSP window (every 0.25 s).
2. GUI: *Open…* `OUT/csp_lda.json`.
   - The LDA strip draws from the CSP rail and adds to Events.
   - Its *Reads* says *Nearest (CSP)*.
   - *Run offline*, then click the LDA strip's tap. The feature view shows
     two probabilities over time, swapping at the trials.
3. Live: switch the input to live and *Run*. Then:
   - Calibrate *CSP* for 40 s. Once it is ready, calibrate *LDA* for 40 s.
   - Both turn ready, and LDA's tap shows the probabilities as they come.
   - *Stop*: the live `.set` has the cues and, from LDA's calibration on,
     the `pred_` events.
4. Real data (optional, needs the download): the EEGBCI sample's motor
   imagery runs, with *Classes* `T1, T2` on CSP and LDA.

| Item | Value / result | Notes |
|---|---|---|
| L1 CLI run, events in the .set | passed | run by Claude; 583 `pred_left`, 374 `pred_right`; every in-trial window matched its cue (training data) |
| L2 GUI offline: chain, *Reads*, the LDA tap | passed | run by Claude offscreen |
| L3 live: CSP then LDA calibrated, events in the live .set | passed | run by Claude through the daemon and the CLI; both ready, p95 latency 3.6 ms; events in the live .set after the fix |
| L4 real data | passed | by the maintainer (EEGBCI, T1/T2) |

## M. Keyboard sink (M11.4)

Already run by Claude on a virtual X display (Xvfb): the live CSP → LDA
pipeline with a keyboard strip. Before arming, nothing was pressed; once
armed, the presses arrived at ≤ 2 per second; *Disarm*, Esc and *Stop* each
stopped them. On your machine (Windows), where the keys really land:

1. `uv run python tools/lda_demo.py OUT`, *Open…* `OUT/csp_lda.json`, add
   *Keyboard (key presses)* at the end (Actions). Its keys default to
   `pred_left=left, pred_right=right`.
2. Live: *Run*, calibrate CSP (40 s) then LDA (40 s). Open Notepad (or any
   text field) beside MeegXer.
3. Select the keyboard strip: *Arm*. The strip turns red ("ARMED · Esc
   disarms"). Notepad's cursor moves left and right, at most twice a second.
4. Press Esc: it disarms (the log says "disarmed by Esc"). Arm again, then
   *Stop*: disarmed. Run again: it starts disarmed.
5. *?* (top right): the About box says MeegXer is not a medical device.

| Item | Value / result | Notes |
|---|---|---|
| M1 nothing pressed until armed | passed | run by Claude (Xvfb, daemon + CLI): 0 presses in 5 s disarmed; arming before *Run* refused |
| M2 presses at most 2/s once armed | passed | run by Claude (Xvfb): 14 presses in 10 s, left and right, never closer than 0.5 s; the rest counted as dropped |
| M3 Esc, *Disarm*, *Stop* disarm | passed | run by Claude (Xvfb): 0 presses after each; the GUI's *Arm* turns the strip red, *Stop* clears it (offscreen) |
| M4 on Windows: keys land in another app | passed | |
| M5 About box statement | passed | |

## N. SSVEP → keypress demo (M10.9, M11's exit criterion)

Already run by Claude, on a virtual X display (Xvfb) with real key presses.
- Offline: 156 of 156 detections in the targets' looks were correct.
- Live, armed: 74 presses in 60 s (at most 2/s); all 67 in-look detections
  correct; p95 latency 2.6 ms.
- The GUI armed it offscreen (screenshot checked).

On your machine:

1. `uv run meegxer demo ssvep OUT`. *Open…* `OUT/ssvep_keys.json`.
   It is the *SSVEP BCI (keys)* template reading the demo recording instead
   of an amplifier.
2. Live, *Run*. Tap the SSVEP strip: four scores (8, 10, 12, 15 Hz), the
   target's highest during each 5 s look.
3. Arm the keyboard strip with Notepad beside MeegXer. The arrow keys follow
   the targets: 8 Hz left, 10 right, 12 up, 15 down. At most 2 per second.
4. *New…* → *SSVEP BCI (keys)*: no sample checkbox; the input is LSL (your
   amplifier's stream name).

| Item | Value / result | Notes |
|---|---|---|
| N1 detections offline | passed | run by Claude; 156/156 in-look windows correct |
| N2 live keys follow the targets | passed | run by Claude (Xvfb); 74 presses in 60 s; 67/67 in-look detections |
| N3 the template (New…) | passed | run by Claude (CLI `meegxer new ssvep_bci`; the dialog hides the sample) |
| N4 on Windows, keys in another app | passed | |

## O. Shortcuts (M11.6)

Already run by Claude on Linux: `meegxer-gui --create-shortcut` wrote
`~/.local/share/applications/meegxer.desktop`, whose command starts MeegXer,
and `--remove-shortcut` removed it. Windows and macOS were run only with the
system calls faked, so they need a real machine:

1. Windows: `meegxer-gui --create-shortcut` (PowerShell). *MeegXer* is in
   the Start menu and on the desktop. Each starts MeegXer with no console
   window behind it.
2. `meegxer-gui --remove-shortcut`: both are gone.
3. (0.5.0b4) Make them again: the Start menu entry, the desktop shortcut and
   the window (its title bar and the taskbar) show MeegXer's icon (amber
   faders and a teal trace on a dark square), not Python's.

| Item | Value / result | Notes |
|---|---|---|
| O1 Linux menu entry starts MeegXer | passed | run by Claude |
| O2 Windows Start menu and desktop, no console | passed | |
| O3 remove | passed (Linux) | passed on Windows |
| O4 MeegXer's icon on the shortcuts and the window | Linux: the `.desktop` file names the SVG; the ICO drawn by Qt (tests) | needs Windows: how it looks |

## P. BIDS input picks from the dataset

Already run by Claude, offscreen through the real window, on the dataset of
`tools/review_demo.py` (2 subjects, task `rest`). Before a folder is chosen,
the four choices are greyed out. With the folder, *Subject* lists *Every
subject*, 01 and 02, and *Task* lists *Any task* and rest. Subject 01 with
*Any task* reads that recording. Advanced mode lets you type values.

1. *Input* → *BIDS recording*. In its settings, *Dataset folder* comes first.
   Pick a BIDS dataset of yours, e.g. one with sessions or several tasks.
2. *Subject*, *Session*, *Task*, *Run* list what the dataset has. Picking a
   subject narrows the others to that subject's recordings.
3. *Advanced*: the same lists, and you can type a value; a value not in the
   dataset shows as "(not in the dataset)" in Friendly mode.
4. *Run offline* with one subject picked and *Any task* (a one-task
   dataset): it reads that recording.

| Item | Value / result | Notes |
|---|---|---|
| P1 folder first; greyed until chosen | passed | run by Claude offscreen |
| P2 lists narrowed by the other picks | passed | run by Claude offscreen (and test) |
| P3 typing in Advanced mode | passed | run by Claude offscreen |
| P4 on your datasets (sessions, several tasks) | passed | |

## Q. Classes from the events; true classes on the view

Already run by Claude, offscreen through the real window, on
`tools/lda_demo.py`'s pipeline. LDA's *Classes* listed the recording's labels
(left, right). After *Run offline*, LDA's view drew 10 true-class bands in the
first 60 s, in the colours of the two probability lines.

1. *Open…* your L4 pipeline (EEGBCI, `s01_mi.set`). Select *CSP*: *Classes*
   is a list of the recording's labels (T0, T1, T2) to tick. Untick T0 if
   ticked, tick T1 and T2. Do the same on *LDA*.
2. *Advanced*: the same list, plus a text box where any label can be typed.
3. *Run offline*, tap LDA: each T1 and T2 trial is a band behind the lines,
   in the colour of its class's probability line. Tap CSP: the same bands.

| Item | Value / result | Notes |
|---|---|---|
| Q1 classes picked from the events | passed | run by Claude offscreen (and test) |
| Q2 typing in Advanced mode | passed | test |
| Q3 true-class bands on LDA's and CSP's views | passed | run by Claude offscreen (screenshot) |
| Q4 on the EEGBCI data | passed | CSP prediction swapped between T1/T2* |
| Q5 CSP's bands: neutral, named at the top (Q4's note) | passed | run by Claude offscreen (lda_demo; screenshot) and test |

## R. A chosen recording is shown at once

Already run by Claude, offscreen through the real window, with
`tools/lda_demo.py`'s `mi.edf`. *Input* → *Recording file*; choosing the file
showed its signal at once ("Main: Input"), with the `left` and `right` cues
marked, and the log line "The recording, as read". *Run offline* then ran the
chain.

1. Offline, *Input* → *Recording file*, *Browse…* one of your recordings
   (a large one too).
2. Its signal appears without pressing *Run offline*, with its events
   marked; the view scrolls through it.
3. *Run offline*: the chain runs as before; its taps show their output.

| Item | Value / result | Notes |
|---|---|---|
| R1 signal and events shown at once | passed | run by Claude offscreen (and test) |
| R2 Run offline afterwards | passed | run by Claude offscreen (and test) |
| R3 on your recordings, a large one too (how long it takes) | passed | take time related to the length as expected*, may display a prompt "loading" etc. |

## S. Epoch files as the input

Already run by Claude, offscreen through the real window, with 120 synthetic
P300 epochs (24 `target`, 96 `standard`, -0.2 to 0.8 s) saved as `-epo.fif`
and as an epoched `.set`. Choosing either file opened the ERP view at once
(`input:epochs · 120 epochs`), the target's peak at 300 ms; the Epochs rail
started at the Input strip; the log said "Epochs file: 120 epochs of 1 s
(standard 96, target 24), joined end to end; …". *Run offline* then ran the
chain.

1. Offline, *Input* → *Recording file*, *Browse…* an epochs file of yours:
   an MNE `-epo.fif`, or an EEGLAB `.set` saved after epoching.
2. The ERP view opens at once, one line per label with its count; the log
   says how many epochs of each label were read.
3. The chain's *Epochs* rail starts at the Input strip. Click *Input*'s
   signal tap: the epochs, end to end, each label marked at its time 0.
4. Add *Epochs and ERPs file* (or *Review epochs*) after the input, with no Epochs
   strip, and *Run offline*: it writes (or shows) the file's epochs.

| Item | Value / result | Notes |
|---|---|---|
| S1 ERP shown at once (`-epo.fif`, epoched `.set`) | passed | run by Claude offscreen (and tests) |
| S2 epochs and labels in the log; labels in the class pickers | passed | run by Claude offscreen (and test) |
| S3 the epochs written back without an Epochs strip | passed | test (`-epo.fif` round trip) |
| S4 on your epochs files (EEGLAB, MNE) | passed | |

## T. The window fits a laptop screen

Already run by Claude, offscreen through the real window, at 1024 × 700,
1280 × 720, 1366 × 768 and 1920 × 1080, running live, with the normal text
size and with text 40 % larger (as Windows draws it wider): the window took
each size (its minimum width is 563 pixels, 687 with the larger text). With
the larger text at 1024 pixels, *Friendly*/*Advanced* folded into the »
button; the status line started with "● running" and ended in "…".

1. On your laptop (Windows), start MeegXer: the top bar is on screen,
   nothing cut off at the right. If the window is narrow, the » at the
   toolbar's end holds the buttons that did not fit.
2. *Save…*'s arrow lists *Save pipeline…*, *Save session…* and *Share
   session…*. ↶ and ↷ undo and redo (their tooltips say so).
3. *Start*: the status line starts with "● running"; hover it for the whole
   line. Make the window narrower: the line shortens at its end (the state
   stays), the window does not grow past the screen.
4. *Settings* → *Appearance* → *Text size* 150 %: the window still fits;
   more buttons fold into ».
5. Drag the window's bottom edge up: the signal view keeps its height while
   the settings and log shrink.

| Item | Value / result | Notes |
|---|---|---|
| T1 the top bar fits, nothing cut off; » holds the rest | passed | run by Claude offscreen (and test, text 100 and 140 %) |
| T2 Save's arrow; ↶ ↷ | passed | test |
| T3 the status line shortens, the state stays, the window keeps its size | passed | run by Claude offscreen (and test) |
| T4 on your laptop (Windows, its screen scaling, text size 150 %) | passed | by the maintainer (» showed nothing at first; fixed in #159, T5) |
| T5 » opens a menu; its items work (Advanced, the time span) | passed | by the maintainer on Windows; run by Claude offscreen (and tests) |

## U. Errors in words; a clean start for each pipeline

Already run by Claude, offscreen through the real window: *Recording file*
with no file (no error; the view says to choose it; *Run offline* says
"Cannot start: choose the recording file on the Input strip"), a missing
file ("Could not read the input: input file not found: …"), "Reading the
recording…" while `mi.edf` loaded, the ERP template after it (no trace of
`mi.edf` left), and LSL with no such stream ("● running" while looking, then
"The pipeline stopped: no LSL stream named 'NoSuchAmp' found").

1. Start MeegXer: the empty view says "Press Start to see the signal".
2. Offline, *Input* → *Recording file*: no error in the log; *Run offline*
   says what to choose.
3. Choose a large recording: "Reading the recording…" until it shows.
4. *New…* → a template: the last recording's signal and events are gone.
5. Live, *Input* → *LSL stream*, a name no amplifier sends, *Start*:
   "running" while it looks, then the log says no such stream was found.
   *Start* again works (no "stop the running pipeline" refusal).

| Item | Value / result | Notes |
|---|---|---|
| U1 no error before a file is chosen; what to choose | passed | run by Claude offscreen (and test) |
| U2 errors in words | passed | run by Claude offscreen (and test) |
| U3 "Reading the recording…" | passed | run by Claude offscreen (and test) |
| U4 a template starts clean | passed | run by Claude offscreen (and test) |
| U5 LSL: why it stopped; Start again | passed | run by Claude offscreen (and core test) |
| U6 on your machine, a real amplifier switched off | passed | maintainer, a real headset over LSL |

## V. Readable strips and settings

Already run by Claude, offscreen through the real window, on the ERP,
resting-state and SSVEP templates and `mi.edf`: two-line names ("FIR filter
/ (zero-phase)", "Keyboard (key / presses)"), wrapped values ("Average of all
/ channels"), no strip cut off at the bottom, "every subject" and "any" on a
BIDS input without a folder (with "choose the BIDS dataset folder on the
Input strip" in red), "7 ch · 160 Hz · 4:00" on the Input strip once
`mi.edf` was read, arrows on every number field, and the custom baseline
fields greyed out until *Baseline* was *Custom*.

1. *New…* → each template: every strip's name is whole or on two lines;
   nothing is cut off at a strip's bottom (also with *Settings* →
   *Appearance* → *Text size* raised).
2. A BIDS or file input with nothing chosen says what to choose, in red;
   after choosing a file it shows channels, rate and length.
3. Any number field: its ▲ ▼ arrows show and work.
4. The Epochs strip: *Baseline start* and *end* are grey until *Baseline*
   is *Custom*; *Baseline*'s choice shows whole.
5. An LSL input: LIVE is readable.

| Item | Value / result | Notes |
|---|---|---|
| V1 names and values on two lines; nothing cut off | passed | run by Claude offscreen (and tests, text size 100 and 160 %) |
| V2 the input says what it needs, then what it read | passed | run by Claude offscreen (and test) |
| V3 spin-box arrows | passed | run by Claude offscreen (and test) |
| V4 custom baseline fields | passed | run by Claude offscreen (and test) |
| V5 on Windows (its fonts, its scaling) | passed | maintainer, Windows |

## W. Detect the LSL streams

Already run by Claude, offscreen through the real window with real LSL
outlets on the same machine: *Live*, *Input* → *LSL stream*, *Detect…* with
nothing sending ("No LSL streams found: is the amplifier's LSL app
sending?"), then with a 4-channel EEG stream and a marker stream: *Stream
name*'s menu listed only "FakeAmp · EEG · 4 ch · 250 Hz · on vm", *Marker
stream*'s only "Stim · Markers · 1 ch · irregular · on vm"; picking them
filled both names, and *Start* streamed the signal.

1. Your amplifier's LSL app off (or not linked): *Live*, *Input* → *LSL
   stream*, select the Input strip, *Detect…* next to *Stream name*: it says
   none was found.
2. The amplifier on and linked: *Detect…* lists it (name, type, channels,
   rate, the computer sending it). Pick it: *Stream name* is filled.
3. With a marker stream (PsychoPy, …): *Detect…* next to *Marker stream*
   lists it, not the amplifier.
4. *Start*: the signal shows.

| Item | Value / result | Notes |
|---|---|---|
| W1 none found, said in words | passed | run by Claude offscreen (and test) |
| W2 a signal stream listed and picked | passed | run by Claude offscreen (and test) |
| W3 marker streams listed apart | passed | run by Claude offscreen (and test) |
| W4 your amplifier, on Windows | | |

## X. Sterile mode (Docker or Podman)

Already run by Claude on Linux (Docker 29), through the real window offscreen
and the CLI: `meegxer sterile build` (with this environment's proxy
certificate added by hand; CI builds it unmodified) and `meegxer sterile
check`; the *Sterile* button on, an offline run of a 4-channel recording
through high-pass and notch: the `meegxer-sterile` container ran during it
(`docker ps`), the log said so, the run finished; `meegxer daemon --sterile`
live at 16 ch / 500 Hz: `"sterile": true`, the same samples as a local run,
2–3 ms per strip per block (`docs/STERILE.md`); inside the container the
network is unreachable and the filesystem read-only; every built-in strip
gives the local output exactly (CI, in the container).

1. Docker Desktop started on Windows (*Engine running*; before that,
   `meegxer sterile check` says "docker is installed but not running: start
   Docker Desktop…"). `meegxer sterile build`: it ends with
   `built meegxer-sterile:VERSION` (a few minutes the first time);
   `meegxer sterile check` says it is up to date.
2. The GUI: switch *Sterile* on (top bar). New… → the resting-state template
   with its sample data, *Run offline*: the log says `Offline run started
   (Sterile).`; Docker Desktop shows a `meegxer-sterile` container while it
   runs; the views look as without Sterile.
3. Switch *Sterile* off and run it again: the same spectra.
4. Live from your amplifier (LSL) with *Sterile* on: the status says
   `● running (Sterile)`; note the delay and late blocks it shows, and
   compare with *Sterile* off.
5. Without the image (`docker image rm meegxer-sterile:VERSION`), switch
   *Sterile* on: the GUI offers to build it; *Yes*: the build's lines in the
   log, then "The Sterile image is built".

| Item | Value / result | Notes |
|---|---|---|
| X1 the image on Windows | passed | maintainer, Docker Desktop (after the fixes for a stopped engine and UTF-8 output) |
| X2 an offline run in the container | passed | maintainer, Windows |
| X3 the same output without | passed | maintainer, Windows |
| X4 live: delay and late blocks, Sterile and not | passed | maintainer, Windows, headset over LSL: Sterile on, delay 4 ms, 1 late block |
| X5 the GUI builds a missing image | passed | maintainer, Windows |

## Y. A custom script in Sterile mode

Already run by Claude on Linux (Docker 29): `meegxer-plugin add --script` of
a live high-pass script, `meegxer run` with it and with `--sterile`: the
script ran in a `meegxer-sterile` container of its own (`python -m
meegxer.plugins.sterile_script`, network `none`) and the written `.set` is
identical to the local run's; with an edited MeegXer, the run was refused
until the image was rebuilt. In CI's container job the Sterile tests run a
script strip in the image next to built-in strips, output identical. Run
again in the GUI (offscreen, Docker 29) on 2026-11-19, this found two faults,
fixed since: a Sterile run reused the local run's cached output (no container
started), and an edited script gave its old output (the cache and Python's
`.pyc` did not know the code changed).

1. Pull and `uv sync --all-packages`, then `uv run meegxer sterile build`
   (MeegXer changed, so `meegxer sterile check` says it is out of date).
2. In the GUI, *+ Add strip → ✎ Add a custom script…*: one of yours, or the
   example in `docs/CUSTOM_SCRIPTS.md`. Put it in a chain with a built-in
   strip.
3. *Sterile* on, run it (offline, or live from your headset): Docker
   Desktop shows a `meegxer-sterile` container for the script as well as the
   worker; the output is the same as with *Sterile* off.
4. Edit the script (say, a default), run again with *Sterile* on: the new code
   runs, with no image rebuild.

| Item | Value / result | Notes |
|---|---|---|
| Y1 the image rebuilt | passed | Windows agent (Windows 11, Docker Desktop 29.6.2, Python 3.14); at first only with `PYTHONUTF8=1` (a redirected build crashed, fixed in #199); retest: an uncached build redirected to a log, no `PYTHONUTF8`, exit 0 |
| Y2 a custom script in a chain | passed | Windows agent: CLI and the GUI offscreen |
| Y3 it runs in the container, same output | passed | Windows agent: `meegxer-sterile` containers seen; local and Sterile `.set` max difference 0.0 |
| Y4 an edited script, no rebuild | passed | Windows agent: the edit (×0.5) took effect in Sterile mode, equal to local |

## Z. An epochs script (`process_epochs`)

Already run by Claude on Linux: `meegxer-plugin new lab_reject --kind epochs`,
`meegxer-plugin run --script lab_reject.py -i rec_raw.fif` ("kept 3 of 4
epochs (go 2, stop 1)": the epoch with a 300 µV artefact dropped),
`meegxer-plugin add --script`, then `meegxer run` with Epochs → the script →
an epochs writer on its rail (the `-epo.fif` holds the three kept epochs, at
their events' samples); in the GUI (offscreen) the script after an Epochs
strip reads the *Epochs* rail and writes *Epochs·2*, its threshold shown as
100 µV, and after *Run offline* the ERP taps count go 2, stop 2 on *Epochs*
and go 2, stop 1 on *Epochs·2*; in Sterile mode (Docker 29, image built from this code) the kept
epochs are the local run's.

1. `uv run meegxer-plugin new lab_reject --kind epochs`, then
   `uv run meegxer-plugin run --script lab_reject.py -i REC --epochs
   tmin=-0.2` on a recording of yours with events (an ERP CORE sample from
   *New…* is fine): it says how many epochs it kept, per label.
2. In the GUI: an Epochs strip, then *+ Add strip → ✎ Add a custom script…*
   `lab_reject.py` after it, and an ERP tap on its rail (*Epochs·2*); run
   offline: the ERP view of *Epochs·2* has fewer epochs than *Epochs*, and
   fewer again when you lower *Removal threshold* (to 50 µV, say; at 40 µV
   the helper's recording keeps none).
3. The same with *Sterile* on (after `meegxer sterile build`): the same counts.

| Item | Value / result | Notes |
|---|---|---|
| Z1 `run` counts the epochs kept | passed | Windows agent: "kept 40 of 40 epochs (left 22, right 18)"; stdin from `NUL` gave an `EOFError` traceback at the notice (fixed in #201; retest: refuses, says `--accept-risk`) |
| Z2 the GUI: Epochs·2 with fewer epochs | passed | Windows agent, GUI offscreen: the script after Epochs reads its rail; 25 µV keeps 14 of 40, 20 µV none |
| Z3 the same in Sterile mode | passed | Windows agent: 25 µV keeps 14 (6 + 8), as local |

## AA. A script folder

Already run by Claude on Linux: a folder `lab_method/` (`main.py` defining
`process`, a helper package `lib/`, `data/gain.npy` read next to `main.py`):
`meegxer-plugin run --script lab_method/ -i rec_raw.fif` and `add --script
lab_method/` (strip `script.lab_method`); `meegxer run` with it, with and
without `--sterile` (Docker 29: the folder sent into the container, the
written `.set` identical); a changed data file changes the session's
`sha256`, so `meegxer run SESSION` refuses until it is saved again; in the
GUI (offscreen), *+ Add strip → ✎ Add a script folder…* adds it as one strip.

1. Make a folder of your own code: one `.py` with `process` (or another
   entry), a helper module it imports, a data file it reads with
   `Path(__file__).parent`.
2. In the GUI: *+ Add strip → ✎ Add a script folder…*, pick the folder, run
   offline: it runs as one strip named after the folder.
3. *Sterile* on, run again: the same output (the folder is sent in whole).

| Item | Value / result | Notes |
|---|---|---|
| AA1 the folder added as one strip | passed | Windows agent, GUI offscreen: `script.lab_method` |
| AA2 it runs, helpers and data found | passed | Windows agent: the gain from `data/gain.npy` applied (×2.000) |
| AA3 the same in Sterile mode | passed | Windows agent: max difference 0.0 |

## AB. A script's extra packages (`REQUIRES`)

Already run by Claude on Linux: a script with `REQUIRES = ["pyriemann"]`
was refused by `meegxer-plugin add` while pyRiemann was not installed (the
message names `uv tool install --prerelease allow --with pyriemann meegxer`);
after `uv pip install pyriemann` it was added, a session recorded
`requires: {"pyriemann": VERSION}`, and with `--sterile` the run was refused
("the Sterile image … lacks pyriemann==VERSION … run `meegxer sterile build`
again") until the image was built again (Docker 29), then gave the local
run's output.

1. Write a script that imports a package MeegXer does not ship (pyRiemann,
   say) with `REQUIRES = ["pyriemann"]`, and add it in the GUI (*Add a custom
   script…*): it is refused, naming the install command.
2. Run that command (your MeegXer is a uv tool install), add the script again,
   run it.
3. Switch *Sterile* on: it asks at once to build the image (it lacks the
   package); *Yes* builds it (or `meegxer sterile build`), then *Start*:
   the same output.

| Item | Value / result | Notes |
|---|---|---|
| AB1 refused, with the install command | passed | Windows agent; real window (Windows 11, th-TH format, 2026-11-28): the notice first, then a box naming `uv tool install --prerelease allow --with pyriemann meegxer` (it said "error:" and showed backticks; plain words since #205) |
| AB2 installed, added, runs | passed | Windows agent: the session records `pyriemann: 0.12`; real window (Windows 11, th-TH format, 2026-11-28): added and run offline (3.9 s) |
| AB3 Sterile: asks to build, then the same output | passed | Windows agent, from the CLI; real window (Windows 11, th-TH format, 2026-11-28): "Build the Sterile image?" names `meegxer-sterile:0.0.0 lacks pyriemann==0.12` as *Sterile* is switched on; *Yes* (a mouse click) built it in about 1.5 min with its lines in the log; the run "(Sterile)" done in 3.3 s |

## AC. The Octave image

Already run by Claude on Linux (Docker 29): `meegxer-plugin octave build`
built `meegxer-octave` (1.3 GB; with this machine's proxy certificate added,
which yours does not need), and `meegxer-plugin octave check` said `ok: … up
to date (GNU Octave 8.4.0, signal 1.4.5, EEGLAB 2026.0.0; pop_eegfiltnew
works)` in about a second, in the sandbox (no network, read-only). CI's
container job builds and checks it on every change.

1. Pull, `uv sync --all-packages`, Docker Desktop running, then
   `uv run meegxer-plugin octave build` (a few minutes, about 1.3 GB).
2. `uv run meegxer-plugin octave check`: the line above.

| Item | Value / result | Notes |
|---|---|---|
| AC1 the image builds on Windows | passed | Windows agent: 3 min 56 s; retest: built again, without and then with clean_rawdata |
| AC2 check: versions, pop_eegfiltnew works | passed | Windows agent: GNU Octave 8.4.0, signal 1.4.5, EEGLAB 2026.0.0, pop_eegfiltnew works |

## AD. An Octave/EEGLAB script

Already run by Claude on Linux (Docker 29, the image built from this code):
`meegxer-plugin new lab_bandpass --kind octave`, then `run --script
lab_bandpass.m -i rec_raw.fif` (filtered by EEGLAB's pop_eegfiltnew in the
image, `-o out.set` written), `check --script` (conformant) and `add
--script` (no local-code notice: it runs sandboxed); `meegxer run` with it
saved a session recording its SHA-256, the image and EEGLAB 2026.0.0 (shared:
the file name only), and an edited script made that session refuse to run. In
the GUI (offscreen), *Add a custom script…* took the `.m` file without the
notice, logged "(Octave, sandboxed)" and ran offline; *High cut-off* set to
10 Hz on the strip took the 15–35 Hz power (relative to 5–9 Hz) from 0.45 to
4·10⁻⁸ in the written file. Exact checks in CI:
doubling `EEG.data` doubles the signal; `EEG.data + 1` adds 1 µV.

1. Pull, `uv sync --all-packages`, `uv run meegxer-plugin octave build`.
2. `uv run meegxer-plugin new lab_bandpass --kind octave`, then
   `uv run meegxer-plugin run --script lab_bandpass.m -i REC` on a recording
   of yours: it says what came out.
3. In the GUI, *+ Add strip → ✎ Add a custom script…*, pick `lab_bandpass.m`
   (or your own EEGLAB code in that shape): no notice; run offline; the
   signal after it is band-passed (*Spectrum*: nothing above *High cut-off*).
4. Change *High cut-off* on the strip, run again: the spectrum follows.

| Item | Value / result | Notes |
|---|---|---|
| AD1 `run` on your recording | passed | Windows agent: failed at first on any output of 1 MB or more ("nbytes must be a whole number >= 0, got 1075200.0", fixed in #198); retest on the full 240 s `mi.edf` (7 ch, 160 Hz): exit 0, 50–70 Hz power 3.2e-13 → 1.4e-18, 10–20 Hz unchanged; 1.1 million samples also ran |
| AD2 the GUI adds it with no notice and runs it | passed | real window (Windows 11, th-TH format, 2026-11-28): *Add a custom script* took `lab_bandpass.m` with no notice ("(Octave, sandboxed)"); offline on the full `mi.edf` (240 s): the spectrum flat to 40 Hz, −90 dB above |
| AD3 a setting changed in the GUI reaches the script | passed | Windows agent: high=10: 15–35 Hz / 5–9 Hz power 0.97 → 5e-6; real window (Windows 11, th-TH format, 2026-11-28): *High cut-off* 10 Hz on the strip, run again: the spectrum falls right after 10 Hz, the alpha peak kept |

## AE. An EEGLAB plugin a script declares (`% Requires:`)

Already run by Claude on Linux (Docker 29): `meegxer-plugin octave build
--with clean_rawdata` fetched clean_rawdata at commit `d4b143f2` into the
image (the label lists it; `octave check` says `with clean_rawdata`). A script
declaring `% Requires: clean_rawdata` ran `clean_drifts` and `clean_asr` at
250 Hz (a rate EEGLAB has no precomputed ASR filter for); the same script
without the line failed, saying `clean_drifts` is undefined (each script sees
only its own plugins); a script declaring a plugin the image lacked was
refused, saying to build again. CI builds its image with clean_rawdata and
runs both.

1. Pull, `uv sync --all-packages`.
2. Write `lab_clean.m` (the example in `docs/OCTAVE.md`, *EEGLAB plugins*),
   then `uv run meegxer-plugin add --script lab_clean.m`.
3. `uv run meegxer-plugin octave check`: a note says the image lacks
   clean_rawdata. `uv run meegxer-plugin octave build`: it fetches it;
   `octave check` now says `with clean_rawdata`.
4. `uv run meegxer-plugin run --script lab_clean.m -i REC` on a recording of
   yours, or add the strip in the GUI and run offline: bursts are removed.

| Item | Value / result | Notes |
|---|---|---|
| AE1 check notes the missing plugin | passed | Windows agent: at first `add` was refused before the build could fetch the plugin (fixed in #202); retest: `add` records the script "not checked yet" and says to build; `octave check` notes clean_rawdata; a run before the build is refused |
| AE2 build fetches it; check lists it | passed | Windows agent: `octave build` (no `--with`) fetched clean_rawdata; `check` lists it; `check --script` conformant |
| AE3 the script runs on your recording | passed | Windows agent: injected bursts' RMS ÷3.8–3.9, clean parts unchanged (ratio 1.003) |

## AF. A live Octave script

Already run by Claude on Linux (Docker 29, the image built from this code):
`meegxer-plugin new lab_highpass --kind octave-live`, then `check --script`
(conformant: block-wise == one pass, max deviation 0; restart with
host-held state exact) and `add --script`. `meegxer daemon --pipeline live.json
--start` with a 16-channel, 500 Hz synthetic input and the strip ran it live
(about 5 ms per block; samples kept pace with the clock; a few late blocks at
the start while the container started, then about one a second on blocks of
a sample or two); `meegxer set hp cutoff=3` reached it. In the GUI
(offscreen), *Add a custom script…* took the `.m` file, the input set to
*Synthetic EEG*, *LIVE*: it ran with no errors, its tap showing the signal,
and *Cutoff* changed on the strip while running. CI checks the template
against scipy's Butterworth filter, live and in a batch run in 37-sample blocks.

1. Pull, `uv sync --all-packages`, `uv run meegxer-plugin octave build`.
2. `uv run meegxer-plugin new lab_highpass --kind octave-live`, then
   `uv run meegxer-plugin check --script lab_highpass.m`: `conformant`.
3. In the GUI, *+ Add strip → ✎ Add a custom script…*, pick
   `lab_highpass.m`; input *Synthetic EEG* (or your amplifier over LSL), *LIVE*,
   *Start*: the strip's tap shows the signal without its slow drift.
4. Set *Cutoff* to 5 Hz while it runs: the view follows within a second.
5. The status line: processing load and late blocks stay steady after the
   first seconds.

| Item | Value / result | Notes |
|---|---|---|
| AF1 `check --script`: conformant | passed | Windows agent: block-wise max deviation 0, restart exact |
| AF2 runs live in the GUI | passed | Windows agent (daemon/CLI): synthetic 16 ch / 500 Hz, 30000 of 30000 samples in 60 s; real window (Windows 11, th-TH format, 2026-11-28): `lab_highpass.m` added with no notice, *Synthetic EEG*, *LIVE*, *Start* (Sterile on): the tap shows the signal, the spectrum cut below the cutoff |
| AF3 a setting changed live reaches it | passed | Windows agent: `meegxer set hp cutoff=5` applied; real window (Windows 11, th-TH format, 2026-11-28): *Cutoff* 5 Hz while running: the card and the field show it within a second, the run goes on |
| AF4 load and late blocks steady | passed | Windows agent: about 3 ms per block; overruns only in the first 30 s, none after; real window (Windows 11, th-TH format, 2026-11-28): `running (Sterile) · processing load` 37 % at 5 s, then 29–31 %; `late blocks 1` throughout (none after the start), no display frames skipped |

## AG. A pipeline as a Python script

Already run by Claude on Linux: `meegxer export erp.json` wrote `erp.py`;
`python erp.py rec_raw.fif -o clean_raw.fif` and `--output ep1 -o
ep-epo.fif` gave exactly what `meegxer.api.run` gives (CI checks it); in the
GUI (offscreen) *Save → Export as Python script…* wrote the chain shown.

1. Pull, `uv sync --all-packages`. Open a pipeline in the GUI (e.g. *New… →*
   an ERP template), *Save* arrow → *Export as Python script…*, save `erp.py`.
2. In a terminal: `uv run python erp.py YOUR_RECORDING.set -o clean.set`:
   it says `wrote clean.set`; open it in EEGLAB or MNE.
3. *Save* arrow → *Export as standalone MNE script…* (a chain of filters,
   re-reference, resample, Epochs), then in a terminal outside MeegXer's
   environment, with only MNE installed (`pip install mne`):
   `python erp_mne.py YOUR_RECORDING.set -o clean.fif --epochs ep-epo.fif`.
   Already run by Claude: the standalone script run with `python -I` gave
   MeegXer's signal and epochs exactly (CI checks every strip), and with
   custom Python scripts inlined (`process`, `transform`, `process_epochs`)
   to single precision.
4. Optional, with a custom script of yours in the chain (`process(raw,
   ...)`): export it standalone as in 3 and run it the same way; the
   script's code is in the file (search for its name).

| Item | Value / result | Notes |
|---|---|---|
| AG1 the GUI writes the script | passed | Windows agent, GUI offscreen; a chain with a script folder has no standalone code (by design: named) |
| AG2 the script runs on Windows and writes the file | passed | Windows agent: `python erp.py mi.edf -o clean.set` |
| AG3 the standalone script runs with only MNE installed | passed | Windows agent: `python -I` in a venv with only mne; the signal and 40 epochs equal MeegXer's to 1e-12 V |
| AG4 (optional) with your custom script inlined | passed | Windows agent: a `process` script inlined; max difference 1.3e-12 V |

## AH. 0.5.0b4: what changed since 0.5.0b3

The beta's new items, for a rigorous run on Windows (an agent on the
maintainer's machine). Pull, `uv sync --all-packages`, then
`meegxer sterile build` (the worker's code changed: the image must be built
again). Run the GUI steps in a real window (not offscreen), with the
system's regional format as it is (the lab PC: Thai, native digits).

Already run by Claude on Linux: every step below that needs no Windows (the
CLI, the daemon live, the GUI offscreen, the Sterile image), as each PR's
tests and the notes in each row say.

1. **Number fields.** Settings (*Batch jobs*, *Scale*, *Band*,
   *Sensitivity*, *Cache*), a strip's whole-number setting (*Filter
   order*), the review windows: every number in Latin digits with a decimal
   point, as the strips' float fields. Type `7` in one: it shows `7`.
2. **A refused script, in words.** *+ Add strip → ✎ Add a custom script…*
   with a script that declares a package not installed (`REQUIRES =
   ["pyriemann"]`): the box says it needs the package and names the command,
   with no `error:` and no backticks; the log keeps the full line.
3. **Run offline during the preview.** Choose a long recording (the whole
   `mi.edf`, or a 64-channel file), and press *Run offline* at once, while
   the status says `reading the recording…`: the log says `Stopping the
   preview to run the chain…`, then `Offline run started.` and the run ends
   as usual (never "an offline run is already in progress").
4. **Closed at once.** Start `meegxer-gui` from a terminal and close the
   window as soon as it appears (before it has drawn its chain): the
   terminal shows no traceback (no `ZMQError: not a socket`).
5. **Sterile live delay.** `MEEGXER_STERILE=1 uv run python
   tools/stability_test.py --minutes 5 --channels 16 --sfreq 500 --report
   stab.json`: it starts at once, even on a first run after a reboot (it
   waits for the daemon's token), passes, and the report's `daemon_latency_ms`
   (mean, p95) is lower than 0.5.0b3's on the same machine (§X4: 4 ms p95
   with the headset; the same command on 0.5.0b3 for a baseline, if you
   have it). The output is unchanged: §X's checks still give the local run's
   output.
6. **Standalone export of reviewed recordings.** A pipeline *Review →
   Reject segments → Epochs (reject BAD) → Epoch review → .set writer* on a
   recording: run it offline in the GUI, mark a few BAD spans in the review
   window and reject one epoch in the epoch review. Then *Save → Export as
   standalone MNE script…*, and in a terminal with only MNE installed
   (`python -I` in a venv with `pip install mne`): `python run_mne.py
   RECORDING -o clean.fif --epochs ep-epo.fif`. It says it reads the marks
   and the verdicts, and the signal, events (`boundary` at each cut) and
   epochs equal MeegXer's run (`meegxer.api.run`, as in §AG3). A recording
   not reviewed: the script stops with "review the recording with MeegXer
   first".
7. **The icon** (§O4): `meegxer-gui --create-shortcut`; the Start menu
   entry, the desktop shortcut, the window's title bar and the taskbar show
   MeegXer's icon.
8. **Y–AA in a real window**: custom scripts in Sterile mode (§Y), an
   epochs script (§Z), a script folder (§AA), as their steps say, in the
   real window this time.

| Item | Value / result | Notes |
|---|---|---|
| AH1 number fields in Latin digits | passed | Windows agent, real window (Windows 11, th-TH, 2026-11-29): the default locale C under th_TH; strip, Settings and review fields all Latin (`7` shows `7`); | Claude: the C locale set before any widget (test under an Arabic default) |
| AH2 a refused script in plain words | passed | Windows agent, real window (Windows 11, th-TH, 2026-11-29): no `error:`, no backticks; the log keeps the full line; | Claude: offscreen test |
| AH3 Run offline during the preview | failed, fixed; passed | Windows agent, real window (Windows 11, th-TH, 2026-11-29): *Run offline* was greyed out while the preview read the file (error 7), Space stopped it: fixed in PR #216 (both run the chain); calling `start()` itself worked. The run's "done" came 73 s after a 3.7 s run: the 2-px trace pen froze the window (~25 s a paint of 64 channels), fixed in PR #217 (1 px). Windows agent, real window (Windows 11, th-TH, 2026-11-30), 64 ch: click and Space both stopped the preview and ran (done 7.3 s and 2.6 s after), the event loop never blocked over 2.4 s, a repaint 0.16 s; | Claude: offscreen test (stopped, then run) |
| AH4 closed at once: no traceback | passed | Windows agent, real window (Windows 11, th-TH, 2026-11-29): 5 starts closed at once, exit 0, no traceback, no daemon left; | Claude: test (nothing raised after close) |
| AH5 Sterile live delay | passed | Windows agent, real window (Windows 11, th-TH, 2026-11-29), 5 min, 16 ch / 500 Hz: mean 4.35–4.46 ms, p95 6.14–6.19 (0.5.0b3 on the same PC: 5.20, 7.00), 0 gaps; 240 chain hops against 720; the output equals 0.5.0b3's Sterile output (both within ~1e-18 V of local: `docs/STERILE.md`); after a reboot not tried; | Claude, Linux 1 min: mean 5.8 → 4.8 ms, p95 7.5 → 6.4 ms, no gaps |
| AH6 standalone export of reviewed recordings | passed, one difference fixed; passed | Windows agent, real window (Windows 11, th-TH, 2026-11-29): `mi.edf`, 3 BAD spans, 1 epoch rejected; with only MNE: signal within 9.6e-13 V, 43 events equal (3 `boundary`), 38 epochs equal. The epochs' event samples were on the cut signal (MeegXer's: the recording's clock): fixed in PR #218, and with it verdicts for epochs after a cut (not found before). Windows agent, real window (Windows 11, th-TH, 2026-11-30): an epoch rejected after a cut left out, one relabelled after a cut `right` in both, the epochs' samples equal; a recording not reviewed refused (exit 1); | Claude: tests per strip (Review, Epoch review, Reject segments) against MeegXer's run |
| AH7 the icon | passed (shortcuts, window); taskbar failed (error 8), fixed; pinned not run | Windows agent, real window (Windows 11, th-TH, 2026-11-29): both `.lnk` show MeegXer's ICO (the shell draws it); the title bar shows it; the taskbar grouped under `pythonw.exe` (no AppUserModelID): MeegXer now sets its own (PR #219), to look at again. Windows agent, real window (Windows 11, th-TH, 2026-11-30): the taskbar button showed Windows' generic glyph (error 8), the same with and without the ID: the glyph of the venv's `pythonw.exe` the shortcut starts (no icon resource); the window's `WM_GETICON` is MeegXer's; the `.lnk` files carried no `System.AppUserModel.ID`: the shortcuts now carry it (PR #220), so the taskbar takes the shortcut's icon; pinned not run (a right-click on the taskbar); | Claude: Linux `.desktop`, the ICO drawn (tests); how it looks needs Windows |
| AH8 Y–AA in a real window | passed | Windows agent, real window (Windows 11, th-TH, 2026-11-29): Y Sterile vs local within 6e-21 V, an edited script reached without a rebuild; Z 40 → 26 / 12 epochs, Sterile the same; AA local and Sterile equal; | passed offscreen and by CLI (0.5.0b3) |

After the fixes (0.5.0b4 before its tag), to check again on Windows: AH3
(click *Run offline*, and press Space, while the status says `reading the
recording…`: the log says `Stopping the preview to run the chain…`, and
"done" comes as soon as the run is done; the window does not freeze with
64 channels), AH6 (an epoch rejected and one relabelled *after* a cut: the
script's `-epo.fif` event samples equal MeegXer's), AH7 (the taskbar
button while MeegXer runs, and once pinned, shows MeegXer's icon, apart
from Python's). The second run (2026-11-30, the full suite 1104 passed):
AH3 and AH6 passed; AH7 still to check, with shortcuts made again
(`meegxer-gui --remove-shortcut`, then `--create-shortcut`: the new ones
carry the ID): start MeegXer from the Start menu, look at the taskbar
button, pin it, close MeegXer and start it from the pin (one button, with
MeegXer's icon).

## AI. The polish after 0.5.0b4: the Add strip menu, Settings, no flash

What changed after 0.5.0b4's notes (PRs #222–#226), for a run on Windows in a
real window (an agent on the maintainer's machine; the lab PC: Thai regional
format). Pull `main`, `uv sync --all-packages`, then `meegxer sterile build`:
the image carries the built-in nodes, and the Notch changed (PR #223), so
`meegxer sterile check` asks for a rebuild (this section first said none was
needed: wrong, report 5's D1).

Already run by Claude on Linux, offscreen: each PR's tests (named in the
rows below), screenshots of every Settings page, and the menu dumped item by
item. Left to Windows: how it looks and feels in a real window, and the
Windows-only shortcut test.

1. **Add strip opens where you click.** Click *+ Add strip* (the dashed
   button after the last strip) near its top-left corner: the menu's top-left
   corner is at the pointer, not in the middle of the chain. The same for a
   gap's small *+* between two strips. From the keyboard: Tab to *+ Add
   strip* and press Space: the menu opens at the button.
2. **No window flashing up on a strip click.** Switch the toolbar to
   *Advanced*, open a template with several strips (`meegxer new erp
   erp.json`, open it), and click each strip in turn, 3 times round: no small
   window flashes up (before the fix: the inspector's *Advanced settings*
   body, a small window with a label and a field, for a moment on each
   click). The same in *Friendly* mode with *Advanced settings (N)* opened
   in the inspector. A flash lasts a frame or two: to count them rather than
   watch, poll the GUI process's visible top-level windows every few ms
   while clicking (`EnumWindows`, `GetWindowThreadProcessId`,
   `IsWindowVisible`) and report every window other than the main one, with
   its class name and size (menus and tooltips, if any, apart).
3. **One strip per filter.**
   - *+ Add strip → Preprocessing › Filters* lists *FIR filter*, *IIR
     filter*, *Notch*, and no *(zero-phase)* entry. *Transforms* lists
     *Amplitude envelope* and no *(analytic)* entry.
   - *Notch* has *Phase* (Automatic, Causal (live), Zero-phase (offline)),
     *Causal* by default. Its badge on the strip says *causal*, or
     *zero-phase* when it runs zero-phase.
   - Live, with *Phase* *Zero-phase*: the strip turns reddish and says
     "Zero-phase needs offline". The same for *Amplitude envelope* with
     *Method* *Analytic signal (offline)* ("Analytic signal needs offline").
   - An old pipeline still runs: a pipeline naming
     `meegxer.nodes.notch_zerophase` (write one by hand, or keep one from
     before) loads, shows *Notch (zero-phase)*, and `meegxer run` gives the
     same output as the same pipeline with `meegxer.nodes.notch` and
     `"phase": "zero"` (the largest difference 0).
   - `meegxer new erp erp.json`: the filter strip is the FIR filter
     (`meegxer.nodes.fir_filter`; its title names its *Type*: *FIR
     band-pass*) with *Phase* zero-phase and the badge *zero-phase* (it was
     the *FIR filter (zero-phase)* strip).
4. **The menu, regrouped.** *+ Add strip* shows four bold headings: ●
   Preprocessing, ■ Epochs, ◆ Feature extraction, ▶ Output.
   - Preprocessing: *Filters*, *Channels & reference*, *Marking & review*,
     *Artifact removal*, *Transforms*.
   - Epochs: *Epochs* and *Review epochs* in the menu itself, not a submenu.
   - Feature extraction: *Spectral* (with *Wavelet power (Morlet)*),
     *Connectivity & complexity*, *Decoding & BCI*.
   - Output: *Files*, *BIDS derivatives*, *Streams*, *Actions*.
   - In each submenu the strips come in the order they usually run (Pick
     channels before Re-reference; the detectors, then Review, then Reject
     segments).
   - Hover over each output (EDF file, EEGLAB file, Features table, MNE ICA
     file, LSL output): each has a description.
   - A custom script (✎) is still listed, after the built-ins of its
     heading; an epochs script (`process_epochs`) under ■ Epochs, whatever
     its category (since report 5's D2).
5. **Settings, reorganised.** *Settings*:
   - The pages are General, Appearance, **Processing**, Visualization,
     Review, Data & storage, Plugins & privacy.
   - Processing holds *Workers (all subjects)*, *Plugin CPUs (live)*,
     *Offline cache*; they are no longer on General or Data & storage.
   - General ends with a bold *Connection* heading over *Engine address*.
   - Visualization has three bold headings: *Colours*, *Signal view*,
     *Spectrum & head plot*.
   - Review: with *Units* clinical, *Channel spacing* and *Page* are greyed
     out, labels too; with µV units, *Sensitivity* and *Speed* are. *Reset
     to defaults* (clinical) greys the µV rows again.
   - Change a value on the Processing page, OK, reopen: it kept it
     (`settings.json` keys unchanged: `general.batch_jobs`,
     `general.live_cpus`, `storage.cache_gb`).
   - At *Text size* 150 % nothing is clipped on these pages.
6. **The full suite on Windows**, `uv run pytest`: it now includes
   `test_windows_shortcuts_carry_meegxer_s_app_id`, which makes real
   shortcuts and reads their AppUserModelID back (it ran in CI's Windows
   jobs). Report the totals and every skip's reason.

| Item | Value / result | Notes |
|---|---|---|
| AI1 Add strip opens where you click | passed; error 9 found, fixed | Windows agent, real window (Windows 11, th-TH, 2026-12-01): real mouse clicks, the menu's top-left at the pointer (+0, +0) for *+ Add strip* (two points) and both gaps' *+*; from the keyboard (Tab, Space) at the button's centre (+0, +0). Error 9: one Space opened the menu twice (two Esc to close it): the window's Space shortcut pressed the focused button with animateClick, and the key's release clicked the held-down button again; fixed (click, PR after report 5); | Claude: test (pointer on the button, keyboard at its centre), PR #222 |
| AI2 no window flashing on a strip click | passed | Windows agent, real window (Windows 11, th-TH, 2026-12-01): 36 strip clicks (Advanced: 18 real clicks; Friendly with *Advanced settings* open: 18 Qt clicks, the window being covered), the process's top-level windows polled every 7–14 ms: none besides the main one, no menus or tooltips; | Claude: test catching any top-level window shown on strip clicks (QWidget, QLabel, QLineEdit before the fix), PR #222 |
| AI3 one strip per filter; Notch's Phase | passed | Windows agent, real window (Windows 11, th-TH, 2026-12-01): no *(zero-phase)* or *(analytic)* entry; Notch's *Phase* Automatic / Causal (live) / Zero-phase (offline), causal by default, badges right; live "Zero-phase needs offline" and "Analytic signal needs offline", reddish; `notch_zerophase` against `notch` + phase zero on `mi.edf`: largest difference 0.0 (causal against zero: 2.8e-6 V); the erp template's FIR filter with phase zero, titled *FIR band-pass* (D3: the step's wording, corrected); | Claude: tests (Notch's phase offline and live, the menu, the badges), PR #223 |
| AI4 the menu regrouped | passed; one difference fixed | Windows agent, real window (Windows 11, th-TH, 2026-12-01): four bold headings, the submenus and their order as listed, Epochs inline, every output described, the lab's scripts after the built-ins. D2: an epochs script with no category was under Feature extraction › Other: now under ■ Epochs (the maintainer's choice, PR after report 5); | Claude: tests (sections, order, Epochs inline, every output described), PR #224 |
| AI5 Settings reorganised | passed; one difference fixed | Windows agent, real window (Windows 11, th-TH, 2026-12-01): 7 pages; Processing's three rows (gone from General and Data & storage); *Connection* heading; Visualization's three headings; Review greyed by the units and after *Reset to defaults*; values kept after OK, same keys; nothing clipped at 150 %. D4: at 150 % the page list showed a horizontal scroll bar (its names 1 px too wide): it now fits them (PR after report 5); | Claude: tests (rows per page, the units rule), offscreen screenshots, PR #225 |
| AI6 the full suite on Windows | passed | Windows agent (Windows 11, th-TH, 2026-12-01): 1111 passed, 22 skipped (Octave images, a fake engine, POSIX signals, symlink privileges), 0 failed, 35 min; `test_windows_shortcuts_carry_meegxer_s_app_id` passed. `meegxer sterile check` asked for a rebuild (D1: §AI said none was needed; corrected above); | CI's Windows jobs: passed |

Report 5 (2026-12-01) also re-checked AH7 in part: the shortcuts made again
carry `System.AppUserModel.ID = io.github.meegxer.MeegXer` (read back through
the shell; empty in report 4), and MeegXer starts from the Start-menu
shortcut. The taskbar button itself, running and pinned, was not seen (the
PC was in use, then locked): **for the maintainer**: start MeegXer from the
Start menu, look at its taskbar button, pin it, close MeegXer and start it
from the pin (one button, with MeegXer's icon).

The maintainer's check (2026-12-02): started from the Start menu, the taskbar
button shows MeegXer's icon (error 8 fixed); pinned, the pin went when
MeegXer closed. A window with its own AppUserModelID keeps a pin only if it
says how to start the app again: the window now carries the shortcuts'
command and icon, its name and ID (PR after this check; a Windows test sets
them on a real window, which takes each one; a window's store does not give
them back, so the pin itself is seen only on the taskbar). To check again,
when convenient (the maintainer: a minor point, the shortcuts are enough):
pin MeegXer while it runs, close it, start it from the pin (the pin stays;
one button, MeegXer's icon).

## AJ. ERP CORE replication, levels A and B (the MMN, P3, N400, N170, N2pc, LRP and ERN)

`tools/erpcore_replication.py` runs an ERP CORE component's pipeline (the
MMN, or the P3, N400, N170, N2pc, LRP or ERN with `--component`) in MeegXer with
their own choices (their ICA weights and components, their interpolated
channels, the epochs their artifact detection flagged) and compares each
stage and each person's score with theirs (level A), and runs MeegXer's own
automatic pipeline on their raw recordings (level B: ICA removing eye
components by ICLabel, the Amplitude detector), whose group mean must fall
within the 95% CI of the published mean (MMN [-2.26, -1.46] µV, P3 [5.11,
7.47] µV, N400 [-8.67, -6.55] µV, N170 [-4.27, -2.47] µV, N2pc [-1.54, -0.74] µV, LRP [-2.71, -2.09] µV,
ERN [-11.26, -7.26] µV; M12.3; the tool's docstring has the steps). It reads ERP CORE's
data with the intermediate files, from OSF. The results are summarized in
`docs/ERP_CORE.md`.

Already run by Claude: the tool's tests on a made-up subject with ERP CORE's
file names, fields and layout (`tests/test_erpcore_replication.py`; its
events lie between samples, as after their resampling), its readers on ERP
CORE's real spreadsheets and measurement script from GitHub, and both levels
on all subjects' real data, fetched from OSF with `--fetch`: the MMN's 39
(AJ3, AJ4), the P3's 34 (AJ5, AJ6), the N400's 39 (AJ7, AJ8), the
N170's 37 (AJ9, AJ10), the N2pc's 35 (AJ11, AJ12), the LRP's 37 (AJ13,
AJ14) and the ERN's 36 (AJ15, AJ16).

1. Pull `main`, `uv sync --all-packages`.
2. Fetch and run on three subjects first:

   ```bash
   uv run python tools/erpcore_replication.py --fetch --subjects 1,2,3 -o erpcore-3.md
   ```

   `--fetch` downloads, from the MMN component's folder *MMN All Data and
   Scripts* on OSF, only the files the run reads (about 160 MB a subject,
   and their scores) into `~/.cache/meegxer/erp-core`, once. If it cannot
   (OSF renamed the folder), download that folder from
   https://doi.org/10.18115/D5JW4R yourself, extract it to a short path, and
   give the folder holding `1` … `40` and `EEG_ERP_Processing` instead:
   `--data PATH/TO/MMN`.
3. In `erpcore-3.md`, level A, per subject:
   - *Part 1* (raw to high-pass, compared with their `_hpfilt.set` from 60 s
     after the start to 60 s before the end): relative RMS below about 2e-4,
     max below about 0.01 µV. *Ends settle*: how long the first and last
     seconds take to agree within 0.01 µV (the resamplers' first and last
     samples, and the filters' padding, differ; 20 to 23 s).
   - *ICA removed* (compared with their `_ica_corr.set`): below 1e-5.
   - *ERP max µV* (the difference wave at FCz against their `.erp`): below
     about 0.1 µV; *Deviants* and *Standards*: their epoch counts after
     rejection (their `N_AR_Percentages_MMN.csv`'s *Accepted*).
   - *Δ µV* (MeegXer's score less theirs): below about 0.001 µV.
   - *Notes*: empty (a note means MeegXer's bins differ from their event
     list).
   Level B, per subject: *Deviants* and *Standards* kept (of those binned;
   the detector rejects few, as it marks only jumps above 100 µV between
   samples), and MeegXer's score next to theirs (close, not equal: other ICA
   components, other rejection).
4. Then all 39: drop `--subjects` (`-o erpcore-mmn.md`; level B fits an ICA
   per subject, so it takes a while). Level A's group table: MeegXer's mean,
   SD and d_z next to those of their scores and the published ones (-1.86 µV,
   1.22, 1.52, N = 39). Level B's last line says whether its mean is within
   [-2.26, -1.46] µV (pass). `--level A` or `--level B` runs one level only.
5. The P3: the same with `--component P3` (`-o erpcore-p3.md`; 34 subjects,
   about 100 MB each). Level A as in step 3, with *Rare* and *Frequent* for
   the counts (a note would mean the response rule, a correct answer 200 to
   1000 ms later, differs from their bins); the published values are 6.29
   µV, 3.39, 1.86, N = 34, and level B passes within [5.11, 7.47] µV.
6. The N400: the same with `--component N400` (`-o erpcore-n400.md`; 39
   subjects), with *Unrelated* and *Related* for the counts (a correct
   answer 200 to 1500 ms after the target word); the published values are
   -7.61 µV, 3.27, 2.33, N = 39, and level B passes within [-8.67, -6.55] µV.
7. The N170: the same with `--component N170` (`-o erpcore-n170.md`; 37
   subjects, their average reference), with *Faces* and *Cars* for the
   counts; subject 3 notes that its ERP file is not on OSF (the rest is
   compared). The published values are -3.37 µV, 2.71, 1.24, N = 37, and
   level B passes within [-4.27, -2.47] µV.
8. The N2pc: the same with `--component N2pc` (`-o erpcore-n2pc.md`; 35
   subjects), with *Left* and *Right* (the target's side) for the counts;
   the score is contralateral minus ipsilateral at PO7 and PO8. The
   published values are -1.14 µV, 1.15, 1.00, N = 35, and level B passes
   within [-1.54, -0.74] µV.
9. The LRP: the same with `--component LRP` (`-o erpcore-lrp.md`; 37
   subjects), response-locked, with *Left* and *Right* (the responding
   hand) for the counts; the score contralateral minus ipsilateral at C3
   and C4, -100 to 0 ms, epochs -800 to 200 ms, baseline -800 to -600 ms.
   The published values are -2.40 µV, 0.94, 2.56, N = 37, and level B
   passes within [-2.71, -2.09] µV.
10. The ERN: the same with `--component ERN` (`-o erpcore-ern.md`; 36
    subjects; the LRP's recordings), response-locked, with *Incorrect* and
    *Correct* (the response after a target 200 to 1000 ms before) for the
    counts; the score incorrect minus correct at FCz, 0 to 100 ms, epochs
    -600 to 400 ms, baseline -400 to -200 ms. The published values are
    -9.26 µV, 5.90, 1.57, N = 36, and level B passes within [-11.26, -7.26]
    µV.
11. Send the reports back (they hold numbers only, no data).

| Item | Value / result | Notes |
|---|---|---|
| AJ1 `--fetch` | failed; fixed | Windows agent (Windows 11, th-TH, 2026-12-07, `main` at 11de7ee): it searched the project node (`thsqg`, no files) for a zip; the MMN data is the component `5q4xs`, a folder, not an archive. Downloaded by hand instead. Now: the component's folder by name, only the files read (PR after this report) | Claude: `--fetch` on the real OSF, 3 then 39 subjects (AJ3, AJ4); tests with a made-up OSF listing |
| AJ2 MMN level A, before the fix | not met | Windows agent (2026-12-07): every subject noted about 200 "events binned differently"; ERP max up to 2.9 µV, Δ up to 1.04 µV (group -1.837 against their -1.855); Part 1 relative RMS 0.25–3.5 %. Causes (found on subject 1's files; PR after this report): their events lie between samples (after resampling 1024 → 256 Hz); the tool rounded their positions and MeegXer's on different sides of .5, so a quarter of the flags were missed (bins in fact identical), and EEGLAB's `epoch` time-locks to the sample at or before an event where MeegXer takes the nearest (a sample later for about 3 events in 8). Part 1: only the ends (resamplers' first and last samples, filtfilt padding: SciPy 6 samples, MATLAB 3; their `_hpfilt.set` is reproduced to 1.5e-5 µV by SciPy's `filtfilt` with MATLAB's padding) | |
| AJ3 MMN level A, after the fix | passed | Claude (Linux, 2026-12-07, this tool, `--fetch` of all 39 from OSF, 35 min with level B): every subject's score within 0.0005 µV of theirs (largest: 0.0005); group -1.855 µV, SD 1.224, d_z 1.52, N 39, as their scores (and the published -1.86, 1.22, 1.52); no notes; ERP max 0.0006–0.033 µV; Deviants and Standards their counts (subject 1: 185 and 552, their `1_AR_Percentages_MMN.csv`); ICA removed 1.1–1.9e-7; Part 1 relative RMS 3.7e-6–1.6e-4, max 0.001–0.006 µV, ends settled in 20.4–23.0 s | |
| AJ4 MMN level B | passed | Windows agent (2026-12-07) and Claude (Linux, 2026-12-07), the same numbers: group -1.863 µV, SD 1.219, d_z 1.53, N 39, within [-2.26, -1.46] µV. Per subject, 72–200 of 200 deviants kept (fewest: subject 22, 72; 28, 103; 39, 122; 10, 131: the Amplitude detector's marks), scores within 1.5 µV of theirs (largest: 28, 30, 39, 21) | |
| AJ5 P3 level A | passed | Claude (Linux, 2026-12-07, `--component P3 --fetch`, all 34 from OSF, 22 min with level B): every score within 0.0005 µV of theirs; group 6.291 µV, SD 3.387, d_z 1.86, N 34, as their scores (published 6.29, 3.39, 1.86); no notes (their bins, with the response rule); ERP max 0.0005–0.072 µV; ICA removed 1.1–1.9e-7; Part 1 relative RMS 3.2e-7–1.3e-4, max 0.001–0.006 µV, ends settled in 20.5–23.0 s except subject 39 (170 s, interior max 0.021 µV: its F4 reaches 237 mV, and the ends' difference grows with the signal) | |
| AJ6 P3 level B | passed | Claude (Linux, 2026-12-07): group 6.365 µV, SD 3.528, d_z 1.80, N 34, within [5.11, 7.47] µV. Per subject, 22–40 rare letters kept of 27–40 binned (fewest: subjects 22, 5, 1), scores within 3.4 µV of theirs (largest: 32, 3, 4, 25) | |
| AJ7 N400 level A | passed | Claude (Linux, 2026-12-07, `--component N400 --fetch`, all 39 from OSF, 25 min with level B): every score within 0.0005 µV of theirs; group -7.610 µV, SD 3.268, d_z 2.33, N 39, as their scores (published -7.61, 3.27, 2.33); no notes (their bins, with the 1500 ms response rule); ERP max 0.002–0.090 µV; ICA removed 9.6e-8–2.2e-7; Part 1 relative RMS 9.9e-8–1.2e-4, ends settled in 20.5–23 s except subjects 30 (41.5 s), 29 (103 s), 16 (145 s), 4 (156 s) and 39 (186 s), whose interior max (0.02–0.044 µV, against ≤ 0.006 µV) also stands out: each has a channel reaching 36 to 234 mV (16 VEOG_lower 211 mV, 29 P4 234 mV, 39 Oz 189 mV), and the difference grows with the signal (relative RMS ≤ 4.6e-6), as the P3's subject 39 | |
| AJ8 N400 level B | passed | Claude (Linux, 2026-12-07): group -8.349 µV, SD 3.746, d_z 2.23, N 39, within [-8.67, -6.55] µV. Per subject, 25–60 unrelated targets kept (fewest: subjects 17, 25 of 58; 33, 26 of 58), scores within 5.7 µV of theirs (largest: 29, 35, 4, 25) | |
| AJ9 N170 level A | passed | Claude (Linux, 2026-12-07, `--component N170 --fetch`, all 37 from OSF): every score within 0.0005 µV of theirs; group -3.366 µV, SD 2.712, d_z 1.24, N 37, as their scores (published -3.37, 2.71, 1.24); one note: subject 3's `3_N170_erp_ar_diff_waves.erp` is not on OSF (only its odd/even halves), so its ERPs are not compared (its score is); ERP max 0.0003–0.073 µV; ICA removed 7.3e-8–2.0e-7; Part 1 relative RMS 3.8e-7–3.2e-4, ends settled in 20.4–22.7 s except subjects 29 (161 s), 35 (173 s), 32 (195 s), 24 (216 s), 19 (261 s), 21 (264 s) and 20 (274 s). 29 and 35 have a channel reaching 363 and 36 mV (as AJ5, AJ7). The others' interior differences stay just above the 0.01 µV threshold (max 0.010–0.016 µV) far from the ends: their average reference sums 33 raw channels in single precision (EEGLAB's data), with offsets up to 41 mV, which rounds by up to 0.014 µV (subjects 19, 20; 0.002 µV with P9/P10) | |
| AJ10 N170 level B | passed | Claude (Linux, 2026-12-07): group -3.325 µV, SD 2.965, d_z 1.12, N 37, within [-4.27, -2.47] µV; the reference the mean of all 33 recorded channels, the EOG electrodes re-referenced too (`channel_types` eeg and eog on the strip), as theirs. Per subject, 23–80 faces kept (fewest: 33, 23 of 78; 29, 55 of 78), scores within 5.7 µV of theirs (largest: 29, 31, 28, 3) | |
| AJ11 N2pc level A | passed | Claude (Linux, 2026-12-07, `--component N2pc --fetch`, all 35 from OSF): every score within 0.0005 µV of theirs; group -1.139 µV, SD 1.145, d_z 1.00, N 35, as their scores (published -1.14, 1.15, 1.00); no notes; ERP max 0.0005–0.037 µV (their channel `PO7/PO8`); ICA removed 9.8e-8–2.1e-7; Part 1 relative RMS 9.7e-8–1.5e-4, ends settled in 20.7–23 s except subjects 30 (27 s), 36 (95 s), 32 (110 s) and 37 (124 s), interior max up to 0.042 µV: each has a channel reaching 214 to 410 mV, as AJ5, AJ7 | |
| AJ12 N2pc level B | passed | Claude (Linux, 2026-12-07): group -1.229 µV, SD 1.206, d_z 1.02, N 35, within [-1.54, -0.74] µV. Per subject, 55–154 left targets kept (fewest: 33, 55 of 149; 3, 96 of 142), scores within 2.1 µV of theirs (largest: 29, 33, 19, 30) | |
| AJ13 LRP level A | passed | Claude (Linux, 2026-12-07, `--component LRP --fetch`, all 37 from OSF): every score within 0.0005 µV of theirs; group -2.402 µV, SD 0.939, d_z 2.56, N 37, as their scores (published -2.40, 0.94, 2.56); no notes (their response-locked bins: the target 200 to 1000 ms before); ERP max 0.0003–0.033 µV (their channel `C3/C4`); ICA removed 1.0e-7–2.2e-7; Part 1 relative RMS 1.1e-7–1.3e-4, ends settled in 20.4–23 s except subjects 33 (40 s), 39 (118 s), 36 (132 s), 35 (259 s) and 34 (375 s), interior max up to 0.036 µV: each has a channel reaching 221 to 465 mV, as AJ5, AJ7 | |
| AJ14 LRP level B | passed | Claude (Linux, 2026-12-07): group -2.376 µV, SD 1.057, d_z 2.25, N 37, within [-2.71, -2.09] µV. Per subject, 11–198 left-hand responses kept (fewest: 33, 11 of 188; 12, 16 of 156: the Amplitude detector's marks on their large signals), scores within 1.6 µV of theirs (largest: 33, 26, 12, 10) | |
| AJ15 ERN level A | passed | Claude (Linux, 2026-12-07, `--component ERN --fetch`, all 36 from OSF): every score within 0.0005 µV of theirs; group -9.264 µV, SD 5.900, d_z 1.57, N 36, as their scores (published -9.26, 5.90, 1.57); no notes (their response-locked bins: a target 200 to 1000 ms before, incorrect or correct by the response code); ERP max below 0.0001 µV for every subject (subject 1's difference wave at FCz agrees with theirs to 2e-6 µV); ICA removed 1.0e-7–2.2e-7; Part 1 as AJ13 (the same recordings): relative RMS 1.1e-7–1.3e-4, ends settled in 20.4–23 s except subjects 33, 39, 36, 35 and 34 (40 to 375 s; a channel reaching 221 to 465 mV) | |
| AJ16 ERN level B | passed | Claude (Linux, 2026-12-07): group -10.202 µV, SD 6.455, d_z 1.58, N 36, within [-11.26, -7.26] µV. Per subject, 1–82 incorrect responses kept (fewest: 33, 1 of 17: the Amplitude detector's marks on its large signal; 9, 8 of 8; 12, 9 of 70; 20, 10 of 10), scores within 8.6 µV of theirs (largest: 33, 37, 12, 36; few error trials) | |

## AK. 1.0.0rc1: what changed since 0.5.0b4

The release candidate's changes, for a run on Windows (the lab PC: Thai
regional format) before the tag. The usability round (`docs/dev/USABILITY.md`)
then uses the published rc1. Pull `main`, `uv sync --all-packages`, then
build both images again (`meegxer sterile build`, `meegxer-plugin octave
build`): the specs changed, and the images carry them.

Already run by Claude on Linux (2026-12-08, `main` with the usability
protocol): every step below, the CLI directly and the GUI steps in the real
window offscreen against the daemon, on the sample data downloaded as a new
user's would be (the ERP CORE sample, EEGBCI subjects 001 to 003); the
results are in the table. Then run on Windows (2026-12-08, `main` at #283)
by the Windows agent with the maintainer at the screen: every step in a real
window, both images built on Docker Desktop, and the test suite; the results
are added to each row. What it found was fixed before the tag (#284,
#285, #286, #287).

1. **Old files still load.** Run a pipeline saved by 0.5.0b4 (any from
   §AH or §AI, or `meegxer new erp old.json` on 0.5.0b4) with this version:
   `meegxer run old.json …`. It runs, with a warning that the pipeline was
   written for spec 0.2.x, "deprecated since 1.x: it still loads until 2.0;
   save it again to write it for 1.0.0". Open it in the window (*Open…*):
   it opens and runs (the window gives no warning); *Save…* it: the file now
   says `"spec_version": "1.0.0"`.
2. **A newer file is refused in words.** Change that file's
   `spec_version` to `"2.0.0"` and run it: refused with "the pipeline was
   written for spec 2.0.0, newer than this MeegXer reads (1.x): update
   MeegXer to read it" (no schema error).
3. **Remove components.** `uv run python tools/eeglab_ica_demo.py
   OUT_DIR` writes `ica_demo.set` (19 channels, EEGLAB's own decomposition
   of 18 components). In the window: open it with *Recording…*, add
   *+ Add strip → Preprocessing → Artifact removal → Remove components*
   after the input,
   type `1, 3`, run offline, and save as `.set` (`clean.set`). The signal
   changes, and the log says the `.set` writer stored the decomposition
   with 16 components (EEGLAB keeps the components left, as `pop_subcomp`).
   The same from the CLI: a pipeline *File input → Remove components
   (`1, 3`)*, `meegxer run P.json -i ica_demo.set -o clean.set`.
4. **One subject, *Any task*.** *New… → ERP study*, *Use the sample data*;
   on the Input strip pick *Subject* 001 and leave *Task* at *Any task*;
   *Run offline*. It finishes ("Offline run done") and the log says
   *Saved …\derivatives\meegxer\sub-001\eeg\sub-001_task-flanker_desc-clean_epo.fif*
   (the ERPs, `_ave.fif`, beside it). Before, it failed at the end with
   "BIDS output needs task".
5. **A rerun keeps the old file, and says so.** *Run offline* again: the
   status line says *1 file not saved: existed (see the log)*, and the log
   says "Not saved: … exists, so the file from before is kept. Turn on
   Overwrite on the BIDS epochs and ERPs strip to replace it." Turn on that
   strip's *Overwrite* and run again: *Saved …* again.
6. **Choose subjects.** *New… → Resting-state spectra*, *Use the sample
   data*; *⚙ Settings → Processing → Workers (all subjects)* 3. On the Input
   strip, *Subject → Choose subjects…*: a list of the dataset's subjects
   with *All* and *None*; *None*, tick 001, 002 and 003, *OK*. The Subject
   shows *3 subjects: 001, 002, 003* and the log says *Run offline runs 3
   subjects*. *Run offline*: three recordings done (the first two in
   workers), *Saved to* the derivatives folder, and *QC summary* opens
   `qc.html`. In Advanced mode the Subject also takes a typed list
   (`001, 002, 003`).
7. **Done recordings are skipped, and the choice is remembered.** *Run
   offline* again: the three are skipped, and the log says to turn on
   *Overwrite* on the BIDS writer to run them again. Close MeegXer, start
   it again, *New… → Resting-state spectra* with the sample: the Subject
   shows the same 3 subjects (the log says it is the choice from before).
   Pick *Every subject* to go back.

| Item | Result | Notes |
|---|---|---|
| AK1 Old files load | passed | Claude (Linux, 2026-12-08): a spec 0.2.24 pipeline (*File input → Remove components → .set writer*) runs from the CLI with the warning quoted; *Open…* in the window opens and runs it with no warning, and *Save…* writes it for 1.0.0; Windows agent, real window (Windows 11, Thai regional format, 2026-12-08, `main` at #283): passed; the CLI's warning is printed in Python's warnings format (`session.py:337` and its source line) | |
| AK2 A newer file refused | passed | Claude: `spec_version` 2.0.0 refused with the message quoted; Windows: passed | |
| AK3 Remove components | passed | Claude: `ica_demo.set` (18 components), components `1, 3`: the CLI and the window (the old pipeline of AK1) each write a `.set` whose signal differs and which stores 16 components with their ICLabel classes ("stored the ICA decomposition (16 components, with its ICLabel classes)"); Windows, real window: passed, the CLI's and the window's files identical (`icaweights` 16 × 19); but the window's log had no line on the stored decomposition, which `meegxer run` prints as a *note:*: fixed (#286, the window logs a run's notes as `meegxer run`) | |
| AK4 One subject, *Any task* | passed | Claude, in the window offscreen: *New… → ERP study* with the ERP CORE sample, *Subject* 001, *Task* *Any task*: done in 17 s, *Saved …/sub-001_task-flanker_desc-clean_epo.fif* (`_ave.fif` and `_epo.json` beside it); Windows, real window: passed, done in 12.6 s | |
| AK5 A rerun keeps the old file | passed | Claude: the second run: status *offline: done · 1 file not saved: existed (see the log)*, the log's *Not saved* line naming the file and the *BIDS epochs and ERPs* strip; Windows: passed; with the PC loaded (an image building) the window twice said the processing engine was not answering within 3.0 s, and both runs still finished | |
| AK6 Choose subjects | passed | Claude, in the window offscreen, the EEGBCI sample (109 subjects; the list: *Every subject*, *Choose subjects…*, 001, …), Workers 3: *None*, then 001–003 ticked: *3 subjects: 001, 002, 003*; the six recordings (eyes open and closed) done in 15 s, *Saved to* the derivatives folder, the QC summary named; Windows, real window, Workers 3 (in `settings.json`): passed, with two findings: the Input strip's card still said *Subject: every subject* (fixed, #285: it shows the subjects chosen), and in the dark theme a ticked row was a bare ✓ with no box (fixed, #287: a box and a tick, in both themes); the Advanced typed list and *QC summary* not tried | |
| AK7 Skipped, remembered | passed after a fix | Claude: the rerun skipped the six with the log's line on *Overwrite*; after a restart, *New… → Resting-state spectra* showed the same 3 subjects ("as chosen last time"). The rerun also printed three *Not saved* lines for the last recording (run again for the views, its files kept as it was done), one telling to turn on *Overwrite* on a writer the run added, which has no strip: fixed (#282; a finished recording's writers no longer report their kept files); Windows: passed, no *Not saved* lines; picking *Every subject* clears the choice (nothing logged) | |
| AK images | passed | Windows (Docker Desktop 29.6.2): `meegxer sterile build` in 20 s and `sterile check` ok; `meegxer-plugin octave build` in 4 min 16 s and `octave check` ok (GNU Octave 8.4.0, signal 1.4.5, EEGLAB 2026.0.0) | |
| AK pytest | passed, with a known issue | Windows (Python 3.14.6): with `--timeout=900`, the GUI tests 223 passed and the process exited 0 (the exit fixed in #281); the other packages 543 passed and one failed, the Sterile status test (`test_the_daemon_says_and_builds`: the status said Sterile only after the first block; fixed, #284). A plain `uv run pytest` on the loaded PC (the Octave image building) went past pytest-timeout's 120 s in three GUI tests, inside the app's `setStyleSheet`, and the process then ended with an access violation (exit −1073741819): a known issue for rc2; CI's Windows jobs pass | |
| AK recheck | passed | Windows agent, real window (Windows 11, 2026-12-11, `main` at cbb9010, fresh config folders): AK1–AK7 passed again; #284–#287 confirmed fixed (AK3's log now names the 16 stored components; AK6's card says *Subject: 3 subjects: 001, 002, 003*, ticked rows boxed in both themes). A plain `uv run pytest` on the idle PC: 1323 passed, 23 skipped, exit 0, no timeout or access violation (#302 confirmed). Images, once Docker Desktop started again: `sterile build` in 1 min 37 s and `sterile check` ok; `octave build` (cached) and `octave check` ok; AK1 from the CLI with Sterile on writes the same `.set` as the local run (largest difference 3.8e-12). One finding: the window said the processing engine was not answering within 3.0 s near the end of ERP study runs (3 of 6, twice with the PC quiet), each run still finishing and saving. A stall probe (a daemon logging every thread's stack when Python's threads stall 1.5 s) caught the offline thread in `memmap.flush` at the run's end for 3.2–3.3 s, holding the interpreter lock: fixed (#303, the scratch stores are no longer flushed); on `main` at c7ed8cc, 6 runs with the probe: no message, no stall logged | |

## AL. The basic operations (seven strips, units on the axis)

The seven *basic operation* strips (decided 2026-12-09, `CLAUDE.md`):
*Channel maths*, *Maths*, *Smooth*, *Detrend*, *Normalize*, *Derivative /
integral* and *Threshold → events*, with the units they write
(`SignalInfo.ch_units`) drawn on the signal view's axis. Pull `main` and
`uv sync --all-packages`. The recording: the demo the screenshot tool makes
(32 channels, 250 Hz, 2 minutes, events *target* and *standard*):

```powershell
uv run python -c "import sys; sys.path.insert(0, 'tools'); from pathlib import Path; from gui_screenshot import demo_recording; demo_recording(Path('demo_raw.fif'))"
```

Already run by Claude on Linux (2026-12-11, `main` at 0ffcaf0, and AL3 again after #307): every step
below, the CLI directly and the window offscreen against the daemon; the
results are in the table. What it found was fixed first (#305, #306, #307).
Then run on Windows (2026-12-11, `main` at 24aadd4) by the Windows agent, the
real window driven through its own functions with a fresh config folder; the
results are added to each row.

1. **Each strip, offline, and its unit.** In the window, *Recording…* →
   `demo_raw.fif` (offline). Add each strip alone after the input, *Run
   offline*, click its tap to make it Main, and read the axis label. Channel
   maths is under *+ Add strip → Preprocessing → Channels & reference*, the
   other six under *Preprocessing → Basic operations*.
   - *Channel maths*, `HEOGd = Fp1 - Fp2; front = mean(Fp1, Fp2, Fz)`,
     *Keep* off: two channels, HEOGd and front; axis **µV**.
   - *Maths*, *square*: **µV²**; *log10*: **log10(µV)**.
   - *Smooth*, *Moving RMS*, window 0.2 s: **µV**.
   - *Detrend*, *Linear*: **µV** (fitted on the whole recording).
   - *Normalize*, *z-score*: **no unit** (values about −4 to 4).
   - *Derivative / integral*, *derivative*: **µV/s**; after *Detrend
     constant*, *integral*: **µV·s**.
   - *Threshold → events*, level 30 µV, refractory 0.5 s, label `big`, on
     channels `Cz`: events *big* drawn on the view beside *target* and
     *standard* (26 of them in the saved file, step 5); axis **µV**.
   Each strip's help (click the strip) says "Basic operation" and lists its
   references (Channel maths: Luck; ERPLAB).
2. **A comparison in another unit is left out.** With *Normalize* as Main
   the Input tap (a comparison by default, in µV) is not drawn, and the
   legend says *Input not drawn: µV, not no unit*. Add *Smooth* (moving
   RMS) after Normalize and click its ◇: it is drawn (no unit, as Main).
   *Spectrum*: the same legend, the axis *power (dB/Hz)*. *Difference* with
   Normalize and the Input: the legend says *Difference needs two taps in
   one unit: after Normalize is in no unit, Input in µV*, and nothing is
   subtracted. Two taps in one unit (after *Channel maths* and the Input,
   both µV) are drawn together, as before.
3. **Amounts in the shown unit.** *Maths*, *offset* 10 after *Derivative*,
   *Run offline*: the offset is 10 µV/s, not 10 V/s, and after the run the
   *Offset* field says µV/s (the card shows only the operation).
   *Threshold* (level 20000, on Cz) after *Derivative*: the field and the
   card say *20000 µV/s*; after *Normalize* a level shows no unit (*3*).
   Before any run these fields say µV.
4. **Normalize live.** *Input → Synthetic* (live), *Normalize* then
   *Smooth* (moving RMS); *Start*. Normalize says *uncalibrated*, with a
   *Calibrate* button; calibrate 5 s: it says *ready* and its tap draws (no
   unit).
5. **The CLI and the standalone export agree.** A pipeline of all seven
   (`al.json`):

   ```json
   {"spec_version": "1.0.0", "nodes": [
    {"id": "input", "node": "meegxer.core.file"},
    {"id": "cm", "node": "meegxer.nodes.channel_maths", "params": {"expressions": "HEOGd = Fp1 - Fp2"}},
    {"id": "dt", "node": "meegxer.nodes.detrend", "params": {"method": "linear"}},
    {"id": "th", "node": "meegxer.nodes.threshold", "params": {"level": 30.0, "refractory": 0.5, "event_label": "big", "on_channels": "Cz"}},
    {"id": "sm", "node": "meegxer.nodes.smooth", "params": {"method": "savgol", "window": 0.05}},
    {"id": "dv", "node": "meegxer.nodes.derivative", "params": {"operation": "derivative"}},
    {"id": "mx", "node": "meegxer.nodes.maths", "params": {"operation": "square"}},
    {"id": "nz", "node": "meegxer.nodes.normalize", "params": {"method": "zscore"}}]}
   ```

   `meegxer run al.json -i demo_raw.fif -o out.set` (it says *fitted: dt,
   nz*); `meegxer export --standalone al.json -o run_mne.py`, then
   `python run_mne.py demo_raw.fif -o mne_out.set`. Both files: 33
   channels, the same signal, events *big* 26, *standard* 22, *target* 11.

| Item | Result | Notes |
|---|---|---|
| AL1 Each strip and its unit | passed after fixes | Claude (Linux, 2026-12-11, `main` at 0ffcaf0), window offscreen: each run done in 0.1–0.7 s; the axis read µV, µV², log10(µV), µV, µV, no unit, µV/s, µV·s, µV as listed; every help says "Basic operation" with its references; the *big* events drawn. Before #305 the axis said nothing for z-score, `V/s` for a derivative and `V*s` for an integral (fixed: *no unit*, µV/s, µV·s). A minor point, from before these strips: when an event lands on a recording marker (≈7.5 s, *standard* and *big*) their labels overlap; Windows (Windows 11 26H2): passed, the same labels (z-score −4.2 to 4.1), *big* 26 beside *target* 11 and *standard* 22, every help "Basic operation: …" with its references (Channel maths: Luck 2014; Lopez-Calderon & Luck 2014, ERPLAB), the overlap at ≈7.5 s seen | |
| AL2 Another unit left out | passed after a fix | Claude: the legends quoted, in Overlay, Spectrum and Difference; µV taps drawn together. Before #306 a comparison in µV was drawn on Normalize's unitless axis (and Difference subtracted across units); Windows: passed, the legends as quoted (with Smooth: *Main: after Normalize · after Smooth · Input not drawn: µV, not no unit*); Channel maths and the Input drawn together, *Difference* "after Channel maths − Input (what this stretch removed)" | |
| AL3 Amounts in the shown unit | passed after a fix | Claude: the amounts are read in µV/s after a derivative (`test_after_a_derivative_amounts_are_in_the_shown_uv_per_s`, the export's threshold after a derivative at 20000 µV/s); in the window the Threshold card reads *20000 µV/s* after a derivative, *3* after Normalize, *30 µV* on the input. Before #307 the fields and cards said µV whatever the input (fixed: they show the input's unit once its data is there; decided 2026-12-11); Windows: passed, the *Offset* field *10 µV* before the run and *10 µV/s* after (clip ±100 µV/s), the trace offset by 10 µV/s; Threshold *20000 µV/s* on field and card; after Normalize *3* (*3 µV* before that run). The step had said the Maths card shows the unit: it shows only the operation (its main setting), so the step now says the field | |
| AL4 Normalize live | passed | Claude: *uncalibrated* before, *ready* after calibrating 5 s, its tap drawn with *no unit*; Windows: passed, *not calibrated yet* with a Calibrate button, *calibrating* for 5 s, then *calibrated and running*, the tap's axis *no unit*. Minor, for every live calibration and from before these strips: the log says *Calibrating … on 5 s of input…* but not when it is done (the strip's status says it) | |
| AL5 CLI and export agree | passed | Claude: *fitted: dt, nz*; `out.set` and `mne_out.set`: 33 channels, largest difference 0.0, *big* 26, *standard* 22, *target* 11; Windows: passed, *fitted: dt, nz*, `33 True 0.0`, *big* 26, *standard* 22, *target* 11 in both; no "not answering" message and no errors in any step | |

## AM. The window's height and large text on Windows (beta B15, B16)

Run on Windows with the maintainer (2026-12-13, `main` at e4c7bcf), by an
agent on the laptop driving the real window. The screen was 2560 × 1440 at
100 %, so B15 was run on an emulated 1366 × 768 screen at 125 % (offscreen,
1093 × 566 logical), and also on the real screen at `QT_SCALE_FACTOR=1.25`
and at 100 %. The user's own settings were left untouched (a copy).

1. **B15.** Open the ERP template (`meegxer new erp b15.json --sample`).
   Maximize, then drag the window as short as it goes: the whole window
   fits on the screen, and a short window scrolls the strip row instead of
   growing. The signal view keeps 140 px on a short window, 200 otherwise.
2. **B16.** *Settings* → *Appearance* → *Text size* 150 %, a pipeline
   with *EOG regression* and *Spectral parameterization* added: every
   strip name reads whole (it may wrap onto two lines). Again at 100 %,
   and with *Strip width* 50 at 100 and 150 %. The ERP key sits beside
   the traces at the window's text size; the Review window's headers
   ("Duration (s)") are not cut.

| Item | Result | Notes |
|---|---|---|
| AM1 B15 the window fits a laptop's height | passed; two follow-ups fixed | Windows: on the emulated laptop the shortest window was 394 px (frame), about 420 with a real title bar, under the 566 px there; the view kept 140 px, the strip row scrolled, the status line always showed. Follow-ups, fixed after the run: at full height the strip row was 40 px short (218 of 272 px) while the settings and log kept 130 (the strip row now gets its height first, the maintainer's choice: #343); on a large screen the first drag stopped at 426 px and a second reached 366 (one drag now: #344) |
| AM2 B16 names whole at 150 % | passed | Windows: all 8 names whole, every strip 237 px; *EOG regression* and *Spectral parameterization* whole at every size |
| AM3 B16 at 100 % | failed, fixed | Windows: "Detect amplitude & flat" showed "Detect / amplitude & …". A name of three or more words was cut on its second line: the strip widened only to the longest word. It now widens until the name reads whole on two lines (the maintainer's choice: #340) |
| AM4 B16 at strip width 50 | failed, fixed | Windows: "Detect / amplitu…", "BIDS / epoc…" (the same cause as AM3); the Input strip at 150 % showed "BIDS re" and "OFFLIN" (its controls were not measured; now they are: #341) |
| AM5 B16 at 200 % | not run | *Text size* offers 90–150 % only; the step was wrong |
| AM6 The ERP key and the Review headers | passed; one follow-up fixed | Windows: the key beside the traces, the headers whole. The key's text was 8–9 pt beside 15 pt text (read before the stylesheet applied; now it follows the text size: #342). A grab of the ERP view alone drew the key at the top left, over the axis, while the whole window's grab showed it on the right: to look at on a real screen |

The Epochs strip's long *Around events* values end in "…" at every size,
with the whole value in the tooltip, as designed.

The follow-ups were rechecked on Windows before v1.0.0rc2 (2026-12-13,
`main` at 1fba8a2), by the agent on the same workstation driving the real
window (two 2560 × 1440 screens at 100 %; drags by real mouse input,
`SendInput`). The user's own settings were left untouched (a copy).

| Item | Result | Notes |
|---|---|---|
| AM7 #343 the strip row at full height | passed | Windows: maximized at 100 %, the strip row 272 of 272 px with no scroll bar, settings and log 174 px each; at `QT_SCALE_FACTOR=1.25`, 275 of 275, settings and log 158 |
| AM8 #344 one drag to the shortest window | passed | Windows: the first drag went 900 → 366 px (the minimum), a second no shorter; at 1.25, 900 → 367. At the shortest window: view 140, strip row 110 (scrolls), settings and log 38 |
| AM9 #340 long names at 100 and 150 % | passed | Windows: all 8 names whole on at most two lines, no "…"; "Detect / amplitude & flat" at 168 px (100 %) |
| AM10 #340, #341 strip width 50 | passed | Windows: every name whole at 100 and 150 %; the Input strip (166 / 222 px) shows "BIDS recording", "◼ OFFLINE" and "Recording…" whole |
| AM11 #342 the ERP key | passed | Windows: the key's text 10 pt at 100 %, 15 pt at 150 %, as the window's; beside the traces on the screen. A `widget.grab()` of the ERP view alone still draws it at the top left, over the axis: Qt's grab of one view, not what the screen shows |
| AM12 Memory of a 1-hour offline run (beta Q4) | passed (peak measured; not on a 16 GB PC) | Windows, the 128 GB workstation (2026-12-13, 1fba8a2): a 1-hour 64 ch / 1 kHz `.set` through band-pass, notch, re-reference, Epochs and two writers, `--no-sterile`. Peak 5.35 GB in both runs (the beta: 8.9 GB), 43 s and 31 s, no page file use, all three files written. Linux, Claude, a 15 GB container: peak 5.47 GB, 80 s, all three files written. Whether a 16 GB Windows PC swaps on it was not tested; the peak leaves it about 10 GB |
