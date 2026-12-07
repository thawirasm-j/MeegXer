"""ERP CORE replication (M12.3): all seven components (MMN, P3, N400,
N170, N2pc, LRP and ERN), at levels A and B.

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

``--component`` picks the component (``COMPONENTS``; default MMN):

- **MMN** (passive auditory oddball): deviants (70) minus standards (an 80
  after an 80), at FCz, 125 to 225 ms; published -1.86 µV (SD 1.22, d_z
  1.52, N 39).
- **P3** (active visual oddball): rare letters (11, 22, 33, 44, 55) minus
  frequent ones (the other letters, 11 to 55), each followed by a correct
  response (201) 200 to 1000 ms later, at Pz, 300 to 600 ms; published
  6.29 µV (SD 3.39, d_z 1.86, N 34). Their script 1 first moves the letters
  26 ms later (the display's delay; ``pop_erplabShiftEventCodes``, to the
  sample before: 26 samples at 1024 Hz); level B does the same to the input
  (by decision: a fact of their recording, not a processing step).
- **N400** (word pairs): unrelated target words (221, 222) minus related
  ones (211, 212), each followed by a correct response (201) 200 to 1500 ms
  later, at CPz, 300 to 500 ms; published -7.61 µV (SD 3.27, d_z 2.33,
  N 39). Their script 1 moves the words (primes 111 to 122 and targets)
  26 ms later, as the P3's letters, and level B does the same.
- **N170** (faces and cars): faces (1 to 40) minus cars (41 to 80), each
  followed by a correct response (201) 200 to 1000 ms later, at PO8, 110 to
  150 ms; published -3.37 µV (SD 2.71, d_z 1.24, N 37). Their four bins
  (scrambled faces 101 to 140, scrambled cars 141 to 180) are checked; the
  difference wave is their bin 5. Every stimulus is shifted 26 ms, as above,
  and the reference is the mean of all 33 recorded channels (their
  ``avgchan(1:33)``: the EOG electrodes included, and re-referenced) instead
  of P9 and P10, which are left out afterwards as for the others.
- **N2pc** (visual search): targets on the left (111, 112, 211, 212) and on
  the right (121, 122, 221, 222), each followed by a correct response (201)
  200 to 1000 ms later; the score contralateral minus ipsilateral at PO7 and
  PO8, the mean of both sides (their ``N2pc_Diff_Wave.txt``:
  ``((b1@RH+b2@LH)/2 - (b1@LH+b2@RH)/2)``; their ERP channel ``PO7/PO8``),
  200 to 275 ms; published -1.14 µV (SD 1.15, d_z 1.00, N 35). Every
  stimulus is shifted 26 ms.
- **LRP** (flankers), response-locked: correct left-hand responses (111
  after the target 11, 121 after 21) and right-hand ones (212 after 12, 222
  after 22), 200 to 1000 ms after the target; the score contralateral minus
  ipsilateral to the hand at C3 and C4, as the N2pc's, -100 to 0 ms;
  epochs -800 to 200 ms, baseline -800 to -600 ms (their ``pop_epochbin``);
  published -2.40 µV (SD 0.94, d_z 2.56, N 37). The targets are shifted
  26 ms, the responses not.
- **ERN** (the same flankers recordings), response-locked: incorrect
  responses (211, 112, 221, 122) minus correct ones (111, 212, 121, 222),
  200 to 1000 ms after a target, at FCz, 0 to 100 ms; epochs -600 to 400
  ms, baseline -400 to -200 ms; published -9.26 µV (SD 5.90, d_z 1.57, N
  36). The targets are shifted, as for the LRP.

The values are the paper's Table 3 (mean amplitude of the difference wave),
with N from its Table 1; the window and channel are read from their
measurement script.

ERP CORE's materials are CC BY-SA 4.0 ("ERP CORE by Emily S. Kappenman and
Steven J. Luck"); nothing of theirs is in this repository. This tool fetches
them when it runs:

- their spreadsheets and scripts from GitHub, at the pinned commit
  (``lucklab/ERP_CORE`` ``c18b43d``): which components, which channels, the
  subjects measured, the window and the channel;
- their data from OSF (``https://doi.org/10.18115/D5JW4R``; each ERP is one of
  the project's components: the MMN ``5q4xs``, the P3 ``etdkz``, the N400
  ``29xpq``, the N170 ``pfde9``, the N2pc ``yefrq``, the LRP ``28e6c``, the
  ERN ``q6gwp``): from its folder *… All Data and Scripts*, ``--fetch``
  downloads, through OSF's API, only the files the run reads (each subject's,
  100 to 180 MB, and their scores; not the whole folder) into ``--cache``,
  once. Or download that folder yourself and give ``--data`` the folder with
  the subject folders ``1`` … ``40`` and ``EEG_ERP_Processing`` in it. A
  subject's ERP file missing there (the N170's subject 3) is noted, and the
  rest compared.

::

    uv run python tools/erpcore_replication.py --fetch -o erpcore-mmn.md
    uv run python tools/erpcore_replication.py --component P3 --fetch -o erpcore-p3.md
    uv run python tools/erpcore_replication.py --component N400 --fetch -o n400.md
    uv run python tools/erpcore_replication.py --data PATH/TO/MMN -o erpcore-mmn.md

``--level A`` or ``--level B`` runs one level (default: both).

**Level A** compares each step with theirs, in two parts (``N`` the subject,
``C`` the component; every component's but the MMN's files have
``_shifted`` after ``C``).

**Part 1** (raw to high-pass): ``N_C.set`` (1024 Hz) → Resample 256 Hz →
Re-reference to the mean of P9 and P10 (the N170: of all 33) → Pick
channels (their 31, without P9 and P10) → IIR filter (zero-phase),
high-pass 0.1 Hz, Butterworth order 1
(ERPLAB's "order 2" is the forward-backward order: ``butter(order / 2)``).
Compared with ``N_C_ds_reref_ucbip_hpfilt.set`` on those 31 channels, from
60 s after the start to 60 s before the end. The ends differ, and the report
says how long each takes to settle: the resamplers treat the first and last
samples differently, and the zero-phase filters pad differently (SciPy's
``sosfiltfilt`` 6 samples here, MATLAB's ``filtfilt`` 3), which the 0.1 Hz
high-pass spreads over seconds.

**Part 2** (their ICA weights to the score): ``…_hpfilt_ica_weighted.set``
(their decomposition: 31 components on channels 1-31) → Remove components
(their list) → Interpolate bad channels (their list; the EOG channels are not
used to interpolate, as ERP CORE's ``ignoreChannels``) → Epochs -200 to 800
ms, baseline -200 to 0 ms (the LRP's and ERN's: above), on their two bins (the
component's rule above), less the epochs their artifact detection flagged.
Their resampling left the events between samples; EEGLAB's ``epoch``
time-locks each epoch to the sample at or before its event (``floor``) where
MeegXer takes the nearest, so the events are put on EEGLAB's samples (their
choice, as the components and the flags). Their events are matched with
MeegXer's by position, within 0.01 sample. The ERPs are each bin's mean, the
difference wave bin 1 minus bin 2 (the N2pc and LRP: contralateral minus
ipsilateral), the score its mean amplitude over their window at their channel
(ERPLAB's ``meanbl``: the samples nearest the window's ends, both included,
less the mean over their baseline, -200 to 0 ms (the LRP's -800 to -600, the
ERN's -400 to -200), the same way, as their measurement script asks). Compared
with ``…_ica_corr.set`` (after the components are removed),
``N_C_erp_ar_diff_waves.erp`` (their ERPs) and
``Mean_Amplitude_Diff_Waves_C.txt`` (their scores), and the group mean, SD and
d_z with the paper's.

**Level B** (MeegXer's automatic pipeline, by decision): ``N_C.set`` with the
electrodes' positions from the 10-05 montage (as their script looks them up in
a 10-5 cap file) and the three EOG electrodes typed EOG (and the stimuli
shifted, as above) → part 1's steps (Resample 256 Hz, Re-reference as theirs,
Pick their 31, high-pass 0.1 Hz) → ICA (Picard, ICLabel; only the eye class
removed, at 0.9: the kind of component ERP CORE removed by eye; fitted and
classified on the chain's data, as a one-chain pipeline does, not on a 1
Hz-filtered copy as ERP CORE fitted theirs, by decision: ICLabel was trained
on 1-100 Hz average-referenced data, so it may miss some) → Amplitude detector
(its defaults) → Epochs as level A, leaving out those overlapping a BAD mark
(no channel is interpolated: the detector only proposes bad channels). The
same ERPs, score and subjects. It passes when MeegXer's group mean falls
within the 95% confidence interval of the published mean (the paper gives
none: it is computed from its mean, SD and N, t-based, by decision): MMN
[-2.26, -1.46] µV, P3 [5.11, 7.47] µV, N400 [-8.67, -6.55] µV,
N170 [-4.27, -2.47] µV, N2pc [-1.54, -0.74] µV, LRP [-2.71, -2.09] µV,
ERN [-11.26, -7.26] µV.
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
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from xml.etree import ElementTree

import numpy as np

COMMIT = "c18b43d70d791ca914d90410afe4ff06d6f7f429"
GITHUB = "https://raw.githubusercontent.com/lucklab/ERP_CORE/{commit}/{path}"
OSF_FILES = "https://api.osf.io/v2/nodes/{node}/files/osfstorage/"
OSF_DOWNLOAD = "https://files.osf.io/v1/resources/{node}/providers/osfstorage"
CREDIT = ("ERP CORE by Emily S. Kappenman and Steven J. Luck (CC BY-SA 4.0; "
          "Kappenman et al. 2021, NeuroImage 225:117465)")  # fmt: skip
MATERIALS = {
    "components": "{c}/EEG_ERP_Processing/ICA_Components_{c}.xlsx",
    "interpolate": "{c}/EEG_ERP_Processing/Interpolate_Channels_{c}.xlsx",
    "measure": "{c}/EEG_ERP_Processing/ERP_Measurements/12_Measure_ERPs.m",
    "bins": "{c}/EEG_ERP_Processing/BDF_{c}.txt",
    "license": "License.txt",
}
SFREQ = 256.0
EOG = ("HEOG_left", "HEOG_right", "VEOG_lower", "(uncorr) HEOG", "(uncorr) VEOG")
EYE_ONLY = {"reject_eye": True, "reject_muscle": False, "reject_heart": False,
            "reject_line_noise": False, "reject_channel_noise": False}  # fmt: skip
EDGE = 60.0  # s left out at each end when comparing part 1 (the ends differ)
SETTLED = 0.01e-6  # V: part 1's ends have settled once below this


def mmn_bins(codes: list[int], onsets: list[float]) -> list[int]:
    """``BDF_MMN.txt``: bin 1 a deviant (70), bin 2 a standard (80) right
    after a standard; 0 otherwise."""
    out = []
    for k, c in enumerate(codes):
        if c == 70:
            out.append(1)
        elif c == 80 and k > 0 and codes[k - 1] == 80:
            out.append(2)
        else:
            out.append(0)
    return out


def answered(codes: list[int], onsets: list[float], k: int, latest: float) -> bool:
    """Their bin descriptors' ``{t<200-latest>201}``: the next event is a
    correct response (201), 200 to ``latest`` ms later, both included."""
    if k + 1 >= len(codes) or codes[k + 1] != 201:
        return False
    gap = round((onsets[k + 1] - onsets[k]) * 1000, 6)  # ms, without float noise
    return 200 <= gap <= latest


P3_RARE = (11, 22, 33, 44, 55)  # the letter named for the block
P3_STIMULI = tuple(10 * a + b for a in range(1, 6) for b in range(1, 6))


def p3_bins(codes: list[int], onsets: list[float]) -> list[int]:
    """``BDF_P3.txt`` (``.{11;22;33;44;55}{t<200-1000>201}``): bin 1 a rare
    letter, bin 2 a frequent one, each followed by a correct response (201)
    200 to 1000 ms later, the next event; 0 otherwise."""
    out = []
    for k, c in enumerate(codes):
        if c in P3_STIMULI and answered(codes, onsets, k, 1000):
            out.append(1 if c in P3_RARE else 2)
        else:
            out.append(0)
    return out


N400_UNRELATED = (221, 222)  # target words (the second of a pair)
N400_RELATED = (211, 212)
N400_WORDS = (111, 112, 121, 122, 211, 212, 221, 222)  # primes and targets


def n400_bins(codes: list[int], onsets: list[float]) -> list[int]:
    """``BDF_N400.txt`` (``.{221;222}{t<200-1500>201}``): bin 1 an unrelated
    target word, bin 2 a related one (``{211;212}``), each followed by a
    correct response (201) 200 to 1500 ms later, the next event; 0 otherwise."""
    out = []
    for k, c in enumerate(codes):
        if c in N400_UNRELATED + N400_RELATED and answered(codes, onsets, k, 1500):
            out.append(1 if c in N400_UNRELATED else 2)
        else:
            out.append(0)
    return out


N170_SHIFTED = (*range(1, 81), *range(100, 181))  # every stimulus


def n170_bins(codes: list[int], onsets: list[float]) -> list[int]:
    """``BDF_N170.txt``: bin 1 a face (1 to 40), bin 2 a car (41 to 80), bin
    3 a scrambled face (101 to 140), bin 4 a scrambled car (141 to 180), each
    followed by a correct response (201) 200 to 1000 ms later, the next
    event; 0 otherwise. Bins 1 and 2 are compared (their ``b5 = b1 - b2``)."""
    ranges = ((1, 40), (41, 80), (101, 140), (141, 180))
    out = []
    for k, c in enumerate(codes):
        b = next((i for i, (lo, hi) in enumerate(ranges, 1) if lo <= c <= hi), 0)
        out.append(b if b and answered(codes, onsets, k, 1000) else 0)
    return out


N2PC_LEFT = (111, 112, 211, 212)  # the target on the left (blue 1xx, pink 2xx)
N2PC_RIGHT = (121, 122, 221, 222)


def n2pc_bins(codes: list[int], onsets: list[float]) -> list[int]:
    """``BDF_N2pc.txt``: bin 1 a target on the left, bin 2 on the right
    (either colour; their bins 3 to 6 split them by colour), each followed
    by a correct response (201) 200 to 1000 ms later, the next event; 0
    otherwise."""
    out = []
    for k, c in enumerate(codes):
        if c in N2PC_LEFT + N2PC_RIGHT and answered(codes, onsets, k, 1000):
            out.append(1 if c in N2PC_LEFT else 2)
        else:
            out.append(0)
    return out


def answers(codes: list[int], onsets: list[float], k: int, stimuli: tuple[int, ...]
            ) -> bool:  # fmt: skip
    """Their response-locked descriptors' ``{t<200-1000>stimuli}.``: the
    event before is one of ``stimuli``, 200 to 1000 ms earlier, both
    included."""
    if k == 0 or codes[k - 1] not in stimuli:
        return False
    gap = round((onsets[k] - onsets[k - 1]) * 1000, 6)  # ms, without float noise
    return 200 <= gap <= 1000


LRP_STIMULI = (11, 12, 21, 22)  # arrows: 1x compatible, 2x incompatible flankers


def lrp_bins(codes: list[int], onsets: list[float]) -> list[int]:
    """``BDF_LRP.txt`` bins 1 and 2 (response-locked): bin 1 a correct
    left-hand response (111 after a left-pointing target 11, 121 after 21),
    bin 2 a correct right-hand one (212 after 12, 222 after 22), each 200 to
    1000 ms after its target; 0 otherwise."""
    after = {111: (11, 1), 121: (21, 1), 212: (12, 2), 222: (22, 2)}
    out = []
    for k, c in enumerate(codes):
        stimulus, b = after.get(c, (0, 0))
        out.append(b if b and answers(codes, onsets, k, (stimulus,)) else 0)
    return out


ERN_INCORRECT = (211, 112, 221, 122)  # the other hand than the target asks
ERN_CORRECT = (111, 212, 121, 222)


def ern_bins(codes: list[int], onsets: list[float]) -> list[int]:
    """``BDF_ERN.txt`` bins 1 and 2 (response-locked): bin 1 an incorrect
    response (211, 112, 221, 122), bin 2 a correct one (111, 212, 121, 222),
    each 200 to 1000 ms after a target (11, 12, 21, 22), the event before; 0
    otherwise."""
    out = []
    for k, c in enumerate(codes):
        b = 1 if c in ERN_INCORRECT else 2 if c in ERN_CORRECT else 0
        out.append(b if b and answers(codes, onsets, k, LRP_STIMULI) else 0)
    return out


@dataclass(frozen=True)
class Component:
    """What differs between ERP CORE's components, as their scripts have it."""

    name: str  # their folder and file name: MMN, P3, N400
    node: str  # its OSF component (of project thsqg)
    bins: Callable[[list[int], list[float]], list[int]]  # their bin descriptor
    labels: tuple[str, str]  # bins 1 and 2 (compared), as MeegXer's events
    columns: tuple[str, str]  # their counts' headings
    difference: str  # bin 1 minus bin 2, in words
    published: dict[str, float]  # Table 3's mean amplitude (N: Table 1)
    shift: tuple[tuple[int, ...], float] | None = None  # codes moved, s later
    others: tuple[str, ...] = ()  # their further bins (3, ...), not compared
    reference: str = "P9,P10"  # their re-reference; "" the mean of all 33
    pair: tuple[str, str] | None = None  # lateralized: left channel, right
    epoch: tuple[float, float] = (-0.2, 0.8)  # s, their pop_epochbin
    baseline: tuple[float, float] = (-0.2, 0.0)  # s

    def label(self, b: int) -> str:
        """Bin ``b``'s event name (0: not binned)."""
        return (*self.labels, *self.others)[b - 1] if b else "other"

    @property
    def stem(self) -> str:
        """After ``N_``: the high-passed file's name."""
        shifted = "_shifted" if self.shift else ""
        return f"{self.name}{shifted}_ds_reref_ucbip_hpfilt"


COMPONENTS = {
    "MMN": Component("MMN", "5q4xs", mmn_bins, ("deviant", "standard"),
                     ("Deviants", "Standards"), "deviants minus standards",
                     {"mean": -1.86, "sd": 1.22, "dz": 1.52, "n": 39}),
    # their script 1 shifts the stimulus codes 26 ms later (the display's
    # delay; pop_erplabShiftEventCodes, rounding earlier)
    "P3": Component("P3", "etdkz", p3_bins, ("rare", "frequent"),
                    ("Rare", "Frequent"), "rare minus frequent",
                    {"mean": 6.29, "sd": 3.39, "dz": 1.86, "n": 34},
                    shift=(P3_STIMULI, 0.026)),
    # the same shift, of the primes and the targets
    "N400": Component("N400", "29xpq", n400_bins, ("unrelated", "related"),
                      ("Unrelated", "Related"), "unrelated minus related",
                      {"mean": -7.61, "sd": 3.27, "dz": 2.33, "n": 39},
                      shift=(N400_WORDS, 0.026)),
    # the average reference of all 33 recorded channels; faces minus cars
    "N170": Component("N170", "pfde9", n170_bins, ("face", "car"),
                      ("Faces", "Cars"), "faces minus cars",
                      {"mean": -3.37, "sd": 2.71, "dz": 1.24, "n": 37},
                      shift=(N170_SHIFTED, 0.026),
                      others=("scrambled face", "scrambled car"), reference=""),
    # contralateral minus ipsilateral at PO7 and PO8 (their N2pc_Diff_Wave.txt:
    # LH channel 9 with RH channel 26); their measured channel 9 is the pair's
    "N2pc": Component("N2pc", "yefrq", n2pc_bins, ("left", "right"),
                      ("Left", "Right"), "contralateral minus ipsilateral",
                      {"mean": -1.14, "sd": 1.15, "dz": 1.00, "n": 35},
                      shift=(N2PC_LEFT + N2PC_RIGHT, 0.026), pair=("PO7", "PO8")),
    # response-locked; contralateral minus ipsilateral to the responding hand
    # at C3 and C4 (their LRP_Diff_Wave.txt; measured channel 5, C3/C4)
    "LRP": Component("LRP", "28e6c", lrp_bins, ("left hand", "right hand"),
                     ("Left", "Right"), "contralateral minus ipsilateral",
                     {"mean": -2.40, "sd": 0.94, "dz": 2.56, "n": 37},
                     shift=(LRP_STIMULI, 0.026), pair=("C3", "C4"),
                     epoch=(-0.8, 0.2), baseline=(-0.8, -0.6)),
    # response-locked; incorrect minus correct at FCz (their bin 7, b1 - b2)
    "ERN": Component("ERN", "q6gwp", ern_bins, ("incorrect", "correct"),
                     ("Incorrect", "Correct"), "incorrect minus correct",
                     {"mean": -9.26, "sd": 5.90, "dz": 1.57, "n": 36},
                     shift=(LRP_STIMULI, 0.026),
                     epoch=(-0.6, 0.4), baseline=(-0.4, -0.2)),
}  # fmt: skip


# --- ERP CORE's materials ------------------------------------------------------


def fetch_text(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as reply:
        data: bytes = reply.read()
    return data


def materials(cache: Path, comp: Component, commit: str = COMMIT) -> dict[str, Path]:
    """A component's spreadsheets and scripts at ``commit``, fetched from
    GitHub once into ``cache``."""
    out = {}
    for key, pattern in MATERIALS.items():
        path = pattern.format(c=comp.name)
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


def osf_download(entry: dict[str, Any], to: Path, node: str) -> None:
    """One file of OSF component ``node`` into ``to``, unless it is there with
    OSF's size (through files.osf.io, by its storage path)."""
    size = entry["attributes"].get("size")
    if to.exists() and (size is None or to.stat().st_size == size):
        return
    to.parent.mkdir(parents=True, exist_ok=True)
    part = to.with_name(to.name + ".part")
    url = OSF_DOWNLOAD.format(node=node) + entry["attributes"]["path"]
    with urllib.request.urlopen(url, timeout=600) as r, part.open("wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    part.replace(to)


def subject_files(comp: Component, s: str, level: str, part1: bool) -> list[str]:
    """The files of subject ``s`` the levels read (each ``.set`` with its
    ``.fdt`` where OSF has one)."""
    raw, base = f"{s}_{comp.name}.set", f"{s}_{comp.stem}"
    names = []
    if level in ("A", "both"):
        if part1:
            names += [raw, f"{base}.set"]
        names += [f"{base}_ica_weighted.set", f"{base}_ica_corr.set",
                  f"{base}_ica_corr_cbip_elist_bins_epoch_interp_ar.set",
                  f"{s}_{comp.name}_erp_ar_diff_waves.erp"]  # fmt: skip
    if level in ("B", "both"):
        names.append(raw)
    return list(dict.fromkeys(names))


def scores_name(comp: Component) -> str:
    return f"Mean_Amplitude_Diff_Waves_{comp.name}.txt"


def fetch_data(
    cache: Path, comp: Component, subjects: list[str], level: str, part1: bool
) -> Path:
    """From the component's OSF folder *… All Data and Scripts*, into
    ``cache``, once: the files the run reads (each subject's, and their
    scores), not the whole folder (over 10 GB). The folder holding the
    subject folders."""
    root = cache / "osf" / comp.name
    top = OSF_FILES.format(node=comp.node)
    folder = osf_children(osf_child(top, rf"^{comp.name} All Data", "folder"))
    processing = osf_children(folder["EEG_ERP_Processing"])
    scores = osf_children(processing["ERP_Measurements"])
    name = scores_name(comp)
    osf_download(scores[name], root / "EEG_ERP_Processing" / "ERP_Measurements" / name,
                 comp.node)  # fmt: skip
    for s in subjects:
        if s not in folder:
            raise FileNotFoundError(f"OSF has no subject folder {s} in {comp.name}")
        files = osf_children(folder[s])
        wanted = []
        for n in subject_files(comp, s, level, part1):
            if n not in files and n.endswith(".erp"):
                # e.g. the N170's subject 3
                print(f"subject {s}: OSF has no {n} (ERPs not compared)", flush=True)
                continue
            if n not in files:
                raise FileNotFoundError(f"OSF has no {n} in {comp.name}/{s}")
            wanted.append(n)
            # a .set's data is in its .fdt; the _ar.set is read for its events only
            if n.endswith(".set") and not n.endswith("_ar.set") and \
                    n[:-4] + ".fdt" in files:  # fmt: skip
                wanted.append(n[:-4] + ".fdt")
        size = sum(int(files[n]["attributes"].get("size") or 0) for n in wanted)
        print(f"subject {s}: {len(wanted)} files from OSF ({size / 1e6:.0f} MB, "
              "skipped if already here)", file=sys.stderr)  # fmt: skip
        for n in wanted:
            osf_download(files[n], root / s / n, comp.node)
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
    diffbin: int = 3  # their difference wave's bin in the ERP set


def measure_of(path: Path) -> Measure:
    text = path.read_text(encoding="utf-8", errors="replace")
    subjects = re.search(r"SUB\s*=\s*\{([^}]*)\}", text)
    window = re.search(r"\ntimewindow\s*=\s*\[\s*(-?\d+)\s+(-?\d+)\s*\]", text)
    chan = re.search(r"\nchan\s*=\s*\[\s*(\d+)\s*\]", text)
    base = re.search(r"\nbaselinecorr\s*=\s*\[\s*(-?\d+)\s+(-?\d+)\s*\]", text)
    diffbin = re.search(r"\ndiffbin\s*=\s*\[\s*(\d+)\s*\]", text)
    if not (subjects and window and chan and base):
        raise ValueError(f"{path.name}: no SUB, timewindow, chan or baselinecorr "
                         "where expected")  # fmt: skip
    return Measure(tuple(re.findall(r"'(\d+)'", subjects.group(1))),
                   (int(window.group(1)) / 1000, int(window.group(2)) / 1000),
                   int(chan.group(1)),
                   (int(base.group(1)) / 1000, int(base.group(2)) / 1000),
                   int(diffbin.group(1)) if diffbin else 3)  # fmt: skip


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


def part1_pipeline(keep: list[str], reference: str = "P9,P10") -> dict[str, Any]:
    from meegxer.core.manifest import SPEC_VERSION

    return {"spec_version": SPEC_VERSION, "nodes": [
        {"id": "input", "node": "meegxer.core.file"},
        {"id": "rs1", "node": "meegxer.nodes.resample", "params": {"sfreq": SFREQ}},
        {"id": "ref1", "node": "meegxer.nodes.rereference",
         "params": {"mode": "channels", "channels": reference,
                    "exclude_bads": False}},
        {"id": "pick1", "node": "meegxer.nodes.pick_channels",
         "params": {"keep_labels": ",".join(keep)}},
        {"id": "hp1", "node": "meegxer.nodes.iir_filter_zerophase",
         "params": {"kind": "highpass", "low": 0.1, "order": 1}},
    ]}  # fmt: skip


def epoch_params(comp: Component) -> dict[str, Any]:
    """The Epochs strip's settings: their epoch and baseline
    (``pop_epochbin``), on the compared bins."""
    (tmin, tmax), (start, end) = comp.epoch, comp.baseline
    return {
        "events": ",".join(comp.labels),
        "tmin": tmin,
        "tmax": tmax,
        "baseline": "custom",
        "baseline_start": start,
        "baseline_end": end,
    }


def part2_pipeline(comp: Component, components: list[int]) -> dict[str, Any]:
    from meegxer.core.manifest import SPEC_VERSION

    return {"spec_version": SPEC_VERSION, "nodes": [
        {"id": "input", "node": "meegxer.core.file"},
        {"id": "rc1", "node": "meegxer.nodes.remove_components",
         "params": {"components": ", ".join(map(str, components))}},
        {"id": "interp1", "node": "meegxer.nodes.interpolate_bads"},
        {"id": "ep1", "node": "meegxer.nodes.epochs",
         "params": epoch_params(comp)},
    ]}  # fmt: skip


def level_b_pipeline(
    comp: Component, keep: list[str], reference: str = "P9,P10"
) -> dict[str, Any]:
    """Part 1's steps, then ICA (eye components only), the Amplitude detector
    and Epochs (rejecting what it marks BAD)."""
    pipeline = part1_pipeline(keep, reference)
    if not comp.reference:  # the mean of all 33: the EOG electrodes are in it
        ref = next(n for n in pipeline["nodes"] if n["id"] == "ref1")
        ref["channel_types"] = ["eeg", "eog"]  # and re-referenced, as theirs
    pick = next(n for n in pipeline["nodes"] if n["id"] == "pick1")
    pick["params"]["keep_eog"] = True  # the EOG electrodes, typed EOG here
    pipeline["nodes"] += [
        {"id": "ica1", "node": "meegxer.nodes.ica", "params": dict(EYE_ONLY)},
        {"id": "amp1", "node": "meegxer.nodes.detect_amplitude"},
        {"id": "ep1", "node": "meegxer.nodes.epochs",
         "params": {**epoch_params(comp), "reject": "BAD"}},
    ]  # fmt: skip
    return pipeline


def published_ci(comp: Component, level: float = 0.95) -> tuple[float, float]:
    """The t-based confidence interval of the published mean, from its SD and
    N (the paper reports no interval)."""
    from scipy.stats import t

    p = comp.published
    n = int(p["n"])
    half = float(t.ppf(0.5 + level / 2, n - 1)) * p["sd"] / n**0.5
    return p["mean"] - half, p["mean"] + half


def shifted(onsets: Any, codes: list[int], comp: Component, sfreq: float) -> Any:
    """The onsets with the component's stimulus codes moved later, by whole
    samples rounded earlier (their ``pop_erplabShiftEventCodes``)."""
    if comp.shift is None:
        return onsets
    moved, seconds = comp.shift
    by = math.floor(round(seconds * sfreq, 6)) / sfreq
    return np.asarray([o + by if c in moved else o for o, c in
                       zip(onsets, codes, strict=True)])  # fmt: skip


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


def run_part1(folder: Path, comp: Component, s: str, sub: Subject) -> None:
    import mne

    from meegxer.api import run

    ref_path = folder / s / f"{s}_{comp.stem}.set"
    ref = mne.io.read_raw_eeglab(ref_path, preload=True, verbose="error")
    keep = [c for c in ref.ch_names if not c.startswith("(")]  # their 31
    raw = mne.io.read_raw_eeglab(folder / s / f"{s}_{comp.name}.set", preload=True,
                                 verbose="error")  # fmt: skip
    raw.set_channel_types(dict.fromkeys(raw.ch_names, "eeg"))  # all re-referenced
    raw.set_annotations(None)  # the events are not needed here
    # their reference: P9 and P10, or the mean of all 33 recorded channels
    # (the N170: avgchan(1:33), the EOG electrodes included)
    out = run(part1_pipeline(keep, comp.reference or ",".join(raw.ch_names)), raw)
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
    folder: Path, comp: Component, s: str, sub: Subject, components: list[int],
    bad: list[int], measure: Measure,
) -> None:  # fmt: skip
    import mne

    from meegxer.api import run

    base = folder / s / f"{s}_{comp.stem}"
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
    rule = comp.bins([code(d) for d in ann.description], list(ann.onset))
    mismatch = sum(1 for key, b in zip(keys, rule, strict=True)
                   if b != (theirs.get(key, 0) if key is not None else 0))  # fmt: skip
    mismatch += len(set(theirs) - set(keys))
    if mismatch:
        sub.notes.append(f"{mismatch} events binned differently from their event list")
    labels = []
    for key, b in zip(keys, rule, strict=True):
        name = comp.label(b)
        labels.append(f"flagged {name}" if key in flagged else name)
    # EEGLAB's epoch (epoch.m) time-locks each epoch to the sample at or
    # before its event, floor(latency); MeegXer to the nearest sample. Their
    # resampling left the events between samples, so they are put where
    # EEGLAB cut (their choice, as the components and the flags). MNE keeps
    # onsets to the microsecond (about 1e-4 sample here): the positions are
    # rounded to 1e-3 sample before the floor.
    locked = [math.floor(round(p, 3)) / sfreq for p in positions]
    raw.set_annotations(mne.Annotations(locked, ann.duration, labels))
    pipeline = part2_pipeline(comp, components)
    # after the components are removed: their ..._ica_corr.set
    corr = run(pipeline, raw.copy(), ica=ica, output="rc1")
    ref = mne.io.read_raw_eeglab(f"{base}_ica_corr.set", preload=True, verbose="error")
    common = [c for c in ref.ch_names if c in corr.ch_names]
    sub.part2["ica_corr"] = relative(corr.get_data(picks=common),
                                     ref.get_data(picks=common))  # fmt: skip
    epochs = run(pipeline, raw, ica=ica, output="ep1")
    channel = ref.ch_names[measure.channel - 1]
    one, two = comp.labels
    diff = difference_wave(epochs, comp, channel)
    times = epochs.times
    sub.part2["n1"] = float(len(epochs[one]))
    sub.part2["n2"] = float(len(epochs[two]))
    sub.score = mean_amplitude(diff, times, measure.window, measure.baseline)
    erp_path = folder / s / f"{s}_{comp.name}_erp_ar_diff_waves.erp"
    if not erp_path.exists():
        sub.notes.append(f"no {erp_path.name}: their ERPs not compared")
    else:
        label = "/".join(comp.pair) if comp.pair else channel  # e.g. PO7/PO8
        wave, their_times = their_erp(erp_path, label, measure.diffbin)
        n = min(len(wave), len(diff))
        assert np.allclose(times[:n], their_times[:n], atol=1e-6), "epoch times differ"
        sub.part2["erp_max_uv"] = float(np.abs(diff[:n] - wave[:n]).max())


def run_level_b(
    folder: Path, comp: Component, s: str, sub: Subject, measure: Measure
) -> None:
    import mne

    from meegxer.api import run

    raw = mne.io.read_raw_eeglab(folder / s / f"{s}_{comp.name}.set", preload=True,
                                 verbose="error")  # fmt: skip
    raw.set_channel_types({c: "eog" for c in raw.ch_names if c in EOG})
    raw.set_montage("colin27_1005", match_case=False, on_missing="ignore")
    keep = [c for c in raw.ch_names if c not in ("P9", "P10")]  # their 31
    reference = comp.reference or ",".join(raw.ch_names)  # all 33, EOG included
    ann = raw.annotations
    codes = [code(d) for d in ann.description]
    # their display delay corrected on the input, as their script 1 does
    # (by decision: a fact of their recording, not a processing step)
    onsets = shifted(ann.onset, codes, comp, raw.info["sfreq"])
    rule = comp.bins(codes, list(onsets))
    labels = [comp.label(b) for b in rule]
    raw.set_annotations(mne.Annotations(onsets, ann.duration, labels))
    epochs = run(level_b_pipeline(comp, keep, reference), raw, output="ep1")
    channel = keep[measure.channel - 1]
    one, two = comp.labels
    diff = difference_wave(epochs, comp, channel)
    sub.level_b = {
        "score": mean_amplitude(diff, epochs.times, measure.window, measure.baseline),
        "n1": float(len(epochs[one])),
        "n2": float(len(epochs[two])),
        "binned1": float(rule.count(1)),
        "binned2": float(rule.count(2)),
    }


def difference_wave(epochs: Any, comp: Component, channel: str) -> np.ndarray:
    """Their difference wave at ``channel`` (µV): bin 1 minus bin 2 there, or
    for a lateralized component (``pair``: a left channel and its right
    homologue) contralateral minus ipsilateral to bin 1's side (left) and
    bin 2's (right), each the mean of the two bins (their
    ``((b1@RH+b2@LH)/2 - (b1@LH+b2@RH)/2)``)."""
    one, two = (epochs[label] for label in comp.labels)
    if comp.pair is None:
        wave = one.average(picks=[channel]).data[0] - two.average(
            picks=[channel]).data[0]  # fmt: skip
        return np.asarray(wave) * 1e6
    left, right = comp.pair
    a = one.average(picks=[left, right]).data  # targets on the left
    b = two.average(picks=[left, right]).data  # on the right
    contra = (a[1] + b[0]) / 2
    ipsi = (a[0] + b[1]) / 2
    return np.asarray(contra - ipsi) * 1e6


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


def report(subjects: list[Subject], measure: Measure, comp: Component) -> str:
    lines = [
        f"# ERP CORE replication: {comp.name}",
        "",
        f"Data and materials: {CREDIT}; GitHub `lucklab/ERP_CORE` at `{COMMIT[:7]}`.",
        "",
        f"Score: mean amplitude of {comp.difference} at channel "
        f"{measure.channel}, {measure.window[0] * 1000:g} to "
        f"{measure.window[1] * 1000:g} ms, less the mean from "
        f"{measure.baseline[0] * 1000:g} to {measure.baseline[1] * 1000:g} ms.",
    ]
    if any(s.part2 for s in subjects):
        lines += level_a_lines(subjects, comp)
    if any(s.level_b for s in subjects):
        lines += level_b_lines(subjects, comp)
    return "\n".join(lines) + "\n"


def published_row(comp: Component) -> str:
    p = comp.published
    return (f"| Published (Table 3; N, Table 1) | {p['mean']:.2f} | {p['sd']:.2f} | "
            f"{p['dz']:.2f} | {p['n']:.0f} |")  # fmt: skip


def level_a_lines(subjects: list[Subject], comp: Component) -> list[str]:
    ours = group([s.score for s in subjects])
    theirs = group([s.theirs for s in subjects])
    lines = [
        "",
        "## Level A: ERP CORE's own steps",
        "",
        "| Subject | Part 1: rel. RMS | Part 1: max µV | Part 1: ends settle (s) | "
        f"ICA removed: rel. RMS | ERP max µV | {comp.columns[0]} | "
        f"{comp.columns[1]} | MeegXer µV | ERP CORE µV | Δ µV | Notes |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in subjects:
        lines.append(
            f"| {s.name} | {s.part1.get('relative', float('nan')):.2e} | "
            f"{s.part1.get('max_uv', float('nan')):.3f} | "
            f"{s.part1.get('settle_s', float('nan')):.1f} | "
            f"{s.part2.get('ica_corr', float('nan')):.2e} | "
            f"{s.part2.get('erp_max_uv', float('nan')):.4f} | "
            f"{s.part2.get('n1', float('nan')):.0f} | "
            f"{s.part2.get('n2', float('nan')):.0f} | {s.score:.3f} | "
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
        published_row(comp),
        "",
        f"Largest per-subject difference: {largest:.4f} µV.",
        "",
        f"Part 1 is compared from {EDGE:g} s after the start to {EDGE:g} s "
        "before the end (a quarter of a shorter recording); its ends settle "
        f"once the difference stays below {SETTLED * 1e6:g} µV.",
    ]
    return lines


def level_b_lines(subjects: list[Subject], comp: Component) -> list[str]:
    nan = float("nan")
    ours = group([s.level_b.get("score", nan) for s in subjects])
    low, high = published_ci(comp)
    inside = low <= ours["mean"] <= high
    lines = [
        "",
        "## Level B: MeegXer's automatic pipeline",
        "",
        f"| Subject | {comp.columns[0]} (of binned) | {comp.columns[1]} (of binned) | "
        "MeegXer µV | ERP CORE µV |",
        "|---|---|---|---|---|",
    ]
    for s in subjects:
        b = s.level_b
        if not b:
            continue
        lines.append(
            f"| {s.name} | {b['n1']:.0f} ({b['binned1']:.0f}) | "
            f"{b['n2']:.0f} ({b['binned2']:.0f}) | "
            f"{b['score']:.3f} | {s.theirs:.3f} |"
        )
    lines += [
        "",
        "| Group | Mean µV | SD | d_z | N |",
        "|---|---|---|---|---|",
        f"| MeegXer, level B | {ours['mean']:.3f} | {ours['sd']:.3f} | "
        f"{ours['dz']:.2f} | {ours['n']:.0f} |",
        published_row(comp),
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
        "--data", type=Path, help="the component's extracted folder (1 … 40 in it)"
    )
    where.add_argument("--fetch", action="store_true", help="download it from OSF")
    parser.add_argument("--cache", type=Path, default=Path.home() / ".cache" / "meegxer"
                        / "erp-core", help="where the downloads are kept")  # fmt: skip
    parser.add_argument("--component", choices=tuple(COMPONENTS), default="MMN",
                        help="which ERP CORE component (default: MMN)")  # fmt: skip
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
    comp = COMPONENTS[args.component]
    found = materials(args.cache, comp)
    measure = measure_of(found["measure"])
    components = components_of(found["components"])
    interpolated = interpolated_of(found["interpolate"])
    names = [s for s in args.subjects.split(",") if s] or list(measure.subjects)
    folder = args.data or fetch_data(args.cache, comp, names, args.level,
                                     not args.no_part1)  # fmt: skip
    scores_file = folder / "EEG_ERP_Processing" / "ERP_Measurements" / scores_name(comp)
    theirs = their_scores(scores_file) if scores_file.exists() else {}
    subjects = []
    for s in names:
        sub = Subject(s, theirs=theirs.get(s, float("nan")))
        print(f"subject {s} …", file=sys.stderr)
        if args.level in ("A", "both"):
            if not args.no_part1:
                run_part1(folder, comp, s, sub)
            run_part2(folder, comp, s, sub, components[s], interpolated.get(s, []),
                      measure)  # fmt: skip
        if args.level in ("B", "both"):
            run_level_b(folder, comp, s, sub, measure)
        subjects.append(sub)
    text = report(subjects, measure, comp)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
