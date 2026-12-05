"""An EEGLAB file's own ICA decomposition (M10.6, docs/RAILS.md "ICs rail").

A ``.set`` with ``icaweights`` carries a decomposition: the File input starts
the ICs rail with it (an ICA strip after the input rewrites the rail).

- **The decomposition:** MNE's ``read_ica_eeglab`` reads it (``icaweights @
  icasphere``, or ``pinv(icawinv)`` where components were removed, on the
  channels of ``icachansind``). Its unmixing matrix is EEGLAB's, applied to the
  data as the ICA strip applies its own: activations ``weights @ x``, x in
  volts.
- **ICLabel classes:** the file's own when it has them
  (``EEG.etc.ic_classification.ICLabel``, read with SciPy), else computed by
  the ICA strip's ICLabel (``meegxer.nodes.ica``, reached through the node
  registry: the core imports no node package), when a run first reads them.
- **Writing:** the ``.set`` writer stores the decomposition that unmixes the
  data it writes (``decomposition_for``, ``write_decomposition``): the ICs
  rail's writer before it, less the components that strip removed.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np

from meegxer.core.block import FloatArray, SignalInfo

# ICLabel's classes, in the order of its output columns (as meegxer.nodes.ica)
CLASSES = ("brain", "muscle", "eye", "heart", "line_noise", "channel_noise", "other")
ICA_NODE = "meegxer.nodes.ica"
REMOVE_NODE = "meegxer.nodes.remove_components"


def parse_components(text: object, n: int | None = None) -> list[int]:
    """Component numbers as EEGLAB and the ICs rail count them (``"2, 5"`` or
    ``"IC02, IC05"``, from 1) as sorted 0-based indices; with ``n``, each must
    be one of the ``n`` components."""
    out: set[int] = set()
    for part in str(text).replace(";", ",").split(","):
        word = part.strip()
        if not word:
            continue
        digits = word[2:] if word.upper().startswith("IC") else word
        if not digits.isdigit() or int(digits) < 1:
            raise ValueError(f"{word!r} is not a component number (1, 2, … or "
                             "IC01, IC02, …)")  # fmt: skip
        if n is not None and int(digits) > n:
            raise ValueError(f"there is no component {word}: the ICs rail has {n}")
        out.add(int(digits) - 1)
    return sorted(out)


@dataclass(frozen=True, eq=False)
class Decomposition:
    """An ICA decomposition on ``channels``: ``weights`` (components x
    channels) unmixes, ``winv`` mixes; ``probabilities`` (components x
    ``CLASSES``) are ICLabel's, None until classified. Activations are
    ``weights @ x`` (x in volts; EEGLAB's weights, which take µV, give its
    activations in volts), plus ``offset`` per component where the
    decomposition centres the data first (MNE's ``pca_mean_``).
    ``excluded``: components marked for removal (MNE's ``ica.exclude``, or
    those an ICA strip removed)."""

    channels: tuple[str, ...]
    weights: FloatArray
    winv: FloatArray
    probabilities: FloatArray | None = None
    classified_by: str = ""  # "the file" or "ICLabel (computed by MeegXer)"
    notes: tuple[str, ...] = field(default=())
    offset: FloatArray | None = None
    excluded: tuple[int, ...] = ()

    def activations(self, x: FloatArray) -> FloatArray:
        """The components of ``x`` (the decomposition's channels, volts)."""
        out: FloatArray = self.weights @ x
        if self.offset is not None:
            out = out + self.offset[:, None]
        return out

    @property
    def n_components(self) -> int:
        return int(self.weights.shape[0])

    def model(self) -> dict[str, Any]:
        """As the ICA strip's model (``get_model``, the IC head plot)."""
        out: dict[str, Any] = {"channels": list(self.channels),
                               "weights": self.weights, "winv": self.winv,
                               "classes": list(CLASSES)}  # fmt: skip
        if self.probabilities is not None:
            out["probabilities"] = self.probabilities
        return out


def component_names(n: int) -> tuple[str, ...]:
    width = max(2, len(str(n)))
    return tuple(f"IC{i + 1:0{width}d}" for i in range(n))


def components_info(dec: Decomposition, info: SignalInfo) -> SignalInfo:
    """The ICs rail's channels: one per component, with ICLabel's most likely
    class and its probability when classified."""
    classes: tuple[str, ...] = ()
    scores: tuple[float, ...] = ()
    if dec.probabilities is not None:
        best = dec.probabilities.argmax(axis=1)
        classes = tuple(CLASSES[int(b)] for b in best)
        scores = tuple(float(dec.probabilities[i, b]) for i, b in enumerate(best))
    return SignalInfo(component_names(dec.n_components), info.sfreq, info.stream_id,
                      ch_classes=classes, ch_scores=scores,
                      filters=info.filters)  # fmt: skip


def _field(obj: Any, name: str) -> Any:
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _file_classes(path: Path, n: int) -> tuple[FloatArray | None, str]:
    """The file's ICLabel probabilities in ``CLASSES`` order, or None and why."""
    from scipy.io import loadmat

    try:
        mat = loadmat(str(path), squeeze_me=True, struct_as_record=False)
    except (NotImplementedError, ValueError, OSError) as exc:  # e.g. MATLAB v7.3
        return None, f"its classes could not be read ({type(exc).__name__})"
    eeg = mat.get("EEG", mat)
    label = _field(_field(_field(eeg, "etc"), "ic_classification"), "ICLabel")
    table = _field(label, "classification")
    names = _field(label, "classes")
    if table is None or names is None or np.size(table) == 0:
        return None, ""
    table = np.atleast_2d(np.asarray(table, dtype=np.float64))
    names = [str(c).strip().lower().replace(" ", "_") for c in np.atleast_1d(names)]
    if table.shape != (n, len(names)) or sorted(names) != sorted(CLASSES):
        return None, "its classes do not match its components"
    return table[:, [names.index(c) for c in CLASSES]], ""


def read_decomposition(path: str | Path) -> Decomposition | None:
    """The decomposition a ``.set`` carries, with the file's ICLabel classes
    if it has them; None when it has none."""
    import mne
    from scipy.io import loadmat

    path = Path(path)
    try:  # a quick look first: most files carry no decomposition
        mat = loadmat(str(path), squeeze_me=True, struct_as_record=False,
                      variable_names=["EEG", "icaweights"])  # fmt: skip
        weights = _field(mat.get("EEG", mat), "icaweights")
        if weights is None or np.size(weights) == 0:
            return None
    except (NotImplementedError, ValueError, OSError):
        pass  # MATLAB v7.3: let MNE try
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            ica = mne.preprocessing.read_ica_eeglab(str(path), verbose="error")
        except Exception:  # no decomposition, or one MNE cannot read
            return None
    unmixing = np.asarray(ica.unmixing_matrix_ @ ica.pca_components_, dtype=np.float64)
    notes = []
    if any("icawinv" in str(w.message) for w in caught):
        notes.append("icaweights and icawinv disagree (components were removed in "
                     "EEGLAB): icawinv is used, as MNE does")  # fmt: skip
    proba, why = _file_classes(path, unmixing.shape[0])
    if why:
        notes.append(f"ICLabel: {why}")
    return Decomposition(
        tuple(ica.ch_names), unmixing, np.linalg.pinv(unmixing), proba,
        "the file" if proba is not None else "", tuple(notes),
    )  # fmt: skip


def classify(dec: Decomposition, x: FloatArray, info: SignalInfo) -> Decomposition:
    """ICLabel on the decomposition (``x``, volts, and ``info``: the
    decomposition's channels with their positions), by the ICA strip found
    through the node registry. Unclassified, with a note, when it cannot."""
    from meegxer.core.registry import Registry

    try:
        strip: Any = Registry.from_entry_points().get(ICA_NODE)
        run = strip.classify  # the ICA strip's (meegxer-nodes), if installed
    except Exception:
        why = "the ICA strip (meegxer-nodes) is not installed"
    else:
        try:
            proba = np.asarray(run(x, info, dec.weights), dtype=np.float64)
        except ValueError as exc:  # e.g. no electrode positions
            why = str(exc)
        else:
            return replace(dec, probabilities=proba,
                           classified_by="ICLabel (computed by MeegXer)")  # fmt: skip
    return replace(dec, notes=(*dec.notes, f"ICLabel not run: {why}"))


EEGLAB_CLASSES = ("Brain", "Muscle", "Eye", "Heart", "Line Noise", "Channel Noise",
                  "Other")  # ICLabel's names in EEG.etc.ic_classification  # fmt: skip


def write_decomposition(
    path: str | Path, dec: Decomposition, labels: tuple[str, ...]
) -> None:
    """Put ``dec`` into a ``.set`` written without one (eeglabio leaves the ICA
    fields empty): ``icaweights`` (with an identity ``icasphere``), ``icawinv``,
    ``icachansind`` (``labels``: the file's channels, in order), and its
    ICLabel classes as ``etc.ic_classification.ICLabel``, as EEGLAB keeps
    them."""
    from scipy.io import loadmat, savemat

    path = Path(path)
    missing = [c for c in dec.channels if c not in labels]
    if missing:
        raise ValueError(f"the file has no channels {', '.join(missing)}")
    mat = {k: v for k, v in loadmat(str(path)).items() if not k.startswith("__")}
    n_ch = len(dec.channels)
    fields: dict[str, Any] = {
        "icaweights": dec.weights,
        "icasphere": np.eye(n_ch),
        "icawinv": dec.winv,
        "icachansind": np.array(
            [[labels.index(c) + 1 for c in dec.channels]], dtype=np.float64
        ),
        "icaact": np.zeros((0, 0)),
    }
    if dec.probabilities is not None:
        names = np.empty((1, len(EEGLAB_CLASSES)), dtype=object)
        names[0, :] = list(EEGLAB_CLASSES)
        fields["etc"] = {"ic_classification": {"ICLabel": {
            "classes": names, "classification": dec.probabilities,
            "version": "default"}}}  # fmt: skip
    if "EEG" in mat:  # saved as one struct
        eeg = mat["EEG"]
        merged = {name: eeg[name][0, 0] for name in eeg.dtype.names}
        mat["EEG"] = {**merged, **fields}
    else:  # saved as top-level fields (eeglabio, EEGLAB's flat files)
        mat.update(fields)
    savemat(str(path), mat, oned_as="row")


# strips whose output is a spatial transform of their input: a decomposition
# fitted before one no longer unmixes the data after it
SPATIAL = frozenset({"meegxer.nodes.rereference", "meegxer.nodes.interpolate_bads",
                     "meegxer.nodes.csd", "meegxer.nodes.eog_regression"})  # fmt: skip


def decomposition_for(
    graph: Any, node_id: str, drop_removed: bool = True
) -> tuple[Decomposition | None, str]:
    """The decomposition a writer at ``node_id`` stores with its data: the ICs
    rail's nearest writer before it (the input's file, or an ICA strip). The
    components that strip removed from the data are left out (``.set``, as
    EEGLAB's ``pop_subcomp``), or with ``drop_removed`` False kept and marked
    ``excluded`` (MNE's convention). None, and why, when there is none to
    store."""
    from meegxer.core.node import Source
    from meegxer.core.stage import Stage

    nodes = list(graph.nodes)
    here = [n.id for n in nodes].index(node_id)
    if ":" in str(graph[node_id].input or ""):
        return None, ""  # it writes a rail, not the signal
    producer = next((n for n in reversed(nodes[:here])
                     if any(p.rail == "ics" for p in n.manifest.rail_outputs)),
                    None)  # fmt: skip
    if producer is None:
        return None, ""
    impl = producer.impl
    found = None
    if isinstance(impl, Source):  # a file with a decomposition, or without one
        found = getattr(impl, "decomposition", lambda: None)()
        if not isinstance(found, Decomposition):
            return None, ""  # nothing to store: nothing to say either
    between = nodes[[n.id for n in nodes].index(producer.id) + 1 : here]
    spatial = [n.id for n in between if n.manifest.name in SPATIAL]
    if spatial:
        return None, (f"ICA decomposition not stored: {', '.join(spatial)} "
                      "transforms the channels after it")  # fmt: skip
    # components a Remove components strip took out of the data on the way
    taken = {k for n in between if n.manifest.name == REMOVE_NODE
             for k in parse_components(getattr(n.impl, "params", {}).get(
                 "components", ""))}  # fmt: skip
    if isinstance(impl, Source):
        assert isinstance(found, Decomposition)
        return _less(found, taken, drop_removed), ""
    if not isinstance(impl, Stage) or impl.model is None:
        return None, ""
    describe = getattr(impl.processor, "decomposition", None)
    if describe is None:
        return None, ""
    d = describe(impl.model.data, impl.params)
    proba = d.get("probabilities")
    full = Decomposition(
        tuple(d["channels"]), np.asarray(d["weights"]), np.asarray(d["winv"]),
        None if proba is None else np.asarray(proba),
        "ICLabel (computed by MeegXer)",
    )  # fmt: skip
    return _less(full, taken | {int(k) for k in d["removed"]}, drop_removed), ""


def _less(dec: Decomposition, removed: set[int], drop: bool) -> Decomposition:
    """``dec`` without the ``removed`` components (``drop``, as EEGLAB's
    ``pop_subcomp`` keeps rows of ``icaweights`` and columns of ``icawinv``),
    or with them marked ``excluded`` (MNE's convention)."""
    removed = {k for k in removed if 0 <= k < dec.n_components}
    if not removed:
        return dec
    if not drop:
        return replace(dec, excluded=tuple(sorted(removed | set(dec.excluded))))
    keep = [k for k in range(dec.n_components) if k not in removed]
    renumber = {old: new for new, old in enumerate(keep)}
    return replace(
        dec, weights=dec.weights[keep], winv=dec.winv[:, keep],
        probabilities=None if dec.probabilities is None
        else dec.probabilities[keep],
        offset=None if dec.offset is None else dec.offset[keep],
        excluded=tuple(renumber[k] for k in dec.excluded if k in renumber),
    )  # fmt: skip
