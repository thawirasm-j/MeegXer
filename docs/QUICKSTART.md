# Quickstart

A first look, about five minutes, no EEG hardware needed:

1. **Start it:** `meegxer-gui`. The window opens with a synthetic EEG input and
   a high-pass and a notch in the chain.
2. **Run live:** click **▶ Start**. Each ◇ between strips is a tap: click one to
   show it, click another to compare. *Difference* shows what the strips
   between them removed; *Spectrum* shows the power spectra with a head plot.
3. **Change it while it runs:** click a strip and edit its settings; processing
   goes on. **+** between strips adds one.
4. **Process a recording:** on the Input strip pick *Recording file* or *BIDS
   recording*, then **▶ Run offline**. Strips that learn (ICA) fit on the whole
   recording.
5. **Keep it:** *Save…* writes the chain as a pipeline; *Save session…* also
   keeps the fitted models.

Or start from a template: *New…* offers an ERP study, resting-state spectra,
ICA cleaning and an SSVEP BCI; the first three come with public sample data
to try them on.

The same pipeline runs without the window:

```bash
meegxer run pipeline.json -i sub-01.set -o sub-01_clean.set   # one recording
meegxer run pipeline.json --bids ds --jobs 4                  # a whole dataset
```

```python
from meegxer.api import run

clean = run("pipeline.json", raw)  # mne.io.Raw in, mne.io.Raw out
```

Next: [the command line and Python](COMMAND_LINE.md), or [your own code as a
strip](CUSTOM_SCRIPTS.md).
