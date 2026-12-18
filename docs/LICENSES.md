# Licences

MeegXer is free software under the GNU General Public License, version 3 or
later (GPL-3.0-or-later): each of its six packages ships the licence in
`LICENSE`. This page is its licence audit (M12.10, 2026-12-18). It lists
what MeegXer installs, what it fetches when it builds an image or runs a
replication, and the third-party files in its repository, each with its
licence. It also says whether each one may be combined with MeegXer's
licence.

In short:

- **Python dependencies:** all 82 are GPL-3.0-compatible. A test keeps this
  true for every new dependency.
- **The Octave image and the plugin images:** they are built on your
  computer from their sources, and MeegXer redistributes none of them.
  clean_rawdata's ASR files are for non-commercial use only, and only the
  opt-in ASR plugin image fetches them.
- **The ICLabel network weights carry no licence of their own.** MeegXer
  does not redistribute them (see below).
- **`yulewalk.m` was rewritten from its paper** (clean room, 2026-12-18).
  The old version's steps followed MATLAB's own `yulewalk.m` too closely to
  be sure of where it came from (see below).

This page records facts and MeegXer's reasoning. It is not legal advice.

## Python dependencies

These are the packages that installing MeegXer brings in, on any platform:
the runtime closure of MeegXer's packages in `uv.lock`, without the
development groups. Each licence is read from the package's metadata.
Where the metadata names none, it is read from the package's licence file.
For packages that some platforms do not install (macOS-, Linux-,
Windows- or PyPy-only), it is taken from their PyPI page, so the table is
the same wherever it is made.

Every licence below can be combined with GPL-3.0-or-later. Two cases need a
word:

- **Apache-2.0** (edfio, specparam, xarray, requests and others) is
  compatible with GPL-3.0, though not with GPL-2.0. MeegXer is "or later",
  so this is no problem.
- **The LGPL** (PySide6 and shiboken6, by their LGPL-3.0 choice; pynput;
  python-xlib) asks that whoever distributes MeegXer with these libraries
  lets the user replace them. Installed with pip or uv, they are separate
  packages that the user can replace. A bundled installer would have to keep
  them replaceable (for example, as separate shared libraries).

`tools/licence_audit.py` writes this table. `tests/test_licence_audit.py`
fails when a package's licence is unknown or not GPL-3.0-compatible, or when
the table below is out of date, so a new dependency is looked at in the PR
that adds it. To update it, run
`uv run python tools/licence_audit.py --write`.

<!-- licence-audit: begin (tools/licence_audit.py --write) -->
82 packages, on any platform.

| Package | Licence (SPDX) | Read from |
|---|---|---|
| annotated-doc | MIT | metadata |
| antropy | BSD-3-Clause | metadata |
| attrs | MIT | metadata |
| certifi | MPL-2.0 | metadata |
| cffi | MIT-0 | PyPI (some platforms only) |
| cftime | MIT | metadata |
| charset-normalizer | MIT | metadata |
| cloudpickle | BSD-3-Clause | metadata |
| colorama | BSD-3-Clause | licence file |
| contourpy | BSD-3-Clause | metadata |
| cycler | BSD-3-Clause | licence file |
| decorator | BSD-2-Clause | metadata |
| edfio | Apache-2.0 | metadata |
| eeglabio | BSD-3-Clause | metadata |
| evdev | BSD-3-Clause | PyPI (some platforms only) |
| flatbuffers | Apache-2.0 | metadata |
| fonttools | MIT | metadata |
| idna | BSD-3-Clause | metadata |
| jinja2 | BSD-3-Clause | licence file |
| joblib | BSD-3-Clause | metadata |
| jsonschema | MIT | metadata |
| jsonschema-specifications | MIT | metadata |
| kiwisolver | BSD-3-Clause | licence file |
| lazy-loader | BSD-3-Clause | metadata |
| llvmlite | BSD-2-Clause AND Apache-2.0 WITH LLVM-exception | metadata |
| markdown-it-py | MIT | metadata |
| markupsafe | BSD-3-Clause | metadata |
| matplotlib | PSF-2.0 | licence file |
| mdurl | MIT | metadata |
| mne | BSD-3-Clause | metadata |
| mne-bids | BSD-3-Clause | metadata |
| mne-connectivity | BSD-3-Clause | metadata |
| mne-icalabel | BSD-3-Clause | metadata |
| narwhals | MIT | metadata |
| netcdf4 | MIT | metadata |
| numba | BSD-2-Clause | licence file |
| numpy | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | metadata |
| onnxruntime | MIT | metadata |
| packaging | Apache-2.0 OR BSD-2-Clause | metadata |
| pandas | BSD-3-Clause | metadata |
| pillow | MIT-CMU | metadata |
| platformdirs | MIT | metadata |
| pooch | BSD-3-Clause | metadata |
| protobuf | BSD-3-Clause | metadata |
| psutil | BSD-3-Clause | metadata |
| pycparser | BSD-3-Clause | PyPI (some platforms only) |
| pygments | BSD-2-Clause | metadata |
| pylsl | MIT | metadata |
| pynput | LGPL-3.0-only | metadata |
| pyobjc-core | MIT | PyPI (some platforms only) |
| pyobjc-framework-applicationservices | MIT | PyPI (some platforms only) |
| pyobjc-framework-cocoa | MIT | PyPI (some platforms only) |
| pyobjc-framework-coretext | MIT | PyPI (some platforms only) |
| pyobjc-framework-quartz | MIT | PyPI (some platforms only) |
| pyparsing | MIT | metadata |
| pyqtgraph | MIT | metadata |
| pyside6 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | metadata |
| pyside6-addons | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | metadata |
| pyside6-essentials | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | metadata |
| pyside6-pdf | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | metadata |
| pyside6-webengine | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | metadata |
| python-dateutil | Apache-2.0 AND BSD-3-Clause | licence file |
| python-picard | BSD-3-Clause | metadata |
| python-xlib | LGPL-2.0-or-later | PyPI (some platforms only) |
| pyxdf | BSD-2-Clause | metadata |
| pyzmq | BSD-3-Clause | metadata |
| referencing | MIT | metadata |
| requests | Apache-2.0 | metadata |
| rich | MIT | metadata |
| rpds-py | MIT | metadata |
| scikit-learn | BSD-3-Clause | metadata |
| scipy | BSD-3-Clause | licence file |
| shellingham | ISC | metadata |
| shiboken6 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | metadata |
| six | MIT | metadata |
| specparam | Apache-2.0 | metadata |
| threadpoolctl | BSD-3-Clause | metadata |
| tqdm | MPL-2.0 AND MIT | metadata |
| typer | MIT | metadata |
| tzdata | Apache-2.0 | PyPI (some platforms only) |
| urllib3 | MIT | metadata |
| xarray | Apache-2.0 | metadata |
<!-- licence-audit: end -->

## Built on your computer, not redistributed

MeegXer publishes its Python packages and nothing else: no container image
and no installer. The images below are built on the user's computer from
their sources, at pinned commits, so their licences bind whoever
redistributes an image, not MeegXer.

| What | Where | Licence |
|---|---|---|
| GNU Octave, octave-signal | the Octave image (Ubuntu 24.04's packages) | GPL-3.0-or-later |
| EEGLAB core (`eeglab.m`, `functions/`) | the Octave image | BSD-2-Clause |
| firfilt | the Octave image | GPL-2.0-or-later |
| ICLabel (the EEGLAB plugin) | the Octave image | no licence file; `pop_iclabel.m` and `topoplotFast.m` GPL-2.0-or-later; the rest, the weights included, carry no notice (below) |
| dipfit, EEG-BIDS | the Octave image, when a script declares them | GPL-2.0-or-later |
| FieldTrip (fileio and its utilities) | the Octave image, when asked (`--with fieldtrip`) | GPL-3.0-or-later |
| clean_rawdata | the ASR plugin image; the Octave image when a script declares it | GPL-3.0; `asr_calibrate.m` and `asr_process.m`: University of California Regents, non-commercial use only |
| MeegXer's Sterile worker | `meegxer sterile build` (MeegXer and the dependencies above) | as above |
| Kayser's CSD toolbox 1.1 | only on the maintainer's computer, to make the CSD reference (`tools/make_m12_csd_references.py`; the downloaded archive, checked by its SHA-256) | GPL (no version named: any version) |
| Base images | `ubuntu:24.04` (Octave, plugins), `python:3.X-slim` (the Sterile worker, the average-reference plugin) | their distributions' licences |

**clean_rawdata's ASR files** are free for educational, research and
non-profit use only. Commercial use needs permission from UC San Diego's
Technology Transfer Office, and the ASR method may also be covered by
patents. These files are kept out of the base Octave image. The EEGLAB ASR
plugin image fetches them, for those who accept that licence
(`packages/meegxer-plugins/plugins/eeglab_asr/README.md`).

## The ICLabel network weights

ICLabel (Pion-Tonachini, Kreutz-Delgado & Makeig 2019, *NeuroImage*
198:181–197) classifies independent components with a trained network.
MeegXer's *ICA* strip runs it through mne-icalabel, which ships the network
weights converted to ONNX and PyTorch (`ICLabelNet.onnx`, `ICLabelNet.pt`)
under mne-icalabel's BSD-3-Clause licence.

The weights' source is the EEGLAB plugin's `netICL.mat`, and it states no
licence:

- the repository (sccn/ICLabel, at the commit EEGLAB 2026.0.0 pins,
  `644578bd`) has no licence file;
- two of its files say GPL-2.0-or-later (`pop_iclabel.m`, `topoplotFast.m`);
- the others, the weight files included, say nothing.

MeegXer does not copy or redistribute the weights. mne-icalabel's wheel
brings them in, as a dependency, and the Octave image fetches the plugin on
the user's computer. Under the licence mne-icalabel gives them (BSD-3-Clause),
using them is compatible with GPL-3.0-or-later. Decided 2026-12-18:
MeegXer asks SCCN for an explicit licence on the weights, and this page will
record the answer.

## Third-party files in MeegXer's repository

- **`packages/meegxer-core/tests/data/xdf/minimal.xdf`** is from
  xdf-modules/example-files (MIT). Its licence is kept next to it.
- **`tests/data/*.npz`:** the test recording is made-up data
  (`tools/make_m6_testdata.py`). The reference files hold the outputs of
  EEGLAB, firfilt, clean_rawdata's ASR, MNE and SciPy on it (`tools/make_m*`),
  which are results, not code from those projects. `m12_ref_csd.npz` holds
  a made-up recording and what Kayser's CSD toolbox computes from it.
- **`yulewalk.m`** (`packages/meegxer-plugins/src/meegxer/plugins/octave/`
  and `mx_yulewalk.m` in the ASR plugin) stands in for the Signal
  Processing Toolbox's `yulewalk`, which GNU Octave lacks, so clean_rawdata's
  ASR runs in Octave. It cites the published method (Friedlander & Porat
  1984). But its steps and names follow MATLAB's own `yulewalk.m`, which is
  MathWorks' proprietary code, and its history does not show how it was
  written. Decided 2026-12-18: it was rewritten from the paper alone.
  - **How it was written:** an agent that was never shown the old file,
    MATLAB's source or any port of it wrote the new version from the
    method. It tuned the method's free choices (grid, taper, how the
    numerator is fitted and factored) against the filters clean_rawdata
    precomputes, comparing outputs only.
  - **How close it comes:** within 1e-10 at 100, 128, 256, 300, 500 and
    512 Hz. At 200 Hz its numerator differs by 6e-5, which is |H| within
    1e-3, inside the 8 Hz notch.
  - **What that changes in practice:** ASR uses EEGLAB's precomputed filters
    at those rates, and MeegXer's ASR plugin designs its own (so at 200 Hz
    it differs from EEGLAB by that much). At the other rates (150 to
    2048 Hz checked), the new version agrees with the old within 1e-5 dB.
  - **The test:** `test_yulewalk_reproduces_asr_calibrates_precomputed_filters`
    checks this in the Octave image, reading the reference from
    `asr_calibrate.m` there, so none of its numbers are copied into the
    repository.
- **MeegXer's own Octave files** (`contains.m` and the plugin runner) are
  MeegXer's, under GPL-3.0-or-later.

## Data that MeegXer fetches

The sample datasets and the replications download public data when they run.
None of it is in the repository or the packages.

| Data | Used by | Licence |
|---|---|---|
| ERP CORE (Kappenman et al. 2021) | the ERP sample, `tools/erpcore_replication.py` | CC-BY-SA-4.0 |
| EEG Motor Movement/Imagery (PhysioNet) | the EEGBCI sample | ODC-By-1.0 |
| ds004148 (Wang et al. 2022) | `tools/resting_replication.py` | CC0-1.0 |

A BIDS derivative made from a sample keeps that dataset's `License` and its
source (`SourceDatasets`) in its `dataset_description.json`
(`spec/bids-derivatives.md`).
