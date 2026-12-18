# MeegXer

MeegXer (pronounced "Meek-Ser") — a user-friendly mixer for EEG processing.
Voicemeeter/VST-style live and offline EEG pipelines, with built-in processing
nodes and plugins (Octave/EEGLAB or MNE-Python). Sterile mode isolates processing
in a container, away from the machine and the network.

Status: pre-MVP. Full design and rationale: `docs/DESIGN.md` — read it before
making architectural changes. Milestones and sequencing: `docs/dev/WORKPLAN.md`.

## Architecture rules (do not break these)

1. **Headless core.** `meegxer-core` runs as a separate daemon process and owns all
   timing, routing, and outputs. It must never import Qt or any GUI code.
2. **The core never waits for the GUI.** Display frames are decimated in the core
   and sent over a lossy channel; if the GUI lags, frames drop, processing continues.
3. **Separate channels:** control = JSON-RPC (request/reply); display = binary frames
   (ZeroMQ, or shared memory on the same machine).
4. **One node implementation, two schedulers.** Real-time (block-wise) and batch
   (whole recordings, many subjects) run the same node code. No separate offline path.
5. **Graph internally, linear UI for now.** The pipeline is a DAG; the v1 UI shows a
   single chain with probe taps. A node editor comes later on the same model.
6. **Typed ports:** Signal (time series), Features (windowed), Events (markers/commands).
   **Node roles:** Source, Processor, Probe, Sink. A node's first input and output
   are its main ports (the chain); a processor's further ports each name a rail it
   reads or writes, and a source's further outputs each name a rail its input
   carries (an EEGLAB file's ICs; `docs/RAILS.md`). Signal ports may name their
   space (sensor, component, source).
7. **Fit/transform contract** for every processor: `fit(calibration, params) -> model`,
   `transform(block, model, state, params) -> block, state, events` (events may be
   empty; full manifest in `docs/DESIGN.md` §3.3). A node that learns from labelled
   trials (manifest `fit_events`) also gets the calibration's events with it. A node
   with rail ports gets `rails` (by port, over the same samples as the block) in fit
   and transform and returns what it writes in `rails`; a reader waits until every
   rail it reads covers the block. Upstream changes (changed events, or a change
   upstream of any rail it reads) mark downstream models "needs refit"; never
   silently reuse a stale model.
8. **Align by sample index, match channels by label.** Every block carries a sample
   index, counted on the source's clock from its first sample, and an LSL timestamp.
   A node that changes the rate maps indices by the exact ratio of the rates, so
   index / rate is the same time on both sides. Markers from a separate stream are
   placed on the signal's sample index once, at the inlet, from their LSL timestamp;
   downstream, events align by index only. Probes overlay by index, never by
   arrival time; the GUI shows time (live: seconds before now, or since the start).
9. **Plugins are untrusted code; only host Sinks act.** A plugin runs in its own
   process and speaks the stdin/stdout framed binary protocol. It emits Events only;
   trusted host-side Sinks perform actions (keyboard, gamepad, serial). Other packages
   reach plugins only through the node-provider entry point. Outside Sterile mode a
   plugin may run as a local process with the user's permissions (network, files), so
   adding one asks the user to acknowledge that risk (patient data: HIPAA, GDPR, IRB).
   In a container it runs with `--network none` and read-only mounts. (Local plugins
   and custom scripts need the accepted notice: `meegxer-plugin add --local/--script`
   or *Add a custom script…* in the GUI; `docs/CUSTOM_SCRIPTS.md`.)
10. **Sterile = isolation, a runtime mode.** Sterile mode runs all processing (built-in
    nodes and plugins) in a container with no network and read-only mounts; the host
    keeps only trusted I/O (sources, LSL, file writers, device sinks, the GUI). It
    means isolation only: which code is trusted (auditing) is the user's
    responsibility. Every install ships every package; "sterile" never names a
    package or a build. (Needs Docker or Podman and `meegxer sterile build`;
    built-in strips run in one worker, each custom script in a container of
    the same image, `docs/STERILE.md`.)
11. **The plugin spec is language-neutral** (JSON Schema + protocol doc), versioned with
    semver. Python/Octave SDKs implement the spec; they do not define it.

## Packages

| Package | Contents |
|---|---|
| `meegxer-core` | engine, graph, schedulers, plugin spec, I/O, control API (no GUI); the Python API `meegxer.api` |
| `meegxer-nodes` | built-in nodes: filters, re-ref, ICA/ICLabel, features, action sinks |
| `meegxer-plugins` | plugin runtime (container runner) + Python/Octave SDKs, EEGLAB ASR plugin |
| `meegxer-gui` | PySide6 + pyqtgraph client |
| `meegxer-cli` | headless runs, batch jobs, Pi deployment |
| `meegxer` | bundle: installs every package (core + nodes + plugins + gui + cli); no code of its own |

Renamed in 0.2.1: `meegxer-sterile` → `meegxer-nodes`, `meegxer-runtime` →
`meegxer-plugins`. Node names `meegxer.sterile.*` still load as `meegxer.nodes.*`
(`meegxer.core.registry.canonical_name`).

Canonical code name is lowercase `meegxer` everywhere (imports, repo, image prefixes).

## Stack

- Python first for everything; floor is Python 3.13 (develop on 3.14;
  CI tests 3.13 + 3.14; revisit the floor when SPEC 0 drops 3.13, ~Oct 2027).
  Monorepo managed as a uv workspace. Only the core is a candidate for a later Rust rewrite,
  behind the same protocol.
- Core: numpy, scipy, jsonschema, pylsl, pyxdf, pyzmq (JSON-RPC control and display both over
  ZeroMQ); file I/O through MNE (mne-bids, eeglabio, edfio). Signals are in volts. Built-ins: MNE, SciPy, python-picard, mne-icalabel,
  mne-connectivity, antropy (ASR is the EEGLAB plugin). GUI: PySide6, pyqtgraph. CLI: Typer or Click.
- I/O: BIDS (mne-bids), EDF/BDF, EEGLAB .set, XDF (pyxdf) in; .set (eeglabio), EDF, BIDS-derivatives out.
- Performance escalation order: vectorize (preallocated ring buffers, no per-sample
  loops) → Numba → PyO3 Rust extension → full Rust core. Measure before escalating.

## Benchmarks

- Online: 16 ch / 500 Hz. Offline/batch: 64 ch / 1 kHz.
- The streaming stability acceptance test (`docs/DESIGN.md` §6.2) intentionally runs at
  the batch size (64 ch / 1 kHz) as headroom over the online target.

## Commands

- `uv sync --all-packages`, then `uv run pytest`, `uv run ruff check .`,
  `uv run ruff format --check .`, `uv run mypy` (CI also runs
  `uv run mypy --platform win32`), `uv run lint-imports`.
- `python tools/smoke_deps.py --python 3.14`: planned third-party deps install/import.
- `uv run meegxer nodes`; `uv run meegxer run pipeline.json -i rec.set -o out.set`.
- Python API (`docs/PYTHON_API.md`): `from meegxer.api import run`;
  `run(pipeline, raw)` -> `mne.io.Raw`, `run(..., output="ep1")` -> `mne.Epochs`
  (the batch scheduler, rule 4); `export_script(pipeline, "run.py")` or
  `meegxer export PIPELINE [-o run.py]`: the pipeline (or session) as a
  Python script that calls `run` (needs MeegXer); `export_mne` or `meegxer
  export --standalone`: as MNE/SciPy code, no MeegXer (each strip's
  `export_code` hook, `meegxer.core.mne_export`; models fitted again).
- Sessions (`spec/session.md`): `meegxer run … --session out.meegxer.json`,
  `meegxer run out.meegxer.json`, `meegxer session check FILE`,
  `meegxer session save FILE` (from the daemon, with calibrated models),
  `meegxer session share IN OUT` (no file names; `docs/DEIDENTIFICATION.md`).
- BIDS derivatives (`spec/bids-derivatives.md`): `meegxer run … --bids-out DIR`,
  `meegxer run PIPELINE --bids RAW_ROOT [--subjects 01,02] [--task T] [--overwrite]
  [--jobs N] [--no-report]` (`--jobs`: worker processes, 0 one per CPU; the GUI's
  all-subjects run uses `general.batch_jobs`). Each recording gets a QC report
  (`meegxer.core.qc`, mne.Report); the derivatives get `qc.tsv` and `qc.html`.
- Templates and sample data (`meegxer.core.templates`, `meegxer.core.samples`):
  `meegxer templates`, `meegxer new TEMPLATE OUT.json [--sample]`; a sample
  dataset lists every subject and fetches each (MNE fetcher, then mne-bids)
  when a run first reads it. Tests use fake fetchers (no network).
- Live: `uv run meegxer daemon --pipeline live.json --start`, then `meegxer status`,
  `meegxer set hp low=0.5`, `meegxer calibrate NODE --seconds 60`, `meegxer stop`,
  `meegxer clear-calibration [NODE]`, `meegxer passthrough NODE --on/--off`.
- Crash recovery: file writers spool to `FILE.part` until the run ends;
  `meegxer recover FILE [-o OUT]` writes the file a crashed run left; the GUI
  offers it at start (markers in `<config>/recordings/`).
- Interoperability (M12.4, CI job *Interoperability*): `uv sync --all-packages
  --group interop` (hedtools), then `MEEGXER_TEST_BIDS_VALIDATOR="deno run -A
  jsr:@bids/validator@3.1.1" uv run pytest
  packages/meegxer-cli/tests/test_cli_interop_bids.py` (each part skipped
  without its tool). FieldTrip (CI's plugins job): `meegxer-plugin octave
  build --with fieldtrip`, then `MEEGXER_TEST_OCTAVE_IMAGE=meegxer-octave:VERSION
  uv run pytest packages/meegxer-cli/tests/test_cli_interop_fieldtrip.py`.
- Coverage (M12.7; CI's Linux 3.14 test job): `uv run pytest --cov
  --cov-report=`, then `uv run coverage combine --append` (child processes)
  and `uv run coverage report`; below `fail_under` (`pyproject.toml`, 90 %)
  it fails. Raise the floor by hand when coverage grows.
- Licence audit (M12.10, `docs/LICENSES.md`): `uv run python
  tools/licence_audit.py [--write]`; `tests/test_licence_audit.py` fails on
  a dependency whose licence is unknown or not GPL-3.0-compatible, or when
  the table is stale (`--write` updates it).
- Cross-OS reproducibility (M12.6; CI jobs *Cross-OS reproducibility*): `uv
  run python tools/cross_os.py make DIR` (a session per case, on one system),
  `rerun DIR AGAIN` (on another), `compare DIR AGAIN [--summary FILE]`:
  byte-identical, else within the case's documented `rtol` (default 1e-12);
  a `.set`'s samples (single precision) within one float32 step each; a
  wider `rtol` only with its reason (`why`) in the case.
- Acceptance test 5 (`docs/dev/TESTING.md` §A, M12.7): the nightly workflow
  `windows-docker.yml` on the maintainer's self-hosted Windows runner (label
  `docker`; `docs/dev/WINDOWS_RUNNER.md`), main only, never on PRs; the GUI
  with a plugin is `test_gui_plugin_image.py` (`MEEGXER_TEST_IMAGES`).
- Validation report (`docs/VALIDATION.md`, M12.2): a test comparing a built-in
  with its reference compares through the `validation` fixture (root
  `conftest.py`, `meegxer.core.validation`); `MEEGXER_VALIDATION_OUT=v.jsonl
  uv run pytest -m validation --ignore=packages/meegxer-gui`, then
  `uv run python tools/validation_report.py v.jsonl -o docs/VALIDATION.md`.
  CI renders it on every run.
- `uv run python tools/stability_test.py --minutes 30`: acceptance tests 2 and 3
  (`--plugin-image IMAGE` to include plugins): no dropped samples, p95 under
  150 ms (monitoring) and 50 ms (closed-loop BCI), daemon memory growth under
  32 MB after warm-up; reports CPU. The 8-hour soak (`--minutes 480`) runs
  weekly in `windows-docker.yml`; the benchmark is `--channels 16 --sfreq 500`
  on a laptop (`docs/dev/TESTING.md` §A10).
- GUI: `uv run meegxer-gui` (connects to the daemon on the default endpoint, or
  starts one); `uv run python tools/gui_screenshot.py OUT_DIR` renders it offscreen.
  Offline runs write to `MEEGXER_OFFLINE_DIR` (default: the system temp folder),
  with a processor-output cache capped by `MEEGXER_OFFLINE_CACHE_GB` (default 5).
- Settings (`docs/SETTINGS.md`): `settings.json` (preferences, schema-checked) and
  `state.json` (remembered view) in the config folder (`MEEGXER_CONFIG_DIR`, else
  `%APPDATA%\meegxer` / `~/.config/meegxer`); read by `meegxer.core.settings`
  (flag > env var > file > default). Never written into pipelines or sessions.
  Tests get an empty config folder (root `conftest.py`, GUI `own_config` fixture).
- Sterile mode (`docs/STERILE.md`): `meegxer sterile build` (the worker's image,
  from the installed MeegXer), `meegxer sterile check`; switched on by the
  `general.sterile` setting (*Sterile* in the GUI), `MEEGXER_STERILE`, or
  `--sterile` on `meegxer run` / `meegxer daemon`.
- Octave/EEGLAB (`docs/OCTAVE.md`): `meegxer-plugin octave build|check [--tag T]`,
  the image Octave scripts run in (GNU Octave, a pinned EEGLAB; sandboxed);
  scripts `function EEG = name(EEG, varargin)` (`.m`, settings from the help
  block; offline) or `function [EEG, state] = name(EEG, state, varargin)`
  (block by block, live and offline; `--kind octave-live`) with
  `meegxer-plugin new --kind octave` / `run|check|add --script X.m`;
  EEGLAB plugins a script declares (`% Requires: clean_rawdata`, or
  `name = URL @ COMMIT`) are fetched by `octave build` (`--with NAME`), pinned.
- Plugins: `uv run meegxer-plugin check IMAGE` (conformance),
  `meegxer-plugin add IMAGE`, `meegxer-plugin list`. Custom scripts
  (`process(raw, ...)` offline, `process_epochs(epochs, ...)` after an Epochs
  strip, offline, or `transform(data, state, ...)` [+ `fit(raw, ...)`]
  or `features(data, ...)` per window, live and offline; porting guide
  `docs/PORTING.md`): `meegxer-plugin new NAME --kind KIND` (a template),
  `meegxer-plugin run --script FILE|FOLDER -i REC [-o OUT]` (try it; a script
  folder holds helpers and data files, its entry file found, hashed whole),
  `REQUIRES = ["pkg"]` names extra packages: checked installed, recorded in
  sessions, installed by `meegxer sterile build`;
  `meegxer-plugin check|add --script FILE|FOLDER` (`add` asks to accept
  the local-code notice, or `--accept-risk`, then runs the conformance suite). SDKs in
  `packages/meegxer-plugins/sdk/`; reference plugins in `packages/meegxer-plugins/plugins/`.
- New nodes register in the `meegxer.nodes` entry-point group (see package
  pyproject.toml) and declare `availability` (online/offline/both). Stream
  processors that run online must pass
  `meegxer.core.conformance.check_blockwise_equivalence` (acceptance test 1).
- Releases: push a `v*` tag (TestPyPI), then run the Release workflow from the
  tag with target `pypi`; see `docs/dev/RELEASING.md`. `tools/set_version.py`
  stamps one version on every package and pins siblings exactly. Zenodo
  archives each published release with a DOI (`.zenodo.json`; `CITATION.cff`
  says the same, checked by `tests/test_citation.py`).
- Architecture rules 1 and 9 (plugins only through entry points) are import-linter
  contracts in the root `pyproject.toml`;
  `tests/test_architecture.py` proves each contract catches a violation.

## Working style

- When fixing bugs: diagnose the precise root cause first, apply the smallest fix,
  state what the cause was and why the fix works. No unsolicited refactors.
- For architecture or method decisions: flag alternatives briefly and ask before
  committing to one.
- **Published methods only, computed by libraries.** Every strip implements a
  published method (cited in its manifest `references`), and its math calls an
  established library (MNE, SciPy, mne-connectivity, specparam, antropy, …)
  wherever one exists. Hand-written math only when no library function fits
  (e.g. carrying state between live blocks), as a direct port of a cited
  algorithm, tested against the library or a reference. A setting MeegXer adds
  on top of a published method is said to be MeegXer's in the strip's help.
  Detectors wrap published methods only; anything else is a plugin.
  **Basic operations** (decided 2026-12-09) are the one exception: channel
  maths, per-sample maths, smoothing, detrending, normalizing, derivative or
  integral, and a threshold that marks events. Each cites a DSP textbook
  (Oppenheim & Schafer; Smith's *DSP Guide*) in `references`, computes with
  NumPy/SciPy, is compared with NumPy/SciPy in the validation report, says
  "basic operation" in its help, and labels a change of unit (V², log,
  unitless). The threshold strip is the one detector allowed on that basis.
- Ask the maintainer's decisions with the multiple-choice question prompt (the
  options, the recommended one first, each with its trade-off), not in chat text.
- Ask before changing anything listed under "Architecture rules".
- **Auto-merge, then the next item.** Claude turns on auto-merge (merge
  commit) on each PR it opens; GitHub merges it once the required checks pass.
  Claude then takes the next item (`docs/dev/ROADMAP.md` → *Status*), one PR per
  item, and stops to report when it needs the maintainer's decision (asked
  with the question prompt), a manual check only the maintainer can run
  (Windows, real downloads, devices, how the GUI looks), or when a milestone
  is reached (its exit criterion met).
- **Run the manual checks first.** Before asking the maintainer for a manual
  check (`docs/dev/TESTING.md`), Claude runs every step of it itself: scripts and
  the CLI directly, GUI steps by driving the real window offscreen (the
  daemon, `QT_QPA_PLATFORM=offscreen`, its log and screenshots), with the
  test data in the repo or made by the tools. Only what needs the
  maintainer's machine is left to them (Windows, real downloads, devices,
  how the GUI looks), and the hand-off says what was already run.
- **When to tag:** betas are themed. When a set of features is merged and its
  manual checks (`docs/dev/TESTING.md`) pass, Claude proposes a tag (the next
  `bN`, or the next series when a milestone's exit criterion is met) with
  the release notes ready in a PR; the maintainer decides. Never tag unasked.
- `docs/HANDOFF.md`: a one-time handoff note (the work routine, past decisions,
  open items). Read it, but do not edit it; it will be removed. Decisions and
  working rules go in this file and the design docs (`docs/dev/REVIEW.md`,
  `docs/RAILS.md`, …).
