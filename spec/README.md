# MeegXer plugin specification

Language-neutral definition of how MeegXer talks to processing nodes and clients
(CLAUDE.md rule 11). The Python and Octave SDKs implement this spec; they do not
define it.

- **Versioning:** semver, recorded in `VERSION`, independent of package versions.
  `0.x` means unstable: any minor bump may break compatibility.
  A manifest's, pipeline's or session's `spec_version` is the spec version it
  was written for: at least the version that added each field it uses. A
  host reads it under one gate (0.2.24). MeegXer's built-in nodes, and the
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
- **Contents:**
  - `manifest.schema.json` (0.2.0): node manifest: identity (`name`, `version`),
    `type` (stream | analysis), typed `inputs`/`outputs`, `params` (float, int, bool,
    enum, string with defaults and bounds), `latency_samples`, `requires_fit`, and
    `image` for external plugins. The core ships an identical copy for validation.
    `manifest.md`: the rules the schema cannot express (ports per role, rails,
    parameters, what a plugin may be, reserved names).
  - `pipeline.schema.json` (0.2.1: per-node `pass_uncalibrated`; 0.2.2: per-node
    `strip_params`, display only (since 0.2.24 a name the node does not have
    is dropped with a warning); 0.2.3: `recording` on the source: channel
    names, types, bad flags and positions, a montage, and events; 0.2.4:
    `channel_types` on processors, default EEG only; 0.2.7: an omitted `input`
    takes the nearest earlier node whose output type matches, so Features nodes
    branch off a linear chain): a processing graph as an
    ordered node list;
    each node's `input` names an earlier node (acyclic by construction) and defaults
    to the nearest earlier source or processor, so a plain list is a linear chain.
    `pipeline.md`: the rules the schema cannot express (one source, first;
    fields by role; probes).
  - 0.2.0 also added manifest `role` (source | processor | probe | sink),
    `live_params` (parameters that change without resetting streaming state; on a
    node that needs fitting, since 0.2.6, also without invalidating its model),
    `availability` (online | offline | both) and the per-parameter `advanced` flag
    (hidden in the UI's friendly mode). 0.2.2 added the per-parameter `primary` flag
    (crucial parameters, shown on the node's strip in friendly mode); 0.2.24
    the `display_only` flag (changes only how something is shown: left out of
    the fingerprint models and the output cache depend on).
  - 0.2.8: the host never sends a node a block with zero samples; the empty
    result of a delaying node is not handed on (`plugin-protocol.md`).
  - `session.schema.json` and `session.md` (0.2.9, session format 1.0): the
    session file, the unit of reproducibility: a pipeline plus node versions and
    provenance (external plugins: image, image ID, registry digests), fitted
    models as readable JSON, input/output file hashes and the environment.
  - `bids-derivatives.md` (0.2.12): the BIDS-derivatives layout MeegXer writes
    (`meegxer.core.bids_writer`, `meegxer.core.bids_features`,
    `meegxer.core.bids_epochs`): `desc-` outputs with sidecars,
    `dataset_description.json` with `GeneratedBy`, and the run's session file
    next to each recording. 0.2.11: epochs (`_epo.fif`) and their ERPs
    (`_ave.fif`). 0.2.12: QC reports (`_report.html`, `qc.tsv`, `qc.html`).
  - 0.2.24: one version gate for manifests, pipelines and sessions. A file
    for this series (0.2.x now, 1.x from 1.0) is read; a file for a newer
    series is refused, naming the version it needs; once MeegXer is 1.x, a
    0.2.x file still loads, with a deprecation warning, until 2.0 (the
    deprecation policy, `../docs/SPEC_FREEZE.md`). The schemas' `spec_version`
    patterns accept 0.2.x and 1.x. A schema error in a file written for a newer
    version in the series names that version. Saving writes the current
    version, so a re-saved file is upgraded. A session's `spec_version`
    governs: its pipeline's must be the same.
    Every object the schemas close (a manifest, its ports and parameters; a
    pipeline and its nodes; a session and its sections) also takes fields
    named `x-*`: an extension space that readers ignore (MeegXer does not
    write them back). Any other unknown field is refused. In the plugin
    handshake, `hello`'s `spec_version` is the version each side speaks, and
    each checks the other's (`plugin-protocol.md`).
  - 0.2.23: an analysis processor's main input may be Features: a classifier
    reading a feature strip (the LDA strip reads CSP's windows). Its fit gets
    the windows that ended in the calibration stretch, and the events inside
    it; its transform the windows each stretch of input completes. Plugins
    still take Signal input.
  - 0.2.22: Signal port spaces are checked: an output and an input that both
    name a `space` connect only when it is the same (a `component` rail, the
    ICs, cannot feed an input that takes `sensor` space, e.g. re-reference or
    an ICA). A port that names none connects to any. Hosts offer only
    matching rails.
  - 0.2.21: a source may have extra outputs, each naming a rail its input
    carries (the File input's `ics`: an EEGLAB file's components; its
    `epochs`: an epochs file's epochs); only outputs, and still none for
    probes and sinks.
  - 0.2.20: a string parameter may say it is a path: `path` is `file` (a file
    to read), `folder` or `save` (a file to write), with optional `extensions`
    (`[".set"]`) for the dialog's filter. Hosts offer a Browse button with the
    matching dialog; the value stays a plain string.
  - 0.2.19: feature units. A feature window may carry `unit` (the unit of every
    value, ASCII: `V^2/Hz`, `dB`; `"1"` is dimensionless) or, when the values
    along one dimension differ in unit, `unit_dim` and `units` (one per entry);
    both omitted means not stated (`plugin-protocol.md`). Feature tables write
    the units into their JSON sidecar (`bids-derivatives.md`). Signal info may
    carry `filters`, the filters the stream has been through (`[kind, low,
    high]`), so a 1/f fit can leave their bands out.
  - 0.2.18: a node's `input` may name a rail output of an earlier node,
    `"id:port"` (e.g. `"ica1:ics"`: a spectrum of the components). Signal info
    may carry per-channel `ch_classes` and `ch_scores` (e.g. ICLabel's most
    likely class of each component and its probability).
  - 0.2.17: rail ports. A port may carry `rail` (the rail an extra port, not the
    first, reads or writes; `events` is the Events rail) and a Signal port
    `space` (`sensor`, `component`, `source`). `fit` and `transform` requests
    carry `rails` for the extra inputs; results carry `rails` for the extra
    outputs (`plugin-protocol.md`).
  - 0.2.16: optional manifest `fit_events`: the node learns from labelled
    trials; its `fit` request carries the calibration's `events` (absolute sample
    indices), and hosts refuse to fit it without any. Needs `requires_fit`.
  - 0.2.15: optional manifest `category`: where a node is listed within its
    group (e.g. `filters`, `spectral`, `files`); hosts group their node menus by
    it, built-ins and plugins alike. Optional `channel_types`: the channel types
    the node processes unless the pipeline names others (default `["eeg"]`).
  - 0.2.14: feature results: an analysis plugin's `result` carries `features`
    (window, dims, coords, optional timestamp and an array per completed window)
    instead of `data`.
  - 0.2.13: optional parameter `step` (float and int parameters): how much one
    step (arrow key, wheel) changes the value in a UI. Hosts choose one when it
    is absent.
  - 0.2.12: manifest `authors`, `references` (each `citation` with an optional
    `doi` or `url`) and `license`, for credit; hosts show them and gather the
    references into session and BIDS provenance. Optional; nothing is refused for
    leaving them out.
  - 0.2.11: manifest `requires_positions`: the node needs an electrode position
    for every good channel it processes (ICA's ICLabel). Hosts check the input
    (after its `recording` overrides) before running and refuse to start without
    them, naming the node and channels; a live stream is checked once it is open.
  - `control-api.md`: JSON-RPC 2.0 methods between the daemon and clients.
  - `display-protocol.md`: decimated min/max envelope frames on the display stream.
  - `plugin-protocol.md` (`meegxer.plugin/0.2`): framed stdin/stdout protocol for
    containerized plugins (handshake, fit, load_model, transform, flush, shutdown,
    errors), with host-owned model and state. 0.2 (spec 0.2.5): results carry the
    `sample_index` of their first sample, so output may lag its input (look-ahead),
    plus the end-of-stream `flush` message and `MEEGXER_PROTOCOL_FD`.

Still 0.x: expect breaking changes until v1.
