# Pipeline: rules beyond the schema

`pipeline.schema.json` checks each field; the rules below tie the nodes
together, and a host refuses a pipeline that breaks one, naming the node
(`meegxer.core.graph.Graph`). They are part of the spec.

## Nodes and inputs

- **One source, first.** A pipeline has exactly one source, and it is the
  first node; a source takes no `input`. Several sources may come in a 1.x
  minor, as an addition (`docs/dev/SPEC_FREEZE.md`, D2).
- **Ids** are unique within the pipeline. A node without one gets its name's
  last segment plus a counter (`iir_filter1`).
- **Inputs** name an earlier node, so the graph is acyclic by construction:
  `id` for that node's main output, or `id:port` for one of its rail outputs
  (`ica1:ics`, spec 0.2.18). An omitted `input` is the nearest earlier source
  or processor whose output type matches the node's main input (spec 0.2.7):
  a plain list is a linear chain from which Features nodes branch off.
- **Connections:** the output a node reads must be of its main input's type,
  and when both ports name a `space`, the same one (spec 0.2.22). A node that
  reads a rail gets it from the nearest earlier node that writes it (the
  Events rail: the stream's own events).

## Fields by role

- `pass_uncalibrated` and `channel_types`: processors only.
- `recording`: the source only.
- `channel_types` defaults to the node's manifest `channel_types`, and to EEG
  for a node that declares none (spec 0.2.15).
- `strip_params` is display only: a name the node does not have is dropped
  with a warning (spec 0.2.24).

## Probes

A probe in a pipeline is a tap the host shows (a signal view, an ERP); it
changes nothing downstream. Hosts also add and remove their own probes while
running (the GUI's taps), so a probe is never something a pipeline relies on.
