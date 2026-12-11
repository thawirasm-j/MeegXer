# MeegXer

MeegXer (pronounced "Meek-Ser") is a mixing desk for EEG: build a processing
chain strip by strip, watch the signal change at every step, and run the same
chain live (LSL) or over recordings and whole BIDS datasets.

```
uv tool install --python 3.14 --prerelease allow meegxer
meegxer-gui
```

(or `pip install --pre meegxer` into a Python 3.13+ environment).

This installs everything: `meegxer-core` (engine, schedulers, I/O, control API,
the `meegxer.api` Python API), `meegxer-nodes` (the built-in strips: filters,
re-referencing, ICA/ICLabel, epochs and ERPs, features, basic operations, BCI),
`meegxer-plugins` (plugins and custom MNE-Python or Octave/EEGLAB scripts as
strips), `meegxer-gui` and `meegxer-cli`. Processing runs on your machine;
Sterile mode runs it in a container with no network (needs Docker or Podman).

Status: 1.0 release candidates. Documentation, screenshots and issues:
https://github.com/thawirasm-j/MeegXer

MeegXer is research software, not a medical device.

Licence: GPL-3.0-or-later.
