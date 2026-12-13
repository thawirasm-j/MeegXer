"""Node roles and the processor contract (CLAUDE.md rules 6 and 7).

A processor object is stateless: everything that changes while streaming lives in
``state`` and everything learned from calibration lives in ``model``. That is what
lets the real-time and batch schedulers share one implementation (rule 4) and lets
sessions be saved and resumed.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, ClassVar, Literal, NamedTuple

from meegxer.core.block import (
    Block,
    Event,
    EventBlock,
    FeatureBlock,
    SignalInfo,
    Windows,
)
from meegxer.core.manifest import Manifest, ParamValue
from meegxer.core.serialization import State

if TYPE_CHECKING:
    from meegxer.core.mne_export import ExportCode

Mode = Literal["online", "offline"]

type Params = Mapping[str, ParamValue]
type AnyBlock = Block | FeatureBlock | EventBlock


class NodeRole(StrEnum):
    SOURCE = "source"
    PROCESSOR = "processor"
    PROBE = "probe"
    SINK = "sink"


type Output = Block | FeatureBlock | tuple[FeatureBlock, ...]
# what an extra input port receives (docs/RAILS.md, spec 0.2.17): a Signal rail's
# block over the same samples as the main block, the feature windows that ended
# inside it, or the Events rail's events inside it
type RailInput = Block | tuple[FeatureBlock, ...] | tuple[Event, ...]
# what an extra output port writes: a Signal block, or completed feature windows
type RailOutput = Block | tuple[FeatureBlock, ...]


class TransformResult(NamedTuple):
    """``block`` is the output: a Signal block, or for an analysis processor the
    feature windows completed by this call (a tuple, possibly empty). ``rails``
    holds what the extra output ports write, by port name."""

    block: Output
    state: State
    events: tuple[Event, ...] = ()
    rails: Mapping[str, RailOutput] = MappingProxyType({})


def output_blocks(output: Output) -> tuple[Block | FeatureBlock, ...]:
    """A result's output as a tuple of blocks (feature windows one by one)."""
    return output if isinstance(output, tuple) else (output,)


class ProcessorTimeout(RuntimeError):
    """A processor did not answer within its live budget (a plugin's process
    that hangs: docs/SECURITY.md, M4). A live run passes the strip's input
    through instead, for the rest of the run."""


class Processor(ABC):
    """Base class for every processing node, built-in or plugin adapter.

    Contract:

    - ``fit(calibration, params) -> model``: learn from calibration data. Only
      called when ``manifest.requires_fit`` is true. A node that learns from
      labelled trials (manifest ``fit_events``) implements
      ``fit_labelled(calibration, events, params)`` instead: ``events`` are the
      events inside the calibration stretch, at absolute sample indices.
    - Rails (spec 0.2.17): a node with extra input ports (the rails it reads)
      implements ``transform_rails(block, model, state, params, rails)`` and, if it
      fits, ``fit_rails(calibration, params, rails)``; ``rails`` maps each extra
      input's name to its data over the same samples (``RailInput``). Extra output
      ports are written through ``TransformResult.rails``.
    - Features input (spec 0.2.23): a processor whose main input is Features (a
      classifier reading a feature strip) implements
      ``fit_features(windows, events, params)`` and
      ``transform_features(windows, model, state, params)``; ``windows`` holds
      the feature windows that ended in a stretch of their producer's input
      (``Windows``), and ``events`` (with ``fit_events``) the events inside it.
    - ``transform(block, model, state, params) -> (block, state, events)``: process
      one block. ``state`` is ``None`` on the first block of a stream (and after a
      parameter change or refit); the processor initialises it then. Model and state
      must be serializable (see :mod:`meegxer.core.serialization`).
    - Never modify the input block (its data is read-only) and keep no per-stream
      data on ``self``.
    - An analysis processor buffers its input in ``state`` and returns every
      feature window the block completes, as a tuple of FeatureBlocks (none when
      no window is complete yet), so its windows never depend on block sizes.
    - Output samples are aligned by sample index (rule 8). A processor that needs
      look-ahead may return output that lags its input (an earlier
      ``sample_index``, possibly fewer samples, even none) and hand over the rest
      in ``flush`` at the end of the stream. The schedulers drop empty results,
      so a processor is never handed a block with zero samples (spec 0.2.8).
    """

    role: ClassVar[NodeRole] = NodeRole.PROCESSOR
    manifest: ClassVar[Manifest]

    def fit(self, calibration: Block, params: Params) -> State:
        raise NotImplementedError(f"{self.manifest.name} does not implement fit")

    def fit_labelled(
        self, calibration: Block, events: Sequence[Event], params: Params
    ) -> State:
        """Fit with the calibration stretch's events (manifest ``fit_events``).
        Default: the events are not needed, ``fit``."""
        return self.fit(calibration, params)

    def fit_rails(
        self, calibration: Block, params: Params, rails: Mapping[str, RailInput]
    ) -> State:
        """Fit with the rails the extra input ports read, over the calibration
        stretch. Default: the rails are not needed, ``fit``."""
        return self.fit(calibration, params)

    @abstractmethod
    def transform(
        self, block: Block, model: State, state: State | None, params: Params
    ) -> TransformResult: ...

    def fit_features(
        self, windows: Windows, events: Sequence[Event], params: Params
    ) -> State:
        """Fit on feature windows (a Features main input, spec 0.2.23)."""
        raise NotImplementedError(f"{self.manifest.name} takes Signal input")

    def transform_features(
        self, windows: Windows, model: State, state: State | None, params: Params
    ) -> TransformResult:
        """Transform feature windows (a Features main input, spec 0.2.23)."""
        raise NotImplementedError(f"{self.manifest.name} takes Signal input")

    def transform_rails(
        self,
        block: Block,
        model: State,
        state: State | None,
        params: Params,
        rails: Mapping[str, RailInput],
    ) -> TransformResult:
        """Transform with the rails the extra input ports read, over the block's
        samples. Default: the rails are not needed, ``transform``."""
        return self.transform(block, model, state, params)

    def flush(
        self, info: SignalInfo, model: State, state: State | None, params: Params
    ) -> TransformResult | None:
        """End of stream (batch runs). A processor that delays its output (its
        result starts before its input, by ``sample_index``) returns here what it
        still holds for the last samples; ``info`` describes the stream as its last
        block did. Default: nothing held, None."""
        return None

    def for_mode(self, params: Params, mode: Mode) -> Processor:
        """The implementation to run in ``mode``. Adaptable nodes return a variant
        (e.g. the zero-phase filter offline) and raise ``ValueError`` when ``params``
        cannot run in that mode. Default: this processor in every mode."""
        return self

    def export_code(self, params: Params) -> ExportCode | None:
        """This processor's offline computation as MNE/SciPy code for a
        standalone script (``meegxer.core.mne_export``; ``picks``: the
        channels it processes), or None: it has none yet."""
        return None

    def go_live(self, budget: float | None) -> None:  # noqa: B027 - optional hook
        """A live run starts (``budget``: the seconds it may take per block,
        after which it raises :class:`ProcessorTimeout` rather than retry) or
        ends (None). Default: nothing to change (in-process code is timed by
        the run itself)."""

    @classmethod  # noqa: B027 - optional hook
    def warm_up(cls) -> None:
        """Load slow dependencies ahead of use (the daemon calls this in the
        background at startup), so the first block does not stall the real-time
        thread on an import. Default: nothing to load."""

    @classmethod
    def provenance(cls) -> dict[str, Any]:
        """Where this implementation comes from, recorded in sessions: for an
        external plugin its image (``image``, ``image_id``, ``repo_digests``) or
        local command. Built-in nodes: empty (the package version says it all)."""
        return {}

    def describe_model(self, model: State, params: Params) -> dict[str, str]:
        """What a fitted ``model`` does with ``params``, as a few named values
        for the QC report (``meegxer.core.qc``), e.g. the ICA components it
        removes. Default: nothing to say."""
        return {}

    def close(self) -> None:  # noqa: B027 - optional hook
        """Release external resources (e.g. a plugin worker). May be called more
        than once; a processor must work again after ``close`` if used again."""


class _ConfiguredNode(ABC):
    """Sources, probes and sinks are configured once from resolved parameters."""

    manifest: ClassVar[Manifest]

    def __init__(self, params: Mapping[str, object] | None = None) -> None:
        self.params: dict[str, ParamValue] = self.manifest.resolve_params(params)

    def export_code(self) -> ExportCode | None:
        """What this source or sink does, as MNE code for a standalone script
        (``meegxer.core.mne_export``), or None: it has none yet."""
        return None


class Source(_ConfiguredNode):
    """Produces Signal blocks from the start of a stream."""

    role: ClassVar[NodeRole] = NodeRole.SOURCE

    @property
    @abstractmethod
    def info(self) -> SignalInfo: ...

    @property
    def n_samples(self) -> int | None:
        """Total length if known (files, finite synthetic runs), else None."""
        return None

    @abstractmethod
    def read(self, max_samples: int) -> Block | None:
        """Return up to ``max_samples`` new samples, an empty block if none are
        ready yet, or None at the end of the stream."""

    def content_id(self) -> str:
        """Identity of the data beyond the parameters (e.g. a file content hash).

        Part of the source fingerprint, so caches notice a changed file. A source
        with a content id is identified by its content, not by its parameters (a
        moved file is the same data).
        """
        return ""

    def input_files(self) -> list[Path]:
        """The files this source reads (recorded with their hashes in sessions)."""
        return []

    def release(self) -> None:
        """A batch run has read the whole stream and every reader of it is done:
        drop the samples kept for reading (``info``, ``n_samples``, events and
        rails' setup stay). Default: nothing kept, nothing to drop."""

    def rails(self, block: Block) -> dict[str, RailOutput]:
        """What the source's rail outputs (its extra outputs, e.g. the ICs of a
        file that carries a decomposition, docs/RAILS.md) hold over the
        samples of ``block``, which it just read; by output port. Default:
        nothing (a source with rail outputs that has nothing to write leaves
        its rails empty)."""
        return {}

    def new_events(self) -> tuple[Event, ...]:
        """Live events the input carries that arrived since the last call (LSL
        markers), already placed on this source's sample index (rule 8). A
        recording's events come from ``recording_events`` instead."""
        return ()

    @property
    def event_wait(self) -> float:
        """Seconds a labelled calibration waits after its last sample for live
        events still on their way (0: none can arrive late)."""
        return 0.0


class Probe(_ConfiguredNode):
    """Non-modifying tap: sees every block of its input, changes nothing."""

    role: ClassVar[NodeRole] = NodeRole.PROBE

    @abstractmethod
    def tap(self, block: AnyBlock) -> None: ...


class Sink(_ConfiguredNode):
    """Consumes blocks (files, LSL outlets, action sinks)."""

    role: ClassVar[NodeRole] = NodeRole.SINK

    def __init__(self, params: Mapping[str, object] | None = None) -> None:
        super().__init__(params)
        self.skipped: list[str] = []  # saves skipped, why (the run went on)
        self.saved: list[str] = []  # the files it writes (the log names them)
        self.notes: list[str] = []  # what changed mid-run (the run went on)

    def keep_existing(self, path: Path) -> bool:
        """Whether ``path`` exists and may not be replaced (``overwrite`` off): the
        save is skipped, with a note in ``skipped``, and the run goes on.
        Otherwise the sink writes it: ``saved`` names it."""
        if not path.exists() or self.params.get("overwrite"):
            self.saved.append(str(path))
            return False
        self.skipped.append(f"{path} exists, not saved (overwrite replaces it)")
        return True

    @abstractmethod
    def write(self, block: AnyBlock) -> None: ...

    def bind(self, graph: Any, node_id: str) -> None:
        """Runs (batch and live) call this before running, with the graph the
        sink is in and its id: for writers that need the input's identity (BIDS
        derivatives) or what the strips before them learned (a .set's ICA)."""

    def finish(self) -> None:
        """Batch runs call this once every node has run (after ``close``): for
        writers that record the whole run (e.g. its session file)."""

    def write_events(self, events: Sequence[Event]) -> None:
        """Batch runs call this before ``close`` with the events on the Events
        rail where the sink is: the input's own and those the strips before it
        emitted (a review's marks, a detector's), on its input's clock. File
        writers save them; other sinks ignore them."""

    def close(self) -> None:
        """Flush and release resources."""


class ActionSink(Sink):
    """A trusted host sink that acts on events (presses keys, drives a
    device; rule 9: only host sinks act). It acts only while armed, and only
    by hand: ``arm`` is called for one live run (the GUI's switch, ``meegxer
    arm``), never from a pipeline or a session, and never in a batch run.
    The live scheduler hands it each new event it sees (``act``), as soon as
    the event is on the Events rail; ``close`` (the run's end) disarms it."""

    def __init__(self, params: Mapping[str, object] | None = None) -> None:
        super().__init__(params)
        self.armed = False

    def write(self, block: AnyBlock) -> None:
        """The signal it reads only places it in the chain."""

    def arm(self, on: bool) -> None:
        """Start (or stop) acting. Raise when it cannot act here."""
        self.armed = bool(on)

    def arm_summary(self) -> str:
        """What it will do once armed, said before arming (e.g. the keys it
        presses)."""
        return ""

    def arm_warning(self) -> str | None:
        """A risk the user must confirm before arming (``arm`` with
        ``confirm``), or None (red team L3: a keyboard map that can type
        text)."""
        return None

    @abstractmethod
    def act(self, events: Sequence[Event]) -> None:
        """New events it sees (live, armed or not: it decides)."""

    def action_status(self) -> dict[str, Any]:
        """What the status shows for it (``armed`` and its counts)."""
        return {"armed": self.armed}

    def close(self) -> None:
        self.arm(False)
