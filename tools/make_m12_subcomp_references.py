"""EEGLAB references for removing ICA components (M12.3, the validation report).

EEGLAB's ``pop_subcomp`` removes the components it is given from the data
(``icawinv(:, keep) * icaact(keep, :)``). This runs it, unmodified, in the
pinned MeegXer Octave image on the first 4 s of ``tests/data/m6_ica.npz``
(19 channels, average-referenced), in two cases, and stores the data before and after in
``tests/data/m12_ref_subcomp.npz``, so CI compares MeegXer's Remove components
strip with them without Octave::

    uv run meegxer-plugin octave build --tag meegxer-octave:ref
    uv run python tools/make_m12_subcomp_references.py --image meegxer-octave:ref

1. ``rank``: the recording's EEGLAB decomposition (``tests/data/m6_ref_ica.npz``:
   18 components on the 19 channels, the data's rank).
2. ``square``: a full-rank decomposition (random, fixed seed) of the first 18
   channels only (``icachansind`` 1:18), so the last channel is outside it.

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
DATA = ROOT / "tests" / "data"
OUT = DATA / "m12_ref_subcomp.npz"
REMOVE = [2, 5, 9]  # EEGLAB's numbers (from 1)
SECONDS = 4.0  # the first seconds of the recording: plenty for 19 channels

SCRIPT = r"""
addpath(genpath(fullfile(getenv("MEEGXER_EEGLAB"), "functions")));
warning("off", "all"); more off; cd /work;  # dipfitdefs.m: no DIPFIT here
pop_editoptions("option_single", 0);  # double precision, as MeegXer computes
function A = readbin(name, shape)
  fid = fopen(name); A = fread(fid, shape, "float64"); fclose(fid);
end
X = readbin("/work/x.bin", [NCH, Inf]);
W = readbin("/work/w.bin", [NCOMP, NIN]);
EEG = eeg_emptyset();
EEG = rmfield(EEG, "dipfit");
EEG.data = X * 1e6; EEG.srate = SRATE; EEG.nbchan = NCH;  # microvolts
EEG.pnts = columns(X); EEG.trials = 1; EEG.xmin = 0;
EEG.xmax = (EEG.pnts - 1) / SRATE;
EEG.icaweights = W; EEG.icasphere = eye(NIN); EEG.icawinv = pinv(W);
EEG.icachansind = 1:NIN; EEG.icaact = [];
EEG = pop_subcomp(EEG, REMOVE, 0);
fid = fopen("/work/out.bin", "w"); fwrite(fid, double(EEG.data) / 1e6, "float64");
fclose(fid);
fid = fopen("/work/versions.txt", "w");
fprintf(fid, "GNU Octave %s; EEGLAB %s", OCTAVE_VERSION, eeg_getversion());
fclose(fid);
"""

DIPFITDEFS = """function dipfitdefs
% no DIPFIT plugin in the image: an empty stand-in for eeg_checkset
end
"""


def run(
    image: str, x: np.ndarray, w: np.ndarray, sfreq: float
) -> tuple[np.ndarray, str]:
    """``pop_subcomp`` of ``REMOVE`` on ``x`` (volts) with ``icaweights`` ``w``
    on the first ``w.shape[1]`` channels; the data after it, in volts."""
    script = (SCRIPT.replace("NCOMP", str(w.shape[0])).replace("NIN", str(w.shape[1]))
              .replace("NCH", str(x.shape[0])).replace("SRATE", repr(sfreq))
              .replace("REMOVE", "[" + " ".join(map(str, REMOVE)) + "]"))  # fmt: skip
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        work.chmod(0o777)  # the image runs as its own user
        x.T.astype(np.float64).tofile(work / "x.bin")  # column-major, as Octave reads
        w.T.astype(np.float64).tofile(work / "w.bin")
        (work / "make.m").write_text(script, encoding="utf-8")
        (work / "dipfitdefs.m").write_text(DIPFITDEFS, encoding="utf-8")
        subprocess.run(["docker", "run", "--rm", "--network", "none",
                        "-v", f"{work}:/work", image, "octave-cli", "--no-gui",
                        "--quiet", "--norc", "/work/make.m"], check=True)  # fmt: skip
        out = np.fromfile(work / "out.bin", dtype=np.float64)
        versions = (work / "versions.txt").read_text(encoding="utf-8")
    return out.reshape(x.shape, order="F"), versions


def square_weights(n: int) -> np.ndarray:
    """A full-rank unmixing matrix (n x n), fixed seed, well conditioned."""
    rng = np.random.default_rng(12)
    q, _ = np.linalg.qr(rng.standard_normal((n, n)))
    return q * rng.uniform(0.5, 2.0, n)[:, None]


def main() -> None:
    from meegxer.plugins.octave_image import PINS

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--image", required=True,
                        help="the image meegxer-plugin octave build made")  # fmt: skip
    args = parser.parse_args()
    rec = np.load(DATA / "m6_ica.npz")
    sfreq = float(rec["sfreq"])
    x = rec["data"][:, : int(SECONDS * sfreq)].astype(np.float64)
    w_rank = np.load(DATA / "m6_ref_ica.npz")["icaweights"]
    w_square = square_weights(x.shape[0] - 1)
    rank, versions = run(args.image, x, w_rank, sfreq)
    square, _ = run(args.image, x, w_square, sfreq)
    arrays: dict[str, Any] = {
        "removed": np.array(REMOVE), "w_rank": w_rank, "rank": rank,
        "w_square": w_square, "square": square,
        "versions": np.array(versions),
        "commits": np.array(f"eeglab {PINS['eeglab'][1]}"),
        "settings": np.array(
            f"pop_subcomp(EEG, {REMOVE}, 0); icasphere eye, icawinv pinv(icaweights); "
            f"first {SECONDS:g} s of m6_ica; rank: m6_ref_ica icaweights on 19 "
            "channels; square: 18 x 18 on channels 1:18; option_single 0"),
        "seconds": np.array(SECONDS),
    }  # fmt: skip
    np.savez_compressed(OUT, **arrays)
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB): {versions}")


if __name__ == "__main__":
    main()
