"""The ERP CORE replication tool (M12.3, level A), on a small made-up subject.

Nothing of ERP CORE's is used here (its materials are fetched when the tool
runs): the subject folder below has their file names, channel layout and
fields, with made-up data. Its expected ERPs and score are computed
independently with NumPy (EEGLAB's formulas), so the test checks the tool's
plumbing: which channels, components, bins and flagged epochs it uses.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import mne
import numpy as np
import pytest
from scipy.io import savemat

from meegxer.core.eeglab_ica import Decomposition, write_decomposition

ROOT = Path(__file__).resolve().parents[1]
RAW_LABELS = ["FP1", "F3", "F7", "FC3", "C3", "C5", "P3", "P7", "P9", "PO7", "PO3",
              "O1", "Oz", "Pz", "CPz", "FP2", "Fz", "F4", "F8", "FC4", "FCz", "Cz",
              "C4", "C6", "P4", "P8", "P10", "PO8", "PO4", "O2", "HEOG_left",
              "HEOG_right", "VEOG_lower"]  # fmt: skip
LABELS = [c for c in RAW_LABELS if c not in ("P9", "P10")]  # their 31
COMPONENTS = [1, 4]
BAD = [6]  # C5
FS = 256.0


def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "erpcore_replication", ROOT / "tools" / "erpcore_replication.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def xlsx(path: Path, rows: list[list[str]]) -> Path:
    """A one-sheet .xlsx with inline text cells."""
    cells = []
    for r, row in enumerate(rows, 1):
        cs = "".join(f'<c r="{chr(65 + c)}{r}" t="inlineStr"><is><t>{v}</t></is></c>'
                     for c, v in enumerate(row))  # fmt: skip
        cells.append(f'<row r="{r}">{cs}</row>')
    sheet = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/'
             f'2006/main"><sheetData>{"".join(cells)}</sheetData>'
             '</worksheet>')  # fmt: skip
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return path


def export(path: Path, data: np.ndarray, labels: list[str], sfreq: float,
           ann: mne.Annotations | None = None) -> None:  # fmt: skip
    raw = mne.io.RawArray(data, mne.create_info(labels, sfreq, "eeg"), verbose="error")
    montage = mne.channels.make_standard_montage("colin27_1005")
    pos = montage.get_positions()["ch_pos"]
    lower = {k.lower(): v for k, v in pos.items()}
    raw.set_montage(mne.channels.make_dig_montage(
        {c: lower[c.lower()] for c in labels if c.lower() in lower},
        coord_frame="head"), on_missing="ignore", verbose="error")  # fmt: skip
    if ann is not None:
        raw.set_annotations(ann)
    raw.export(path, fmt="eeglab", overwrite=True, verbose="error")


def codes_and_onsets(n_events: int) -> tuple[list[int], np.ndarray]:
    rng = np.random.default_rng(3)
    codes = [180] + [70 if rng.random() < 0.2 else 80 for _ in range(n_events - 1)]
    onsets = 2.0 + 0.5 * np.arange(n_events) + rng.uniform(0, 0.05, n_events)
    return codes, onsets


@pytest.fixture(scope="module")
def subject(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    root = tmp_path_factory.mktemp("MMN")
    folder = root / "1"
    folder.mkdir()
    rng = np.random.default_rng(7)
    codes, onsets = codes_and_onsets(100)
    # --- the raw recording, 1024 Hz, 33 channels: noise and an MMN at FCz ---
    fs_raw = 1024.0
    n_raw = int(56 * fs_raw)
    t = np.arange(n_raw) / fs_raw
    x = rng.standard_normal((33, n_raw)) * 2e-6 + 1e-6 * np.sin(2 * np.pi * 0.05 * t)
    for c, at in zip(codes, onsets, strict=True):
        if c == 70:
            seg = (t >= at) & (t < at + 0.4)
            x[RAW_LABELS.index("FCz"), seg] -= 3e-6 * np.sin(
                np.pi * (t[seg] - at) / 0.4
            )
    ann = mne.Annotations(onsets, np.zeros_like(onsets), [str(c) for c in codes])
    export(folder / "1_MMN.set", x, RAW_LABELS, fs_raw, ann)
    # --- their high-pass file: the same steps (made with the tool's own
    # pipeline here: part 1's comparison then checks the plumbing only) ---
    mod = tool()
    from meegxer.api import run

    raw = mne.io.read_raw_eeglab(folder / "1_MMN.set", preload=True, verbose="error")
    hp = run(mod.part1_pipeline(LABELS), raw)
    y = hp.get_data(picks=LABELS)
    bip = np.stack([y[LABELS.index("HEOG_left")] - y[LABELS.index("HEOG_right")],
                    y[LABELS.index("VEOG_lower")]
                    - y[LABELS.index("FP2")]])  # fmt: skip
    labels33 = [*LABELS, "(uncorr) HEOG", "(uncorr) VEOG"]
    data33 = np.vstack([y, bip])
    ann256 = mne.Annotations(onsets, np.zeros_like(onsets), [str(c) for c in codes])
    base = folder / "1_MMN_ds_reref_ucbip_hpfilt"
    export(Path(f"{base}.set"), data33, labels33, FS)
    # --- their decomposition (31 components on channels 1-31) and the data
    # after pop_subcomp ---
    q, _ = np.linalg.qr(rng.standard_normal((31, 31)))
    w = q * rng.uniform(0.5, 2.0, 31)[:, None] * 1e6  # weights take µV
    weighted = Path(f"{base}_ica_weighted.set")
    export(weighted, data33, labels33, FS, ann256)
    write_decomposition(weighted, Decomposition(tuple(LABELS), w, np.linalg.pinv(w)),
                        tuple(labels33))  # fmt: skip
    stored = mne.io.read_raw_eeglab(weighted, preload=True, verbose="error")
    xs = stored.get_data()  # what MeegXer reads (single precision)
    r = [k - 1 for k in COMPONENTS]
    corr = xs.copy()
    corr[:31] -= np.linalg.pinv(w)[:, r] @ (w[r] @ xs[:31])
    export(Path(f"{base}_ica_corr.set"), corr, labels33, FS)
    # --- their bins (ERPLAB's event list) and flags: one deviant flagged ---
    samples = [round(o * FS) for o in onsets]
    bins = mod.bins_by_rule(codes)
    n = int(FS * stored.times[-1]) + 1
    lo, hi = -51, 205  # -199.2 to 800 ms (EEGLAB leaves out the last sample)
    kept = [k for k, b in enumerate(bins) if b and samples[k] + lo >= 0
            and samples[k] + hi <= n]  # fmt: skip
    flagged_event = next(k for k in kept if bins[k] == 1)
    info = np.zeros(len(codes), dtype=[("bini", "O"), ("bepoch", "O"), ("spoint", "O")])
    epoch = np.zeros(len(kept), dtype=[("eventlatency", "O"), ("eventflag", "O")])
    for k in range(len(codes)):
        info[k] = (bins[k] if bins[k] else -1,
                   kept.index(k) + 1 if k in kept else 0, samples[k] + 1)  # fmt: skip
    for e, k in enumerate(kept):
        epoch[e] = (np.array([0.0]), np.array([1 if k == flagged_event else 0]))
    savemat(Path(f"{base}_ica_corr_cbip_elist_bins_epoch_interp_ar.set"), {"EEG": {
        "EVENTLIST": {"eventinfo": info}, "epoch": epoch,
        "reject": {"rejmanual": np.zeros(len(kept))}}})  # fmt: skip
    # --- what MeegXer should give: interpolation leaves FCz as it is; epochs,
    # baseline, the mean per bin, the difference, at FCz ---
    fcz = corr[LABELS.index("FCz")] * 1e6
    times = np.arange(lo, hi + 1) / FS

    def mean_of(b: int) -> np.ndarray:
        ep = np.stack([fcz[samples[k] + lo : samples[k] + hi + 1] for k in kept
                       if bins[k] == b and k != flagged_event])  # fmt: skip
        return (ep - ep[:, : -lo + 1].mean(axis=1, keepdims=True)).mean(axis=0)

    diff = mean_of(1) - mean_of(2)
    window = (times >= times[np.argmin(abs(times - 0.125))]) & (
        times <= times[np.argmin(abs(times - 0.225))]
    )
    pre = times <= 0  # -199.2 ms (nearest -200) to 0, as ERPLAB's meanbl
    score = float(diff[window].mean() - diff[pre].mean())
    # their ERP file (bin 3 the difference) and their scores
    bindata = np.zeros((35, len(times) - 1, 3))
    bindata[LABELS.index("FCz"), :, 2] = diff[:-1]
    chanlocs = np.zeros(35, dtype=[("labels", "O")])
    for k, label in enumerate([*labels33, "(corr) HEOG", "(corr) VEOG"]):
        chanlocs[k] = (label,)
    savemat(folder / "1_MMN_erp_ar_diff_waves.erp", {"ERP": {
        "bindata": bindata, "times": times[:-1] * 1000,
        "chanlocs": chanlocs}})  # fmt: skip
    measurements = root / "EEG_ERP_Processing" / "ERP_Measurements"
    measurements.mkdir(parents=True)
    (measurements / "Mean_Amplitude_Diff_Waves_MMN.txt").write_text(
        f"bin3_Deviants_minus_Standards_FCz\tERPset\n{score + 0.01:.3f}\t"
        "1_MMN_erp_ar_diff_waves\n", encoding="utf-8")  # fmt: skip
    # --- their spreadsheets and measurement script ---
    github = root / "github"
    github.mkdir()
    found = {
        "components": xlsx(github / "c.xlsx", [["SUBID", "Components"],
                                               ["1", *map(str, COMPONENTS)]]),
        "interpolate": xlsx(github / "i.xlsx", [["SUBID", "Bad Chanel(s)", "Name"],
                                                ["1", "6", "*C5"], ["2", "none"]]),
        "measure": github / "12_Measure_ERPs.m",
    }  # fmt: skip
    found["measure"].write_text(
        "SUB = {'1'};\ntimewindow = [125 225];\nchan = [20];\n"
        "baselinecorr = [-200 0];\n", encoding="utf-8")  # fmt: skip
    return {"root": root, "found": found, "score": score, "codes": codes,
            "kept": kept, "bins": bins, "flagged": flagged_event}  # fmt: skip


def test_reads_their_spreadsheets_and_script(subject: dict[str, Any]) -> None:
    mod = tool()
    found = subject["found"]
    assert mod.components_of(found["components"]) == {"1": COMPONENTS}
    assert mod.interpolated_of(found["interpolate"]) == {"1": [6], "2": []}
    m = mod.measure_of(found["measure"])
    assert m.subjects == ("1",) and m.window == (0.125, 0.225) and m.channel == 20
    assert m.baseline == (-0.2, 0.0)


def test_the_bin_rule() -> None:
    assert tool().bins_by_rule([180, 80, 80, 70, 80, 70, 70, 80]) == [
        0,
        0,
        2,
        1,
        0,
        1,
        1,
        0,
    ]


def test_their_bins_and_flags(subject: dict[str, Any]) -> None:
    mod = tool()
    base = subject["root"] / "1" / "1_MMN_ds_reref_ucbip_hpfilt"
    bins, flagged = mod.their_bins_and_flags(
        Path(f"{base}_ica_corr_cbip_elist_bins_epoch_interp_ar.set")
    )
    assert len(bins) == len(subject["kept"]) and len(flagged) == 1


def test_level_a_on_a_made_up_subject(subject: dict[str, Any], monkeypatch: Any,
                                      tmp_path: Path) -> None:  # fmt: skip
    mod = tool()
    monkeypatch.setattr(mod, "materials", lambda cache: subject["found"])
    out = tmp_path / "report.md"
    argv = ["--data", str(subject["root"]), "--level", "A", "-o", str(out)]
    assert mod.main(argv) == 0
    text = out.read_text(encoding="utf-8")
    assert "## Level A" in text and "## Level B" not in text
    row = next(line for line in text.splitlines() if line.startswith("| 1 |"))
    cells = [c.strip() for c in row.strip("|").split("|")]
    assert float(cells[1]) < 1e-6  # part 1: the same pipeline made the reference
    assert float(cells[3]) < 1e-5  # the components removed, as pop_subcomp
    assert float(cells[4]) < 1e-3  # the difference wave, µV
    deviants = sum(1 for k in subject["kept"] if subject["bins"][k] == 1) - 1
    assert int(cells[5]) == deviants  # the flagged deviant left out
    assert float(cells[7]) == pytest.approx(subject["score"], abs=1e-3)
    assert float(cells[8]) == pytest.approx(subject["score"] + 0.01, abs=1e-3)
    assert cells[10] == ""  # their bins and the rule agree
    assert "ERP CORE by Emily S. Kappenman and Steven J. Luck" in text
    assert "| Published (Table 3) | -1.86 | 1.22 | 1.52 | 39 |" in text


def test_level_b_on_a_made_up_subject(subject: dict[str, Any], monkeypatch: Any,
                                      tmp_path: Path) -> None:  # fmt: skip
    """MeegXer's automatic pipeline on the raw recording: the MMN put into it
    (a -3 µV half sine, 0 to 400 ms, at FCz after each deviant) comes out, and
    nothing is rejected (2 µV noise)."""
    mod = tool()
    monkeypatch.setattr(mod, "materials", lambda cache: subject["found"])
    out = tmp_path / "report.md"
    argv = ["--data", str(subject["root"]), "--level", "B", "-o", str(out)]
    assert mod.main(argv) == 0
    text = out.read_text(encoding="utf-8")
    assert "## Level B" in text and "## Level A" not in text
    row = next(line for line in text.splitlines() if line.startswith("| 1 |"))
    cells = [c.strip() for c in row.strip("|").split("|")]
    bins = mod.bins_by_rule(subject["codes"])
    assert cells[1] == f"{bins.count(1)} ({bins.count(1)})"  # none rejected
    assert cells[2] == f"{bins.count(2)} ({bins.count(2)})"
    t = np.arange(-51, 206) / FS
    wave = np.where((t >= 0) & (t < 0.4), -3.0 * np.sin(np.pi * t / 0.4), 0.0)
    first, last = np.argmin(abs(t - 0.125)), np.argmin(abs(t - 0.225))
    assert float(cells[3]) == pytest.approx(wave[first : last + 1].mean(), abs=0.5)
    low, high = mod.published_ci()
    assert (round(low, 2), round(high, 2)) == (-2.26, -1.46)
    assert f"[{low:.2f}, {high:.2f}] µV" in text
    assert "| Published (Table 3) | -1.86 | 1.22 | 1.52 | 39 |" in text


def test_finds_the_archive_on_osf(monkeypatch: Any) -> None:
    """OSF's API: folders listed page by page, the archive found by name."""
    mod = tool()
    pages = {
        mod.OSF_FILES: {"data": [
            {"attributes": {"name": "MMN", "kind": "folder"},
             "relationships": {"files": {"links": {"related": {"href": "mmn/"}}}}}],
            "links": {"next": "page2"}},
        "page2": {"data": [{"attributes": {"name": "README.txt", "kind": "file"}}],
                  "links": {"next": None}},
        "mmn/": {"data": [
            {"attributes": {"name": "MMN Raw Data Only.zip", "kind": "file"}},
            {"attributes": {"name": "MMN All Data and Scripts.zip", "kind": "file",
                            "size": 1}, "links": {"download": "dl"}}]},
    }  # fmt: skip
    monkeypatch.setattr(mod, "fetch_text", lambda url: json.dumps(pages[url]).encode())
    entry = mod.osf_find(mod.OSF_ARCHIVE)
    assert entry["attributes"]["name"] == "MMN All Data and Scripts.zip"
    with pytest.raises(FileNotFoundError, match=r"seen: MMN, README\.txt"):
        mod.osf_find("nothing like it")
