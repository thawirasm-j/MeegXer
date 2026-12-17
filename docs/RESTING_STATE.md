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

**Result (2026-12-17): passed.** In all three sessions, at Fz, Cz and Pz,
MeegXer finds eyes-open alpha lower (p < 10⁻¹⁸), its group mean falls
within the reference's 95% CI (within 0.1 dB of the reference's mean), and
98–100% of the people agree within 1 dB (median 0.04 dB). The eyes-closed
topography correlates at r = 1.000. 59 people are compared in each session:
one file in each session is truncated on OpenNeuro (below).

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

## Results

Sessions 1, 2 and 3, 59 people each (eyes closed minus eyes open, alpha
8–13 Hz, dB):

| Session | Site | MeegXer | Reference [95% CI] | p (eyes open lower) | Within 1 dB | Median, largest gap |
|---|---|---|---|---|---|---|
| 1 | Fz | +4.43 | +4.40 [+3.88, +4.91] | 7.2e-25 | 100% | 0.04, 0.65 |
| 1 | Cz | +4.61 | +4.51 [+4.03, +5.00] | 3.3e-27 | 100% | 0.04, 0.84 |
| 1 | Pz | +4.97 | +4.87 [+4.26, +5.47] | 3.2e-24 | 98% | 0.04, 2.12 |
| 2 | Fz | +4.37 | +4.33 [+3.83, +4.82] | 7.1e-25 | 100% | 0.04, 0.69 |
| 2 | Cz | +4.69 | +4.58 [+4.07, +5.09] | 3.1e-26 | 98% | 0.04, 3.15 |
| 2 | Pz | +5.00 | +4.98 [+4.36, +5.60] | 1.7e-23 | 100% | 0.04, 0.62 |
| 3 | Fz | +3.61 | +3.53 [+2.99, +4.08] | 1.2e-19 | 100% | 0.06, 0.76 |
| 3 | Cz | +4.17 | +4.07 [+3.54, +4.61] | 9.4e-23 | 98% | 0.05, 2.00 |
| 3 | Pz | +4.29 | +4.23 [+3.55, +4.92] | 1.2e-18 | 98% | 0.04, 1.26 |

The eyes-closed topography correlates at r = 1.000 over the 61 electrodes
in each session.

**The people outside 1 dB.** Three people are outside 1 dB at one site
each, and a fourth person is outside at two sites. In each of them,
eyes closed agrees within 0.04 dB, and only eyes open differs. These are
the recordings where MeegXer's ICA removed more components (2, 4 and 8).
So the gap is in which eye components were removed, not in the filter or
the spectrum:

- sub-31 session 2, Cz: 3.15 dB;
- sub-36 session 1, Pz: 2.12 dB;
- sub-59 session 3, Cz and Pz: 2.00 and 1.26 dB.

**ICA.** MeegXer removed 1.36 components per eyes-open recording on average
(SD 1.20). The paper reports 0.978 (SD 0.146):

| Components removed | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
|---|---|---|---|---|---|---|---|---|---|
| Recordings | 16 | 124 | 23 | 8 | 2 | 2 | 3 | 1 | 1 |

Most recordings lose one component, as theirs do. MeegXer's ICA is picard
with ICLabel at probability 0.9; theirs is EEGLAB's runica with ICLabel, at a
threshold the paper does not give. So the spread differs. The 1-dB check
allows for this, with 95% of the people.

**Their table, not judged.** `Rhythm.mat` gives about twice the eyes-closed
minus eyes-open alpha (session 1: Fz +8.74, Cz +8.94, Pz +9.71 dB; session 2:
+8.63, +9.11, +9.96; session 3: +7.02, +8.09, +8.38). Its eyes-closed
topography still correlates with MeegXer's at r = 0.999 in each session. The
pattern is the same; the size is not, as with their own preprocessed files
(above).

**Files that could not be read.** Three of the authors' preprocessed files
are truncated on OpenNeuro: `sub27_03_EO.set`, `sub28_01_EO.set` and
`sub33_02_EO.set`. Each matches the size the server gives, and an element
inside it claims more bytes than the file holds (as with `PxSensor.mat`).
MeegXer measured those recordings from the raw files. The tool lists them in
the report and leaves each person out of that session's comparison.

Subject 33's raw files label CPz as "Cpz". The tool matches electrode
positions to labels in any case.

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
- **Run time.** About 1.5 hours with `--jobs 4` on 4 CPUs (eyes open takes
  longest, because of ICA). Each worker uses one BLAS thread; with a thread
  per CPU in each worker, the run took four times as long.
- **Tests.** `tests/test_resting_replication.py` checks the tool on made-up
  data.
