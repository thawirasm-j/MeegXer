"""ICA with ICLabel classification and component rejection.

``fit`` decomposes the calibration data with extended Picard (default) or Extended
Infomax, then classifies every component with ICLabel (mne-icalabel, the same
network and features as EEGLAB's ICLabel plugin). ``transform`` removes the
components whose probability for any of the selected artifact classes reaches the
threshold: ``x - winv[:, r] @ weights[r] @ x``. That is a fixed spatial filter, so it
streams block by block with no state. The threshold and the classes act in
``transform`` only (live parameters), so changing them needs no refit.

The strip also writes the **ICs rail** (docs/RAILS.md): the component activations
``weights @ x``, one channel per component (``IC01``...), in the component space,
each carrying the class ICLabel finds most likely and that probability as channel
attributes (``SignalInfo.ch_classes``, ``ch_scores``). Later strips read it, e.g.
a spectrum of the components (``input: "ica1:ics"``).

Conventions follow EEGLAB so the ICLabel features match it: ``weights`` apply to
data in microvolts (``icaweights * icasphere`` with an identity sphere) and the
components are scaled to RMS microvolts the way ``eeg_checkset`` does. ICLabel was
trained on average-referenced data band-passed at 1-100 Hz; put those strips
before this one. Bad channels are left out of the decomposition and pass through
unchanged.

**Remove components** (``meegxer.nodes.remove_components``) removes the
components the user lists, as EEGLAB's ``pop_subcomp``: ``x - icawinv[:, r] @
icaact[r]``. It reads the ICs rail (an EEGLAB file's own decomposition, an MNE
ICA file's, or an ICA strip's) and learns its unmixing matrix ``W`` from it at
fit: the rail's activations are ``W x + b`` on this strip's input, solved by
least squares. Where the input has full rank (as a file's single-precision
samples have, even average-referenced) that is the decomposition's own
unmixing; where it has not (an average reference computed in double
precision), the one of least norm. Channels ``W`` does not weigh are not in the
decomposition and pass through unchanged, and
``icawinv`` is ``pinv(W)``, as EEGLAB defines it. The fit refuses a rail that
is not a spatial filter of the input (a filter or resampling between the rail's
writer and this strip, a channel of the decomposition left out, or an ICA
strip that removed components itself), so the strip sits right after that
writer; after an ICA strip, turn the strip's classes off and choose the
components here. It sees every channel type: a
decomposition may take the EOG channels too (EEGLAB's ``icachansind``). It then
removes the components from its input as a fixed spatial filter, block by
block, as the ICA strip does; which components is a live setting.
"""

from __future__ import annotations

import warnings
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, ClassVar

import numpy as np

from meegxer.core.block import CHANNEL_TYPES, Block, SignalInfo
from meegxer.core.eeglab_ica import parse_components
from meegxer.core.manifest import Manifest
from meegxer.core.node import Params, Processor, RailInput, TransformResult
from meegxer.core.serialization import State
from meegxer.nodes._manifest import stream_manifest

if TYPE_CHECKING:
    from meegxer.core.mne_export import ExportCode

# ICLabel's classes, in the order of its output columns
CLASSES = ("brain", "muscle", "eye", "heart", "line_noise", "channel_noise", "other")
REJECTABLE = ("eye", "muscle", "heart", "line_noise", "channel_noise")
RANK_TOL = 1e-6  # singular values below this fraction of the largest are rank loss


def data_rank(x: np.ndarray) -> int:
    s = np.linalg.svd(x - x.mean(axis=1, keepdims=True), compute_uv=False)
    return int((s > s[0] * RANK_TOL).sum())


def decompose(
    x: np.ndarray, sfreq: float, method: str, n_components: int, *, max_iter: int,
    seed: int,
) -> np.ndarray:  # fmt: skip
    """Unmixing matrix (components x channels) for data in microvolts."""
    import mne

    info = mne.create_info(x.shape[0], sfreq, "eeg")
    raw = mne.io.RawArray(x, info, verbose=False)
    fit_params = {"extended": True}
    if method == "picard":
        fit_params["ortho"] = False  # extended Picard = Extended Infomax's model
    ica = mne.preprocessing.ICA(
        n_components=n_components, method=method, fit_params=fit_params,
        max_iter=max_iter, random_state=seed, verbose=False,
    )  # fmt: skip
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # convergence notes go to the model instead
        ica.fit(raw, verbose=False)
    unmixing = ica.unmixing_matrix_ @ ica.pca_components_[: ica.n_components_]
    return np.asarray(unmixing / ica.pre_whitener_.T)


def scale_to_rms(weights: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """EEGLAB's ``option_scaleicarms``: each component's map gets RMS 1 (uV)."""
    winv = np.linalg.pinv(weights)
    scaling = np.sqrt(np.mean(winv**2, axis=0))
    weights = weights * scaling[:, None]
    return weights, np.linalg.pinv(weights)


def eeglab_ica(info: Any, weights: np.ndarray) -> Any:
    """An MNE ICA object holding EEGLAB-convention ``weights`` (as
    ``mne.preprocessing.read_ica_eeglab`` builds it), for mne-icalabel."""
    import mne

    n_comp, n_ch = weights.shape
    fit_params = {"extended": True, "ortho": False}
    ica = mne.preprocessing.ICA(method="picard", fit_params=fit_params)
    ica.current_fit = "raw"
    ica.ch_names = list(info["ch_names"])
    ica.n_pca_components = None
    ica.n_components_ = n_comp
    ica.pre_whitener_ = np.ones((n_ch, 1))
    ica.pca_mean_ = np.zeros(n_ch)
    u, s, v = np.linalg.svd(weights, full_matrices=False)
    ica.unmixing_matrix_ = u * s
    ica.pca_components_ = v
    ica.pca_explained_variance_ = s * s
    ica.info = info
    ica._update_mixing_matrix()
    ica._update_ica_names()
    ica.reject_ = None
    return ica


def require_positions(info: SignalInfo) -> None:
    """ICLabel needs a position for every channel it labels."""
    missing = [lb for lb, p in zip(info.ch_labels, info.positions or (), strict=True)
               if p is None] if info.positions else list(info.ch_labels)  # fmt: skip
    if missing:
        raise ValueError(
            "ICLabel needs electrode positions; set a montage or positions for "
            f"{', '.join(missing)} (Recording window, Channels tab)"
        )


def iclabel(x: np.ndarray, info: SignalInfo, weights: np.ndarray) -> np.ndarray:
    """ICLabel probabilities (components x 7 classes) for data in volts."""
    import mne
    from mne_icalabel.iclabel import iclabel_label_components

    require_positions(info)
    mne_info = mne.create_info(list(info.ch_labels), info.sfreq, "eeg")
    raw = mne.io.RawArray(x, mne_info, verbose=False)
    montage = mne.channels.make_dig_montage(
        dict(zip(info.ch_labels, info.positions, strict=True)), coord_frame="head"
    )
    raw.set_montage(montage, verbose=False)
    ica = eeglab_ica(raw.info, weights)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # reference/filter advice; see module doc
        proba = iclabel_label_components(raw, ica, inplace=False, backend="onnx")
    return np.asarray(proba, dtype=np.float64)


def component_names(n: int) -> tuple[str, ...]:
    width = max(2, len(str(n)))
    return tuple(f"IC{i + 1:0{width}d}" for i in range(n))


def component_info(model: State, info: SignalInfo) -> SignalInfo:
    """The ICs rail's channels: one per component, with ICLabel's most likely
    class and its probability as attributes."""
    proba = np.asarray(model["probabilities"])
    best = proba.argmax(axis=1)
    return SignalInfo(
        component_names(proba.shape[0]),
        info.sfreq,
        info.stream_id,
        ch_classes=tuple(CLASSES[int(b)] for b in best),
        ch_scores=tuple(float(proba[i, b]) for i, b in enumerate(best)),
        filters=info.filters,  # components mix the filtered channels
    )


def rejected(model: State, params: Params) -> list[int]:
    """Components to remove: any selected class at or above the threshold."""
    proba = np.asarray(model["probabilities"])
    cols = [CLASSES.index(c) for c in REJECTABLE if params[f"reject_{c}"]]
    if not cols:
        return []
    hit = (proba[:, cols] >= params["threshold"]).any(axis=1)
    return [int(i) for i in np.flatnonzero(hit)]


class ICAClean(Processor):
    """ICA → ICLabel → rejection of artifact components (see the module doc)."""

    manifest: ClassVar[Manifest] = stream_manifest(
        "meegxer.nodes.ica",
        "0.1.0",
        [
            {"name": "method", "type": "enum", "default": "picard", "primary": True,
             "choices": ["picard", "infomax"],
             "description": "Extended Picard (fast) or Extended Infomax (EEGLAB "
                            "runica); both fit the model ICLabel was trained on"},
            {"name": "threshold", "type": "float", "default": 0.9, "min": 0.0,
             "max": 1.0, "primary": True,
             "description": "Remove a component when ICLabel gives any selected "
                            "artifact class at least this probability"},
            {"name": "reject_eye", "type": "bool", "default": True,
             "advanced": True},
            {"name": "reject_muscle", "type": "bool", "default": True,
             "advanced": True},
            {"name": "reject_heart", "type": "bool", "default": True,
             "advanced": True},
            {"name": "reject_line_noise", "type": "bool", "default": True,
             "advanced": True},
            {"name": "reject_channel_noise", "type": "bool", "default": True,
             "advanced": True},
            {"name": "n_components", "type": "int", "default": 0, "min": 0,
             "advanced": True,
             "description": "Number of components; 0 = the data's rank"},
            {"name": "max_iter", "type": "int", "default": 1000, "min": 10,
             "advanced": True},
            {"name": "seed", "type": "int", "default": 97, "min": 0,
             "advanced": True,
             "description": "Random seed, so a refit gives the same components"},
        ],
        description="ICA, ICLabel classification and removal of eye, muscle, "
                    "heart, line-noise and channel-noise components.",
        live_params=["threshold", "reject_eye", "reject_muscle", "reject_heart",
                     "reject_line_noise", "reject_channel_noise"],
        requires_fit=True,
        requires_positions=True,  # ICLabel
        rail_outputs=[{"name": "ics", "type": "signal", "rail": "ics",
                       "space": "component"}],
        input_space="sensor",  # electrodes only (spec 0.2.22)
    )  # fmt: skip

    def export_code(self, params: Params) -> ExportCode:
        from meegxer.core.mne_export import ExportCode

        method = str(params["method"])
        classes = [c for c in REJECTABLE if params[f"reject_{c}"]]
        threshold = float(params["threshold"])
        named = {"picard": "extended Picard", "infomax": "extended Infomax"}
        removes = (f"remove {', '.join(c.replace('_', ' ') for c in classes)} "
                   f"components (ICLabel ≥ {threshold:g})" if classes
                   else "remove none")  # fmt: skip
        return ExportCode(
            comment=f"ICA ({named.get(method, method)}, MNE) fitted on the "
                    f"recording, ICLabel (mne-icalabel); {removes}",
            lines=(
                f"ica = fit_ica(raw, picks, {method!r}, "
                f"{int(params['n_components'])}, {int(params['max_iter'])}, "
                f"{int(params['seed'])})",
                f"ica['removed'] = ica_rejected(ica, {threshold!r}, {classes!r})",
                "if ica['removed']:",
                "    idx = [raw.ch_names.index(c) for c in ica['channels']]",
                "    w, a = ica['weights'][ica['removed']], "
                "ica['winv'][:, ica['removed']]",
                "    raw.apply_function(lambda x: x - a @ (w @ x), picks=idx, "
                "channel_wise=False)",
            ),
            helpers=("fit_ica",),
            packages=(("python-picard",) if method == "picard" else ())
            + ("mne-icalabel", "onnxruntime"),
        )  # fmt: skip

    def fit(self, calibration: Block, params: Params) -> State:
        info = calibration.info
        good = [i for i, lb in enumerate(info.ch_labels) if lb not in info.bads]
        if len(good) < 2:
            raise ValueError("ICA needs at least two good channels")
        x = calibration.data[good]
        rank = data_rank(x)
        n_comp = int(params["n_components"]) or rank
        if n_comp > rank:
            raise ValueError(f"n_components={n_comp} exceeds the data rank {rank}")
        good_info = info.subset([info.ch_labels[i] for i in good])
        weights = decompose(
            x * 1e6, info.sfreq, str(params["method"]), n_comp,
            max_iter=int(params["max_iter"]), seed=int(params["seed"]),
        )  # fmt: skip
        weights, winv = scale_to_rms(weights)
        proba = iclabel(x, good_info, weights)
        return {
            "channels": list(good_info.ch_labels),
            "weights": weights,
            "winv": winv,
            "probabilities": proba,
            "classes": list(CLASSES),
        }

    @staticmethod
    def decomposition(model: State, params: Params) -> dict[str, Any]:
        """The decomposition as fitted and the components ``params`` remove
        from the data (for a ``.set`` writer after the strip,
        ``meegxer.core.eeglab_ica.decomposition_for``)."""
        return {"channels": list(model["channels"]),  # type: ignore[arg-type]
                "weights": np.asarray(model["weights"]),
                "winv": np.asarray(model["winv"]),
                "probabilities": np.asarray(model["probabilities"]),
                "removed": rejected(model, params)}  # fmt: skip

    def describe_model(self, model: State, params: Params) -> dict[str, str]:
        """The components and those removed, each with its ICLabel class."""
        proba = np.asarray(model["probabilities"])
        names = component_names(proba.shape[0])
        best = proba.argmax(axis=1)
        drop = rejected(model, params)
        removed = ", ".join(f"{names[i]} {CLASSES[int(best[i])]} "
                            f"{proba[i, best[i]]:.2f}" for i in drop)  # fmt: skip
        count = f"{len(drop)}" + (f" ({removed})" if drop else "")
        return {"components": str(proba.shape[0]), "removed": count}

    @staticmethod
    def classify(x: np.ndarray, info: SignalInfo, weights: np.ndarray) -> np.ndarray:
        """ICLabel probabilities for a decomposition made elsewhere (an EEGLAB
        file's, ``meegxer.core.eeglab_ica``; reached through the registry)."""
        return iclabel(x, info, weights)

    def transform(
        self, block: Block, model: State, state: State | None, params: Params
    ) -> TransformResult:
        channels = model["channels"]
        assert isinstance(channels, list)
        idx = [block.info.ch_labels.index(str(lb)) for lb in channels]
        weights = np.asarray(model["weights"])
        # weights take uV, so on data in volts they give the activations in volts
        sources = weights @ block.data[idx]
        rails = {"ics": Block(sources, component_info(model, block.info),
                              block.sample_index, block.timestamp)}  # fmt: skip
        drop = rejected(model, params)
        if not drop:
            return TransformResult(block, {}, (), rails)
        winv = np.asarray(model["winv"])[:, drop]
        data = block.data.copy()
        data[idx] -= winv @ sources[drop]
        return TransformResult(
            Block(data, block.info, block.sample_index, block.timestamp,
                  block.bypassed), {}, (), rails
        )  # fmt: skip


# the ICs rail must be a spatial filter of the strip's input to this precision
# (relative RMS of what the least-squares unmixing leaves unexplained)
EXACT = 1e-5
# singular values of the input below this fraction of the largest are rank
# loss in the unmixing's solve: only an exact dependence (an average reference
# computed in double precision), not one a file's single-precision samples
# leave at about 1e-7, which still tells the channels apart
SOLVE_TOL = 1e-12


def unmixing(x: np.ndarray, a: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """``W`` and ``b`` with ``a = W x + b`` over the samples (least squares:
    the decomposition's own unmixing where ``x`` has full rank, the one of
    least norm where it has not), and the relative RMS of what they leave
    unexplained."""
    from scipy.linalg import lstsq

    xm, am = x.mean(axis=1, keepdims=True), a.mean(axis=1, keepdims=True)
    solution, *_ = lstsq((x - xm).T, (a - am).T, cond=SOLVE_TOL)
    w = np.asarray(solution).T
    b = (am - w @ xm)[:, 0]
    residual = a - (w @ x + b[:, None])
    scale = float(np.sqrt(np.mean((a - am) ** 2))) or 1.0
    return w, b, float(np.sqrt(np.mean(residual**2))) / scale


class RemoveComponents(Processor):
    """Removes the chosen components of the ICs rail's decomposition (see the
    module doc)."""

    manifest: ClassVar[Manifest] = stream_manifest(
        "meegxer.nodes.remove_components",
        "0.1.0",
        [
            {"name": "components", "type": "string", "default": "",
             "primary": True,
             "description": "The components to remove, comma-separated, "
                            "numbered from 1 as the ICs rail and EEGLAB number "
                            "them (2, 5 or IC02, IC05; empty: none)"},
        ],
        description="Remove chosen ICA components from the signal (EEGLAB's "
                    "pop_subcomp), with the decomposition of the ICs rail: an "
                    "EEGLAB file's own or an ICA strip's.",
        live_params=["components"],
        requires_fit=True,
        # a decomposition may take any channel (EEGLAB's icachansind: the EOG
        # too); those outside it pass through
        channel_types=list(CHANNEL_TYPES),
        rail_inputs=[{"name": "ics", "type": "signal", "rail": "ics",
                      "space": "component"}],
        input_space="sensor",  # electrodes only (spec 0.2.22)
    )  # fmt: skip

    def fit(self, calibration: Block, params: Params) -> State:
        raise ValueError("Remove components needs the ICs rail: an input file "
                         "with an ICA decomposition, or an ICA strip, before "
                         "it")  # fmt: skip

    def fit_rails(
        self, calibration: Block, params: Params, rails: Mapping[str, RailInput]
    ) -> State:
        ics = rails.get("ics")
        if not isinstance(ics, Block) or ics.info.n_channels == 0:
            return self.fit(calibration, params)
        x, a = calibration.data, ics.data
        if a.shape[1] != x.shape[1] or a.shape[1] <= x.shape[0]:
            raise ValueError(f"Remove components: {a.shape[1]} samples of the "
                             f"ICs rail for {x.shape[0]} channels; it needs "
                             "more")  # fmt: skip
        w, b, left = unmixing(x, a)
        if left > EXACT:
            raise ValueError(
                "Remove components: the ICs rail is not a spatial filter of this "
                f"strip's input ({left:.1e} of it unexplained): a strip between "
                "the rail's writer and this one changed the signal over time "
                "(a filter, resampling) or left out channels the decomposition "
                "uses, or the ICA strip before it removed components itself "
                "(turn its classes off to choose them here). Put Remove "
                "components right after the input or ICA strip that writes the "
                "ICs rail."
            )
        norms = np.sqrt((w**2).sum(axis=0))
        inside = np.flatnonzero(norms > norms.max() * RANK_TOL)
        labels = calibration.info.ch_labels
        weights = w[:, inside]
        parse_components(params["components"], weights.shape[0])  # checked here
        return {
            "channels": [labels[i] for i in inside],
            "weights": weights,
            "offset": b,
            "winv": np.linalg.pinv(weights),  # EEGLAB's icawinv
            "components": list(ics.info.ch_labels),
        }

    def describe_model(self, model: State, params: Params) -> dict[str, str]:
        names = [str(n) for n in model["components"]]  # type: ignore[union-attr]
        drop = parse_components(params["components"], len(names))
        return {"components": str(len(names)),
                "channels": str(len(model["channels"])),  # type: ignore[arg-type]
                "removed": ", ".join(names[k] for k in drop) or "none"}  # fmt: skip

    def transform(
        self, block: Block, model: State, state: State | None, params: Params
    ) -> TransformResult:
        weights = np.asarray(model["weights"])
        drop = parse_components(params["components"], weights.shape[0])
        if not drop:
            return TransformResult(block, {})
        channels = model["channels"]
        assert isinstance(channels, list)
        idx = [block.info.ch_labels.index(str(lb)) for lb in channels]
        # the components of this strip's input (EEGLAB: icaact of the data now)
        sources = weights[drop] @ block.data[idx] + np.asarray(model["offset"])[
            drop, None]  # fmt: skip
        data = block.data.copy()
        data[idx] -= np.asarray(model["winv"])[:, drop] @ sources
        return TransformResult(
            Block(data, block.info, block.sample_index, block.timestamp,
                  block.bypassed), {}
        )  # fmt: skip

    def transform_rails(
        self,
        block: Block,
        model: State,
        state: State | None,
        params: Params,
        rails: Mapping[str, RailInput],
    ) -> TransformResult:
        return self.transform(block, model, state, params)
