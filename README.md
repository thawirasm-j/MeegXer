<p align="center">
  <img src="packages/meegxer-gui/src/meegxer/gui/icons/meegxer.svg" alt="" width="96">
</p>

<h1 align="center">MeegXer</h1>

<p align="center">
  <b>A mixing desk for EEG.</b> Build a processing chain strip by strip, watch
  the signal change at every step, and run the same chain live or over whole
  datasets.
</p>

<p align="center">
  <a href="https://pypi.org/project/meegxer/"><img alt="PyPI" src="https://img.shields.io/pypi/v/meegxer?include_prereleases&label=PyPI"></a>
  <a href="https://github.com/thawirasm-j/MeegXer/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/thawirasm-j/MeegXer/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="LICENSE"><img alt="Licence: GPL-3.0" src="https://img.shields.io/badge/licence-GPL--3.0-blue"></a>
</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/window-dark.png">
  <img alt="The MeegXer window: a recording run offline through a high-pass, a notch, an average reference and band power. The spectrum view compares the input with the re-referenced signal: the 50 Hz line is gone, the alpha peak stays, and a head plot shows its alpha power." src="docs/images/window-light.png">
</picture>

MeegXer (say "Meek-Ser") runs EEG processing as a chain of strips, like the
channel strips of a mixing desk. Click between any two strips to see the signal
there, its spectrum and head plot, or the features a strip computes; compare
two points to see what the strips between them removed. Change a setting and
the view follows.

## Why MeegXer

- **See every step.** Each tap between strips shows the signal at that point,
  so you can check what a filter, a re-reference or ICA did before you trust
  the result.
- **Live and offline, one chain.** The same strips run on a live LSL stream
  and over recordings or whole BIDS datasets. There is no separate offline
  version to keep in step.
- **Published methods, checked.** Each strip implements a cited method and
  computes it with MNE, SciPy and similar libraries. The
  [validation report](docs/VALIDATION.md) compares every one with its
  reference, and MeegXer [reproduces ERP CORE](docs/ERP_CORE.md)'s seven
  components from their raw recordings.
- **Reproducible and shareable.** A session file keeps the pipeline and its
  fitted models, so a rerun gives byte-identical output. Any chain also
  exports as a Python script, with or without MeegXer.

## What you can do with it

- Clean recordings: filters, re-referencing, bad-channel interpolation,
  ICA with ICLabel, EOG regression, artifact detection and review.
- Build ERPs: epochs, baseline, averages and difference waves, written as
  BIDS derivatives with a QC report for each subject.
- Measure: power spectra, band power, specparam, connectivity, complexity.
- Explore without code: channel maths, smoothing, normalizing, derivatives
  and thresholds that mark events.
- Run a BCI live: CSP and LDA, SSVEP detection, and outputs to LSL or the
  keyboard.
- Add your own: an MNE-Python function or an EEGLAB script becomes a strip.
- Keep it isolated: *Sterile mode* runs all processing in a container with no
  network.

Reads EEGLAB `.set`, EDF/BDF, BrainVision, FIF, XDF, LSL and BIDS; writes
`.set`, EDF and BIDS derivatives.

## Install

With [uv](https://docs.astral.sh/uv/getting-started/installation/) installed:

```bash
uv tool install --python 3.14 --prerelease allow meegxer
meegxer-gui
```

uv brings its own Python and changes nothing else on the system. Step-by-step
instructions for Windows, macOS and Linux, and the fixes for network drives
and firewalls, are in [docs/INSTALL.md](docs/INSTALL.md).

## Quickstart

A first look, about five minutes, no EEG hardware needed:

1. **Start it:** `meegxer-gui`. The window opens with a synthetic EEG input and
   a high-pass and a notch in the chain.
2. **Run live:** click **▶ Start**. Each ◇ between strips is a tap: click one to
   show it, click another to compare. *Difference* shows what the strips
   between them removed; *Spectrum* shows the power spectra with a head plot.
3. **Change it while it runs:** click a strip and edit its settings; processing
   goes on. **+** between strips adds one.
4. **Process a recording:** on the Input strip pick *Recording file* or *BIDS
   recording*, then **▶ Run offline**. Strips that learn (ICA) fit on the whole
   recording.
5. **Keep it:** *Save…* writes the chain as a pipeline; *Save session…* also
   keeps the fitted models.

Or start from a template: *New…* offers an ERP study, resting-state spectra,
ICA cleaning and an SSVEP BCI; the first three come with public sample data
to try them on.

The same pipeline runs without the window:

```bash
meegxer run pipeline.json -i sub-01.set -o sub-01_clean.set   # one recording
meegxer run pipeline.json --bids ds --jobs 4                  # a whole dataset
```

```python
from meegxer.api import run

clean = run("pipeline.json", raw)  # mne.io.Raw in, mne.io.Raw out
```

## Documentation

| | |
|---|---|
| [Install](docs/INSTALL.md) | Windows, macOS and Linux; network drives, ports, upgrading |
| [Command line and Python](docs/COMMAND_LINE.md) | runs, BIDS derivatives, sessions, the headless daemon |
| [Python API](docs/PYTHON_API.md) | `meegxer.api.run` and exporting a pipeline as a script |
| [Custom scripts](docs/CUSTOM_SCRIPTS.md) | your own MNE-Python code as a strip ([porting guide](docs/PORTING.md)) |
| [Octave and EEGLAB](docs/OCTAVE.md) | EEGLAB functions and plugins as strips |
| [Sterile mode](docs/STERILE.md) | all processing in an isolated container |
| [Settings](docs/SETTINGS.md) | preferences and where they are kept |
| [Sharing sessions](docs/DEIDENTIFICATION.md) | sessions without file names |
| [Validation](docs/VALIDATION.md) and [ERP CORE](docs/ERP_CORE.md) | how the strips were checked |
| [Release notes](docs/RELEASE_NOTES.md) | what changed in each release |
| [Formats](spec/) | pipeline, session, control API and plugin specifications |

## Status

MeegXer 1.0 is in release candidates. The pipeline, session, plugin and BIDS
derivatives formats are frozen at spec 1.0.0, with only additive changes
until 2.0 ([`docs/dev/SPEC_FREEZE.md`](docs/dev/SPEC_FREEZE.md)). The road to 1.0 is in
[`docs/dev/ROADMAP.md`](docs/dev/ROADMAP.md).

> **Not a medical device.** MeegXer is research software. It is not meant to
> diagnose, treat or monitor any condition, and its outputs (including key
> presses from the keyboard strip) must not be relied on for safety.

## Contributing

Bug reports, questions and code are welcome: see
[`CONTRIBUTING.md`](CONTRIBUTING.md) for setting up, the checks and the
architecture rules, and the [code of conduct](CODE_OF_CONDUCT.md). Report
security problems privately, as [`SECURITY.md`](SECURITY.md) describes.

## Citing

If MeegXer helps your work, please cite it (`CITATION.cff`, or GitHub's *Cite
this repository*) together with the methods your pipeline used: each strip
lists its references under *Credits*, and BIDS derivatives collect them in
`dataset_description.json` (`ReferencesAndLinks`). Each release is archived on
Zenodo with its own DOI, so you can cite the exact version you used.

## Licence

GPL-3.0-or-later ([`LICENSE`](LICENSE)).
