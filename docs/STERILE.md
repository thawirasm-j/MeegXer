# Sterile mode

Sterile mode (CLAUDE.md rule 10, ROADMAP M11.1) runs a pipeline's processing
isolated from the computer and the network: in a container with no network,
no devices, no capabilities and a read-only filesystem. It is a runtime
switch, not a package or a build. It means isolation only. Which code runs,
and whether it is fit for patient data (HIPAA, GDPR, IRB), stays the user's
responsibility.

Status: in 0.5.0b2: the worker, the host proxies, the image (`meegxer
sterile build`) and the switch (the setting, `--sterile`, the GUI's *Sterile*
button), offline and live, checked on Linux and on Windows with Docker
Desktop; in the container, every built-in strip gives the local run's output
exactly (CI checks it on every change). Since then: custom scripts run in
Sterile mode too (below), and a live run sends a run of strips to the
worker in one hop per block (the delay, below).

## Switching it on

Sterile mode is a choice per computer, like the theme, never written into a
pipeline or a session:

- **The GUI:** *Sterile* on the top bar (the `general.sterile` setting). A
  live run's status says `● running (Sterile)`; the log says `Offline run
  started (Sterile).` Switched on with no image, or one built from other code
  (after an upgrade), the GUI offers to build it, shows the build in the log,
  and runs once you press *Start* again.
- **The CLI:** `meegxer run … --sterile` (or `--no-sterile`); `meegxer daemon
  --sterile`. Without the image the run is refused at once, with what to do.
- **The setting:** `general.sterile` in `settings.json` (`docs/SETTINGS.md`),
  or `MEEGXER_STERILE=1` / `0`. A flag wins over the variable, which wins over
  the setting.
- **Python:** `meegxer.api.run(…, sterile=True)`;
  `BatchScheduler(sterile=True)`, `RealtimeScheduler(graph, sterile=True)`.

Every run in Sterile mode (offline, live, an all-subjects BIDS run and its
worker processes) runs its built-in strips in one Sterile worker, which ends
with the run; the stages have their local processors again after it.

## The delay (measured 2026-11-05)

Live, each strip's call crosses the container boundary once per block. On
Linux (Docker 29, `docker run -i`), 16 channels at 500 Hz in blocks of about
10 ms, through band-pass, notch and re-reference: about 2–3 ms per strip per
block in the container against 0.1–0.2 ms locally; the run kept up with its
input (the same samples in 25 s), with 62 of 2209 blocks late (3 %; 0
locally). Offline the cost is the container's start (a few seconds) and one
hop per strip per block. On Windows with Docker Desktop (the maintainer's headset over LSL,
`docs/dev/TESTING.md` §X4), Sterile on: a delay of 4 ms (95 % of blocks) and 1
late block.

Since 2026-11-28 a live run sends a run of strips in one hop per block
(below, *How it works*). Measured on Linux (Docker 29), 16 channels at
500 Hz in blocks of 10 ms (5 samples), band-pass → notch → re-reference,
per block:

| | One hop per strip | One hop per block |
|---|---|---|
| Worker as a local process | 2.5 ms (p95 3.4) | 1.4 ms (p95 1.9) |
| Sterile container | 4.0 ms (p95 5.2) | 2.0 ms (p95 2.6) |

One strip alone: 0.05 ms locally, 1.4 ms through the container (0.6 ms of
it Docker's stdin relay, the rest the two ends' encoding and wake-ups).
A live run through the daemon (`tools/stability_test.py --minutes 1
--channels 16 --sfreq 500`, Sterile on: high-pass → notch, two strips, one
hop saved): the daemon's delay 5.8 → 4.8 ms on average (p95 7.5 → 6.4 ms),
no samples lost.

## The image

```bash
meegxer sterile build     # once, and again after an upgrade
meegxer sterile check     # is it built from this MeegXer?
```

Docker (on Windows and macOS: Docker Desktop, started, *Engine running*) or
Podman must be running: an engine that is installed but not started is said as
such ("docker is installed but not running: start Docker Desktop…"), not as a
missing image.

`meegxer sterile build` (Docker or Podman) builds `meegxer-sterile:VERSION`
from the MeegXer installed here: it copies the installed `meegxer.core`,
`meegxer.nodes` and `meegxer.plugins` into the image, whatever they are (a
release or an edited checkout), and installs their third-party dependencies
at the versions installed here (`python:3.X-slim`, the same Python minor
version). It needs the network once, for the base image and the
dependencies; a run never does. The image is labelled with a SHA-256 of the
code it holds; a Sterile run checks the label first and refuses an image
built from other code (after an upgrade or an edit) with what to do, and the
worker checks it again when it starts. It holds no keyboard library (the
keyboard is a host sink).

The container runs as `docker run --rm -i --network none --read-only
--tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges --pids-limit 256
--memory 8g`, as a non-root user, with no folder mounted.

## How it works (decided 2026-11-04)

- **One worker per run.** One container runs every built-in strip of the
  pipeline (`python -m meegxer.plugins.sterile_worker`). Data reaches it on
  stdin and leaves on stdout, as a plugin's does (`spec/plugin-protocol.md`
  → *Sterile worker*). No folder is mounted: it reads and writes no files.
- **A proxy per strip.** On the host, each built-in processor is replaced by
  a proxy (`meegxer.plugins.sterile.SterileProcessor`) that hands each call
  (fit, transform, flush, …) to the worker and returns its answer. The
  schedulers, stages, rails, calibration, refits and sessions are unchanged:
  they call the proxy as they would call the node (rule 4: one node
  implementation). The host keeps model and state, so a worker that dies is
  started again and goes on where it stopped; models are sent to it once
  each, by content hash.
- **One hop per strip per block, offline.** Each strip's call crosses the
  container boundary once per block (offline a block is long: the hop
  costs little). The alternative, the whole chain per hop with its own
  scheduler in the container, would have needed calibration, live
  settings, pass-through, refits and session models forwarded across the
  boundary.
- **Live, a run of strips per hop (decided 2026-11-28).** When a live
  run calls a strip, its call carries the strips after it too: each with
  the host's own model, state and settings for it, run by the worker on
  the block the one before gave. The answers come back in the same hop;
  when the scheduler then calls the next strip, its proxy gives the answer
  the worker ran only if the call is the very one it ran (the same block
  bit for bit, the same model, state and settings), else it calls the
  worker itself. So the host still owns every model, state and setting,
  and the output is a local run's whatever happens between (a setting
  changed, a calibration, a strip passed over): at worst a strip's work
  was done for nothing. A run ends at a strip with rails, one reading or
  writing features, one not calibrated yet, or one whose channels the
  block does not hold whole (`chain`, `meegxer.plugins.sterile`).
- **Exact output.** Both ends are the same MeegXer: the image is built from
  the installed packages, and the worker refuses to start against another
  version. Arrays keep their dtype (float64 stays float64), so on a Linux
  host the output is the local run's, bit for bit
  (`packages/meegxer-plugins/tests/test_plugins_sterile.py` runs every
  built-in processor both ways). On a Windows (or macOS) host the container
  still runs Linux builds of NumPy and SciPy at the same versions, while the
  local run uses that system's builds: the two differ by rounding, about
  1e-18 V at most (relative 4e-14; measured on Windows 11 with 0.5.0b3 and
  0.5.0b4 alike, 2026-11-29). A node's error is raised on the host as the
  same kind of error with its words.

## What stays on the host

- Sources (files, BIDS, LSL), probes (what the GUI shows), sinks (file
  writers, LSL out, the keyboard): trusted I/O. So reading a recording
  (EDF, BDF, .set, XDF, BIDS) happens on the host, with MNE's readers: Sterile
  mode isolates the processing, not the reading of a file from someone else
  (`docs/SECURITY.md`, I3).
- The review strips (*Review*, *Epoch review*, *Reject segments*): they
  apply a reviewer's own marks and verdicts.
- Container plugins (EEGLAB ASR, Octave plugins): already in their own
  containers with no network and a read-only filesystem.

## Custom scripts

A custom script (`docs/CUSTOM_SCRIPTS.md`) runs in a container of the
Sterile image of its own, with the same isolation, started like a plugin
(`python -m meegxer.plugins.sterile_script`). Nothing is mounted: the host
sends the script's code as the first frame on stdin (`spec/plugin-protocol.md`
→ *Sterile worker*): the file, or every file of a script folder (its helper
modules and data files), each checked by its SHA-256, and the container
serves it as
`meegxer.plugins.script` does outside Sterile mode, so the output is the
same. The code is read when the run starts, so an edited script needs no
image rebuild. Offline runs keep their cached outputs apart by mode: a
Sterile run never reuses what a local run computed, so switching *Sterile* on
always runs the processing in the containers. A script's extra packages (`REQUIRES`) are installed into
the image by `meegxer sterile build`, at the versions installed here, and
listed in its `org.meegxer.requires` label: after adding a script that
declares one, build again (a run says so). Such a package becomes part of
the one Sterile image every Sterile run uses, the built-in strips' worker
included (a package can run code whenever Python starts), and building may
run its install code with the network: declare only packages you trust as
much as MeegXer, as you already did by installing them here
(`docs/SECURITY.md`, I2). After the run the strip is a
local process again. An Octave/EEGLAB script
(`docs/OCTAVE.md`) already runs in its own sandboxed container and stays
there. A local
plugin that is a program of its own (`meegxer-plugin add --local`) cannot run
in the image: Sterile mode refuses it, saying so.

## The worker's protocol

The worker speaks the plugin protocol's framing (`spec/plugin-protocol.md`),
but it is not a plugin: both ends are the same MeegXer version (the
`hello` reply's `manifest` is `{"name": "meegxer.sterile_worker", "version":
V, "code": HASH}`, and the host refuses another `V`, or another `HASH`: a
SHA-256 of MeegXer's code, so an image built before a change is refused), so
this part is internal and may change with any release.

- `call` → `return`: `impl` (`module:qualname` of a MeegXer processor class),
  `method` (`fit`, `fit_labelled`, `fit_rails`, `fit_features`, `transform`,
  `transform_rails`, `transform_features`, `flush`, `describe_model`) and
  `args`, a tree; `model_id` and `model_arg` name the argument that is the
  model, loaded once with `load_model`. Reply `{"type": "return", "value":
  TREE}`, or `{"type": "raised", "exception": NAME, "message": TEXT}` when the
  node raised (the host raises the same kind of error).
- `chain` → `return` (live runs): `calls`, a list of `transform` calls
  (`impl`, `args` with the model left out, `model_id`, `channel_types`).
  The first is a `call`'s `transform` (its error is `raised`); each next
  one takes the block the one before returned as its first argument, and
  runs only when that is a block with samples whose channels are all of
  its `channel_types` (the chain stops there, and at a call that raises).
  Reply `{"type": "return", "value": TREE, "ahead": [TREE, ...]}`: the
  first call's value and those of the calls after it that ran, in order.
  The host uses an `ahead` value only for the very call it answers.
- Trees keep Python's types: `{"__a": NAME}` an array of the frame (any dtype:
  others than the wire's travel as bytes with `dtype` and `shape`), `{"__f":
  "nan"}` a non-finite float, `{"__t": [...]}` a tuple, `{"__d": {...}}` a
  mapping, `{"__o": TYPE, "f": {...}}` one of MeegXer's block types (`Block`,
  `FeatureBlock`, `SignalInfo`, `Event`, `EventBlock`, `Windows`,
  `TransformResult`). Signal data keeps its dtype (float64), not float32.
- A frame may be up to 64 GiB: offline, a whole recording travels in one
  `transform`.
- A custom script in Sterile mode runs in a container of the same image
  (`python -m meegxer.plugins.sterile_script`). Before the plugin protocol
  starts, the host sends one frame `{"type": "script", "name": NAME,
  "folder": BOOL, "files": [{"name": PATH, "data": ARRAY, "sha256": HEX},
  ...]}` with each file's bytes as a `uint8` array (at most 128 MiB in all):
  one file (`NAME` is its file name), or every file of a script folder (`NAME`
  is the folder's name, `PATH` a `/`-separated path inside it). The container
  checks each file against its `sha256`, refuses a path that leaves the
  folder, writes the files to its private `/tmp` and serves the file or folder
  as `python -m meegxer.plugins.script FILE|FOLDER` does: the rest of the
  stream is the plugin protocol above.

## For developers

The core reaches the Sterile code only through the `meegxer.isolation`
entry point (rule 9's import contract; `sterile`, `build` and `check`), which
`meegxer-plugins` provides: `meegxer.core.sterile.running(graph)` wraps a run,
`sterilize(graph)` gives the isolation to close. `MEEGXER_STERILE_IMAGE`
names another image tag (CI's `meegxer-sterile:ci`); `MEEGXER_STERILE_LOCAL=1`
runs the worker as a local process with no container, for tests (it needs
`MEEGXER_ALLOW_UNSANDBOXED=1`, as unsandboxed plugins do).
