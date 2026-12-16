# The 1.0 spec freeze (M12.1)

What freezing the specs at 1.0 takes: the decisions made, then an audit of each
spec against the code (2026-12-02, at 0.5.0b4), sorted into what blocks the
freeze, bugs, text to fix, and decisions still open. References are
`file:line` at the audited commit.

**Frozen at spec 1.0.0** (step 4 below): every item here is fixed or decided.
The schemas' `$id`s name the `spec-v1.0.0` tag
(`https://raw.githubusercontent.com/thawirasm-j/MeegXer/spec-v1.0.0/spec/…`),
so they resolve once that tag is pushed (the maintainer's to push; the spec's
tags are kept apart from the package releases').

## Decisions (2026-12-02)

- **Audit first**, then freeze (this document).
- **What is frozen at 1.0** (stable; only additive changes until 2.0): the node
  manifest (`manifest.schema.json`), the pipeline (`pipeline.schema.json`), the
  session (`session.schema.json`, `session.md`), the plugin protocol
  (`plugin-protocol.md`) and the BIDS-derivatives layout
  (`bids-derivatives.md`): what other people build on.
- **What stays internal** (versioned, free to change; the daemon and the GUI
  ship together): the control API (`control-api.md`) and the display protocol
  (`display-protocol.md`).
- **Deprecation policy:** after 1.0, a field, value or message can be
  deprecated in a minor release: it is still accepted, with a warning naming
  its replacement, and removed only in 2.0. Pipelines, sessions and plugins
  written for any 1.x (and for 0.2.x, see B1) load through 1.x.
- **Unknown fields (D1):** fields named `x-*` are allowed and ignored
  everywhere, an extension space; any other unknown field is refused, with a
  message naming the newer spec version it needs (B4).
- **One source, first (D2):** written into the 1.0 spec; several sources can
  come in 1.x as an addition.
- **A session's two versions (D7):** the session's `spec_version` governs; its
  pipeline's must be the same.
- **A plugin's reply `info` (D9):** the host carries channel types, positions
  and classes over by label; the wire is unchanged.
- **`strip_params` (D3):** display only, so a name the node does not have is
  dropped with a warning instead of refusing the pipeline (done, spec 0.2.24).
- **Display-only parameters (D4):** a manifest flag marks them; they are left
  out of the model fingerprint, so changing one never marks a refit (done,
  `display_only`, spec 0.2.24).
- **Hashes (D6):** `sha256:<hex>` everywhere; bare hex is read as deprecated
  (done, spec 0.2.24).
- **Lists in strings (D8):** comma-separated strings at 1.0, their format
  written down (`spec/README.md`); JSON arrays can come in 1.x as an
  addition.
- **Pass-through (D5):** the pipeline key `pass_uncalibrated` is frozen; the
  CLI and the RPC are internal and keep their names.
- **The manifest's `image` (D10):** informational; the host never acts on it.
- **`latency_samples` (D11):** informational, deprecated at 1.0.
- **Names (D12):** kept; a rename after 1.0 waits for 2.0.
- **MeegXer-only fields (D13):** marked advisory (UI hints) or built-in only
  in the schema.
- **`channel_types` (D14):** the closed list is kept at 1.0; more types are
  an addition.
- **The Sterile worker (D15):** internal, described in `docs/STERILE.md`, left
  out of the freeze.
- **Operational limits (D16):** host defaults, not spec rules.
- **Conformance conventions (D17):** the suite's, not the protocol's.
- **Closed session objects (D18):** provenance, and also the environment and
  each reference (found open too), take the named fields and `x-*` (done,
  spec 0.2.24).

## B. Blockers: the freeze cannot be declared without these

- **B1. One version gate.** Every schema pins `spec_version` to
  `^0\.2\.[0-9]+$` (`manifest.schema.json:20`, `pipeline.schema.json:15`,
  `session.schema.json:15`), and nothing compares it with the reader's
  `SPEC_VERSION` (`graph.py:209`, `session.py:289`): any 0.2.x is accepted,
  including a future 0.2.99; once `SPEC_VERSION` is "1.0.0", MeegXer would
  write files its own schemas refuse; narrowed to `^1\.`, every existing file
  is refused, against the deprecation policy. Needed: one gate (pipelines,
  sessions, manifests) that accepts 0.2.x with a deprecation warning, accepts
  1.x, refuses a newer major with a clear message; the patterns widened to
  match; tests for each case. Writing restamps the current version
  (`graph.py:273`), so a re-saved file is upgraded: say so.
  *Resolved* (spec 0.2.24): `meegxer.core.manifest.check_spec_version`,
  used by manifests, pipelines and sessions; the patterns accept 0.2.x and
  1.x; a session's version governs its pipeline's (D7).
- **B2. What a manifest's `spec_version` means.** 43 built-ins declare "0.2.0",
  4 "0.2.20", 2 "0.2.23", while using fields up to 0.2.23
  (`nodes/_manifest.py:27`, `probes.py`, `sources.py`, `lsl.py`); scripts write
  "0.2.5" while emitting 0.2.15/0.2.16 fields (`plugins/script.py:343`,
  `octave_script.py:57`). Needed: a definition (proposed: the spec version the
  manifest was written for; the host accepts any it can read under B1) and
  every built-in, SDK and script stamped consistently.
  *Resolved:* that definition, in `spec/README.md` and the schema; built-ins
  and the manifests made for scripts carry `SPEC_VERSION` (a test checks every
  registered node), so the freeze restamps them all at once. The SDKs'
  versions are the handshake's (B3).
- **B3. Version negotiation in the plugin handshake.** The host sends its
  `spec_version` in `hello` and ignores the plugin's reply version
  (`worker.py:270-279`); the SDKs ignore the host's; the Octave SDK always says
  "0.2.5" (`meegxer_plugin_run.m:50`), the Python SDK "0.2.23"
  (`meegxer_plugin.py:65`); `wire.PROTOCOL = "meegxer.plugin/0.2"` is never sent
  (`wire.py:19`). Needed: the protocol's major in `hello`, checked both ways;
  the host sends a field newer than the plugin's declared version only if the
  plugin can take it (today `filters`, `rails`, `events` are sent to every
  plugin).
  *Resolved* (spec 0.2.24): `hello`'s `spec_version` is the version each side
  speaks; the host checks the plugin's under the B1 gate, both SDKs answer
  `unsupported_version` to a host of an older series, and `filters` goes only
  to plugins speaking 0.2.19 or later (rails and events only ever went to
  plugins declaring them). Both SDKs speak the host's version (a test), and
  the unused `wire.PROTOCOL` is gone. A plugin ignores fields it does not know.
- **B4. Room for 1.x additions.** `additionalProperties: false` closes the
  manifest root (`manifest.schema.json:7`), ports (`:178`), every parameter
  branch, and the pipeline's and session's objects: any field added in 1.x
  makes a 1.0 host refuse the newer file. Needed: a rule (open decision D1).
  *Resolved* (D1, spec 0.2.24): every closed object takes `x-*` fields
  (`patternProperties`), ignored by readers and not written back; any other
  unknown field is refused, and B1 names the newer version a file needs.

## Bugs found (each its own fix, before the freeze)

- **A feature table from a rail input crashes.** For an input `"id:port"`
  (e.g. a spectrum of the ICs, `ica1:ics`), the BIDS features writer looks up
  the node `self._graph["ica1-ics"]` (`bids_out.py:538, 555`): `KeyError`.
- **A Review strip's `file` is not a path in sessions.** Sessions make
  relative, and resolve, only parameters named `path`, `root` or `ica`
  (`session.py:47, 637`); the review strips' `file` (`review.py:314`,
  `epoch_review.py:110`, a `path: save` parameter) is neither. Pick path
  parameters by the manifest's `path` flag (spec 0.2.20), not by name.
- **The Python SDK ignores `MEEGXER_PROTOCOL_FD`** (`meegxer_plugin.py:262`,
  always `sys.stdout.buffer`): output a C library prints corrupts the stream.
  The spec (`plugin-protocol.md:8-13`) and the Octave SDK use the descriptor.
- **The node list the daemon serves fails the manifest schema** (49 of 49
  nodes): `manifest_to_dict` writes `null` bounds, empty `path`/`category`,
  `choices` and `unit` on every parameter (`control.py:83-120`). Its consumers
  (the GUI, `meegxer nodes`) cope, but a third-party client reading it against
  the published schema cannot. *Resolved:* the control API is internal (the
  decisions above), so `list_nodes` keeps its normalised shape;
  `control-api.md` now says it is a view, not manifest files.
- **The GUI drops a pipeline's `name`, `description` and hand-written probes**
  on open (`pipeline_doc.py:889-919`) and writes only `spec_version` and
  `nodes` (`:887`): re-saving loses them. *Resolved* for `name` and
  `description` (kept and written back); probes stay host-managed (the GUI
  makes its own taps), which the pipeline spec is to say (T).
- **A plugin's reply `info` loses channel types and positions**
  (`adapter.py:126-135`: `ch_types`, `positions`, `ch_classes`, `ch_scores`
  dropped, `bads` reset): a plugin that removes one channel makes everything
  downstream EEG with no positions (BIDS `channels.tsv`, no `electrodes.tsv`).
  *Resolved* (D9): the host carries them over by label.

## T. Text to fix (the specs say something the code does not)

Manifest:
- `manifest.schema.json:5` says "Spec version 0.2.0"; `spec/README.md:10-13`
  summarises the 0.2.0 fields only; the changelog bullets run out of order.
  Rewrite as the current field list plus an ordered changelog. *Fixed.*
- `type` (`:33`): "stream … at the same rate" (Resample is a stream and changes
  the rate); "probes and sinks use stream" (the ERP and feature probes are
  `analysis`). *Fixed.*
- `rail` (`:198`) names only `events` and `ics` (also `epochs`; source outputs
  since 0.2.21). *Fixed.*
- `channel_types` has no `default` though its text says EEG. *Fixed.*
- `references[].url` declares `format: uri`, never checked (`manifest.py:150`
  validates without a format checker): check it or drop it. *Fixed:* dropped
  (any text; a reference may point at a lab page).
- `unit` is listed in the shared parameter properties but refused by the bool,
  enum and string branches, with an unhelpful error; `extensions` is accepted
  without `path`. *Fixed:* `unit` says float and int only; `extensions` now
  needs `path` (every built-in has it).
- Rules only in code: port counts per role, Signal main ports for stream
  processors, where rails may be, `space` only on Signal ports, unique names,
  defaults inside bounds, `live_params` naming parameters (`manifest.py:206-280`);
  plugin rules: processor role, no `meegxer.` prefix, Signal main input
  (`adapter.py:540-548`). Write them in one normative place. *Fixed:*
  `spec/manifest.md`.
- Reserved names: `meegxer.` (in prose only), `script.` (not at all), the rail
  names the host interprets (`events`, `epochs`, `ics`). *Fixed:*
  `spec/manifest.md`.
- `$id` is unversioned and unresolvable: make it versioned. *With the freeze*
  (step 4 below), for all three schemas.

Pipeline:
- `pipeline.schema.json:5` says "Spec version 0.2.10"; `spec/README.md:14-22`
  stops at 0.2.7 and gives the old default for `input`. *Fixed.*
- `pass_uncalibrated`, `channel_types`, `recording` are allowed on any node by
  the schema, refused on the wrong role by the code (`graph.py:219-257`); the
  `channel_types` default is the node's manifest default since 0.2.15, not EEG
  (`:74, :89`). *Fixed:* `spec/pipeline.md` and the schema; `recording` on a
  processor was in fact ignored, not refused: now refused.
- The one-source-first rule is in the code only (`graph.py:133-149`): see D2.
  *Fixed:* `spec/pipeline.md`.
- Probes are host-managed (the GUI's taps): say so. *Fixed:* `spec/pipeline.md`.

Session:
- `session.schema.json:5`, `session.md:1, 37, 41` say 0.2.9. *Fixed.*
- "The pipeline is embedded unchanged" (`session.md:18`, schema `:19`): it is
  normalised (`session.py:204`: defaults filled in, `input`s explicit, legacy
  names updated, version restamped, `name`/`description` dropped). *Fixed:*
  `session.md` principle 1 and the schema say how it is written.
- `session.md:154` says a differing `spec_version` is refused: nothing compares
  it (B1). *Fixed* with B1.
- Provenance keys `engine`, Octave `script`, and `references` are not in
  `session.md`'s table; `spec/README.md` has no bullet after 0.2.9. *Fixed.*
- A session passed to the API as a dict resolves relative paths against the
  current folder (`api/__init__.py:138`): document it. *Fixed:* `session.md`
  (*Paths*).

Plugin protocol:
- `hello` examples say "0.2.1" (`:91-92`), as do conformance
  (`conformance.py:132`) and the SDK docstring; SDK ids are still
  `meegxer-python/0.1.0`, `meegxer-octave/0.1.0`. *Fixed:* the SDK ids carry
  the spec version (`meegxer-python/0.2.24`).
- Sandbox (`:17-26`): the code adds `--name`, a 64 MB `/tmp`, `--cpus`, live
  `--cpuset-cpus` (`worker.py:119-145`); unsandboxed local plugins and scripts
  (`LocalLauncher`, `MEEGXER_ALLOW_UNSANDBOXED`) are not mentioned, so "the
  plugin has no network" reads as always true. *Fixed.*
- Restarts: `:205-207` says a crashed or timed-out plugin is restarted; `:147`
  and `adapter.py:504` say a live timeout is not. *Fixed.*
- Framing errors are fatal in both SDKs (`meegxer_plugin.py:271`,
  `meegxer_plugin_run.m:172`), not answered with `bad_request` (`:228`).
  *Fixed:* the spec says a frame the plugin cannot read ends it.
- Unwritten rules: the `model` reply is an object, event payload keys at most
  64 characters, `flush` carries no `rails`, a 0.1 plugin's refused `flush` is
  recognised by its message (`adapter.py:113, 352, 383, 385`). *Fixed.*
- The Octave SDK has no rails, no features results and no reply `info`: a
  table of what each SDK supports. *Fixed:* `plugin-protocol.md` (*SDKs*).
- The Octave script frame adds `manifest` and `plugins`
  (`octave_script.py:272`); the Sterile `hello` adds `code`
  (`sterile.py:256`). *Fixed:* both internal, in `docs/OCTAVE.md` and
  `docs/STERILE.md`.
- Plugins take Signal input only (`adapter.py:544`): say so. *Fixed.*

BIDS derivatives:
- `bids-derivatives.md:1` says 0.2.12 (content is 0.2.19); the example
  `"Version": "0.1.0a6"`. *Fixed.*
- The `--bids` command line (`:160-167`): `--ses`, `--run-label`,
  `--subjects` comma-separated or repeated, `--jobs`, exit status 2 for
  unreviewed recordings. *Fixed.*
- Written but not described: the `acq-` entity (`bids_out.py:46`), `boundary`
  rows in `_events.tsv` (`:343`), the `n/a` defaults in `_eeg.json` (`:461`);
  `Container.Type` is "docker" with Podman too (`:213`), and custom scripts are
  labelled "(unsandboxed)" in Sterile mode (`:209`). *Fixed:* all described.

## D. Decisions still open (the maintainer's)

Each with the recommendation first.

- **D1. Unknown fields in a newer file.** *Recommended:* fields named `x-*`
  are allowed and ignored everywhere (an extension space); other unknown
  fields are refused with a message naming the newer spec version they need.
  *Or:* every reader ignores unknown fields with a warning (most forgiving; a
  typo is silently lost).
- **D2. One source, first.** *Recommended:* write the rule into the 1.0 spec;
  several sources can come in 1.x as an addition. *Or:* leave it unstated.
- **D3. `strip_params` (display only) can refuse a pipeline** when a node
  renames a parameter (`graph.py:161-171`). *Recommended:* drop unknown names
  with a warning. *Decided:* so; done (spec 0.2.24).
- **D4. Review display presets are processing parameters** (`montage`,
  `highpass`, … in `params`, `review.py:320-326`), so changing one marks
  downstream models "needs refit". *Recommended:* a manifest flag for
  display-only parameters, left out of the fingerprint. *Or:* keep. *Decided:* the flag; done
  (`display_only`, spec 0.2.24).
- **D5. Pass-through has three names** (`pass_uncalibrated`,
  `set_pass_uncalibrated`, `meegxer passthrough`). *Recommended:* keep the
  pipeline key (frozen); the CLI and RPC are internal and may keep theirs. *Decided:* as recommended.
- **D6. Hash format.** Provenance `sha256` is bare hex, file and model hashes
  are `sha256:<hex>`. *Recommended:* `sha256:<hex>` everywhere; bare hex read
  as deprecated. *Decided:* so; done (spec 0.2.24).
- **D7. Two version fields in a session** (top-level `spec_version`, optional
  and unchecked, and the pipeline's). *Recommended:* the session's governs;
  the embedded pipeline's must equal it.
- **D8. Lists as comma-separated strings** (`frequencies`, `keys`, `labels`,
  `reject`). *Recommended:* keep strings at 1.0 and write the format down;
  JSON arrays can be added in 1.x. *Or:* allow arrays before the freeze. *Decided:* strings;
  the format is written in `spec/README.md` (0.2.24).
- **D9. A plugin's reply `info`** (bug above). *Recommended:* the host carries
  types, positions and classes over by channel label; the wire unchanged.
- **D10. The manifest's `image` field** (parsed, never used; the host takes
  the image from the command line or the index). *Recommended:* informational. *Decided:* as recommended. Done: the schema says so (spec 0.2.24).
- **D11. `latency_samples`** (no node declares one; results' `sample_index`
  already reports lag). *Recommended:* informational, deprecated at 1.0. *Decided:* as recommended. Done: the schema says so; the warning comes with the freeze.
- **D12. Names.** The node's `type` (stream/analysis) beside the port `type`
  (the code says `kind`); rail ports named after their rail; the epochs rail on
  a `features` port. *Recommended:* keep (renaming is churn; after 1.0 it waits
  for 2.0). *Decided:* as recommended.
- **D13. MeegXer-only fields.** `advanced`, `primary` (UI hints), `category`'s
  menu groups, Features main inputs and non-processor roles (built-ins only).
  *Recommended:* mark them advisory or built-in only in the schema. *Decided:* as recommended. Done: the schema and `spec/README.md` say so (spec 0.2.24).
- **D14. `channel_types`' closed list** (eeg, eog, emg, ecg, resp, stim, misc).
  *Recommended:* keep at 1.0; more types are an addition. *Decided:* as recommended. Done: the schema says so.
- **D15. The Sterile worker on the plugin protocol** (same magic and messages,
  its own tree encoding, 64 GiB frames). *Recommended:* move it to
  `docs/STERILE.md` and leave it out of the freeze (internal, as the control
  API). *Decided:* as recommended. Done: in `docs/STERILE.md` (*The worker's protocol*).
- **D16. Operational limits written as rules** (2 s live, 10 s offline, 3
  restarts, frame sizes). *Recommended:* host defaults, not part of the spec. *Decided:* as recommended. Done: `plugin-protocol.md` says so.
- **D17. Conformance's conventions** (a `classes` parameter, the go/stop test
  epochs). *Recommended:* document them as the conformance suite's, not the
  protocol's. *Decided:* as recommended. Done: `plugin-protocol.md` (*Conformance*) lists them as the suite's.
- **D18. The provenance object is the only open one** in the session schema.
  *Recommended:* closed, with `x-*` (D1). *Decided:* so; done (spec 0.2.24),
  with the environment and each reference, which were open too.

## Order of work

1. The bugs above, one PR each.
2. B1–B4 with D1, D2, D7, D9 decided (the version gate, the manifest's version,
   the handshake, unknown fields).
3. The text fixes (T), spec by spec, with the remaining decisions.
4. The freeze: `VERSION` 1.0.0, the schemas' patterns and `$id`s, the
   deprecation policy in `spec/README.md`, every built-in and SDK restamped,
   and a manifest declaring `latency_samples` warned as deprecated (D11).
   *Done:* templates, the reference plugin, docs and tests restamped too; a
   test reads a 0.2.x file only where reading one is the point.
