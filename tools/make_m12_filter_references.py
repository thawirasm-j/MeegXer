"""EEGLAB references for the FIR filters (M12.2, the validation report).

Runs EEGLAB's ``pop_eegfiltnew`` (firfilt: a windowed-sinc FIR, Hamming window,
zero phase by delay compensation, with EEGLAB's default transition bands and
filter orders) in the pinned MeegXer Octave image on ``tests/data/m6_eeg.npz``
and stores the filtered data, each filter's coefficients and the versions in
``tests/data/m12_ref_filters.npz``, so CI compares MeegXer with EEGLAB without
Octave or EEGLAB::

    uv run meegxer-plugin octave build --tag meegxer-octave:ref
    uv run python tools/make_m12_filter_references.py --image meegxer-octave:ref

The image is the one ``meegxer-plugin octave build`` makes (EEGLAB and firfilt at
the commits in ``meegxer.plugins.octave_image.PINS``); the container gets no
network and only a temporary folder.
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
OUT = ROOT / "tests" / "data" / "m12_ref_filters.npz"

# name: (locutoff, hicutoff, revfilt), as pop_eegfiltnew takes them (Hz; 0: none)
CASES: dict[str, tuple[float, float, int]] = {
    "highpass": (1.0, 0.0, 0),
    "lowpass": (0.0, 30.0, 0),
    "bandpass": (1.0, 30.0, 0),
    "bandstop": (15.0, 25.0, 1),
}

SCRIPT = r"""
addpath(genpath(fullfile(getenv("MEEGXER_EEGLAB"), "functions")));
addpath(fullfile(getenv("MEEGXER_EEGLAB"), "plugins", "firfilt"));
warning("off", "all"); more off; pkg load signal;
fid = fopen("/work/x.bin"); X = fread(fid, [NCH, Inf], "float64"); fclose(fid);
EEG = eeg_emptyset();
EEG.data = X; EEG.srate = SRATE; EEG.nbchan = NCH; EEG.pnts = columns(X);
EEG.trials = 1; EEG.xmin = 0; EEG.xmax = (EEG.pnts - 1) / SRATE;
cases = CASES;
fid = fopen("/work/out.bin", "w");
for k = 1:rows(cases)
  lo = cases(k, 1); hi = cases(k, 2); rev = cases(k, 3);
  if hi == 0
    hi = [];
  end
  if lo == 0
    lo = [];
  end
  [out, ~, b] = pop_eegfiltnew(EEG, lo, hi, [], rev, [], 0);
  fwrite(fid, numel(b), "float64"); fwrite(fid, b, "float64");
  fwrite(fid, double(out.data), "float64");
end
fclose(fid);
fid = fopen("/work/versions.txt", "w");
fprintf(fid, "GNU Octave %s; EEGLAB %s", OCTAVE_VERSION, eeg_getversion());
fclose(fid);
"""


def run(image: str, x: np.ndarray, sfreq: float) -> tuple[dict[str, np.ndarray], str]:
    rows = "; ".join(f"{lo:g} {hi:g} {rev}" for lo, hi, rev in CASES.values())
    script = (SCRIPT.replace("NCH", str(x.shape[0]))
              .replace("SRATE", repr(sfreq)).replace("CASES", f"[{rows}]"))  # fmt: skip
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        work.chmod(0o777)  # the image runs as its own user
        x.T.astype(np.float64).tofile(work / "x.bin")  # column-major, as Octave reads
        (work / "make.m").write_text(script, encoding="utf-8")
        subprocess.run(["docker", "run", "--rm", "--network", "none",
                        "-v", f"{work}:/work", image, "octave-cli", "--no-gui",
                        "--quiet", "--norc", "/work/make.m"], check=True)  # fmt: skip
        raw = np.fromfile(work / "out.bin", dtype=np.float64)
        versions = (work / "versions.txt").read_text(encoding="utf-8")
    out, at = {}, 0
    for name in CASES:
        n = int(raw[at])
        out[f"{name}_b"] = raw[at + 1 : at + 1 + n]
        at += 1 + n
        size = x.size
        # float32, as EEGLAB keeps EEG.data (and as the recording is stored)
        out[name] = raw[at : at + size].reshape(x.shape, order="F").astype(np.float32)
        at += size
    assert at == raw.size
    return out, versions


def main() -> None:
    from meegxer.plugins.octave_image import PINS

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--image", required=True,
                        help="the image meegxer-plugin octave build made")  # fmt: skip
    args = parser.parse_args()
    rec = np.load(DATA)
    x = rec["data"].astype(np.float64)
    sfreq = float(rec["sfreq"])
    out, versions = run(args.image, x, sfreq)
    commits = f"eeglab {PINS['eeglab'][1]}; firfilt {PINS['firfilt'][1]}"
    settings = "; ".join(
        f"{name}: pop_eegfiltnew(EEG, {lo or '[]'}, {hi or '[]'}, [], {rev})"
        for name, (lo, hi, rev) in CASES.items()
    )
    arrays: dict[str, Any] = {**out, "versions": np.array(versions),
                              "commits": np.array(commits),
                              "settings": np.array(settings)}  # fmt: skip
    np.savez_compressed(OUT, **arrays)
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB): {versions}")
    for name in CASES:
        print(f"  {name}: {out[name + '_b'].size} taps")


if __name__ == "__main__":
    main()
