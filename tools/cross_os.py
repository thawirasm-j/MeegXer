"""Reproducibility across systems (ROADMAP M12.6; acceptance test 4, cross-OS).

A session made on one system, run again on another, writes the same output:
byte-identical is the goal; where an output differs, it passes only within a
documented tolerance (decided 2026-12-17), and the report says which.

    uv run python tools/cross_os.py make DIR          # on the first system
    uv run python tools/cross_os.py rerun DIR AGAIN   # on the second
    uv run python tools/cross_os.py compare DIR AGAIN [--summary FILE]

``make`` writes a recording (made here, from a fixed seed) and one pipeline per
case (each built-in strip, with its defaults or the settings named below, and
a few chains), runs each with ``--session`` and keeps the sessions, with their
fitted models, and the outputs. ``rerun`` copies DIR to AGAIN, deletes the
outputs and runs each session again (models reused, as on a second machine).
``compare`` compares each output file: identical bytes, else the numbers
(loaded with MNE or as a table) within the case's relative tolerance (max
absolute difference over the reference's max magnitude); anything else fails.
CI runs ``make`` on Linux and ``rerun`` and ``compare`` on Windows on every
pull request (job *Cross-OS reproducibility*).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import mne
import numpy as np

from meegxer.core.manifest import SPEC_VERSION
from meegxer.core.session import read_session

CHANNELS = [
    "Fp1",
    "Fp2",
    "F7",
    "F3",
    "Fz",
    "F4",
    "F8",
    "T7",
    "C3",
    "Cz",
    "C4",
    "T8",
    "P7",
    "P3",
    "Pz",
    "P4",
    "P8",
    "O1",
    "O2",
]
SFREQ = 250.0
SECONDS = 120

# The default tolerance of an output that is not byte-identical: relative to
# the reference's largest magnitude, a few ulps of float64 after a chain of
# matrix products (a different BLAS sums in a different order).
RTOL = 1e-12

# An EEGLAB .set stores its samples in single precision, so a last-bit
# float64 difference can round to the neighbouring float32: there each
# sample may differ by one float32 step of its value (2**-23 of its
# magnitude), the file's own resolution, plus the case's rtol of the
# largest magnitude (a sample near zero has a tiny step).
FLOAT32_STEP = 2.0**-23


@dataclass(frozen=True)
class Case:
    name: str
    strips: list[dict[str, Any]]
    output: str = "set"  # set, tsv (features), epochs (.set), epochs_fif
    rtol: float = RTOL
    why: str = ""  # a looser tolerance says why (shown in the report)


def strip(sid: str, node: str, **params: Any) -> dict[str, Any]:
    return {"id": sid, "node": f"meegxer.{node}", "params": params}


def one(
    node: str, output: str = "set", rtol: float = RTOL, why: str = "", **params: Any
) -> Case:
    return Case(node.split(".")[-1], [strip("s1", node, **params)], output, rtol, why)


CASES: list[Case] = [
    # signal strips, each alone
    one("nodes.iir_filter", kind="bandpass", low=1.0, high=40.0),
    one("nodes.iir_filter_zerophase", kind="bandpass", low=1.0, high=40.0),
    one("nodes.fir_filter", low=1.0, high=40.0),
    one("nodes.fir_filter_zerophase", low=1.0, high=40.0),
    one("nodes.notch"),
    one("nodes.notch_zerophase"),
    one("nodes.rereference"),
    one("nodes.resample"),
    one("nodes.hilbert_envelope"),
    one("nodes.hilbert_envelope_analytic"),
    one("nodes.csd"),
    one(
        "nodes.interpolate_bads",
        rtol=1e-8,
        why="spherical splines invert an ill-conditioned matrix (LAPACK's SVD); "
        "measured 6e-9 on Windows",
    ),
    one("nodes.pick_channels", keep_labels="Fz, Cz, Pz"),
    one("nodes.channel_maths"),
    one("nodes.maths"),
    one("nodes.smooth"),
    one("nodes.detrend"),
    one("nodes.normalize"),
    one("nodes.derivative"),
    one("nodes.threshold"),
    one("nodes.eog_regression"),
    one("nodes.detect_amplitude"),
    one("nodes.detect_blinks"),
    one("nodes.detect_muscle", low=60.0, high=100.0),  # below 125 Hz (250 Hz data)
    one("nodes.ica", max_iter=200),
    # feature strips, each alone
    one("nodes.band_power", "tsv"),
    one("nodes.psd", "tsv"),
    one("nodes.morlet", "tsv"),
    one("nodes.complexity", "tsv"),
    one("nodes.connectivity", "tsv"),
    one(
        "nodes.specparam",
        "tsv",
        rtol=1e-3,
        why="a nonlinear least-squares fit stops at the solver's tolerance; "
        "measured 1e-4 on Windows",
    ),
    one("nodes.ssvep_cca", "tsv"),
    # chains
    Case(
        "ica_remove_components",
        [
            strip(
                "ica",
                "nodes.ica",
                max_iter=200,
                reject_eye=False,
                reject_muscle=False,
                reject_heart=False,
                reject_line_noise=False,
                reject_channel_noise=False,
            ),  # chosen by the next strip
            {
                "id": "rc",
                "node": "meegxer.nodes.remove_components",
                "params": {"components": "1"},
            },
        ],
    ),
    Case(
        "detect_then_reject",
        [
            strip("amp", "nodes.detect_amplitude"),
            {"id": "rej", "node": "meegxer.core.reject_segments"},
        ],
    ),
    Case(
        "epochs",
        [
            strip("bp", "nodes.iir_filter", kind="bandpass", low=0.1, high=30.0),
            strip("ep", "nodes.epochs", tmin=-0.2, tmax=0.8),
        ],
        "epochs",
    ),  # the writer reads the epochs rail
    Case(
        "epochs_fif",
        [
            strip("bp", "nodes.iir_filter", kind="bandpass", low=0.1, high=30.0),
            strip("ep", "nodes.epochs", tmin=-0.2, tmax=0.8),
        ],
        "epochs_fif",
    ),  # MNE's -epo.fif, with the ERPs (-ave.fif)
    Case(
        "csp_lda",
        [
            strip("bp", "nodes.iir_filter", kind="bandpass", low=8.0, high=30.0),
            strip("csp", "nodes.csp", window=1.0, step=0.25, n_components=2),
            {
                "id": "lda",
                "node": "meegxer.nodes.lda",
                "input": "csp",
                "params": {"tmin": 0.5, "tmax": 2.5},
            },
        ],
        "tsv",
    ),
]


def recording(path: Path) -> Path:
    """19 EEG channels and one EOG at 250 Hz, 2 minutes: alpha, a mixed noise
    source, blinks on the EOG and the frontal channels, a 50 Hz line, a bad
    channel, and left/right trials (10 Hz over one hemisphere) every 4 s."""
    rng = np.random.default_rng(20261217)
    n = int(SFREQ * SECONDS)
    t = np.arange(n) / SFREQ
    sources = np.vstack(
        [np.sin(2 * np.pi * 10 * t), rng.laplace(size=n), np.sin(2 * np.pi * 50 * t)]
    )
    mixing = rng.standard_normal((len(CHANNELS), 3))
    eeg = mixing @ sources + 0.5 * rng.standard_normal((len(CHANNELS), n))
    blinks = np.zeros(n)
    for start in range(int(2 * SFREQ), n - int(SFREQ), int(3.1 * SFREQ)):
        blinks[start : start + 75] = 8 * np.hanning(75)
    eeg[:2] += blinks
    onsets, labels = [], []
    for k, start in enumerate(
        range(int(2 * SFREQ), n - int(4 * SFREQ), int(4 * SFREQ))
    ):
        label = "left" if k % 2 else "right"
        rows = [
            CHANNELS.index(c)
            for c in (("C4", "P4") if label == "left" else ("C3", "P3"))
        ]
        eeg[rows, start + 125 : start + 625] += 2 * np.sin(2 * np.pi * 10 * t[:500])
        onsets.append(start / SFREQ)
        labels.append(label)
    eog = blinks + 0.2 * rng.standard_normal(n)
    data = np.vstack([eeg, eog]) * 1e-5
    info = mne.create_info([*CHANNELS, "EOG"], SFREQ, ["eeg"] * len(CHANNELS) + ["eog"])
    raw = mne.io.RawArray(data, info, verbose="error")
    raw.set_montage("colin27_1020")
    raw.info["bads"] = ["T7"]
    raw.set_annotations(mne.Annotations(onsets, [0.0] * len(onsets), labels))
    raw.save(path, verbose="error", overwrite=True)
    return path


def sink(case: Case) -> tuple[dict[str, Any], str]:
    if case.output == "tsv":
        return {
            "id": "out",
            "node": "meegxer.core.feature_tsv",
            "params": {"path": f"{case.name}.tsv"},
        }, f"{case.name}.tsv"
    if case.output == "epochs_fif":
        name = f"{case.name}-epo.fif"
        return {
            "id": "out",
            "node": "meegxer.core.epochs_writer",
            "input": "ep:epochs",
            "params": {"path": name, "erp": True},
        }, name
    if case.output == "epochs":
        return {
            "id": "out",
            "node": "meegxer.core.epochs_writer",
            "input": "ep:epochs",
            "params": {"path": f"{case.name}.set", "erp": False},
        }, (f"{case.name}.set")
    return {
        "id": "out",
        "node": "meegxer.core.set_writer",
        "params": {"path": f"{case.name}.set"},
    }, f"{case.name}.set"


def cli(args: list[str], cwd: Path) -> tuple[int, str]:
    from typer.testing import CliRunner

    from meegxer.cli import app

    here = Path.cwd()
    os.chdir(cwd)  # the pipelines name their files relative to the folder
    try:
        result = CliRunner().invoke(app, args)
    finally:
        os.chdir(here)
    text = result.output
    if result.exception is not None and not isinstance(result.exception, SystemExit):
        text += f"\n{type(result.exception).__name__}: {result.exception}"
    return result.exit_code, text


def make(folder: Path) -> int:
    folder.mkdir(parents=True, exist_ok=True)
    rec = recording(folder / "rec_raw.fif")
    failed = []
    index = []
    for case in CASES:
        out, name = sink(case)
        pipeline = {
            "spec_version": SPEC_VERSION,
            "nodes": [
                {
                    "id": "input",
                    "node": "meegxer.core.file",
                    "params": {"path": rec.name},
                },
                *case.strips,
                out,
            ],
        }
        (folder / f"{case.name}.json").write_text(json.dumps(pipeline, indent=1))
        code, text = cli(
            [
                "run",
                f"{case.name}.json",
                "--overwrite",
                "--session",
                f"{case.name}.meegxer.json",
            ],
            folder,
        )
        ok = code == 0 and (folder / name).is_file()
        print(f"{'ok  ' if ok else 'FAIL'} {case.name}")
        if not ok:
            failed.append(case.name)
            print(text)
        index.append({"case": case.name, "output": name, "made": ok})
    (folder / "cases.json").write_text(
        json.dumps({"system": system(), "cases": index}, indent=1)
    )
    return 1 if failed else 0


def outputs(folder: Path, case: str) -> list[Path]:
    """The files a case's session recorded (an epochs .set has its .fdt)."""
    session = read_session(folder / f"{case}.meegxer.json")
    files = [folder / Path(o["path"]).name for o in session.get("outputs", [])]
    extra = [f.with_suffix(".fdt") for f in files if f.with_suffix(".fdt").exists()]
    return files + extra


def rerun(source: Path, folder: Path) -> int:
    if folder.exists():
        shutil.rmtree(folder)
    shutil.copytree(source, folder)
    cases = json.loads((folder / "cases.json").read_text())["cases"]
    failed = []
    for entry in cases:
        if not entry["made"]:
            continue
        for f in outputs(folder, entry["case"]):
            f.unlink(missing_ok=True)
        code, text = cli(["run", f"{entry['case']}.meegxer.json"], folder)
        ok = code == 0 and (folder / entry["output"]).is_file()
        print(f"{'ok  ' if ok else 'FAIL'} {entry['case']}")
        if not ok:
            failed.append(entry["case"])
            print(text)
    (folder / "rerun.json").write_text(
        json.dumps({"system": system(), "failed": failed}, indent=1)
    )
    return 1 if failed else 0


def numbers(path: Path, epochs: bool = False) -> dict[str, np.ndarray]:
    """An output's numbers (and its texts, as arrays of strings); ``epochs``:
    a ``.set`` holds epochs."""
    if path.suffix == ".tsv":
        with path.open(newline="", encoding="utf-8") as fh:
            rows = list(csv.reader(fh, delimiter="\t"))
        header, body = rows[0], rows[1:]
        out: dict[str, np.ndarray] = {}
        for k, name in enumerate(header):
            column = [r[k] for r in body]
            try:
                out[name] = np.array(
                    [np.nan if v == "n/a" else float(v) for v in column]
                )
            except ValueError:
                out[name] = np.array(column)
        return out
    if path.name.endswith("-epo.fif"):
        fif = mne.read_epochs(path, verbose="error")
        return {
            "data": fif.get_data(),
            "events": fif.events,
            "channels": np.array(fif.ch_names),
        }
    if path.name.endswith("-ave.fif"):
        evokeds = mne.read_evokeds(path, verbose="error")
        return {f"{e.comment}:{k}": e.data for k, e in enumerate(evokeds)}
    if path.suffix == ".set" and epochs:
        read = mne.read_epochs_eeglab(path, verbose="error")
        return {
            "data": read.get_data(),
            "events": read.events,
            "channels": np.array(read.ch_names),
        }
    if path.suffix == ".set":
        raw = mne.io.read_raw_eeglab(path, preload=True, verbose="error")
        ann = raw.annotations
        return {
            "data": raw.get_data(),
            "onset": ann.onset,
            "event": np.array([str(d) for d in ann.description]),
            "channels": np.array(raw.ch_names),
        }
    return {}


@dataclass
class Result:
    case: str
    file: str
    verdict: str  # identical | within | differs | missing
    error: float = 0.0
    rtol: float = RTOL
    note: str = ""


def compare_file(case: Case | None, ref: Path, got: Path) -> Result:
    rtol = case.rtol if case else RTOL
    name = case.name if case else "?"
    why = case.why if case else ""
    if not got.exists():
        return Result(name, ref.name, "missing", rtol=rtol)
    if ref.read_bytes() == got.read_bytes():
        return Result(name, ref.name, "identical", rtol=rtol)
    if ref.suffix == ".fdt":  # compared through its .set
        return Result(name, ref.name, "within", rtol=rtol, note="data in the .set")
    epochs = case is not None and case.output == "epochs"
    try:
        a, b = numbers(ref, epochs), numbers(got, epochs)
    except Exception as exc:  # a file that cannot be read is a difference
        return Result(
            name,
            ref.name,
            "differs",
            rtol=rtol,
            note=f"could not be read: {type(exc).__name__}: {exc}",
        )
    if not a or set(a) != set(b):
        return Result(
            name,
            ref.name,
            "differs",
            rtol=rtol,
            note="not a file whose numbers can be compared",
        )
    worst = 0.0
    singles = False  # the .set's samples: within one float32 step
    for key, x in a.items():
        y = b[key]
        if x.shape != y.shape:
            return Result(
                name,
                ref.name,
                "differs",
                rtol=rtol,
                note=f"{key}: shape {x.shape} vs {y.shape}",
            )
        if x.dtype.kind in "US" or y.dtype.kind in "US":
            if not np.array_equal(x, y):
                return Result(
                    name, ref.name, "differs", rtol=rtol, note=f"{key}: text differs"
                )
            continue
        x, y = x.astype(float), y.astype(float)
        if not np.array_equal(np.isnan(x), np.isnan(y)):
            return Result(name, ref.name, "differs", rtol=rtol, note=f"{key}: NaNs")
        if ref.suffix == ".set" and key == "data":
            # beyond the rounding to float32, what is left must be within rtol
            scale = float(np.max(np.abs(x))) or 1.0
            step = FLOAT32_STEP * np.maximum(np.abs(x), np.abs(y)) * (1 + 1e-9)
            left = float(np.max(np.maximum(np.abs(x - y) - step, 0.0))) / scale
            worst = max(worst, left)
            singles = True
            continue
        scale = float(np.nanmax(np.abs(x))) if x.size else 0.0
        diff = float(np.nanmax(np.abs(x - y))) if x.size else 0.0
        worst = max(worst, diff / scale if scale else diff)
    verdict = "within" if worst <= rtol else "differs"
    if singles and verdict == "within":
        why = why or "samples within one float32 step (the .set stores single)"
    return Result(name, ref.name, verdict, worst, rtol, why)


def compare(ref: Path, got: Path, summary: Path | None) -> int:
    by_name = {c.name: c for c in CASES}
    made = json.loads((ref / "cases.json").read_text())
    again = json.loads((got / "rerun.json").read_text())
    results: list[Result] = []
    for entry in made["cases"]:
        if not entry["made"]:
            results.append(
                Result(
                    entry["case"],
                    entry["output"],
                    "missing",
                    note="not made on the first system",
                )
            )
            continue
        case = by_name.get(entry["case"])
        for f in outputs(ref, entry["case"]):
            results.append(compare_file(case, f, got / f.name))
    lines = [
        "## Cross-OS reproducibility (M12.6)",
        "",
        f"Sessions made on {made['system']}, run again on {again['system']}.",
        "",
        "| Case | File | Result | Max relative difference | Tolerance |",
        "|---|---|---|---|---|",
    ]
    for r in results:
        err = "" if r.verdict in ("identical", "missing") else f"{r.error:.2e}"
        note = f" ({r.note})" if r.note else ""
        lines.append(
            f"| {r.case} | `{r.file}` | {r.verdict}{note} | {err} | {r.rtol:.0e} |"
        )
    counts = {
        v: sum(r.verdict == v for r in results)
        for v in ("identical", "within", "differs", "missing")
    }
    lines += ["", ", ".join(f"{n} {v}" for v, n in counts.items()), ""]
    text = "\n".join(lines)
    print(text)
    if summary is not None:
        with summary.open("a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return 1 if counts["differs"] or counts["missing"] else 0


def system() -> str:
    python = platform.python_version()
    return f"{platform.system()} {platform.machine()}, Python {python}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("make").add_argument("folder", type=Path)
    p = sub.add_parser("rerun")
    p.add_argument("source", type=Path)
    p.add_argument("folder", type=Path)
    p = sub.add_parser("compare")
    p.add_argument("reference", type=Path)
    p.add_argument("again", type=Path)
    p.add_argument("--summary", type=Path, help="append the report (markdown)")
    args = parser.parse_args()
    if args.command == "make":
        return make(args.folder)
    if args.command == "rerun":
        return rerun(args.source, args.folder)
    return compare(args.reference, args.again, args.summary)


if __name__ == "__main__":
    sys.exit(main())
