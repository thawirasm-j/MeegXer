# MeegXer plugin specification

Language-neutral definition of how MeegXer talks to processing nodes and clients
(CLAUDE.md rule 11). The Python and Octave SDKs implement this spec; they do not
define it.

- **Versioning:** semver, recorded in `VERSION`, independent of package versions.
  **1.0 froze** the manifest, the pipeline, the session, the plugin protocol
  and the BIDS-derivatives layout: until 2.0 they change only by additions (a
  1.x minor adds fields, values or messages; it never removes or changes one).
  The control API and the display protocol stay internal (they ship with the
  daemon and the GUI) and may change with any release.
- **Deprecation:** from 1.0 a field, value or message may be deprecated in a
  minor version: still accepted, with a warning naming what replaces it, and
  removed only in 2.0. Files written for any 1.x, and for 0.2.x, load through
  1.x (0.2.x with a deprecation warning: save it again to write it for 1.x);
  older 0.x files are refused. Deprecated at 1.0: the manifest's
  `latency_samples`, a session's bare-hex `sha256`, the 0.2.x series.
  A manifest's, pipeline's or session's `spec_version` is the spec version it
  was written for: at least the version that added each field it uses. A
  host reads it under one gate (0.2.24): one series, `1.x`. MeegXer's built-in nodes, and the
  manifests it makes for custom and Octave scripts, carry the host's own
  version; a plugin's manifest carries the version its author wrote it for.
  Fields named `x-*` are free for anyone's use in any object the schemas
  define; readers ignore them. A field a later version adds is refused by an
  earlier reader, which names the newer version the file was written for.
- **Lists in parameters** (written down at 0.2.24): a parameter that holds a
  list (channel or event labels, frequencies, key maps, bands) is a `string`:
  items separated by commas, the spaces around each item ignored, empty items
  skipped (`"8, 10,12"` and `"8,10,12,"` are the same list). An item with
  parts writes them `label=value` (a key map: `pred_left=left`) or
  `name:low-high` (a band: `alpha:8-13`). JSON arrays may be accepted as well
  in a 1.x minor; strings stay valid.
- **What a host must honour.** Some manifest fields are advisory: `advanced`,
  `primary` and `category` are UI hints another host may ignore; `image` and
  `latency_samples` are informational (the host runs the image its own
  records name, and each block's `sample_index` reports any lag;
  `latency_samples` is deprecated at 1.0, removed in 2.0). Some are built-in
  only: a plugin is a processor whose main input is Signal; sources, probes,
  sinks and a Features main input are MeegXer's own nodes. `channel_types`'
  list of types is closed at 1.0; more may come in a 1.x minor. The schema
  says the same field by field.

## Contents

| File | What it defines |
|---|---|
| `manifest.schema.json`, `manifest.md` | a node's manifest; `manifest.md` gives the rules the schema cannot express (ports per role, rails, parameters, what a plugin may be, reserved names) |
| `pipeline.schema.json`, `pipeline.md` | a pipeline: an ordered node list; `pipeline.md` gives the rules beyond the schema (one source, first; inputs; fields by role; probes) |
| `session.schema.json`, `session.md` | the session file (format 1.0), the unit of reproducibility: the pipeline as it ran, node versions and provenance, fitted models as readable JSON, input and output hashes, the environment |
| `plugin-protocol.md` | the framed stdin/stdout protocol (`meegxer.plugin/0.2`) between a host and a plugin, with host-owned model and state |
| `bids-derivatives.md` | the BIDS-derivatives layout MeegXer writes, with provenance |
| `control-api.md` | JSON-RPC 2.0 methods between the daemon and its clients (not frozen at 1.0) |
| `display-protocol.md` | decimated min/max envelope frames on the display stream (not frozen at 1.0) |

The core ships identical copies of the three schemas for validation.

## Fields

**Manifest:** `spec_version`, `name`, `version`, `type` (`stream` | `analysis`),
`inputs`, `outputs` (required); `role` (`source` | `processor` | `probe` |
`sink`), `availability` (`online` | `offline` | `both`), `description`,
`image`, `params`, `latency_samples`, `requires_fit`, `requires_positions`,
`fit_events`, `live_params`, `channel_types`, `category`, `authors`,
`references`, `license`.
A **port:** `name`, `type` (`signal` | `features` | `events`), `rail`, `space`
(`sensor` | `component` | `source`, Signal only).
A **parameter:** `name`, `type` (`float` | `int` | `bool` | `enum` | `string`),
`default`, `description`, `advanced`, `primary`, `display_only`; by type
`min`, `max`, `step`, `unit` (float, int), `choices` (enum), `path` and
`extensions` (string).

**Pipeline:** `spec_version`, `nodes` (required); `name`, `description`. A
**node:** `node` (required), `id`, `params`, `input`, `strip_params`,
`pass_uncalibrated`, `channel_types`, `recording`.

**Session:** `meegxer_session`, `pipeline` (required); `spec_version`, `name`,
`description`, `nodes`, `models`, `inputs`, `outputs`, `environment`
(`session.md`).

## Changes

Each version below adds to the one before; a file uses at least the version
that added each field it uses.

- **0.1.0:** the manifest (identity, `type`, typed ports, `params`,
  `latency_samples`, `requires_fit`, `image`); then the pipeline, the control
  API and the plugin protocol `meegxer.plugin/0.1`.
- **0.2.0:** manifest `role`, `live_params` (parameters that change without
  resetting streaming state), `availability`, and the parameter flag
  `advanced` (hidden in the UI's friendly mode).
- **0.2.1:** pipeline `pass_uncalibrated` (per node).
- **0.2.2:** pipeline `strip_params` (per node, display only); the parameter
  flag `primary` (shown on the node's strip in friendly mode).
- **0.2.3:** pipeline `recording` on the source: channel names, types, bad
  flags and positions, a montage, and events.
- **0.2.4:** pipeline `channel_types` on processors.
- **0.2.5:** plugin protocol `meegxer.plugin/0.2`: results carry the
  `sample_index` of their first sample (output may lag its input), the
  end-of-stream `flush`, and `MEEGXER_PROTOCOL_FD`.
- **0.2.6:** `live_params` on a node that needs fitting change without
  invalidating its model.
- **0.2.7:** an omitted `input` takes the nearest earlier source or processor
  whose output type matches, so Features nodes branch off a linear chain.
- **0.2.8:** the host never sends a node a block with zero samples; the empty
  result of a delaying node is not handed on.
- **0.2.9:** the session file (`session.schema.json`, `session.md`).
- **0.2.10:** BIDS-derivatives output (`bids-derivatives.md`).
- **0.2.11:** epochs (`_epo.fif`) and their ERPs (`_ave.fif`) in BIDS
  derivatives; manifest `requires_positions` (the node needs a position for
  every good channel it processes; hosts check before running).
- **0.2.12:** QC reports (`_report.html`, `qc.tsv`, `qc.html`); manifest
  `authors`, `references` (a `citation` with an optional `doi` or `url`) and
  `license`, gathered into session and BIDS provenance.
- **0.2.13:** parameter `step` (float, int): one step's change in a UI.
- **0.2.14:** feature results: an analysis plugin's `result` carries
  `features` instead of `data`.
- **0.2.15:** manifest `category` (where a node is listed within its group)
  and `channel_types` (the types it processes unless the pipeline names
  others; default `["eeg"]`); the pipeline's `channel_types` default becomes
  the node's.
- **0.2.16:** manifest `fit_events`: the node learns from labelled trials; its
  `fit` gets the calibration's events. Needs `requires_fit`.
- **0.2.17:** rail ports: a further port names its `rail`, a Signal port its
  `space`; `fit` and `transform` carry `rails` in and out.
- **0.2.18:** an `input` may name a rail output, `"id:port"` (`"ica1:ics"`);
  Signal info may carry `ch_classes` and `ch_scores`.
- **0.2.19:** feature units (`unit`, or `unit_dim` and `units`), written into
  feature tables' sidecars; Signal info may carry `filters`.
- **0.2.20:** a string parameter may be a `path` (`file`, `folder`, `save`),
  with `extensions`; hosts offer a Browse button.
- **0.2.21:** a source may have further outputs, each naming a rail its input
  carries (an EEGLAB file's `ics`, an epochs file's `epochs`).
- **0.2.22:** Signal port spaces are checked: two ports that both name a
  `space` connect only when it is the same.
- **0.2.23:** an analysis processor's main input may be Features (a classifier
  reading a feature strip); plugins still take Signal input.
- **0.2.24** (the freeze candidate): one version gate for manifests,
  pipelines and sessions (a file for a newer series is refused, naming the
  version it needs; a 0.2.x file loads under 1.x with a deprecation warning
  until 2.0); the plugin handshake checks versions both ways; `x-*` fields in
  every closed object, including a session's provenance, environment and
  references; the parameter flag `display_only`; an unknown `strip_params`
  name dropped with a warning; `recording` refused on a processor; session
  code hashes written `sha256:<hex>`; the list format written down; plugin
  SDK ids carry the spec version (`meegxer-python/0.2.24`).
- **1.0.0** (the freeze): the specs above are stable; nothing else changed
  from 0.2.24. The schemas' `$id`s are versioned
  (`…/spec-v1.0.0/spec/manifest.schema.json`), built-ins and SDKs speak
  1.0.0, and a manifest that declares `latency_samples` is warned that it is
  deprecated.
- **1.1.0:** BIDS derivatives carry the raw events' further columns (`HED`,
  `value`, `response_time`, …) in `_events.tsv`, with their sidecar entries
  (HED maps following renames) in `_events.json`, and inherit `HEDVersion`
  (M12.4: HED passes through). Built-ins and SDKs speak 1.1.0; the manifest,
  pipeline and session schemas are unchanged (their `$id`s stay at
  `spec-v1.0.0`).
