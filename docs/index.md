# MeegXer

**A mixing desk for EEG.** Build a processing chain strip by strip, watch the
signal change at every step, and run the same chain live or over whole
datasets.

```{image} images/window-light.png
:alt: The MeegXer window, a recording run offline through a high-pass, a notch, an average reference and band power, its spectrum compared with the input's.
:class: only-light
```

```{image} images/window-dark.png
:alt: The MeegXer window, a recording run offline through a high-pass, a notch, an average reference and band power, its spectrum compared with the input's.
:class: only-dark
```

MeegXer (say "Meek-Ser") runs EEG processing as a chain of strips, like the
channel strips of a mixing desk. Click between any two strips to see the
signal there, its spectrum and head plot, or the features a strip computes;
compare two points to see what the strips between them removed.

```bash
uv tool install --python 3.14 --prerelease allow meegxer
meegxer-gui
```

This guide is in four parts:

- [**Get started**](get-started.md): install MeegXer and take a first look.
- [**How-to guides**](how-to.md): run pipelines from the command line and
  Python, add your own scripts, run in Sterile mode, share sessions.
- [**Reference**](reference.md): settings, the validation report, the
  release notes.
- [**Explanation**](explanation.md): how MeegXer is built and how its strips
  were checked.

MeegXer is research software, not a medical device.

```{toctree}
:hidden:

get-started
how-to
reference
explanation
```
