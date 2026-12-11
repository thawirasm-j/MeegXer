"""Basic operations (CLAUDE.md, decided 2026-12-09): strips for exploring EEG
in the GUI without code, each a textbook operation computed with NumPy/SciPy
and compared with them in the validation report.

Channel maths reads its expressions with Python's own parser (``ast``) and
walks the tree itself: only channel names, numbers, ``+ - * /`` and a few
functions are allowed, and nothing is ever compiled or evaluated as Python.
"""

from __future__ import annotations

import ast
import dataclasses
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import ClassVar, cast

import numpy as np
import scipy.signal as sps

from meegxer.core.block import (
    CHANNEL_TYPES,
    VOLTS,
    Block,
    Event,
    SignalInfo,
    match_channels,
)
from meegxer.core.manifest import Manifest
from meegxer.core.mne_export import ExportCode
from meegxer.core.node import Params, Processor, TransformResult
from meegxer.core.serialization import State
from meegxer.nodes._manifest import stream_manifest

MAX_EXPRESSIONS_LENGTH = 4000  # characters: a long list stays readable, no more
FUNCTIONS = ("mean", "sum", "abs")
KINDS = ("same", "eeg", "eog", "emg", "ecg", "misc")


@dataclass(frozen=True)
class Derived:
    """One expression: the channel it makes and what it reads."""

    name: str
    tree: ast.expr
    text: str

    def channels(self) -> list[str]:
        """The channels the expression reads, each once, in order."""
        seen: list[str] = []
        for label in _channel_names(self.tree):
            if label not in seen:
                seen.append(label)
        return seen


def _channel_names(node: ast.AST) -> Iterator[str]:
    if isinstance(node, ast.Name):
        yield node.id
    elif isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value
    elif isinstance(node, ast.Call):
        for arg in node.args:
            yield from _channel_names(arg)
    else:
        for child in ast.iter_child_nodes(node):
            yield from _channel_names(child)


def _reads_a_channel(node: ast.AST) -> bool:
    return next(_channel_names(node), None) is not None


def _check(node: ast.AST, text: str) -> None:
    """Allow channel names, numbers, + - * /, unary minus and the functions;
    a product or quotient keeps the unit (volts): one side is a number."""
    if isinstance(node, ast.Name):
        return
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(
            node.value, int | float | str
        ):
            raise ValueError(f"{text!r}: {node.value!r} is not a number or a "
                             f"channel name")  # fmt: skip
        if isinstance(node.value, str) and not node.value:
            raise ValueError(f"{text!r}: an empty channel name")
        return
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd | ast.USub):
        _check(node.operand, text)
        return
    if isinstance(node, ast.BinOp):
        _check(node.left, text)
        _check(node.right, text)
        if isinstance(node.op, ast.Add | ast.Sub):
            return
        if isinstance(node.op, ast.Mult):
            if _reads_a_channel(node.left) and _reads_a_channel(node.right):
                raise ValueError(f"{text!r}: multiply a channel by a number, not "
                                 f"by another channel")  # fmt: skip
            return
        if isinstance(node.op, ast.Div):
            if _reads_a_channel(node.right):
                raise ValueError(f"{text!r}: divide by a number, not by a channel")
            return
        raise ValueError(f"{text!r}: only + - * / are allowed")
    if isinstance(node, ast.Call):
        name = node.func.id if isinstance(node.func, ast.Name) else ""
        if name not in FUNCTIONS or node.keywords:
            raise ValueError(f"{text!r}: the functions are {', '.join(FUNCTIONS)}")
        if not node.args or (name == "abs" and len(node.args) != 1):
            raise ValueError(
                f"{text!r}: {name} needs "
                + ("one value" if name == "abs" else "values")
            )
        for arg in node.args:
            if isinstance(arg, ast.Starred):
                raise ValueError(f"{text!r}: no * in a function's values")
            _check(arg, text)
        return
    raise ValueError(f"{text!r}: {type(node).__name__} is not allowed (channel "
                     f"names, numbers, + - * /, {', '.join(FUNCTIONS)})")  # fmt: skip


def parse_expressions(text: object) -> list[Derived]:
    """``"HEOG = F7 - F8; ROI = mean(P3, Pz, P4)"``: one expression per ``;``
    or line, each ``NAME = EXPRESSION``. A channel whose name is not a Python
    word is written in quotes (``'C3-A2'``), as may be the new name."""
    source = str(text)
    if len(source) > MAX_EXPRESSIONS_LENGTH:
        raise ValueError(f"the expressions are longer than "
                         f"{MAX_EXPRESSIONS_LENGTH} characters")  # fmt: skip
    out: list[Derived] = []
    for raw in source.replace("\n", ";").split(";"):
        line = raw.strip()
        if not line:
            continue
        name, eq, expression = line.partition("=")
        name = name.strip().strip("'\"").strip()
        if not eq or not name or not expression.strip():
            raise ValueError(f"{line!r}: write NAME = EXPRESSION")
        try:
            tree = ast.parse(expression.strip(), mode="eval").body
        except SyntaxError as exc:
            raise ValueError(f"{line!r}: {exc.msg}") from None
        _check(tree, line)
        if not _reads_a_channel(tree):
            raise ValueError(f"{line!r}: the expression reads no channel")
        if any(d.name == name for d in out):
            raise ValueError(f"{name!r} is made twice")
        out.append(Derived(name, tree, line))
    if not out:
        raise ValueError("no expression: write e.g. HEOG = F7 - F8")
    return out


def _evaluate(node: ast.AST, read: Callable[[str], np.ndarray]) -> np.ndarray:
    """The expression's value (checked by ``_check`` before)."""
    if isinstance(node, ast.Name):
        return read(node.id)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, str):
            return read(node.value)
        return np.asarray(node.value, dtype=float)
    if isinstance(node, ast.UnaryOp):
        value = _evaluate(node.operand, read)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp):
        a, b = _evaluate(node.left, read), _evaluate(node.right, read)
        if isinstance(node.op, ast.Add):
            return np.asarray(np.add(a, b))
        if isinstance(node.op, ast.Sub):
            return np.asarray(np.subtract(a, b))
        if isinstance(node.op, ast.Mult):
            return np.asarray(np.multiply(a, b))
        return np.asarray(np.divide(a, b))
    assert isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    values = [_evaluate(arg, read) for arg in node.args]
    if node.func.id == "abs":
        return np.abs(values[0])
    stacked = np.stack(np.broadcast_arrays(*values))
    return stacked.mean(axis=0) if node.func.id == "mean" else stacked.sum(axis=0)


def _code(node: ast.AST) -> str:
    """The expression as NumPy code on ``x`` (the data) and ``ch`` (a
    channel's index), for the standalone export."""
    if isinstance(node, ast.Name):
        return f"x[ch({node.id!r})]"
    if isinstance(node, ast.Constant):
        return (f"x[ch({node.value!r})]" if isinstance(node.value, str)
                else repr(float(cast(float, node.value))))  # fmt: skip
    if isinstance(node, ast.UnaryOp):
        return f"({'-' if isinstance(node.op, ast.USub) else '+'}{_code(node.operand)})"
    if isinstance(node, ast.BinOp):
        op = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/"}[type(node.op)]
        return f"({_code(node.left)} {op} {_code(node.right)})"
    assert isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    args = ", ".join(_code(arg) for arg in node.args)
    if node.func.id == "abs":
        return f"np.abs({args})"
    return f"np.{node.func.id}(np.broadcast_arrays({args}), axis=0)"


DERIVE_CHANNELS = '''def derive_channels(raw, derived, reads, kind, keep):
    """Channel maths: each made channel's data (``derived``, computed from the
    recording before any is changed) and the channels it reads. A name the
    recording has replaces that channel; the others are added after the
    recording's channels, of ``kind`` ("same": the type of the channels they
    read when they share one, else misc). A made channel reading a bad one is
    bad. With ``keep`` False, only the made channels stay."""
    types = dict(zip(raw.ch_names, raw.get_channel_types()))
    bad = [n for n in derived if set(reads[n]) & set(raw.info["bads"])]
    for name, value in derived.items():
        if name in raw.ch_names:
            raw.apply_function(lambda _x, v=value: v, picks=[name])
    new = [n for n in derived if n not in raw.ch_names]
    if new:
        kinds = [kind if kind != "same" else
                 ({types[c] for c in reads[n]}.pop()
                  if len({types[c] for c in reads[n]}) == 1 else "misc")
                 for n in new]
        info = mne.create_info(new, raw.info["sfreq"], kinds)
        added = mne.io.RawArray(np.array([derived[n] for n in new]), info,
                                first_samp=raw.first_samp, verbose="error")
        raw.add_channels([added], force_update_info=True)
    raw.info["bads"] = [c for c in raw.ch_names
                        if (c in raw.info["bads"] and c not in derived)
                        or c in bad]
    if not keep:
        raw.pick(list(derived))
'''


class ChannelMaths(Processor):
    """New channels from expressions on the others (a basic operation).

    ``expressions``: one per ``;`` (or line), ``NAME = EXPRESSION``, e.g.
    ``HEOG = F7 - F8; ROI = mean(P3, Pz, P4); Cz = Cz - (M1 + M2) / 2``. An
    expression adds and subtracts channels, multiplies or divides them by
    numbers, and takes ``mean``, ``sum`` or ``abs``; the result stays in volts.
    Every expression reads the input as it comes in (not another expression's
    result). A NAME the input has replaces that channel in place (its type and
    position kept); any other NAME is a new channel after the input's, of
    ``kind`` (``same``: the type of the channels it reads when they share one,
    else misc), with no position. A made channel is bad when a channel it
    reads is bad. With ``keep`` off, only the made channels go on. With no
    expression yet, the data passes through unchanged. Stateless,
    sample by sample. As ERPLAB's Channel Operations (Lopez-Calderon & Luck
    2014) and BrainVision Analyzer's Linear Derivation.
    """

    manifest: ClassVar[Manifest] = stream_manifest(
        "meegxer.nodes.channel_maths",
        "0.1.0",
        [
            {"name": "expressions", "type": "string", "default": "",
             "primary": True,
             "description": "NAME = EXPRESSION, separated by ; (channels, numbers, "
                            "+ - * /, mean, sum, abs; quotes around a name "
                            "with spaces or signs)"},
            {"name": "keep", "type": "bool", "default": True,
             "description": "Keep the input's channels (off: only the made ones)"},
            {"name": "kind", "type": "enum", "default": "same",
             "choices": list(KINDS),
             "description": "Type of a new channel (same: of the channels it "
                            "reads, when they share one)"},
        ],
        description="Basic operation: new channels from expressions on the "
                    "others (bipolar, ROI means), in volts.",
        live_params=["expressions", "keep", "kind"],
        channel_types=list(CHANNEL_TYPES),  # it reads any channel it is told to
    )  # fmt: skip

    @staticmethod
    def derived_info(info: SignalInfo, derived: list[Derived], params: Params
                     ) -> tuple[SignalInfo, list[int | None]]:  # fmt: skip
        """The output's description, and for each output channel the input
        channel it is (None: one of ``derived``, by name)."""
        reads = {d.name: d.channels() for d in derived}
        for d in derived:
            match_channels(info.ch_labels, reads[d.name])  # each must exist
        types = info.ch_types or ("eeg",) * info.n_channels
        type_of = dict(zip(info.ch_labels, types, strict=True))

        def new_kind(d: Derived) -> str:
            if params["kind"] != "same":
                return str(params["kind"])
            kinds = {type_of[c] or "eeg" for c in reads[d.name]}
            return kinds.pop() if len(kinds) == 1 else "misc"

        by_name = {d.name: d for d in derived}
        if params["keep"]:
            labels = [*info.ch_labels,
                      *[d.name for d in derived if d.name not in type_of]]  # fmt: skip
        else:
            labels = [d.name for d in derived]
        source = [None if c in by_name else info.ch_labels.index(c) for c in labels]
        bad_reads = {d.name for d in derived if set(reads[d.name]) & set(info.bads)}
        out_types: list[str] = []
        positions: list[tuple[float, float, float] | None] = []
        for c in labels:
            if c in type_of:  # an input channel, replaced or not
                out_types.append(type_of[c])
                i = info.ch_labels.index(c)
                positions.append(info.positions[i] if info.positions else None)
            else:
                out_types.append(new_kind(by_name[c]))
                positions.append(None)
        bads = [c for c in labels
                if (c in info.bads and c not in by_name) or c in bad_reads]  # fmt: skip
        keep_types = bool(info.ch_types) or any(t != "eeg" for t in out_types)
        unit_of = {c: info.unit(i) for i, c in enumerate(info.ch_labels)}
        units: list[str] = []
        for c in labels:
            if c in by_name:  # made: the unit of the channels it reads
                read = {unit_of[r] for r in reads[c]}
                if len(read) > 1:
                    raise ValueError(
                        f"channel maths: {c} reads channels in "
                        f"different units ({', '.join(sorted(read))})"
                    )
                units.append(read.pop() if read else VOLTS)
            else:
                units.append(unit_of[c])
        out = SignalInfo(
            tuple(labels), info.sfreq, info.stream_id, tuple(bads),
            tuple(out_types) if keep_types else (),
            tuple(positions) if any(p is not None for p in positions) else (),
            filters=info.filters, ch_units=tuple(units),
        )  # fmt: skip
        return out, source

    def export_code(self, params: Params) -> ExportCode:
        if not str(params["expressions"]).strip():
            return ExportCode(comment="channel maths: no expression yet (passes "
                                      "the data through)", lines=("pass",))  # fmt: skip
        derived = parse_expressions(params["expressions"])
        lines = ["x = raw.get_data()", "ch = raw.ch_names.index", "derived = {"]
        lines += [f"    {d.name!r}: np.broadcast_to({_code(d.tree)}, "
                  f"x.shape[1:]).copy()," for d in derived]  # fmt: skip
        lines += ["}", "reads = {" + ", ".join(f"{d.name!r}: {d.channels()!r}"
                                              for d in derived) + "}"]  # fmt: skip
        kind, keep = str(params["kind"]), bool(params["keep"])
        lines.append(f"derive_channels(raw, derived, reads, {kind!r}, {keep})")
        return ExportCode(
            comment="channel maths: " + "; ".join(d.text for d in derived),
            lines=tuple(lines),
            imports=("import mne", "import numpy as np"),
            definitions=(DERIVE_CHANNELS,),
        )

    def transform(
        self, block: Block, model: State, state: State | None, params: Params
    ) -> TransformResult:
        if not str(params["expressions"]).strip():
            return TransformResult(block, {})  # nothing written yet: passes through
        derived = parse_expressions(params["expressions"])
        info, source = self.derived_info(block.info, derived, params)
        index = {c: i for i, c in enumerate(block.info.ch_labels)}
        n = block.data.shape[1]
        made = {
            d.name: np.broadcast_to(
                _evaluate(d.tree, lambda c: block.data[index[c]]), (n,)
            )
            for d in derived
        }
        rows = [block.data[s] if s is not None else made[c]
                for c, s in zip(info.ch_labels, source, strict=True)]  # fmt: skip
        data = np.array(rows, dtype=float).reshape(len(rows), n)
        return TransformResult(Block(data, info, block.sample_index,
                                     block.timestamp), {})  # fmt: skip


OPERATIONS = ("abs", "square", "sqrt", "log10", "gain", "offset", "clip")
SAME_UNIT = frozenset({"abs", "gain", "offset", "clip"})
FLOOR = 1e-12  # sqrt and log10 lift values below their floor (decided 2026-12-10)


def _display_factor(unit: str) -> tuple[float, str]:
    """A unit's factor to the unit it is shown and typed in (µV for volts,
    µV/s and µV*s for V/s and V*s, as
    ``meegxer.gui.signal_view.display_unit``), and that unit's name."""
    if unit == "V":
        return 1e6, "µV"
    if unit == "V^2":
        return 1e12, "µV^2"
    if unit in ("V/s", "V*s"):
        return 1e6, "µ" + unit
    return 1.0, unit


def _wrapped(unit: str) -> str:
    """``unit`` inside a longer unit: in brackets unless a single word."""
    return unit if unit.isalnum() else f"({unit})"


def maths_unit(operation: str, unit: str) -> str:
    """A channel's unit after ``operation`` (V -> V^2 for ``square``, ...)."""
    if operation in SAME_UNIT or (unit == "1" and operation != "log10"):
        return unit
    if operation == "square":
        return "V^2" if unit == "V" else f"{_wrapped(unit)}^2"
    if operation == "sqrt":
        return "V" if unit == "V^2" else f"sqrt({unit})"
    return f"log10({_display_factor(unit)[1]})"  # log10 of the shown value


def maths(x: np.ndarray, operation: str, unit: str, params: Params) -> np.ndarray:
    """One channel's samples (``x``, in ``unit``) after ``operation``. Amounts
    (offset, clip limits, the floor) are in the shown unit (µV for volts)."""
    factor = _display_factor(unit)[0]
    if operation == "abs":
        return np.abs(x)
    if operation == "square":
        return np.square(x)
    if operation == "sqrt":
        return np.asarray(np.sqrt(np.maximum(x, 0.0)))
    if operation == "log10":
        return np.log10(np.maximum(x * factor, float(params["floor"])))
    if operation == "gain":
        return np.asarray(x * float(params["gain"]))
    if operation == "offset":
        return np.asarray(x + float(params["offset"]) / factor)
    low, high = float(params["clip_low"]), float(params["clip_high"])
    return np.asarray(np.clip(x, min(low, high) / factor, max(low, high) / factor))


MATHS = '''def maths(raw, picks, units, operation, gain, offset, low, high, floor):
    """A Maths strip on raw's picks, sample by sample; ``units``: each
    channel's unit (V unless a strip changed it), updated here."""
    def shown(unit):
        return {"V": (1e6, "µV"), "V^2": (1e12, "µV^2"), "V/s": (1e6, "µV/s"),
                "V*s": (1e6, "µV*s")}.get(unit, (1.0, unit))

    def wrapped(unit):
        return unit if unit.isalnum() else f"({unit})"

    x = raw.get_data(picks=picks)
    for row, i in enumerate(picks):
        name = raw.ch_names[i]
        unit = units.get(name, "V")
        factor = shown(unit)[0]
        if operation == "abs":
            x[row] = np.abs(x[row])
        elif operation == "square":
            x[row] = np.square(x[row])
        elif operation == "sqrt":
            x[row] = np.sqrt(np.maximum(x[row], 0.0))
        elif operation == "log10":
            x[row] = np.log10(np.maximum(x[row] * factor, floor))
        elif operation == "gain":
            x[row] = x[row] * gain
        elif operation == "offset":
            x[row] = x[row] + offset / factor
        else:
            x[row] = np.clip(x[row], min(low, high) / factor, max(low, high) / factor)
        if operation in ("abs", "gain", "offset", "clip") or (
                unit == "1" and operation != "log10"):
            new = unit
        elif operation == "square":
            new = "V^2" if unit == "V" else f"{wrapped(unit)}^2"
        elif operation == "sqrt":
            new = "V" if unit == "V^2" else f"sqrt({unit})"
        else:
            new = f"log10({shown(unit)[1]})"
        units[name] = new  # its type stays: the strips after it read it as such
    raw.apply_function(lambda _: x, picks=picks, channel_wise=False)
'''


class Maths(Processor):
    """One operation on each sample (a basic operation): ``abs``, ``square``,
    ``sqrt``, ``log10``, ``gain`` (times a number), ``offset`` (plus an amount)
    or ``clip`` (between ``clip_low`` and ``clip_high``).

    Amounts are in the unit the channel is shown in: µV for a signal in volts,
    µV² after a square, µV/s or µV*s after a derivative or integral, else the
    channel's own unit. ``square``, ``sqrt`` and
    ``log10`` change the unit, and the channel carries its new one (V² after a
    square, V after the square root of V², log10(µV) for the log of a signal
    shown in µV); a file writes such a channel as *misc*, its values as they
    are. MeegXer lifts values below the domain so that no NaN reaches the
    strips after it (decided 2026-12-10): ``sqrt`` takes a negative sample as
    0, and ``log10`` takes any value below ``floor`` (in the shown unit) as
    ``floor``. Stateless, sample by sample (Smith's *DSP Guide*; NumPy)."""

    manifest: ClassVar[Manifest] = stream_manifest(
        "meegxer.nodes.maths",
        "0.1.0",
        [
            {"name": "operation", "type": "enum", "default": "abs",
             "choices": list(OPERATIONS), "primary": True,
             "description": "What each sample becomes"},
            {"name": "gain", "type": "float", "default": 1.0,
             "description": "gain: the factor each sample is multiplied by"},
            {"name": "offset", "type": "float", "default": 0.0, "unit": "µV",
             "description": "offset: the amount added (in the shown unit: µV "
                            "for volts)"},
            {"name": "clip_low", "type": "float", "default": -100.0, "unit": "µV",
             "description": "clip: the lowest value kept (shown unit)"},
            {"name": "clip_high", "type": "float", "default": 100.0, "unit": "µV",
             "description": "clip: the highest value kept (shown unit)"},
            {"name": "floor", "type": "float", "default": FLOOR, "min": 1e-30,
             "advanced": True,
             "description": "log10: values below it are taken as it (MeegXer's "
                            "setting, so no log of 0 or a negative)"},
        ],
        description="Basic operation: abs, square, sqrt, log10, gain, offset or "
                    "clip on each sample; the unit follows.",
        live_params=["operation", "gain", "offset", "clip_low", "clip_high", "floor"],
    )  # fmt: skip

    def transform(
        self, block: Block, model: State, state: State | None, params: Params
    ) -> TransformResult:
        operation = str(params["operation"])
        info = block.info
        units = tuple(info.unit(i) for i in range(info.n_channels))
        data = np.empty_like(block.data, dtype=float)
        for i, unit in enumerate(units):
            data[i] = maths(block.data[i], operation, unit, params)
        new = tuple(maths_unit(operation, u) for u in units)
        out = dataclasses.replace(info, ch_units=new)
        return TransformResult(Block(data, out, block.sample_index,
                                     block.timestamp), {})  # fmt: skip

    def export_code(self, params: Params) -> ExportCode:
        operation = str(params["operation"])
        keys = ("gain", "offset", "clip_low", "clip_high", "floor")
        args = ", ".join(repr(float(params[k])) for k in keys)
        return ExportCode(
            comment=f"maths: {operation} on each sample (NumPy)",
            lines=(f"maths(raw, picks, UNITS, {operation!r}, {args})",),
            imports=("import numpy as np",),
            definitions=(MATHS, UNITS_TABLE),
        )  # fmt: skip


SMOOTHERS = ("moving_average", "moving_rms", "exponential", "savgol")


def smooth_taps(params: Params, sfreq: float) -> tuple[int, np.ndarray]:
    """A centred smoother's half-length ``h`` and its ``2h + 1`` taps (for
    ``scipy.signal.convolve``): a moving average (also under the RMS) or
    Savitzky-Golay's (``scipy.signal.savgol_coeffs``)."""
    half = max(1, round(float(params["window"]) * sfreq / 2))
    n = 2 * half + 1
    if params["method"] == "savgol":
        order = int(cast(float, params["polyorder"]))
        if order >= n:
            raise ValueError(f"smooth: the polynomial order ({order}) must be below "
                             f"the window's length ({n} samples)")  # fmt: skip
        return half, sps.savgol_coeffs(n, order)
    return half, np.full(n, 1.0 / n)


def exponential_coefficient(params: Params, sfreq: float) -> float:
    """The weight of each new sample: ``1 - exp(-1 / (tau * sfreq))``."""
    return float(1.0 - np.exp(-1.0 / (float(params["tau"]) * sfreq)))


SMOOTH = '''def smooth(raw, picks, method, window, polyorder, tau):
    """A Smooth strip over the whole recording (SciPy): centred windows with
    the first and last sample repeated past the ends; exponential causal,
    from the first sample."""
    from scipy import ndimage

    sfreq = raw.info["sfreq"]
    x = raw.get_data(picks=picks)
    n = 2 * max(1, round(window * sfreq / 2)) + 1
    if method == "moving_average":
        y = ndimage.uniform_filter1d(x, n, axis=1, mode="nearest")
    elif method == "moving_rms":
        y = np.sqrt(np.maximum(
            ndimage.uniform_filter1d(x**2, n, axis=1, mode="nearest"), 0.0))
    elif method == "savgol":
        y = signal.savgol_filter(x, n, polyorder, axis=1, mode="nearest")
    else:
        a = 1.0 - np.exp(-1.0 / (tau * sfreq))
        zi = signal.lfilter_zi([a], [1.0, a - 1.0])[None, :] * x[:, :1]
        y, _ = signal.lfilter([a], [1.0, a - 1.0], x, axis=1, zi=zi)
    raw.apply_function(lambda _: y, picks=picks, channel_wise=False)
'''


class Smooth(Processor):
    """Smoothing (a basic operation): a ``moving_average``, a ``moving_rms``
    (the square root of the moving mean of the squares), Savitzky-Golay's
    least-squares polynomial (``savgol``, of ``polyorder``; Savitzky & Golay
    1964), each over a ``window`` centred on the sample (an odd number of
    samples), or an ``exponential`` moving average of time constant ``tau``.

    The centred windows need the samples after each one, so live their output
    comes half a window late (decided 2026-12-10); offline it has no delay.
    Past the stream's ends the first and last samples are repeated (SciPy's
    ``mode="nearest"``), so the edges do not sink towards zero. The
    exponential average is causal and has no delay; it starts from the
    stream's first sample. The unit stays. Exact block by block (Smith's
    *DSP Guide*, ch. 15 and 19; SciPy)."""

    manifest: ClassVar[Manifest] = stream_manifest(
        "meegxer.nodes.smooth",
        "0.1.0",
        [
            {"name": "method", "type": "enum", "default": "moving_average",
             "choices": list(SMOOTHERS), "primary": True,
             "description": "How each sample is smoothed"},
            {"name": "window", "type": "float", "default": 0.1, "min": 0.001,
             "unit": "s",
             "description": "Length of the centred window (moving average, RMS, "
                            "Savitzky-Golay); live, the output is half of it late"},
            {"name": "polyorder", "type": "int", "default": 2, "min": 0,
             "max": 10,
             "description": "Savitzky-Golay: order of the polynomial fitted"},
            {"name": "tau", "type": "float", "default": 0.1, "min": 0.0001,
             "unit": "s",
             "description": "Exponential: the time constant (no delay)"},
        ],
        description="Basic operation: moving average, moving RMS, exponential or "
                    "Savitzky-Golay smoothing.",
    )  # fmt: skip

    def transform(
        self, block: Block, model: State, state: State | None, params: Params
    ) -> TransformResult:
        started = state is not None and ("tail" in state or "zi" in state)
        if block.info.n_channels == 0 or (not started and not block.n_samples):
            return TransformResult(block, state or {})  # nothing to start from
        if params["method"] == "exponential":
            return self._exponential(block, state, params)
        half, taps = smooth_taps(params, block.info.sfreq)
        x = block.data
        if not state or "tail" not in state:  # the first sample before the stream
            state = {"tail": np.repeat(x[:, :1], half, axis=1),
                     "next": block.sample_index, "t_ref": block.timestamp,
                     "i_ref": block.sample_index}  # fmt: skip
        return self._centred(x, half, taps, state, block.info, params)

    def flush(
        self, info: SignalInfo, model: State, state: State | None, params: Params
    ) -> TransformResult | None:
        """The last half window: the last sample repeated after the stream."""
        if not state or params["method"] == "exponential" or "tail" not in state:
            return None
        half, taps = smooth_taps(params, info.sfreq)
        tail = np.asarray(state["tail"])
        out = self._centred(np.repeat(tail[:, -1:], half, axis=1), half, taps, state,
                            info, params)  # fmt: skip
        return out if cast(Block, out.block).n_samples else None

    @staticmethod
    def _centred(x: np.ndarray, half: int, taps: np.ndarray, state: State,
                 info: SignalInfo, params: Params) -> TransformResult:  # fmt: skip
        """Every output whose window the samples so far fill: ``taps`` over
        the samples kept from before (``tail``) and ``x``."""
        y = np.concatenate([np.asarray(state["tail"]), x], axis=1)
        nxt = int(cast(int, state["next"]))
        t_ref, i_ref = (
            float(cast(float, state["t_ref"])),
            int(cast(int, state["i_ref"])),
        )
        n_out = max(0, y.shape[1] - 2 * half)
        if n_out:
            rms = params["method"] == "moving_rms"
            z = y**2 if rms else y
            out = sps.convolve(z, taps[np.newaxis, :], mode="valid", method="direct")
            if rms:
                out = np.sqrt(np.maximum(out, 0.0))
        else:
            out = np.empty((y.shape[0], 0))
        new: State = {**state, "tail": y[:, max(0, y.shape[1] - 2 * half):],
                      "next": nxt + n_out}  # fmt: skip
        return TransformResult(
            Block(out, info, nxt, t_ref + (nxt - i_ref) / info.sfreq), new
        )

    @staticmethod
    def _exponential(block: Block, state: State | None, params: Params
                     ) -> TransformResult:  # fmt: skip
        a = exponential_coefficient(params, block.info.sfreq)
        b, den = [a], [1.0, a - 1.0]
        if not block.n_samples:
            return TransformResult(block, state or {})
        if not state or "zi" not in state:  # settled on the first sample
            zi = sps.lfilter_zi(b, den)[np.newaxis, :] * block.data[:, :1]
        else:
            zi = np.asarray(state["zi"])
        y, zi = sps.lfilter(b, den, block.data, axis=1, zi=zi)
        return TransformResult(Block(y, block.info, block.sample_index,
                                     block.timestamp), {"zi": zi})  # fmt: skip

    def export_code(self, params: Params) -> ExportCode:
        method = str(params["method"])
        window, tau = float(params["window"]), float(params["tau"])
        order = int(cast(float, params["polyorder"]))
        return ExportCode(
            comment=f"smooth: {method} (SciPy)",
            lines=(f"smooth(raw, picks, {method!r}, {window!r}, {order}, {tau!r})",),
            imports=("import numpy as np", "from scipy import signal"),
            definitions=(SMOOTH,),
        )


DETRENDS = ("constant", "linear", "baseline")

DETREND = '''def detrend(raw, picks, method, tmin, tmax):
    """A Detrend strip over the whole recording: its mean (constant) or its
    least-squares line (linear) subtracted (scipy.signal.detrend), or the
    mean of tmin..tmax seconds (baseline)."""
    x = raw.get_data(picks=picks)
    if method == "baseline":
        sfreq = raw.info["sfreq"]
        start, stop = round(tmin * sfreq), round(tmax * sfreq)
        if not 0 <= start < stop <= x.shape[1]:
            raise SystemExit("detrend: the baseline range is outside the recording")
        y = x - x[:, start:stop].mean(axis=1, keepdims=True)
    else:
        y = signal.detrend(x, axis=1, type=method)
    raw.apply_function(lambda _: y, picks=picks, channel_wise=False)
'''


class Detrend(Processor):
    """Remove an offset or a drift (a basic operation): each channel's mean
    (``constant``, the DC offset), its least-squares straight line
    (``linear``), or the mean of a ``baseline`` range of the recording
    (``baseline_start`` to ``baseline_end`` seconds from its start, as
    EEGLAB's ``pop_rmbase`` on continuous data), subtracted from every
    sample.

    It is fitted (decided 2026-12-10): offline on the whole recording, which
    gives ``scipy.signal.detrend``; live on the calibration, and the mean or
    line found there (a line continued by sample index) is subtracted from
    then on, so a drift after the calibration is not followed. For a
    baseline, the calibration must cover the range. The unit stays (Smith's
    *DSP Guide*; SciPy)."""

    manifest: ClassVar[Manifest] = stream_manifest(
        "meegxer.nodes.detrend",
        "0.1.0",
        [
            {"name": "method", "type": "enum", "default": "constant",
             "choices": list(DETRENDS), "primary": True,
             "description": "What is subtracted: the mean, the straight line, "
                            "or a baseline range's mean"},
            {"name": "baseline_start", "type": "float", "default": 0.0, "min": 0.0,
             "unit": "s", "description": "Baseline: start, from the recording's"},
            {"name": "baseline_end", "type": "float", "default": 10.0, "min": 0.0,
             "unit": "s", "description": "Baseline: end, from the recording's"},
        ],
        description="Basic operation: remove each channel's DC offset, linear "
                    "trend or a baseline range's mean (fitted on the "
                    "calibration live, the whole recording offline).",
        requires_fit=True,
    )  # fmt: skip

    def fit(self, calibration: Block, params: Params) -> State:
        x = np.asarray(calibration.data, dtype=float)
        method = str(params["method"])
        if not x.shape[1]:
            raise ValueError("detrend: no samples to fit on")
        if method == "baseline":
            sfreq = calibration.info.sfreq
            start = round(float(params["baseline_start"]) * sfreq)
            stop = round(float(params["baseline_end"]) * sfreq)
            if start >= stop:
                raise ValueError("detrend: the baseline's end must come after its "
                                 "start")  # fmt: skip
            first = calibration.sample_index
            if not (first <= start and stop <= calibration.stop_index):
                raise ValueError(
                    f"detrend: the baseline ({start / sfreq:g}-{stop / sfreq:g} s) "
                    "is not inside the calibration "
                    f"({first / sfreq:g}-{calibration.stop_index / sfreq:g} s)"
                )
            offset = x[:, start - first : stop - first].mean(axis=1)
            return {"offset": offset, "slope": np.zeros_like(offset), "at": 0}
        if method == "constant":
            offset = x.mean(axis=1)
            return {"offset": offset, "slope": np.zeros_like(offset), "at": 0}
        # the least-squares line over the calibration's own sample indices
        n = x.shape[1]
        t = np.arange(n, dtype=float)
        slope, offset = (np.polyfit(t, x.T, 1) if n > 1
                         else (np.zeros(x.shape[0]), x[:, 0]))  # fmt: skip
        return {"offset": np.asarray(offset), "slope": np.asarray(slope),
                "at": calibration.sample_index}  # fmt: skip

    def transform(
        self, block: Block, model: State, state: State | None, params: Params
    ) -> TransformResult:
        offset = np.asarray(model["offset"])[:, np.newaxis]
        slope = np.asarray(model["slope"])[:, np.newaxis]
        t = np.arange(block.n_samples, dtype=float) + (
            block.sample_index - int(cast(int, model["at"]))
        )
        data = block.data - (offset + slope * t)
        return TransformResult(Block(data, block.info, block.sample_index,
                                     block.timestamp, block.bypassed), {})  # fmt: skip

    def export_code(self, params: Params) -> ExportCode:
        method = str(params["method"])
        tmin, tmax = float(params["baseline_start"]), float(params["baseline_end"])
        return ExportCode(
            comment=f"detrend: {method} over the whole recording (SciPy)",
            lines=(f"detrend(raw, picks, {method!r}, {tmin!r}, {tmax!r})",),
            imports=("from scipy import signal",),
            definitions=(DETREND,),
        )


NORMALIZERS = ("zscore", "minmax")

NORMALIZE = '''def normalize(raw, picks, method):
    """A Normalize strip over the whole recording: z-scores (scipy.stats.zscore)
    or the range scaled to 0..1; a flat channel becomes 0."""
    x = raw.get_data(picks=picks)
    if method == "zscore":
        centre, scale = x.mean(axis=1, keepdims=True), x.std(axis=1, keepdims=True)
    else:
        centre = x.min(axis=1, keepdims=True)
        scale = x.max(axis=1, keepdims=True) - centre
    flat = scale == 0
    y = np.where(flat, 0.0, (x - centre) / np.where(flat, 1.0, scale))
    raw.apply_function(lambda _: y, picks=picks, channel_wise=False)
'''


class Normalize(Processor):
    """Rescale each channel (a basic operation): ``zscore`` (minus its mean,
    over its standard deviation, as ``scipy.stats.zscore``) or ``minmax``
    (its range mapped to 0..1). The result has no unit.

    It is fitted (decided 2026-12-10, as Detrend): offline on the whole
    recording; live on the calibration, whose mean and SD (or minimum and
    maximum) are then used for every block, so live values can leave the
    calibration's range. A flat channel (SD or range 0) becomes 0 rather
    than NaN (MeegXer's choice, as the Maths strip's floor). Smith's *DSP
    Guide*; SciPy."""

    manifest: ClassVar[Manifest] = stream_manifest(
        "meegxer.nodes.normalize",
        "0.1.0",
        [
            {"name": "method", "type": "enum", "default": "zscore",
             "choices": list(NORMALIZERS), "primary": True,
             "description": "z-score (mean 0, SD 1) or min-max (0 to 1)"},
        ],
        description="Basic operation: z-score or min-max each channel (fitted on "
                    "the calibration live, the whole recording offline); no unit.",
        requires_fit=True,
    )  # fmt: skip

    def fit(self, calibration: Block, params: Params) -> State:
        x = np.asarray(calibration.data, dtype=float)
        if not x.shape[1]:
            raise ValueError("normalize: no samples to fit on")
        if params["method"] == "zscore":
            centre, scale = x.mean(axis=1), x.std(axis=1)
        else:
            centre = x.min(axis=1)
            scale = x.max(axis=1) - centre
        return {"centre": centre, "scale": scale}

    def transform(
        self, block: Block, model: State, state: State | None, params: Params
    ) -> TransformResult:
        centre = np.asarray(model["centre"])[:, np.newaxis]
        scale = np.asarray(model["scale"])[:, np.newaxis]
        flat = scale == 0
        data = np.where(flat, 0.0, (block.data - centre) / np.where(flat, 1.0, scale))
        info = dataclasses.replace(block.info, ch_units=("1",) * block.info.n_channels)
        return TransformResult(Block(data, info, block.sample_index,
                                     block.timestamp, block.bypassed), {})  # fmt: skip

    def export_code(self, params: Params) -> ExportCode:
        method = str(params["method"])
        return ExportCode(
            comment=f"normalize: {method} over the whole recording (NumPy)",
            lines=(f"normalize(raw, picks, {method!r})",),
            imports=("import numpy as np",),
            definitions=(NORMALIZE,),
        )


CALCULUS = ("derivative", "integral")
UNITS_TABLE = "UNITS = {}  # each channel's unit, when a strip changed it"


def calculus_unit(operation: str, unit: str) -> str:
    """A channel's unit after a derivative (per second) or integral (times a
    second): V -> V/s, V*s."""
    return f"{_wrapped(unit)}/s" if operation == "derivative" else f"{_wrapped(unit)}*s"


CALCULUS_CODE = '''def calculus(raw, picks, units, operation):
    """A Derivative / integral strip over the whole recording: numpy.gradient
    (central differences, one-sided at the ends) or
    scipy.integrate.cumulative_trapezoid from the first sample (0 there)."""
    from scipy import integrate

    dt = 1.0 / raw.info["sfreq"]
    x = raw.get_data(picks=picks)
    if operation == "derivative":
        y = np.gradient(x, dt, axis=1) if x.shape[1] > 1 else np.zeros_like(x)
    else:
        y = integrate.cumulative_trapezoid(x, dx=dt, axis=1, initial=0)
    for i in picks:
        unit = units.get(raw.ch_names[i], "V")
        unit = unit if unit.isalnum() else f"({unit})"
        units[raw.ch_names[i]] = unit + ("/s" if operation == "derivative" else "*s")
    raw.apply_function(lambda _: y, picks=picks, channel_wise=False)
'''


class Calculus(Processor):
    """The rate of change or the running area of each channel (a basic
    operation): ``derivative``, central differences ``(x[n+1] - x[n-1]) /
    2dt`` with one-sided ones at the stream's ends (``numpy.gradient``), or
    ``integral``, the cumulative trapezoid from the stream's first sample,
    where it is 0 (``scipy.integrate.cumulative_trapezoid``).

    The derivative needs the next sample, so live its output comes one sample
    late (decided 2026-12-10). The integral is causal; it adds up any DC
    offset without bound, so put Detrend or a high-pass filter before it. The
    unit follows: V/s for the derivative, V*s for the integral. Exact block by
    block (Smith's *DSP Guide*; NumPy, SciPy)."""

    manifest: ClassVar[Manifest] = stream_manifest(
        "meegxer.nodes.derivative",
        "0.1.0",
        [
            {"name": "operation", "type": "enum", "default": "derivative",
             "choices": list(CALCULUS), "primary": True,
             "description": "derivative (per second; live, one sample late) or "
                            "integral (from the start; detrend first)"},
        ],
        description="Basic operation: derivative (central differences) or "
                    "integral (cumulative trapezoid) of each channel.",
    )  # fmt: skip

    def transform(
        self, block: Block, model: State, state: State | None, params: Params
    ) -> TransformResult:
        info = block.info
        new_units = tuple(calculus_unit(str(params["operation"]), info.unit(i))
                          for i in range(info.n_channels))  # fmt: skip
        out_info = dataclasses.replace(info, ch_units=new_units)
        dt = 1.0 / info.sfreq
        if params["operation"] == "integral":
            if not block.n_samples:
                return TransformResult(Block(block.data, out_info, block.sample_index,
                                             block.timestamp), state or {})  # fmt: skip
            x = block.data
            if not state or "last" not in state:
                start, prev = np.zeros(x.shape[0]), x[:, 0]
                steps = (x[:, :-1] + x[:, 1:]) * (dt / 2)
                y = np.concatenate([start[:, None],
                                    start[:, None] + np.cumsum(steps, axis=1)],
                                   axis=1)  # fmt: skip
            else:
                prev = np.asarray(state["last"])
                total = np.asarray(state["total"])
                z = np.concatenate([prev[:, None], x], axis=1)
                steps = (z[:, :-1] + z[:, 1:]) * (dt / 2)
                y = total[:, None] + np.cumsum(steps, axis=1)
            new: State = {"last": x[:, -1], "total": y[:, -1]}
            return TransformResult(Block(y, out_info, block.sample_index,
                                         block.timestamp), new)  # fmt: skip
        if not state or "tail" not in state:
            if not block.n_samples:
                return TransformResult(Block(block.data, out_info, block.sample_index,
                                             block.timestamp), state or {})  # fmt: skip
            at = block.sample_index
            state = {"tail": np.empty((info.n_channels, 0)), "first": at,
                     "next": at, "t_ref": block.timestamp, "i_ref": at}  # fmt: skip
        return self._derivative(block.data, state, out_info, end=False)

    def flush(
        self, info: SignalInfo, model: State, state: State | None, params: Params
    ) -> TransformResult | None:
        """The last sample's derivative: one-sided, backwards."""
        if params["operation"] != "derivative" or not state or "tail" not in state:
            return None
        units = tuple(calculus_unit("derivative", info.unit(i))
                      for i in range(info.n_channels))  # fmt: skip
        out_info = dataclasses.replace(info, ch_units=units)
        empty = np.empty((info.n_channels, 0))
        out = self._derivative(empty, state, out_info, end=True)
        return out if cast(Block, out.block).n_samples else None

    @staticmethod
    def _derivative(x: np.ndarray, state: State, info: SignalInfo, *, end: bool
                    ) -> TransformResult:  # fmt: skip
        """Outputs for every sample whose neighbours have come (``end``: also
        the last one). ``tail`` holds the samples from the one before ``next``
        (none at the stream's start)."""
        dt = 1.0 / info.sfreq
        y = np.concatenate([np.asarray(state["tail"]), x], axis=1)
        first, nxt = int(cast(int, state["first"])), int(cast(int, state["next"]))
        t_ref, i_ref = (
            float(cast(float, state["t_ref"])),
            int(cast(int, state["i_ref"])),
        )
        b0 = nxt if nxt == first else nxt - 1  # the index of y[:, 0]
        stop = b0 + y.shape[1] - (0 if end else 1)  # outputs up to here
        width = max(stop - nxt, 0)
        if y.shape[1] > 1:  # central inside, one-sided at the stream's ends
            out = np.gradient(y, dt, axis=1)[:, nxt - b0 : nxt - b0 + width]
        else:  # a stream of one sample
            out = np.zeros((y.shape[0], width))
        new_next = max(nxt, stop)
        keep_from = (new_next - 1 if new_next > first else first) - b0
        new: State = {**state, "tail": y[:, keep_from:], "next": new_next}
        return TransformResult(
            Block(out, info, nxt, t_ref + (nxt - i_ref) / info.sfreq), new
        )

    def export_code(self, params: Params) -> ExportCode:
        operation = str(params["operation"])
        return ExportCode(
            comment=f"{operation} of each channel (NumPy, SciPy)",
            lines=(f"calculus(raw, picks, UNITS, {operation!r})",),
            imports=("import numpy as np",),
            definitions=(CALCULUS_CODE, UNITS_TABLE),
        )


DIRECTIONS = ("above", "below")


def threshold_spans(
    s: np.ndarray, on: float, off: float, start: int, open_at: int | None,
    quiet: bool, blocked: int, shortest: int, refractory: int,
) -> tuple[list[tuple[int, int]], int | None, bool, int]:  # fmt: skip
    """The spans of ``s`` (one channel, its first sample at index ``start``)
    that rise above ``on`` and end at the first sample back at or below
    ``off`` (hysteresis: ``off <= on``). ``open_at``: the onset of a span still
    open from before (None: none), ``quiet`` if it started before ``blocked``
    (in a refractory period: it is skipped whole). Spans shorter than
    ``shortest`` samples are dropped; a kept one blocks spans starting in the
    ``refractory`` samples after its end. Returns the closed spans (onset,
    end), the open one, whether it is quiet, and ``blocked``. Vectorized: it
    steps from crossing to crossing, not sample by sample."""
    ups, downs = np.flatnonzero(s > on), np.flatnonzero(s <= off)
    spans, pos = [], 0
    while True:
        if open_at is None:
            k = int(np.searchsorted(ups, pos))
            if k == ups.size:
                break
            open_at, pos = start + int(ups[k]), int(ups[k]) + 1
            quiet = open_at < blocked
        else:
            k = int(np.searchsorted(downs, pos))
            if k == downs.size:
                break
            end, pos = start + int(downs[k]), int(downs[k]) + 1
            if not quiet and end - open_at >= shortest:
                spans.append((open_at, end))
                blocked = end + refractory
            open_at = None
    return spans, open_at, quiet, blocked


THRESHOLD = '''def threshold_events(raw, picks, units, direction, level, hysteresis,
                     shortest, refractory, label, names):
    """A Threshold strip: an event per span where a channel passes ``level``
    (in the shown unit) until it comes back past ``level`` minus (or, for
    ``below``, plus) ``hysteresis``; spans shorter than ``shortest`` s are
    dropped, and spans starting in the ``refractory`` s after a kept one's
    end are skipped. A span still open at the end lasts to the end."""
    sfreq = raw.info["sfreq"]
    sign = 1.0 if direction == "above" else -1.0
    shortest, refractory = round(shortest * sfreq), round(refractory * sfreq)
    found = []
    for i in picks:
        name = raw.ch_names[i]
        if names and name not in names:
            continue
        factor = {"V": 1e6, "V^2": 1e12, "V/s": 1e6,
                  "V*s": 1e6}.get(units.get(name, "V"), 1.0)
        s = sign * raw.get_data(picks=[i])[0] * factor
        ups = np.flatnonzero(s > sign * level)
        downs = np.flatnonzero(s <= sign * level - hysteresis)
        onset, pos, blocked = None, 0, 0
        while True:
            if onset is None:
                k = np.searchsorted(ups, pos)
                if k == ups.size:
                    break
                onset, pos = int(ups[k]), int(ups[k]) + 1
                quiet = onset < blocked  # in a refractory period: skipped
            else:
                k = np.searchsorted(downs, pos)
                end = int(downs[k]) if k < downs.size else s.size
                pos = end + 1
                if not quiet and end - onset >= shortest:
                    found.append((onset, end, name))
                    blocked = end + refractory
                onset = None
                if end == s.size:
                    break
    for onset, end, name in found:
        raw.annotations.append(raw.first_time + onset / sfreq,
                               (end - onset) / sfreq, label, ch_names=[[name]])
'''


class Threshold(Processor):
    """Mark where a channel passes a level (a basic operation; the one
    detector allowed on that basis, CLAUDE.md): an event per span, at its
    onset and lasting until the signal comes back (decided 2026-12-10).

    A span starts at the first sample above ``level`` (``below``: under it)
    and ends at the first sample back at or below ``level - hysteresis``
    (``below``: at or above ``level + hysteresis``), a Schmitt trigger, so
    noise around the level does not split one span into many. Spans shorter
    than ``min_span`` are dropped; a span starting within ``refractory``
    seconds of a kept span's end is skipped whole, so every event starts at
    a crossing (the shortest span and the refractory period are MeegXer's
    settings). Levels are in the unit the
    channel is shown in: µV for a signal in volts. Each event carries the
    channel in its payload. The signal passes on unchanged.

    Live, an event is sent once its span ends, so it arrives as late as the
    span is long; a span still open when the stream ends lasts to its end.
    Exact block by block (Smith's *DSP Guide*; NumPy)."""

    manifest: ClassVar[Manifest] = stream_manifest(
        "meegxer.nodes.threshold",
        "0.1.0",
        [
            {"name": "level", "type": "float", "default": 50.0, "unit": "µV",
             "primary": True,
             "description": "The level a span starts past (in the shown "
                            "unit: µV for volts)"},
            {"name": "direction", "type": "enum", "default": "above",
             "choices": list(DIRECTIONS), "primary": True,
             "description": "Mark spans above the level or below it"},
            {"name": "hysteresis", "type": "float", "default": 0.0, "min": 0.0,
             "unit": "µV",
             "description": "How far back past the level the signal must come "
                            "for a span to end (shown unit)"},
            {"name": "min_span", "type": "float", "default": 0.0, "min": 0.0,
             "unit": "s",
             "description": "Shorter spans are dropped (MeegXer's setting)"},
            {"name": "refractory", "type": "float", "default": 0.0, "min": 0.0,
             "unit": "s",
             "description": "Spans starting this soon after one ends are "
                            "skipped (MeegXer's setting)"},
            {"name": "event_label", "type": "string", "default": "threshold",
             "description": "The events' name"},
            {"name": "on_channels", "type": "string", "default": "",
             "description": "Comma-separated channels to watch (empty: every "
                            "channel the strip takes)"},
        ],
        description="Basic operation: an event (onset, duration) for each span "
                    "where a channel passes a level, with hysteresis, a "
                    "shortest span and a refractory period.",
    )  # fmt: skip

    @staticmethod
    def _watched(info: SignalInfo, params: Params) -> list[int]:
        names = [n.strip() for n in str(params["on_channels"]).split(",") if n.strip()]
        missing = [n for n in names if n not in info.ch_labels]
        if missing:
            raise ValueError(f"threshold: no channel {', '.join(missing)}")
        if not str(params["event_label"]).strip():
            raise ValueError("threshold: the events need a name")
        return [i for i, n in enumerate(info.ch_labels) if not names or n in names]

    def transform(
        self, block: Block, model: State, state: State | None, params: Params
    ) -> TransformResult:
        info = block.info
        watched = self._watched(info, params)
        n = len(watched)
        if not state:  # per channel: an open span's onset (-1: none), whether
            # it is skipped, and where the refractory period ends
            state = {"open": np.full(n, -1), "quiet": np.zeros(n, dtype=bool),
                     "blocked": np.zeros(n, dtype=int)}  # fmt: skip
        sign = 1.0 if params["direction"] == "above" else -1.0
        level, hysteresis = float(params["level"]), float(params["hysteresis"])
        shortest = round(float(params["min_span"]) * info.sfreq)
        refractory = round(float(params["refractory"]) * info.sfreq)
        opened = [int(v) for v in np.asarray(state["open"])]
        quiet = [bool(v) for v in np.asarray(state["quiet"])]
        blocked = [int(v) for v in np.asarray(state["blocked"])]
        found: list[tuple[int, int, int]] = []  # (end, channel, onset)
        for k, i in enumerate(watched):
            s = sign * block.data[i] * _display_factor(info.unit(i))[0]
            spans, now, quiet[k], blocked[k] = threshold_spans(
                s, sign * level, sign * level - hysteresis, block.sample_index,
                None if opened[k] < 0 else opened[k], quiet[k], blocked[k],
                shortest, refractory)  # fmt: skip
            opened[k] = -1 if now is None else now
            found.extend((end, i, onset) for onset, end in spans)
        new: State = {
            "open": np.asarray(opened, dtype=int),
            "quiet": np.asarray(quiet, dtype=bool),
            "blocked": np.asarray(blocked, dtype=int),
            "end": block.stop_index,
            "t_end": block.timestamp + block.n_samples / info.sfreq,
        }
        return TransformResult(block, new, self._events(found, info, params))

    def flush(
        self, info: SignalInfo, model: State, state: State | None, params: Params
    ) -> TransformResult | None:
        """Spans still open at the end of the stream, lasting to its end."""
        if not state or "end" not in state:
            return None
        end = int(cast(int, state["end"]))
        watched = self._watched(info, params)
        opened = [int(v) for v in np.asarray(state["open"])]
        quiet = [bool(v) for v in np.asarray(state["quiet"])]
        shortest = round(float(params["min_span"]) * info.sfreq)
        found = [(end, i, onset)
                 for i, onset, q in zip(watched, opened, quiet, strict=True)
                 if onset >= 0 and not q and end - onset >= shortest]  # fmt: skip
        if not found:
            return None
        empty = Block(np.empty((info.n_channels, 0)), info, end,
                      float(cast(float, state["t_end"])))  # fmt: skip
        return TransformResult(empty, {}, self._events(found, info, params))

    @staticmethod
    def _events(found: list[tuple[int, int, int]], info: SignalInfo,
                params: Params) -> tuple[Event, ...]:  # fmt: skip
        """Events in the order their spans ended (then by channel), so they
        come out the same whatever the block sizes."""
        label = str(params["event_label"]).strip()
        return tuple(Event(onset, label, end - onset,
                           payload={"channel": info.ch_labels[i]})
                     for end, i, onset in sorted(found))  # fmt: skip

    def export_code(self, params: Params) -> ExportCode:
        names = [n.strip() for n in str(params["on_channels"]).split(",") if n.strip()]
        args = ", ".join(repr(float(params[k])) for k in
                         ("level", "hysteresis", "min_span", "refractory"))  # fmt: skip
        direction, label = str(params["direction"]), str(params["event_label"]).strip()
        return ExportCode(
            comment=f"threshold: '{label}' events where a channel is {direction} "
                    f"{float(params['level']):g} (NumPy)",
            lines=(f"threshold_events(raw, picks, UNITS, {direction!r}, {args}, "
                   f"{label!r}, {names!r})",),
            imports=("import numpy as np",),
            definitions=(THRESHOLD, UNITS_TABLE),
        )  # fmt: skip
