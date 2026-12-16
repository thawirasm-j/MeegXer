"""A configured processor in a pipeline, with calibration status (rule 7).

Staleness is derived, not tracked by hand. Each stage has a fingerprint over its
node identity, its parameters and the fingerprint of its input; a fitted model
records the fingerprint it was fitted under. If anything upstream changes (a
parameter, a refit, the input stream) the fingerprints differ and the stage reports
``NEEDS_REFIT``, so a stale model can never be used silently.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

import numpy as np

from meegxer.core.block import (
    CHANNEL_TYPES,
    DEFAULT_PROCESSED_TYPES,
    Block,
    Event,
    SignalInfo,
    Windows,
    concat_blocks,
    feature_names,
)
from meegxer.core.manifest import ParamValue
from meegxer.core.node import (
    Mode,
    Processor,
    RailInput,
    TransformResult,
    output_blocks,
)
from meegxer.core.ports import PortType, check_block
from meegxer.core.serialization import (
    State,
    canonical_json,
    check_state,
    fingerprint,
    hash_state,
)


class StageStatus(StrEnum):
    UNCALIBRATED = "uncalibrated"
    CALIBRATING = "calibrating"
    READY = "ready"
    NEEDS_REFIT = "needs-refit"


class StaleModelError(RuntimeError):
    """Transform was attempted without a current model for this input."""


def labelled_input(input_fp: str, events: Sequence[Event]) -> str:
    """The input fingerprint of a node that fits on labelled trials
    (``fit_events``): its input plus the events, so changed events need a refit."""
    marks = [[e.sample_index, e.label, e.duration] for e in events]
    return fingerprint("labelled", input_fp, canonical_json(marks))


def signal_fingerprint(info: SignalInfo) -> str:
    """Fingerprint of a source stream: what a pipeline's first stage depends on."""
    return fingerprint(
        "signal",
        info.stream_id,
        repr(float(info.sfreq)),
        ",".join(info.ch_labels),
        ",".join(info.bads),
        ",".join(info.ch_types),  # which channels a stage processes
        repr(info.positions),  # e.g. ICLabel uses them
    )


@dataclass(frozen=True, slots=True)
class FittedModel:
    data: State
    fingerprint: str
    content_hash: str
    input_info: SignalInfo


class Stage:
    """One processor plus its parameters, model and streaming state."""

    def __init__(
        self,
        processor: Processor,
        params: Mapping[str, object] | None = None,
        *,
        pass_uncalibrated: bool = False,
        channel_types: Sequence[str] | None = None,
    ) -> None:
        self.processor = processor
        self.manifest = processor.manifest
        self.params: dict[str, ParamValue] = self.manifest.resolve_params(params)
        if channel_types is None:  # the node's own default (spec 0.2.15), else EEG
            channel_types = self.default_channel_types
        unknown = sorted(set(channel_types) - set(CHANNEL_TYPES))
        if unknown or not channel_types:
            raise ValueError(f"channel_types must name some of {CHANNEL_TYPES}")
        # which channels this stage processes; the others pass through untouched
        self.channel_types = tuple(dict.fromkeys(channel_types))
        self._rest: list[Block] = []  # untouched channels not yet output (delays)
        self._full_info: SignalInfo | None = None
        self._last_info: SignalInfo | None = None  # what the processor last saw
        self.model: FittedModel | None = None
        self.state: State | None = None
        self._calibrating = False
        self.pass_uncalibrated = False
        self.set_pass_uncalibrated(pass_uncalibrated)

    @property
    def default_channel_types(self) -> tuple[str, ...]:
        """The types processed when the pipeline names none."""
        return tuple(self.manifest.channel_types) or DEFAULT_PROCESSED_TYPES

    def for_mode(self, mode: Mode) -> Stage:
        """This stage, or a stage running the processor's variant for ``mode``
        (parameters the variant does not know, such as ``phase``, are dropped)."""
        variant = self.processor.for_mode(self.params, mode)
        if variant is self.processor:
            return self
        if self.manifest.requires_fit or variant.manifest.requires_fit:
            raise ValueError(
                f"{self.manifest.name}: adaptable nodes cannot need fitting"
            )
        known = {p.name for p in variant.manifest.params}
        return Stage(
            variant,
            {k: v for k, v in self.params.items() if k in known},
            channel_types=self.channel_types,
        )

    def set_pass_uncalibrated(self, enabled: bool) -> None:
        """Opt in to passing data through unprocessed while there is no valid
        model (uncalibrated, calibrating or needs-refit). The default blocks."""
        if enabled and not self.manifest.requires_fit:
            raise ValueError(
                f"{self.manifest.name} does not need calibration, so it has no "
                "uncalibrated state to pass through"
            )
        self.pass_uncalibrated = bool(enabled)

    def clear_model(self) -> None:
        """Explicitly drop the fitted model (models are otherwise kept)."""
        self.model = None
        self.state = None
        self._calibrating = False

    def set_params(self, **updates: object) -> None:
        """Change parameters.

        Streaming state restarts on the next block unless every changed parameter
        is listed in the manifest's ``live_params``.
        """
        new = self.manifest.resolve_params({**self.params, **updates})
        changed = {name for name, value in new.items() if self.params[name] != value}
        self.params = new
        if not changed <= self.manifest.live_params:
            self.state = None

    def check_params(self, updates: Mapping[str, object]) -> None:
        """Raise ``ValueError`` when ``updates`` cannot run on the signal this
        stage last processed (a filter edge above its Nyquist frequency): the
        manifest alone cannot tell, as it does not know the signal. Tried on a
        short silent block of that signal, with fresh state; a stage that has
        processed nothing yet, or needs a model or rails, is not tried (its
        fit or first block checks it)."""
        info = self._last_info
        if (
            info is None
            or self.manifest.requires_fit
            or self.manifest.rail_inputs
            or self.takes_features
        ):
            return
        new = self.manifest.resolve_params({**self.params, **updates})
        trial = Block(np.zeros((info.n_channels, 32)), info, 0, 0.0)
        self.processor.transform(trial, {}, None, new)

    def fingerprint(self, input_fp: str) -> str:
        """What a model fitted for this stage depends on (and what its output
        does, ``output_fingerprint``): the node, its settings and input, and a
        plugin's code (``code_identity``: an edited script needs a refit and
        is not served from the cache).

        A fitted node's live parameters act in ``transform`` only (manifest
        ``live_params``), so they are left out: changing one needs no refit.
        Display-only parameters (``display_only``, D4) change only how
        something is shown, so they are left out on every node.
        """
        shown = {p.name for p in self.manifest.params if p.display_only}
        params = {k: v for k, v in self.params.items() if k not in shown}
        if self.manifest.requires_fit:
            params = {
                k: v for k, v in params.items() if k not in self.manifest.live_params
            }
        parts = [
            "stage",
            self.manifest.name,
            self.manifest.version,
            canonical_json(params),
            ",".join(self.channel_types),
            input_fp,
        ]
        code = self.code_identity()
        if code:  # a plugin's code: an edited script gives other outputs
            parts.append(code)
        return fingerprint(*parts)

    def code_identity(self) -> str:
        """A plugin's code as it is now: a custom script's SHA-256 (its file,
        or every file of its folder), a container plugin's image ID; empty for
        a built-in node, whose code goes with its version."""
        provenance = getattr(type(self.processor), "provenance", None)
        if not callable(provenance):
            return ""
        origin = provenance()
        return str(origin.get("sha256") or origin.get("image_id") or "")

    def output_fingerprint(self, input_fp: str) -> str:
        """What the next stage's input depends on (includes this stage's model)."""
        own = self.fingerprint(input_fp)
        if not self.manifest.requires_fit:
            return own
        model_hash = self.model.content_hash if self.model else "unfitted"
        live = {k: v for k, v in self.params.items() if k in self.manifest.live_params}
        return fingerprint("output", own, model_hash, canonical_json(live))

    def status(self, input_fp: str) -> StageStatus:
        if not self.manifest.requires_fit:
            return StageStatus.READY
        if self._calibrating:
            return StageStatus.CALIBRATING
        if self.model is None:
            return StageStatus.UNCALIBRATED
        if self.model.fingerprint != self.fingerprint(input_fp):
            return StageStatus.NEEDS_REFIT
        return StageStatus.READY

    @property
    def takes_features(self) -> bool:
        """The main input is Features (a classifier reading a feature strip,
        spec 0.2.23): fit and transform take ``Windows``."""
        return self.manifest.inputs[0].type is PortType.FEATURES

    def begin_calibration(self) -> None:
        """Mark the stage as collecting calibration data (online flow)."""
        if not self.manifest.requires_fit:
            raise RuntimeError(f"{self.manifest.name} does not require fitting")
        self._calibrating = True

    def fit(
        self,
        calibration: Block | Windows,
        input_fp: str,
        events: Sequence[Event] = (),
        rails: Mapping[str, RailInput] | None = None,
    ) -> FittedModel:
        """Fit on ``calibration`` for the input identified by ``input_fp``. A
        node with ``fit_events`` also gets the ``events`` inside the calibration
        stretch (the caller folds them into ``input_fp``: ``labelled_input``). A
        node with extra input ports gets ``rails`` over the stretch (``fit_rails``;
        the caller folds their producers into ``input_fp``: ``with_rails``)."""
        if not self.manifest.requires_fit:
            raise RuntimeError(f"{self.manifest.name} does not require fitting")
        inside = tuple(e for e in events
                       if calibration.sample_index <= e.sample_index
                       < calibration.stop_index)  # fmt: skip
        if self.manifest.fit_events and not inside:
            self._calibrating = False
            raise ValueError(
                f"{self.manifest.name} learns from labelled trials, but the "
                "calibration data has no events (offline: the recording's events "
                "or an events file; live: the LSL input's marker stream)"
            )
        if isinstance(calibration, Windows):
            return self._fit_windows(calibration, input_fp, inside)
        selected = self._selected(calibration)
        if selected is None:
            self._calibrating = False
            raise ValueError(
                f"{self.manifest.name}: no channels of types {self.channel_types} "
                "to fit on"
            )
        calibration = selected
        try:
            if self.manifest.rail_inputs:
                data = self.processor.fit_rails(
                    calibration, self.params, self._rails_in(rails)
                )
            elif self.manifest.fit_events:
                data = self.processor.fit_labelled(calibration, inside, self.params)
            else:
                data = self.processor.fit(calibration, self.params)
            check_state(data)
        finally:
            self._calibrating = False
        self.model = FittedModel(
            data=data,
            fingerprint=self.fingerprint(input_fp),
            content_hash=hash_state(data),
            input_info=calibration.info,
        )
        self.state = None
        return self.model

    def _fit_windows(
        self, calibration: Windows, input_fp: str, events: Sequence[Event]
    ) -> FittedModel:
        """Fit a node taking Features on the windows of the calibration
        stretch; the model records their feature names as its input's labels."""
        try:
            if not calibration.windows:
                raise ValueError(
                    f"{self.manifest.name}: no feature windows to fit on (the "
                    "strip it reads produced none in the calibration stretch)"
                )
            data = self.processor.fit_features(calibration, events, self.params)
            check_state(data)
            first = calibration.windows[0]
            info = SignalInfo(feature_names(first), calibration.sfreq, first.stream_id)
        finally:
            self._calibrating = False
        self.model = FittedModel(
            data=data,
            fingerprint=self.fingerprint(input_fp),
            content_hash=hash_state(data),
            input_info=info,
        )
        self.state = None
        return self.model

    def _transform_windows(self, windows: Windows, input_fp: str) -> TransformResult:
        model: State = {}
        if self.model is not None:
            fitted = self.model.input_info
            if windows.sfreq != fitted.sfreq or any(
                feature_names(w) != fitted.ch_labels for w in windows.windows
            ):
                raise StaleModelError(
                    f"{self.manifest.name}: the features or their rate differ "
                    "from the calibration's"
                )
            model = self.model.data
        result = self.processor.transform_features(
            windows, model, self.state, self.params
        )
        self._check_rails_out(result)
        for port in self.manifest.outputs[:1]:
            for out_block in output_blocks(result.block):
                check_block(port, out_block)
        check_state(result.state)
        self.state = result.state
        return result

    def _rails_in(
        self, rails: Mapping[str, RailInput] | None
    ) -> Mapping[str, RailInput]:
        """The rails a node with extra input ports reads, checked by port."""
        rails = rails or {}
        missing = [p.name for p in self.manifest.rail_inputs if p.name not in rails]
        if missing:
            raise ValueError(f"{self.manifest.name}: no data for rails {missing}")
        for port in self.manifest.rail_inputs:
            data = rails[port.name]
            if port.type is PortType.SIGNAL:
                check_block(port, data)  # type: ignore[arg-type]
            elif isinstance(data, Block):
                raise ValueError(f"{self.manifest.name}: rail {port.name!r} takes "
                                 f"{port.type.value}, not a Signal block")  # fmt: skip
        return rails

    def _check_rails_out(self, result: TransformResult) -> None:
        ports = {p.name: p for p in self.manifest.rail_outputs}
        unknown = sorted(set(result.rails) - set(ports))
        if unknown:
            raise ValueError(f"{self.manifest.name}: no output ports {unknown}")
        for name, data in result.rails.items():
            for item in output_blocks(data):
                check_block(ports[name], item)

    def transform(
        self,
        block: Block | Windows,
        input_fp: str,
        rails: Mapping[str, RailInput] | None = None,
    ) -> TransformResult:
        """Process one block (or, for a node taking Features, the windows of a
        stretch); refuses to run on a missing or stale model. A node with extra
        input ports gets ``rails`` over the block's samples."""
        status = self.status(input_fp)
        if status is not StageStatus.READY:
            raise StaleModelError(f"{self.manifest.name} is {status}, not ready")
        if isinstance(block, Windows):
            return self._transform_windows(block, input_fp)
        full = block
        if self.state is None:  # a new stream: forget what an earlier one left
            self._rest = []
        selected = self._selected(block)
        if selected is None:  # no channels of the processed types: pass through
            if self.manifest.kind == "analysis":
                return TransformResult((), self.state or {})  # nothing to analyse
            return TransformResult(full, self.state or {})
        block = selected
        self._last_info = block.info
        model: State = {}
        if self.model is not None:
            if block.info.ch_labels != self.model.input_info.ch_labels or (
                block.info.sfreq != self.model.input_info.sfreq
            ):
                raise StaleModelError(
                    f"{self.manifest.name}: block channels or rate differ from the "
                    "calibration data"
                )
            model = self.model.data
        if self.manifest.rail_inputs:
            result = self.processor.transform_rails(
                block, model, self.state, self.params, self._rails_in(rails)
            )
        else:
            result = self.processor.transform(block, model, self.state, self.params)
        self._check_rails_out(result)
        for port in self.manifest.outputs[:1]:
            for out_block in output_blocks(result.block):
                check_block(port, out_block)
        out = result.block
        if block.bypassed and isinstance(out, Block) and out.bypassed != block.bypassed:
            merged = tuple(dict.fromkeys((*block.bypassed, *out.bypassed)))
            result = result._replace(block=dataclasses.replace(out, bypassed=merged))
        check_state(result.state)
        self.state = result.state
        if block is not full and isinstance(result.block, Block):
            rest = [lb for lb in full.info.ch_labels if lb not in block.info.ch_labels]
            self._rest.append(full.pick(rest))
            self._full_info = full.info
            joined = self._join(block.info.ch_labels, result.block)
            result = result._replace(block=joined)
        return result

    def flush(self, input_fp: str) -> TransformResult | None:
        """End of stream: what a delaying processor still holds (its output for the
        last samples), merged with the channels it did not process; None when it
        holds nothing."""
        if self._last_info is None:
            return None
        model: State = self.model.data if self.model is not None else {}
        result = self.processor.flush(self._last_info, model, self.state, self.params)
        if result is None:
            return None
        self._check_rails_out(result)
        check_state(result.state)
        self.state = result.state
        if self._rest and self._full_info and isinstance(result.block, Block):
            labels = self._full_info.labels_of_types(self.channel_types)
            result = result._replace(block=self._join(labels, result.block))
        return result

    def restart(self, input_fp: str) -> TransformResult | None:
        """A cut in the stream (a Reject segments strip cut a span,
        docs/dev/REVIEW.md): hand over what a delaying processor still holds, then
        start the next piece from scratch, so nothing leaks across the cut."""
        tail = self.flush(input_fp)
        self.state = None
        self._rest = []
        return tail

    def _join(self, selected: tuple[str, ...], processed: Block) -> Block:
        """Merge processed channels with the untouched ones over the samples the
        processor returned (which may lag its input: a delaying node)."""
        rest = concat_blocks(self._rest)
        if processed.info.sfreq != rest.info.sfreq:
            raise ValueError(
                f"{self.manifest.name} changes the rate ({rest.info.sfreq:g} to "
                f"{processed.info.sfreq:g} Hz), so it must process every channel: "
                "the channels it leaves out would stay at the old rate"
            )
        lo, hi = processed.sample_index, processed.stop_index
        if not rest.sample_index <= lo <= hi <= rest.stop_index:
            raise ValueError(
                f"{self.manifest.name}: output [{lo}, {hi}) is outside the input seen "
                f"[{rest.sample_index}, {rest.stop_index})"
            )
        self._rest = [rest.slice(hi, rest.stop_index)]
        assert self._full_info is not None
        return _merge(self._full_info, selected, processed, rest.slice(lo, hi))

    def _selected(self, block: Block) -> Block | None:
        """The channels this stage processes: the block itself when that is all of
        it, None when there are none."""
        labels = block.info.labels_of_types(self.channel_types)
        if labels == block.info.ch_labels:
            return block
        return block.pick(labels) if labels else None


def _merge(
    full: SignalInfo, selected: tuple[str, ...], processed: Block, others: Block
) -> Block:
    """Put a stage's output back among the channels it did not process (``others``,
    covering the same samples). Same channels out as in: each goes back to its
    place. Otherwise (a node that adds or drops channels) the output comes first,
    then the untouched channels."""
    picked = processed.info.ch_labels
    if picked == selected:
        index = {label: i for i, label in enumerate(full.ch_labels)}
        data = np.empty((full.n_channels, processed.n_samples))
        data[[index[label] for label in picked]] = processed.data
        data[[index[label] for label in others.info.ch_labels]] = others.data
        bads = tuple(
            label
            for label in full.ch_labels
            if label in (processed.info.bads if label in picked else others.info.bads)
        )
        # each channel's unit: the processed ones' may have changed (a square)
        unit = {c: full.unit(i) for i, c in enumerate(full.ch_labels)}
        unit.update((c, processed.info.unit(i)) for i, c in enumerate(picked))
        # the filters are what the processed (EEG) channels went through
        info = dataclasses.replace(
            full, bads=bads, filters=processed.info.filters,
            ch_units=tuple(unit[c] for c in full.ch_labels),
        )  # fmt: skip
        return Block(
            data, info, processed.sample_index, processed.timestamp, processed.bypassed
        )
    a, b = processed.info, others.info
    info = SignalInfo(
        a.ch_labels + b.ch_labels,
        a.sfreq,
        a.stream_id,
        a.bads + b.bads,
        (a.ch_types or ("",) * a.n_channels) + (b.ch_types or ("",) * b.n_channels)
        if a.ch_types or b.ch_types
        else (),
        (a.positions or (None,) * a.n_channels)
        + (b.positions or (None,) * b.n_channels)
        if a.positions or b.positions
        else (),
        filters=a.filters,  # what the processed (EEG) channels went through
        ch_units=tuple(a.unit(i) for i in range(a.n_channels))
        + tuple(b.unit(i) for i in range(b.n_channels)),
    )
    return Block(
        np.vstack([processed.data, others.data]),
        info,
        processed.sample_index,
        processed.timestamp,
        processed.bypassed,
    )


def chain_input_fingerprints(stages: Sequence[Stage], source_fp: str) -> list[str]:
    """Input fingerprint of each stage in a linear chain fed by ``source_fp``."""
    fps: list[str] = []
    current = source_fp
    for stage in stages:
        fps.append(current)
        current = stage.output_fingerprint(current)
    return fps
