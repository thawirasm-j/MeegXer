"""Lab Streaming Layer source and sink (online only).

LSL streams usually carry microvolts; the core works in volts, so both nodes scale
by ``unit``. A stream may carry a ``SAMPLE_INDEX`` channel (the sink can add one):
the source then uses it as the sample index and counts gaps and duplicates, which
is how acceptance test 2 verifies that no sample is dropped or repeated.

Markers: the source can also pull an LSL marker stream (``marker_stream``). Each
marker is placed once, at the inlet, on the signal's sample index from its LSL
timestamp (rule 8): both inlets are on the local clock (clock sync, dejitter), and the
signal's recent chunks anchor timestamps to indices. The markers start the Events
rail (docs/RAILS.md).
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Mapping
from typing import ClassVar

import numpy as np
import numpy.typing as npt
import pylsl

from meegxer.core.block import Block, Event, FeatureBlock, SignalInfo
from meegxer.core.manifest import SPEC_VERSION, Manifest
from meegxer.core.node import AnyBlock, Sink, Source
from meegxer.core.ports import PortTypeError
from meegxer.core.references import credits
from meegxer.core.sinks import feature_columns

INDEX_CHANNEL = "SAMPLE_INDEX"
# a stream that sends nothing this long is said to have stopped (beta B2)
STALL_AFTER = 2.0  # s
# samples lost: the stream sent nothing for longer than the samples that then
# arrive cover, by more than 1 s or 500 periods (the break the XDF input marks);
# the first sample after it gets a BAD_gap mark (beta B3). Told from the wall
# clock, as the inlet's dejittered timestamps spread a break over later chunks
GAP = "BAD_gap"
GAP_SECONDS = 1.0
GAP_PERIODS = 500
_UNIT_SCALE = {"uV": 1e-6, "mV": 1e-3, "V": 1.0}


def _manifest(
    name: str, role: str, params: list[dict[str, object]], description: str = ""
) -> Manifest:
    ports = [{"name": "out" if role == "source" else "in", "type": "signal"}]
    return Manifest.from_dict(
        {
            "spec_version": SPEC_VERSION,
            "name": name,
            "version": "0.1.0",
            "type": "stream",
            "role": role,
            "availability": "online",
            "inputs": [] if role == "source" else ports,
            "outputs": ports if role == "source" else [],
            "params": params,
            **({"description": description} if description else {}),
            **credits(name),
        }
    )


_UNIT_PARAM = {
    "name": "unit",
    "type": "enum",
    "default": "uV",
    "choices": list(_UNIT_SCALE),
    "advanced": True,
    "description": "Unit of the values on the LSL stream",
}


class MarkerClock:
    """Places LSL timestamps on the signal's sample index.

    Each signal chunk anchors (sample index of its first sample, its dejittered
    timestamp). A timestamp is placed from the latest anchor at or before it (the
    oldest one if it is older than all of them), at the signal's nominal rate.
    """

    def __init__(self, sfreq: float, keep: int = 256) -> None:
        self.sfreq = sfreq
        self._anchors: deque[tuple[int, float]] = deque(maxlen=keep)

    def anchor(self, index: int, stamp: float) -> None:
        self._anchors.append((index, stamp))

    @property
    def ready(self) -> bool:
        return bool(self._anchors)

    def place(self, stamp: float) -> int:
        index, at = self._anchors[0]
        for i, t in reversed(self._anchors):
            if t <= stamp:
                index, at = i, t
                break
        return index + round((stamp - at) * self.sfreq)


def channel_labels(info: pylsl.StreamInfo) -> list[str]:
    labels: list[str] = []
    channel = info.desc().child("channels").child("channel")
    while not channel.empty():
        labels.append(channel.child_value("label"))
        channel = channel.next_sibling()
    if len(labels) != info.channel_count() or not all(labels):
        labels = [f"Ch{i + 1}" for i in range(info.channel_count())]
    return labels


def find_streams(wait: float = 1.0) -> list[dict[str, object]]:
    """The LSL streams this machine can see (``pylsl.resolve_streams``), for
    the LSL input's Detect button: each stream's ``name``, ``type``,
    ``channels``, ``rate`` (0 for an irregular one) and ``host``, and its
    ``kind``: ``signal`` (a regular rate, which the input reads) or
    ``markers`` (an irregular one, which its marker stream reads). The same
    stream seen twice (one source ID) is listed once; sorted by name."""
    seen: dict[tuple[str, str, str], dict[str, object]] = {}
    for info in pylsl.resolve_streams(wait_time=max(0.1, float(wait))):
        rate = float(info.nominal_srate())
        key = (info.name(), info.source_id(), info.hostname())
        seen[key] = {
            "name": info.name(), "type": info.type(),
            "channels": int(info.channel_count()), "rate": rate,
            "host": info.hostname(), "kind": "signal" if rate > 0 else "markers",
        }  # fmt: skip
    return sorted(seen.values(), key=lambda s: (str(s["name"]).lower(),
                                                str(s["host"])))  # fmt: skip


class LslSource(Source):
    """Pulls an LSL stream, resolved by name (and optionally type)."""

    manifest: ClassVar[Manifest] = _manifest(
        "meegxer.core.lsl_in",
        "source",
        [
            {"name": "stream_name", "type": "string", "default": "", "primary": True},
            {"name": "stream_type", "type": "string", "default": "", "advanced": True},
            {"name": "timeout", "type": "float", "default": 10.0, "min": 0.1,
             "unit": "s", "advanced": True, "description": "How long to search"},
            _UNIT_PARAM,
            {"name": "marker_stream", "type": "string", "default": "",
             "description": "LSL marker stream to read with this signal (its "
                            "markers start the Events rail)"},
            {"name": "marker_type", "type": "string", "default": "",
             "advanced": True, "description": "Type of the marker stream"},
            {"name": "marker_wait", "type": "float", "default": 0.5, "min": 0.0,
             "max": 30.0, "unit": "s", "advanced": True,
             "description": "How long a labelled calibration waits after its "
                            "last sample for markers still on their way"},
        ],
    )  # fmt: skip
    live: ClassVar[bool] = True

    def __init__(self, params: Mapping[str, object] | None = None) -> None:
        super().__init__(params)
        self._inlet: pylsl.StreamInlet | None = None
        self._info: SignalInfo | None = None
        self._index_col: int | None = None
        self._keep: list[int] = []
        self._next = 0
        self._last_index: int | None = None
        self.first_index: int | None = None  # first counter value seen
        self.gaps = 0  # samples missing according to the index channel
        self.duplicates = 0
        self._markers: pylsl.StreamInlet | None = None
        self._clock: MarkerClock | None = None
        self._waiting: list[tuple[str, float]] = []  # markers before any signal
        self._events: list[Event] = []
        self.markers = 0  # markers placed on the signal
        self.markers_dropped = 0  # before the first sample, or without a label
        self.notes: list[str] = []  # for the run's log (a stall, lost samples)
        self.stalled = False  # no samples for STALL_AFTER: the stream stopped
        self._heard = 0.0  # time.monotonic() of the last chunk (or the open)

    @property
    def event_wait(self) -> float:
        wait = float(self.params["marker_wait"])
        return wait if self.params["marker_stream"] else 0.0

    def open(self) -> None:
        if self._inlet is not None:
            return
        name = str(self.params["stream_name"])
        if not name:
            raise ValueError("lsl_in: 'stream_name' is required")
        found = pylsl.resolve_byprop(
            "name", name, timeout=float(self.params["timeout"])
        )
        kind = str(self.params["stream_type"])
        found = [s for s in found if not kind or s.type() == kind]
        if not found:
            raise TimeoutError(f"no LSL stream named {name!r} found")
        if len(found) == 1:  # the search stops at the first: any other?
            more = pylsl.resolve_byprop("name", name, minimum=2, timeout=0.5)
            found = [s for s in more if not kind or s.type() == kind] or found
        if len(found) > 1:  # beta B4: which one is read was not said
            hosts = ", ".join(f"{s.hostname()} ({s.source_id() or 'no source ID'})"
                              for s in found)  # fmt: skip
            self.notes.append(
                f"{len(found)} LSL streams are named {name!r} ({hosts}): reading "
                f"the one from {found[0].hostname()}. Stop the others, or tell "
                "them apart by their stream type"
            )
        inlet = pylsl.StreamInlet(
            found[0],
            max_buflen=30,
            processing_flags=pylsl.proc_clocksync | pylsl.proc_dejitter,
        )
        full = inlet.info(timeout=float(self.params["timeout"]))
        labels = channel_labels(full)
        if INDEX_CHANNEL in labels:
            self._index_col = labels.index(INDEX_CHANNEL)
        self._keep = [i for i, lab in enumerate(labels) if lab != INDEX_CHANNEL]
        sfreq = full.nominal_srate()
        if sfreq <= 0:
            raise ValueError(f"LSL stream {name!r} has no regular sampling rate")
        self._info = SignalInfo(
            tuple(labels[i] for i in self._keep), sfreq, full.source_id() or name
        )
        inlet.open_stream(timeout=float(self.params["timeout"]))
        self._inlet = inlet
        self._heard = time.monotonic()
        self._clock = MarkerClock(sfreq)
        if self.params["marker_stream"]:
            self._markers = self._open_markers()

    def _open_markers(self) -> pylsl.StreamInlet:
        name = str(self.params["marker_stream"])
        timeout = float(self.params["timeout"])
        kind = str(self.params["marker_type"])
        found = [s for s in pylsl.resolve_byprop("name", name, timeout=timeout)
                 if not kind or s.type() == kind]  # fmt: skip
        if not found:
            raise TimeoutError(f"no LSL marker stream named {name!r} found")
        inlet = pylsl.StreamInlet(
            found[0],
            max_buflen=30,
            processing_flags=pylsl.proc_clocksync | pylsl.proc_dejitter,
        )
        inlet.open_stream(timeout=timeout)
        return inlet

    @property
    def info(self) -> SignalInfo:
        self.open()
        assert self._info is not None
        return self._info

    def read(self, max_samples: int) -> Block | None:
        self.open()
        assert self._inlet is not None and self._info is not None
        samples, stamps = self._inlet.pull_chunk(timeout=0.0, max_samples=max_samples)
        if not stamps:
            silent = time.monotonic() - self._heard
            if not self.stalled and silent >= STALL_AFTER:
                self.stalled = True
                self.notes.append(
                    f"no samples from LSL stream {self.params['stream_name']!r} "
                    f"for {silent:.0f} s: is its amplifier or app still sending? "
                    "Waiting for it; samples lost meanwhile are marked "
                    f"{GAP} when it comes back"
                )
            empty = np.empty((self._info.n_channels, 0))
            return Block(empty, self._info, self._next, pylsl.local_clock())
        now = time.monotonic()
        self._mark_gap(now - self._heard, len(stamps))
        self._heard = now
        self.stalled = False
        chunk = np.asarray(samples, dtype=np.float64)
        scale = _UNIT_SCALE[str(self.params["unit"])]
        if self._index_col is not None:
            self._check_index(chunk[:, self._index_col])
        data = chunk[:, self._keep].T * scale
        block = Block(data, self._info, self._next, float(stamps[0]))
        if self._clock is not None:
            self._clock.anchor(self._next, float(stamps[0]))
        self._next += data.shape[1]
        self._pull_markers()
        return block

    def _mark_gap(self, silent: float, arrived: int) -> None:
        """A ``BAD_gap`` mark on the first sample after a break: the stream
        stopped, or the network lost samples (``silent`` seconds without a
        chunk, then ``arrived`` samples; samples the inlet held while this
        computer was busy arrive together and cover the wait). The samples on
        either side are joined (none are made up), as the XDF input joins
        them, so an epoch across the break is left out by its mark."""
        if not self._next or self._info is None:  # nothing before it yet
            return
        period = 1 / self._info.sfreq
        lost = silent - arrived * period
        if lost <= max(GAP_SECONDS, GAP_PERIODS * period):
            return
        self._events.append(Event(self._next, GAP, 1))
        self.notes.append(
            f"about {lost:.1f} s of samples lost from LSL stream "
            f"{self.params['stream_name']!r} before sample {self._next} "
            f"(marked {GAP})"
        )

    def _pull_markers(self) -> None:
        if self._markers is None or self._clock is None:
            return
        samples, stamps = self._markers.pull_chunk(timeout=0.0)
        self._waiting.extend(
            (str(sample[0]).strip() if sample else "", float(stamp))
            for sample, stamp in zip(samples, stamps, strict=True)
        )
        if not self._clock.ready:
            return
        for label, stamp in self._waiting:
            index = self._clock.place(stamp)
            if index < 0 or not label:
                self.markers_dropped += 1
                continue
            self._events.append(Event(index, label))
            self.markers += 1
        self._waiting.clear()

    def new_events(self) -> tuple[Event, ...]:
        events, self._events = tuple(self._events), []
        return events

    def _check_index(self, index: npt.NDArray[np.float64]) -> None:
        """Count missing and repeated samples from consecutive index steps."""
        idx = index.astype(np.int64)
        if self.first_index is None:
            self.first_index = int(idx[0])
        previous = (
            idx[:1] - 1 if self._last_index is None else np.array([self._last_index])
        )
        steps = np.diff(np.concatenate([previous, idx]))
        self.gaps += int(np.sum(steps[steps > 1] - 1))
        self.duplicates += int(np.sum(1 - steps[steps < 1]))
        self._last_index = int(idx[-1])

    def close(self) -> None:
        if self._inlet is not None:
            self._inlet.close_stream()
            self._inlet = None
        if self._markers is not None:
            self._markers.close_stream()
            self._markers = None


class LslSink(Sink):
    """Publishes Signal blocks as an LSL outlet, with the original timestamps."""

    manifest: ClassVar[Manifest] = _manifest(
        "meegxer.core.lsl_out",
        "sink",
        [
            {"name": "stream_name", "type": "string", "default": "MeegXer",
             "primary": True},
            {"name": "stream_type", "type": "string", "default": "EEG",
             "advanced": True},
            {"name": "include_index", "type": "bool", "default": False,
             "advanced": True,
             "description": f"Append a {INDEX_CHANNEL} channel (sample counter)"},
            _UNIT_PARAM,
        ],
        description="The signal as an LSL stream, with the original "
        "timestamps (live).",
    )  # fmt: skip

    def __init__(self, params: Mapping[str, object] | None = None) -> None:
        super().__init__(params)
        self._outlet: pylsl.StreamOutlet | None = None
        self._labels: tuple[str, ...] = ()

    def _open(self, info: SignalInfo) -> pylsl.StreamOutlet:
        with_index = bool(self.params["include_index"])
        labels = [*info.ch_labels, *([INDEX_CHANNEL] if with_index else [])]
        stream = pylsl.StreamInfo(
            str(self.params["stream_name"]),
            str(self.params["stream_type"]),
            len(labels),
            info.sfreq,
            "double64" if with_index else "float32",
            f"meegxer-{self.params['stream_name']}",
        )
        channels = stream.desc().append_child("channels")
        for label in labels:
            ch = channels.append_child("channel")
            ch.append_child_value("label", label)
            unit = "" if label == INDEX_CHANNEL else str(self.params["unit"])
            ch.append_child_value("unit", unit)
        self._labels = info.ch_labels
        return pylsl.StreamOutlet(stream, chunk_size=0, max_buffered=60)

    def write(self, block: AnyBlock) -> None:
        if not isinstance(block, Block):
            raise PortTypeError("lsl_out accepts Signal blocks only")
        if block.n_samples == 0:
            return
        if self._outlet is not None and block.info.ch_labels != self._labels:
            self._outlet = None  # ends the stream; consumers re-resolve it
            self.notes.append(
                f"channel layout changed at sample {block.sample_index}: "
                f"outlet reopened with {len(block.info.ch_labels)} channels"
            )
        if self._outlet is None:
            self._outlet = self._open(block.info)
        data = block.data / _UNIT_SCALE[str(self.params["unit"])]
        if self.params["include_index"]:
            data = np.vstack([data, block.sample_indices()[None, :]])
        last = block.timestamp + (block.n_samples - 1) / block.info.sfreq
        self._outlet.push_chunk(np.ascontiguousarray(data.T), timestamp=last)

    def close(self) -> None:
        self._outlet = None


class LslFeatureSink(Sink):
    """Publishes feature windows as an irregular-rate LSL outlet: one sample per
    window, one channel per feature value (labelled like the feature TSV columns,
    e.g. ``Fz|alpha``), stamped with the window's start time."""

    manifest: ClassVar[Manifest] = Manifest.from_dict(
        {
            "spec_version": SPEC_VERSION,
            "name": "meegxer.core.lsl_features_out",
            "version": "0.1.0",
            "type": "stream",
            "role": "sink",
            "description": "Feature windows as an LSL stream (one sample per window).",
            "inputs": [{"name": "in", "type": "features"}],
            "outputs": [],
            "params": [
                {"name": "stream_name", "type": "string",
                 "default": "MeegXer features", "primary": True},
                {"name": "stream_type", "type": "string", "default": "Features",
                 "advanced": True},
            ],
            "availability": "both",
            **credits("meegxer.core.lsl_features_out"),
        }
    )  # fmt: skip

    def __init__(self, params: Mapping[str, object] | None = None) -> None:
        super().__init__(params)
        self._outlet: pylsl.StreamOutlet | None = None
        self._columns: list[str] = []

    def _open(self, columns: list[str]) -> pylsl.StreamOutlet:
        stream = pylsl.StreamInfo(
            str(self.params["stream_name"]),
            str(self.params["stream_type"]),
            len(columns),
            pylsl.IRREGULAR_RATE,
            "float32",
            f"meegxer-{self.params['stream_name']}",
        )
        channels = stream.desc().append_child("channels")
        for label in columns:
            channels.append_child("channel").append_child_value("label", label)
        self._columns = columns
        return pylsl.StreamOutlet(stream, chunk_size=0, max_buffered=60)

    def write(self, block: AnyBlock) -> None:
        if not isinstance(block, FeatureBlock):
            raise PortTypeError("lsl_features_out accepts Features blocks only")
        columns = feature_columns(block)
        if self._outlet is not None and columns != self._columns:
            self._outlet = None  # ends the stream; consumers re-resolve it
            self.notes.append(
                f"feature layout changed at sample {block.window[0]}: "
                f"outlet reopened with {len(columns)} values"
            )
        if self._outlet is None:
            self._outlet = self._open(columns)
        sample = [float(v) for v in block.data.ravel()]
        self._outlet.push_sample(sample, timestamp=block.timestamp)

    def close(self) -> None:
        self._outlet = None
