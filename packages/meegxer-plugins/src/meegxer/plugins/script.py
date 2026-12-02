"""Run a custom script as a plugin: ``python -m meegxer.plugins.script FILE.py``.

A custom script is an ordinary MNE-Python script with one function::

    def process(raw, low: float = 1.0, high: float = 40.0):
        \"\"\"Band-pass the recording.

        Parameters
        ----------
        low : float
            Low cut-off (Hz).
        high : float
            High cut-off (Hz).
        \"\"\"
        return raw.filter(low, high)

``process`` receives the whole recording as an ``mne.io.Raw`` (the channels the
strip processes, in volts) and returns an ``mne.io.Raw`` or an array with the same
channels and length. Its settings come from the signature: every parameter after
``raw`` needs a default; its type comes from the annotation or the default (bool,
int, float, str, or ``Literal[...]`` for a choice). The numpy-style docstring gives
descriptions, and a trailing ``(unit)`` becomes the unit. Optional module-level
``NAME`` (default ``script.<file name>``), ``__version__`` (default 0.1.0) and the
module docstring (the strip description). Credit, shown with the strip and kept in
session and BIDS provenance: ``__author__`` (a string or a list), ``__license__``
and ``REFERENCES``, a list of citations (strings, or dicts with ``citation`` and an
optional ``doi`` or ``url``). ``CATEGORY`` (e.g. ``"filters"``, ``"artifacts"``,
``"spectral"``) lists the strip under that heading of its group in the GUI's menu.
Annotations the script adds to the returned recording come out as events.

That tier runs offline only (the whole recording at once). A live script instead
defines ``transform``, called block by block, live and offline alike::

    def transform(data, state, low: float = 1.0):
        ...                      # data: (channels, samples) in volts
        return data, state       # state: a dict kept between blocks, or None

``state`` is None on the first block; keep everything that must survive between
blocks in it (the host saves it and restores it after a restart) and return a new
one rather than changing it in place. ``transform`` may also take ``info`` (channel
labels, sampling rate, bad channels, sample index) and ``model``. An optional
``fit(raw, ...)`` makes the strip need calibration: it gets the calibration
recording as an ``mne.io.Raw`` plus the settings it names, and returns the model
(a dict) that ``transform`` then receives. Output covers the same samples as the
input (no look-ahead). A live script must give the same result block by block as
in one pass (acceptance test 1); ``meegxer-plugin check --script`` tests that.

A feature-extraction script defines ``features``, called once per analysis
window, live and offline alike::

    def features(data, info, fmin: float = 8.0, fmax: float = 13.0):
        ...                      # data: (channels, samples) of one window
        return {"power": p, "peak": f}   # each: one value per channel

It returns a dict of feature name -> one value per channel (or a channels x
features array). The runner cuts the stream into windows and keeps the unfinished
one between blocks, so the result never depends on how the stream is cut. Every
such strip gets ``window`` (default 2 s) and ``step`` (0.5 s) settings; declare
them in the signature to choose other defaults (``features`` then receives them
too). ``info`` is optional, as with ``transform``.

An epochs script defines ``process_epochs``, offline, after an Epochs strip::

    def process_epochs(epochs, threshold: float = 100e-6):
        epochs.drop_bad(reject={"eeg": threshold})
        return epochs            # the epochs kept, at the same rate

It gets the ``epochs`` rail as ``mne.Epochs`` (labelled by event) and writes the
epochs it returns to its own ``epochs`` rail; the signal passes on unchanged.

A script folder (``python -m meegxer.plugins.script FOLDER``) is a script made
of several files: its entry file is the one top-level ``.py`` file defining an
entry function (``entry_file``), the folder comes first on ``sys.path`` so its
helpers import, and the strip is named after the folder. ``folder_files`` says
which files belong to it (what sessions hash and Sterile mode sends).

The runner speaks spec/plugin-protocol.md through the bundled SDK, in its own
process, with the user's permissions (rule 9).
"""

from __future__ import annotations

import ast
import importlib.util
import inspect
import re
import sys
import typing
from pathlib import Path
from types import ModuleType
from typing import Any, ClassVar

import numpy as np

from meegxer.core.manifest import SPEC_VERSION
from meegxer.plugins._sdk import Plugin, run

_ENTRY = ("process", "transform", "features", "process_epochs")
EPOCHS_PORT = "epochs"  # the rail an epochs script reads and writes
# transform/features parameters that are not settings
_RESERVED = {"state", "model", "info"}
# the windowing settings every features script gets (seconds)
_WINDOWING = {"window": 2.0, "step": 0.5}
_WINDOW_TEXT = {
    "window": "Length of each analysis window",
    "step": "Time from one window to the next",
}
_TYPES: dict[type, str] = {bool: "bool", int: "int", float: "float", str: "string"}
_UNIT = re.compile(r"\(([^()\s]{1,8})\)\.?\s*$")


class ScriptError(ValueError):
    """The script does not follow the custom-script conventions."""


# a script folder: what is not its code or data (left out of the hash and of
# what Sterile mode sends), and how much it may hold
_SKIP_DIRS = {"__pycache__", "node_modules"}
_SKIP_SUFFIXES = {".pyc", ".pyo"}
MAX_FOLDER_BYTES = 100 * 1024 * 1024  # helpers and data files, not recordings
MAX_FOLDER_FILES = 2000


def folder_files(folder: Path) -> list[tuple[str, Path]]:
    """The files of a script folder, by their path in it (``/``-separated, in
    name order): every file but hidden ones (``.git``, ``.venv``...),
    ``__pycache__`` and compiled Python. Refused above ``MAX_FOLDER_BYTES`` or
    ``MAX_FOLDER_FILES``, saying so (a recording left in it, say), and when a
    file links outside the folder (a shared folder could otherwise pull, say,
    a key from the user's home into the script's container)."""
    found: list[tuple[str, Path]] = []
    total = 0
    root = folder.resolve()
    for path in sorted(folder.rglob("*")):
        rel = path.relative_to(folder)
        if any(part.startswith(".") or part in _SKIP_DIRS for part in rel.parts):
            continue
        if not path.is_file() or path.suffix in _SKIP_SUFFIXES:
            continue
        if not path.resolve().is_relative_to(root):  # a link out (red team M5)
            raise ScriptError(
                f"{folder.name}: {rel.as_posix()} links to a file outside the "
                "script folder; copy the file into the folder instead (a "
                "script folder sends only its own files into its container)"
            )
        total += path.stat().st_size
        found.append((rel.as_posix(), path))
        if total > MAX_FOLDER_BYTES or len(found) > MAX_FOLDER_FILES:
            raise ScriptError(
                f"{folder.name}: a script folder holds at most "
                f"{MAX_FOLDER_BYTES // 2**20} MB in {MAX_FOLDER_FILES} files "
                "(its code and data files); move recordings and outputs out of it"
            )
    return sorted(found)


def defines_entry(path: Path) -> list[str]:
    """The entry functions a Python file defines at its top level, read
    without running it."""
    try:
        tree = ast.parse(path.read_bytes(), filename=str(path))
    except SyntaxError as exc:
        raise ScriptError(f"{path.name}: {exc}") from None
    return [node.name for node in tree.body
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            and node.name in _ENTRY]  # fmt: skip


def entry_file(path: Path) -> Path:
    """The file a script runs: ``path`` itself, or for a script folder the one
    top-level ``.py`` file that defines an entry function (``process``,
    ``transform``, ``features`` or ``process_epochs``)."""
    if not path.is_dir():
        return path
    found = [f for f in sorted(path.glob("*.py")) if defines_entry(f)]
    if len(found) != 1:
        which = " and ".join(f.name for f in found)
        raise ScriptError(
            f"{path.name}: a script folder needs one .py file at its top that "
            "defines process, transform, features or process_epochs"
            + (f" (found {which}: keep one)" if found else " (found none)")
        )
    return found[0]


def load_script(path: Path) -> ModuleType:
    """The script's module: ``path`` a file, or a script folder (its entry
    file, with the folder first on ``sys.path`` so its helpers import)."""
    if path.is_dir():
        folder, path = path, entry_file(path)
        sys.path.insert(0, str(folder))
    spec = importlib.util.spec_from_file_location(f"meegxer_script_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise ScriptError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    # compiled from the source as it is now, never from a cached .pyc (which
    # Python trusts while the file's size and time in whole seconds match, so
    # an edit made within a second could run the old code)
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    found = [f for f in _ENTRY if callable(getattr(module, f, None))]
    if len(found) != 1:
        raise ScriptError(
            f"{path.name} needs one function: process(raw, ...) for offline use, "
            "transform(data, state, ...) for live and offline use, "
            "features(data, ...) for feature extraction, or "
            "process_epochs(epochs, ...) for the epochs rail"
            + (f" (it has {' and '.join(found)})" if found else "")
        )
    if found[0] != "transform" and callable(getattr(module, "fit", None)):
        raise ScriptError(f"fit goes with transform (live scripts), not {found[0]}")
    return module


def entry_kind(module: ModuleType) -> str:
    """Which convention the script follows: process, transform, features or
    process_epochs."""
    return next(f for f in _ENTRY if callable(getattr(module, f, None)))


def is_live(module: ModuleType) -> bool:
    return entry_kind(module) == "transform"


def _raw(data: np.ndarray, info: dict[str, Any]) -> Any:
    """The data as an mne.io.Raw (EEG channels, bad channels marked)."""
    import mne

    labels = list(info["ch_labels"])
    sfreq = float(info["sfreq"])
    raw_info = mne.create_info(labels, sfreq, "eeg")
    raw_info["bads"] = [b for b in info.get("bads", []) if b in labels]
    raw = mne.io.RawArray(np.array(data, dtype=np.float64), raw_info, verbose="error")
    events = info.get("events") or []
    if events:  # labelled trials (FIT_EVENTS), timed from the data's start
        start = int(info.get("sample_index", 0))
        raw.set_annotations(mne.Annotations(
            [(int(e["sample_index"]) - start) / sfreq for e in events],
            [int(e.get("duration", 0)) / sfreq for e in events],
            [str(e["label"]) for e in events],
        ))  # fmt: skip
    return raw


def _accepted(fn: Any, names: Any) -> dict[str, Any]:
    """The subset of ``names`` (a mapping) that ``fn`` takes as parameters."""
    wanted = inspect.signature(fn).parameters
    return {k: v for k, v in names.items() if k in wanted}


def _docstring_params(doc: str) -> dict[str, str]:
    """numpy-style ``Parameters`` section: name -> description."""
    lines = inspect.cleandoc(doc).splitlines()
    found: dict[str, str] = {}
    name = None
    inside = False
    for i, line in enumerate(lines):
        underline = i + 1 < len(lines) and re.fullmatch(r"-{3,}", lines[i + 1].strip())
        if underline:  # a section heading
            inside = line.strip() == "Parameters"
            name = None
            continue
        if not inside or re.fullmatch(r"-{3,}", line.strip()):
            continue
        if line and not line[0].isspace():
            name = line.split(":")[0].strip()
            found[name] = ""
        elif name and line.strip():
            found[name] = (found[name] + " " + line.strip()).strip()
    return found


def _param(name: str, p: inspect.Parameter, hint: Any, text: str) -> dict[str, Any]:
    if p.default is inspect.Parameter.empty:
        raise ScriptError(f"setting {name!r} needs a default value")
    spec: dict[str, Any] = {"name": name, "default": p.default}
    if typing.get_origin(hint) is typing.Literal:
        spec["type"] = "enum"
        spec["choices"] = [str(c) for c in typing.get_args(hint)]
        spec["default"] = str(p.default)
    else:
        kind = hint if isinstance(hint, type) else type(p.default)
        if kind not in _TYPES:
            raise ScriptError(
                f"setting {name!r}: use bool, int, float, str or Literal[...]"
            )
        spec["type"] = _TYPES[kind]
        if kind is float:
            spec["default"] = float(p.default)
    if text:
        unit = _UNIT.search(text)
        if unit and spec["type"] in ("int", "float"):
            spec["unit"] = unit.group(1)
            text = text[: unit.start()].rstrip()
        spec["description"] = text.rstrip(".")
    return spec


# an epochs script passes the signal on and rewrites the epochs rail, as the
# Review epochs strip does (docs/RAILS.md, Epochs rail)
_EPOCH_PORTS: dict[str, Any] = {
    "inputs": [{"name": "in", "type": "signal"},
               {"name": EPOCHS_PORT, "type": "features", "rail": EPOCHS_PORT}],
    "outputs": [{"name": "out", "type": "signal"},
                {"name": EPOCHS_PORT, "type": "features", "rail": EPOCHS_PORT}],
}  # fmt: skip


def script_manifest(module: ModuleType, path: Path) -> dict[str, Any]:
    """The plugin manifest of a custom script, from its signature and docstrings."""
    kind = entry_kind(module)
    live = kind == "transform"
    entry = getattr(module, kind)
    params = list(inspect.signature(entry).parameters.items())
    first = {"process": "the recording",
             "process_epochs": "the epochs"}.get(kind, "the data")  # fmt: skip
    if not params:
        raise ScriptError(f"{entry.__name__} needs {first} as its first argument")
    if live and "state" not in dict(params):
        raise ScriptError("transform needs a state parameter: transform(data, state)")
    if kind == "features" and "state" in dict(params):
        raise ScriptError(
            "features gets one whole window and keeps no state; "
            "use transform(data, state) for a stream processor"
        )
    whole = kind in ("process", "process_epochs")  # no state, model or info
    settings = [(n, p) for n, p in params[1:]
                if not (not whole and n in _RESERVED)]  # fmt: skip
    hints = typing.get_type_hints(entry)
    texts = _docstring_params(entry.__doc__ or "")
    windowing = []
    if kind == "features":
        declared = dict(settings)
        for name, default in _WINDOWING.items():
            if name not in declared:
                windowing.append({"name": name, "type": "float",
                                  "default": default, "unit": "s",
                                  "description": _WINDOW_TEXT[name]})  # fmt: skip
        for name, text in _WINDOW_TEXT.items():
            texts[name] = texts.get(name) or text
    stem = re.sub(r"[^a-z0-9_]+", "_", path.stem.lower()).strip("_") or "script"
    summary = (inspect.getdoc(module) or inspect.getdoc(entry) or "").split("\n\n")
    manifest: dict[str, Any] = {
        "spec_version": SPEC_VERSION,
        "name": str(getattr(module, "NAME", f"script.{stem}")),
        "version": str(getattr(module, "__version__", "0.1.0")),
        "type": "analysis" if kind == "features" else "stream",
        "availability": "offline" if whole else "both",
        "description": summary[0].replace("\n", " ").strip()
        or f"Custom script {path.name}",
        "inputs": [{"name": "in", "type": "signal"}],
        "outputs": [
            {"name": "out", "type": "features" if kind == "features" else "signal"}
        ],
        **(_EPOCH_PORTS if kind == "process_epochs" else {}),
        "params": [
            _param(name, p, hints.get(name), texts.get(name, ""))
            for name, p in settings
        ]
        + windowing,
    }
    if kind == "features":
        for spec in manifest["params"]:
            if spec["name"] in _WINDOWING:
                if spec["type"] not in ("int", "float"):
                    raise ScriptError(f"{spec['name']} is a time in seconds")
                spec.setdefault("unit", "s")
                if spec["type"] == "float":
                    spec.setdefault("min", 0.01)
    if live and callable(getattr(module, "fit", None)):
        manifest["requires_fit"] = True
        if getattr(module, "FIT_EVENTS", False):  # fit(raw) gets raw.annotations
            manifest["fit_events"] = True
    manifest.update(_credits(module))
    category = getattr(module, "CATEGORY", None)
    if category:
        text = re.sub(r"[^a-z0-9]+", "-", str(category).lower()).strip("-")
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,31}", text):
            raise ScriptError(f"CATEGORY {category!r}: use a short word, e.g. filters")
        manifest["category"] = text
    return manifest


def _credits(module: ModuleType) -> dict[str, Any]:
    """``__author__``, ``__license__`` and ``REFERENCES`` as manifest fields."""
    out: dict[str, Any] = {}
    authors = getattr(module, "__author__", None)
    if authors:
        out["authors"] = [authors] if isinstance(authors, str) else list(authors)
    if getattr(module, "__license__", None):
        out["license"] = str(module.__license__)
    references = getattr(module, "REFERENCES", None) or []
    if isinstance(references, str | dict):
        references = [references]
    refs = []
    for ref in references:
        if isinstance(ref, str):
            refs.append({"citation": ref})
        elif isinstance(ref, dict) and ref.get("citation"):
            refs.append(
                {k: str(v) for k, v in ref.items() if k in ("citation", "doi", "url")}
            )
        else:
            raise ScriptError(
                "REFERENCES: give each as a string or a dict with 'citation'"
            )
    for ref in refs:
        if ref.get("doi", "").startswith(("https://doi.org/", "doi:")):
            ref["doi"] = (
                ref["doi"].removeprefix("https://doi.org/").removeprefix("doi:")
            )
    if refs:
        out["references"] = refs
    return out


def _script_units(module: ModuleType, names: list[str]) -> dict[str, Any]:
    """A feature script's ``UNITS``: one unit for every feature (``"V^2"``), or a
    unit per feature name (``{"alpha": "V^2", "ratio": "1"}``); absent: none."""
    units = getattr(module, "UNITS", None)
    if isinstance(units, str):
        return {"unit": units}
    if isinstance(units, dict):
        return {"unit_dim": "feature",
                "units": [str(units.get(name, "")) for name in names]}  # fmt: skip
    return {}


class ScriptPlugin(Plugin):
    """Wraps ``process(raw, ...)`` (the whole recording in, the same shape out),
    ``transform(data, state, ...)`` with an optional ``fit(raw, ...)``,
    ``features(data, ...)`` (one value per channel and feature, per window), or
    ``process_epochs(epochs, ...)`` (the epochs rail in and out)."""

    manifest: ClassVar[dict[str, Any]] = {}

    def __init__(self, module: ModuleType, manifest: dict[str, Any]) -> None:
        self.module = module
        self.manifest = manifest  # type: ignore[misc]

    def fit(
        self, data: np.ndarray, info: dict[str, Any], params: dict[str, Any]
    ) -> dict[str, Any]:
        model = self.module.fit(_raw(data, info), **_accepted(self.module.fit, params))
        if not isinstance(model, dict):
            raise ScriptError("fit must return the model as a dict")
        return model

    def transform(
        self,
        data: np.ndarray,
        info: dict[str, Any],
        model: dict[str, Any] | None,
        state: dict[str, Any] | None,
        params: dict[str, Any],
    ) -> Any:  # a tuple, or a dict for a result that writes rails (spec 0.2.17)
        kind = entry_kind(self.module)
        if kind == "transform":
            return self._live(data, info, model, state, params)
        if kind == "features":
            return self._windows(data, info, state, params)
        if kind == "process_epochs":
            return self._epochs(data, info, state, params)
        return self._process(data, info, state, params)

    def _epochs(
        self,
        data: np.ndarray,
        info: dict[str, Any],
        state: dict[str, Any] | None,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        """The epochs rail as ``mne.Epochs`` through ``process_epochs``; the
        signal passes on unchanged. The epochs it returns (fewer when it drops
        some, other data or times) go back on the rail at their own samples."""
        windows = list((info.get("rails") or {}).get(EPOCHS_PORT) or [])
        kept: list[dict[str, Any]] = []
        if windows:
            epochs = _to_epochs(windows, float(info["sfreq"]))
            got = self.module.process_epochs(epochs, **params)
            kept = _from_epochs(got if got is not None else epochs, windows,
                                float(info["sfreq"]))  # fmt: skip
        return {"data": data, "state": state or {}, "events": [],
                "rails": {EPOCHS_PORT: kept}}  # fmt: skip

    def _windows(
        self,
        data: np.ndarray,
        info: dict[str, Any],
        state: dict[str, Any] | None,
        params: dict[str, Any],
    ) -> tuple[Any, ...]:
        """Buffer the stream and compute each complete window (the same windows
        whatever the block size; spec/plugin-protocol.md, Feature results)."""
        sfreq = float(info["sfreq"])
        n = max(1, round(float(params["window"]) * sfreq))
        step = max(1, round(float(params["step"]) * sfreq))
        index = int(info["sample_index"])
        if not state:  # times come from the first block, so splits agree
            state = {"buffer": np.zeros((data.shape[0], 0)), "start": index,
                     "next": index, "t_ref": float(info.get("timestamp", 0.0)),
                     "i_ref": index}  # fmt: skip
        t_ref, i_ref = float(state["t_ref"]), int(state["i_ref"])
        buffer = np.asarray(state["buffer"], dtype=np.float64)
        start, nxt = int(state["start"]), int(state["next"])
        if index < start:  # a skipped stretch (step > window)
            data = data[:, start - index :]
        buffer = np.concatenate([buffer, data], axis=1)
        wanted = _accepted(self.module.features, params)
        extra = _accepted(self.module.features, {"info": info})
        windows = []
        while nxt + n <= start + buffer.shape[1]:
            x = buffer[:, nxt - start : nxt - start + n]
            values, names = _feature_table(
                self.module.features(x.copy(), **wanted, **extra), x.shape[0]
            )
            windows.append({"window": [nxt, nxt + n],
                            "timestamp": t_ref + (nxt - i_ref) / sfreq,
                            "dims": ["channel", "feature"],
                            "coords": {"channel": list(info["ch_labels"]),
                                       "feature": names},
                            "data": values,
                            **_script_units(self.module, names)})  # fmt: skip
            nxt += step
        keep = min(max(nxt - start, 0), buffer.shape[1])
        buffer, start = buffer[:, keep:], start + keep
        start = max(start, nxt)  # the next window starts beyond what we hold
        new_state = {"buffer": buffer, "start": start, "next": nxt,
                     "t_ref": t_ref, "i_ref": i_ref}  # fmt: skip
        return windows, new_state, []

    def _live(
        self,
        data: np.ndarray,
        info: dict[str, Any],
        model: dict[str, Any] | None,
        state: dict[str, Any] | None,
        params: dict[str, Any],
    ) -> tuple[Any, ...]:
        extra = _accepted(self.module.transform, {"info": info, "model": model})
        got = self.module.transform(data, state, **params, **extra)
        out, new_state = got if isinstance(got, tuple) else (got, state)
        array = np.asarray(out, dtype=np.float64)
        if array.shape != data.shape:
            raise ScriptError(
                f"transform must return {data.shape[0]} channels x {data.shape[1]} "
                f"samples (the block it got), got {array.shape}"
            )
        if new_state is not None and not isinstance(new_state, dict):
            raise ScriptError("transform must return its state as a dict (or None)")
        return array, new_state or {}, []

    def _process(
        self,
        data: np.ndarray,
        info: dict[str, Any],
        state: dict[str, Any] | None,
        params: dict[str, Any],
    ) -> tuple[Any, ...]:
        import mne

        labels = list(info["ch_labels"])
        sfreq = float(info["sfreq"])
        raw = _raw(data, info)
        before = len(raw.annotations)
        result = self.module.process(raw, **params)
        out = result if result is not None else raw
        if isinstance(out, mne.io.BaseRaw):
            if list(out.ch_names) != labels:
                raise ScriptError("process must keep the channels (names and order)")
            if out.info["sfreq"] != sfreq:
                raise ScriptError("process must keep the sampling rate")
            events = [
                {
                    "sample_index": int(info["sample_index"])
                    + round(float(a["onset"]) * sfreq),
                    "label": str(a["description"]),
                    "duration": round(float(a["duration"]) * sfreq),  # samples
                }
                for a in list(out.annotations)[before:]
            ]
            array = out.get_data()
        else:
            events, array = [], np.asarray(out, dtype=np.float64)
        if array.shape != data.shape:
            raise ScriptError(
                f"process must return {data.shape[0]} channels x {data.shape[1]} "
                f"samples, got {array.shape}"
            )
        return array, state or {}, events


def _to_epochs(windows: list[dict[str, Any]], sfreq: float) -> Any:
    """The epochs rail's windows (dims epoch, channel, time; one epoch each,
    its label in ``coords["epoch"]``) as an ``mne.EpochsArray``, each epoch's
    event at its time 0 on the source's clock."""
    import mne

    first = windows[0]
    coords = first.get("coords") or {}
    channels = [str(c) for c in coords.get("channel", [])]
    times = np.asarray(coords.get("time", []), dtype=np.float64)
    labels = [str((w.get("coords") or {}).get("epoch", ["epoch"])[0]) for w in windows]
    codes = {label: i + 1 for i, label in enumerate(dict.fromkeys(labels))}
    onset = round(float(times[0]) * sfreq) if times.size else 0
    events = np.array([[int(w["window"][0]) - onset, 0, codes[label]]
                       for w, label in zip(windows, labels, strict=True)])  # fmt: skip
    x = np.stack([np.asarray(w["data"], dtype=np.float64)[0] for w in windows])
    info = mne.create_info(channels, sfreq, "eeg")
    return mne.EpochsArray(x, info, events, tmin=float(times[0]) if times.size else 0.0,
                           event_id=codes, baseline=None, verbose="error")  # fmt: skip


def _from_epochs(
    epochs: Any, windows: list[dict[str, Any]], sfreq: float
) -> list[dict[str, Any]]:
    """What ``process_epochs`` returned, as the rail's windows: each kept epoch
    at its own samples (its event plus its times), with its label."""
    import mne

    if not isinstance(epochs, mne.BaseEpochs):
        raise ScriptError(
            f"process_epochs must return mne.Epochs, got {type(epochs).__name__}"
        )
    if float(epochs.info["sfreq"]) != sfreq:
        raise ScriptError("process_epochs must keep the sampling rate")
    names = {code: label for label, code in epochs.event_id.items()}
    times = [float(t) for t in epochs.times]
    offset = round(times[0] * sfreq)
    out = []
    x = epochs.get_data(copy=True)
    for i, (sample, _, code) in enumerate(epochs.events):
        lo = int(sample) + offset
        # the timestamp from the epoch it came from (mne keeps the original
        # index in ``selection``), else from the first one, by samples
        pick = int(epochs.selection[i]) if i < len(epochs.selection) else 0
        source = windows[pick] if 0 <= pick < len(windows) else windows[0]
        ts = float(source.get("timestamp", 0.0))
        ts += (lo - int(source["window"][0])) / sfreq
        out.append({"window": [lo, lo + x.shape[2]], "timestamp": ts,
                    "dims": ["epoch", "channel", "time"],
                    "coords": {"epoch": [names.get(int(code), str(code))],
                               "channel": list(epochs.ch_names), "time": times},
                    "data": x[i][np.newaxis], "unit": "V"})  # fmt: skip
    return out


def _feature_table(got: Any, n_channels: int) -> tuple[np.ndarray, list[str]]:
    """``features``' return value as a channels x features array and names."""
    if isinstance(got, dict):
        names = [str(k) for k in got]
        columns = []
        for name, v in got.items():
            col = np.asarray(v, dtype=np.float64).reshape(-1)
            if col.size != n_channels:
                raise ScriptError(
                    f"feature {name!r}: give one value per channel ({n_channels}), "
                    f"got {col.size}"
                )
            columns.append(col)
        return np.stack(columns, axis=1), names
    values = np.asarray(got, dtype=np.float64)
    if values.ndim == 1:
        values = values[:, None]
    if values.ndim != 2 or values.shape[0] != n_channels:
        raise ScriptError(
            "features must return a dict of name -> one value per channel, or a "
            f"{n_channels} channels x features array, got shape {values.shape}"
        )
    return values, [f"feature_{i}" for i in range(values.shape[1])]


def main(argv: list[str] | None = None) -> int:
    sys.dont_write_bytecode = True  # a script folder's helpers: no stale .pyc
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python -m meegxer.plugins.script FILE.py|FOLDER", file=sys.stderr)
        return 2
    path = Path(args[0])
    module = load_script(path)
    run(ScriptPlugin(module, script_manifest(module, path)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
