"""ERP CORE replication (M12.3): the MMN, at levels A and B.

ERP CORE (Kappenman, Farrens, Zhang, Stewart & Luck 2021, NeuroImage
225:117465, doi:10.1016/j.neuroimage.2020.117465) published, for 40 people,
the raw recordings, every intermediate file of its EEGLAB/ERPLAB pipeline and
the scores. Level A runs that pipeline's steps in MeegXer with ERP CORE's own
choices: their ICA weights and the components they removed, the channels they
interpolated, and the epochs their artifact detection rejected (taken from
their files, by decision: MeegXer does not have ERPLAB's three detectors). It
compares each stage with their file for it and each person's score with
theirs. Level B runs MeegXer's own automatic pipeline on their raw recordings
and compares the group effect with the published one.

ERP CORE's materials are CC BY-SA 4.0 ("ERP CORE by Emily S. Kappenman and
Steven J. Luck"); nothing of theirs is in this repository. This tool fetches
them when it runs:

- their spreadsheets and scripts from GitHub, at the pinned commit
  (``lucklab/ERP_CORE`` ``c18b43d``): which components, which channels, the
  subjects measured, the window and the channel;
- their data from OSF (``https://doi.org/10.18115/D5JW4R``; the MMN is the
  project's component ``5q4xs``): from its folder *MMN All Data and Scripts*,
  ``--fetch`` downloads, through OSF's API, only the files the run reads
  (each subject's, about 160 MB, and their scores; not the whole 14 GB
  folder) into ``--cache``, once. Or download that folder yourself and give
  ``--data`` the folder with the subject folders ``1`` … ``40`` and
  ``EEG_ERP_Processing`` in it.

::

    uv run python tools/erpcore_replication.py --fetch -o erpcore-mmn.md
    uv run python tools/erpcore_replication.py --data PATH/TO/MMN -o erpcore-mmn.md

``--level A`` or ``--level B`` runs one level (default: both).

**Level A** compares each step with theirs, in two parts.

**Part 1** (raw to high-pass): ``N_MMN.set`` (1024 Hz) → Resample 256 Hz →
Re-reference to the mean of P9 and P10 → Pick channels (their 31, without P9
and P10) → IIR filter (zero-phase), high-pass 0.1 Hz, Butterworth order 1
(ERPLAB's "order 2" is the forward-backward order: ``butter(order / 2)``).
Compared with ``N_MMN_ds_reref_ucbip_hpfilt.set`` on those 31 channels, from
60 s after the start to 60 s before the end. The ends differ, and the report
says how long each takes to settle: the resamplers treat the first and last
samples differently, and the zero-phase filters pad differently (SciPy's
``sosfiltfilt`` 6 samples here, MATLAB's ``filtfilt`` 3), which the 0.1 Hz
high-pass spreads over seconds.

**Part 2** (their ICA weights to the score): ``…_hpfilt_ica_weighted.set``
(their decomposition: 31 components on channels 1-31) → Remove components
(their list) → Interpolate bad channels (their list; the EOG channels are not
used to interpolate, as ERP CORE's ``ignoreChannels``) → Epochs -200 to 800 ms,
baseline -200 to 0 ms, on their two bins (deviants: event 70; standards: an 80
after an 80), less the epochs their artifact detection flagged. Their
resampling left the events between samples; EEGLAB's ``epoch`` time-locks
each epoch to the sample at or before its event (``floor``) where MeegXer
takes the nearest, so the events are put on EEGLAB's samples (their choice,
as the components and the flags). Their events are matched with MeegXer's by
position, within 0.01 sample. The ERPs are
each bin's mean, the difference wave deviants minus standards, the score its
mean amplitude at FCz from 125 to 225 ms (ERPLAB's ``meanbl``: the samples
nearest the window's ends, both included, less the mean from -200 to 0 ms
the same way, as their measurement script asks). Compared with ``…_ica_corr.set``
(after the components are removed), ``N_MMN_erp_ar_diff_waves.erp`` (their
ERPs) and ``Mean_Amplitude_Diff_Waves_MMN.txt`` (their scores), and the group
mean, SD and d_z with the paper's (Table 3: -1.86 µV, 1.22, 1.52, N = 39).

**Level B** (MeegXer's automatic pipeline, by decision): ``N_MMN.set`` with
the electrodes' positions from the 10-05 montage (as their script looks them
up in a 10-5 cap file) and the three EOG electrodes typed EOG → part 1's steps
(Resample 256 Hz, Re-reference to P9 and P10, Pick their 31, high-pass 0.1 Hz)
→ ICA (Picard, ICLabel; only the eye class removed, at 0.9: the kind of
component ERP CORE removed by eye; fitted and classified on the chain's
data, as a one-chain pipeline does, not on a 1 Hz-filtered copy as ERP CORE
fitted theirs, by decision: ICLabel was trained on 1-100 Hz average-referenced
data, so it may miss some) → Amplitude detector (its defaults) →
Epochs as level A, leaving out those overlapping a BAD mark (no channel is
interpolated: the detector only proposes bad channels). The same ERPs, score
and subjects. It passes when MeegXer's group mean falls within the 95%
confidence interval of the published mean (the paper gives none: it is
computed from its mean, SD and N, t-based, by decision: [-2.26, -1.46] µV).
"""

from __future__ import annotations

import argparse
import io
import json
import math
import re
import shutil
import sys
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from xml.etree import ElementTree

import numpy as np

COMMIT = "c18b43d70d791ca914d90410afe4ff06d6f7f429"
GITHUB = "https://raw.githubusercontent.com/lucklab/ERP_CORE/{commit}/{path}"
OSF_NODE = "5q4xs"  # ERP CORE's MMN component (project thsqg)
OSF_FILES = f"https://api.osf.io/v2/nodes/{OSF_NODE}/files/osfstorage/"
OSF_FOLDER = r"^MMN All Data"  # the MMN data with the intermediate files
OSF_DOWNLOAD = f"https://files.osf.io/v1/resources/{OSF_NODE}/providers/osfstorage"
CREDIT = ("ERP CORE by Emily S. Kappenman and Steven J. Luck (CC BY-SA 4.0; "
          "Kappenman et al. 2021, NeuroImage 225:117465)")  # fmt: skip
PROCESSING = "MMN/EEG_ERP_Processing"
MATERIALS = {
    "components": f"{PROCESSING}/ICA_Components_MMN.xlsx",
    "interpolate": f"{PROCESSING}/Interpolate_Channels_MMN.xlsx",
    "measure": f"{PROCESSING}/ERP_Measurements/12_Measure_ERPs.m",
    "bins": f"{PROCESSING}/BDF_MMN.txt",
    "license": "License.txt",
}
SFREQ = 256.0
TMIN, TMAX = -0.2, 0.8  # s
EOG = ("HEOG_left", "HEOG_right", "VEOG_lower", "(uncorr) HEOG", "(uncorr) VEOG")
DEVIANT, STANDARD = 70, 80
PUBLISHED = {"mean": -1.86, "sd": 1.22, "dz": 1.52, "n": 39}  # Table 3, MMN
EYE_ONLY = {"reject_eye": True, "reject_muscle": False, "reject_heart": False,
            "reject_line_noise": False, "reject_channel_noise": False}  # fmt: skip
EDGE = 60.0  # s left out at each end when comparing part 1 (the ends differ)
SETTLED = 0.01e-6  # V: part 1's ends have settled once below this


# --- ERP CORE's materials ------------------------------------------------------


def fetch_text(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as reply:
        data: bytes = reply.read()
    return data


def materials(cache: Path, commit: str = COMMIT) -> dict[str, Path]:
    """ERP CORE's spreadsheets and scripts at ``commit``, fetched from GitHub
    once into ``cache``."""
    out = {}
    for key, path in MATERIALS.items():
        local = cache / "github" / commit[:7] / path
        if not local.exists():
            local.parent.mkdir(parents=True, exist_ok=True)
            local.write_bytes(fetch_text(GITHUB.format(commit=commit, path=path)))
        out[key] = local
    return out


def osf_listing(url: str) -> list[dict[str, Any]]:
    """Every entry of an OSF folder listing (its pages followed)."""
    entries: list[dict[str, Any]] = []
    while url:
        page = json.loads(fetch_text(url))
        entries.extend(page.get("data", []))
        url = (page.get("links") or {}).get("next") or ""
    return entries


def osf_child(url: str, pattern: str, kind: str) -> dict[str, Any]:
    """The entry of the OSF folder listing at ``url`` whose name matches
    ``pattern`` and is a ``kind`` ("file" or "folder")."""
    entries = osf_listing(url)
    for entry in entries:
        attrs = entry.get("attributes", {})
        if attrs.get("kind") == kind and re.search(pattern, str(attrs.get("name", ""))):
            return entry
    seen = ", ".join(str(e.get("attributes", {}).get("name", "")) for e in entries)
    raise FileNotFoundError(f"no {kind} matching {pattern!r} on OSF; seen: {seen}")


def osf_children(entry: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """An OSF folder's entries, by name."""
    rel = entry["relationships"]["files"]["links"]["related"]
    url = rel["href"] if isinstance(rel, dict) else rel
    return {str(e["attributes"]["name"]): e for e in osf_listing(url)}


def osf_download(entry: dict[str, Any], to: Path) -> None:
    """One OSF file into ``to``, unless it is there with OSF's size (through
    files.osf.io, by its storage path)."""
    size = entry["attributes"].get("size")
    if to.exists() and (size is None or to.stat().st_size == size):
        return
    to.parent.mkdir(parents=True, exist_ok=True)
    part = to.with_name(to.name + ".part")
    url = OSF_DOWNLOAD + entry["attributes"]["path"]
    with urllib.request.urlopen(url, timeout=600) as r, part.open("wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    part.replace(to)


def subject_files(s: str, level: str, part1: bool) -> list[str]:
    """The files of subject ``s`` the levels read (each ``.set`` with its
    ``.fdt`` where OSF has one)."""
    base = f"{s}_MMN_ds_reref_ucbip_hpfilt"
    names = []
    if level in ("A", "both"):
        if part1:
            names += [f"{s}_MMN.set", f"{base}.set"]
        names += [f"{base}_ica_weighted.set", f"{base}_ica_corr.set",
                  f"{base}_ica_corr_cbip_elist_bins_epoch_interp_ar.set",
                  f"{s}_MMN_erp_ar_diff_waves.erp"]  # fmt: skip
    if level in ("B", "both"):
        names.append(f"{s}_MMN.set")
    return list(dict.fromkeys(names))


def fetch_data(cache: Path, subjects: list[str], level: str, part1: bool) -> Path:
    """From OSF, into ``cache``, once: the files the run reads (each subject's,
    and their scores), not the whole MMN folder (14 GB). The folder holding
    the subject folders."""
    root = cache / "osf" / "MMN"
    folder = osf_children(osf_child(OSF_FILES, OSF_FOLDER, "folder"))
    processing = osf_children(folder["EEG_ERP_Processing"])
    scores = osf_children(processing["ERP_Measurements"])
    name = "Mean_Amplitude_Diff_Waves_MMN.txt"
    osf_download(scores[name], root / "EEG_ERP_Processing" / "ERP_Measurements" / name)
    for s in subjects:
        if s not in folder:
            raise FileNotFoundError(f"OSF has no subject folder {s} in MMN")
        files = osf_children(folder[s])
        wanted = []
        for n in subject_files(s, level, part1):
            if n not in files:
                raise FileNotFoundError(f"OSF has no {n} in MMN/{s}")
            wanted.append(n)
            # a .set's data is in its .fdt; the _ar.set is read for its events only
            if n.endswith(".set") and not n.endswith("_ar.set") and \
                    n[:-4] + ".fdt" in files:  # fmt: skip
                wanted.append(n[:-4] + ".fdt")
        size = sum(int(files[n]["attributes"].get("size") or 0) for n in wanted)
        print(f"subject {s}: {len(wanted)} files from OSF ({size / 1e6:.0f} MB, "
              "skipped if already here)", file=sys.stderr)  # fmt: skip
        for n in wanted:
            osf_download(files[n], root / s / n)
    return root


def xlsx_rows(path: Path) -> list[list[str]]:
    """The first sheet's rows, as text (an .xlsx is zipped XML; read with the
    standard library)."""
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ElementTree.fromstring(z.read("xl/sharedStrings.xml")).iter(
                f"{ns}si"
            ):
                shared.append("".join(t.text or "" for t in si.iter(f"{ns}t")))
        sheet = ElementTree.fromstring(z.read("xl/worksheets/sheet1.xml"))
    rows = []
    for row in sheet.iter(f"{ns}row"):
        cells: dict[int, str] = {}
        for c in row.iter(f"{ns}c"):
            letters = re.match(r"[A-Z]+", c.get("r", ""))
            assert letters is not None
            col = 0
            for ch in letters.group():
                col = col * 26 + ord(ch) - 64
            kind, v = c.get("t"), c.find(f"{ns}v")
            if kind == "inlineStr":
                cells[col - 1] = "".join(t.text or "" for t in c.iter(f"{ns}t"))
            elif v is not None and v.text is not None:
                cells[col - 1] = shared[int(v.text)] if kind == "s" else v.text
        if cells:
            rows.append([cells.get(k, "") for k in range(max(cells) + 1)])
    return rows


def number(text: str) -> int:
    return int(float(text))


def per_subject(rows: list[list[str]]) -> dict[str, list[str]]:
    """Spreadsheet rows by subject (the first column), header left out."""
    return {str(number(r[0])): [c for c in r[1:] if c.strip()]
            for r in rows[1:] if r and r[0].strip()}  # fmt: skip


def components_of(path: Path) -> dict[str, list[int]]:
    """ERP CORE's removed components (EEGLAB's numbers, from 1), by subject."""
    return {
        s: [number(c) for c in cells]
        for s, cells in per_subject(xlsx_rows(path)).items()
    }


def interpolated_of(path: Path) -> dict[str, list[int]]:
    """ERP CORE's interpolated channels (numbers, from 1), by subject."""
    out = {}
    for s, cells in per_subject(xlsx_rows(path)).items():
        first = cells[0] if cells else "none"
        out[s] = (
            []
            if first.strip().lower() == "none"
            else [number(c) for c in first.split()]
        )
    return out


@dataclass(frozen=True)
class Measure:
    """What ERP CORE's measurement script measures (read from it, checked)."""

    subjects: tuple[str, ...]
    window: tuple[float, float]  # s
    channel: int  # from 1
    baseline: tuple[float, float]  # s, the measurement's own baseline


def measure_of(path: Path) -> Measure:
    text = path.read_text(encoding="utf-8", errors="replace")
    subjects = re.search(r"SUB\s*=\s*\{([^}]*)\}", text)
    window = re.search(r"\ntimewindow\s*=\s*\[\s*(\d+)\s+(\d+)\s*\]", text)
    chan = re.search(r"\nchan\s*=\s*\[\s*(\d+)\s*\]", text)
    base = re.search(r"\nbaselinecorr\s*=\s*\[\s*(-?\d+)\s+(-?\d+)\s*\]", text)
    if not (subjects and window and chan and base):
        raise ValueError(f"{path.name}: no SUB, timewindow, chan or baselinecorr "
                         "where expected")  # fmt: skip
    return Measure(tuple(re.findall(r"'(\d+)'", subjects.group(1))),
                   (int(window.group(1)) / 1000, int(window.group(2)) / 1000),
                   int(chan.group(1)),
                   (int(base.group(1)) / 1000, int(base.group(2)) / 1000))  # fmt: skip


# --- their files ---------------------------------------------------------------


def loadmat(path: Path) -> Any:
    from scipy.io import loadmat as scipy_loadmat

    return scipy_loadmat(str(path), squeeze_me=True, struct_as_record=False)


def their_bins_and_flags(path: Path) -> tuple[dict[float, int], set[float]]:
    """From their artifact-rejected epochs (``…_interp_ar.set``): each binned
    event's bin by its position (in samples from 0, on the continuous
    recording; fractional, as their resampling left the events), and the
    positions of the events whose epoch their detection flagged (the
    time-locked event's ``eventflag``, or ``reject.rejmanual``, as ERPLAB's
    averager reads them)."""
    mat = loadmat(path)
    # an EEG struct, or (newer EEGLAB) its fields at the top level
    eeg: Any = mat["EEG"] if "EEG" in mat else SimpleNamespace(**mat)
    info = np.atleast_1d(eeg.EVENTLIST.eventinfo)
    rejmanual = np.atleast_1d(getattr(eeg.reject, "rejmanual", np.array([])))
    epochs = np.atleast_1d(eeg.epoch)
    flagged_epochs = set()
    for k, ep in enumerate(epochs):
        lats = np.atleast_1d(ep.eventlatency)
        flags = np.atleast_1d(getattr(ep, "eventflag", np.zeros(len(lats))))
        lock = [i for i, lat in enumerate(lats) if float(np.squeeze(lat)) == 0.0]
        flag = int(np.squeeze(flags[lock[0]])) if lock else 0
        if flag > 0 or (k < rejmanual.size and rejmanual[k]):
            flagged_epochs.add(k + 1)
    bins, flagged = {}, set()
    for ev in info:
        bini = np.atleast_1d(ev.bini)
        bepoch = int(np.squeeze(ev.bepoch))
        if not bini.size or int(bini[0]) <= 0:
            continue  # not binned (an event binned but not epoched stays)
        at = float(ev.spoint) - 1  # ERPLAB counts from 1
        bins[at] = int(bini[0])
        if bepoch > 0 and bepoch in flagged_epochs:
            flagged.add(at)
    return bins, flagged


def matched(positions: list[float], keys: Any, tol: float = 0.01) -> list[float | None]:
    """For each position (samples), the key within ``tol`` of it, or None
    (their event list keeps positions in single precision)."""
    ordered = np.sort(np.fromiter(keys, dtype=float))
    out: list[float | None] = []
    for p in positions:
        k = int(np.searchsorted(ordered, p))
        near = [float(ordered[j]) for j in (k - 1, k) if 0 <= j < ordered.size]
        best = min(near, key=lambda v: abs(v - p), default=None)
        out.append(best if best is not None and abs(best - p) <= tol else None)
    return out


def their_erp(
    path: Path, channel: str, bin_number: int
) -> tuple[np.ndarray, np.ndarray]:
    """An ERPLAB ``.erp``'s waveform (µV) at ``channel`` for ``bin_number``
    (from 1), and its times (s)."""
    erp = loadmat(path)["ERP"]
    labels = [str(c.labels).strip() for c in np.atleast_1d(erp.chanlocs)]
    data = np.asarray(erp.bindata, dtype=float)
    data = data.reshape(data.shape[0], data.shape[1], -1)
    return data[labels.index(channel), :, bin_number - 1], np.asarray(erp.times) / 1000


def their_scores(path: Path) -> dict[str, float]:
    """ERPLAB's measurement file (wide: a header line, then the value and the
    ERP set's name, which starts with the subject)."""
    out = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines()[1:]:
        cells = [c.strip() for c in line.split("\t") if c.strip()]
        if len(cells) >= 2:
            out[cells[-1].split("_")[0]] = float(cells[0])
    return out


# --- MeegXer's pipelines ---------------------------------------------------------


def part1_pipeline(keep: list[str]) -> dict[str, Any]:
    from meegxer.core.manifest import SPEC_VERSION

    return {"spec_version": SPEC_VERSION, "nodes": [
        {"id": "input", "node": "meegxer.core.file"},
        {"id": "rs1", "node": "meegxer.nodes.resample", "params": {"sfreq": SFREQ}},
        {"id": "ref1", "node": "meegxer.nodes.rereference",
         "params": {"mode": "channels", "channels": "P9,P10", "exclude_bads": False}},
        {"id": "pick1", "node": "meegxer.nodes.pick_channels",
         "params": {"keep_labels": ",".join(keep)}},
        {"id": "hp1", "node": "meegxer.nodes.iir_filter_zerophase",
         "params": {"kind": "highpass", "low": 0.1, "order": 1}},
    ]}  # fmt: skip


def part2_pipeline(components: list[int]) -> dict[str, Any]:
    from meegxer.core.manifest import SPEC_VERSION

    return {"spec_version": SPEC_VERSION, "nodes": [
        {"id": "input", "node": "meegxer.core.file"},
        {"id": "rc1", "node": "meegxer.nodes.remove_components",
         "params": {"components": ", ".join(map(str, components))}},
        {"id": "interp1", "node": "meegxer.nodes.interpolate_bads"},
        {"id": "ep1", "node": "meegxer.nodes.epochs",
         "params": {"events": "deviant,standard", "tmin": TMIN, "tmax": TMAX,
                    "baseline": "pre-stimulus"}},
    ]}  # fmt: skip


def level_b_pipeline(keep: list[str]) -> dict[str, Any]:
    """Part 1's steps, then ICA (eye components only), the Amplitude detector
    and Epochs (rejecting what it marks BAD)."""
    pipeline = part1_pipeline(keep)
    pick = next(n for n in pipeline["nodes"] if n["id"] == "pick1")
    pick["params"]["keep_eog"] = True  # the EOG electrodes, typed EOG here
    pipeline["nodes"] += [
        {"id": "ica1", "node": "meegxer.nodes.ica", "params": dict(EYE_ONLY)},
        {"id": "amp1", "node": "meegxer.nodes.detect_amplitude"},
        {"id": "ep1", "node": "meegxer.nodes.epochs",
         "params": {"events": "deviant,standard", "tmin": TMIN, "tmax": TMAX,
                    "baseline": "pre-stimulus", "reject": "BAD"}},
    ]  # fmt: skip
    return pipeline


def published_ci(level: float = 0.95) -> tuple[float, float]:
    """The t-based confidence interval of the published mean, from its SD and
    N (the paper reports no interval)."""
    from scipy.stats import t

    n = PUBLISHED["n"]
    half = float(t.ppf(0.5 + level / 2, n - 1)) * PUBLISHED["sd"] / n**0.5
    return PUBLISHED["mean"] - half, PUBLISHED["mean"] + half


def bins_by_rule(codes: list[int]) -> list[int]:
    """ERP CORE's bin descriptor (``BDF_MMN.txt``): bin 1 a deviant (70),
    bin 2 a standard (80) right after a standard; 0 otherwise."""
    out = []
    for k, code in enumerate(codes):
        if code == DEVIANT:
            out.append(1)
        elif code == STANDARD and k > 0 and codes[k - 1] == STANDARD:
            out.append(2)
        else:
            out.append(0)
    return out


def code(description: str) -> int:
    try:
        return int(float(description))
    except ValueError:
        return -99  # boundary and other text events, as ERPLAB's eventlist


@dataclass
class Subject:
    name: str
    part1: dict[str, float] = field(default_factory=dict)
    part2: dict[str, float] = field(default_factory=dict)
    score: float = float("nan")
    theirs: float = float("nan")
    notes: list[str] = field(default_factory=list)
    level_b: dict[str, float] = field(default_factory=dict)


def relative(got: np.ndarray, ref: np.ndarray) -> float:
    """RMS of the difference over the RMS of the reference."""
    scale = float(np.sqrt(np.mean(ref**2))) or 1.0
    return float(np.sqrt(np.mean((got - ref) ** 2))) / scale


def run_part1(folder: Path, s: str, sub: Subject) -> None:
    import mne

    from meegxer.api import run

    ref_path = folder / s / f"{s}_MMN_ds_reref_ucbip_hpfilt.set"
    ref = mne.io.read_raw_eeglab(ref_path, preload=True, verbose="error")
    keep = [c for c in ref.ch_names if not c.startswith("(")]  # their 31
    raw = mne.io.read_raw_eeglab(folder / s / f"{s}_MMN.set", preload=True,
                                 verbose="error")  # fmt: skip
    raw.set_channel_types(dict.fromkeys(raw.ch_names, "eeg"))  # all re-referenced
    raw.set_annotations(None)  # the events are not needed here
    out = run(part1_pipeline(keep), raw)
    n = min(out.n_times, ref.n_times)
    got = out.get_data(picks=keep)[:, :n]
    want = ref.get_data(picks=keep)[:, :n]
    # The ends differ: the resamplers treat the first and last samples
    # differently, and the zero-phase filters pad differently (SciPy's
    # sosfiltfilt 3 x (2 x sections + 1) samples, MATLAB's filtfilt 3 x
    # order); a 0.1 Hz high-pass spreads that over seconds. The interior is
    # compared, and how long each end takes to settle is reported.
    edge = min(int(EDGE * SFREQ), n // 4)
    inner = slice(edge, n - edge)
    sub.part1 = {"relative": relative(got[:, inner], want[:, inner]),
                 "max_uv": float(np.abs(got - want)[:, inner].max() * 1e6),
                 "settle_s": settling(np.abs(got - want).max(axis=0), SFREQ),
                 "samples": float(abs(out.n_times - ref.n_times))}  # fmt: skip


def settling(diff: np.ndarray, sfreq: float, below: float = SETTLED) -> float:
    """How long ``diff`` takes to stay ``below`` from either end (s; the
    longer of the two)."""
    over = np.flatnonzero(diff >= below)
    half = diff.size // 2
    start, end = over[over < half], over[over >= half]
    first = int(start[-1]) + 1 if start.size else 0
    last = diff.size - int(end[0]) if end.size else 0
    return max(first, last) / sfreq


def run_part2(
    folder: Path, s: str, sub: Subject, components: list[int], bad: list[int],
    measure: Measure,
) -> None:  # fmt: skip
    import mne

    from meegxer.api import run

    base = folder / s / f"{s}_MMN_ds_reref_ucbip_hpfilt"
    raw = mne.io.read_raw_eeglab(f"{base}_ica_weighted.set", preload=True,
                                 verbose="error")  # fmt: skip
    ica = mne.preprocessing.read_ica_eeglab(f"{base}_ica_weighted.set", verbose="error")
    raw.set_channel_types({c: "eog" for c in raw.ch_names if c in EOG})
    raw.info["bads"] = [raw.ch_names[k - 1] for k in bad]
    # their bins and flags, and the bins by their rule, on the same events
    theirs, flagged = their_bins_and_flags(
        Path(f"{base}_ica_corr_cbip_elist_bins_epoch_interp_ar.set")
    )
    ann = raw.annotations
    sfreq = raw.info["sfreq"]
    positions = [float(o) * sfreq for o in ann.onset]  # fractional after resampling
    keys = matched(positions, theirs)
    rule = bins_by_rule([code(d) for d in ann.description])
    mismatch = sum(1 for key, b in zip(keys, rule, strict=True)
                   if b != (theirs.get(key, 0) if key is not None else 0))  # fmt: skip
    mismatch += len(set(theirs) - set(keys))
    if mismatch:
        sub.notes.append(f"{mismatch} events binned differently from their event list")
    labels = []
    for key, b in zip(keys, rule, strict=True):
        name = {1: "deviant", 2: "standard"}.get(b, "other")
        labels.append(f"flagged {name}" if key in flagged else name)
    # EEGLAB's epoch (epoch.m) time-locks each epoch to the sample at or
    # before its event, floor(latency); MeegXer to the nearest sample. Their
    # resampling left the events between samples, so they are put where
    # EEGLAB cut (their choice, as the components and the flags). MNE keeps
    # onsets to the microsecond (about 1e-4 sample here): the positions are
    # rounded to 1e-3 sample before the floor.
    locked = [math.floor(round(p, 3)) / sfreq for p in positions]
    raw.set_annotations(mne.Annotations(locked, ann.duration, labels))
    pipeline = part2_pipeline(components)
    # after the components are removed: their ..._ica_corr.set
    corr = run(pipeline, raw.copy(), ica=ica, output="rc1")
    ref = mne.io.read_raw_eeglab(f"{base}_ica_corr.set", preload=True, verbose="error")
    common = [c for c in ref.ch_names if c in corr.ch_names]
    sub.part2["ica_corr"] = relative(corr.get_data(picks=common),
                                     ref.get_data(picks=common))  # fmt: skip
    epochs = run(pipeline, raw, ica=ica, output="ep1")
    channel = ref.ch_names[measure.channel - 1]
    erps = {k: epochs[k].average(picks=[channel]).data[0] * 1e6
            for k in ("deviant", "standard")}  # fmt: skip
    diff = erps["deviant"] - erps["standard"]
    times = epochs.times
    sub.part2["n_deviant"] = float(len(epochs["deviant"]))
    sub.part2["n_standard"] = float(len(epochs["standard"]))
    sub.score = mean_amplitude(diff, times, measure.window, measure.baseline)
    erp_path = folder / s / f"{s}_MMN_erp_ar_diff_waves.erp"
    if erp_path.exists():
        wave, their_times = their_erp(erp_path, channel, 3)
        n = min(len(wave), len(diff))
        assert np.allclose(times[:n], their_times[:n], atol=1e-6), "epoch times differ"
        sub.part2["erp_max_uv"] = float(np.abs(diff[:n] - wave[:n]).max())


def run_level_b(folder: Path, s: str, sub: Subject, measure: Measure) -> None:
    import mne

    from meegxer.api import run

    raw = mne.io.read_raw_eeglab(folder / s / f"{s}_MMN.set", preload=True,
                                 verbose="error")  # fmt: skip
    raw.set_channel_types({c: "eog" for c in raw.ch_names if c in EOG})
    raw.set_montage("colin27_1005", match_case=False, on_missing="ignore")
    keep = [c for c in raw.ch_names if c not in ("P9", "P10")]  # their 31
    ann = raw.annotations
    names = {1: "deviant", 2: "standard"}
    rule = bins_by_rule([code(d) for d in ann.description])
    labels = [names.get(b, "other") for b in rule]
    raw.set_annotations(mne.Annotations(ann.onset, ann.duration, labels))
    epochs = run(level_b_pipeline(keep), raw, output="ep1")
    channel = keep[measure.channel - 1]
    erps = {k: epochs[k].average(picks=[channel]).data[0] * 1e6
            for k in ("deviant", "standard")}  # fmt: skip
    diff = erps["deviant"] - erps["standard"]
    sub.level_b = {
        "score": mean_amplitude(diff, epochs.times, measure.window, measure.baseline),
        "n_deviant": float(len(epochs["deviant"])),
        "n_standard": float(len(epochs["standard"])),
        "binned_deviant": float(rule.count(1)),
        "binned_standard": float(rule.count(2)),
    }


def mean_amplitude(
    wave: np.ndarray, times: np.ndarray, window: tuple[float, float],
    baseline: tuple[float, float],
) -> float:  # fmt: skip
    """ERPLAB's ``meanbl`` (``pop_geterpvalues`` with ``'Baseline'``): the mean
    over the window less the mean over the baseline, each from the sample
    nearest its start to the one nearest its end, both included."""

    def mean(a: float, b: float) -> float:
        first = int(np.argmin(np.abs(times - a)))
        last = int(np.argmin(np.abs(times - b)))
        return float(wave[first : last + 1].mean())

    return mean(*window) - mean(*baseline)


# --- the report -------------------------------------------------------------------


def group(scores: list[float]) -> dict[str, float]:
    x = np.asarray([v for v in scores if np.isfinite(v)])
    sd = float(x.std(ddof=1)) if x.size > 1 else float("nan")
    return {"mean": float(x.mean()) if x.size else float("nan"), "sd": sd,
            "dz": float(abs(x.mean()) / sd) if x.size > 1 else float("nan"),
            "n": float(x.size)}  # fmt: skip


def report(subjects: list[Subject], measure: Measure) -> str:
    lines = [
        "# ERP CORE replication: MMN",
        "",
        f"Data and materials: {CREDIT}; GitHub `lucklab/ERP_CORE` at `{COMMIT[:7]}`.",
        "",
        f"Score: mean amplitude of deviants minus standards at channel "
        f"{measure.channel}, {measure.window[0] * 1000:g} to "
        f"{measure.window[1] * 1000:g} ms, less the mean from "
        f"{measure.baseline[0] * 1000:g} to {measure.baseline[1] * 1000:g} ms.",
    ]
    if any(s.part2 for s in subjects):
        lines += level_a_lines(subjects)
    if any(s.level_b for s in subjects):
        lines += level_b_lines(subjects)
    return "\n".join(lines) + "\n"


def published_row() -> str:
    p = PUBLISHED
    return (f"| Published (Table 3) | {p['mean']:.2f} | {p['sd']:.2f} | "
            f"{p['dz']:.2f} | {p['n']} |")  # fmt: skip


def level_a_lines(subjects: list[Subject]) -> list[str]:
    ours = group([s.score for s in subjects])
    theirs = group([s.theirs for s in subjects])
    lines = [
        "",
        "## Level A: ERP CORE's own steps",
        "",
        "| Subject | Part 1: rel. RMS | Part 1: max µV | Part 1: ends settle (s) | "
        "ICA removed: rel. RMS | ERP max µV | Deviants | Standards | MeegXer µV | "
        "ERP CORE µV | Δ µV | Notes |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in subjects:
        lines.append(
            f"| {s.name} | {s.part1.get('relative', float('nan')):.2e} | "
            f"{s.part1.get('max_uv', float('nan')):.3f} | "
            f"{s.part1.get('settle_s', float('nan')):.1f} | "
            f"{s.part2.get('ica_corr', float('nan')):.2e} | "
            f"{s.part2.get('erp_max_uv', float('nan')):.4f} | "
            f"{s.part2.get('n_deviant', float('nan')):.0f} | "
            f"{s.part2.get('n_standard', float('nan')):.0f} | {s.score:.3f} | "
            f"{s.theirs:.3f} | {s.score - s.theirs:+.4f} | {'; '.join(s.notes)} |"
        )
    deltas = np.asarray([s.score - s.theirs for s in subjects])
    deltas = deltas[np.isfinite(deltas)]
    largest = float(np.abs(deltas).max()) if deltas.size else float("nan")
    lines += [
        "",
        "| Group | Mean µV | SD | d_z | N |",
        "|---|---|---|---|---|",
        f"| MeegXer | {ours['mean']:.3f} | {ours['sd']:.3f} | {ours['dz']:.2f} | "
        f"{ours['n']:.0f} |",
        f"| ERP CORE's scores | {theirs['mean']:.3f} | {theirs['sd']:.3f} | "
        f"{theirs['dz']:.2f} | {theirs['n']:.0f} |",
        published_row(),
        "",
        f"Largest per-subject difference: {largest:.4f} µV.",
        "",
        f"Part 1 is compared from {EDGE:g} s after the start to {EDGE:g} s "
        "before the end (a quarter of a shorter recording); its ends settle "
        f"once the difference stays below {SETTLED * 1e6:g} µV.",
    ]
    return lines


def level_b_lines(subjects: list[Subject]) -> list[str]:
    nan = float("nan")
    ours = group([s.level_b.get("score", nan) for s in subjects])
    low, high = published_ci()
    inside = low <= ours["mean"] <= high
    lines = [
        "",
        "## Level B: MeegXer's automatic pipeline",
        "",
        "| Subject | Deviants (of binned) | Standards (of binned) | MeegXer µV | "
        "ERP CORE µV |",
        "|---|---|---|---|---|",
    ]
    for s in subjects:
        b = s.level_b
        if not b:
            continue
        lines.append(
            f"| {s.name} | {b['n_deviant']:.0f} ({b['binned_deviant']:.0f}) | "
            f"{b['n_standard']:.0f} ({b['binned_standard']:.0f}) | "
            f"{b['score']:.3f} | {s.theirs:.3f} |"
        )
    lines += [
        "",
        "| Group | Mean µV | SD | d_z | N |",
        "|---|---|---|---|---|",
        f"| MeegXer, level B | {ours['mean']:.3f} | {ours['sd']:.3f} | "
        f"{ours['dz']:.2f} | {ours['n']:.0f} |",
        published_row(),
        "",
        f"95% CI of the published mean (t-based, from its SD and N; the paper "
        f"gives none): [{low:.2f}, {high:.2f}] µV. MeegXer's mean "
        f"{ours['mean']:.2f} µV: **{'within' if inside else 'outside'}** "
        f"({'pass' if inside else 'fail'}).",
    ]
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument(
        "--data", type=Path, help="the extracted MMN folder (1 … 40 in it)"
    )
    where.add_argument("--fetch", action="store_true", help="download it from OSF")
    parser.add_argument("--cache", type=Path, default=Path.home() / ".cache" / "meegxer"
                        / "erp-core", help="where the downloads are kept")  # fmt: skip
    parser.add_argument("--subjects", default="", help="e.g. 1,2,3 (default: theirs)")
    parser.add_argument("--no-part1", action="store_true", help="skip raw to high-pass")
    parser.add_argument("--level", choices=("A", "B", "both"), default="both",
                        help="A: their own steps; B: MeegXer's automatic "
                        "pipeline (default: both)")  # fmt: skip
    parser.add_argument("-o", "--out", type=Path, help="write the report here")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # a console without µ or Δ
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="replace")
    found = materials(args.cache)
    measure = measure_of(found["measure"])
    components = components_of(found["components"])
    interpolated = interpolated_of(found["interpolate"])
    names = [s for s in args.subjects.split(",") if s] or list(measure.subjects)
    folder = args.data or fetch_data(args.cache, names, args.level, not args.no_part1)
    scores_file = folder / PROCESSING.split("/", 1)[1] / "ERP_Measurements" / \
        "Mean_Amplitude_Diff_Waves_MMN.txt"  # fmt: skip
    theirs = their_scores(scores_file) if scores_file.exists() else {}
    subjects = []
    for s in names:
        sub = Subject(s, theirs=theirs.get(s, float("nan")))
        print(f"subject {s} …", file=sys.stderr)
        if args.level in ("A", "both"):
            if not args.no_part1:
                run_part1(folder, s, sub)
            run_part2(folder, s, sub, components[s], interpolated.get(s, []), measure)
        if args.level in ("B", "both"):
            run_level_b(folder, s, sub, measure)
        subjects.append(sub)
    text = report(subjects, measure)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
