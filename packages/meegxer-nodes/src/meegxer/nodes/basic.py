"""Basic operations (CLAUDE.md, decided 2026-12-09): strips for exploring EEG
in the GUI without code, each a textbook operation computed with NumPy/SciPy
and compared with them in the validation report.

Channel maths reads its expressions with Python's own parser (``ast``) and
walks the tree itself: only channel names, numbers, ``+ - * /`` and a few
functions are allowed, and nothing is ever compiled or evaluated as Python.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import ClassVar, cast

import numpy as np

from meegxer.core.block import CHANNEL_TYPES, Block, SignalInfo, match_channels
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
        out = SignalInfo(
            tuple(labels), info.sfreq, info.stream_id, tuple(bads),
            tuple(out_types) if keep_types else (),
            tuple(positions) if any(p is not None for p in positions) else (),
            filters=info.filters,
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
