"""Resting-state replication (M12.3): eyes open and eyes closed, ds004148.

Wang, Duan, Dong, Ding & Lei (2022), "A test-retest resting, and cognitive
state EEG dataset during multiple subject-driven states", Scientific Data
9:566, doi:10.1038/s41597-022-01607-9; the data are OpenNeuro ds004148
(doi:10.18112/openneuro.ds004148.v1.0.0, CC0): 60 people, three sessions,
five minutes each of eyes open and eyes closed, 61 electrodes (FCz the
recording reference) at 500 Hz.

MeegXer runs the paper's stated steps on the raw recordings (their
"Preprocessing", in EEGLAB 2019): a zero-phase FIR band-pass, 0.3 to 45 Hz;
the average reference; for eyes open, ICA with ICLabel removing the eye
components (their only ICA; MeegXer's ICA strip, picard, eye components at
probability 0.9); then the power spectrum by Welch's method, 4-s segments
without overlap, in dB (10 log10 µV²/Hz), averaged over each band's bins:
delta 1-4, theta 4-8, alpha1 8-11, alpha2 11-13, beta1 13-20, beta2 20-30,
gamma 30-45 Hz, and alpha 8-13 Hz (each [low, high)). No channel was bad
and no epoch was rejected in their data, so neither step runs here.

The reference (decided 2026-12-17) is the paper's spectrum (the same
Welch settings and band means, computed with SciPy) of the authors' own
preprocessed files, shared in the dataset's derivatives
(``preprocessed_data/subNN_0S_EC.set``), after the paper's average
reference: those files skip it (still referenced to FCz) and the band-pass
(decided 2026-12-17: the reference applies the average reference, NumPy;
the band-pass does not change the 1-45 Hz bands' power). Their table of band powers per
person, ``Rhythm.mat``, is shown but not judged: it was not computed from
those files (its eyes-closed minus eyes-open alpha is about twice what
their files give) and the spectra it should average, ``PxSensor.mat``, are
truncated on OpenNeuro (``docs/RESTING_STATE.md``). It passes when, in
each session, at Fz, Cz and Pz:

- alpha is lower with eyes open than closed (paired t-test, p < 0.001; the
  paper: "The alpha power of eyes-open was significantly lower", p < 0.001);
- the group mean of eyes closed minus open falls within the 95% CI of the
  reference's (t-based, from its per-person values);
- per person, eyes closed minus open is within 1 dB of the reference's,
  for at least 95% of the people (MeegXer's tolerance, set before the full
  run; the absolute levels differ by about 3 dB, see ``docs/RESTING_STATE.md``);

and the topography of eyes-closed alpha (the group mean over the
electrodes both have) correlates with the reference's at r > 0.9.

Their table has 62 electrodes: FCz, the recording reference, restored
(EEGLAB's ``pop_reref`` with the reference added); MeegXer has no strip
that adds the reference back, so it averages over the 61 recorded ones,
and FCz is left out of the comparison.

    uv run python tools/resting_replication.py --fetch -o resting.md

``--fetch`` downloads each recording from OpenNeuro's public bucket (37 MB
each) and the authors' preprocessed file for it (74 MB), 360 of each in
all (``--keep`` keeps them in ``--cache``, else each is deleted once
measured), and their table; ``--data`` reads a local copy of the dataset
instead. Each recording's result is kept in ``--cache`` (``results/``), so
a run that stops continues where it stopped. Three of their files are
truncated on OpenNeuro (sub27_03_EO, sub28_01_EO, sub33_02_EO): the report
lists them, and those people are left out of that session's comparison.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import urllib.request
from collections.abc import Callable, Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

DATASET = "ds004148"
BUCKET = f"https://s3.amazonaws.com/openneuro.org/{DATASET}"
RHYTHM = "derivatives/preprocessed%20data/Rhythm.mat"
CHANLOCS = "derivatives/preprocessed%20data/chanlocs62.mat"
PREPROCESSED = "derivatives/preprocessed%20data/preprocessed_data"
SUBJECTS = tuple(f"{i:02d}" for i in range(1, 61))
SESSIONS = (1, 2, 3)
TASKS = {"EO": "eyesopen", "EC": "eyesclosed"}
STATE_INDEX = {"EO": 0, "EC": 1}  # their table's state axis: EO, EC, music, …
BANDS = {
    "delta": (1.0, 4.0),
    "theta": (4.0, 8.0),
    "alpha1": (8.0, 11.0),
    "alpha2": (11.0, 13.0),
    "beta1": (13.0, 20.0),
    "beta2": (20.0, 30.0),
    "gamma": (30.0, 45.0),
}
ALPHA = (8.0, 13.0)
SITES = ("Fz", "Cz", "Pz")
P_MAX = 0.001
R_MIN = 0.9
PERSON_DB = 1.0  # dB: a person's EC - EO within this of the reference's …
PERSON_SHARE = 0.95  # … for at least this share of the people
WINDOW = 296.0  # s: one window of 74 four-second segments (a recording is 300 s)
EYE_ONLY = {"reject_eye": True, "reject_muscle": False, "reject_heart": False,
            "reject_line_noise": False, "reject_channel_noise": False}  # fmt: skip
DB_UV = 120.0  # dB: 10 log10(V²/Hz) + 120 = 10 log10(µV²/Hz)


def recording(subject: str, session: int, state: str) -> str:
    """The recording's path in the dataset, without the extension."""
    return (f"sub-{subject}/ses-session{session}/eeg/sub-{subject}_ses-session"
            f"{session}_task-{TASKS[state]}_eeg")  # fmt: skip


def preprocessed(subject: str, session: int, state: str) -> str:
    """The authors' preprocessed file for the recording, in the dataset."""
    return f"{PREPROCESSED}/sub{subject}_0{session}_{state}.set"


def reference_bands(path: Path) -> dict[str, Any]:
    """The paper's average reference (NumPy, over the file's 61 electrodes;
    their shared files are still referenced to FCz) and then its spectrum
    of the authors' preprocessed file, with SciPy: Welch, 4-s segments
    without overlap (a symmetric Hamming window and no detrending, as
    MATLAB's ``pwelch``), 10 log10 µV²/Hz, band means."""
    import mne
    from scipy.signal import get_window, welch

    raw = mne.io.read_raw_eeglab(path, preload=True, verbose=False)
    sfreq = raw.info["sfreq"]
    n = round(4.0 * sfreq)
    x = raw.get_data() * 1e6
    x = x - x.mean(axis=0)  # the paper's average reference (decided 2026-12-17)
    freqs, psd = welch(x, sfreq, window=get_window(
        "hamming", n, fftbins=False), nperseg=n, noverlap=0, detrend=False)  # fmt: skip
    keep = (freqs >= 1.0) & (freqs <= 45.0)
    spectrum = 10 * np.log10(psd[:, keep])
    return {"channels": list(raw.ch_names), "bands": band_means(freqs[keep], spectrum)}


def pipeline(state: str, spectrum: Path, ica: Path | None) -> dict[str, Any]:
    """The paper's steps in MeegXer: band-pass, average reference, (eyes
    open) ICA removing eye components, Welch PSD in dB to a feature table."""
    from meegxer.core.manifest import SPEC_VERSION

    nodes: list[dict[str, Any]] = [
        {"id": "input", "node": "meegxer.core.file"},
        {"id": "bp", "node": "meegxer.nodes.fir_filter_zerophase",
         "params": {"kind": "bandpass", "low": 0.3, "high": 45.0}},
        {"id": "ref", "node": "meegxer.nodes.rereference",
         "params": {"mode": "average"}},
    ]  # fmt: skip
    if state == "EO":
        nodes.append({"id": "ica", "node": "meegxer.nodes.ica",
                      "params": dict(EYE_ONLY)})  # fmt: skip
        if ica is not None:
            nodes.append({"id": "icaw", "node": "meegxer.core.ica_writer",
                          "params": {"path": str(ica), "overwrite": True}})  # fmt: skip
    nodes += [
        {"id": "psd", "node": "meegxer.nodes.psd",
         "input": "ica" if state == "EO" else "ref",
         "params": {"window": WINDOW, "step": WINDOW, "segment": 4.0,
                    "overlap": 0.0, "taper": "hamming", "fmin": 1.0,
                    "fmax": 45.0, "db": True}},
        {"id": "tsv", "node": "meegxer.core.feature_tsv", "input": "psd",
         "params": {"path": str(spectrum), "overwrite": True}},
    ]  # fmt: skip
    return {"spec_version": SPEC_VERSION, "nodes": nodes}


def read_spectrum(path: Path) -> tuple[list[str], np.ndarray, np.ndarray]:
    """(channels, frequencies, dB µV²/Hz channels x frequencies) from the
    PSD strip's feature table (one window)."""
    import csv

    with open(path, encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh, delimiter="\t"))
    head, values = rows[0][3:], np.array(rows[1][3:], dtype=float)
    channels: list[str] = []
    freqs: list[float] = []
    for column in head:
        ch, f = column.rsplit("|", 1)
        if ch not in channels:
            channels.append(ch)
        if len(channels) == 1:
            freqs.append(float(f))
    spectrum = values.reshape(len(channels), len(freqs)) + DB_UV
    return channels, np.array(freqs), spectrum


def band_means(freqs: np.ndarray, spectrum: np.ndarray) -> dict[str, list[float]]:
    """The dB spectrum averaged over each band's bins, [low, high)."""
    out = {}
    for name, (lo, hi) in {**BANDS, "alpha": ALPHA}.items():
        keep = (freqs >= lo) & (freqs < hi)
        out[name] = spectrum[:, keep].mean(axis=1).tolist()
    return out


def measure(vhdr: Path, state: str, work: Path) -> dict[str, Any]:
    """Run the pipeline on one recording: its band powers per channel and,
    eyes open, the number of components ICA removed."""
    import mne

    from meegxer.api import run

    raw = mne.io.read_raw_brainvision(vhdr, preload=True, verbose=False)
    raw.set_montage("colin27_1005", match_case=False, on_missing="ignore")
    spectrum_path, ica_path = work / "spectrum.tsv", work / "removed-ica.fif"
    run(pipeline(state, spectrum_path, ica_path), raw)
    channels, freqs, spectrum = read_spectrum(spectrum_path)
    result: dict[str, Any] = {
        "channels": channels,
        "bands": band_means(freqs, spectrum),
    }
    if state == "EO":
        ica = mne.preprocessing.read_ica(ica_path, verbose=False)
        result["removed"] = len(ica.exclude)
    return result


def download(url: str, to: Path) -> None:
    to.parent.mkdir(parents=True, exist_ok=True)
    part = to.with_name(to.name + ".part")
    with urllib.request.urlopen(url, timeout=120) as response, open(part, "wb") as fh:
        while chunk := response.read(1 << 20):
            fh.write(chunk)
    part.replace(to)


def fetch(cache: Path, names: Sequence[str]) -> None:
    """Files of the dataset into ``cache/data``, from OpenNeuro's bucket."""
    for name in names:
        to = cache / "data" / name.replace("%20", " ")
        if not to.exists():
            download(f"{BUCKET}/{name}", to)


def job(args: tuple[str, int, str, str, str, bool, bool]) -> tuple[str, str | None]:
    """One recording, in a worker process: its result file, or the error."""
    subject, session, state, cache_s, data_s, fetching, keep = args
    cache, data = Path(cache_s), Path(data_s)
    name = recording(subject, session, state)
    theirs = preprocessed(subject, session, state)
    files = [name + ext for ext in (".vhdr", ".vmrk", ".eeg")] + [theirs]
    out = cache / "results" / f"sub-{subject}_ses-{session}_{state}.json"
    if out.exists():
        return str(out), None
    try:
        if fetching:
            fetch(cache, files)
        work = cache / "work" / out.stem
        work.mkdir(parents=True, exist_ok=True)
        reference = data / theirs.replace("%20", " ")
        result: dict[str, Any] = {"ours": measure(data / (name + ".vhdr"), state, work)}
        try:
            result["theirs"] = reference_bands(reference)
        except OSError as exc:  # three of their files are truncated on OpenNeuro
            result["theirs"] = None
            result["unreadable"] = f"{type(exc).__name__}: {exc}"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result), encoding="utf-8")
        if fetching and not keep:
            for f in files:
                (data / f.replace("%20", " ")).unlink(missing_ok=True)
        return str(out), None
    except Exception as exc:  # reported; the other recordings go on
        return str(out), f"{type(exc).__name__}: {exc}"


def their_table(root: Path, fetching: bool) -> tuple[np.ndarray, list[str]]:
    """Their band powers (62 channels x 5 states x 3 sessions x 60 people x
    7 bands, dB) and the channel labels, from the dataset's derivatives under
    ``root`` (downloaded there with ``fetch``)."""
    from scipy.io import loadmat

    rhythm, chanlocs = (root / u.replace("%20", " ") for u in (RHYTHM, CHANLOCS))
    if fetching:
        for path, url in ((rhythm, RHYTHM), (chanlocs, CHANLOCS)):
            if not path.exists():
                download(f"{BUCKET}/{url}", path)
    table = np.asarray(loadmat(rhythm)["Rhythm"], dtype=float)
    locs = loadmat(chanlocs, squeeze_me=True)["chanlocs"]
    return table, [str(c["labels"]) for c in locs]


def theirs_alpha(table: np.ndarray, state: str, session: int) -> np.ndarray:
    """Their alpha (8-13 Hz) per channel and person: the mean of alpha1 and
    alpha2, as their figure 7 script computes it."""
    return table[:, STATE_INDEX[state], session - 1, :, 2:4].mean(axis=-1)


def t_interval(values: np.ndarray, level: float = 0.95) -> tuple[float, float]:
    from scipy.stats import t

    n = values.size
    half = t.ppf(0.5 + level / 2, n - 1) * values.std(ddof=1) / math.sqrt(n)
    return float(values.mean() - half), float(values.mean() + half)


def paired_p(closed: np.ndarray, opened: np.ndarray) -> float:
    """One-sided paired t-test, closed > open (closed minus open against
    zero gives the same test)."""
    from scipy.stats import ttest_rel

    return float(ttest_rel(closed, opened, alternative="greater").pvalue)


def load_results(
    cache: Path, subjects: Sequence[str], sessions: Sequence[int]
) -> dict[tuple[str, int, str], dict[str, Any]]:
    found = {}
    for s in subjects:
        for ses in sessions:
            for state in TASKS:
                path = cache / "results" / f"sub-{s}_ses-{ses}_{state}.json"
                if path.exists():
                    found[(s, ses, state)] = json.loads(path.read_text("utf-8"))
    return found


Results = dict[tuple[str, int, str], dict[str, Any]]


def alpha_at(results: Results, people: list[str], ses: int, state: str,
             channel: str, who: str = "ours") -> np.ndarray:  # fmt: skip
    """Alpha (dB µV²/Hz) at ``channel``, one value per person: ours, or the
    reference's (``who="theirs"``). Labels match ignoring case (their
    ``Cpz``)."""
    values = []
    for s in people:
        result = results[(s, ses, state)][who]
        upper = [c.upper() for c in result["channels"]]
        values.append(result["bands"]["alpha"][upper.index(channel.upper())])
    return np.array(values)


def session_checks(
    results: Results, people: list[str], ses: int
) -> list[tuple[str, str, bool]]:
    """The session's checks: (name, result, passed)."""
    checks = []
    for site in SITES:
        ours = (alpha_at(results, people, ses, "EC", site)
                - alpha_at(results, people, ses, "EO", site))  # fmt: skip
        theirs = (alpha_at(results, people, ses, "EC", site, "theirs")
                  - alpha_at(results, people, ses, "EO", site, "theirs"))  # fmt: skip
        p = paired_p(ours, np.zeros_like(ours))
        checks.append((
            f"session {ses}, {site}: eyes open lower (paired t)",
            f"EC - EO {ours.mean():+.2f} dB, p = {p:.1e}, "
            f"{int(np.sum(ours > 0))}/{len(people)} people", p < P_MAX,
        ))  # fmt: skip
        lo, hi = t_interval(theirs)
        checks.append((
            f"session {ses}, {site}: EC - EO within the reference's 95% CI",
            f"ours {ours.mean():+.2f} dB, theirs {theirs.mean():+.2f} dB "
            f"[{lo:+.2f}, {hi:+.2f}]", bool(lo <= ours.mean() <= hi),
        ))  # fmt: skip
        gap = np.abs(ours - theirs)
        share = float(np.mean(gap <= PERSON_DB))
        checks.append((
            f"session {ses}, {site}: per person, EC - EO within {PERSON_DB:g} dB",
            f"{share:.0%} of people; median {np.median(gap):.2f} dB, "
            f"largest {gap.max():.2f} dB", share >= PERSON_SHARE,
        ))  # fmt: skip
    first = results[(people[0], ses, "EC")]
    theirs_upper = [c.upper() for c in first["theirs"]["channels"]]
    shared = [c for c in first["ours"]["channels"] if c.upper() in theirs_upper]
    ours_topo = [alpha_at(results, people, ses, "EC", c).mean() for c in shared]
    theirs_topo = [alpha_at(results, people, ses, "EC", c, "theirs").mean()
                   for c in shared]  # fmt: skip
    r = float(np.corrcoef(ours_topo, theirs_topo)[0, 1])
    where = f"r = {r:.3f} over {len(shared)} electrodes"
    checks.append((f"session {ses}: eyes-closed alpha topography", where, r > R_MIN))
    return checks


def rhythm_lines(
    results: Results, table: np.ndarray, labels: list[str], people: list[str],
    ses: int,
) -> list[str]:  # fmt: skip
    """Their table, not judged: its EC - EO at each site and its eyes-closed
    topography's correlation with ours."""
    index = [int(s) - 1 for s in people]
    upper = [c.upper() for c in labels]
    their_ec = theirs_alpha(table, "EC", ses)[:, index]
    their_eo = theirs_alpha(table, "EO", ses)[:, index]
    parts = []
    for site in SITES:
        row = upper.index(site.upper())
        parts.append(f"{site} {np.mean(their_ec[row] - their_eo[row]):+.2f} dB")
    ours_channels = results[(people[0], ses, "EC")]["ours"]["channels"]
    shared = [c for c in ours_channels if c.upper() in upper]
    ours_topo = [alpha_at(results, people, ses, "EC", c).mean() for c in shared]
    rows = [upper.index(c.upper()) for c in shared]
    r = float(np.corrcoef(ours_topo, their_ec[rows].mean(axis=1))[0, 1])
    return [f"| {ses} | {', '.join(parts)} | {r:.3f} |"]


def report(
    results: Results,
    table: np.ndarray,
    labels: list[str],
    subjects: Sequence[str],
    sessions: Sequence[int],
) -> tuple[str, bool]:
    """The markdown report and whether every check passes."""
    checks: list[tuple[str, str, bool]] = []
    both: dict[int, list[str]] = {}
    for ses in sessions:
        both[ses] = [
            s for s in subjects
            if all(results.get((s, ses, st), {}).get("theirs") for st in TASKS)
        ]  # fmt: skip
        if len(both[ses]) < 3:
            checks.append((f"session {ses}", "fewer than 3 people measured", False))
        else:
            checks += session_checks(results, both[ses], ses)
    passed = all(ok for _, _, ok in checks)
    lines = ["# Resting-state replication: ds004148, eyes open and closed", "",
             "| Check | Result | Pass |", "|---|---|---|"]  # fmt: skip
    lines += [f"| {n} | {t} | {'yes' if ok else '**no**'} |" for n, t, ok in checks]
    removed = [r["ours"]["removed"] for r in results.values() if "removed" in r["ours"]]
    if len(removed) > 1:
        lines += ["", f"ICA removed {np.mean(removed):.3f} (SD "
                  f"{np.std(removed, ddof=1):.3f}) components per eyes-open "
                  "recording (theirs: 0.978, SD 0.146)."]  # fmt: skip
    lines += ["", "## Their table (Rhythm.mat), not judged", "",
              "| Session | EC - EO alpha | Eyes-closed topography r with ours |",
              "|---|---|---|"]  # fmt: skip
    for ses in sessions:
        if len(both[ses]) >= 3:
            lines += rhythm_lines(results, table, labels, both[ses], ses)
    lines += ["", "## Per person, alpha at Pz (dB µV²/Hz)", "",
              "| Person | Session | Ours EO | Ours EC | Reference EO | Reference EC |",
              "|---|---|---|---|---|---|"]  # fmt: skip
    for ses in sessions:
        for s in both[ses]:
            o = [alpha_at(results, [s], ses, st, "Pz")[0] for st in ("EO", "EC")]
            t = [
                alpha_at(results, [s], ses, st, "Pz", "theirs")[0]
                for st in ("EO", "EC")
            ]
            lines.append(f"| {s} | {ses} | {o[0]:.2f} | {o[1]:.2f} | "
                         f"{t[0]:.2f} | {t[1]:.2f} |")  # fmt: skip
    unreadable = [f"- sub-{s} session {ses} {st}: {r['unreadable']}"
                  for (s, ses, st), r in sorted(results.items())
                  if "unreadable" in r]  # fmt: skip
    if unreadable:
        lines += ["", "## Not compared: their file unreadable", "",
                  "Their preprocessed file could not be read (truncated on "
                  "OpenNeuro), so that person is left out of that session's "
                  "comparison; ours was measured.", "", *unreadable]  # fmt: skip
    lines += ["", f"**{'Passed' if passed else 'Failed'}.**", ""]
    return "\n".join(lines), passed


def parse_list(text: str, choices: Sequence[str]) -> list[str]:
    items = [t.strip().zfill(2) for t in text.split(",") if t.strip()]
    bad = [t for t in items if t not in choices]
    if bad:
        raise SystemExit(f"unknown: {', '.join(bad)}")
    return items


def _one_thread() -> None:
    from threadpoolctl import threadpool_limits  # type: ignore[import-untyped]

    threadpool_limits(1)


def main(argv: list[str] | None = None, measure_job: Callable[..., Any] = job) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fetch", action="store_true",
                        help="download from OpenNeuro's public bucket")  # fmt: skip
    parser.add_argument("--data", default="", help="a local copy of ds004148")
    parser.add_argument(
        "--cache", default=str(Path.home() / ".cache" / "meegxer" / DATASET)
    )
    parser.add_argument("--subjects", default=",".join(SUBJECTS))
    parser.add_argument("--sessions", default="1,2,3")
    parser.add_argument("--jobs", type=int, default=1, help="worker processes")
    parser.add_argument("--keep", action="store_true", help="keep the downloads")
    parser.add_argument("-o", "--output", default="", help="write the report here")
    args = parser.parse_args(argv)
    if not args.fetch and not args.data:
        parser.error("give --fetch or --data")
    subjects = parse_list(args.subjects, SUBJECTS)
    sessions = [int(s) for s in args.sessions.split(",") if s.strip()]
    if any(s not in SESSIONS for s in sessions):
        parser.error("sessions are 1, 2 and 3")
    cache = Path(args.cache)
    cache.mkdir(parents=True, exist_ok=True)
    data = Path(args.data) if args.data else cache / "data"
    table, labels = their_table(data, args.fetch)
    jobs = [(s, ses, st, str(cache), str(data), args.fetch, args.keep)
            for ses in sessions for s in subjects for st in TASKS]  # fmt: skip
    errors = []
    # One BLAS thread per worker: with a thread per CPU in each worker, the
    # workers fight over the CPUs and the run took 4 times as long.
    pool = (
        ProcessPoolExecutor(max_workers=args.jobs or None, initializer=_one_thread)
        if args.jobs != 1
        else None
    )
    outcomes = pool.map(measure_job, jobs) if pool else map(measure_job, jobs)
    for done, (path, error) in enumerate(outcomes, 1):
        name = Path(path).stem
        print(
            f"[{done}/{len(jobs)}] {name}" + (f": {error}" if error else ""), flush=True
        )
        if error:
            errors.append(f"{name}: {error}")
    if pool:
        pool.shutdown()
    results = load_results(cache, subjects, sessions)
    text, passed = report(results, table, labels, subjects, sessions)
    if errors:
        text += "\n## Not measured\n\n" + "\n".join(f"- {e}" for e in errors) + "\n"
        passed = False
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    print(text)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
