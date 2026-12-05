"""EEGLAB references for epochs and ERPs (M12.2, the validation report).

ERPLAB's ``pop_epochbin`` cuts the epochs with EEGLAB's ``pop_epoch`` and
removes the baseline with ``pop_rmbase`` (``'pre'``: from the epoch's start to
0 ms); its ``pop_averager`` divides each bin's sum by its count. ERPLAB itself
does not run in GNU Octave (its event-list parsing uses MATLAB-only regular
expressions), so this runs those EEGLAB calls, unmodified, in the pinned
MeegXer Octave image, and the mean per event type, on ``tests/data/m6_eeg.npz``
with events placed on it, and stores the epochs, the kept events and the
averages in ``tests/data/m12_ref_epochs.npz``, so CI compares MeegXer with them
without Octave::

    uv run meegxer-plugin octave build --tag meegxer-octave:ref
    uv run python tools/make_m12_epoch_references.py --image meegxer-octave:ref

The container gets no network and only a temporary folder.
"""

from __future__ import annotations

import argparse
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "tests" / "data" / "m6_eeg.npz"
OUT = ROOT / "tests" / "data" / "m12_ref_epochs.npz"

TMIN, TMAX = -0.25, 0.5  # s: whole samples at 128 Hz (-32, 64)
# Event onsets (0-based samples) and their types: two conditions alternating;
# the first and the last epoch reach past the recording's ends (left out).
ONSETS = np.array([20, *range(100, 3700, 160), 3800])
TYPES = np.array(["1" if k % 2 else "2" for k in range(len(ONSETS))])

SCRIPT = r"""
addpath(genpath(fullfile(getenv("MEEGXER_EEGLAB"), "functions")));
warning("off", "all"); more off; cd /work;  # dipfitdefs.m: no DIPFIT here
pop_editoptions("option_single", 0);  # double precision, as MeegXer computes
fid = fopen("/work/x.bin"); X = fread(fid, [NCH, Inf], "float64"); fclose(fid);
EEG = eeg_emptyset();
EEG.data = X; EEG.srate = SRATE; EEG.nbchan = NCH; EEG.pnts = columns(X);
EEG.trials = 1; EEG.xmin = 0; EEG.xmax = (EEG.pnts - 1) / SRATE;
onsets = ONSETS; types = TYPES;
for k = 1:numel(onsets)
  EEG.event(k).type = types{k};
  EEG.event(k).latency = onsets(k) + 1;  # EEGLAB counts samples from 1
  EEG.event(k).index = k - 1;  # 0-based, as MeegXer's: which were kept
end
EEG = rmfield(EEG, "dipfit");
EEG = eeg_checkset(EEG, "eventconsistency");
# what ERPLAB's pop_epochbin(EEG, [TMIN TMAX] * 1000, "pre") calls
E = pop_epoch(EEG, {"1", "2"}, [TMIN TMAX], "epochinfo", "yes");
E = pop_rmbase(E, [TMIN * 1000 0]);
kept = zeros(1, E.trials);
for k = 1:E.trials
  lats = E.epoch(k).eventlatency; idx = E.epoch(k).eventindex;
  if ! iscell(lats), lats = {lats}; idx = {idx}; end  # one event: no cell
  kept(k) = idx{find(cell2mat(lats) == 0, 1)};
end
fid = fopen("/work/out.bin", "w");
fwrite(fid, [E.trials, size(E.data, 2)], "float64");
fwrite(fid, kept, "float64");
fwrite(fid, double(E.data), "float64");
fwrite(fid, E.times, "float64");
for t = {"1", "2"}  # ERPLAB's averager: each bin's sum over its count
  sel = strcmp(types(kept + 1), t{1});
  fwrite(fid, mean(double(E.data(:, :, sel)), 3), "float64");
end
fclose(fid);
fid = fopen("/work/versions.txt", "w");
fprintf(fid, "GNU Octave %s; EEGLAB %s", OCTAVE_VERSION, eeg_getversion());
fclose(fid);
"""

DIPFITDEFS = """function dipfitdefs
% no DIPFIT plugin in the image: an empty stand-in for eeg_checkset
end
"""


def run(image: str, x: np.ndarray, sfreq: float) -> tuple[dict[str, Any], str]:
    n_ch = x.shape[0]
    types = "{" + ", ".join(f'"{t}"' for t in TYPES) + "}"
    script = (SCRIPT.replace("NCH", str(n_ch)).replace("SRATE", repr(sfreq))
              .replace("ONSETS", "[" + " ".join(map(str, ONSETS)) + "]")
              .replace("TYPES", types).replace("TMIN", repr(TMIN))
              .replace("TMAX", repr(TMAX)))  # fmt: skip
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        work.chmod(0o777)  # the image runs as its own user
        x.T.astype(np.float64).tofile(work / "x.bin")  # column-major, as Octave reads
        (work / "make.m").write_text(script, encoding="utf-8")
        (work / "dipfitdefs.m").write_text(DIPFITDEFS, encoding="utf-8")
        subprocess.run(["docker", "run", "--rm", "--network", "none",
                        "-v", f"{work}:/work", image, "octave-cli", "--no-gui",
                        "--quiet", "--norc", "/work/make.m"], check=True)  # fmt: skip
        raw = np.fromfile(work / "out.bin", dtype=np.float64)
        versions = (work / "versions.txt").read_text(encoding="utf-8")
    n_ep, n_t = int(raw[0]), int(raw[1])
    at = 2
    kept = raw[at : at + n_ep].astype(int)
    at += n_ep
    size = n_ch * n_t * n_ep
    epochs = raw[at : at + size].reshape((n_ch, n_t, n_ep), order="F")
    at += size
    times = raw[at : at + n_t] / 1000.0  # s
    at += n_t
    erps = []
    for _ in range(2):
        erps.append(raw[at : at + n_ch * n_t].reshape((n_ch, n_t), order="F"))
        at += n_ch * n_t
    assert at == raw.size
    out = {"onsets": ONSETS, "types": TYPES, "kept": kept,
           "epochs": epochs.transpose(2, 0, 1), "times": times,
           "erp_1": erps[0], "erp_2": erps[1]}  # fmt: skip
    return out, versions


def main() -> None:
    from meegxer.plugins.octave_image import PINS

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--image", required=True,
                        help="the image meegxer-plugin octave build made")  # fmt: skip
    args = parser.parse_args()
    rec = np.load(DATA)
    out, versions = run(args.image, rec["data"].astype(np.float64),
                        float(rec["sfreq"]))  # fmt: skip
    arrays: dict[str, Any] = {
        **out, "versions": np.array(versions),
        "commits": np.array(f"eeglab {PINS['eeglab'][1]}"),
        "settings": np.array(
            f"pop_epoch(EEG, {{'1', '2'}}, [{TMIN} {TMAX}]); "
            f"pop_rmbase(EEG, [{TMIN * 1000:g} 0]); mean per type "
            "(ERPLAB pop_epochbin 'pre' and pop_averager's steps); "
            "option_single 0"),
    }  # fmt: skip
    np.savez_compressed(OUT, **arrays)
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB): {versions}")
    print(
        f"  {len(out['kept'])} of {len(ONSETS)} events epoched, "
        f"{out['epochs'].shape[-1]} samples each"
    )


if __name__ == "__main__":
    main()
