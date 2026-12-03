# Node manifest: rules beyond the schema

`manifest.schema.json` checks each field; the rules below tie fields together,
and a host refuses a manifest that breaks one, naming the rule
(`meegxer.core.manifest.Manifest`). They are part of the spec.

## Ports

- **Per role:** a source has no input and at least one output; a processor at
  least one of each; a probe one input and no output; a sink at least one input
  and no output.
- **Main ports:** the first input and the first output are the main ports (the
  chain) and name no `rail`. A stream processor's main ports are Signal.
- **Rail ports:** every further port names the `rail` it reads or writes. Only
  a processor has further ports, except that a source may have further outputs
  (a rail its input carries, spec 0.2.21). The Events rail (`events`) is read
  by an Events input; no output writes it, and no further output is an Events
  port (events travel with the transform's result).
- **Space:** only Signal ports name a `space`; two ports that both name one
  connect only when it is the same (spec 0.2.22).
- **Names:** port names are unique among a node's inputs, and among its
  outputs.

## Parameters

- Parameter names are unique within a node.
- `min` is at most `max`, and the `default` is a valid value (inside the
  bounds, one of the `choices`).
- `unit` is for float and int parameters; `extensions` needs `path`.
- `live_params` names parameters the node has.

## Fitting

- Only a processor may set `requires_fit`; `fit_events` needs `requires_fit`.

## Plugins

A host builds a plugin's node from the manifest the plugin sends in its
`hello` reply (`plugin-protocol.md`), and also refuses a plugin manifest that:

- has another `role` than `processor` (sources, probes and sinks are the host's
  own trusted I/O, CLAUDE.md rule 9);
- has a main input that is not Signal (a Features main input is built-in
  only, spec 0.2.23);
- has a `name` starting with `meegxer.`.

## Reserved names

- **Node names:** `meegxer.` is MeegXer's own nodes'. `script.` is the prefix
  MeegXer gives a custom script without a `NAME` (`docs/PORTING.md`); a
  container plugin should not use it.
- **Rails:** `events`, `epochs` and `ics` are interpreted by hosts (the Events
  rail; the Epochs strip's epochs; an ICA's components). A node that writes a
  rail under one of these names writes what the name means.
