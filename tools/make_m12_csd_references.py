"""CSD toolbox references for the CSD strip (M12.2, the validation report).

Runs Kayser's CSD toolbox (Kayser & Tenke 2006; spherical splines after
Perrin et al. 1989; ``GetGH`` then ``CSD``) in the pinned MeegXer Octave image
on a 19-channel recording made here (a smooth field over the scalp plus a
little noise, ``colin27_1020`` positions), and stores the recording, the
positions and the toolbox's output in ``tests/data/m12_ref_csd.npz``, so CI
compares MeegXer with the toolbox without Octave or the toolbox::

    uv run meegxer-plugin octave build --tag meegxer-octave:ref
    uv run python tools/make_m12_csd_references.py --image meegxer-octave:ref \\
        --toolbox csdtoolbox.zip

The toolbox (GPL; version 1.1, 2010) is not in this repository: download
``csdtoolbox.zip`` from its page,
https://psychophysiology.cpmc.columbia.edu/software/csdtoolbox, and pass it
with ``--toolbox``; the tool checks its SHA-256 (``TOOLBOX_SHA256``). The
container gets no network, the toolbox read-only and a temporary folder.

Each electrode's direction from the centre of the sphere MeegXer fits to the
good electrodes (``meegxer.nodes.spatial.fit_sphere``) is given to the
toolbox as its azimuth and elevation (``M.theta``, ``M.phi``, degrees), so both
see the same unit-sphere geometry. The toolbox's output is per unit sphere
(``head`` = 1); MeegXer's is in V/m², so the test multiplies MeegXer's by the
sphere's radius squared.
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tests" / "data" / "m12_ref_csd.npz"
TOOLBOX_SHA256 = "d85f87512b7dd01e7fd8f4321c69b3998e5918de5666cf9ef0d11cb70b25060b"
SFREQ = 250.0
EEG = ("Fp1", "Fp2", "F7", "F3", "Fz", "F4", "F8", "T7", "C3", "Cz", "C4", "T8",
       "P7", "P3", "Pz", "P4", "P8", "O1", "O2")  # fmt: skip
# name: bad channels (the toolbox gets the good ones only, as MNE does)
CASES: dict[str, tuple[str, ...]] = {"all": (), "o2_bad": ("O2",)}
LAMBDA, M_CONSTANT = 1e-5, 4  # the toolbox's defaults (CSD.m, GetGH.m)

SCRIPT = r"""
addpath("/csd/CSDtoolbox/func");
warning("off", "all"); more off;
fid = fopen("/work/x.bin"); X = fread(fid, [NCH, Inf], "float64"); fclose(fid);
fid = fopen("/work/sph.bin"); S = fread(fid, [NCH, 2], "float64"); fclose(fid);
M.lab = cellstr(num2str((1:NCH)')); M.theta = S(:, 1); M.phi = S(:, 2);
[G, H] = GetGH(M, MCONST);
Y = CSD(X, G, H, LAMBDA);
fid = fopen("/work/out.bin", "w"); fwrite(fid, Y, "float64"); fclose(fid);
fid = fopen("/work/versions.txt", "w");
fprintf(fid, "GNU Octave %s; CSD toolbox 1.1", OCTAVE_VERSION);
fclose(fid);
"""


def recording(seed: int = 12, n: int = 250) -> tuple[np.ndarray, np.ndarray]:
    """Positions (m, head frame) and a smooth field plus noise (V), 1 s."""
    import mne

    pos = mne.channels.make_standard_montage("colin27_1020").get_positions()
    xyz = np.array([pos["ch_pos"][lb] for lb in EEG])
    rng = np.random.default_rng(seed)
    data = (xyz @ rng.standard_normal((3, n))) * 1e-4
    data += rng.standard_normal((len(EEG), n)) * 1e-7
    return xyz, data


def spherical(xyz: np.ndarray, centre: np.ndarray) -> np.ndarray:
    """Azimuth and elevation (degrees) of each direction from the centre."""
    d = xyz - centre
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    theta = np.degrees(np.arctan2(d[:, 1], d[:, 0]))
    phi = np.degrees(np.arcsin(np.clip(d[:, 2], -1.0, 1.0)))
    return np.column_stack([theta, phi])


def run(
    image: str, toolbox: Path, x: np.ndarray, sph: np.ndarray
) -> tuple[np.ndarray, str]:
    script = (SCRIPT.replace("NCH", str(x.shape[0]))
              .replace("MCONST", str(M_CONSTANT))
              .replace("LAMBDA", repr(LAMBDA)))  # fmt: skip
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        work.chmod(0o777)  # the image runs as its own user
        x.T.astype(np.float64).tofile(work / "x.bin")  # column-major, as Octave reads
        sph.T.astype(np.float64).tofile(work / "sph.bin")
        (work / "make.m").write_text(script, encoding="utf-8")
        subprocess.run(["docker", "run", "--rm", "--network", "none",
                        "-v", f"{work}:/work", "-v", f"{toolbox}:/csd:ro", image,
                        "octave-cli", "--no-gui", "--quiet", "--norc",
                        "/work/make.m"],
                       check=True, stdout=subprocess.DEVNULL)  # fmt: skip
        y = np.fromfile(work / "out.bin", dtype=np.float64).reshape(x.shape, order="F")
        versions = (work / "versions.txt").read_text(encoding="utf-8")
    return y, versions


def unpack(archive: Path, into: Path) -> Path:
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest != TOOLBOX_SHA256:
        sys.exit(f"{archive}: SHA-256 {digest}, expected {TOOLBOX_SHA256} "
                 "(CSD toolbox 1.1)")  # fmt: skip
    with zipfile.ZipFile(archive) as z:
        z.extractall(into)
    into.chmod(0o755)
    for p in into.rglob("*"):
        p.chmod(0o755 if p.is_dir() else 0o644)
    return into


def main() -> None:
    sys.path.insert(0, str(ROOT / "packages" / "meegxer-nodes" / "src"))
    from meegxer.nodes.spatial import fit_sphere

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--image", required=True,
                        help="the image meegxer-plugin octave build made")  # fmt: skip
    parser.add_argument("--toolbox", required=True, type=Path,
                        help="csdtoolbox.zip, as downloaded (version 1.1)")  # fmt: skip
    args = parser.parse_args()
    xyz, data = recording()
    arrays: dict[str, Any] = {"labels": np.array(EEG), "positions": xyz,
                              "data": data, "sfreq": np.array(SFREQ)}  # fmt: skip
    with tempfile.TemporaryDirectory() as tmp:
        toolbox = unpack(args.toolbox, Path(tmp) / "csd")
        for name, bads in CASES.items():
            good = [i for i, lb in enumerate(EEG) if lb not in bads]
            centre, radius = fit_sphere(xyz[good])
            y, versions = run(args.image, toolbox, data[good],
                              spherical(xyz[good], centre))  # fmt: skip
            arrays[name] = y
            arrays[f"{name}_radius"] = np.array(radius)
    arrays["versions"] = np.array(versions)
    arrays["settings"] = np.array(
        f"GetGH(M, {M_CONSTANT}) (50 Legendre terms); CSD(X, G, H, {LAMBDA!r}) "
        "(head = 1: per unit sphere); bad channels left out"
    )
    np.savez_compressed(OUT, **arrays)
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB): {versions}")


if __name__ == "__main__":
    main()
