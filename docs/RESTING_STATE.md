# Resting-state replication

MeegXer reproduces the eyes-open and eyes-closed alpha result of a public
resting-state dataset from its raw recordings (M12.3, `docs/dev/ROADMAP.md`).
This covers the spectral and ICA path; the ERP path is `docs/ERP_CORE.md`.

The dataset is OpenNeuro ds004148 (doi:10.18112/openneuro.ds004148.v1.0.0,
CC0), described in Wang, Duan, Dong, Ding & Lei (2022), "A test-retest
resting, and cognitive state EEG dataset during multiple subject-driven
states", *Scientific Data* 9:566, doi:10.1038/s41597-022-01607-9. It holds
60 people in three sessions, with five minutes each of eyes open and eyes
closed, 61 electrodes (recorded against FCz) at 500 Hz. Nothing of it is in
this repository: `tools/resting_replication.py` fetches what it reads.

RESULT_SUMMARY

## What MeegXer runs

The paper's stated steps (its *Preprocessing*, done in EEGLAB 2019), on each
raw recording:

1. A zero-phase FIR band-pass, 0.3 to 45 Hz (*FIR filter (zero-phase)*).
2. The average reference (*Re-reference*).
3. For eyes open only, ICA with ICLabel removing the eye components (*ICA*:
   picard, eye components at probability 0.9). This is their only ICA step.
4. The power spectrum by Welch's method, 4-s segments without overlap, in
   dB (*PSD*, Hamming taper, 10 log10 µV²/Hz). The tool then averages it
   over each band's bins: delta 1–4, theta 4–8, alpha1 8–11, alpha2 11–13,
   beta1 13–20, beta2 20–30 and gamma 30–45 Hz, and alpha 8–13 Hz (each
   [low, high)).

They found no bad channel and rejected no epoch, so neither step runs.

Their table has 62 electrodes, with FCz (the recording reference) restored.
MeegXer has no strip that adds the reference back, so it averages over the
61 recorded electrodes, and FCz is left out of the comparison.

## The reference, and why not their table

The dataset's derivatives hold the authors' own intermediate files, but these
do not agree with one another:

- **`Rhythm.mat`**, their band powers per person (62 electrodes × 5 states ×
  3 sessions × 60 people × 7 bands), is not the band average of their own
  spectra, `PxSensor.mat`. The two differ by up to 5.4 dB for the first
  person.
- **`PxSensor.mat`** is truncated on OpenNeuro. Its compressed data claims
  884 MB, but the file holds 810 MB, so only 54 of the 60 people can be read.
- **Their preprocessed files** (`preprocessed_data/subNN_0S_EC.set`) skip
  two of the paper's steps:
  - they are not band-passed (the power above 45 Hz is intact);
  - they are not average-referenced (they are still referenced to FCz).
- **The gap.** Their spectra give about half the eyes-closed minus eyes-open
  alpha of `Rhythm.mat`: 3.4, 3.4 and 4.6 dB at Pz for the first three
  people, where `Rhythm.mat` says 7.6, 6.4 and 8.4 dB. So `Rhythm.mat` was
  not computed from the files shared with it.

So no per-person comparison with their table is possible.

**The reference (decided 2026-12-17).** The tool takes their preprocessed
files and applies the paper's average reference (NumPy). It then computes
the paper's spectrum with SciPy: Welch, a symmetric Hamming window, no
detrending (as MATLAB's `pwelch`), and band means as above. This tests
MeegXer's filter, ICA and spectrum against the authors' own cleaned data, on
the paper's reference.

The absolute levels differ by about 3 dB, because their files keep the power
outside 0.3–45 Hz. The differences between states do not. The table is shown,
but not judged.

## The checks

The tool checks each session at Fz, Cz and Pz. The paper's alpha analysis
uses these three sites.

- **Eyes open is lower.** Alpha with eyes open must be lower than with eyes
  closed: one-sided paired t-test, p < 0.001. The paper says: "The alpha
  power of eyes-open was significantly lower", p < 0.001.
- **The group mean.** MeegXer's group mean of eyes closed minus open must fall
  within the reference's 95% CI (t-based, from its per-person values).
- **Each person.** Each person's eyes closed minus open must be within 1 dB
  of the reference's, for at least 95% of the people. This tolerance is
  MeegXer's, set before the full run.

It also checks each session's eyes-closed alpha topography: the group mean
over the electrodes both have must correlate with the reference's at
r > 0.9.

RESULT_TABLES

## Running it

```bash
uv run python tools/resting_replication.py --fetch --jobs 4 -o resting.md
```

- **What `--fetch` downloads.** Each raw recording (37 MB) and the authors'
  preprocessed file for it (74 MB), 360 of each, plus their table. Each file
  is deleted once measured; `--keep` keeps them.
- **Using a copy you have.** `--data DIR` reads a local copy of the dataset
  instead.
- **Interrupted runs.** Results go to `--cache` (default
  `~/.cache/meegxer/ds004148`), so a run that stops continues where it
  stopped.
- **Run time.** RUN_TIME
- **Tests.** `tests/test_resting_replication.py` checks the tool on made-up
  data.
