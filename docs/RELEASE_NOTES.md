# Release notes

Every package (`meegxer`, `meegxer-core`, `meegxer-nodes`, `meegxer-plugins`,
`meegxer-gui`, `meegxer-cli`) is released together with one version
(`docs/dev/RELEASING.md`). Install or upgrade: `uv tool install --python 3.14
--prerelease allow meegxer` (or `uv tool upgrade meegxer`).

## Next (not released yet)

### What's new

- **Licence audit.** `docs/LICENSES.md` lists the licence of every package
  MeegXer installs (all 82 can be combined with GPL-3.0-or-later), of what
  its images fetch when they are built, and of the data its samples and
  replications download. A test fails when a new dependency's licence is
  unknown or incompatible (`tools/licence_audit.py`).
- **A DOI for every release.** Each published release is archived on
  Zenodo with its own DOI, so a paper can cite the exact version it used.
  `CITATION.cff` (GitHub's *Cite this repository*) and `.zenodo.json` name
  the authors with their ORCID iDs, and a test keeps the two files the same.
- **CSD checked against Kayser's CSD toolbox.** The CSD strip now matches
  the toolbox's own spherical-spline code (`GetGH` and `CSD`, version 1.1)
  to within 3e-13 of its output, with and without a bad channel. This was
  the last built-in method missing from the validation report
  (`docs/VALIDATION.md`).
- **Resting-state replication.** MeegXer reproduces the eyes-open and
  eyes-closed alpha of OpenNeuro ds004148 (Wang et al. 2022, 60 people,
  three sessions) from the raw recordings: the paper's band-pass, average
  reference, ICA with ICLabel removing eye components, and Welch spectrum.
  Every session passes at Fz, Cz and Pz: eyes-open alpha is lower
  (p < 10⁻¹⁸), the group mean is within 0.1 dB of the reference's, and
  98–100% of the people agree within 1 dB. Results and how to run it are in
  `docs/RESTING_STATE.md` (`tools/resting_replication.py`).
- **High-contrast themes.** *High contrast dark* and *High contrast light*
  (*Settings → Appearance → Theme*, or `--theme high-contrast-dark`) keep
  text at 7:1 or more against its background (WCAG 2.2, level AAA) and
  borders, status and strip colours at 3:1 or more. *Follow the system* now
  picks one of them when the operating system asks for more contrast, and
  follows the system's light, dark and contrast changes while the window is
  open (it read them only at start).
- **The chain from the keyboard.** Tab reaches every strip and probe tap;
  on one, ← and → move along the chain (Home and End go to its ends),
  Enter or Space selects a strip and Delete removes it (Ctrl+Z brings it
  back); on a tap, Enter shows or hides it and Shift+Enter makes it Main.
  Where the keyboard is is marked (WCAG 2.2, 2.4.7): a ring inside a strip,
  a button drawn inverted, a field with an accent border. A click is not
  marked, so the window does not light up whatever was last clicked.
- **Names for screen readers.** Every control the keyboard reaches has a
  name a screen reader says (WCAG 2.2, 4.1.2): a strip its name, its group
  and its place ("High-pass, preprocessing strip, 2 of 5") with its status
  (the LED's colour, in words) and its settings; a probe tap the strip it
  follows and whether it is shown; ↶ ↷ ☀ ⚙ ? ◀ ▶ what they do; a setting's
  field its label, in the strip settings and in *Settings*.
- **BIDS derivatives pass the BIDS validator, in CI.** A new
  *Interoperability* job runs the BIDS project's validator (3.1.1, pinned) on
  the derivatives of a two-subject dataset through every BIDS writer (the
  cleaned recording, epochs and ERPs, features) with the QC reports: no
  errors. A second test breaks one file and expects the validator to say so.
- **HED and other event columns reach the BIDS derivatives** (spec 1.1.0).
  A BIDS input's `events.tsv` columns beyond onset, duration and trial_type
  (`HED`, `value`, `response_time`, …) are carried into the derivative's
  `events.tsv`; they were dropped before. A renamed event keeps its row's
  values, and events the pipeline added (a review's marks) get `n/a`.
  `events.json` carries the raw descriptions of those columns, with
  trial_type's `Levels` and `HED` maps following renames, and
  `dataset_description.json` inherits `HEDVersion`. CI checks the HED with
  hedtools and with the BIDS validator. hedtools' dataset validator (1.3.0)
  stops on the `Description` key of MeegXer's table sidecars, which BIDS
  allows; its per-file validation works.
- **Test coverage, with a floor, in CI.** The Linux 3.14 test job measures
  coverage of the whole suite, GUI included, and of the processes it starts
  (the daemon, plugin workers, the CLI): 93 %. The report is in the job's
  summary; CI fails below 90 % (`fail_under` in `pyproject.toml`).
- **Latency targets, memory and an 8-hour soak.** Acceptance test 3 now has
  its targets: end-to-end p95 under 150 ms for monitoring and under 50 ms for
  closed-loop BCI. `tools/stability_test.py` checks both, and that the
  daemon's memory does not grow once warmed up (at most 32 MB, its child
  processes included); its report gives the daemon's CPU use. Every
  Saturday the self-hosted Windows runner soaks for 8 hours at 64 ch / 1 kHz
  with a plugin, in place of the nightly run.
- **The same session, the same output, on Linux and Windows.** CI runs a
  session per built-in strip (and a few chains) on Linux, runs the same
  sessions again on Windows and compares every output file: the same bytes,
  else within a tolerance documented per case (`tools/cross_os.py`; the
  report is in the job's summary). An EEGLAB `.set` keeps its samples in
  single precision; there a sample may differ by one float32 step, the
  file's own resolution. Two strips differ more, within a stated
  tolerance: Interpolate bad channels (1e-8; an ill-conditioned matrix
  inverted by LAPACK) and specparam (1e-3; an iterative fit's stopping
  point).
- **An epochs `.set` file no longer records when it was written.** The same
  epochs written twice gave different files (the MAT-file header held the
  time); it now has the fixed header the recording's `.set` has.
- **Acceptance test 5 every night, on Windows with Docker.** A nightly
  workflow (*Windows with Docker (nightly, weekly soak)*) runs `docs/dev/TESTING.md` §A on
  a self-hosted Windows runner with Docker Desktop: the static checks, the
  reference plugin images built and checked, the whole suite with them (a new
  GUI test inserts a containerized plugin while the chain runs) and the
  30-minute stability run with a plugin. From `main` only, never on pull
  requests; setting up the runner: `docs/dev/WINDOWS_RUNNER.md`.
- **FieldTrip reads MeegXer's `.set` files, in CI.** FieldTrip joins the
  Octave image as a pinned plugin (`meegxer-plugin octave build --with
  fieldtrip`, release 20261124, only its file readers, about 7 MB); EEGLAB's
  dipfit, which was thought to bundle it, does not. Its readers read a
  recording, one without events, its epochs and a BIDS derivative's `.set`
  as MNE does (rate, channels, types, units, data, events). In GNU Octave
  FieldTrip cannot read BIDS sidecars (they need MATLAB's `readtable`).
- **Fixed: `.set` files FieldTrip could not read.** Channels with no
  position were written with NaN coordinates (FieldTrip: "cannot determine
  geometrical units"), and a recording with no events had no `event` field
  (FieldTrip's `ft_read_event` stopped). Unplaced channels are now written
  with no coordinates and an empty `event` field, as EEGLAB writes them.
- **Keyboard and screen readers** in the guide (`docs/KEYBOARD.md`): every
  key of the main window, the chain and the review windows, how the
  keyboard's place is marked, and what a screen reader says.

### Changed

- **`yulewalk` rewritten from its paper.** The Octave image's `yulewalk.m`
  and the EEGLAB ASR plugin's `mx_yulewalk.m` are MeegXer's own design by
  the modified Yule-Walker method (Friedlander & Porat 1984), written in a
  clean room (the old version's steps followed MATLAB's own too closely;
  `docs/LICENSES.md`). It matches the filters EEGLAB precomputes for ASR to
  1e-10 at 100, 128, 256, 300, 500 and 512 Hz. At 200 Hz it differs inside
  the 8 Hz notch (|H| within 1e-3), so the ASR plugin's output differs
  slightly from `clean_asr`'s at that rate. At the other rates the filter
  is as before (within 1e-5 dB). It no longer calls the signal package's
  `polystab`. **Rebuild the Octave image** (`meegxer-plugin octave build`):
  an old one is refused, as its code no longer matches. Rebuild the ASR
  plugin's image too (its `docker build` line in its README) to run the new
  code; an old one keeps running the old.

## 1.0.0rc2 (2026-12-13): Basic operations, and the beta round's fixes

The second release candidate of 1.0. Seven *basic operation* strips let
people explore EEG in the window without code, as BrainVision Analyzer,
ERPLAB and OpenViBE offer them: *Channel maths*, *Maths*, *Smooth*,
*Detrend*, *Normalize*, *Derivative / integral* and *Threshold → events*
(`docs/dev/ROADMAP.md` M12.11). Each one computes with NumPy or SciPy, is
compared with them in the validation report, runs live and offline, and is
exported as code. A signal now carries its unit, so the views draw each
channel in its own (µV, µV², µV/s, log10(µV), no unit).

It also carries the fixes from the beta round on Windows (B1–B24): a live
setting the signal cannot take is refused while the run goes on, a stopped
LSL stream is noticed and its gap marked, the window recovers when its
engine dies and asks before closing during a run, the standalone export
covers BIDS input and writers, the command line and window say things
plainly, and the window fits small screens and large text. An offline run
needs about 40 % less memory (an hour of 64 channels at 1 kHz: 8.9 GB down
to 5.5 GB). Plus the fixes since rc1: the engine no longer stalls at the end
of a large offline run on Windows, the Spectrum view no longer folds high
frequencies, and the GUI tests no longer time out. The frozen 1.0 specs do
not change (the control API's status gains an additive `notes` field). The
usability round (`docs/dev/USABILITY.md`) has not run yet: its fixes go into
the next candidate.

Checked in `docs/dev/TESTING.md` §AL by Claude on Linux (the CLI, the real
window offscreen against the daemon), then on Windows in a real window;
§AK's recheck on Windows confirmed rc1's fixes and the stall's, and §AM the
beta round's window fixes (B15, B16) and, rechecked, the follow-ups fixed
after it.

### Upgrading from 1.0.0rc1

- Install or upgrade with `--prerelease allow` (as above): 1.0.0rc2 is a
  pre-release.
- **Shut down a daemon rc1 left running** (`meegxer shutdown`) before
  starting the new window, which would otherwise connect to it: the old
  daemon has none of the new strips and sends no units. (The new window
  still reads the old display frames, protocol 0.4; the daemon now sends
  0.5, which carries each channel's unit.)
- **Rebuild the Sterile image** (`meegxer sterile build`): the worker runs
  the new strips. The Octave image is unchanged.
- Pipelines, sessions and plugins from rc1 load unchanged (spec 1.0.0).
  Settings are unchanged (*Ask before closing while a pipeline runs* now
  covers offline runs too).
- The control API's `status` reply gains `notes` (the MeegXer version and
  its last five notes); clients that ignore unknown fields are unaffected.
- No new dependencies.

### What's new

- *Channel maths* (Channels & reference), the first basic-operation strip
  (`docs/dev/ROADMAP.md` M12.11). It makes channels from expressions on the
  others, such as `HEOG = F7 - F8; ROI = mean(P3, Pz, P4)`, as ERPLAB's
  Channel Operations and BrainVision Analyzer's Linear Derivation do. The
  result stays in volts. A name the recording already has replaces that
  channel. It runs live and offline, and it is exported as MNE code. The
  validation report compares it with `mne.set_bipolar_reference`.
- *Threshold → events*, a basic operation: an event (onset and duration)
  for each span where a channel passes a level, above or below it, in µV
  for volts. A hysteresis keeps noise around the level from splitting a
  span; spans shorter than a shortest span are dropped, and spans starting
  within a refractory period after one are skipped (both MeegXer's
  settings). Live, an event is sent when its span ends. The validation
  report compares the spans with NumPy's runs above the level.
- *Derivative / integral*, a basic operation: the derivative by central
  differences (`numpy.gradient`; live, one sample late) or the integral as
  the cumulative trapezoid from the first sample
  (`scipy.integrate.cumulative_trapezoid`; put Detrend or a high-pass first,
  or a DC offset adds up without bound). The unit follows (V/s, V*s),
  shown on the axis in µV/s and µV·s, the units Maths' amounts and
  Threshold's level are then typed in. The validation report compares it
  with NumPy and SciPy.
- *Normalize*, a basic operation: each channel as z-scores (mean 0, SD 1,
  as `scipy.stats.zscore`) or min-max scaled to 0..1; the result has no
  unit, and the axis says "no unit". It is fitted as Detrend (decided 2026-12-10): offline on the whole
  recording, live on the calibration, whose scale is then kept. A flat
  channel becomes 0 rather than NaN. It is exported as NumPy code, and the
  validation report compares it with SciPy and NumPy.
- *Detrend*, a basic operation: subtract each channel's mean (the DC
  offset), its least-squares straight line, or the mean of a baseline
  range (seconds from the recording's start, as EEGLAB's `pop_rmbase` on
  continuous data). It is fitted (decided 2026-12-10): offline on the whole
  recording, which gives `scipy.signal.detrend`; live on the calibration,
  whose mean or line is then subtracted from every block. It is exported
  as SciPy code, and the validation report compares it with SciPy.
- *Smooth*, a basic operation: moving average, moving RMS, Savitzky-Golay
  (each over a window centred on the sample) or an exponential moving
  average (time constant, causal). Past the recording's ends the first and
  last samples are repeated, so the edges do not sink towards zero. Live,
  the centred windows come half a window late (decided 2026-12-10);
  offline there is no delay, and the exponential has none either. It runs
  live and offline, is exported as SciPy code, and the validation report
  compares it with SciPy (`uniform_filter1d`, `savgol_filter`, `lfilter`).
- *Maths*, a basic operation on each sample: absolute value, square, square
  root, log (base 10), gain, offset or clip, on the channel types the strip
  is set to (EEG by default). Amounts are typed in the unit a channel is
  shown in (µV for volts). The unit follows the operation (V² after a
  square, V after its square root, log10(µV) for a log), and Channel maths
  keeps it (it refuses to add channels in different units). Values below
  the square root's or the log's domain are lifted to 0 or to the log floor,
  so no NaN reaches the strips after it (decided 2026-12-10). It runs live
  and offline, is exported as NumPy code, and the validation report compares
  it with NumPy. It is listed under *Preprocessing › Basic operations*.
- A signal can carry its unit (decided 2026-12-09), for the basic-operation
  strips that take channels out of volts (a square, a log, a z-score). The
  unit travels with the data, through the offline cache, the display
  (protocol 0.5, `ch_units`), the Sterile worker and around a plugin. The
  files write such channels as *misc*, their values as they are, so no reader
  takes them for EEG in volts. The unit is written where the format has a
  field: EDF's physical dimension, BIDS `channels.tsv` `units`, and an Epochs
  strip's windows. A `.set` file has no such field, so there only the type
  changes. Signals in volts are written as before.
- The views draw each channel in its unit: volts in µV, V^2 in µV², any
  other unit as it is, named on the axis (*mixed units* when the channels
  shown differ). In the stacked view, a row in another unit is fitted to its
  own row. The ERP view and the running ERP keep each channel's unit.

### Changed

- **A new front page.** The README shows the window (in the dark and light
  themes), what MeegXer is for, a two-line install and links into the docs.
  The full install steps moved to `docs/INSTALL.md` and the command-line
  guide (runs, BIDS derivatives, sessions, the headless daemon) to
  `docs/COMMAND_LINE.md`; the developer setup is in `CONTRIBUTING.md`.
  `tools/readme_screenshot.py` renders the README's images.
- **A user guide site.** The pages in `docs/` build into a site (Sphinx,
  MyST and the PyData theme) in four parts: get started (install, a
  quickstart), how-to guides, reference and explanation. CI builds it on
  every pull request; it is published to GitHub Pages from `main` once
  Pages is switched on.
- **The reference in the user guide.** Every built-in strip, under its *Add
  strip* menu heading, with its settings (defaults, allowed values, units)
  and what to cite, generated from the strips themselves; the Python API
  from its docstrings; and the specification (`spec/`).

### Fixed

- **The run's log names the ERP file the epochs writer adds.** With *ERP*
  on (the default) the Epochs writer also writes each label's average as
  `name-ave.fif`; `meegxer run` and the window's log named only the epochs
  file. Both now say `wrote …-ave.fif` / *Saved …-ave.fif* too.
- **No "input: no epochs" note for a plain recording.** Every offline run
  from a file said its input cut no epochs (the note from beta B14 meant for
  an Epochs strip); it now comes only from an Epochs strip, or from an
  epochs file whose epochs were all left out.
- **An offline run needs about 40 % less memory** (beta question Q4). An
  hour of 64 channels at 1 kHz (a 0.9 GB `.set`) through band-pass, notch,
  re-reference, Epochs and two writers peaked at 8.9 GB; it now peaks at
  5.5 GB (about 6× the file instead of 10×), with the same files written.
  The input's samples are freed once the first strip has read them, each
  stream is freed before its last writer closes, a file writer no longer
  keeps its first block (in an offline run, the whole recording), what MNE's
  EEGLAB reader leaves behind is collected straight away, and the writer
  reads its spool back in one copy. Each strip still holds its input and its
  output at once, so memory grows with the recording: at the same rate 2 h
  of 64 ch / 1 kHz needs about 11 GB. With `--jobs N` (or
  `general.batch_jobs`) each worker needs its own.
- **A live setting the signal cannot take is refused, and the run goes on**
  (beta B1). A filter edge at or above the stream's Nyquist frequency
  (`meegxer set hp low=999` on a 500 Hz stream) was accepted, and the next
  block stopped the run. It is now tried against the signal the strip is
  running on first, and refused with the reason, as it is after the run
  ends.
- **A live LSL stream that stops is noticed** (beta B2–B4). When no samples
  come for 2 s the LSL input shows *waiting for its stream* and the log
  says so (the run went on as if nothing had happened). When the stream
  comes back after a break of more than 1 s (or 500 sample periods), the
  first sample after it gets a `BAD_gap` mark and the log says about how
  long was lost, as the XDF input marks its breaks: the samples on either
  side are joined, so the Epochs strip leaves out an epoch across it. Two
  streams of the same name are named in the log, with the one being read.
- **Closing the window during an offline run asks first** (beta B6). It
  stopped the run without a word (an all-subjects run lost its QC summary);
  now it asks, says how many recordings are done, and stops the run only
  when you agree (the *Ask before closing while a pipeline runs* setting).
- **No other pipeline opens while one runs** (beta B7). *New from
  template* or *Open* during a run (an all-subjects one, say) left the
  window out of step with the engine; the log now says to stop the run
  first.
- **The window starts a new processing engine when its engine dies**
  (beta B5). When the engine was killed or crashed, the window stayed
  *running* and Start and Stop failed with "no reply" until it was
  reopened. Now, when nothing answers any more, it starts a new engine,
  says the run it held was lost, and offers to recover a recording that run
  was writing. An engine busy for a moment is left alone, as before.
- **A session made with relative paths runs again** (beta B9).
  `meegxer run pipeline.json -i data/rec.set --session out/run.meegxer.json`
  wrote the input as `data/rec.set`, which is read against the session's
  folder (`out/data/rec.set`), so `meegxer run out/run.meegxer.json` could
  not find it. A relative path is now taken from the folder the run started
  in, and written relative to the session's folder when it is inside it,
  else in full.
- **The window opens only what a run takes** (beta B10). A pipeline file
  written for a newer spec (9.0.0), one with no `spec_version`, two nodes
  with one id, or a node reading from a later one (a cycle) opened in the
  window without a word, though `meegxer run` refused it. The window now
  makes the same checks when it opens a file and says why it did not.
- **A long Smooth window no longer hangs a run** (beta B11). A 1000 s
  window on a 61 s recording ran for minutes at one full core with no
  output: every output sample summed all 160,001 taps. SciPy now picks the
  faster way (an FFT for long windows): the same result, in under a second.
- **Another pipeline's derivatives are not taken as done** (beta B12).
  Running a different pipeline into derivatives an earlier one wrote said
  *already done, skipped* for every recording and exited 0, leaving the old
  results. Each such recording now fails with the reason, its files kept;
  `--overwrite` (or another `--bids-out`) replaces them. Rerunning the same
  pipeline still skips what is done (`spec/bids-derivatives.md`).
- **A wrong, locked or folder input says so in one line** (beta B13). A
  `.txt` input ended in a bare `AssertionError` from MNE's BOXY reader (a
  130-line traceback); it now says the file could not be read as a
  recording and which formats are. A folder given as the input is called a
  folder, not "not found", and a locked file `meegxer run` reads or writes
  gives the system's message instead of a traceback.
- **An Epochs strip that cuts no epoch says so** (beta B14). When no chosen
  event had its whole window in the recording (a window longer than the
  recording, or an event name that is not there), the run gave no epochs
  and no message; it now notes why (`meegxer run` and the window's log).
- **Live notes are not logged as errors** (beta B19). Esc disarming the
  keyboard read *Error: keys: disarmed by Esc*, as did an LSL input waiting
  for its stream and a writer's skipped save. A live run's status now has
  `notes` beside `errors` (`spec/control-api.md`): the window logs a note as
  it is, and `meegxer status` prints it as `note:`.
- **`-o` says where the recording goes** (beta B8). It added a writer
  beside the pipeline's own, so the ICA template also wrote into a dataset's
  derivatives, and on a file not named the BIDS way failed with *BIDS output
  needs subject and task*. With `-o` the pipeline's own recording writers
  (`.set`, EDF, BIDS) are now left out, each named in a note; with
  `--bids-out` its `.set`/EDF writers are. Feature tables, LSL outputs and
  device sinks still write (`docs/COMMAND_LINE.md`).
- **A second Start during a live run says it runs** (beta B20). It logged
  *Could not load the pipeline* (the engine refuses another while one
  runs); the window now says the pipeline is already running.
- **Reviewer 1's save is no failed run** (beta B18). With two reviewers,
  saving the first review was logged as *Offline run failed*; the window now
  says the review is saved and that another reviewer runs it next.
- **The ICs view's axis is in arbitrary units** (beta B17). It said µV; an
  independent component's scale is arbitrary, so its axis now reads *a.u.*,
  as MNE plots ICA sources. The traces are drawn as before.
- **The window fits a laptop's height** (beta B15). It could not be made
  shorter than 663 px on Windows, more than a 1366x768 screen at 125 % has.
  On a short window the strip row now scrolls up and down instead of forcing
  the height, and the signal view keeps 140 px there (200 otherwise). The
  strip row gets its whole height first, from the strip settings and log,
  so on a laptop at full height every strip shows whole without a scroll.
  One drag makes the window as short as it goes (on a large screen the
  first stopped at about 426 px and a second reached 366).
- **Clearer command-line messages** (beta B24):
  - `meegxer nodes` lines up its columns.
  - `meegxer run --help` lists each plain flag once (`--overwrite`, not
    also `--no-overwrite`), so names are no longer cut in a narrow window.
    `--sterile/--no-sterile` stays a choice over the setting.
  - `meegxer run` says `wrote FILE` for the pipeline's own writers too.
  - A file that is not JSON is named, with what is wrong. An unknown strip
    gets close names and a pointer to `meegxer nodes`, not all 57 names.
  - A cut-off of 0 Hz now reads "must be above 0 and below Nyquist", not
    "must lie between 0 and Nyquist".
  - `meegxer status` (or set, stop…) with no daemon answers at once, not
    after 5 s, with the full config path.
  - `meegxer version` says when it is a development checkout (0.0.0).
- **`meegxer demo ssvep [OUT]`** (beta B24): the SSVEP → keypress demo is
  a command, so a pip or uv tool install has it (it was
  `tools/ssvep_demo.py`, only in the repository, and it took `--help` for a
  folder name). It says that the live run plays the file as if it were a
  stream; no amplifier or LSL is needed. `tools/ssvep_demo.py` still works
  and calls it.
- **`meegxer-plugin` looks and answers like `meegxer`** (beta B24): it is
  a Typer command now, with the same help layout. A wrong command line names
  the option at fault (`Invalid value for --script: …`) and still exits 2.
  The flags and exit codes are unchanged. The local-code notice has a blank
  line after its first line, as between its paragraphs.
- **Clearer window wording** (beta B24):
  - New from template no longer tells a live template (SSVEP BCI, which
    reads a stream) to set a BIDS dataset.
  - A FIR high-pass or low-pass strip shows only the cut-off it uses, as
    the IIR filters do.
  - The Review window's tables size their columns to their headers, so
    "Duration (s)" is no longer cut at large text sizes.
- **Large text fits** (beta B16). At 150 % text size strip names were cut
  ("EOG regres…"): a strip's width now grows with the text size (Settings →
  Appearance → *Strip width* is a percent of 158 px at 100 %), and a strip
  is never narrower than its name needs to read whole on two lines (so
  "Detect amplitude & flat" is no longer "Detect / amplitude & …"; such a
  strip comes out a little wider than *Strip width*). The Input strip is
  never narrower than its input's name and its buttons ("BIDS re",
  "OFFLIN" at a narrow *Strip width*). The ERP key
  sits beside the traces instead of over them, at the window's text size,
  in columns when a butterfly names many channels. The Review window's
  channel names no longer pile up: when rows are closer than a name is
  tall, every few rows are named (the others: Bad channels, or hover).
- **A shared session opens in the window** (beta B21). It failed with
  "input file not found: <input>.set"; the window now asks for the recording
  (or BIDS dataset) and leaves out the writers whose file name was removed,
  as `meegxer run` does.
- **The ICA cleaning template exports as a standalone MNE script** (beta
  B22, part 1). The BIDS input and the BIDS writer now have MNE code: the
  script reads one recording of a BIDS dataset (mne-bids, with its
  `events.tsv`) and writes the cleaned signal where MeegXer's writer does
  (`derivatives/meegxer/…_desc-clean_eeg.set`, without the sidecars).
- **The ERP study template exports as a standalone MNE script** (beta B22,
  part 2): the BIDS epochs writer writes the epochs and each label's ERP
  where MeegXer's does. The Epochs strip's script now numbers the labels as
  they first come, as MeegXer does (it numbered them alphabetically, so the
  ERPs came in another order); on ERP CORE's flanker subject the script's
  ERPs are MeegXer's to 1e-12 V.
- **The resting-state template exports as a standalone MNE script** (beta
  B22, part 3), so the three offline templates now all export; SSVEP BCI is
  live and needs MeegXer. After Reject segments, the PSD, band power, Morlet,
  specparam, connectivity and complexity strips may follow in a script:
  their windows start again at each piece, on the recording's clock, as
  MeegXer's. The BIDS feature writer writes MeegXer's table.
- **An engine that stops at start is no traceback** (beta B23). When the
  processing engine ended at once (once on Windows, with 0xC000013A: an
  interruption), the window gave a raw traceback. It now starts the engine
  once more; failing again, it says why in one line and in a dialog, the
  exit status in words.

- **The Spectrum view no longer folds high frequencies offline.** It took
  the spectrum of the display's min/max bins at their rate, so on a 20 s
  span (250 Hz recording, about 83 bins a second) a 50 Hz line showed near
  33 Hz. Offline it now reads every sample of the span; live it ends at half
  the display frames' rate (125 Hz) and the axis says so.
- **The log says when a live calibration is done.** *Calibrate* logged
  "Calibrating … on 5 s of input…" and then nothing; the strip's status
  changed, but the log did not say so. It now adds "*strip*: calibrated."
  when the model is ready.
- **Maths and Threshold amounts say their unit.** After a derivative (or
  Square, Normalize, …) *Maths* (offset, clip) and *Threshold → events*
  (level, hysteresis) read their amounts in the input's shown unit, but the
  field and the strip's card still said µV. They now say the input's unit
  once its data is there (µV/s, µV², nothing after Normalize; decided
  2026-12-11); before the first run they say µV, and the setting's help
  says "in the shown unit".
- **A comparison tap in another unit no longer hides Main.** In *Overlay*
  (and *Spectrum*) every tap was drawn on Main's axis, so after Normalize or
  a derivative the Input's µV traces flattened Main to a line at zero, under
  an axis in Main's unit; *Difference* subtracted across units. One axis now
  has one unit (decided 2026-12-11): a comparison in another unit is left
  out, the legend saying so ("Input not drawn: µV, not no unit"), and
  *Difference* says it needs two taps in one unit. *Stacked view* shows
  each in its own unit. Found in the basic-operation strips' manual checks.
- **The window no longer says the processing engine is not answering at the
  end of a large offline run** (Windows, the ERP study: about 1 run in 3).
  At the end of a run the daemon flushed its scratch copies of the views'
  samples to disk. On Windows that took about 3 s, and Python's flush blocks
  every other thread of the daemon while it runs, so the window's status
  request went past its 3 s limit. The files are only scratch, read through
  memory and deleted with the run, so they are no longer flushed. Every run
  still finished and saved its files.
- **The GUI tests no longer go past the test timeout on a slow Windows
  machine** (rc1's known issue; seen again in CI on PR #300). The three
  tests that restyle the whole application now each run in a pytest process
  of their own. Before, every widget earlier tests had left (35,000 by the
  end of the run) was restyled with them. This is the test suite only, not
  MeegXer.

## 1.0.0rc1 (2026-12-08): Frozen and validated

The first release candidate of 1.0 (M12). The specs are frozen: pipelines,
sessions, plugins and BIDS derivatives written for 1.0 load in every 1.x.
Every built-in strip with a numerical method is compared with a reference
implementation (`docs/VALIDATION.md`), and the seven ERP CORE components are
replicated from their raw recordings (`docs/ERP_CORE.md`). A new strip
removes the ICA components you name, as EEGLAB's `pop_subcomp`. And three
fixes from the usability round's dry run: the window runs a chosen set of
subjects, says where a run saved its files, and no longer fails a subject
run with *Any task*. This candidate is the build for the usability round
(`docs/dev/USABILITY.md`): its fixes go into rc2.

Checked in `docs/dev/TESTING.md` §AK by Claude on Linux (the CLI, the real
window offscreen against the daemon, the sample data downloaded), then on
Windows in a real window, with both images built on Docker Desktop.

### Upgrading from 0.5.0b4

- Install or upgrade with `--prerelease allow` (as above): 1.0.0rc1 is a
  pre-release.
- **Pipelines, sessions and plugins from 0.5.0b4 load**: the CLI warns
  that they are deprecated until they are saved again (sessions: run them
  again with `--session`), and the window saves them for 1.0.0. MeegXer now saves them for spec 1.0.0, which 0.5.0b4
  cannot read. Settings are unchanged (`state.json` adds the subjects
  chosen per dataset).
- **Rebuild the Sterile and Octave images** after upgrading:
  `meegxer sterile build` and `meegxer-plugin octave build`.
- **EOG regression** is now version 0.2.0 (it centres the EOG; below): a
  session saved with a calibrated 0.1.0 model needs the strip calibrated
  again (`--allow-version-mismatch` drops the old model).
- No new dependencies.

### What's new

- **The specs are frozen at 1.0** (spec 1.0.0). The node manifest, the
  pipeline, the session file, the plugin protocol and the BIDS-derivatives
  layout are stable: until 2.0 they only grow (`spec/README.md`). Pipelines,
  sessions and plugins written for 0.2.x still load, with a deprecation
  warning until they are saved again (sessions: run them again with
  `--session`); MeegXer now saves them for 1.0.0. A plugin built with the
  0.2 SDK keeps working; rebuild it with the new SDK to drop the warning. A
  manifest that declares `latency_samples` is told it is deprecated (it was
  only ever informational). After updating, build the Sterile and Octave
  images again (`meegxer sterile build`, `meegxer-plugin octave build`).
- **A validation report** (`docs/VALIDATION.md`, M12.2): each built-in strip
  against a reference implementation of its method (MNE, SciPy, mne-connectivity,
  antropy, specparam, scikit-learn, EEGLAB), with the measured error and the
  tolerance each must meet. The rows are the test suite's own comparisons; CI
  renders the report on every run (`tools/validation_report.py`). Every
  built-in strip with a numerical method is in it: the notch filter, causal
  FIR, re-referencing, EOG regression, the three detectors and filter-bank
  CCA are now compared too (against SciPy, MNE, and Chen et al.'s FBCCA
  recipe), and the zero-phase FIR filter against EEGLAB's `pop_eegfiltnew`
  (the same method, Widmann et al. 2015; the report shows where the two
  programs' default transition bands differ: band-pass and band-stop), and
  the Epochs strip and the ERP tap against the EEGLAB calls ERPLAB makes
  (`pop_epoch`, `pop_rmbase`, the mean per bin): the same epochs and ERPs, to
  rounding, where EEGLAB leaves out the sample at the epoch's end.
- **ERP CORE replicated** (M12.3, `docs/ERP_CORE.md`). The seven ERP
  CORE components (MMN, P3, N400, N170, N2pc, LRP, ERN; Kappenman et al.
  2021) from their raw recordings, on every subject they measured: with ERP
  CORE's own choices run in MeegXer, every subject's score is within
  0.0005 µV of theirs; with MeegXer's own automatic pipeline (ICA with
  ICLabel, the Amplitude detector), every group mean falls within the
  published 95% CI. `tools/erpcore_replication.py` (in the repository) runs
  it; the data are fetched, never shipped.
- **Remove components** (a new strip, *Artifact removal*): removes the ICA
  components you list (`2, 5` or `IC02, IC05`) from the signal, as EEGLAB's
  `pop_subcomp`, using the decomposition of the ICs rail before it (an EEGLAB
  file's own, an MNE ICA file's, or an ICA strip's). Put it right after the
  input or the ICA strip (with the ICA strip's classes off, so it removes
  none itself): it refuses a rail that a filter or resampling has come
  between. Which components is a live setting. Compared with EEGLAB's
  `pop_subcomp` and MNE's `ICA.apply` in the validation report; a `.set`
  written after it keeps the components left, as EEGLAB does. A strip that
  reads a rail nobody wrote (e.g. the ICs of a file without ICA) now says so.
- **Run some subjects of a BIDS dataset from the window** (found in the
  usability round's dry run). The BIDS input's *Subject* list has *Choose
  subjects…*: tick the subjects Run offline runs (with *Settings → Processing
  → Workers*, several at once), as `meegxer run --subjects` does; in Advanced
  mode a list can be typed too (`001,002,003`). It is a choice for the run,
  not part of the pipeline (which still names every subject); the window
  remembers it per dataset. Before, the window ran one subject or every one
  (the EEGBCI sample: 218 recordings), and a typed list failed.
- **The window says where a run saved its files** (found in the usability
  round's dry run). An offline run's log names each file its writers saved
  (*Saved …*; an all-subjects run: *Saved to* the derivatives folder). A file
  that already existed is kept, and the status line now says so (*N files not
  saved: existed*), with the log naming the file and the strip whose
  *Overwrite* replaces it: a rerun with new settings left the old results with
  only a log line to tell. A recording an all-subjects rerun skips as done
  is not listed (its files are kept, as the log's line on *Overwrite* says).
  The BIDS writer's own *Overwrite* now also runs a
  recording an earlier all-subjects run finished (it was skipped as done
  unless `--overwrite` was given on the command line).
- **Files for a newer spec are refused clearly** (spec 0.2.24). A pipeline,
  session or plugin manifest written for a spec this MeegXer does not read yet
  (1.0, say) is refused with a message naming that version and saying to update
  MeegXer, instead of a schema error about a pattern; a field this version
  does not know, in a file for a later 0.2.x, says the same. Once MeegXer is
  1.x, 0.2.x files still load, with a deprecation warning, until 2.0. A session
  whose pipeline names another spec version than the session is refused.
- **Room for extensions** (spec 0.2.24): pipelines, sessions and manifests
  may carry fields named `x-*` anywhere, for your own tools; MeegXer ignores
  them. Any other field it does not know is refused, now also in a
  session's provenance, environment and references. A plugin and MeegXer now check each other's spec version when they
  start, so an incompatible plugin is refused with a message naming the
  version to update to.
- **Every hash in a session names its algorithm** (spec 0.2.24): a custom
  script's or local plugin's code hash is saved as `sha256:<hex>`, like file
  and model hashes. Sessions saved before still load, with a deprecation
  warning until they are saved again.
- **A Review strip's display settings no longer ask for a refit** (spec
  0.2.24). Changing the montage, filters, sensitivity or page the review
  window opens with marked every fitted strip after it "needs refit" and ran
  the rest of the pipeline again; these settings now only change the display.
  A plugin can mark its own such settings `display_only` in its manifest.
- **A renamed setting no longer refuses a pipeline** (spec 0.2.24). A
  pipeline that picks settings to show on a strip (advanced mode) loads even
  when the strip no longer has one of them (renamed in a later version, say):
  that name is dropped with a warning. It only chose what the strip shows.
- **The FIR filters' help says how their transition bands are set** (MNE's
  rule, each edge its own) and that a band-stop narrower than its two
  transition bands stops fully only near its middle, unlike EEGLAB's.
- **EOG regression centres the EOG on its calibration mean** (version
  0.2.0), as MNE's `apply` centres it over the data: the output is now
  exactly MNE's on the calibration data, where it differed by a constant per
  channel. Sessions saved with 0.1.0 need the strip calibrated again
  (`--allow-version-mismatch` drops its model).

### Fixed

- **Fixed: a BIDS input's one subject with "Any task" failed at the end**
  (found in the usability round's dry run). With *Subject* picked and *Task*
  left at *Any task*, the input read the dataset's only task, but the BIDS
  writers did not: the run failed after processing with "BIDS output needs
  task: … use a BIDS input". They now name their files as the input reads it.
- **Fixed: a `recording` block on a processor was ignored.** A pipeline file
  that put channel or event settings on a processing strip instead of the
  input loaded as if they were not there; it is now refused, naming the
  strip, as the spec says (`spec/pipeline.md`).
- **Fixed: a plugin that changes the channels lost their types and
  positions.** A plugin or custom script returning new channel info (one
  channel dropped, say) left every channel without its type, electrode
  position or ICLabel class, and cleared the bad channels: a BIDS output then
  wrote them all as EEG, with no electrodes file. The host now keeps them from
  the input by channel label (found by the 1.0 spec audit,
  `docs/dev/SPEC_FREEZE.md`).
- **Fixed: a pipeline's name and description lost on saving.** Opening a
  pipeline file in the window and saving it again kept only its strips: the
  file's `name` and `description` were dropped. They are now kept (found by
  the 1.0 spec audit, `docs/dev/SPEC_FREEZE.md`).
- **Fixed: the Python plugin SDK and `MEEGXER_PROTOCOL_FD`.** The spec says
  the SDKs write their replies to that descriptor when it is set, so a
  library printing to stdout cannot corrupt the protocol; the Python SDK
  wrote to stdout regardless (behind an image's `exec 3>&1 1>&2` the host got
  no reply). It now uses the descriptor, as the Octave SDK does (found by the
  1.0 spec audit, `docs/dev/SPEC_FREEZE.md`).
- **Fixed: a Review strip's marks file in a session.** A session made
  relative, and resolved, only the parameters named `path`, `root` or `ica`:
  a Review or Review epochs strip's `file` was written absolute and read back
  against the current folder, so a moved session folder lost its marks. Every
  parameter the node's manifest marks as a path is now handled (found by the
  1.0 spec audit, `docs/dev/SPEC_FREEZE.md`).
- **Fixed: a BIDS features table from a rail input.** A *BIDS features
  table* strip reading a rail output (`ep:epochs`) failed at the end of the
  run (`KeyError: 'ep-epochs'`): it looked its file name up as a node. It now
  writes `…_ep-epochs_features.tsv` and its sidecar names the rail's strip
  (found by the 1.0 spec audit, `docs/dev/SPEC_FREEZE.md`).
- **Fixed: the Input strip's card said "every subject"** when subjects were
  chosen for the run; it now shows them (*2 subjects: 01, 03*) (found in
  the Windows check, `docs/dev/TESTING.md` §AK6).
- **Fixed: the window's log left out a run's notes.** `meegxer run` prints
  what a strip says at the end of a run (the `.set` writer: "stored the ICA
  decomposition (16 components …)"); the window now logs the same, naming
  the strip (§AK3).
- **Fixed: a ticked row in a list showed a bare ✓ in the dark theme**
  (*Choose subjects*). It shows a box and a tick, in both themes (§AK6).
- **Fixed: the live status said Sterile only after the first block.** Right
  after start, `meegxer status` and the window showed a Sterile run as not
  Sterile (found by a test that failed on Windows, §AK).
- **Fixed: one slow reply left the offline view blank.** When the engine
  was busy (a loaded PC) and a request for the view's data timed out, the
  window kept that failure, and the view stayed empty until it was
  scrolled. It now asks again a second later (found by a test that failed
  on Windows CI).

### Known issues

- **A pin of MeegXer on the Windows taskbar may not stay** after MeegXer
  closes (as in 0.5.0b4; `docs/dev/TESTING.md` §AH7). The Start menu and
  desktop shortcuts work.
- **The GUI tests can go past the test timeout on a loaded Windows PC.**
  On the lab PC, with an image building at the same time, three GUI tests
  took over pytest-timeout's 120 s (the app-wide stylesheet repolishing the
  widgets earlier tests left), and the process then crashed on exit. With
  `--timeout=900` they pass; CI's Windows jobs pass. For rc2. This is the
  test suite only, not MeegXer.

## 0.5.0b4 (2026-12-02): Faster Sterile, reviewed exports

Sterile mode live at half the delay: a run of strips goes to its container
in one hop per block. Reviewed recordings in the standalone MNE export: the
script reads the marks and verdicts of the review strips (Review, Epoch
review, Reject segments) and gives MeegXer's events and epochs with only MNE
installed. MeegXer has an icon. The Add strip menu is regrouped, with one
strip per filter, and Settings gets a Processing page. And the fixes from
the Windows checks in a real window. This closes M11.

Checked in `docs/dev/TESTING.md` §AH and §AI: by Claude on Linux with Docker
(each item's tests, the GUI offscreen, the daemon live through the Sterile
container, `tools/stability_test.py`), and on Windows 11 (Thai regional
format, Docker Desktop) by an agent in a real window, in three runs
(2026-11-29, -30 and 2026-12-01; the full suite: 1111 passed) and by the
maintainer. Every error and difference those runs found is fixed in this
beta (*Fixed*, below). One thing is left to see on a taskbar: whether a pin
of MeegXer now stays after it closes (*Known issues*).

### Upgrading from 0.5.0b3

- Pipelines, sessions and settings from 0.5.0b3 load unchanged; node
  versions, the pipeline spec (0.2.23) and the control API are unchanged. No
  new dependencies.
- **Rebuild the Sterile image** after upgrading: `meegxer sterile build`.
  The worker's protocol changed and the image carries the built-in nodes
  (the Notch changed); a run refuses an image built from other code, and
  `meegxer sterile check` says so.
- Make the shortcuts again to get the icon and the taskbar's identity:
  `meegxer-gui --remove-shortcut`, then `meegxer-gui --create-shortcut`.
- The Notch gains *Phase*, causal by default: a pipeline from before gives
  the same output. Pipelines that name a zero-phase strip (*FIR filter
  (zero-phase)*, …) still load and run; the Add strip menu no longer offers
  them (see below).
- Settings moved between pages (a new *Processing* page); `settings.json`
  and its keys are unchanged.

### What's new

- **Sterile mode, live: half the delay.** A live run in Sterile mode now
  sends a run of strips to its container in one hop per block, rather than
  one hop per strip: band-pass → notch → re-reference at 16 channels and
  500 Hz went from 4.0 ms to 2.0 ms per block (p95 5.2 to 2.6 ms) on Linux;
  a live run through the daemon (high-pass → notch) from 5.8 to 4.8 ms on
  average (on Windows: 5.2 to 4.4 ms). The host still owns every model,
  state and setting; the output is the local run's (bit for bit on Linux;
  on Windows to within rounding, ~1e-18 V, as before: `docs/STERILE.md`).
  Offline runs keep one hop per strip (their blocks are long).
- **The standalone MNE export: the review strips.** `meegxer export
  --standalone` now writes a pipeline with a Review strip: the script reads
  the marks MeegXer saved for the recording it is given (next to it, in its
  BIDS derivatives, or the strip's own *file*), as annotations, with the
  strip's verdicts and bad channels: the same events and epochs as
  MeegXer's run. The Epoch review strip's saved verdicts too (rejected
  epochs dropped, the others relabelled), and Reject segments: the marked
  spans cut and the pieces joined with a `boundary` at each cut, as
  MeegXer's output (an epoch across a cut left out). Review the recording
  with MeegXer first; the script uses the marks as saved (MeegXer also
  checks they were made on the same input). Strips that carry samples over
  after a cut (a filter, a feature strip) are named and left to `meegxer
  export`.
- **MeegXer has an icon.** Amber faders and a teal EEG trace on a dark
  square (`icons/meegxer.svg`). The window shows it, and `meegxer-gui
  --create-shortcut` gives it to the shortcuts: the Linux menu entry names
  the SVG, the Windows Start menu and desktop shortcuts get an ICO Qt draws
  from it (in the config folder), the macOS app an ICNS. On Windows the GUI
  takes its own AppUserModelID (`io.github.meegxer.MeegXer`) and the
  shortcuts carry the same ID, so the taskbar shows the running window with
  MeegXer's icon, rather than the generic glyph of the venv's `pythonw.exe`;
  the window also tells Windows how to start MeegXer again from a pin (the
  shortcuts' command and icon).
- **The Add strip menu, regrouped.** Preprocessing: *Filters*, *Channels &
  reference*, *Marking & review* (the detectors, Review, Reject segments),
  *Artifact removal* (EOG regression, ICA), *Transforms* (Resample, the
  envelope). *Epochs* gets its own section: Epochs, Review epochs, and any
  strip that reads the epochs rail (an epochs script, `process_epochs`,
  whatever its category). Feature extraction: *Spectral* (with the Morlet
  wavelets), *Connectivity & complexity*, *Decoding & BCI*. Output:
  *Files*, *BIDS derivatives*, *Streams*, *Actions*. Each list is in the
  order strips usually run (Pick channels before Re-reference, the
  detectors before Reject segments), and every output says what it writes
  when you hover over it. The categories of five nodes changed to match
  (Resample `rate`, Reject segments `events`, Review epochs `epochs`, the
  three BIDS writers `bids`); scripts and plugins keep theirs.
- **One strip per filter.** *FIR filter (zero-phase)*, *IIR filter
  (zero-phase)*, *Notch (zero-phase)* and *Amplitude envelope (analytic)*
  leave the Add strip menu: the filters' *Phase* (and the envelope's
  *Method*) already pick them offline. The Notch gains *Phase* (Automatic,
  Causal (live), Zero-phase (offline)) for that, causal by default; live, a zero-phase Notch
  (or an envelope's analytic method) is flagged "needs offline", as the
  filters' zero phase is. The templates' filter is now the FIR filter with
  *Phase* zero-phase (the same output).
- **Settings, reorganised.** A new *Processing* page holds what shares the
  computer: *Workers (all subjects)*, *Plugin CPUs (live)* and *Offline
  cache* (from General and Data & storage). General keeps starting and
  closing, with the engine address under *Connection*. Visualization's rows
  come in three sections: *Colours*, *Signal view*, *Spectrum & head plot*.
  On Review, only the chosen units' rows are enabled (sensitivity and speed
  for clinical units, channel spacing and page for µV).

### Fixed

- **Number fields in the system's digits.** On a Windows set to a format
  with other digits (Thai with native digits, Arabic, Persian), the GUI's
  number fields (a strip's whole-number settings, the Settings window, the
  review windows) showed them in those digits, beside strip fields in Latin
  ones; with a decimal comma (German, French) some showed `8,0` and others
  `8.0`. Every number field now writes Latin digits with a decimal point,
  as pipelines do.
- **A refused script in plain words.** *Add a custom script…* that cannot
  be added (a package it needs is not installed) said "Could not add it:
  error: …" with the command to run in backticks; the box now says it in
  plain words (the log keeps the line as the command line gave it).
- **Run offline during the file's preview.** Choosing a file reads it at
  once (its preview); *Run offline* pressed before that was done (a big
  file, a slow PC) was refused, "an offline run is already in progress". It
  now stops the preview and runs the chain; the button stays enabled and
  *Space* runs too (they were greyed out and stopped the preview).
- **A window frozen by many channels.** The signal view drew the Main
  trace with a 2-px pen (1.6 px in the stacked and review windows). Qt
  strokes wide pens slowly: 64 channels' min/max envelopes took ~25 s a
  paint, the window froze, and an offline run's "done" was logged a minute
  late ("done in 3.7 s" logged 73 s after *Run offline*). Every time trace
  is now 1 px wide, Qt's fast path; Main stands out by its opacity.
- **Epochs after a cut in the standalone export.** After a Reject segments
  strip, the exported script numbered the epochs' events on the cut signal,
  where MeegXer numbers them on the recording's clock (an `-epo.fif` reader
  saw other sample numbers), and an Epoch review's verdicts for epochs after
  a cut were not found (a rejected epoch kept). The script now numbers them
  as MeegXer does and finds every verdict.
- **A window closed at once.** A window closed before its start-up check ran
  (the offer to recover unfinished recordings) still ran it afterwards on
  its closed connection, printing "ZMQError: not a socket". The check now
  does nothing once the window has closed.
- **`tools/stability_test.py` on a cold start.** It made its control client
  before the daemon had written its token, and every call went unanswered
  ("no reply within 30 s (no token …)"); it now waits for the token.
- **A small window flashing up on a strip click.** In advanced mode (or
  with the inspector's *Advanced settings* open), the Advanced section was
  shown before it was put in its card: a widget shown with no parent is a
  window of its own, so it flashed up for a moment on each click. It is now
  placed first, then shown.
- **The Add strip menu opened mid-chain.** It opened at the middle of the
  chain, wherever *+ Add strip* (or a gap's *+*) was clicked; it now opens
  at the pointer (at the button when it is pressed from the keyboard).
- **Space on a focused button pressed it twice.** The window's Space
  shortcut pressed the focused button with an animated click, which holds
  the button down; the key's release then clicked it again. One Space on
  *+ Add strip* opened its menu twice (two Esc to close it). It is now
  pressed once.
- **A scroll bar under Settings' page list at 150 % text.** The list was a
  fixed 170 px; at a larger *Text size* its longest name overflowed by a
  pixel. It now fits its names at any text size, also when the size changes
  while the dialog is open.
- **`spec/VERSION` behind the spec.** It said 0.2.11 while the spec went on
  to 0.2.23 (the version pipelines are written with); it now says 0.2.23,
  and a test keeps the two equal. The spec itself is unchanged.

### Known issues

- **A pin of MeegXer on the Windows taskbar may not stay** after MeegXer
  closes. Before this beta's last change it did not (the maintainer's
  check); the window now tells Windows how to start MeegXer again, which
  Windows accepts, but the pin itself is still to be seen (`docs/dev/TESTING.md`
  §AH7). The Start menu and desktop shortcuts work either way.

## 0.5.0b3 (2026-11-28): Scripts

Your own code as strips. Python scripts (MNE, NumPy, SciPy) get templates,
a porting guide and a try-run, work on epochs, come as folders with helpers
and data files, and declare the packages they need; they run in Sterile
mode too. Octave/EEGLAB scripts paste EEGLAB code in, offline or block by
block live, in a pinned, sandboxed Octave image that fetches the EEGLAB
plugins they declare. A pipeline can be exported as a Python script, with
MeegXer or (for the strips done so far) as plain MNE code. A red team
attacked Sterile mode and scripting from a hostile script's side
(`docs/SECURITY.md`): no container escape and no network; what the host
accepts back from a plugin is now checked.

Checked in `docs/dev/TESTING.md`: §Y to §AG by Claude on Linux with Docker (the
real window offscreen, the CLI, the daemon live, the Sterile and Octave
images), and on Windows 11 with Docker Desktop by an agent on the
maintainer's machine (the full test suite, the CLI, the daemon live, the GUI
offscreen, the Sterile and Octave images; 2026-11-27 and 2026-11-28). The
first Windows run found five errors, fixed before this beta (*Fixed*, below:
Octave output of 1 MB or more, a redirected build's output, `add` before
`octave build`, an ICA note without an ICA, stdin from `NUL`); the retest
passed all of them. Not seen in a real window yet: adding an Octave script in
the GUI (AD2), a live Octave script in the GUI (AF2). CI runs the Octave
scripts in the Octave image.

### Upgrading from 0.5.0b2

- Pipelines, sessions and settings from 0.5.0b2 load unchanged; node
  versions and the pipeline spec (0.2.23) are unchanged. No new
  dependencies.
- Rebuild the Sterile image after upgrading: `meegxer sterile build` (a run
  refuses an image built from other code and says so).
- Octave/EEGLAB scripts need Docker or Podman and their image: `meegxer-plugin
  octave build` (a few minutes, the network once; again when a script
  declares a new EEGLAB plugin).
- Control API 0.2.28 (`arm_check`; `arm` takes `confirm`): stop an old
  daemon first (`meegxer shutdown`).
- New setting `general.live_cpus` (`docs/SETTINGS.md`): the CPUs a plugin's
  container may use in a live run (default: all but the first).
- Sessions record more of a script: an Octave script's SHA-256, image,
  EEGLAB version and plugins; a Python script's folder hash and `REQUIRES`
  versions. A saved session's model of a calibrated custom script is
  refitted once (its code is now part of the check that a model still
  fits).
- `meegxer-plugin run|check --script` now ask for the local-code notice
  before a Python script's first run (once per version of it;
  `--accept-risk` accepts it).

### What's new: custom scripts (Python, MNE)

- **Porting your code (custom scripts).** A guide, `docs/PORTING.md`: which
  entry point fits what your code works on (a Raw, blocks, a fitted model,
  windows), before/after recipes for each (CI runs them as written), and
  what changes when you port. `meegxer-plugin new NAME --kind
  process|transform|calibrated|features` writes a working, commented
  template to paste your code into; `meegxer-plugin run --script FILE -i
  REC [-o OUT] [--param k=v]` tries a script on a recording before adding
  it and says what came out (channels, rate, length, events, or feature
  windows).
- **Epochs scripts.** A custom script with `process_epochs(epochs, ...)` works
  on the epochs an Epochs strip cut, as `mne.Epochs` (rejection, baseline,
  relabelling, your own measures that keep epochs), and the strips after it
  get the epochs it returns. `meegxer-plugin new NAME --kind epochs` writes a
  template; `meegxer-plugin run` cuts the epochs first and says how many were
  kept, per label (`-o kept-epo.fif` writes them). It runs in Sterile mode too.
  `meegxer-plugin check` now gives a strip that reads the epochs rail test
  epochs to work on.
- **Script folders.** A method made of several files (helper modules,
  trained weights, a lookup table) is added as its folder: `meegxer-plugin
  add --script lab_method/` or *+ Add strip → ✎ Add a script folder…*. The
  `.py` file that defines the entry function is found; helpers import as
  usual and data files are read next to it. Sessions record one SHA-256 over
  every file of the folder (hidden files and caches left out; at most 100 MB),
  so a changed helper or data file is noticed; Sterile mode sends the whole
  folder into the container.
- **Extra packages for scripts (`REQUIRES`).** A script names the packages
  it imports that MeegXer does not ship: `REQUIRES = ["pyriemann"]`.
  `meegxer-plugin add|check|run` refuse it while one is missing, naming the
  command that installs it; sessions record the versions used (a different
  version warns); `meegxer sterile build` installs them into the Sterile image,
  and a run whose scripts need one the image lacks asks to build again.
- **Custom scripts in Sterile mode.** With Sterile mode on, a custom script
  runs in a container of the Sterile image (no network, read-only, no
  capabilities), like the built-in strips, with the same output. Nothing is
  mounted: its code is sent in when the run starts (checked by its SHA-256),
  so editing a script needs no image rebuild. A local plugin that is a
  program of its own is still refused in Sterile mode, saying so. The local
  code notice now says scripts can run isolated (its wording only: no need
  to accept it again).
- **Sterile runs compute in their container.** A Sterile run no longer reuses
  an output a local run cached (the same output, but it would not have run in
  the container); each mode keeps its own.

### What's new: Octave/EEGLAB scripts (M11.5)

- **The Octave image (Octave/EEGLAB scripts, first step).** `meegxer-plugin
  octave build` builds the image Octave/EEGLAB scripts will run in: GNU Octave
  with the signal package and EEGLAB 2026.0.0 (its core, firfilt and ICLabel,
  at the commits that release pins), sandboxed like any plugin container.
  `meegxer-plugin octave check` runs its self-check (EEGLAB's
  `pop_eegfiltnew` on a test signal) and says what it holds; an image built
  from other code is refused (`docs/OCTAVE.md`). The scripts themselves come
  next.
- **Octave/EEGLAB scripts (offline).** A `.m` file with `function EEG =
  name (EEG, varargin)` is a strip: paste your EEGLAB code in (pop_*
  functions, firfilt, ICLabel). Its settings come from its help block
  (`low : float = 1`, then a description; `(Hz)` the unit) and reach it as
  name-value pairs; `EEG` is the recording in microvolts, as EEGLAB has it;
  events it adds come out as events. It always runs sandboxed in the Octave
  image, its code sent in at the start, so adding one needs no local-code
  notice. `meegxer-plugin new NAME --kind octave` writes a template; `run`,
  `check`, `add` and the GUI's *Add a custom script…* take `.m` files.
  Sessions record its SHA-256, the image and EEGLAB's version.
- **Live Octave scripts.** `function [EEG, state] = name (EEG, state,
  varargin)` runs block by block, live and offline alike: `EEG` is one block
  in microvolts, `state` is `[]` on the first block and whatever the script
  returned after that (MeegXer keeps it). Settings change live.
  `meegxer-plugin new NAME --kind octave-live` writes a template (a
  Butterworth high-pass carrying `filter`'s state); `check --script` runs
  acceptance test 1 on it (block-wise equals one pass).
- **EEGLAB plugins for Octave scripts.** A script declares the plugins it
  needs in its help block (`% Requires: clean_rawdata`, or any repository at a
  full commit); `meegxer-plugin octave build` fetches them into the image at
  their pinned commits (`--with NAME` for more), `octave check` lists them, a
  script whose plugins the image lacks is refused with what to do, and each
  script sees only its own (to keep scripts from clashing; every script is
  sandboxed alike, so this is no security boundary). Known: clean_rawdata, dipfit, EEG-BIDS, at the
  commits EEGLAB 2026.0.0 pins. ASR runs at any rate (MeegXer's `yulewalk`
  port is in the image).

### What's new: a pipeline as a script (M11.7)

- **A pipeline as a Python script.** `meegxer export PIPELINE -o run.py`
  (or `meegxer.api.export_script`, or *Save → Export as Python script…*)
  writes a script that runs the pipeline exactly as MeegXer does:
  `python run.py RECORDING -o OUT`. It embeds the pipeline, or a session
  with its fitted models, lists its strips and the plugins or custom scripts
  it needs, and needs MeegXer. `meegxer export --standalone` (or
  `export_mne`, or *Export as standalone MNE script…*) writes MNE, NumPy and
  SciPy code instead, no MeegXer needed: each strip's own code, tested to
  give what the strip gives. So far for the File input, the filters, notch,
  re-reference, pick channels, resample, interpolate bad channels, CSD, ICA
  with ICLabel (fitted again; a `.set` after it stores the decomposition),
  the detectors (jumps, flat signal, muscle, blinks), the feature strips
  (PSD, band power, Morlet, specparam, connectivity, complexity, SSVEP CCA,
  CSP and LDA fitted again: the feature TSV as MeegXer's), the Hilbert
  envelope, Epochs and the file writers, and your custom Python scripts: a
  script's source is copied in (with its SHA-256) and called as MeegXer
  calls it (`process`, `process_epochs`, `features`, and a live `transform`
  once on the whole recording, its `fit` fitted again first; the same to
  single precision, as MeegXer sends plugins). A pipeline with another strip
  (a script folder, an Octave script, a review strip, …) is named and left
  to the plain export.

### Security

The red team (`docs/SECURITY.md`) attacked Sterile mode and custom scripts
(Python/MNE, Octave) from a hostile script's side: no container escape and
no network. Its findings are fixed, each in its own PR; the limits are in
`spec/plugin-protocol.md`:

- A plugin's stderr lines are cut at 4 KB (a line without end filled
  memory).
- Its output (and its rails and feature windows) must lie within the input
  it was given, by the exact ratio of the rates (it could return 100 times
  its input, or place it at sample 10¹⁵).
- Its events are checked: a text label of up to 256 characters without
  tabs or newlines (which broke events.tsv), within the input given, at
  most one per sample, a payload of a few plain values.
- A script folder holding a link to a file outside it is refused (it sent,
  say, a key from the home folder into the Sterile container).
- The GUI shows a plugin's text (its description, settings, references) and
  the values from a shared pipeline as written, never as HTML, and opens
  only web links from them (a `file:` link would have been handed to a
  program).
- In a live run, a plugin or script that does not answer within 2 s is no
  longer restarted (which froze the whole run for ~40 s): its input passes
  through it for the rest of the run, its strip shows an error and the log
  says why; the other strips go on.
- In a live run a plugin's or script's container is pinned to all CPUs but
  the first (setting *Plugin CPUs (live)*, `general.live_cpus`): a script
  spinning on every core made the host's timing late by up to 4 ms; pinned,
  by 0.3 ms (a time quota, `--cpus`, did not help).
- `meegxer-plugin run|check --script` show the local-code notice before a
  Python script's first run, once per version of it (`--accept-risk`
  accepts it; `add` remembers it): they started a downloaded script with
  your permissions without asking.
- Arming the keyboard says which keys it presses; a map that can type text
  (enter or tab with three or more letters or digits, so any strip before
  it could type a command and send it) asks first (`meegxer arm NODE
  --confirm` from the command line).

### Fixed

- `meegxer-plugin add --script lab_clean.m` (declaring `% Requires:
  clean_rawdata`) was refused before `octave build` could fetch the plugin,
  since `add` checks a script in the image first; the documented flow (add,
  build, check) could not work. Now `add` records such a script, not checked
  yet, and says to run `meegxer-plugin octave build` (which fetches its
  plugins), then `meegxer-plugin check --script`.
- `meegxer-plugin run|check --script X.py` with stdin from `NUL` (Windows: a
  scheduled task, `< NUL`, some IDE runners) ended in an `EOFError`
  traceback at the local-code notice; it now says to run again with
  `--accept-risk`, as without a terminal.
- A `.set` writer after a re-reference (or another spatial strip) said
  "skipped: … ICA decomposition not stored: … transforms the channels
  after it" for a recording without any ICA, which read as if the file was
  not written. It now says so only when there is a decomposition to leave
  out.
- `meegxer sterile build > build.log` (output redirected or piped, as in a
  log or CI) crashed on Windows with `UnicodeEncodeError` at pip's progress
  bar: Windows writes such output in its code page. `meegxer` and
  `meegxer-plugin` now write a character the code page lacks as `?`.
- **Octave scripts failed on recordings of a few seconds and more** ("protocol
  error: array 'data': nbytes must be a whole number >= 0, got 1075200.0"):
  Octave writes a number of 10⁶ or more as `1000000.0`, which MeegXer refuses
  where it needs a count or a sample index; any output of 1 MB or more (64
  channels at 1 kHz for 4 s), and live, any event past sample 10⁶. The Octave
  SDK now writes them as integers. Rebuild the Octave image (`meegxer-plugin
  octave build`); EEGLAB plugin images built on the Octave SDK too.
- The Spectrum view's head plot of power above the 1/f fit printed
  "RuntimeWarning: Mean of empty slice" for a flat channel (one with no
  aperiodic fit). That channel is left out of the map, as before, without
  the warning.
- **An edited custom script could keep giving its old output.** The
  offline output cache, and the check that a fitted model still fits, knew a
  strip by its name, version and settings: editing a script changed none of
  them, so the next run reused the old output (and a calibrated script its old
  model). A plugin's code (a script's SHA-256, of its folder's files too; a
  container plugin's image ID) is now part of that; MeegXer looks at the files
  again before each run (at most once a second live), and a script is compiled
  from its source each time, never from a `.pyc` Python may still trust after
  an edit made within a second. Built-in strips keep their cached outputs; a
  saved session's model of a calibrated custom script is refitted once.
- The ERP view of an epochs rail was headed by its internal id
  (`labreject1:epochs`); it now has the rail's name in the chain (*Epochs*,
  *Epochs·2*).
- `meegxer-plugin run` on a script already added (to try a change)
  stopped with "two node classes registered"; it now runs the file as it is.

## 0.5.0b2 (2026-11-05): Sterile

Sterile mode: switch it on and the processing runs in a container with no
network, no capabilities and a read-only filesystem, away from the computer
and the network, while sources, files, LSL and the GUI stay on the host.
The output is the local run's, bit for bit. With 0.5.0b1's SSVEP → keypress
demo, M11's exit criterion is met ("Sterile mode gives the same output as a
local run; an SSVEP → keypress demo"). Sterile means isolation only: which
code runs, and whether it suits patient data, stays your call.

Checked in `docs/dev/TESTING.md`: §X by the maintainer on Windows with Docker
Desktop (the image, an offline run in the container and the same output
without, live from a headset, the GUI rebuilding a missing image) and by
Claude on Linux with Docker (the real window offscreen, the CLI, the daemon
live, the container's isolation); CI runs every built-in strip in the
container and compares.

### Upgrading from 0.5.0b1

- Pipelines, sessions and settings from 0.5.0b1 load unchanged; node
  versions are unchanged. Sterile mode is off until you switch it on.
- Sterile mode needs Docker or Podman, running, and its image: `meegxer
  sterile build` (a few minutes, the network once), again after each
  upgrade (a run refuses an image built from other code and says so).
- Control API 0.2.27 (`sterile_status`, `sterile_build`, `sterile` in the
  status): stop an old daemon first (`meegxer shutdown`).
- New setting `general.sterile` (`docs/SETTINGS.md`); new dependency of
  `meegxer-plugins`: packaging.

### What's new

- **The Sterile worker (M11.1).** One process per run holds every built-in
  strip of the pipeline, reached over the plugin wire format, with a proxy
  per strip on the host: the schedulers, stages, rails, calibration and
  sessions are unchanged, the host keeps models and state (a worker that
  dies is started again), and the output is the local run's, bit for bit
  (every built-in processor checked). Sources, probes, sinks, the review
  strips and container plugins stay on the host. The plugin wire format
  writes large frames without copying them whole.
- **The Sterile image.** `meegxer sterile build` (Docker or Podman) builds
  `meegxer-sterile:VERSION` from the installed MeegXer, its dependencies at
  the installed versions; `meegxer sterile check` says whether it is up to
  date. A Sterile run refuses an image built from other code, with what to
  do. In the container (no network, read-only, no capabilities), every
  built-in strip gives the local run's output exactly; CI checks it. New
  dependency of `meegxer-plugins`: packaging.
- **Sterile mode can be switched on.** *Sterile* on the GUI's top bar (the
  `general.sterile` setting, or `MEEGXER_STERILE`), `meegxer run --sterile`,
  `meegxer daemon --sterile`, `meegxer.api.run(…, sterile=True)`: every run
  (offline, live, all-subjects BIDS runs and their workers) runs its
  built-in strips in the Sterile container. A live run's status says
  `(Sterile)`. With no image, or one built from other code, the GUI offers to
  build it and shows the build in the log; the CLI says what to run.
  Docker installed but not started is said as such ("start Docker
  Desktop"). Live, the container adds a hop per strip per block: on Windows
  with Docker Desktop, 4 ms delay and 1 late block (the maintainer's
  headset); on Linux 2–3 ms per strip (`docs/STERILE.md`).
- **Not yet in Sterile mode:** custom scripts and local plugins, which run
  as local processes, are refused with the reason; they will run inside the
  worker.

## 0.5.0b1 (2026-11-01): BCI

A brain-computer interface from end to end: classify with LDA after CSP or
any feature strip, detect SSVEP targets, and press keys from the events,
safely (armed by hand, rate-limited, Esc to stop); a live SSVEP template to
try it. With it, the inputs grew (BIDS folders picked from, epoch files, a
recording shown as soon as it is chosen) and the UX review's fixes: the
window fits a laptop screen, errors read as words, strips and settings read
without guessing. The LDA strip, the keyboard, the SSVEP template, plugin
hardening and the shortcuts were already in the 0.4.0b3 packages (tagged
after them) and are first described here. M11's SSVEP → keypress half of
its exit criterion is met; Sterile mode (M11.1) is next.

Checked in `docs/dev/TESTING.md`: §L to §V by the maintainer (on Windows, with
the EEGBCI and their own data, U6 and V5 with a headset over LSL) and by
Claude through the real window (offscreen), and §W (*Detect…*) by Claude.

### Upgrading from 0.4.0b3

- Pipelines, sessions and settings from 0.4.0b3 load unchanged; node
  versions are unchanged.
- Control API 0.2.26 (`list_bids`, `list_lsl`): the GUI and the daemon come from the
  same release; after upgrading, stop an old daemon first (`meegxer
  shutdown`).
- A live run's status now says `running` while its input opens (an LSL
  stream is looked for up to its *timeout*), then `stopped` with the reason
  in its `errors`; scripts polling `meegxer status` see that.
- The GUI's top bar: *Save session…* and *Share session…* are on the arrow
  of *Save…*; *Undo*/*Redo* are ↶ ↷; buttons that do not fit are in its ».
- No new dependencies since 0.4.0b3 (from 0.4.0b2: scikit-learn in
  `meegxer-core`, pynput in `meegxer-nodes`).

### What's new: BCI

- **LDA classifier (M11.3).** A new *Linear discriminant analysis (LDA)*
  strip (Decoding & BCI) classifies the windows of a feature strip: it reads
  the nearest one (CSP, band power, …) or the one chosen under *Reads*. It
  fits shrinkage LDA (scikit-learn, Ledoit-Wolf; Blankertz et al. 2011;
  *Shrinkage* off: plain LDA) on the windows lying wholly in its classes'
  trials (*Trial start*/*Trial end* after each cue). It gives each window's
  class probabilities (its own feature rail) and a class event (`pred_left`,
  …) on the Events rail. Offline and live (`meegxer calibrate csp1`, then
  `meegxer calibrate lda1`). *Event only from probability* and *Event label
  prefix* are MeegXer's settings and need no refit.
- An output strip (a file writer) now gets every event on the rail to its
  left, as the rail is drawn: an LDA strip's class events are written to the
  `.set` after it. A processor still sees only the events of the strips it
  reads from.
- **Keyboard sink (M11.4).** The *Keyboard (key presses)* output (Actions)
  presses a key for each event it maps, e.g. `pred_left=left,
  pred_right=right` after an LDA strip. Safety first (rule 9: only host
  sinks act):
  - it is off until armed by hand for one live run: *Arm* in its card, or
    `meegxer arm NODE`. A pipeline or a session never arms it, and a batch
    run never presses anything;
  - at most *Keys per second* (default 2); the rest are dropped and counted;
  - Esc, *Disarm* (or `meegxer arm NODE --off`) and *Stop* disarm it. While
    armed its strip is red and says so.

  It uses pynput (new dependency of `meegxer-nodes`), which needs a desktop
  session; on Linux it builds `evdev` from source. MeegXer is **not a
  medical device**: said in the README and the new About box (*?*).
- **SSVEP BCI template (M10.9, M11's demo).** *New…* → *SSVEP BCI (keys)*
  (`meegxer new ssvep_bci OUT.json`): live from an LSL amplifier, SSVEP
  detection (filter-bank CCA, targets at 8, 10, 12 and 15 Hz) with
  *Detections as events*, and the keyboard pressing an arrow key per
  detected target once armed. It has no sample dataset: try it with
  `tools/ssvep_demo.py`, a synthetic SSVEP recording played live.
- SSVEP detection: *Detections as events* (off by default) puts each
  window's best target on the Events rail (`ssvep_12`); *Event only from
  score* and the prefix are MeegXer's settings, live. Node version 0.2.0.
- Feature view: values without a unit (SSVEP scores) are no longer drawn in
  dB.
- **Classes picked from the events.** CSP's and LDA's *Classes* and the
  Epochs strip's *Around events* are picked from the input's event labels
  (a list of check boxes); Advanced mode can also type labels the input does
  not have yet (live markers). A label the input lacks is marked "(not in the
  input)".
- **True classes on a classifier's view.** Offline, the CSP and LDA views
  draw each trial (from *Trial start* to *Trial end* after its cue) as a band
  behind the lines, in its class's colour: where LDA's probability follows
  the truth is plain to see.
- **CSP's true-class bands no longer look swapped.** CSP's lines are its
  components, not its classes. Its bands took the same two colours as the
  lines, so a component whose power drops for *left* (as motor imagery
  does) looked like the *right* line. They are now neutral tints, each
  named at its top. LDA's bands keep its classes' colours, since LDA's
  lines are the classes.
- A strip that starts its own rail and adds to the Events rail (SSVEP
  detection with *Detections as events*, LDA) draws the two up-arrows side
  by side, its rail's name left of both; the Events arrow no longer runs
  over its own rail's start and name.
- The keyboard strip is drawn reading the Events rail (SSVEP's or LDA's
  detections, the events it acts on), not pulling from the signal; without
  anything writing events before it, it is marked as needing them.
- **Fixed: live recordings lost their events.** A live run's file writers
  never got the Events rail: the `.set` or EDF of a live run had no markers,
  cues or detector marks. They now get it every 2 s while the run goes (so a
  crash recovery keeps most of it), and in full before the file is closed.

### What's new: inputs

- **BIDS input: pick from the dataset.** The *BIDS recording* input asks for
  the dataset's folder first. *Subject*, *Session*, *Task* and *Run* then
  list what the folder holds, each narrowed to the recordings that match the
  others (*Every subject*, *Any task*, …). Friendly mode picks only from the
  list; Advanced mode can type any value too. An empty session, task or run
  reads the one recording that matches, so a dataset with one task needs no
  task named. *Datatype* moved to the advanced settings. Control API 0.2.25:
  `list_bids`.

- **LSL input: Detect… the streams.** *Stream name* and *Marker stream* each
  have a *Detect…* button that lists the LSL streams the daemon's computer
  can see (name, type, channels, rate, host): signal streams for the input,
  marker streams (irregular rate) for its markers. Picking one fills the
  name, so it need not be typed exactly; none found says so ("is the
  amplifier's LSL app sending?"). Control API 0.2.26: `list_lsl`.

- **A chosen recording is shown at once.** Offline, choosing the input's
  file (or a BIDS subject) reads it and shows its signal, with its events
  marked, on the input's tap, before anything is run; the log says "The
  recording, as read". *Run offline* then runs the chain as before.

- **Epoch files as the input.** The *Recording file* input opens MNE's
  `-epo.fif` and epoched EEGLAB `.set` files. The epochs are joined end to
  end as the signal, each epoch's label is an event at its time 0, and the
  input starts the epochs rail with the epochs themselves: the ERP tap,
  *Review epochs* and the epochs writers read them with no Epochs strip.
  Choosing such a file opens its ERP per label at once (offline), and its
  labels fill the class pickers.

### What's new: easier to use (the UX review)

- **The window fits a laptop screen**, also where text is drawn wider
  (Windows, or *Text size* raised). It needed about 1,400 pixels before
  (more on Windows), more than a 1366 × 768 laptop has; it now needs about
  560 (690 with text 40 % larger, 850 with it twice as large).
  - *New*, *Open*, *Save*, ↶ ↷ and *Friendly*/*Advanced* sit in a toolbar:
    what does not fit folds into its » button. *Start*, *Stop*, the run's
    state, *Log* and the settings always show.
  - The signal view's *Overlay*, *Difference*, *Spectrum*, *Channels*,
    time span and *Stacked view* fold the same way.
  - *Save session…* and *Share session…* moved to the arrow on *Save…*,
    as recent files are on *Open…*'s. *Undo* and *Redo* show as ↶ and ↷
    (their tooltips name them).
  - The run's state and details are one line, the state first (● running
    · processing load … · delay … · late blocks … · display frames
    skipped …). Where there is no room it ends in "…", its tooltip gives
    it whole, and the state itself is never cut. The signal, features and
    ERP views' legends ("Main: after Notch …") shorten the same way. None
    of them widens the window any more.
  - The name "MeegXer" left the top bar (it is the window's title).
  - The signal view keeps at least 200 pixels and takes most of any extra
    height. The settings take two thirds of the bottom row, the log one
    third.
  - The » opens a menu of what did not fit: a button is an item,
    *Friendly*/*Advanced* and the modes are checkable, *Open*'s recent
    files, *Save*'s session commands, *Channels* and the time span are
    submenus. (Qt's own » expands the bar in place, which showed nothing
    here: the maintainer's T4.)

- **Clearer errors, a clean start for each pipeline.**
  - Opening a pipeline or a template clears the last one's results, events
    and state; it no longer shows the previous recording under the new
    chain's names. If the new input names a recording, it is shown at once.
  - Choosing *Recording file* (or a BIDS input) no longer logs an error
    before a file is chosen. *Run offline* and *Start* say what the input
    still needs ("choose the recording file on the Input strip", "name the
    LSL stream …").
  - Errors read as words: "Could not read the input: input file not found:
    …", without Python's exception names.
  - The empty view says the next step ("Press Start to see the signal",
    "Press Run offline …"), and "Reading the recording…" while a chosen
    recording loads (the maintainer's R3 note).
  - A live run that ends says why: "The pipeline stopped: no LSL stream
    named 'Amp' found". It was "stopped (end of input or an error)" at
    once, while the stream was still being looked for. The daemon then
    refused every other pipeline, saying one was still running.
  - Core: the live scheduler's status says running while the input opens;
    a run whose input never opened still ends (its last display flush no
    longer asks the missing stream for its rate).

- **Readable strips and settings.**
  - A strip's name, and a value too long for its line, take up to two
    lines ("Common spatial / patterns (CSP)"), the second ending in "…" only
    if it still does not fit. The chain grows to fit its tallest strip, so
    none is cut off at the bottom.
  - Empty settings say what they mean: "every event", "every subject",
    "any", "not chosen" (a dash before).
  - The Input strip says what it still needs ("choose the recording file
    on the Input strip", in the problem colour), and once read, what it
    read: "32 ch · 250 Hz · 2:00".
  - Number fields show their up and down arrows (they were blank in both
    themes). The LIVE badge of an LSL input (always live) is readable.
  - The Epochs strip's *Baseline start* and *Baseline end* are greyed out
    unless *Baseline* is *Custom*, and say so. Choice lists are as wide as
    their longest choice (up to 360 pixels); text fields as wide as their
    value (up to 480), showing its start.

### Also

- **Plugin hardening (M11.2).** The plugin wire reader checks what a
  plugin declares before reading it: a payload over 256 MiB, a malformed
  array descriptor or model tree is a protocol error (the plugin is stopped),
  never a memory blow-up or an unexplained crash. The GUI drops a display
  frame it cannot decode instead of losing its display. Both readers are
  fuzzed in the tests (`spec/plugin-protocol.md`, limits).
- **Shortcuts (M11.6).** `meegxer-gui --create-shortcut` puts MeegXer in
  the Start menu and on the desktop (Windows), the application menu (Linux)
  or `~/Applications` (macOS); `--remove-shortcut` removes them. They start
  the MeegXer the command came from, without a console window on Windows.
- Control API 0.2.24: `arm`, and `armed`/`pressed`/`dropped` in an action
  sink's status. Live runs hand action sinks each new event as it reaches
  the rail.
- Spec 0.2.23: a processor's main input may be Features (built-in nodes;
  plugins still take Signal input).

## 0.4.0b3 (2026-10-31): Editing and review

Undo and redo for every edit, and the review track finished: a review
report in every recording's QC report, and two reviewers, blind, then
resolved, with their agreement. This completes M10 (research workflows), but
for the SSVEP BCI template, which comes with M11's BCI work. Checked in
`docs/dev/TESTING.md`: §I by the maintainer on Windows, §J and §K by Claude
through the real window (offscreen).

### Upgrading from 0.4.0b2

- Pipelines, sessions and settings from 0.4.0b2 load unchanged. The Review
  strip gains *Reviewers* (1 by default: as before); node versions are
  unchanged.
- QC reports and `qc.tsv` gain the review columns (`<strip>_reviewer`,
  `_marks`, `_verdicts`, …); a dataset's older rows keep theirs until run
  again.
- Control API 0.2.23 (the review request's `note`, and the reasons of the
  two-reviewer passes): the GUI and the daemon come from the same release;
  after upgrading, stop an old daemon first (`meegxer shutdown`).
- scikit-learn is now a declared dependency of `meegxer-core` (it came with
  MNE's dependencies before).

### What's new

- **Undo and redo** (M10.10): *↶ Undo* and *↷ Redo* in the top bar, or Ctrl+Z
  and Ctrl+Shift+Z (or Ctrl+Y). They undo any change to the chain (a strip
  added, moved or removed, *Reads*, the channels a strip processes, the
  recording's settings) and any setting. Several quick changes of one
  setting, such as a value scrolled or stepped, undo in one step. The log
  says what was undone. Running live, undoing a setting sends it to the
  pipeline without a restart; undoing a change to the chain restarts it, as
  the change did. *Open…* and *New…* start a new history (a text field keeps
  its own Ctrl+Z while it has the focus).
- **Review report** (review step 6a): each recording's QC report has a
  section for each review of it (at import, and each Review or Review epochs
  strip): who reviewed and when, how much of the recording they viewed, the
  marks per label (how many, how long), the bad channels, how they answered a
  detector's suggestions, and the epochs kept and rejected per label. The
  dataset's `qc.tsv` and `qc.html` get the same columns, so reviews compare
  across subjects (`docs/dev/REVIEW.md`).
- **Two reviewers** (review step 6b): a Review strip's *Reviewers* set to 2
  has each recording reviewed twice, blind: reviewer 1 marks it, then
  reviewer 2 (another person; the run says so if the same name comes back)
  marks it without seeing the first's marks. Then the resolve: the marks both
  made alike are kept, and every mark only one of them made is a suggestion,
  named by its reviewer, to accept, edit or reject. The resolve window shows
  their agreement (Cohen's kappa per label, 1 s windows), and the review
  report lists both reviewers and the kappa. Each reviewer's own marks are
  kept in a sidecar of their own (control API 0.2.23).

## 0.4.0b2 (2026-10-31): Interop: XDF, EEGLAB and MNE

MeegXer now reads and writes what the other EEG tools use:
- LabRecorder's XDF files;
- EEGLAB's ICA decompositions, read from a `.set` and stored in the `.set` written;
- MNE's ICA files, both ways;
- MNE objects from Python: `from meegxer.api import run`, with Raw or Epochs back.

Checked by hand in `docs/dev/TESTING.md` §F, §G and §H. Milestone status:
`docs/dev/ROADMAP.md` → *Status*.

### Upgrading from 0.4.0b1

- Pipelines, sessions and settings from 0.4.0b1 load unchanged. The File
  input gains *MNE ICA file* (`ica`, empty by default), and node versions are
  unchanged, so saved sessions keep their fitted models.
- Spec 0.2.22: a pipeline file that feeds the ICs (a `component` rail) into a
  strip that only takes electrodes (re-reference, interpolation, CSD, EOG
  regression, ICA, the MNE ICA writer) is now refused with a message. Before,
  such a run gave meaningless output.
- Control API 0.2.22: `describe_source` returns `notes` and `carries`. The GUI
  and the daemon come from the same release; after upgrading, stop an old
  daemon first (`meegxer shutdown`).

### What's new

- **Only sensible wiring of the ICs** (spec 0.2.22): strips that only make
  sense on electrodes (re-reference, interpolation, CSD, EOG regression, ICA)
  and the MNE ICA writer no longer offer *Reads → ICs*, and a pipeline file
  wiring the ICs into them is refused. A spectrum, band power or a file
  writer still reads the components.
- **Python API** (M10.7): `from meegxer.api import run`, then
  `run(pipeline, raw)` runs a pipeline (or session) over an `mne.io.Raw` in
  memory, or a recording file, and returns the cleaned signal as
  `mne.io.Raw`, with its events as annotations, the channels' types and
  positions, and a `boundary` at each cut. `output="ep1"` returns an Epochs
  strip's epochs as `mne.Epochs`; `output="ica1:ics"` returns the ICA
  components. It runs the same code as the GUI and `meegxer run`, and what a
  `.set` written at the same place would hold. See `docs/PYTHON_API.md`.
- **MNE ICA files** (M10.7): the File input's *MNE ICA file* (an
  `-ica.fif` of the recording), or `run(..., ica=ica)`, starts the ICs rail
  with MNE's own components (projectors and all), classified by ICLabel. The
  new *MNE ICA (.fif)* output writes the ICs rail's decomposition for
  `mne.preprocessing.read_ica`: the input's, or the ICA strip's with the
  components it removed marked `exclude` and ICLabel's classes in `labels_`.
- **EEGLAB decompositions** (M10.6): an EEGLAB `.set` carrying an ICA
  decomposition (`icaweights`) starts the ICs rail at the Input strip: tap it
  to see its components, with the file's ICLabel classes (or ICLabel's,
  computed by MeegXer when the file has none), map them on the head, or give
  them to a spectrum or band-power strip. An ICA strip after the input makes
  its own: the chain ends the file's rail there and goes on with the ICA's on
  the same row. The log says what the file carries as soon as it is chosen. *Save as .set* stores the decomposition with the data, as
  EEGLAB does: the file's, or the ICA strip's without the components it
  removed (as `pop_subcomp`), with the ICLabel classes, so EEGLAB and MNE
  open the cleaned file with its ICA. After a re-reference (or another strip
  that mixes the channels) it is left out, and the log says why.
- **XDF input** (M10.5): the File input opens LabRecorder `.xdf` files
  (pyxdf). It takes the first EEG stream as the recording and every marker
  stream (strings, or no rate) as its events, each marker on the sample
  nearest its timestamp, as live LSL markers are placed; a marker sent while
  no sample was recorded (in a gap, or before or after the recording) is left
  out and counted in the log. Checked against the official XDF example files
  (`docs/dev/TESTING.md` §F). Channels are read in volts from the units the
  file states; where it states none they are taken to be µV, and the log says
  so. Where samples were lost a `BAD_gap` mark spans the gap, so epochs across
  it are left out. Under Advanced: *XDF signal stream* and *XDF marker
  streams* pick other streams by name, *XDF unit if unstated* sets the
  assumed unit. The import's notes (the streams used, an assumed unit, lost
  samples) go to the log (control API 0.2.21: `describe_source` returns
  `notes`).
- **Fixes:**
  - *Reads → ICs* (on a strip after an ICA strip, or after an input carrying
    a decomposition) no longer stops the GUI with `KeyError`.
  - In *Channels*, components listed beside the head (they have no place on
    it) each keep a readable row, and a long list scrolls.
  - The save dialog completes a writer's naming convention: `clean` becomes
    `clean-ica.fif` for the MNE ICA writer and `clean-epo.fif` for the epochs
    writer.
  - An MNE ICA file chosen as the recording says where it belongs, instead of
    MNE's "No raw data".
  - `meegxer.api.run` on a template made for BIDS input leaves out its BIDS
    writer, with a warning, instead of failing at the end.

## 0.4.0b1 (2026-10-31)

The first beta of M10, research workflows: an ERP study and a resting-state
study run end to end from the GUI and the CLI. Start one from a template with
its sample data, run every subject on several workers with a QC report each,
cut epochs (live too) and write them with their ERPs, and watch the ERPs
build up live, with their SEM, on a head-plot channel picker. Milestone
status: `docs/dev/ROADMAP.md` → *Status*.

### Upgrading from 0.3.1b4

- Pipelines and settings from 0.3.1b4 load unchanged; new settings take
  their defaults (`docs/SETTINGS.md`).
- The Epochs strip is now version 0.2.0 (it runs live). A 0.3.1b4 session
  with an Epochs strip recorded 0.1.0, so `meegxer run SESSION` refuses it:
  add `--allow-version-mismatch`, or run its pipeline again. Sessions without
  an Epochs strip run unchanged.
- Upgrade the daemon and the GUI together (one `uv tool upgrade meegxer`
  does): the display protocol is now 0.4 (an ERP tap's counts) and the
  control API 0.2.20. A 0.4.0b1 GUI still reads a 0.3.1b4 daemon's frames,
  but not the other way round.
- The Epochs strip's times are typed in ms in the GUI; pipeline files and
  `meegxer set` keep seconds.

### What's new

- **Epoch times in ms:** the Epochs strip's trial start and end and its
  baseline start and end are shown and typed in ms, 50 ms a step (pipelines
  keep seconds, as MNE takes them; `meegxer set` too). Long event labels fit:
  the ERP view's *Show*, the epoch review's label and the strip's text fields
  widen to them. The head picker's *All*, *None*, *Standard 19* and *Default*
  sit two by two, each readable; the strip in the chain reads ms too.
- **Amplitude range setting:** amplitude plots (the signal view, the feature
  view's amplitudes over time, the ERP view, the epoch review's ERP) fit
  their y-axis centred on zero by default, -r to r with r the largest value,
  by themselves and on a double click; *Settings → Visualization → Amplitude
  range* switches to the data range (min to max). A line marks y = 0 either
  way. New setting: `visualization.y_range`.
- **Custom baseline:** the Epochs strip's *baseline* has a `custom` choice:
  each channel's mean over *baseline start* .. *baseline end* (seconds from
  the event, inside the epoch) is subtracted, as MNE's `baseline=(a, b)`.
  The epoch files, the ERP files and the ERP view all use it.
- **Channels on a head plot everywhere:** the feature view, the signal
  review window and the epoch review window's ERP now pick channels on the
  head plot, as the signal view and the ERP view do (the ERP's channel with
  one click). The stacked window keeps its list.
- **Epochs live** (M10.3): the Epochs strip now runs in a live pipeline too.
  An epoch is written as soon as its last sample arrives, the same epochs a
  run over the recording writes.
- **ERP view** (M10.3): clicking an epochs rail shows its ERPs, live or
  offline, in ms from the event: every condition on one channel (Cz first,
  picked on a head plot) with its number of epochs, or one condition on the
  channels you pick on the head (butterfly). *SEM* shades each mean ± its
  standard error (sample SD over √n). Live, the mean grows with each epoch;
  *Reset* starts it over, and so does any change before the tap. The core
  keeps the running mean and variance, so both are exact even when the GUI
  skips display frames. The epoch review window's ERP is in ms too.
- **Epochs and ERPs into files** (M10.2, M10.3): an *Epochs and ERPs file*
  strip writes the epochs of the nearest epochs rail as `-epo.fif` (MNE) or an
  epoched EEGLAB `.set`, and their average per label (the ERPs) as `-ave.fif`.
  A *BIDS epochs and ERPs* strip writes them into a BIDS derivatives dataset
  (`_epo.fif`, `_ave.fif`, `_epo.json`, listed in `.bidsignore`). After a
  Review epochs strip they hold the kept epochs only.
- **Templates and sample data** (M10.9): *New…* in the GUI, or `meegxer new
  TEMPLATE OUT.json`, starts an ERP study, resting-state spectra or ICA
  cleaning over a BIDS dataset. With the sample data (*Use the sample data*,
  `--sample`) it reads ERP CORE's flanker task or the EEGBCI eyes open and
  eyes closed runs (109 subjects); each subject is downloaded the first time a
  run reads it. `meegxer templates` lists both. New setting: the sample data
  folder (`storage.sample_dir`, `MEEGXER_SAMPLE_DIR`).
- **Batch at scale** (M10.8): `meegxer run … --bids DS --jobs 4` runs four
  recordings at once, each in its own process (`--jobs 0`: one per CPU); the
  GUI's all-subjects run does the same with *Settings → General → Workers*.
  Every recording gets a QC report (MNE's HTML report: the chain, how much was
  kept, bad channels, the ICA components removed, the power spectra before and
  after, the epochs and ERPs), and the derivatives get `qc.tsv` and `qc.html`,
  one row per recording (`--no-report` leaves them out). Epoch files now keep
  the channels' positions.
- **Display fixes:** long strip names end in "…" instead of being cut
  mid-letter; a setting whose name and value do not both fit on a strip shows
  the value on its own line (no more "Fre… …, gamma:30…"); a file setting
  shows the file's name; volt-based features are drawn in µV, µV² and µV²/Hz
  (a power spectrum in dB re 1 µV²/Hz), as in the signal and spectrum views,
  instead of "V² (x1e-12)"; the Recording window names the recording, not the
  input's node.
- **Stop an offline run:** *■ Stop* now works offline too. The run ends
  after the strip it is on (a long ICA finishes first; the status shows
  "stopping…"), worker processes are stopped, and no other recording starts;
  what finished is kept, and the recording being run is done again next time.
  An all-subjects run shows a progress bar, recording *i* of *n*. Control API
  0.2.19: `stop_offline`.
- **Unsaved changes and shortcuts:** *New…* and *Open…* ask before they
  replace a pipeline with unsaved changes (Save, Discard or Cancel). Ctrl+N,
  Ctrl+O and Ctrl+S for New, Open and Save; Space starts or stops (a focused
  button or list keeps Space for itself). The arrow on *Open…* lists the
  recent pipelines and sessions.
- **QC summary and log:** after an all-subjects run, *QC summary* opens its
  `qc.html`. *Log* shows or hides the log (the inspector then takes its
  width); hidden, it counts the lines written meanwhile, and the choice is
  remembered.
- **Sample data metadata:** the sample datasets' `dataset_description.json`
  names their licence (EEGBCI: ODC-By-1.0; ERP CORE: CC-BY-SA-4.0) and their
  source (`SourceDatasets`, with its DOI), and each recording's sidecar has a
  `TaskDescription`, as the BIDS validator recommends.
- **Strip width setting:** Settings → Appearance → *Strip width*: fixed (the
  default, 100 % of 158 px, or any width from 50 to 300 %) or *Follow text
  size*, where a strip grows with the text size and with a wider font
  (Windows draws the same size wider), so short names are not shortened.
- **Pick channels on a head plot:** the signal view's *Channels* shows each
  electrode at its place on the scalp (filled: shown, hollow: hidden); a click
  toggles one, channels without a place are check boxes beside it, and *All*,
  *None*, *Standard 19* and *Default* set them at once. A recording with more
  than 19 EEG channels opens on the standard 19 of the 10-20 system, a smaller
  one on every EEG channel (Settings → Visualization → *Channels shown first*,
  `visualization.channels`). The stacked window keeps its list.
- **Fix:** a strip reading a rail (e.g. a writer after an Epochs strip) lost
  that choice when the GUI saved the pipeline.

## 0.3.1b4 (2026-10-30)

The review track (`docs/dev/REVIEW.md`, Design v2 steps 1 to 5): a person can
review a recording at import or at any point of a pipeline, with a clinical
display, take or refuse a detector's suggestions one by one, and review
epochs with their ERP. Every review is saved per recording, with who reviewed
and on what input, and its result travels as events to the strips after it
and into the output files. Milestone status: `docs/dev/ROADMAP.md` → *Status*.

### Upgrading from 0.3.1b3

- **A Review strip no longer cuts.** Add a *Reject segments* strip after it to
  keep cutting the `BAD…` spans.
- **A Review strip's `points` take their labels over:** strips after it see the
  reviewer's verdicts instead of the events named. With *Decision* *Free* (the
  default) every point opens as a mark, so one left alone is kept as before.
- **The amplitude envelope is computed differently** (below): live it is
  delayed by `lookahead` and starts from 2 Hz (`low`); offline it is the
  whole-recording analytic signal. Results differ slightly from 0.3.1b3.
- Control API 0.2.8 → 0.2.17 (`spec/control-api.md`): upgrade the GUI and
  the daemon together (the `meegxer` bundle does).

### What changed

- **The amplitude envelope uses published methods only.** It used a scheme of
  its own (the Hilbert transform over overlapping pieces, an approximation).
  Now:
  - **live:** a Parks-McClellan FIR Hilbert transformer (McClellan, Parks &
    Rabiner 1973; `scipy.signal.remez`), exact block by block, delayed by
    `lookahead` (half its length) and passing `low` (default 2 Hz) to Nyquist
    minus `low`;
  - **offline** (`method` auto): the analytic signal of the whole recording
    (`scipy.signal.hilbert`, Marple 1999), equal to MATLAB's and Octave's
    `hilbert` (to 1e-6), with no delay. `method` fir uses the FIR transformer
    offline too.
  - Envelopes differ slightly from before (strip version 0.2.0, so cached
    outputs are not reused).
- **Detectors say which settings are MeegXer's:** the flat span length, the
  blink span and the 10 s minimum for blinks are MeegXer settings on top of
  MNE's methods, now said so in each strip's help.

- **Fixed: the chain shows the strips that write events.** The Events rail
  above the chain was drawn only when the recording had events, and only from
  the input: a Review strip, a detector or Reject segments never showed on
  it. Now the Events rail starts at the first strip that writes events when
  the recording has none, and every later one adds to it (○), as the events
  themselves always did. A strip that reads events (CSP) after a review or a
  detector no longer shows "needs Events".

- **Rejected epochs reach the output files:** each epoch rejected in a
  *Review epochs* strip is now also a `rejected_epoch` event over its window,
  so `.set`, EDF and BIDS outputs record it. It is not cut out unless a Reject
  segments strip names `rejected_epoch`.

- **Suggestions in the Review strip:** name a detector's labels in its
  *Suggestions to review* (`points`) and each one gets a verdict, yes, no or
  edited, kept with the strip that proposed it in the marks file (rejected
  ones too, so a detector's misses can be counted). Later strips see only the
  verdicts: a rejected `BAD_peak` is no longer cut. *Decision* *Verify* is a
  yes/no queue (keys Y, N, E) that must be finished before saving; *Free*
  opens each suggestion as a mark to keep, change or delete. A detector's
  proposed bad channels (`bad_channel`) are answered the same way. Control
  API 0.2.17.

- **Fixed: recovering a long recording.** Recovering an unfinished recording
  wrote the whole file inside one control call, and the GUI gives up on a
  reply after 3 s: a recording of an hour or more (40 s to write at 64
  channels) was reported as failed while it was still being written, and the
  daemon did not answer anything else meanwhile. The daemon now writes it in
  the background, and the GUI says when it is done (control API 0.2.16:
  `recover_recording` returns at once, `recoveries` reports).

- **Detectors:** three new strips under *Event detection* mark artifacts on
  the Events rail, each wrapping a published MNE method: *Detect amplitude &
  flat* (`BAD_peak`, `BAD_flat`, and channels proposed as bad), *Detect
  muscle* (`BAD_muscle`) and *Detect blinks* (`blink` spans around each
  blink's peak, from the EOG). A Reject segments strip after them cuts the
  `BAD_…` spans. Offline only.

- **Epoch review:** a new *Review epochs* strip after an Epochs strip pauses
  the offline run so a person can accept, reject or relabel each epoch (a
  page of epochs side by side, keys A/R/L and 1 to 9), with the ERP of the
  kept epochs of each label below. Later strips read the reviewed epochs; the
  verdicts are saved per recording (`epoch_status` in a BIDS events file) and
  asked for again when anything upstream changes. Control API 0.2.15.

- **Review at import:** *Review…* in the Recording window reviews the raw
  recording itself, before any pipeline: edit its events, mark spans and bad
  channels, and crop its start and end. The review is saved with the
  recording (`<file>_desc-import_events.tsv`, or in its BIDS derivatives),
  never in the raw file, and every pipeline reading the recording uses it
  (the input's *Use the review made at import* setting turns it off).

- **Review points:** the Review strip's new `points` setting names event
  labels to step through (e.g. a detector's candidates). The review window
  goes from point to point (◀/▶, ←/→), selects each to label and retime, keeps
  each answer linked to its point (`review_point` in the marks file), and can
  move on after each answer. A counter shows how many are answered.
- **The review display is never locked:** the Review strip's display
  settings are starting values, each *Reviewer's choice* by default (no more
  -1/0 codes), and the reviewer can change them.

- **Fixed: events reach the output files and the views.** A review's marks
  (and any strip's events) were put on the Events rail but never written:
  `.set` and EDF files only got cut boundaries, and the BIDS writer only the
  input file's own events. Now every file writer saves the events on the
  rail where it sits (the input's and its upstream strips'), on the
  processed recording's time (events inside a cut are left out). The offline
  views mark the run's events once it pauses for a review or ends
  (`offline_events`, control API 0.2.13).

- **Review window display** (Design v2, step 2 in `docs/dev/REVIEW.md`):
  - A montage: as recorded, monopolar against the **average** reference (the
    default), longitudinal ("double banana") or transverse bipolar, or a
    Laplacian (Hjorth, by electrode position). Display filters: high-pass,
    low-pass and notch. The core computes each page through them from the
    raw samples (control API 0.2.12); nothing in the pipeline changes.
  - Clinical scale by default: sensitivity in µV/mm and speed in mm/s on the
    screen's real size (7 µV/mm, 30 mm/s), or channel spacing in µV and
    seconds per page. Defaults are on the new **Review** page in Settings.
  - **Display presets** in the Review strip (Advanced): montage, filters,
    sensitivity and page length that the researcher fixes for the reviewer.
  - **Bad channels:** marked in the window, drawn grey and dashed, left out
    of the average and the Laplacian, saved with the review, and the stream's
    bad channels after the strip (so interpolation and re-reference strips
    act on them).
  - Keys 1 to 9 mark the band with the first nine labels; **Undo** (Ctrl+Z).
- **Marking in the review window:** drag on the traces from the start to the
  end of a span (a click picks an instant); drag the tabs on its edges to
  adjust it, past the page if need be (a tab at the border shows where it
  ends). Click a mark to move its edges, relabel it or delete it.
- **Channel names are clickable pills:** a click marks a channel bad or good
  again; a right-click opens its menu.

- **Reject segments** strip (Artifacts, offline): cuts out spans whose label
  starts with one of its `reject` words (default `BAD`), with a `boundary`
  event at each cut and a fresh start for every strip after it. It reads the
  Events rail, so it cuts the recording's own `BAD…` events, a review's marks
  and a detector's alike.
  - **The Review strip now produces events only** (Design v2 in
    `docs/dev/REVIEW.md`); its `reject` setting names the labels the window's
    *Reject* key gives. **A pipeline from 0.3.1b3 with a Review strip no longer
    cuts:** add a Reject segments strip after it to keep cutting.
  - A GUI offline run with a Review strip asks the reviewer's name once, when
    it starts. The name is saved with each review (sidecar JSON) and in the
    session (`nodes.<id>.review`, with when and on what input); a shared
    session leaves it out (control API 0.2.11).
  - Sharing a session now also clears a Review strip's `file` (it could name
    the subject).

- **Epochs** strip (Epochs, offline): cuts the signal around events onto an
  `epochs` side rail and passes the signal on unchanged.
  - Choose which events to cut around and the span (`tmin`/`tmax`, default
    -0.2 to 0.8 s).
  - The baseline before the event is subtracted by default.
  - Epochs overlapping a `BAD…` mark, crossing a cut, or running off either
    end of the recording are left out.
  - Each epoch is a Features window `(epoch, channel, time)` labelled with its
    event, so it can be tapped and read by later strips (`docs/RAILS.md`).
  - A Features rail output now gets a Features tap in the GUI.

- **Stacked review window:** the review window is now the stacked view of the
  recording, with the review tools below it:
  - A coverage bar shows the parts already looked at in green, rejected spans
    in red and annotations in purple; click it to go there. *Next unreviewed*
    (N) jumps to the first part not yet shown.
  - *Annotate* (A) and *Reject* (R) mark the span under the band. Marks are
    shaded on the traces with their label, and listed below (double-click to
    show one, Delete to remove it). ←/→ page through the recording.
  - Saving asks first if part of the recording was never shown. The spans
    looked at are kept with the marks and shown again next time (control API
    0.2.9).

### Known limitations

- **One reviewer per review:** a second reviewer, comparing and resolving
  two reviews, and a review report come next (`docs/dev/REVIEW.md` step 6).
- **Epochs stay in the run:** epoch files (`-epo.fif`, an epoched `.set`) are
  not written yet, and the ERP view is the epoch review window's only (no
  live running average).
- A strip that reads rails cannot fit on a stream cut by a Reject segments
  strip (it says so), and strips after a cut are not cached.
- A Features tap after a Resample strip counts its windows in the resampled
  samples; the views do not map it yet.
- The limitations of 0.3.1b2 below still hold.

## 0.3.1b3 (2026-10-20)

- **Rejected spans are cut out** (Review strip, `reject` parameter, default
  `BAD`). The samples after a cut keep their index and a `boundary` event marks
  the cut. Every strip after it restarts per piece, so filters don't leak
  across a cut, and fitted strips learn from the kept samples only. `.set`,
  EDF and BIDS outputs save the joined pieces with boundary events; BIDS
  `events.tsv` onsets follow the processed recording's time
  (`docs/dev/REVIEW.md`).
- **Review strip** (Event detection): mark a recording by hand: bad segments
  (`BAD_muscle`, …), states, any label over a span. The marks go on the Events
  rail for the strips after it, and are saved next to each recording (in its
  BIDS derivatives for a BIDS input) as a BIDS events file, with what they
  were made on.
  - An offline run in the GUI pauses at the strip: the views show everything
    before it, and a review window marks spans dragged on the signal view. In
    an all-subjects run, it pauses at each recording not yet reviewed.
  - If something upstream changes later, the next run asks you to confirm the
    marks again.
  - The CLI stops an unreviewed recording at the strip, says so, and exits with
    code 2 (`docs/dev/REVIEW.md`).
  - Control API 0.2.8: `submit_review`, `cancel_review`, offline `state`
    `review`.

- **Resample** strip (Filters): change the sampling rate by an exact ratio
  of the rates (e.g. 1000 → 250 Hz, 500 → 256 Hz) with a linear-phase
  polyphase FIR, the same samples as `scipy.signal.resample_poly`, live and
  offline alike, with no delay. Events keep their time: a strip after the
  Resample strip sees them counted at its rate, and the views line up taps at
  different rates. Ratios needing factors above 1000 are refused with a
  message. Known limitation: a Features tap after a rate change, or a Signal
  rail read across one, is not mapped yet (the second stops with a message).
- Offline taps after upsampling now hold the whole recording (they were sized
  by the input's sample count).

- **Pick channels** strip (Reference & channels): keep channels by type (EEG
  only by default; EOG, ECG, … on request) and/or by name, and optionally drop
  the ones marked bad. A listed name the stream lacks, or whose type is off,
  stops with a message instead of being dropped silently.

- **Browse buttons:** file and folder settings (the input file, a BIDS
  dataset, an output file or folder) have a *Browse…* button next to the text
  box that opens the right dialog: a file to open, a folder, or where to save
  (the extension is added when you leave it out). Plugins get it by marking a
  string parameter as a path (spec 0.2.20).
- **Every subject of a BIDS dataset from the GUI:** leave *Subject* empty on
  the BIDS input (it reads *All subjects*) and *Run* processes every matching
  recording one after another, as `meegxer run … --bids` does: each into the
  dataset's `derivatives/meegxer`, finished ones skipped, a failure not stopping
  the rest. The bar shows `3/9 sub-03_task-rest`, the views follow the recording
  being run, and at the end show the last subject; the log sums up what was
  done, skipped or failed. The Recording window shows the first subject.
- In a dataset run (GUI or `--bids`), a .set, EDF or feature-table writer with
  one fixed file name is left out with a note (each recording would overwrite
  the last); the BIDS writer saves every recording.

### Known limitations

- **The review window is a first version:** it marks spans on the main
  signal view. The stacked review window (annotate and reject tools,
  reviewed vs not-yet-reviewed colouring) and epoch review come next.
- A strip that reads rails cannot fit on a stream a review cut (it says so),
  and strips after a cut are not cached.
- A Features tap after a Resample strip counts its windows in the resampled
  samples; the views do not map it yet.
- The limitations of 0.3.1b2 below still hold.

## 0.3.1b2 (2026-10-19)

- **Project hygiene:** a security policy (`SECURITY.md`: report problems
  privately through GitHub; only the latest release gets fixes), a contributing
  guide (`CONTRIBUTING.md`), a code of conduct (Contributor Covenant 2.1), and
  issue and pull request templates.
- **A layout change no longer ends a live run at the LSL outputs.** When a
  strip's channels or feature values change mid-stream (a channel dropped, a
  band added), the LSL output and the LSL feature output close their stream and
  open it again with the new channel list, under the same name; `meegxer status`
  says so. Programs reading the stream see it end and must look it up again.
  Before, the whole run stopped.
- **Live recordings survive a crash.** The .set and EDF writers no longer keep
  the recording in memory until the end: each block goes to a spool next to the
  file (`rec.set.part`, with `rec.set.part.json`) and is flushed at once. The
  file is written from it when the run ends, the same file as before. If
  MeegXer crashes first, `meegxer recover rec.set` writes the file from the
  spool, losing at most the block being written (after a power cut, the last
  seconds the system had not yet saved); the next run of the same pipeline also
  does it on its own, to `rec_recovered.set`, before it starts recording. When
  the GUI starts, it offers to recover any recording a crash left unfinished,
  even from a pipeline you never saved: *Recover* (a file already there is
  kept; the recording goes next to it as `…_recovered`), *Delete it* or *Ask me
  later* (control API 0.2.6). Feature tables (TSV) are written row by row, so
  they are readable as they grow. Memory use no longer grows with the length of
  a recording.
- A file writer whose input changes channels (or feature values) mid-run keeps
  what it received before the change and says so (`meegxer status`, or the
  end of `meegxer run`), instead of ending the run or writing nothing.
- Checked on real data (OpenNeuro ds004504, `docs/dev/TESTING.md` B4 and B6): the
  cleaned derivative loads in EEGLAB and MNE-BIDS with every channel, drift and
  mains line removed; ICA removed the three eye components and with them the
  blinks.

### Known limitations

- **Sterile mode is not there yet.** Built-in strips and custom scripts run on
  your computer with your permissions; only plugin images run in a container.
- **ICA needs positions for every channel it processes.** A recording that
  stores EOG channels as EEG must mark them EOG (Recording window) or give them
  positions before ICA will start.
- A file writer stops at a change of channels mid-run (it keeps what came
  before); it does not start a second file.
- EEGLAB notes "upper time limit (xmax) adjusted" when it opens a .set that
  MeegXer wrote: eeglabio stores the end time one sample late. EEGLAB corrects
  it as it loads; the data are not affected.
- Acceptance test 3 (latency) is measured and reported (`meegxer status`,
  `tools/stability_test.py`) but its target is still to be agreed.

## 0.3.1b1 (2026-10-18)

- BIDS derivatives inherit the raw dataset's credits: `Authors`, `License`,
  funding and acknowledgements, its name, links and DOI (as the source's).
  The validator's TOO_FEW_AUTHORS warning goes away when the raw dataset lists
  its authors.
- CI also type-checks as on Windows (`mypy --platform win32`).
- **The engine only talks to you.** The daemon writes an access token to a file
  in your config folder that only you can read; the GUI, CLI and scripts present
  it on the control and display channels, so other users and programs on the
  computer cannot drive or watch it (control API 0.2.4). Set `MEEGXER_TOKEN` to
  connect from elsewhere. The token is not encrypted: bind the engine to another
  network interface only on a trusted network. After upgrading, end any daemon
  an older version started: the new GUI and CLI cannot reach it.
- **Share-safe sessions:** `meegxer session share IN OUT` (or *Share session…*
  in the GUI) writes a copy that names no file or folder (`<input>.set`); models
  and hashes stay, and the name and description you wrote are shown first, with
  the offer to remove them. Rerun it with `-i RECORDING -o RESULT`. New guide:
  `docs/DEIDENTIFICATION.md`.
- **Opening a pipeline or session runs no code:** a test now proves that a
  pipeline or session naming a custom script or local plugin you have not added
  (with the notice accepted) starts nothing, from the CLI, the daemon or a session.
- **The 1/f fit skips filtered frequencies.** Filter strips now record what
  they did on the stream (high-pass, low-pass, band-stop, notches; spec 0.2.19),
  and *Remove 1/f* in the spectrum view and head plot leaves those bands out of
  the fit: below 1.5x a high-pass cutoff, above 0.9x a low-pass cutoff and within
  2 Hz of a notch. The specparam strip can do the same: *Fit unfiltered
  frequencies only* (off by default) trims its range and bridges notches.
  The offline cache recomputes outputs it kept from earlier versions once (they
  do not record their filters).
- **Connectivity map:** a connectivity strip's feature view adds a head map
  with a line from the chosen channel (in *Show*, or click an electrode) to
  every other, coloured and thickened by its value.
- **IC head plot:** the ICs' spectrum view now has a head plot: the band power
  of the components selected in the channel menu, mixed back on the electrodes
  (one component: its own scalp power; all of them: the sensors'). Control API
  0.2.5 adds `get_model`.
- **Feature view hover:** near a line, the feature view draws it bold, marks
  its nearest point and names the line, where the point is and its value with
  the unit.
- **The head plot maps every EEG channel,** whichever curves the channel menu
  shows (hiding curves no longer leaves holes in the map); EOG, EMG and other
  non-EEG channels stay off it.
- **An existing output no longer stops the run.** A file writer whose file
  already exists (without `overwrite`) keeps it and skips its save, with a
  note (`skipped: …` in the CLI, *Not saved* in the GUI log); every other node
  and writer still runs to the end.
- **Feature units:** feature strips state the unit of their values (PSD
  `V^2/Hz`, band power `V^2`, relative power and connectivity dimensionless,
  specparam per measure). The feature view labels its value axis with it, *Show*
  names the unit of each measure, and feature tables write it into their JSON
  sidecar (`Units`), in BIDS derivatives too. Custom scripts and plugins may
  state theirs (`UNITS` in a script; spec 0.2.19, display protocol 0.3).
- **Supply chain:** every PyPI file carries a PEP 740 attestation (built by this
  repository's release workflow); each release has a CycloneDX SBOM; CI audits
  the locked dependencies for known vulnerabilities and runs CodeQL, also weekly.

## 0.3.0b1: first beta (2026-10-17)

The first beta: every feature planned for v1 (`docs/DESIGN.md` §5) is in. It
carries the code of 0.2.1a8; what changes is the promise. From here to 1.0.0 the
pipeline, session and plugin formats change only in compatible ways, and the
work is fixing what the beta turns up. The manual release checks passed
(`docs/dev/TESTING.md`: acceptance test 5 on Windows with Docker, and the check on
real BIDS data, ds004504); the EEGLAB read-back is still to be done, and
anything it finds goes into 0.3.1b1.

### What MeegXer does at this release

- **One chain, live or offline.** The same strips run on an LSL stream, a
  recording played back, or offline over whole recordings and BIDS datasets
  (rule 4: one node implementation, two schedulers).
- **Inputs:** LSL (signal plus an optional marker stream), recordings (EEGLAB
  `.set`, EDF/BDF, BrainVision, FIF), BIDS, and a synthetic EEG generator with
  ground-truth artefact events. The Recording window fixes channel names,
  types, bad channels, positions and events without touching the file.
- **Built-in strips:** IIR and FIR filters (zero-phase offline), notch,
  re-referencing, bad-channel interpolation, CSD, EOG regression, ICA + ICLabel;
  features: PSD and band power (Welch or multitaper), specparam, Morlet wavelet
  power, Hilbert envelope, connectivity, complexity, SSVEP detection (CCA,
  filter-bank CCA) and CSP. Every strip lists the methods to cite (*Credits*).
- **Rails:** the chain view draws what travels beside the signal. The Events
  rail starts at the input (the recording's events or LSL markers) and feeds
  labelled calibration (CSP). ICA writes the ICs rail, which later strips can
  read. Each feature strip starts its own rail.
- **Views:** probe taps anywhere on the chain (overlay, difference, spectrum
  with a head plot); click a rail's name for its view: a feature strip's
  spectrum or values over time, or the ICA components coloured by ICLabel
  class ("IC03 · eye 0.97"). Live and offline; offline views scroll through
  the whole recording.
- **Your own code:** a custom MNE-Python script becomes a strip (offline
  `process`, live `transform`/`fit`, windowed `features`) after you accept the
  local-code notice. Plugin images run in containers (Docker or Podman).
- **Reproducible output:** a session file keeps the pipeline, node versions and
  fitted models (ICA), and a rerun gives a byte-identical file. BIDS
  derivatives come with provenance, one recording or a whole dataset from the
  CLI.
- **Settings:** preferences and a remembered view (`docs/SETTINGS.md`), never
  written into pipelines or sessions.

### Upgrading from 0.2.0 or earlier

- `meegxer-sterile` is now `meegxer-nodes` and `meegxer-runtime` is now
  `meegxer-plugins` (since 0.2.1a1). Old node names (`meegxer.sterile.*`) still
  load, so old pipelines and sessions open unchanged. A `uv tool install`
  reinstall drops the old packages; with pip,
  `pip uninstall meegxer-sterile meegxer-runtime`.
- "Sterile" now names a planned isolation mode, not a package: every install
  ships every package.
- Pipelines and sessions from 0.2.0 load as they are. A session's models are
  reused only while their fingerprints match the input; otherwise the strip
  asks for a refit (rule 7).

### Known limitations

- **Sterile mode is not there yet.** Built-in strips and custom scripts run on
  your computer with your permissions; only plugin images run in a container.
- **Feature values have no units yet.** The feature view shows plain values
  (e.g. band power as "value (×1e-12)" in V²).
- **ICA needs positions for every channel it processes.** A recording that
  stores EOG channels as EEG must mark them EOG (Recording window) or give them
  positions before ICA will start.
- The head plot cannot map components (they have no positions), so the ICs'
  spectrum view shows no head plot.
- A strip whose channel layout changes mid-stream stops the LSL feature outlet.
- Acceptance test 3 (latency) is measured and reported (`meegxer status`,
  `tools/stability_test.py`) but its target is still to be agreed.

## Alpha releases

### 0.2.1a8 (2026-10-17)

- **Feature views:** click a rail's name to show it in place of the signal:
  a feature strip's spectrum per channel or its values over time (*Show*
  picks further dimensions, e.g. the band), live and offline. The ICs rail
  shows the components coloured by ICLabel class. Display protocol 0.2 sends
  feature windows; the `offline_features` control call serves an offline run's.
- Chain view: the signal line is grey again, arrows hop over it, and rails are
  fainter past their last reader.
- Fixed: a small window no longer flashes up on Windows when a run starts or a
  parameter is edited.

### 0.2.1a7 (2026-10-17)

- **Rails:** one chain on the signal line, with parallel rails above it for
  events, ICs and features; feature and output strips hang below the signal.
- **Events rail in the core:** the input's events, and LSL markers placed on
  the signal's sample index at the inlet (`marker_stream`, `marker_type`,
  `marker_wait`); live labelled calibration waits for late markers.
- **Rail ports** (spec 0.2.17): extra inputs read rails, extra outputs write
  them, in both schedulers, the plugin protocol and the Python SDK.
- **ICs rail:** ICA writes the component activations with ICLabel's class and
  probability; a strip can take a rail output as its input (`"ica1:ics"`).

### 0.2.1a6 (2026-10-17)

- Preprocessing built-ins: FIR filters, bad-channel interpolation, CSD, EOG
  regression; the add-strip menu is grouped by category (spec 0.2.15).
- Feature built-ins: multitaper PSD and band power, specparam, Morlet wavelet
  power, SSVEP CCA and filter-bank CCA.
- Labelled calibration (spec 0.2.16) and a CSP strip.
- Live time axis setting: seconds before now, or since the start.
- Labels use proper terms and case throughout.

### 0.2.1a5 (2026-10-17)

- Spectrum head plot: band power across the scalp as a topomap, with four
  colour schemes and a held scale.
- Settings: preferences (`settings.json`), the remembered view (`state.json`)
  and a settings dialog.

### 0.2.1a4 (2026-10-17)

- Feature-extraction custom scripts: `features(data, ...)` per window (spec
  0.2.14).
- GUI: the inspector keeps its place, number fields step sensibly, the live
  window is fixed.

### 0.2.1a3 (2026-10-16)

- Live custom scripts: `transform(data, state, ...)` with an optional
  `fit(raw, ...)`.
- Every node lists its references (spec 0.2.12); custom strips are grouped by
  type.

### 0.2.1a2 (2026-10-16)

- Local plugins with consent, and custom scripts as offline strips
  (`process(raw, ...)`).

### 0.2.1a1 (2026-10-16)

- Packages renamed: `meegxer-sterile` → `meegxer-nodes`, `meegxer-runtime` →
  `meegxer-plugins`; "sterile" now names an isolation mode. No change in
  behaviour.
