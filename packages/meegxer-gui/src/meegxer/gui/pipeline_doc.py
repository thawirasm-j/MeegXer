"""The GUI's model of a pipeline: a chain of strips (docs/DESIGN.md §3.7).

Pure Python (no Qt), so it is easy to test. The chain is the pipeline's node list
without probes: the Input strip (the source) first, then processors and sinks in
order. Probe taps are generated, one after the source and after every processor,
so any point of the chain can be shown without reloading the pipeline.

The mode comes from the Input strip: an LSL source is live; a file, BIDS or
synthetic source is played live or processed offline (``input_mode``).
Compatibility is strict: a strip whose availability does not fit the mode is
incompatible, and the band-pass is the one adaptable node (``phase``).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import PurePath
from typing import Any, Literal

from meegxer.core.manifest import SPEC_VERSION
from meegxer.core.registry import canonical_name
from meegxer.gui.labels import SHOWN_IN_MS, choice_label, unit_label

Mode = Literal["live", "offline"]
Group = Literal["input", "preprocess", "features", "output"]
Manifest = dict[str, Any]

PROBE = "meegxer.core.probe"
FEATURE_PROBE = "meegxer.core.feature_probe"
ERP_PROBE = "meegxer.core.erp_probe"  # an epochs rail: its running ERP
FEATURE_KEEP_WINDOWS = 600  # live: feature windows a Features tap keeps
TAP_PREFIX = "tap_"
LIVE_ONLY_SOURCES = {"meegxer.core.lsl_in"}
DEFAULT_OFFLINE_SOURCES = {"meegxer.core.file", "meegxer.core.bids"}
SYNTHETIC = "meegxer.core.synthetic"
# the GUI's defaults where they differ from the node's: synthetic input played
# live runs until stopped (a live calibration never runs out of it)
SOURCE_DEFAULTS: dict[str, dict[str, Any]] = {SYNTHETIC: {"duration": 0.0}}
BIDS_SOURCE = "meegxer.core.bids"
FILE_SOURCE = "meegxer.core.file"
LSL_SOURCE = "meegxer.core.lsl_in"
BIDS_ENTITIES = ("subject", "session", "task", "run")
# what an empty setting means, on a strip ("-" said nothing)
EMPTY_TEXT: dict[tuple[str, str], str] = {
    ("meegxer.nodes.epochs", "events"): "every event",
    ("meegxer.nodes.csp", "classes"): "not chosen",
    ("meegxer.nodes.lda", "classes"): "not chosen",
    ("meegxer.core.bids", "subject"): "every subject",
    ("meegxer.core.bids", "session"): "any",
    ("meegxer.core.bids", "task"): "any",
    ("meegxer.core.bids", "run"): "any",
}
MAX_STRIP_PARAMS = 3
# what a strip becomes offline with its phase or method auto (or zero, analytic):
# not offered in the Add strip menu, still loaded from pipelines that name them
OFFLINE_VARIANTS = {
    "meegxer.nodes.fir_filter_zerophase",
    "meegxer.nodes.iir_filter_zerophase",
    "meegxer.nodes.notch_zerophase",
    "meegxer.nodes.hilbert_envelope_analytic",
}
FILTER_NODES = {  # a high- or low-pass shows one cut-off (FIR too: beta B24)
    "meegxer.nodes.iir_filter", "meegxer.nodes.iir_filter_zerophase",
    "meegxer.nodes.fir_filter", "meegxer.nodes.fir_filter_zerophase",
}  # fmt: skip
FILTER_UNUSED = {"highpass": {"high"}, "lowpass": {"low"}}  # edges a kind ignores


@dataclass
class StripNode:
    id: str
    node: str
    params: dict[str, Any] = field(default_factory=dict)
    pass_uncalibrated: bool = False
    strip_params: list[str] = field(default_factory=list)
    recording: dict[str, Any] = field(default_factory=dict)  # input strip only
    channel_types: list[str] = field(default_factory=list)  # processors; [] = EEG
    input: str = ""  # the strip it reads; "" = the nearest one of its input type


RAIL_LABELS = {"ics": "ICs", "sources": "Sources", "events": "Events"}


def subjects_text(subjects: list[str]) -> str:
    """``3 subjects: 001, 002, 003`` (the first four, then …)."""
    shown = ", ".join(subjects[:4]) + (", …" if len(subjects) > 4 else "")
    return f"{len(subjects)} subjects: {shown}"


def rail_label(name: str) -> str:
    """A rail's name as the chain view shows it (spec 0.2.17 rail names)."""
    return RAIL_LABELS.get(name, name.replace("_", " ").capitalize())


@dataclass
class Rail:
    """A parallel rail above the signal (docs/RAILS.md): what one strip (or the
    input) produces for later strips to read. ``readers`` read it; ``lane`` is
    its row above the signal (0 is the lowest)."""

    id: str  # "events", a feature strip's id, or "strip:port" for a rail port
    kind: Literal["events", "features", "signal"]
    label: str
    producer: str  # strip id
    readers: list[str] = field(default_factory=list)
    lane: int = 0
    writers: list[str] = field(default_factory=list)  # later strips adding to it
    ends: str = ""  # the strip rewriting it (an ICA after a file's ICs): it ends there
    follows: str = ""  # the rail it rewrites, whose row it continues


# strips that put events on the Events rail when a setting of theirs is on
EVENT_SWITCHES = {"meegxer.nodes.ssvep_cca": "detections"}
# strips that put events on the Events rail besides those of category events
# (Review, the detectors, Reject segments, which marks each cut)
EVENT_WRITERS = frozenset(
    {
        "meegxer.core.reject_segments",
        "meegxer.core.epoch_review",  # listed under Epochs: its relabelled events
        "meegxer.nodes.lda",  # its class events (pred_left …)
    }
)


# strips whose amounts are in their input's shown unit (µV for volts, µV/s
# after a derivative, no unit after Normalize, …): their "µV" settings show
# that unit once the input's units are known (decided 2026-12-11)
INPUT_UNIT_NODES = frozenset({"meegxer.nodes.maths", "meegxer.nodes.threshold"})


def tap_id(strip_id: str) -> str:
    """The probe id of a tap: after a strip, or on a rail output (``ica1:ics``)."""
    return TAP_PREFIX + strip_id.replace(":", "__")


GROUP_NAMES = {
    "input": "Input",
    "preprocess": "Preprocessing",
    "features": "Feature extraction",
    "output": "Output",
}
# headings for a manifest ``category`` (spec 0.2.15) the menu does not place
CATEGORY_NAMES = {
    "filters": "Filters",
    "reference": "Channels & reference",
    "events": "Marking & review",
    "artifacts": "Artifact removal",
    "rate": "Transforms",
    "basic": "Basic operations",
    "epochs": "Epochs",
    "spectral": "Spectral",
    "time-frequency": "Time–frequency",  # noqa: RUF001
    "connectivity": "Connectivity",
    "complexity": "Complexity",
    "decoding": "Decoding & BCI",
    "files": "Files",
    "bids": "BIDS derivatives",
    "streams": "Streams",
    "actions": "Actions",
}
# the Add strip menu: its sections and, in each, the submenus with the
# categories they list (a submenu titled "" lists its strips in the section
# itself). A section is a group (by data type), apart from Epochs (no group),
# which takes from every group the strips of category epochs and those that
# read the epochs rail (an epochs script, whatever its category). Categories
# the table does not place get a submenu of their own after these; strips
# with none go under Other.
MENU: list[tuple[str, str, list[tuple[str, set[str]]]]] = [
    ("Preprocessing", "preprocess", [
        ("Filters", {"filters"}),
        ("Channels & reference", {"reference"}),
        ("Marking & review", {"events"}),
        ("Artifact removal", {"artifacts"}),
        ("Transforms", {"rate", "time-frequency"}),
        ("Basic operations", {"basic"}),
    ]),
    ("Epochs", "", [("", {"epochs"})]),
    ("Feature extraction", "features", [
        ("Spectral", {"spectral", "time-frequency"}),
        ("Connectivity & complexity", {"connectivity", "complexity"}),
        ("Decoding & BCI", {"decoding"}),
    ]),
    ("Output", "output", [
        ("Files", {"files"}),
        ("BIDS derivatives", {"bids"}),
        ("Streams", {"streams"}),
        ("Actions", {"actions"}),
    ]),
]  # fmt: skip
# the built-in strips in the order they usually run, which the menu follows
MENU_ORDER = [f"meegxer.{n}" for n in (
    "nodes.fir_filter", "nodes.iir_filter", "nodes.notch",
    "nodes.pick_channels", "nodes.rereference", "nodes.channel_maths",
    "nodes.interpolate_bads",
    "nodes.csd",
    "nodes.detect_amplitude", "nodes.detect_blinks", "nodes.detect_muscle",
    "core.review", "core.reject_segments",
    "nodes.eog_regression", "nodes.ica", "nodes.remove_components",
    "nodes.resample", "nodes.hilbert_envelope", "nodes.maths",
    "nodes.smooth", "nodes.detrend", "nodes.normalize",
    "nodes.derivative", "nodes.threshold",
    "nodes.epochs", "core.epoch_review",
    "nodes.psd", "nodes.band_power", "nodes.specparam", "nodes.morlet",
    "nodes.connectivity", "nodes.complexity",
    "nodes.csp", "nodes.lda", "nodes.ssvep_cca",
    "core.edf_writer", "core.set_writer", "core.epochs_writer",
    "core.feature_tsv", "core.ica_writer",
    "core.bids_writer", "core.bids_epochs", "core.bids_features",
    "core.lsl_out", "core.lsl_features_out",
    "nodes.keyboard",
)]  # fmt: skip
# marks in front of nodes the user added: a custom script or local plugin runs
# unsandboxed on this computer; a container plugin runs isolated
ORIGIN_MARKS = {"custom": "✎", "plugin": "⬡"}


def category_label(category: str) -> str:
    if not category:
        return "Other"
    return CATEGORY_NAMES.get(category) or category.replace("-", " ").capitalize()


class PipelineDoc:
    """Chain of strips plus the Input strip's mode."""

    def __init__(self, manifests: list[Manifest]) -> None:
        self.manifests: dict[str, Manifest] = {m["name"]: m for m in manifests}
        self.strips: list[StripNode] = []
        # the document's own name and description, kept from the file it came
        # from and written back (the chain does not show them)
        self.name = ""
        self.description = ""
        self.input_mode: Mode = "live"
        # the rails the input starts (describe_source "carries": a .set's ICs)
        self.input_rails: tuple[str, ...] = ()
        self.input_events = 0  # events the input carries (from its description)
        # what reading the input found, for its strip ("32 ch · 250 Hz · 2:00")
        self.input_summary = ""
        # their labels, in order of first appearance (the class pickers' lists)
        self.event_labels: list[str] = []
        # a BIDS input's dataset: its recordings (list_bids) and why there are
        # none; None until its folder has been listed
        self.bids_listing: dict[str, Any] | None = None
        # an every-subject BIDS input: the subjects Run offline runs ([]: every
        # one); a run option (meegxer run --subjects), not saved in the pipeline
        self.run_subjects: list[str] = []
        # each strip's input's shown unit (by strip id), from the run's data:
        # what an INPUT_UNIT_NODES strip's "µV" settings are in
        self.input_units: dict[str, str] = {}

    def param_unit(self, strip: StripNode, spec: dict[str, Any]) -> str:
        """The unit a setting is shown in: its manifest's, or, for a strip
        whose amounts follow its input, the input's shown unit once known."""
        unit = unit_label(spec.get("unit"))
        if unit == "µV" and strip.node in INPUT_UNIT_NODES:
            return self.input_units.get(strip.id, unit)
        return unit

    def bids_choices(self, strip: StripNode, entity: str) -> list[str] | None:
        """A BIDS input's values for ``entity`` (subject, session, task, run)
        in its dataset, among the recordings that match the others it names;
        None when its folder has not been listed yet."""
        listing = self.bids_listing
        if listing is None or listing.get("root") != strip.params.get("root"):
            return None
        chosen = {k: str(strip.params.get(k) or "") for k in BIDS_ENTITIES
                  if k != entity}  # fmt: skip
        values = {
            r[entity] for r in listing["recordings"]
            if r.get(entity) and all(not v or r.get(k) == v for k, v in chosen.items())
        }  # fmt: skip
        return sorted(values)

    # -- manifests ----------------------------------------------------------------

    def set_manifests(self, manifests: list[Manifest]) -> None:
        """The installed nodes changed (a plugin was added)."""
        self.manifests = {m["name"]: m for m in manifests}

    def manifest(self, strip: StripNode | str) -> Manifest:
        name = strip if isinstance(strip, str) else strip.node
        return self.manifests[name]

    def role(self, strip: StripNode | str) -> str:
        return str(self.manifest(strip)["role"])

    def nodes_for_palette(self) -> list[Manifest]:
        """Manifests that can be added as strips (processors and sinks), apart
        from the offline variants a strip's phase or method picks."""
        addable = [
            m
            for m in self.manifests.values()
            if m["role"] in ("processor", "sink") and m["name"] not in OFFLINE_VARIANTS
        ]
        return sorted(addable, key=lambda m: (m["role"], m["name"]))

    def sources(self) -> list[Manifest]:
        return sorted(
            (m for m in self.manifests.values() if m["role"] == "source"),
            key=lambda m: m["name"],
        )

    # -- mode and compatibility ---------------------------------------------------

    @property
    def source(self) -> StripNode | None:
        return self.strips[0] if self.strips else None

    @property
    def mode(self) -> Mode:
        if self.source is not None and self.source.node in LIVE_ONLY_SOURCES:
            return "live"
        return self.input_mode

    def mode_is_fixed(self) -> bool:
        """LSL input is always live; other sources can be played or processed."""
        return self.source is not None and self.source.node in LIVE_ONLY_SOURCES

    def incompatibility(
        self, strip: StripNode | str, params: dict[str, Any] | None = None
    ) -> str | None:
        """Why this node cannot run in the current mode, or None."""
        manifest = self.manifest(strip)
        if isinstance(strip, StripNode):
            params = strip.params
        availability = manifest.get("availability", "both")
        if self.mode == "live":
            if availability == "offline":
                return "Offline only"
            if (params or {}).get("phase") == "zero":
                return "Zero-phase needs offline"
            if (params or {}).get("method") == "analytic":
                return "Analytic signal needs offline"
        elif availability == "online":
            return "Live only"
        return None

    def input_missing(self) -> str | None:
        """What the input still needs before anything can be read (a file,
        a dataset folder, a stream's name), in words; None when it has it."""
        src = self.source
        if src is None:
            return None
        if src.node == FILE_SOURCE and not str(src.params.get("path") or ""):
            return "choose the recording file on the Input strip"
        if src.node == BIDS_SOURCE and not str(src.params.get("root") or ""):
            return "choose the BIDS dataset folder on the Input strip"
        if src.node == LSL_SOURCE and not str(src.params.get("stream_name") or ""):
            return "name the LSL stream on the Input strip"
        return None

    def problems(self) -> list[str]:
        """Reasons the pipeline cannot start (empty when it can)."""
        issues = [
            f"{s.id}: {reason}"
            for s in self.strips
            if (reason := self.incompatibility(s)) is not None
        ]
        if self.source is None:
            issues.insert(0, "no input")
        elif (missing := self.input_missing()) is not None:
            issues.insert(0, missing)
        elif (
            self.mode == "offline"
            and self.source.node == SYNTHETIC
            and not float(self.source.params.get("duration") or 0)
        ):
            issues.insert(0, "the synthetic input runs forever: set its duration "
                             "to process it offline")  # fmt: skip
        return issues

    def missing_positions(self, channels: list[dict[str, Any]]) -> dict[str, list[str]]:
        """Strips that need electrode positions (manifest ``requires_positions``)
        and the good channels they process that have none, given the input's
        channels as ``describe_source`` reports them (after the Recording edits)."""
        found: dict[str, list[str]] = {}
        for strip in self.strips:
            if not self.manifest(strip).get("requires_positions"):
                continue
            types = self.processed_types(strip)
            missing = [
                c["label"]
                for c in channels
                if (c.get("type") or "eeg") in types
                and not c.get("bad")
                and c.get("position") is None
            ]
            if missing:
                found[strip.id] = missing
        return found

    # -- strips -------------------------------------------------------------------

    def _new_id(self, node: str) -> str:
        base = node.rsplit(".", 1)[-1].replace("_", "")[:10] or "node"
        taken = {s.id for s in self.strips}
        n = 1
        while f"{base}{n}" in taken:
            n += 1
        return f"{base}{n}"

    def _defaults(self, node: str) -> dict[str, Any]:
        return {p["name"]: p["default"] for p in self.manifest(node)["params"]}

    def set_source(self, node: str, params: dict[str, Any] | None = None) -> StripNode:
        """Replace the Input strip (keeps its id, so taps stay where they are)."""
        if self.role(node) != "source":
            raise ValueError(f"{node} is not a source")
        defaults = {**self._defaults(node), **SOURCE_DEFAULTS.get(node, {})}
        strip = StripNode("input", node, {**defaults, **(params or {})})
        if self.strips and self.role(self.strips[0]) == "source":
            self.strips[0] = strip
        else:
            self.strips.insert(0, strip)
        if node not in LIVE_ONLY_SOURCES:
            self.input_mode = "offline" if node in DEFAULT_OFFLINE_SOURCES else "live"
        return strip

    def insert(self, index: int, node: str) -> StripNode:
        """Add a processor or sink at chain position ``index`` (after the input)."""
        if self.role(node) not in ("processor", "sink"):
            raise ValueError(f"{node} cannot be added as a strip")
        strip = StripNode(self._new_id(node), node, self._defaults(node))
        self.strips.insert(max(1, min(index, len(self.strips))), strip)
        return strip

    def move(self, strip_id: str, index: int) -> None:
        """Drag a strip to chain position ``index`` (the input stays first)."""
        strip = self.get(strip_id)
        if strip is self.source:
            raise ValueError("the Input strip stays first")
        old = self.strips.index(strip)
        self.strips.pop(old)
        if index > old:
            index -= 1
        self.strips.insert(max(1, min(index, len(self.strips))), strip)

    def remove(self, strip_id: str) -> None:
        strip = self.get(strip_id)
        if strip is self.source:
            raise ValueError("the Input strip cannot be removed")
        self.strips.remove(strip)
        for other in self.strips:  # who read it goes back to the nearest
            if other.input.split(":", 1)[0] == strip_id:
                other.input = ""

    def get(self, strip_id: str) -> StripNode:
        for strip in self.strips:
            if strip.id == strip_id:
                return strip
        raise KeyError(strip_id)

    def source_entry(self, *, with_recording: bool = True) -> dict[str, Any]:
        """The input strip as a pipeline node (for describing the recording)."""
        src = self.source
        if src is None:
            raise ValueError("no input")
        entry: dict[str, Any] = {"node": src.node, "params": copy.deepcopy(src.params)}
        if with_recording and src.recording:
            entry["recording"] = copy.deepcopy(src.recording)
        return entry

    def tappable(self) -> list[StripNode]:
        """Strips followed by a probe tap: the input and every processor with a
        Signal output (Features strips branch off the chain untapped)."""
        return [
            s
            for s in self.strips
            if self.role(s) in ("source", "processor")
            and [p["type"] for p in self.manifest(s)["outputs"][:1]] == ["signal"]
        ]

    def feature_taps(self) -> list[StripNode]:
        """Feature strips: their tap shows the feature view (a spectrum per
        window, or values over time)."""
        return [s for s in self.strips[1:] if self.produces_features(s)]

    def rail_taps(self) -> list[str]:
        """Signal rail outputs a tap can show (``ica1:ics``: the components;
        ``input:ics``: a file's own)."""
        return [
            f"{s.id}:{port['name']}"
            for s in self.strips
            for port in self.rail_outputs(s)
            if port["type"] == "signal"
        ]

    def rail_outputs(self, strip: StripNode) -> list[dict[str, Any]]:
        """A strip's rail outputs; the input's only those its file carries
        (``input_rails``: an EEGLAB file with a decomposition, its ICs)."""
        ports = [p for p in self.manifest(strip)["outputs"][1:] if p.get("rail")]
        if strip is self.source:
            ports = [p for p in ports if p["name"] in self.input_rails]
        return ports

    def tap_kind(self, key: str) -> str:
        """``signal`` (after a strip on the signal), ``rail`` (a Signal rail
        output, e.g. the ICs), ``erp`` (an epochs rail: its running ERP) or
        ``features`` (after a feature strip, or another Features rail
        output)."""
        if ":" in key:
            strip_id, port_name = key.split(":", 1)
            ports = self.manifest(self.get(strip_id))["outputs"][1:]
            port: dict[str, Any] = next(
                (p for p in ports if p["name"] == port_name), {}
            )
            if port.get("type") == "features":
                return "erp" if port.get("rail") == "epochs" else "features"
            return "rail"
        return "features" if self.produces_features(self.get(key)) else "signal"

    def group(self, strip: StripNode | str) -> Group:
        """Input, preprocessing (Signal in and out), feature extraction (Signal
        to Features) or output (sinks): from the node's role and ports, so
        plugins are grouped too."""
        manifest = self.manifest(strip)
        role = manifest["role"]
        if role == "source":
            return "input"
        if role in ("sink", "probe"):
            return "output"
        outputs = {p["type"] for p in manifest["outputs"]}
        return "preprocess" if outputs <= {"signal"} else "features"

    def is_custom(self, strip: StripNode | str) -> bool:
        """Added by the user (a custom script or a plugin), not built in."""
        return bool(self.manifest(strip).get("origin", "builtin") != "builtin")

    def default_types(self, strip: StripNode | str) -> list[str]:
        """Channel types the node processes unless the strip names others."""
        return list(self.manifest(strip).get("channel_types") or ["eeg"])

    def processed_types(self, strip: StripNode) -> list[str]:
        return strip.channel_types or self.default_types(strip)

    def category(self, strip: StripNode | str) -> str:
        return str(self.manifest(strip).get("category") or "")

    def mark(self, strip: StripNode | str) -> str:
        """``✎`` (custom script or local plugin), ``⬡`` (container plugin) or
        nothing (built in)."""
        return ORIGIN_MARKS.get(str(self.manifest(strip).get("origin", "builtin")), "")

    def palette_sections(self) -> list[tuple[str, list[tuple[str, list[str]]]]]:
        """The add-strip menu (``MENU``): per section, its submenus, each
        listing the built-ins in the order they usually run, then the nodes
        the user added; categories the menu does not place after them, then
        Other (no category). Empty submenus and sections are left out."""
        out = []

        def epochs_strip(n: str) -> bool:
            """Listed under Epochs: category epochs, or it reads the epochs rail."""
            return self.category(n) == "epochs" or any(
                p.get("rail") == "epochs" for p in self.manifest(n)["inputs"][1:]
            )

        def ordered(names: list[str]) -> list[str]:
            last = len(MENU_ORDER)
            return sorted(names, key=lambda n: (
                self.is_custom(n),
                MENU_ORDER.index(n) if n in MENU_ORDER else last, n))  # fmt: skip

        palette = [m["name"] for m in self.nodes_for_palette()]
        for heading, group, submenus in MENU:
            known = set().union(*(cats for _, cats in submenus))
            if group:
                nodes = [n for n in palette
                         if self.group(n) == group and not epochs_strip(n)]  # fmt: skip
                listed = [(label, [n for n in nodes if self.category(n) in cats])
                          for label, cats in submenus]  # fmt: skip
                others = sorted({self.category(n) for n in nodes} - known - {""})
                listed += [(category_label(c),
                            [n for n in nodes if self.category(n) == c])
                           for c in others]  # fmt: skip
                listed.append(("Other", [n for n in nodes if not self.category(n)]))
            else:  # Epochs: its one list
                listed = [(submenus[0][0], [n for n in palette if epochs_strip(n)])]
            listed = [(label, ordered(names)) for label, names in listed if names]
            if listed:
                out.append((heading, listed))
        return out

    def group_label(self, strip: StripNode | str) -> str:
        """``Preprocessing``, ``Custom feature extraction``, ...: the group by
        data type, marked custom for scripts and plugins."""
        name = GROUP_NAMES[self.group(strip)]
        return f"Custom {name.lower()}" if self.is_custom(strip) else name

    def input_of(self, strip: StripNode) -> str | None:
        """The strip this one reads from: the one it names (``input``) if that is
        an earlier strip with the right output type, otherwise the nearest such
        strip (spec 0.2.7), as the pipeline resolves it."""
        choices = self.input_choices(strip)
        if strip.input in choices:
            return strip.input
        return choices[0] if choices else None

    def input_choices(self, strip: StripNode) -> list[str]:
        """Earlier strips this one could read from, nearest first: those whose
        output has the type of its input."""
        inputs = self.manifest(strip)["inputs"]
        if not inputs:
            return []
        wanted = inputs[0]["type"]
        index = self.strips.index(strip)
        main = [
            earlier.id
            for earlier in reversed(self.strips[:index])
            if (outputs := self.manifest(earlier)["outputs"])
            and outputs[0]["type"] == wanted
        ]
        return main + self.rail_choices(strip)

    def rail_choices(self, strip: StripNode) -> list[str]:
        """Rail outputs of earlier strips this one could take as its main input
        (``"ica1:ics"``, spec 0.2.18), nearest first: of its type, and of its
        space when both name one (spec 0.2.22: no ICs for re-reference)."""
        inputs = self.manifest(strip)["inputs"]
        if not inputs:
            return []
        space = inputs[0].get("space", "")
        index = self.strips.index(strip)
        return [
            f"{earlier.id}:{port['name']}"
            for earlier in reversed(self.strips[:index])
            for port in self.rail_outputs(earlier)
            if port["type"] == inputs[0]["type"]
            and not (space and port.get("space") and port["space"] != space)
        ]

    def choice_label(self, choice: str) -> str:
        """How the inspector's *Reads* names a choice: a rail output by its rail
        and writer (ICs (ICA + ICLabel)), a feature strip by its rail name."""
        from meegxer.gui.names import title  # names imports nothing from here

        sid, _, port = choice.partition(":")
        strip = self.get(sid)
        if not port:
            return self.rail_name(strip)
        rail = next(p.get("rail", "") for p in self.manifest(strip)["outputs"]
                    if p["name"] == port)  # fmt: skip
        return f"{rail_label(rail)} ({title(strip.node, strip.params)})"

    def set_input(self, strip_id: str, source: str) -> None:
        """Make a strip read ``source`` ("" for the nearest of its type)."""
        strip = self.get(strip_id)
        if source and source not in self.input_choices(strip):
            raise ValueError(f"{strip_id} cannot read from {source}")
        strip.input = source

    # -- rails (docs/RAILS.md) ------------------------------------------------------

    def rail_name(self, strip: StripNode) -> str:
        """A feature rail's name: its strip's title, numbered when the chain has
        more than one (Band power, Band power·2)."""
        from meegxer.gui.names import rail_title  # names imports nothing from here

        name = rail_title(strip.node, strip.params)
        same = [s for s in self.strips if self.produces_features(s)
                and rail_title(s.node, s.params) == name]  # fmt: skip
        n = same.index(strip) + 1 if strip in same else 1
        return name if n == 1 else f"{name}·{n}"

    def produces_features(self, strip: StripNode) -> bool:
        outputs = self.manifest(strip)["outputs"]
        return bool(outputs) and outputs[0]["type"] == "features"

    def rails(self) -> tuple[list[Rail], dict[str, str]]:
        """The parallel rails of this chain and the strips that need a rail that
        is not there (strip id -> rail).

        Events: started by the input when it has events, else by the first
        strip that writes events (a review, a detector); every later strip
        that writes events adds to it, and strips that fit on labelled trials
        read it.
        Features: one rail per feature strip, read by the strips that take it
        as input. Every rail runs on to the end of the chain, so each has its
        own row: Events on top, then the feature rails, earliest highest (a
        strip pushing up into its rail crosses no earlier rail). A rail that
        rewrites another (an ICA strip after a file's ICs) continues its row."""
        needs: dict[str, str] = {}
        rails: list[Rail] = []
        for strip in self.strips[1:]:
            if self.produces_features(strip):
                readers = [s.id for s in self.strips if self.input_of(s) == strip.id]
                rails.append(Rail(strip.id, "features", self.rail_name(strip),
                                  strip.id, readers))  # fmt: skip
        self._port_rails(rails, needs)
        order = {s.id: i for i, s in enumerate(self.strips)}
        rails.sort(key=lambda r: order[r.producer])  # stable: a strip's own order
        rows = [r for r in rails if not r.follows]
        lane = {r.id: len(rows) - 1 - i for i, r in enumerate(rows)}  # chain order
        for rail in rails:  # a rail comes after the one it rewrites
            if rail.follows:
                lane[rail.id] = lane[rail.follows]
            rail.lane = lane[rail.id]
        labelled = [
            s.id for s in self.strips[1:]
            if self.manifest(s).get("fit_events") or self.acts(s)
            or any(p.get("rail") == "events" for p in self.manifest(s)["inputs"][1:])
        ]  # fmt: skip
        source = self.source
        writers = [s.id for s in self.strips[1:] if self.writes_events(s)]
        if source is not None and self.carries_events():
            writers.insert(0, source.id)
        if writers:
            start = order[writers[0]]  # a reader before the first writer has none
            readers = [sid for sid in labelled if order[sid] > start]
            rails.append(Rail("events", "events", "Events", writers[0], readers,
                              lane=len(rows), writers=writers[1:]))  # fmt: skip
            labelled = [sid for sid in labelled if order[sid] <= start]
        needs.update({sid: "Events" for sid in labelled})
        return rails, needs

    def writes_events(self, strip: StripNode) -> bool:
        """It puts events on the Events rail: a strip of category events (review,
        detector, Reject segments, or a plugin in that category), Review epochs
        or a classifier (LDA)."""
        manifest = self.manifest(strip)
        switch = EVENT_SWITCHES.get(strip.node)  # events only when it is on
        if switch is not None:
            return bool(strip.params.get(switch))
        return manifest.get("category") == "events" or strip.node in EVENT_WRITERS

    def _port_rails(self, rails: list[Rail], needs: dict[str, str]) -> None:
        """Rails written by extra output ports (spec 0.2.17), read by the extra
        input ports of later strips naming them; a reader whose rail no earlier
        strip writes needs it."""
        written: dict[str, Rail] = {}  # rail name -> its nearest writer so far
        count: dict[str, int] = {}  # writers of each rail so far (Epochs·2)
        for strip in self.strips:
            manifest = self.manifest(strip)
            if strip is self.source:  # the rails its file carries (a .set's ICs)
                manifest = {**manifest, "inputs": [], "outputs": [
                    manifest["outputs"][0], *self.rail_outputs(strip)]}  # fmt: skip
            for port in manifest["inputs"][1:]:
                name = port.get("rail", "")
                if not name or name == "events":
                    continue
                if name in written:
                    written[name].readers.append(strip.id)
                else:
                    needs.setdefault(strip.id, rail_label(name))
            for port in manifest["outputs"][1:]:
                name = port.get("rail", "")
                if name:
                    rail_id = f"{strip.id}:{port['name']}"
                    count[name] = count.get(name, 0) + 1
                    label = rail_label(name) + (f"·{count[name]}" if count[name] > 1
                                                else "")  # fmt: skip
                    rail = Rail(rail_id, port["type"], label, strip.id)
                    rails.append(rail)
                    if name in written:  # rewritten here: the earlier one ends
                        written[name].ends = strip.id
                        rail.follows = written[name].id
                    written[name] = rail
        for rail in rails:  # strips taking the rail as their main input
            if rail.kind != "events" and ":" in rail.id:
                taking = [s.id for s in self.strips if s.input == rail.id]
                rail.readers += [sid for sid in taking if sid not in rail.readers]

    def carries_events(self) -> bool:
        """The input starts the Events rail: a recording with events (offline or
        played live), or an LSL input with a marker stream."""
        source = self.source
        if source is None:
            return False
        if source.node == "meegxer.core.lsl_in":
            return bool(source.params.get("marker_stream"))
        return self.input_events > 0

    def lowered(self, strip: StripNode) -> bool:
        """Feature and output strips sit below the signal line and draw from it
        (or from a rail); the signal passes over them."""
        return self.group(strip) in ("features", "output")

    def acts(self, strip: StripNode) -> bool:
        """An action sink (the keyboard): it acts on the Events rail (SSVEP's
        or LDA's detections), not on the signal it is placed after."""
        return self.manifest(strip).get("category") == "actions"

    def reads_signal(self, strip: StripNode) -> bool:
        """Its main input is the signal line (not a rail output such as ICs,
        nor an action sink, which reads the Events rail)."""
        if self.acts(strip):
            return False
        inputs = self.manifest(strip)["inputs"]
        upstream = self.input_of(strip) or ""
        return bool(inputs) and inputs[0]["type"] == "signal" and ":" not in upstream

    def rail_lanes(self) -> int:
        """Rows the rails take above the signal (a missing rail keeps one)."""
        rails, needs = self.rails()
        lanes = max((r.lane + 1 for r in rails), default=0)
        return lanes + (1 if needs and not any(r.kind == "events" for r in rails)
                        else 0)  # fmt: skip

    def tap_delays(self, timing_ms: dict[str, float], sfreq: float) -> dict[str, float]:
        """Estimated ms each tappable strip runs behind the input: the measured
        computing time (``timing_ms``, per strip id) of the strips on its path,
        plus the built-in delay their manifests declare (``latency_samples``)."""
        totals: dict[str, float] = {}
        for strip in self.tappable():
            total = 0.0
            sid: str | None = strip.id
            while sid is not None:
                on_path = self.get(sid)
                total += timing_ms.get(sid, 0.0)
                declared = int(self.manifest(on_path).get("latency_samples") or 0)
                if declared and sfreq:
                    total += 1000 * declared / sfreq
                upstream = self.input_of(on_path)
                sid = upstream.split(":", 1)[0] if upstream else None
            totals[strip.id] = total
        base = totals.get(self.source.id, 0.0) if self.source else 0.0
        return {sid: max(0.0, t - base) for sid, t in totals.items()}

    # -- what a strip shows -------------------------------------------------------

    def primary_params(self, strip: StripNode) -> list[str]:
        params = self.manifest(strip)["params"]
        names = [p["name"] for p in params if p.get("primary")]
        if not names:
            names = [p["name"] for p in params if not p.get("advanced")][:1]
        unused = FILTER_UNUSED.get(str(strip.params.get("kind")), set())
        if strip.node in FILTER_NODES:
            names = [n for n in names if n not in unused]
        return names

    def shown_params(self, strip: StripNode, advanced: bool) -> list[str]:
        """Friendly mode: the crucial parameters. Advanced: up to 3 picked ones
        (the crucial ones until the user picks)."""
        known = {p["name"] for p in self.manifest(strip)["params"]}
        picked = [n for n in strip.strip_params if n in known]  # D3: drop unknown
        if advanced and picked:
            return picked
        return self.primary_params(strip)[: MAX_STRIP_PARAMS if advanced else None]

    def format_param(self, strip: StripNode, name: str) -> str:
        spec = next(p for p in self.manifest(strip)["params"] if p["name"] == name)
        value = strip.params.get(name, spec["default"])
        if spec["type"] == "bool":
            text = "on" if value else "off"
        elif spec["type"] == "enum":
            text = choice_label(name, value)
        elif spec["type"] == "float" and (strip.node, name) in SHOWN_IN_MS:
            return f"{float(value) * 1e3:g} ms"  # kept in seconds, read in ms
        elif spec["type"] == "float":
            text = f"{float(value):g}"
        elif spec["type"] == "string":
            # empty: what that means for this setting, not a bare dash
            text = str(value) or EMPTY_TEXT.get((strip.node, name), "none")
            if (not value and self.run_subjects and strip.node == BIDS_SOURCE
                    and name == "subject"):  # fmt: skip
                text = subjects_text(self.run_subjects)  # chosen for the run
            if not value and spec.get("path"):
                text = "not chosen"
            if spec.get("path") and value:  # the name; the inspector has the path
                text = PurePath(str(value).replace("\\", "/")).name or text
        else:
            text = str(value)
        unit = self.param_unit(strip, spec)
        return f"{text} {unit}".strip()

    # -- pipeline files -----------------------------------------------------------

    def to_pipeline(
        self, *, taps: bool = True, tap_keep_seconds: float = 1.0
    ) -> dict[str, Any]:
        """The pipeline document, with a probe tap after every tappable strip
        (``taps=False`` for saving: taps are regenerated when loading)."""
        nodes: list[dict[str, Any]] = []
        tappable = {s.id for s in self.tappable()} if taps else set()
        for strip in self.strips:
            entry: dict[str, Any] = {
                "id": strip.id,
                "node": strip.node,
                "params": copy.deepcopy(strip.params),
            }
            if strip.pass_uncalibrated:
                entry["pass_uncalibrated"] = True
            if strip.strip_params:
                entry["strip_params"] = list(strip.strip_params)
            if strip.channel_types and strip.channel_types != self.default_types(strip):
                entry["channel_types"] = list(strip.channel_types)
            if strip.recording:
                entry["recording"] = copy.deepcopy(strip.recording)
            if strip.input and strip.input in self.input_choices(strip):
                entry["input"] = strip.input
            elif ":" in (resolved := self.input_of(strip) or ""):
                # a rail output (an epochs rail): the core's default takes only
                # a strip's main output, so the choice shown must be written
                entry["input"] = resolved
            nodes.append(entry)
            if not taps:
                continue
            if strip.id in tappable:
                nodes.append(
                    {
                        "id": tap_id(strip.id),
                        "node": PROBE,
                        "input": strip.id,
                        "params": {"label": strip.id, "keep_seconds": tap_keep_seconds},
                    }
                )
            if self.produces_features(strip) and strip is not self.source:
                params = {"label": strip.id, "keep_windows": FEATURE_KEEP_WINDOWS}
                nodes.append(
                    {
                        "id": tap_id(strip.id),
                        "node": FEATURE_PROBE,
                        "input": strip.id,
                        "params": params,
                    }
                )
            for port in self.rail_outputs(strip):
                if port["type"] in ("signal", "features"):
                    key = f"{strip.id}:{port['name']}"
                    if port["type"] == "signal":
                        node = PROBE
                        params = {"label": key, "keep_seconds": tap_keep_seconds}
                    elif port["rail"] == "epochs":
                        node, params = ERP_PROBE, {"label": key}
                    else:
                        node = FEATURE_PROBE
                        params = {"label": key, "keep_windows": FEATURE_KEEP_WINDOWS}
                    tap = {"id": tap_id(key), "node": node, "input": key}
                    nodes.append({**tap, "params": params})
        document: dict[str, Any] = {"spec_version": SPEC_VERSION}
        if self.name:
            document["name"] = self.name
        if self.description:
            document["description"] = self.description
        return {**document, "nodes": nodes}

    def load_pipeline(self, data: dict[str, Any]) -> None:
        """Replace the chain from a pipeline document; probes become taps."""
        strips: list[StripNode] = []
        nodes = data.get("nodes", []) if isinstance(data, dict) else None
        if not isinstance(nodes, list) or not all(isinstance(e, dict) for e in nodes):
            raise ValueError("not a pipeline document (expected {'nodes': [...]})")
        for entry in nodes:
            if entry["node"] in (PROBE, FEATURE_PROBE, ERP_PROBE):
                continue
            node = canonical_name(entry["node"])  # names before 0.2.1 still load
            if node not in self.manifests:
                raise KeyError(f"node {entry['node']!r} is not installed")
            strips.append(
                StripNode(
                    entry.get("id") or self._new_id(node),
                    node,
                    {**self._defaults(node), **entry.get("params", {})},
                    bool(entry.get("pass_uncalibrated", False)),
                    list(entry.get("strip_params", [])),
                    dict(entry.get("recording", {})),
                    list(entry.get("channel_types", [])),
                    str(entry.get("input") or ""),
                )
            )
        if not strips or self.role(strips[0]) != "source":
            raise ValueError("a pipeline starts with its input (a source)")
        self.strips = strips
        self.name = str(data.get("name") or "")
        self.description = str(data.get("description") or "")
        if strips[0].node not in LIVE_ONLY_SOURCES:
            self.input_mode = (
                "offline" if strips[0].node in DEFAULT_OFFLINE_SOURCES else "live"
            )
