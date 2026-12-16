# Validation report

Each built-in strip compared with a reference implementation of its
published method, with the tolerance the comparison must meet (M12.2,
`docs/dev/ROADMAP.md`). The rows are the test suite's own comparisons,
recorded as they run (`meegxer.core.validation`) and rendered by
`tools/validation_report.py`; CI renders it on every run (the
*Validation report* job's summary and artifact).

*Value* is what the *Measure* column says: mostly the largest absolute
difference from the reference, in the output's unit (V, V²/Hz, ...),
which *Relative* divides by the reference's largest magnitude; or a
bound (a correlation, an error ratio) against its limit. *Tolerance* is
what the test asserts (`numpy.testing.assert_allclose`'s rtol and atol,
or the bound).

## Summary

- 104 comparisons, all within tolerance; 36 of 36 built-in strips with a numerical method covered.

## Comparisons

### `eeglab.asr`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| the EEGLAB ASR plugin | EEGLAB clean_asr (clean_rawdata), whole recording | m6_eeg.npz (8 ch, 128 Hz, 30 s); 500-sample blocks | max \|MeegXer - reference\| | 0 | 0 | rtol=0, atol=1e-07 | pass |

### `meegxer.core.erp_probe`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| running mean | mne.Epochs.average | noise, 3 ch x 71 samples; 4 'go' epochs | max \|MeegXer - reference\| | 2.1e-22 | 1.3e-16 | rtol=1e-12, atol=1e-20 | pass |
| running SEM | scipy.stats.sem | noise, 3 ch x 71 samples; 4 'go' epochs | max \|MeegXer - reference\| | 1.1e-22 | 1e-16 | rtol=1e-10, atol=1e-20 | pass |
| running mean | mne.Epochs.average | noise, 3 ch x 71 samples; 2 'stop' epochs | max \|MeegXer - reference\| | 2.1e-22 | 9e-17 | rtol=1e-12, atol=1e-20 | pass |
| running SEM | scipy.stats.sem | noise, 3 ch x 71 samples; 2 'stop' epochs | max \|MeegXer - reference\| | 4.2e-22 | 2.1e-16 | rtol=1e-10, atol=1e-20 | pass |
| running mean | mean per type of the EEGLAB epochs (ERPLAB pop_averager) | m6 EEG, 8 ch, 128 Hz, 30 s; 25 events of 2 types; -0.25 to 0.5 s, baseline -0.25 to 0 s; 12 epochs of type 1 | max \|MeegXer - reference\| | 5.1e-21 | 3.4e-16 | rtol=1e-12, atol=1e-20 | pass |
| running mean | mean per type of the EEGLAB epochs (ERPLAB pop_averager) | m6 EEG, 8 ch, 128 Hz, 30 s; 25 events of 2 types; -0.25 to 0.5 s, baseline -0.25 to 0 s; 11 epochs of type 2 | max \|MeegXer - reference\| | 1e-20 | 3.4e-16 | rtol=1e-12, atol=1e-20 | pass |

### `meegxer.nodes.band_power`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | GNU Octave pwelch, alpha bins summed | m6_eeg.npz (8 ch, 128 Hz, 30 s); 2 s windows, 1 s step | max \|MeegXer - reference\| | 5.2e-26 | 4.1e-16 | rtol=1e-09, atol=0 | pass |

### `meegxer.nodes.channel_maths`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | mne.set_bipolar_reference (F7 - F8) | noise, 7 ch, 100 Hz, 3 s | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-18 | pass |
| output | numpy.mean (mean(P3, Pz, P4)) | noise, 7 ch, 100 Hz, 3 s | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-18 | pass |

### `meegxer.nodes.complexity`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | antropy (entropies, Hjorth, Lempel-Ziv) | white noise, 512 samples at 128 Hz | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=0 | pass |

### `meegxer.nodes.connectivity`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | mne_connectivity.spectral_connectivity_epochs | coupled alpha noise, 4 ch, 250 Hz, 8 s; coh 8-13 Hz | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=0 | pass |
| output | mne_connectivity.spectral_connectivity_epochs | coupled alpha noise, 4 ch, 250 Hz, 8 s; imcoh 8-13 Hz | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=0 | pass |
| output | mne_connectivity.spectral_connectivity_epochs | coupled alpha noise, 4 ch, 250 Hz, 8 s; plv 8-13 Hz | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=0 | pass |
| output | mne_connectivity.spectral_connectivity_epochs | coupled alpha noise, 4 ch, 250 Hz, 8 s; wpli 8-13 Hz | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=0 | pass |

### `meegxer.nodes.csd`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | mne.preprocessing.compute_current_source_density | smooth field + noise, 19 ch, 250 Hz, 6 s; O2 bad | max \|MeegXer - reference\| | 3.9e-18 | 3.9e-16 | rtol=1e-06, atol=1e-12 | pass |

### `meegxer.nodes.csp`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | mne.decoding.CSP (filters, up to sign) | 20 trials left/right, 10 Hz on E1 or E4, 6 ch, 100 Hz | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-08, atol=0 | pass |
| output | mne.decoding.CSP (log-variance features) | 20 trials left/right, 10 Hz on E1 or E4, 6 ch, 100 Hz | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-08, atol=0 | pass |

### `meegxer.nodes.derivative`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | numpy.gradient | noise, 6 ch, 100 Hz, 3 s | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-15 | pass |
| output | scipy.integrate.cumulative_trapezoid | noise, 6 ch, 100 Hz, 3 s | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-09, atol=1e-18 | pass |

### `meegxer.nodes.detect_amplitude`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | mne.preprocessing.annotate_amplitude | noise, 4 ch, 250 Hz, 10 s, spikes and a flat span; BAD_peak (start, length) in samples | max \|MeegXer - reference\| | 0 | 0 | rtol=0, atol=0 | pass |
| output | mne.preprocessing.annotate_amplitude | noise, 4 ch, 250 Hz, 10 s, spikes and a flat span; BAD_flat (start, length) in samples | max \|MeegXer - reference\| | 0 | 0 | rtol=0, atol=0 | pass |

### `meegxer.nodes.detect_blinks`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | mne.preprocessing.find_eog_events | noise + 5 blinks on VEOG, 250 Hz, 30 s; peak samples | max \|MeegXer - reference\| | 0 | 0 | rtol=0, atol=0 | pass |

### `meegxer.nodes.detect_muscle`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | mne.preprocessing.annotate_muscle_zscore | noise + a 125 Hz burst, 4 ch, 500 Hz, 20 s; (start, length) in samples | max \|MeegXer - reference\| | 0 | 0 | rtol=0, atol=0 | pass |

### `meegxer.nodes.detrend`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | scipy.signal.detrend (constant) | noise + line, 6 ch, 100 Hz, 3 s | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-09, atol=1e-18 | pass |
| output | scipy.signal.detrend (linear) | noise + line, 6 ch, 100 Hz, 3 s | max \|MeegXer - reference\| | 2.7e-20 | 7e-16 | rtol=1e-09, atol=1e-18 | pass |
| output | numpy.mean (baseline 0.5-1.2 s) | noise + line, 6 ch, 100 Hz, 3 s | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-18 | pass |

### `meegxer.nodes.eog_regression`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | mne.preprocessing.EOGRegression (fit, apply) | noise + random-walk EOG, 19 ch + EOG, 250 Hz, 20 s; fitted and applied on the same recording | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-09, atol=1e-18 | pass |

### `meegxer.nodes.epochs`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | EEGLAB pop_epoch + pop_rmbase (ERPLAB pop_epochbin, baseline 'pre') | m6 EEG, 8 ch, 128 Hz, 30 s; 25 events of 2 types; -0.25 to 0.5 s, baseline -0.25 to 0 s; the 96 samples both have | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-20 | pass |
| output | mne.Epochs (baseline=(a, b)) | 2 epochs, -0.2 to 0.5 s at 100 Hz; baseline (-0.1, 0.0) | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-20 | pass |
| output | mne.Epochs (baseline=(a, b)) | 2 epochs, -0.2 to 0.5 s at 100 Hz; baseline (0.1, 0.3) | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-20 | pass |
| output | mne.Epochs (baseline=(a, b)) | 2 epochs, -0.2 to 0.5 s at 100 Hz; baseline (-0.2, 0.5) | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-20 | pass |

### `meegxer.nodes.fir_filter`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | mne.filter.filter_data (firwin, minimum phase) | noise, 4 ch, 250 Hz, 8 s, after the 825 taps; kind=highpass, low=1.0 | max \|MeegXer - reference\| | 2.2e-20 | 5.4e-16 | rtol=1e-09, atol=1e-18 | pass |
| output | mne.filter.filter_data (firwin, minimum phase) | noise, 4 ch, 250 Hz, 8 s, after the 111 taps; kind=lowpass, high=30.0 | max \|MeegXer - reference\| | 1.5e-20 | 7.5e-16 | rtol=1e-09, atol=1e-18 | pass |
| output | mne.filter.filter_data (firwin, minimum phase) | noise, 4 ch, 250 Hz, 8 s, after the 825 taps; kind=bandpass, low=1.0, high=40.0 | max \|MeegXer - reference\| | 1.5e-20 | 7.1e-16 | rtol=1e-09, atol=1e-18 | pass |

### `meegxer.nodes.fir_filter_zerophase`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| highpass | EEGLAB pop_eegfiltnew (firfilt), default transition bands | m6 EEG, 8 ch, 128 Hz, 30 s; highpass 1 Hz; one filter length from each end; atol 0.1% of max \|reference\| | max \|MeegXer - reference\| | 8.8e-08 | 0.00048 | rtol=0, atol=1.81764e-07 | pass |
| lowpass | EEGLAB pop_eegfiltnew (firfilt), default transition bands | m6 EEG, 8 ch, 128 Hz, 30 s; lowpass 30 Hz; one filter length from each end; atol 0.5% of max \|reference\| | max \|MeegXer - reference\| | 6.5e-07 | 0.0031 | rtol=0, atol=1.0572e-06 | pass |
| highpass response | EEGLAB pop_eegfiltnew (firfilt), default transition bands | highpass 1 Hz at 128 Hz; 0, 1-64 Hz (both pass or stop) | max \|\|H\| - \|H_EEGLAB\|\| | 0.00021 |  | ≤ 0.01 | pass |
| lowpass response | EEGLAB pop_eegfiltnew (firfilt), default transition bands | lowpass 30 Hz at 128 Hz; 0-30, 37.5-64 Hz (both pass or stop) | max \|\|H\| - \|H_EEGLAB\|\| | 0.0024 |  | ≤ 0.01 | pass |
| bandpass response | EEGLAB pop_eegfiltnew (firfilt), default transition bands | bandpass 1-30 Hz at 128 Hz; 0, 1-30, 37.5-64 Hz (both pass or stop) | max \|\|H\| - \|H_EEGLAB\|\| | 0.0049 |  | ≤ 0.01 | pass |
| bandstop response | EEGLAB pop_eegfiltnew (firfilt), default transition bands | bandstop 15-25 Hz at 128 Hz; 0-15, 25-64 Hz (both pass or stop) | max \|\|H\| - \|H_EEGLAB\|\| | 0.0044 |  | ≤ 0.01 | pass |
| output | mne.filter.filter_data (firwin, zero phase) | 10 Hz sine, 4 ch, 250 Hz, 8 s; lowpass 30 Hz | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-07, atol=0 | pass |

### `meegxer.nodes.hilbert_envelope`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | GNU Octave hilbert (FFT method) | m6_eeg.npz (8 ch, 128 Hz, 30 s), alpha band; live (FIR), 1 s from the ends | max \|error\| / channel's max \|reference\| | 0.0042 |  | ≤ 0.01 | pass |
| output | GNU Octave hilbert (FFT method) | m6_eeg.npz (8 ch, 128 Hz, 30 s), alpha band; live (FIR), whole recording | median \|error\| / channel's max \|reference\| | 9.5e-05 |  | ≤ 0.005 | pass |

### `meegxer.nodes.hilbert_envelope_analytic`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | GNU Octave hilbert (FFT method) | m6_eeg.npz (8 ch, 128 Hz, 30 s), alpha band; offline (analytic) | max \|error\| / channel's max \|reference\| | 4.9e-08 |  | ≤ 1e-06 | pass |

### `meegxer.nodes.ica`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| ICLabel features | EEGLAB ICLabel features (topo) | m6_ica.npz (19 ch, 250 Hz, 60 s, 18 sources); EEGLAB's runica decomposition | max \|MeegXer - reference\| | 6e-08 | 6e-08 | rtol=0, atol=1e-05 | pass |
| ICLabel features | EEGLAB ICLabel features (psd) | m6_ica.npz (19 ch, 250 Hz, 60 s, 18 sources); EEGLAB's runica decomposition | max \|MeegXer - reference\| | 3.2e-06 | 3.3e-06 | rtol=0, atol=1e-05 | pass |
| ICLabel features | EEGLAB ICLabel features (autocorr) | m6_ica.npz (19 ch, 250 Hz, 60 s, 18 sources); EEGLAB's runica decomposition | max \|MeegXer - reference\| | 6e-08 | 5.7e-08 | rtol=0, atol=1e-05 | pass |
| ICLabel | EEGLAB ICLabel class probabilities | m6_ica.npz (19 ch, 250 Hz, 60 s, 18 sources); EEGLAB's runica decomposition | max \|MeegXer - reference\| | 4.1e-06 | 4.1e-06 | rtol=0, atol=0.0001 | pass |
| picard | EEGLAB runica (extended Infomax) | m6_ica.npz (19 ch, 250 Hz, 60 s, 18 sources) | median \|r\| of matched components | 1 |  | ≥ 0.99 | pass |
| picard | EEGLAB runica (extended Infomax) | m6_ica.npz (19 ch, 250 Hz, 60 s, 18 sources) | least \|r\| of matched components | 0.93 |  | ≥ 0.9 | pass |
| infomax | EEGLAB runica (extended Infomax) | m6_ica.npz (19 ch, 250 Hz, 60 s, 18 sources) | median \|r\| of matched components | 1 |  | ≥ 0.999 | pass |
| infomax | EEGLAB runica (extended Infomax) | m6_ica.npz (19 ch, 250 Hz, 60 s, 18 sources) | least \|r\| of matched components | 0.98 |  | ≥ 0.95 | pass |

### `meegxer.nodes.iir_filter`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | scipy.signal.butter + sosfilt (steady-state start) | SyntheticSource, 8 ch, 250 Hz, 8 s; kind=highpass, low=1.0, order=4 | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-18 | pass |
| output | scipy.signal.butter + sosfilt (steady-state start) | SyntheticSource, 8 ch, 250 Hz, 8 s; kind=lowpass, high=30.0, order=6 | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-18 | pass |
| output | scipy.signal.butter + sosfilt (steady-state start) | SyntheticSource, 8 ch, 250 Hz, 8 s; kind=bandpass, low=1.0, high=40.0, order=4 | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-18 | pass |
| output | scipy.signal.butter + sosfilt (steady-state start) | SyntheticSource, 8 ch, 250 Hz, 8 s; kind=bandstop, low=45.0, high=55.0, order=2 | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-18 | pass |

### `meegxer.nodes.iir_filter_zerophase`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | scipy.signal.butter + sosfiltfilt | SyntheticSource, 8 ch, 250 Hz, 8 s; kind=highpass, low=1.0, order=4 | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-18 | pass |
| output | scipy.signal.butter + sosfiltfilt | SyntheticSource, 8 ch, 250 Hz, 8 s; kind=lowpass, high=30.0, order=6 | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-18 | pass |
| output | scipy.signal.butter + sosfiltfilt | SyntheticSource, 8 ch, 250 Hz, 8 s; kind=bandpass, low=1.0, high=40.0, order=4 | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-18 | pass |
| output | scipy.signal.butter + sosfiltfilt | SyntheticSource, 8 ch, 250 Hz, 8 s; kind=bandstop, low=45.0, high=55.0, order=2 | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-18 | pass |

### `meegxer.nodes.interpolate_bads`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | mne.io.Raw.interpolate_bads (spherical spline) | smooth field + noise, 19 ch, 250 Hz, 6 s; C3, Pz bad | max \|MeegXer - reference\| | 3.4e-21 | 8.2e-17 | rtol=1e-06, atol=1e-12 | pass |

### `meegxer.nodes.lda`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | sklearn LinearDiscriminantAnalysis (lsqr) | 40 windows of 2 features, 2 classes; shrinkage=auto | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-10, atol=0 | pass |
| output | sklearn LinearDiscriminantAnalysis (lsqr) | 40 windows of 2 features, 2 classes; shrinkage=none | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-10, atol=0 | pass |

### `meegxer.nodes.maths`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | numpy (abs) | noise, 1 ch, 100 Hz, 3 s | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-30 | pass |
| output | numpy (square) | noise, 1 ch, 100 Hz, 3 s | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-30 | pass |
| output | numpy (sqrt) | noise, 1 ch, 100 Hz, 3 s | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-30 | pass |
| output | numpy (log10) | noise, 1 ch, 100 Hz, 3 s | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-30 | pass |
| output | numpy (clip) | noise, 1 ch, 100 Hz, 3 s | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-30 | pass |

### `meegxer.nodes.morlet`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | mne.time_frequency.tfr_array_morlet (mean over the full overlap) | white noise, 2 ch, 250 Hz, 4 s; 6-30 Hz, 5 cycles | max \|MeegXer - reference\| | 1.6e-25 | 4.8e-16 | rtol=1e-09, atol=0 | pass |

### `meegxer.nodes.normalize`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | scipy.stats.zscore | noise + line, 6 ch, 100 Hz, 3 s | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-09, atol=1e-12 | pass |
| output | numpy (x - min) / (max - min) | noise + line, 6 ch, 100 Hz, 3 s | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-15 | pass |

### `meegxer.nodes.notch`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | scipy.signal.iirnotch + sosfilt (steady-state start) | SyntheticSource, 8 ch, 250 Hz, 8 s; freq=50.0 | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-18 | pass |
| output | scipy.signal.iirnotch + sosfilt (steady-state start) | SyntheticSource, 8 ch, 250 Hz, 8 s; freq=60.0, quality=10.0 | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-18 | pass |
| output | scipy.signal.iirnotch + sosfilt (steady-state start) | SyntheticSource, 8 ch, 250 Hz, 8 s; freq=50.0, harmonics=2 | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-18 | pass |

### `meegxer.nodes.notch_zerophase`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | scipy.signal.iirnotch + sosfiltfilt | SyntheticSource, 8 ch, 250 Hz, 8 s; freq=50.0 | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-18 | pass |
| output | scipy.signal.iirnotch + sosfiltfilt | SyntheticSource, 8 ch, 250 Hz, 8 s; freq=60.0, quality=10.0 | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-18 | pass |
| output | scipy.signal.iirnotch + sosfiltfilt | SyntheticSource, 8 ch, 250 Hz, 8 s; freq=50.0, harmonics=2 | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-18 | pass |

### `meegxer.nodes.psd`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | mne.time_frequency.psd_array_multitaper | white noise, 3 ch, 250 Hz, 4 s | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=0 | pass |
| output | mne.time_frequency.psd_array_multitaper | white noise, 3 ch, 250 Hz, 4 s; bandwidth 1 | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=0 | pass |
| output | GNU Octave pwelch (as MATLAB runs it) | m6_eeg.npz (8 ch, 128 Hz, 30 s); 2 s windows, 1 s step | max \|MeegXer - reference\| | 3.1e-25 | 2.9e-16 | rtol=1e-09, atol=0 | pass |

### `meegxer.nodes.remove_components`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | EEGLAB pop_subcomp | m6 EEG, 19 ch, 250 Hz, the first 1000 samples; components 2, 5, 9 removed; EEGLAB's decomposition, 18 components on 19 average-referenced channels | max \|MeegXer - reference\| | 7.1e-13 | 3.2e-09 | rtol=1e-06, atol=1e-12 | pass |
| output | EEGLAB pop_subcomp | m6 EEG, 19 ch, 250 Hz, the first 1000 samples; components 2, 5, 9 removed; a square decomposition of channels 1-18 | max \|MeegXer - reference\| | 1.1e-14 | 5.3e-11 | rtol=1e-09, atol=1e-13 | pass |
| output | MNE ICA.apply(exclude) of the file's decomposition | m6 EEG, 19 ch, 250 Hz, the first 1000 samples; components 2, 5, 9 removed; a .set with EEGLAB's decomposition, run in 300-sample blocks, written as .set | max \|MeegXer - reference\| | 7.9e-12 | 3.5e-08 | rtol=1e-06, atol=1e-12 | pass |

### `meegxer.nodes.rereference`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | mne.set_eeg_reference (average) | noise, 4 ch, 100 Hz, 3 s; Fz bad (good channels) | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-18 | pass |
| output | mne.set_eeg_reference (['M1', 'M2']) | noise, 4 ch, 100 Hz, 3 s; Fz bad (good channels) | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-18 | pass |
| output | mne.set_eeg_reference (['Cz']) | noise, 4 ch, 100 Hz, 3 s; Fz bad (good channels) | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-12, atol=1e-18 | pass |

### `meegxer.nodes.resample`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | scipy.signal.resample_poly | noise, 3 ch, 1200 samples, 1000 -> 250 Hz | max \|MeegXer - reference\| | 0 | 0 | rtol=0, atol=1e-12 | pass |
| output | scipy.signal.resample_poly | noise, 3 ch, 1200 samples, 500 -> 256 Hz | max \|MeegXer - reference\| | 0 | 0 | rtol=0, atol=1e-12 | pass |
| output | scipy.signal.resample_poly | noise, 3 ch, 1200 samples, 250 -> 500 Hz | max \|MeegXer - reference\| | 0 | 0 | rtol=0, atol=1e-12 | pass |

### `meegxer.nodes.smooth`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | scipy (moving_average) | noise, 6 ch, 100 Hz, 3 s, 0.2 s window | max \|MeegXer - reference\| | 8.5e-21 | 9.6e-16 | rtol=1e-09, atol=1e-18 | pass |
| output | scipy (moving_rms) | noise, 6 ch, 100 Hz, 3 s, 0.2 s window | max \|MeegXer - reference\| | 1.2e-20 | 8.3e-16 | rtol=1e-09, atol=1e-18 | pass |
| output | scipy (savgol) | noise, 6 ch, 100 Hz, 3 s, 0.2 s window | max \|MeegXer - reference\| | 5.1e-21 | 4.5e-16 | rtol=1e-09, atol=1e-18 | pass |
| output | scipy (exponential) | noise, 6 ch, 100 Hz, 3 s, 0.2 s window | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-09, atol=1e-18 | pass |

### `meegxer.nodes.specparam`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | specparam.SpectralModel (offset, exponent) | 1/f^1.5 noise + 10 Hz sine, 250 Hz, 4 s | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-07, atol=0 | pass |

### `meegxer.nodes.ssvep_cca`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| canonical correlation | CCA's eigenvalue formula (Hotelling 1936; numpy) | noise, 4 ch x 500 samples, vs 10 Hz references + noise | max \|MeegXer - reference\| | 0 | 0 | rtol=1e-09, atol=0 | pass |
| canonical correlation | sklearn.cross_decomposition.CCA (first pair) | noise, 4 ch x 500 samples, vs 10 Hz references + noise | max \|MeegXer - reference\| | 2.8e-16 | 2e-15 | rtol=1e-09, atol=0 | pass |
| output | FBCCA (Chen et al. 2015): scipy cheby1 + filtfilt, sklearn CCA | 10 Hz SSVEP + noise, 8 ch, 250 Hz, 2 s; 5 sub-bands, 3 harmonics | max \|MeegXer - reference\| | 2.9e-10 | 2.4e-10 | rtol=1e-08, atol=0 | pass |

### `meegxer.nodes.threshold`

| Part | Reference | Data | Measure | Value | Relative | Tolerance | Result |
|---|---|---|---|---|---|---|---|
| output | numpy (runs of x > level) | noise, F7, 100 Hz, 3 s | max \|MeegXer - reference\| | 0 | 0 | rtol=0, atol=0 | pass |
| output | numpy (runs of x > level) | noise, F8, 100 Hz, 3 s | max \|MeegXer - reference\| | 0 | 0 | rtol=0, atol=0 | pass |
| output | numpy (runs of x > level) | noise, P3, 100 Hz, 3 s | max \|MeegXer - reference\| | 0 | 0 | rtol=0, atol=0 | pass |
| output | numpy (runs of x > level) | noise, Pz, 100 Hz, 3 s | max \|MeegXer - reference\| | 0 | 0 | rtol=0, atol=0 | pass |
| output | numpy (runs of x > level) | noise, P4, 100 Hz, 3 s | max \|MeegXer - reference\| | 0 | 0 | rtol=0, atol=0 | pass |
| output | numpy (runs of x > level) | noise, C3-A2, 100 Hz, 3 s | max \|MeegXer - reference\| | 0 | 0 | rtol=0, atol=0 | pass |

## Built-in strips without a comparison

- `meegxer.nodes.keyboard`: an action sink (keypresses), no signal math.
- `meegxer.nodes.pick_channels`: selects channels, no signal math.

## Environment

- Rendered 2026-12-11 13:33 UTC from commit `2afe186d546b`; Python 3.14.4 on Linux x86_64.
- meegxer-core 0.0.0, meegxer-nodes 0.0.0, numpy 2.5.4, scipy 1.18.1, mne 1.13.2, mne-connectivity 0.9.0, mne-icalabel 0.10.0, python-picard 0.8.2, scikit-learn 1.9.1, antropy 0.2.2, specparam 2.0.0rc7.

## Stored references

Results of EEGLAB and GNU Octave, made once by `tools/make_m*_references.py` and kept in `tests/data/` (normal CI needs no Octave):

- `m12_ref_epochs.npz`: versions: GNU Octave 8.4.0; EEGLAB 2026.0.0; commits: eeglab bcc710a8edd712738e48879b6846958a2be7be1d; settings: pop_epoch(EEG, {'1', '2'}, [-0.25 0.5]); pop_rmbase(EEG, [-250 0]); mean per type (ERPLAB pop_epochbin 'pre' and pop_averager's steps); option_single 0
- `m12_ref_filters.npz`: versions: GNU Octave 8.4.0; EEGLAB 2026.0.0; commits: eeglab bcc710a8edd712738e48879b6846958a2be7be1d; firfilt ff8227f85816364e5cd26d9d22665091be4ead17; settings: highpass: pop_eegfiltnew(EEG, 1.0, [], [], 0); lowpass: pop_eegfiltnew(EEG, [], 30.0, [], 0); bandpass: pop_eegfiltnew(EEG, 1.0, 30.0, [], 0); bandstop: pop_eegfiltnew(EEG, 15.0, 25.0, [], 1)
- `m12_ref_subcomp.npz`: versions: GNU Octave 8.4.0; EEGLAB 2026.0.0; commits: eeglab bcc710a8edd712738e48879b6846958a2be7be1d; settings: pop_subcomp(EEG, [2, 5, 9], 0); icasphere eye, icawinv pinv(icaweights); first 4 s of m6_ica; rank: m6_ref_ica icaweights on 19 channels; square: 18 x 18 on channels 1:18; option_single 0
- `m6_ref_asr.npz`: clean_rawdata_commit: 85eab7d22f00f1ed36392c96eb0774752d62bd11; settings: clean_asr(EEG, 20, 0.5, [], 0.66, 0.075, [-3.5 5.5], 1); Octave
- `m6_ref_features.npz`: settings: window 2.0 s, step 1.0 s, segment 1.0 s, hamming, overlap 0.5; alpha 8-13 Hz butter(4) filtfilt
- `m6_ref_ica.npz`: commits: eeglab 8ac485f654d6bbb1a6acb8dc9ef3f2eaf3d409ba; ICLabel c32472c2b87f6c27a91530568fc331363533b55f; firfilt ff8227f85816364e5cd26d9d22665091be4ead17
