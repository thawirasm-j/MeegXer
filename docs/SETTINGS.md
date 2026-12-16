# Settings

MeegXer keeps your preferences in **`settings.json`** and what it remembers between
launches in **`state.json`**, both in the MeegXer config folder:

| System | Folder |
|---|---|
| Windows | `%APPDATA%\meegxer` |
| macOS, Linux | `$XDG_CONFIG_HOME/meegxer` (default `~/.config/meegxer`) |
| Any | `MEEGXER_CONFIG_DIR`, if set |

The installed plugins list (`plugins.json`) lives there too, and while the engine
runs, its access token (`daemon/*.token`, readable by you only), which the GUI and
CLI use to connect to it. While a .set or EDF file is being recorded, `recordings/`
holds a note of where (removed once the file is written), so the GUI can offer to
recover a recording a crash left unfinished.

In the GUI: **⚙** in the top bar, or **Ctrl+,**. Every change previews at once;
**OK** keeps it, **Cancel** goes back. **Reset to defaults** puts every setting back;
**Forget remembered view** clears `state.json`.

Settings are personal: nothing in them changes what a pipeline computes, so none of
it goes into pipelines, sessions or provenance.

## Where a value comes from

1. A command-line flag (e.g. `meegxer-gui --connect …`, `--theme …`).
2. An environment variable: `MEEGXER_OFFLINE_DIR`, `MEEGXER_OFFLINE_CACHE_GB`, `MEEGXER_SAMPLE_DIR`,
   `MEEGXER_BATCH_JOBS`.
3. `settings.json`.
4. The default.

A file that is broken, or partly invalid, never stops MeegXer: the bad parts are
reported (in the log) and use their defaults. The format is checked against
`packages/meegxer-core/src/meegxer/core/schema/settings.schema.json`.

## What there is

| Page | Setting | Key | Default |
|---|---|---|---|
| General | Start in Live or Offline | `general.start_mode` | `live` |
| | Start in advanced mode | `general.advanced` | `false` |
| | Reopen the last pipeline (when the engine has none) | `general.reopen_last` | `true` |
| | Ask before closing while a pipeline runs | `general.confirm_quit_running` | `true` |
| | Connection: engine address (used at the next start) | `general.daemon` | `tcp://127.0.0.1:5555` |
| (toolbar) | Sterile mode: the processing in its container (the *Sterile* button; `docs/STERILE.md`; `MEEGXER_STERILE` and `--sterile`/`--no-sterile` win) | `general.sterile` | `false` |
| Appearance | Theme: `dark`, `light`, `high-contrast-dark`, `high-contrast-light`, `system`, or a theme file | `appearance.theme` | `dark` |
| | Text size (%) | `appearance.scale` | `100` |
| | Strip width: in % of 158 px (50–300), grown with the text size (never narrower than a strip name needs to read whole on two lines), or `"text"` to follow the text size and the font's width | `appearance.strip_width` | `100` |
| Processing | Workers for an all-subjects BIDS run (0: one per CPU; `MEEGXER_BATCH_JOBS` wins) | `general.batch_jobs` | `1` |
| | CPUs a plugin's container may use in a live run, pinned to the last ones so the run keeps the first (0: all but one; offline runs are not capped; `MEEGXER_LIVE_CPUS` wins) | `general.live_cpus` | `0` |
| | Offline cache cap (GB) | `storage.cache_gb` | `5` |
| Visualization: Colours | Sequential map (band-power map) | `visualization.sequential` | `viridis` |
| | Diverging map (power-change map) | `visualization.diverging` | `blue-white-red` |
| | Frequency map (peak frequency) | `visualization.peak` | `plasma` |
| | Reverse sequential maps on a light theme | `visualization.flip_on_light` | `false` |
| Visualization: Signal view | Time span (s) | `visualization.span` | `10` |
| | Live time axis: seconds before now, or time since start | `visualization.time_axis` | `before_now` |
| | Channels shown first in the signal view (picked on a head plot under *Channels*): the standard 19 of the 10-20 system when a recording has more than 19 EEG channels, else every EEG channel; or every EEG channel. Other types (EOG, ECG, …) start hidden | `visualization.channels` | `standard_19` |
| | Amplitude range: how amplitude plots on a shared axis (the signal view, the feature view's amplitudes over time, the ERP view, the epoch review's ERP) fit their y-axis, by themselves and on a double click: centred on zero (-r to r, r the largest \|value\|) or the data range (min to max). A y = 0 line either way; the stacked and review windows place channels by spacing | `visualization.y_range` | `zero_centered` |
| Visualization: Spectrum & head plot | Head plot band, power, remove 1/f, map, power range, live smoothing | `visualization.spectrum.*` | α (8–13 Hz), absolute, off, band power, 20 dB, 2 s |
| Review | Units: clinical (µV/mm and mm/s, on the screen's real size) or µV spacing and seconds per page | `review.units` | `uv_per_mm` |
| | Sensitivity (µV/mm), speed (mm/s), for clinical units (greyed out with µV units) | `review.sensitivity`, `review.speed` | `7`, `30` |
| | Channel spacing (µV), page (s), for µV units (greyed out with clinical units) | `review.spacing`, `review.page` | `100`, `10` |
| | Display montage: as recorded, average, longitudinal or transverse bipolar, Laplacian | `review.montage` | `average` |
| | Display high-pass, low-pass, notch (Hz; 0 is off) | `review.highpass`, `review.lowpass`, `review.notch` | `0`, `0`, `0` |
| Data & storage | Offline run files (empty: system temp folder) | `storage.offline_dir` | `""` |
| | Pipelines and sessions folder (file dialogs) | `storage.output_dir` | `""` |
| | Recordings folder (channel locations, montages, events) | `storage.data_dir` | `""` |
| | Sample datasets and their downloads (empty: `meegxer-samples` in MNE's data folder; `MEEGXER_SAMPLE_DIR` wins) | `storage.sample_dir` | `""` |
| Plugins & privacy | Installed plugins and scripts (remove, add a script, read the local-code notice) | (`plugins.json`) | |

**Colour maps** are the same in every theme by default, so figures stay comparable.
Sequential: viridis, cividis (colour-vision friendly), inferno, magma, plasma, turbo,
MeegXer. Diverging, blue (less) to red (more): through white or black (Kovesi's
CET-D1A and CET-D4), or through the theme's background (MeegXer). Diverging maps are
never flipped, since that would swap their meaning.

The **☀** button is a quick theme switch: it changes the theme setting
(from a high-contrast theme, to the other high-contrast one).

**High contrast.** *High contrast dark* and *High contrast light* keep text
at 7:1 or more against its background (WCAG 2.2, level AAA) and borders,
status and strip colours at 3:1 or more. *Follow the system* picks one of
them when the operating system asks for more contrast (Windows' contrast
themes, macOS *Increase contrast*, a desktop's high-contrast setting), and
follows the system's changes while the window is open.

## What is remembered

`state.json` holds the window's size and place, the recent pipelines and
sessions (the *Open…* button's menu), whether the log is shown,
Friendly/Advanced, the time span,
the spectrum view (band, power, 1/f removal, colour, range, smoothing, head plot on or off), the
last folder and the last pipeline, and per BIDS dataset folder the subjects
chosen with *Choose subjects…* (offered again while the input names none). A view's last state wins over its default
setting; changing that default in Settings replaces it, and **Forget remembered
view** returns everything to the settings.

Example `settings.json` (only what differs from the defaults is needed):

```json
{
  "appearance": {"theme": "system", "scale": 110},
  "visualization": {"sequential": "cividis"},
  "storage": {"offline_dir": "D:/meegxer-runs", "cache_gb": 20}
}
```
