# MeegXer plugin protocol (`meegxer.plugin/0.2`, spec 0.2.x, unstable)

How the MeegXer host talks to an external processing plugin (CLAUDE.md rules 9 and
11). The protocol is language-neutral: the Python and Octave SDKs implement it, they
do not define it. A plugin is a program that reads requests on **stdin** and writes
replies on **stdout**; anything it writes to **stderr** is treated as log text.

A plugin whose own libraries print to stdout (e.g. EEGLAB functions) may move the
protocol to another file descriptor inside its image: when the environment variable
`MEEGXER_PROTOCOL_FD` is set, the SDKs write replies to that descriptor instead. The
image's entrypoint then duplicates the real stdout onto it and points stdout at stderr,
e.g. `sh -c 'exec 3>&1 1>&2; exec PROGRAM'` with `MEEGXER_PROTOCOL_FD=3`. The host
sees no difference.

## Sandbox

The host runs a plugin image as

```
docker run --rm -i --network none --read-only --tmpfs /tmp \
  --cap-drop ALL --security-opt no-new-privileges --pids-limit 256 --memory 2g IMAGE
```

(or the same with Podman). The plugin has no network, no devices and a read-only
filesystem. All data arrives over stdin. Plugins never perform actions: they return
blocks and Events, and trusted host-side sinks act on them.

## Framing

Every message, in both directions, is one frame:

| Bytes | Content |
|---|---|
| 4 | magic `MXP1` (ASCII) |
| 4 | header length `H`, unsigned 32-bit little-endian |
| `H` | header: UTF-8 JSON object |
| 8 | payload length `P`, unsigned 64-bit little-endian |
| `P` | payload: the arrays listed in the header, concatenated |

The header's `arrays` list describes the payload:

```json
"arrays": [{"name": "data", "dtype": "float32", "shape": [8, 250], "offset": 0, "nbytes": 8000}]
```

- `dtype` is one of `float32`, `float64`, `int32`, `int64`, `uint8`, `bool`; all
  little-endian.
- Arrays are in C (row-major) order. Signal data is `(n_channels, n_samples)`.
- Signal data travels as `float32` in volts. Model and state arrays keep their own
  dtype (use `float64` for filter state so block-wise processing stays exact).

Limits the host checks before reading (a plugin is untrusted, rule 9). A frame
breaking one is a protocol error, and the host stops the plugin:

- `H` at most 16 MiB, `P` at most 256 MiB;
- each descriptor names its array once (a string). Its `shape` is a list of
  whole numbers ≥ 0, its `offset` and `nbytes` are whole numbers ≥ 0, and
  `nbytes` is exactly the shape's element count times the dtype's size, inside
  the payload;
- `mxfloat` is only `nan`, `inf` or `-inf`, and `mxarray` names an array of the
  frame.

## Trees (model and state)

A model or state is a JSON value in which arrays are replaced by `{"mxarray": NAME}`,
naming an entry of `arrays`, and non-finite floats by `{"mxfloat": "nan" | "inf" |
"-inf"}`. Allowed values: numbers, strings, booleans, null, lists and objects with
string keys. An object whose only key is `mxarray` or `mxfloat` is always such a
reference.

## Signal info

```json
{"ch_labels": ["Fz", "Cz"], "sfreq": 250.0, "stream_id": "amp", "bads": []}
```

**Filters (0.2.19).** `filters` (optional) lists the filters the stream has been
through, in order, each `[kind, low, high]` in Hz: `highpass` (low), `lowpass`
(high), `bandstop` (low to high) or `notch` (low), unused edges 0; e.g.
`[["highpass", 1.0, 0], ["notch", 50.0, 0]]`. A 1/f fit can leave out the bands
they changed. A result's info that names `filters` replaces the list (a filtering
plugin appends its own); without it the output keeps the input's.

**A result's info** (optional) gives the output's `ch_labels` (default: the
input's), `sfreq`, `bads` and `filters`. What the wire does not carry, each
channel's type, electrode position and classifier class and score, the host
keeps from the input by label. When the plugin adds a channel, the new one has
no position, and no channel's type, class or score is kept (none is guessed for
the new one). Bads it leaves out are the input's, for the channels it kept.

## Messages

Every request carries `type` and an integer `id`; every reply carries the same `id`.
There is one request in flight at a time.

### `hello` → `hello`

Request: `{"type": "hello", "id": 1, "spec_version": "0.2.24"}`: the spec
version the host speaks.
Reply: `{"type": "hello", "id": 1, "spec_version": "0.2.24", "manifest": {...},
"sdk": "meegxer-python/0.1.0"}`: the spec version the plugin speaks (its SDK's;
the manifest's own `spec_version` is the version the manifest was written for).
The manifest follows `manifest.schema.json` with `role` `processor`. Names
starting with `meegxer.` are reserved for built-ins.

Versions (0.2.24) are checked both ways, by series (`README.md`: 1.x from 1.0
on, each 0.x minor before). The host refuses a plugin that speaks a newer
series, naming it, and serves one of an older series it still reads (0.2.x
under 1.x) with a deprecation warning. The plugin answers `unsupported_version`
to a host of an older series than its own, and exits. The host never sends a
field added after the version the plugin speaks: today `filters` in signal info
(0.2.19); rails and events go only to plugins whose manifest declares them. A
plugin ignores request fields and info keys it does not know, so a host can add
them in a minor version.

### `fit` → `model`

Request fields: `params`, `info`, `sample_index`, `timestamp`; array `data` (the
calibration signal). Reply: `{"type": "model", "model": TREE}` plus the model's
arrays. Only sent when the manifest has `requires_fit: true`.

With `fit_events: true` in the manifest (0.2.16) the request also carries
`events`: the events inside the calibration stretch, each
`{"sample_index": int, "label": str, "duration": int, "payload": {...}}` at
absolute sample indices (the data's first sample is `sample_index`). The host
never sends such a `fit` without events. The SDKs hand them to the plugin's fit
as `info["events"]` (Python) or `info.events` (Octave).

### `load_model` → `ok`

Request fields: `model_id` (string chosen by the host), `model` (TREE) plus arrays.
The plugin keeps the model under that id until it exits. The host sends this once per
model and worker; models can be large, so `transform` refers to them by id.

### `transform` → `result`

Request fields: `params`, `info`, `sample_index`, `timestamp`, `model_id` (string or
null), `state` (TREE or null; null on the first block of a stream); arrays `data` plus
the state's arrays. Reply: `{"type": "result", "state": TREE, "events": [...]}` with
array `data` (the output block) plus the new state's arrays. Optional reply field
`info` changes the output signal info (e.g. dropped channels).

Reply field `sample_index` (0.2) is the sample index of the output's first sample.
Without it the output is aligned with the input. A plugin with look-ahead (output
lags its input) reports an earlier index and may return fewer samples than it
received, including none; the host keeps the output aligned by sample index (CLAUDE.md
rule 8), so the delay never shifts it against other channels or probes. The host
never hands such an empty result on (since 0.2.8): no node, plugin or built-in, is
sent a `transform` with zero samples. Such a
plugin should also declare `latency_samples` in its manifest.

Each event is `{"sample_index": int, "label": str, "duration": int, "payload": {...}}`.

What the host accepts in a result (a plugin is untrusted, rule 9; checked
since the red team of 2026-11-26, `docs/SECURITY.md`); a result breaking one
is an error naming the plugin:

- the output, each signal rail and each feature window start at sample 0 or
  later and end within the input given so far (at their rate, by the exact
  ratio of the rates; one sample of rounding);
- at most one event per sample of the block given, plus 16; each with only
  the fields above, a `label` of 1 to 256 characters without control
  characters (tabs, newlines), a `sample_index` within the input given, a
  `duration` ≥ 0, and a `payload` of up to 32 plain values (text up to 256
  characters, finite numbers, true/false, null) by name;
- each stderr line is kept up to 4 KB;
- in a live run, a result within 2 s of the request: a plugin that does not
  answer is stopped, not restarted, and the run passes the strip's input
  through for the rest of the run (offline: 10 s, restarted up to 3 times).

**Feature results (0.2.14).** A plugin whose manifest has `type: "analysis"` (a
Features output) replies without a `data` array. Its `result` carries `features`,
the feature windows completed by this call (possibly none), in order:

```json
{"type": "result", "id": 7, "state": {...}, "events": [],
 "features": [{"window": [1000, 1500], "dims": ["channel", "feature"],
               "coords": {"channel": ["Fz", "Cz"], "feature": ["alpha", "beta"]},
               "data": "f0"}]}
```

`window` is the source sample range `[start, stop)` the values were computed from,
`dims` names each axis of the array named by `data` (sent like any other array),
`coords` optionally labels the entries of a dimension (`channel` must hold
channel labels), and `timestamp` optionally gives the LSL time of the window's
first sample. The host keeps the windows' order; without `timestamp` it times a
window from the block's timestamp, which can differ in the last bits with how the
stream is cut, so a plugin that wants exact times anchors them to its first block
(keeping that anchor in `state`). The result must not depend on how the stream is cut into blocks
(acceptance test 1), so a windowing plugin keeps its unfinished window in `state`.

**Feature units (0.2.19).** A feature window may state its unit: `unit` for every
value (`"V^2/Hz"`, `"dB"`, `"Hz"`; `"1"` for a dimensionless value such as
coherence), or, when the values along one dimension differ in unit, `unit_dim`
(one of `dims`) and `units`, one unit per entry of that dimension, in order:

```json
{"window": [1000, 1500], "dims": ["channel", "measure"],
 "coords": {"measure": ["exponent", "peak_frequency"]},
 "unit_dim": "measure", "units": ["1", "Hz"], "data": "f0"}
```

Units are plain ASCII (`^` for powers). Without them the unit is not stated;
hosts show the values unlabelled and write no unit.

**Rails (0.2.17).** A plugin whose manifest has extra ports (each naming a
`rail`, see `manifest.schema.json`) gets a `rails` object in `transform` and in
`fit`, by input port name, over the same samples as `data`:

```json
"rails": {"ics": {"type": "signal", "data": "r1", "info": {...}, "sample_index": 1000},
          "power": {"type": "features", "windows": [ ...as in features... ]},
          "cues": {"type": "events", "events": [{"sample_index": 1010, "label": "left", ...}]}}
```

A Signal rail covers exactly the block's samples; a Features rail holds the
windows that ended inside the block (`start < window end <= stop`); the Events
rail holds the events inside it. Its `result` may carry `rails` for its extra
outputs, by output port name: `{"type": "signal", "data": NAME, "sample_index":
int, "info": {...}}` (index and info optional: aligned with the input, same info)
or `{"type": "features", "windows": [...]}`. Events are always written through
`events`. The Python SDK hands the rails to the plugin as `info["rails"]` and takes
them from a dict result's `rails`.

The host owns model and state; the plugin keeps nothing between blocks except the
models it was given. A plugin that crashes or times out is restarted and continues
with the state the host already holds.

### `flush` → `result` (0.2)

Sent once at the end of a stream (offline runs, conformance), with the same fields as
`transform` but no `data`, `sample_index` or `timestamp`. A plugin with look-ahead
replies with the samples it still holds (a `result` with `sample_index`); any other
plugin replies with an empty `data` array, or with a `bad_request` error (0.1
plugins), which the host treats as "nothing held".

### `shutdown` → `ok`

The plugin replies and exits with status 0.

### Errors

Instead of the expected reply a plugin may answer
`{"type": "error", "id": N, "error": CODE, "message": "..."}`:

| Code | Meaning |
|---|---|
| `bad_request` | malformed frame or unknown message type; the plugin keeps running |
| `unknown_model` | `model_id` not loaded; the host sends `load_model` and retries |
| `plugin_error` | the plugin's own code failed on this request |
| `unsupported_version` | (to `hello`) the host speaks an older spec series than the plugin; the plugin exits |

## Sterile worker (internal)

Sterile mode (`docs/STERILE.md`) uses the same framing for MeegXer's own
worker, which is not a plugin: both ends are the same MeegXer version (the
`hello` reply's `manifest` is `{"name": "meegxer.sterile_worker", "version":
V}` and the host refuses another `V`), so this part is internal and may change
with any release.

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

## Conformance

`meegxer-plugin check IMAGE` runs a plugin through the protocol and the processor
contract: handshake, manifest validation, an unknown message type, fit (if
required), acceptance test 1 (block-wise output with random block sizes equals one
pass, with state carried by the host), recovery after the worker is killed mid-stream,
and clean shutdown.
