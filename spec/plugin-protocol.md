# MeegXer plugin protocol (spec 1.x)

Frozen at spec 1.0: until 2.0 it changes only by additions (`README.md`). Before
1.0 the protocol had versions of its own (`meegxer.plugin/0.1`, `0.2`; a
"(0.2)" below marks what 0.2 added); since 1.0 it follows the spec version,
which `hello` carries.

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
docker run --rm -i --name NAME --network none --read-only --tmpfs /tmp:rw,size=64m \
  --cap-drop ALL --security-opt no-new-privileges --pids-limit 256 --memory 2g \
  [--cpus N] [--cpuset-cpus CPUS] IMAGE
```

(or the same with Podman). A host may add `--cpus` (a CPU cap); in a live run
MeegXer adds `--cpuset-cpus`, keeping the plugin off the CPU its own timing
runs on. A container plugin has no network, no devices and a read-only filesystem
(a 64 MB `/tmp` aside). All data arrives over stdin. Plugins never perform
actions: they return blocks and Events, and trusted host-side sinks act on them.

A plugin may also run **unsandboxed**, as a local process with the user's
permissions (network and files included): a custom script, or a local command
added with `meegxer-plugin add --local`. The protocol is the same; only the
sandbox is missing, so a host runs one only after the user has accepted that
risk (CLAUDE.md rule 9, `docs/CUSTOM_SCRIPTS.md`). The sentences above about
network and files hold for container plugins only.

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
breaking one is a protocol error, and the host stops the plugin. The numbers
here and in the result checks below (sizes, counts, times, restarts) are
MeegXer's defaults, not spec rules: another host, or a later MeegXer, may set
others, so a plugin should stay well inside them. The rules they bound (one
descriptor per array, payloads inside the frame) are the spec's.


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

Request: `{"type": "hello", "id": 1, "spec_version": "1.0.0"}`: the spec
version the host speaks.
Reply: `{"type": "hello", "id": 1, "spec_version": "1.0.0", "manifest": {...},
"sdk": "meegxer-python/1.0.0"}`: the spec version the plugin speaks (its SDK's;
the manifest's own `spec_version` is the version the manifest was written for).
The manifest follows `manifest.schema.json` with `role` `processor` and a
Signal main input; names starting with `meegxer.` are reserved for built-ins
(`manifest.md`, *Plugins*). `sdk` names the SDK and the spec version it speaks.

Versions are checked both ways (0.2.24), by series (`README.md`: 1.x from 1.0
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
arrays; the model is an object (a tree whose top is a mapping). Only sent when
the manifest has `requires_fit: true`.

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
plugin may also declare `latency_samples` in its manifest (informational,
deprecated at 1.0: the `sample_index` it reports already says the lag).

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
  characters, finite numbers, true/false, null) by name, each name up to 64
  characters;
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
models it was given. A plugin that crashes is restarted (up to 3 times in a
row) and continues with the state the host already holds; so is one that times
out offline. In a live run a plugin that times out is stopped, not restarted
(above).

### `flush` → `result` (0.2)

Sent once at the end of a stream (offline runs, conformance), with the same fields as
`transform` but no `data`, `sample_index`, `timestamp` or `rails`. A plugin with look-ahead
replies with the samples it still holds (a `result` with `sample_index`); any other
plugin replies with an empty `data` array, or with a `bad_request` error (0.1
plugins, which do not know the message), which the host treats as "nothing
held".

### `shutdown` → `ok`

The plugin replies and exits with status 0.

### Errors

Instead of the expected reply a plugin may answer
`{"type": "error", "id": N, "error": CODE, "message": "..."}`. A frame the
plugin cannot read (bad magic, a truncated header) ends it: the SDKs exit, and
the host treats that as a crash.

| Code | Meaning |
|---|---|
| `bad_request` | a request the plugin does not know (an unknown message type); the plugin keeps running |
| `unknown_model` | `model_id` not loaded; the host sends `load_model` and retries |
| `plugin_error` | the plugin's own code failed on this request |
| `unsupported_version` | (to `hello`) the host speaks an older spec series than the plugin; the plugin exits |

## SDKs

What each SDK in `packages/meegxer-plugins/sdk/` supports (a plugin written
without an SDK can do all of the protocol):

| | Python | Octave |
|---|---|---|
| `fit`, `transform`, `flush`, `load_model` | yes | yes |
| `fit_events` (events in `fit`) | yes (`info["events"]`) | yes (`info.events`) |
| rail inputs and outputs (`rails`) | yes | no |
| feature results (`features`, an analysis plugin) | yes | no |
| changed signal `info` in a result | yes | no |
| `MEEGXER_PROTOCOL_FD` | yes | yes |

## Sterile worker

Sterile mode reuses this framing for MeegXer's own worker, which is not a
plugin. That use is internal, not part of this spec, and may change with any
release: `docs/STERILE.md` (*The worker's protocol*) describes it.

## Conformance

`meegxer-plugin check IMAGE` runs a plugin through the protocol and the processor
contract: handshake, manifest validation, an unknown message type, fit (if
required), acceptance test 1 (block-wise output with random block sizes equals one
pass, with state carried by the host), recovery after the worker is killed mid-stream,
and clean shutdown.

To exercise a plugin, the suite follows conventions of its own, which are not
protocol rules (a plugin without them still speaks the protocol):

- a plugin that fits on labelled trials (`fit_events`) gets a trial every 2 s,
  labelled in turn with the items of its `classes` parameter, if it has one
  (default `left, right`);
- a plugin that reads the epochs rail gets epochs from -0.2 to 0.5 s around an
  event every second, labelled `go` and `stop` in turn, cut as the Epochs
  strip cuts them.
