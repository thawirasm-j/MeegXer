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
    # --- their bins (ERPLAB's event list) and flags: one deviant flagged. The
    # events lie between samples (as after their resampling); EEGLAB's epoch
    # time-locks to the sample at or before each (floor), and their event
    # list keeps the positions in single precision ---
    positions = onsets * FS
    samples = [int(np.floor(p)) for p in positions]
    bins = mod.mmn_bins(codes, list(onsets))
    n = int(FS * stored.times[-1]) + 1
    lo, hi = -51, 205  # -199.2 to 800 ms (EEGLAB leaves out the last sample)
    kept = [k for k, b in enumerate(bins) if b and samples[k] + lo >= 0
            and samples[k] + hi <= n]  # fmt: skip
    flagged_event = next(k for k in kept if bins[k] == 1)
    info = np.zeros(len(codes), dtype=[("bini", "O"), ("bepoch", "O"), ("spoint", "O")])
    epoch = np.zeros(len(kept), dtype=[("eventlatency", "O"), ("eventflag", "O")])
    for k in range(len(codes)):
        info[k] = (bins[k] if bins[k] else -1, kept.index(k) + 1 if k in kept else 0,
                   float(np.float32(positions[k] + 1)))  # fmt: skip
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
            "kept": kept, "bins": bins, "flagged": flagged_event,
            "positions": positions}  # fmt: skip


def test_reads_their_spreadsheets_and_script(subject: dict[str, Any]) -> None:
    mod = tool()
    found = subject["found"]
    assert mod.components_of(found["components"]) == {"1": COMPONENTS}
    assert mod.interpolated_of(found["interpolate"]) == {"1": [6], "2": []}
    m = mod.measure_of(found["measure"])
    assert m.subjects == ("1",) and m.window == (0.125, 0.225) and m.channel == 20
    assert m.baseline == (-0.2, 0.0)


def test_the_bin_rule() -> None:
    assert tool().mmn_bins([180, 80, 80, 70, 80, 70, 70, 80], [0.0] * 8) == [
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
    assert len(bins) == sum(1 for b in subject["bins"] if b)  # epoched or not
    assert len(flagged) == 1
    positions = subject["positions"]
    keys = mod.matched(list(positions), bins)
    binned = [k for k, b in enumerate(subject["bins"]) if b]
    assert all(keys[k] == pytest.approx(positions[k], abs=1e-2) for k in binned)
    assert mod.matched([positions[binned[0]] + 0.5], bins) == [None]


def test_the_made_up_events_lie_between_samples(subject: dict[str, Any]) -> None:
    """The test below means something: for some events the nearest sample
    (MeegXer's) is not the one at or before (EEGLAB's)."""
    p = subject["positions"]
    assert np.sum(np.round(p) != np.floor(p)) > 10


def test_level_a_on_a_made_up_subject(subject: dict[str, Any], monkeypatch: Any,
                                      tmp_path: Path) -> None:  # fmt: skip
    mod = tool()
    monkeypatch.setattr(mod, "materials", lambda cache, comp: subject["found"])
    out = tmp_path / "report.md"
    argv = ["--data", str(subject["root"]), "--level", "A", "-o", str(out)]
    assert mod.main(argv) == 0
    text = out.read_text(encoding="utf-8")
    assert "## Level A" in text and "## Level B" not in text
    row = next(line for line in text.splitlines() if line.startswith("| 1 |"))
    cells = [c.strip() for c in row.strip("|").split("|")]
    assert float(cells[1]) < 1e-6  # part 1: the same pipeline made the reference
    assert float(cells[3]) == 0.0  # so its ends settle at once
    assert float(cells[4]) < 1e-5  # the components removed, as pop_subcomp
    assert float(cells[5]) < 1e-3  # the difference wave, µV (EEGLAB's samples)
    deviants = sum(1 for k in subject["kept"] if subject["bins"][k] == 1) - 1
    assert int(cells[6]) == deviants  # the flagged deviant left out
    assert float(cells[8]) == pytest.approx(subject["score"], abs=1e-3)
    assert float(cells[9]) == pytest.approx(subject["score"] + 0.01, abs=1e-3)
    assert cells[11] == ""  # their bins and the rule agree
    assert "ERP CORE by Emily S. Kappenman and Steven J. Luck" in text
    assert "| Published (Table 3; N, Table 1) | -1.86 | 1.22 | 1.52 | 39 |" in text


def test_level_b_on_a_made_up_subject(subject: dict[str, Any], monkeypatch: Any,
                                      tmp_path: Path) -> None:  # fmt: skip
    """MeegXer's automatic pipeline on the raw recording: the MMN put into it
    (a -3 µV half sine, 0 to 400 ms, at FCz after each deviant) comes out, and
    nothing is rejected (2 µV noise)."""
    mod = tool()
    monkeypatch.setattr(mod, "materials", lambda cache, comp: subject["found"])
    out = tmp_path / "report.md"
    argv = ["--data", str(subject["root"]), "--level", "B", "-o", str(out)]
    assert mod.main(argv) == 0
    text = out.read_text(encoding="utf-8")
    assert "## Level B" in text and "## Level A" not in text
    row = next(line for line in text.splitlines() if line.startswith("| 1 |"))
    cells = [c.strip() for c in row.strip("|").split("|")]
    bins = mod.mmn_bins(subject["codes"], list(subject["positions"] / FS))
    assert cells[1] == f"{bins.count(1)} ({bins.count(1)})"  # none rejected
    assert cells[2] == f"{bins.count(2)} ({bins.count(2)})"
    t = np.arange(-51, 206) / FS
    wave = np.where((t >= 0) & (t < 0.4), -3.0 * np.sin(np.pi * t / 0.4), 0.0)
    first, last = np.argmin(abs(t - 0.125)), np.argmin(abs(t - 0.225))
    assert float(cells[3]) == pytest.approx(wave[first : last + 1].mean(), abs=0.5)
    low, high = mod.published_ci(mod.COMPONENTS["MMN"])
    assert (round(low, 2), round(high, 2)) == (-2.26, -1.46)
    assert f"[{low:.2f}, {high:.2f}] µV" in text
    assert "| Published (Table 3; N, Table 1) | -1.86 | 1.22 | 1.52 | 39 |" in text


def osf_pages(mod: ModuleType) -> dict[str, Any]:
    """OSF's API as the MMN component lists it (made up, two pages first)."""

    def folder(name: str, href: str) -> dict[str, Any]:
        return {
            "attributes": {"name": name, "kind": "folder"},
            "relationships": {"files": {"links": {"related": {"href": href}}}},
        }

    def file(name: str) -> dict[str, Any]:
        return {"attributes": {"name": name, "kind": "file", "size": 3,
                               "path": f"/{name}"}}  # fmt: skip

    base = "1_MMN_ds_reref_ucbip_hpfilt"
    return {
        mod.OSF_FILES.format(node="5q4xs"): {
            "data": [folder("MMN Raw Data BIDS-Compatible", "bids/")],
            "links": {"next": "page2"}},
        "page2": {"data": [folder("MMN All Data and Scripts", "all/")],
                  "links": {"next": None}},
        "all/": {"data": [folder("1", "s1/"), folder("EEG_ERP_Processing", "p/")]},
        "p/": {"data": [folder("ERP_Measurements", "m/")]},
        "m/": {"data": [file("Mean_Amplitude_Diff_Waves_MMN.txt")]},
        "s1/": {"data": [file(n) for n in (
            "1_MMN.set", "1_MMN.fdt", f"{base}.set", f"{base}.fdt",
            f"{base}_ica_weighted.set", f"{base}_ica_weighted.fdt",
            f"{base}_ica_corr.set", f"{base}_ica_corr.fdt",
            f"{base}_ica_corr_cbip_elist_bins_epoch_interp_ar.set",
            f"{base}_ica_corr_cbip_elist_bins_epoch_interp_ar.fdt",
            "1_MMN_erp_ar_diff_waves.erp", "1_MMN_erp_ar.erp")]},
    }  # fmt: skip


def test_fetches_only_the_files_the_run_reads(monkeypatch: Any, tmp_path: Path) -> None:
    """From the MMN component's *All Data* folder (found by name, the listing
    paged): their scores, and per subject the files the levels read, each
    ``.set`` with its ``.fdt``; not the ``_ar.set``'s ``.fdt`` (only its event
    list is read) nor any other file."""
    mod = tool()
    pages = osf_pages(mod)
    monkeypatch.setattr(mod, "fetch_text", lambda url: json.dumps(pages[url]).encode())
    got: list[str] = []
    monkeypatch.setattr(
        mod,
        "osf_download",
        lambda entry, to, node: got.append(to.relative_to(tmp_path).as_posix()),
    )
    mmn = mod.COMPONENTS["MMN"]
    root = mod.fetch_data(tmp_path, mmn, ["1"], "B", part1=True)
    assert root == tmp_path / "osf" / "MMN"
    assert got == ["osf/MMN/EEG_ERP_Processing/ERP_Measurements/"
                   "Mean_Amplitude_Diff_Waves_MMN.txt",
                   "osf/MMN/1/1_MMN.set", "osf/MMN/1/1_MMN.fdt"]  # fmt: skip
    got.clear()
    mod.fetch_data(tmp_path, mmn, ["1"], "A", part1=False)
    names = [g.rsplit("/", 1)[1] for g in got[1:]]
    base = "1_MMN_ds_reref_ucbip_hpfilt"
    assert names == [f"{base}_ica_weighted.set", f"{base}_ica_weighted.fdt",
                     f"{base}_ica_corr.set", f"{base}_ica_corr.fdt",
                     f"{base}_ica_corr_cbip_elist_bins_epoch_interp_ar.set",
                     "1_MMN_erp_ar_diff_waves.erp"]  # fmt: skip
    # their ERPs missing (as the N170's subject 3): fetched without, not compared
    listed = pages["s1/"]["data"]
    pages["s1/"]["data"] = [
        f for f in listed if not f["attributes"]["name"].endswith(".erp")
    ]
    got.clear()
    mod.fetch_data(tmp_path, mmn, ["1"], "A", part1=False)
    assert len(got) == 6 and not any(g.endswith(".erp") for g in got)
    del pages["s1/"]["data"][0]  # a file the run needs: an error
    with pytest.raises(FileNotFoundError, match=r"no 1_MMN\.set in MMN/1"):
        mod.fetch_data(tmp_path, mmn, ["1"], "B", part1=False)
    with pytest.raises(FileNotFoundError, match="no subject folder 2"):
        mod.fetch_data(tmp_path, mmn, ["2"], "B", part1=False)  # no such subject folder
    del pages["page2"]["data"][0]
    with pytest.raises(FileNotFoundError, match="seen: MMN Raw Data BIDS-Compatible"):
        mod.fetch_data(tmp_path, mmn, ["1"], "B", part1=False)


def test_a_download_is_kept(monkeypatch: Any, tmp_path: Path) -> None:
    """Through files.osf.io by the file's storage path, written whole (a
    ``.part`` renamed), and not fetched again while OSF's size matches."""
    import io

    mod = tool()
    urls: list[str] = []

    def urlopen(url: str, timeout: float) -> io.BytesIO:
        urls.append(url)
        return io.BytesIO(b"abc")

    monkeypatch.setattr(mod.urllib.request, "urlopen", urlopen)
    entry = {"attributes": {"name": "x.set", "size": 3, "path": "/5f00"}}
    to = tmp_path / "1" / "x.set"
    mod.osf_download(entry, to, "5q4xs")
    mod.osf_download(entry, to, "5q4xs")
    assert to.read_bytes() == b"abc" and not to.with_name("x.set.part").exists()
    assert urls == ["https://files.osf.io/v1/resources/5q4xs/providers/osfstorage/5f00"]


def test_the_p3_bin_rule() -> None:
    """``BDF_P3.txt``: a letter (11 to 55; rare when both digits match, the
    block's letter) whose next event is a correct response (201) 200 to
    1000 ms later."""
    rule = tool().p3_bins
    codes = [11, 201, 12, 201, 22, 202, 33, 201, 44, 201, 45, 201, 13, 55]
    onsets = [0.0, 0.4, 2.0, 3.0, 4.0, 4.5, 6.0, 6.1, 8.0, 9.2, 10.0, 10.2, 12.0, 13.0]
    assert rule(codes, onsets) == [
        1, 0,  # rare, answered at 400 ms
        2, 0,  # frequent, at 1000 ms (the window's end, included)
        0, 0,  # rare, a wrong answer (202)
        0, 0,  # rare, answered at 100 ms: too early
        0, 0,  # rare, at 1200 ms: too late
        2, 0,  # frequent, at 200 ms (the window's start, included)
        0, 0,  # frequent, then another letter; the last, no answer
    ]  # fmt: skip


def test_the_p3_events_are_shifted_as_theirs() -> None:
    """Their script 1 moves the letters (not the responses) 26 ms later: at
    1024 Hz 26.6 samples, rounded earlier to 26."""
    mod = tool()
    p3 = mod.COMPONENTS["P3"]
    onsets = np.array([1.0, 1.5, 2.0])
    got = mod.shifted(onsets, [11, 201, 54], p3, 1024.0)
    np.testing.assert_allclose(got, [1.0 + 26 / 1024, 1.5, 2.0 + 26 / 1024])
    mmn = mod.COMPONENTS["MMN"]
    assert mod.shifted(onsets, [70, 80, 80], mmn, 1024.0) is onsets  # no shift


def test_the_p3_s_files_and_published_values() -> None:
    mod = tool()
    p3 = mod.COMPONENTS["P3"]
    names = mod.subject_files(p3, "4", "both", part1=True)
    assert names == ["4_P3.set", "4_P3_shifted_ds_reref_ucbip_hpfilt.set",
                     "4_P3_shifted_ds_reref_ucbip_hpfilt_ica_weighted.set",
                     "4_P3_shifted_ds_reref_ucbip_hpfilt_ica_corr.set",
                     "4_P3_shifted_ds_reref_ucbip_hpfilt_ica_corr_cbip_elist_bins_"
                     "epoch_interp_ar.set", "4_P3_erp_ar_diff_waves.erp"]  # fmt: skip
    assert mod.scores_name(p3) == "Mean_Amplitude_Diff_Waves_P3.txt"
    low, high = mod.published_ci(p3)  # 6.29, SD 3.39, N 34
    assert (round(low, 2), round(high, 2)) == (5.11, 7.47)
    assert mod.MATERIALS["components"].format(c="P3") == (
        "P3/EEG_ERP_Processing/ICA_Components_P3.xlsx"
    )


def test_the_n400_bin_rule() -> None:
    """``BDF_N400.txt``: a target word, unrelated (221, 222) or related
    (211, 212), whose next event is a correct response (201) 200 to 1500 ms
    later; the primes (111 to 122) are never binned."""
    rule = tool().n400_bins
    codes = [121, 221, 201, 111, 212, 201, 122, 222, 201, 112, 211, 202, 211, 201]
    onsets = [0.0, 1.0, 2.5, 4.0, 5.0, 5.2, 7.0, 8.0, 9.501, 11.0, 12.0, 12.5,
              14.0, 14.199]  # fmt: skip
    assert rule(codes, onsets) == [
        0, 1, 0,  # prime; unrelated, answered at 1500 ms (the end, included)
        0, 2, 0,  # prime; related, at 200 ms (the start, included)
        0, 0, 0,  # prime; unrelated, at 1501 ms: too late
        0, 0, 0,  # prime; related, a wrong answer (202)
        0, 0,  # related, at 199 ms: too early
    ]  # fmt: skip


def test_the_n400_s_shift_files_and_published_values() -> None:
    """Their script 1 moves the primes and the targets (not the responses)
    26 ms later, as the P3's letters."""
    mod = tool()
    n400 = mod.COMPONENTS["N400"]
    onsets = np.array([1.0, 2.0, 3.0])
    got = mod.shifted(onsets, [111, 221, 201], n400, 1024.0)
    np.testing.assert_allclose(got, [1.0 + 26 / 1024, 2.0 + 26 / 1024, 3.0])
    names = mod.subject_files(n400, "7", "A", part1=False)
    assert "7_N400_shifted_ds_reref_ucbip_hpfilt_ica_weighted.set" in names
    assert mod.scores_name(n400) == "Mean_Amplitude_Diff_Waves_N400.txt"
    low, high = mod.published_ci(n400)  # -7.61, SD 3.27, N 39
    assert (round(low, 2), round(high, 2)) == (-8.67, -6.55)


def test_the_n170_bin_rule() -> None:
    """``BDF_N170.txt``: four bins (faces 1 to 40, cars 41 to 80, scrambled
    faces 101 to 140, scrambled cars 141 to 180), each answered correctly
    200 to 1000 ms later; bins 1 and 2 are compared, 3 and 4 named only."""
    mod = tool()
    codes = [40, 201, 41, 201, 101, 201, 180, 201, 1, 202, 80, 201, 90, 201]
    onsets = [0.0, 0.5, 2.0, 3.0, 4.0, 4.2, 6.0, 6.3, 8.0, 8.5, 10.0, 11.001,
              12.0, 12.5]  # fmt: skip
    rule = mod.n170_bins(codes, onsets)
    assert rule == [1, 0, 2, 0, 3, 0, 4, 0, 0, 0, 0, 0, 0, 0]
    n170 = mod.COMPONENTS["N170"]
    assert [n170.label(b) for b in rule[:8:2]] == [
        "face", "car", "scrambled face", "scrambled car"]  # fmt: skip
    assert n170.label(0) == "other"
    events = mod.part2_pipeline(n170, [1])["nodes"][-1]["params"]["events"]
    assert events == "face,car"  # only the compared bins are epoched


def test_the_n170_s_average_reference() -> None:
    """Their ``avgchan(1:33)``: the mean of every recorded channel, the EOG
    electrodes included (re-referenced too, in level B); the other
    components keep P9 and P10, the EOG not re-referenced."""
    mod = tool()
    n170, p3 = mod.COMPONENTS["N170"], mod.COMPONENTS["P3"]
    assert n170.reference == "" and p3.reference == "P9,P10"
    ref = next(n for n in mod.level_b_pipeline(n170, ["Cz"], "Cz,HEOG_left")["nodes"]
               if n["id"] == "ref1")  # fmt: skip
    assert ref["params"]["channels"] == "Cz,HEOG_left"
    assert ref["channel_types"] == ["eeg", "eog"]
    ref = next(n for n in mod.level_b_pipeline(p3, ["Cz"])["nodes"]
               if n["id"] == "ref1")  # fmt: skip
    assert ref["params"]["channels"] == "P9,P10" and "channel_types" not in ref
    low, high = mod.published_ci(n170)  # -3.37, SD 2.71, N 37
    assert (round(low, 2), round(high, 2)) == (-4.27, -2.47)


def test_reads_their_difference_bin(tmp_path: Path) -> None:
    """The N170's difference wave is their bin 5 (four parent bins); the
    others' bin 3, the default when the script names none."""
    mod = tool()
    script = tmp_path / "12_Measure_ERPs.m"
    script.write_text("SUB = {'2'};\ntimewindow = [110 150];\nchan = [26];\n"
                      "diffbin = [5];\nbaselinecorr = [-200 0];\n")  # fmt: skip
    assert mod.measure_of(script).diffbin == 5
    script.write_text("SUB = {'2'};\ntimewindow = [110 150];\nchan = [26];\n"
                      "baselinecorr = [-200 0];\n")  # fmt: skip
    assert mod.measure_of(script).diffbin == 3


def test_the_n2pc_bin_rule() -> None:
    """``BDF_N2pc.txt`` bins 1 and 2: a target on the left (111, 112, 211,
    212) or on the right (121, 122, 221, 222), either colour, each answered
    correctly 200 to 1000 ms later."""
    rule = tool().n2pc_bins
    codes = [111, 201, 222, 201, 212, 201, 121, 202, 211, 201]
    onsets = [0.0, 0.3, 2.0, 3.0, 4.0, 5.2, 6.0, 6.5, 8.0, 8.199]
    assert rule(codes, onsets) == [1, 0, 2, 0, 0, 0, 0, 0, 0, 0]


def test_the_n2pc_contralateral_minus_ipsilateral() -> None:
    """Their ``((b1@RH+b2@LH)/2 - (b1@LH+b2@RH)/2)`` at PO7 and PO8: with
    left targets bin 1, the contralateral side is PO8 for them, PO7 for
    right targets (bin 2)."""
    mod = tool()
    n2pc = mod.COMPONENTS["N2pc"]
    info = mne.create_info(["PO7", "PO8", "Cz"], 256.0, "eeg")
    # each epoch constant: left targets PO7 1, PO8 4; right targets PO7 6, PO8 2
    data = np.array([[[1.0], [4.0], [0.0]]] * 2 + [[[6.0], [2.0], [0.0]]] * 2) * 1e-6
    epochs = mne.EpochsArray(data, info, events=np.array([[i, 0, 1 + i // 2]
                             for i in range(4)]), event_id={"left": 1, "right": 2},
                             verbose="error")  # fmt: skip
    wave = mod.difference_wave(epochs, n2pc, "PO7")
    # contra (4 + 6) / 2 = 5, ipsi (1 + 2) / 2 = 1.5
    np.testing.assert_allclose(wave, [3.5])
    p3 = mod.COMPONENTS["P3"]
    epochs.event_id = {"rare": 1, "frequent": 2}
    np.testing.assert_allclose(mod.difference_wave(epochs, p3, "PO8"), [2.0])
    low, high = mod.published_ci(n2pc)  # -1.14, SD 1.15, N 35
    assert (round(low, 2), round(high, 2)) == (-1.54, -0.74)


def test_the_lrp_bin_rule() -> None:
    """``BDF_LRP.txt`` bins 1 and 2, response-locked: a correct left-hand
    response (111 after target 11, 121 after 21) or right-hand one (212
    after 12, 222 after 22), 200 to 1000 ms after its target, the event
    before."""
    rule = tool().lrp_bins
    codes = [11, 111, 22, 222, 21, 121, 12, 212, 11, 211, 12, 111, 21, 121]
    onsets = [0.0, 0.2, 2.0, 3.0, 4.0, 4.199, 6.0, 7.001, 8.0, 8.5, 10.0, 10.5,
              12.0, 12.4]  # fmt: skip
    assert rule(codes, onsets) == [
        0, 1,  # left, at 200 ms (the window's start, included)
        0, 2,  # right, at 1000 ms (the end, included)
        0, 0,  # left, at 199 ms: too early
        0, 0,  # right, at 1001 ms: too late
        0, 0,  # an error (211: the right hand for a left target)
        0, 0,  # 111 after a right target: not its stimulus
        0, 1,  # left, incompatible flankers
    ]  # fmt: skip


def test_the_lrp_s_epochs_and_window() -> None:
    """Their ``pop_epochbin(EEG, [-800 200], [-800 -600])`` and the
    measurement window -100 to 0 ms (negative times read)."""
    mod = tool()
    lrp = mod.COMPONENTS["LRP"]
    params = mod.part2_pipeline(lrp, [1])["nodes"][-1]["params"]
    assert params == {"events": "left hand,right hand", "tmin": -0.8, "tmax": 0.2,
                      "baseline": "custom", "baseline_start": -0.8,
                      "baseline_end": -0.6}  # fmt: skip
    mmn = mod.part2_pipeline(mod.COMPONENTS["MMN"], [1])["nodes"][-1]["params"]
    assert (mmn["tmin"], mmn["tmax"], mmn["baseline_start"], mmn["baseline_end"]) == (
        -0.2, 0.8, -0.2, 0.0)  # fmt: skip
    assert lrp.pair == ("C3", "C4")
    low, high = mod.published_ci(lrp)  # -2.40, SD 0.94, N 37
    assert (round(low, 2), round(high, 2)) == (-2.71, -2.09)


def test_reads_a_window_before_the_event(tmp_path: Path) -> None:
    script = tmp_path / "12_Measure_ERPs.m"
    script.write_text("SUB = {'1'};\ntimewindow = [-100 0];\nchan = [5];\n"
                      "diffbin = [1];\nbaselinecorr = [-800 -600];\n")  # fmt: skip
    m = tool().measure_of(script)
    assert m.window == (-0.1, 0.0) and m.baseline == (-0.8, -0.6) and m.diffbin == 1


def test_the_ern_bin_rule_and_epochs() -> None:
    """``BDF_ERN.txt`` bins 1 and 2, response-locked: an incorrect response
    (211, 112, 221, 122) or a correct one (111, 212, 121, 222), 200 to 1000
    ms after any target (11, 12, 21, 22), the event before; epochs -600 to
    400 ms, baseline -400 to -200 ms."""
    mod = tool()
    codes = [11, 211, 12, 212, 21, 121, 22, 122, 11, 111, 201, 111]
    onsets = [0.0, 0.3, 2.0, 3.0, 4.0, 4.199, 6.0, 6.5, 8.0, 9.001, 10.0, 10.5]
    assert mod.ern_bins(codes, onsets) == [
        0, 1,  # incorrect, at 300 ms
        0, 2,  # correct, at 1000 ms (the end, included)
        0, 0,  # correct, at 199 ms: too early
        0, 1,  # incorrect, incompatible flankers
        0, 0,  # correct, at 1001 ms: too late
        0, 0,  # a response after something else than a target
    ]  # fmt: skip
    ern = mod.COMPONENTS["ERN"]
    params = mod.part2_pipeline(ern, [1])["nodes"][-1]["params"]
    assert (params["tmin"], params["tmax"]) == (-0.6, 0.4)
    assert (params["baseline_start"], params["baseline_end"]) == (-0.4, -0.2)
    low, high = mod.published_ci(ern)  # -9.26, SD 5.90, N 36
    assert (round(low, 2), round(high, 2)) == (-11.26, -7.26)
