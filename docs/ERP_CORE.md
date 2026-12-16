# ERP CORE replication

MeegXer reproduces the seven ERP components of ERP CORE (Kappenman,
Farrens, Zhang, Stewart & Luck 2021, *NeuroImage* 225:117465,
doi:10.1016/j.neuroimage.2020.117465) from their raw recordings, at two
levels (M12.3, `docs/dev/ROADMAP.md`). This page summarizes the results. The
runs, per-subject results and checks are in `docs/dev/TESTING.md` §AJ (rows
AJ3 to AJ16). They were run on 2026-12-07 with `tools/erpcore_replication.py`
on every subject ERP CORE measured.

ERP CORE's data and materials are CC BY-SA 4.0 ("ERP CORE by Emily S.
Kappenman and Steven J. Luck"). None of them is in this repository: the tool
fetches them when it runs. Their scripts come from GitHub `lucklab/ERP_CORE`
at `c18b43d`, and their data from OSF (doi:10.18115/D5JW4R). This page gives
group values only.

## The two levels

- **Level A: ERP CORE's own steps, run in MeegXer.**
  - The steps: resample to 256 Hz, re-reference, and a 0.1 Hz high-pass. Then
    their ICA decomposition, with the components they removed. Then the
    channels they interpolated, epochs on their bins less the epochs their
    artifact detection flagged, and the ERPs and the mean-amplitude score of
    the difference wave.
  - Each stage is compared with ERP CORE's file for it, and each person's
    score with theirs.
  - Their choices (components, bad channels, rejected epochs) are read from
    their files. MeegXer does not have ERPLAB's three artifact detectors, so
    it uses their decisions rather than its own.
- **Level B: MeegXer's own automatic pipeline on the same raw recordings.**
  - The same first steps (resample, re-reference, high-pass). Then ICA
    (Picard), with ICLabel removing only eye components at probability 0.9.
  - Then the Amplitude detector with its defaults. Epochs overlapping its
    marks are left out, and no channel is interpolated.
  - Then the same epochs, ERPs, score and subjects.
  - It passes when the group mean falls within the 95% confidence interval
    of the published mean. The paper reports no CI, so it is computed
    (t-based) from the published mean, SD and N.

The scores follow ERP CORE's measurement scripts (ERPLAB's `meanbl`): the
mean amplitude of the difference wave over the window, less its mean over
the baseline. For the P3, N400, N170, N2pc, LRP and ERN, the stimulus codes
are first moved 26 ms later, as their script 1 does, to correct the
display's delay. This is done to the input, as a fact of their recording,
not as a processing step.

## The components

| Component | Difference wave | Channel | Window (ms) | Epoch, baseline (ms) | N |
|---|---|---|---|---|---|
| MMN | deviants − standards | FCz | 125 to 225 | −200 to 800, −200 to 0 | 39 |
| P3 | rare − frequent letters | Pz | 300 to 600 | −200 to 800, −200 to 0 | 34 |
| N400 | unrelated − related words | CPz | 300 to 500 | −200 to 800, −200 to 0 | 39 |
| N170 | faces − cars | PO8 | 110 to 150 | −200 to 800, −200 to 0 | 37 |
| N2pc | contralateral − ipsilateral to the target | PO7/PO8 | 200 to 275 | −200 to 800, −200 to 0 | 35 |
| LRP | contralateral − ipsilateral to the hand (response-locked) | C3/C4 | −100 to 0 | −800 to 200, −800 to −600 | 37 |
| ERN | incorrect − correct responses (response-locked) | FCz | 0 to 100 | −600 to 400, −400 to −200 | 36 |

The N170 is re-referenced to the mean of all 33 recorded channels, as in
ERP CORE. Every other component is re-referenced to the mean of P9 and P10.

In all but the MMN, a trial counts only with a correct response. For the
stimulus-locked components, the response comes 200 to 1000 ms after the
stimulus (1500 ms for the N400). For the LRP and ERN, the target comes
200 to 1000 ms before the response.

## Results

All values are in µV. *Published* is the paper's Table 3 (mean, SD, d_z),
with N from its Table 1.

| Component | Published | Level A: group | Level A: largest score Δ | Level B: group | 95% CI | Level B |
|---|---|---|---|---|---|---|
| MMN | −1.86 (1.22, 1.52) | −1.855 (1.224, 1.52) | 0.0005 | −1.863 (1.219, 1.53) | [−2.26, −1.46] | pass |
| P3 | 6.29 (3.39, 1.86) | 6.291 (3.387, 1.86) | 0.0005 | 6.365 (3.528, 1.80) | [5.11, 7.47] | pass |
| N400 | −7.61 (3.27, 2.33) | −7.610 (3.268, 2.33) | 0.0005 | −8.349 (3.746, 2.23) | [−8.67, −6.55] | pass |
| N170 | −3.37 (2.71, 1.24) | −3.366 (2.712, 1.24) | 0.0005 | −3.325 (2.965, 1.12) | [−4.27, −2.47] | pass |
| N2pc | −1.14 (1.15, 1.00) | −1.139 (1.145, 1.00) | 0.0005 | −1.229 (1.206, 1.02) | [−1.54, −0.74] | pass |
| LRP | −2.40 (0.94, 2.56) | −2.402 (0.939, 2.56) | 0.0005 | −2.376 (1.057, 2.25) | [−2.71, −2.09] | pass |
| ERN | −9.26 (5.90, 1.57) | −9.264 (5.900, 1.57) | 0.0005 | −10.202 (6.455, 1.58) | [−11.26, −7.26] | pass |

The group values are the mean, with SD and d_z in brackets.

### Level A

Level A replicates every component. Every subject's score is within
0.0005 µV of ERP CORE's, so the group mean, SD and d_z equal those of their
scores (to the precision shown) and the published ones. No event is binned
differently from their event lists: the tool notes any that is.

The stages agree as follows:

- **Raw to high-pass.** Compared with their `_hpfilt.set`, the relative RMS
  difference is 1e-7 to 3e-4.
  - In the first and last 20 to 23 s, the resamplers and the zero-phase
    filters' padding differ, so the report measures how long each end takes
    to agree within 0.01 µV.
  - A few subjects take longer: 27 to 375 s. Each has a channel reaching
    tens to hundreds of mV, and the difference at the ends scales with the
    signal.
  - For the N170 there is one more source. Their average reference of 33
    channels is summed in single precision and rounds by up to 0.014 µV.
- **After their components are removed.** Relative RMS difference
  7e-8 to 2.2e-7.
- **ERPs.** The largest difference between MeegXer's difference wave and
  theirs is 0.0003 to 0.09 µV, and below 0.0001 µV for the ERN. On the
  subjects examined, the difference is a constant offset across the epoch.
  For the LRP, the baseline window accounts for nearly all of it (0.0152
  of 0.0154 µV): ERPLAB includes the sample just before −800 ms. For the P3 and MMN, the cause is not
  established. The scores are unaffected, because each score subtracts its
  own baseline mean.

### Level B

Level B passes for every component: MeegXer's automatic pipeline gives a
group mean within the published 95% CI.

Per subject, the scores differ from ERP CORE's by up to 1.5 µV (MMN) to
8.6 µV (ERN). This is expected, because the two pipelines remove different
ICA components and reject different epochs. The largest differences are in
subjects with very large signals, where the Amplitude detector leaves few
epochs, and, for the ERN, in subjects with few error trials. The per-subject
counts and differences are in `docs/dev/TESTING.md` §AJ.

## Running it

Each command fetches the files it needs into `~/.cache/meegxer/erp-core`,
100 to 180 MB per subject, once. Level B fits an ICA per subject, so both levels
on a whole component take 20 to 40 minutes. Run it once per component:

```bash
uv run python tools/erpcore_replication.py --component ERN --fetch -o erpcore-ern.md
```

`--component` takes MMN (the default), P3, N400, N170, N2pc, LRP or ERN.
Add `--subjects 1,2,3` to run only some subjects, or `--level A` or
`--level B` to run one level. The tool's docstring describes every step,
and `docs/dev/TESTING.md` §AJ says what to check in a report.
