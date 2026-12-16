from typing import Any

import pytest

from meegxer.core.control import manifest_to_dict
from meegxer.core.graph import Graph
from meegxer.core.registry import Registry
from meegxer.gui.pipeline_doc import OFFLINE_VARIANTS, PipelineDoc, tap_id


@pytest.fixture
def doc() -> PipelineDoc:
    registry = Registry.from_entry_points()
    d = PipelineDoc(
        [manifest_to_dict(registry.get(n).manifest) for n in registry.names()]
    )
    d.set_source("meegxer.core.synthetic")
    d.insert(1, "meegxer.nodes.iir_filter")
    d.insert(2, "meegxer.nodes.notch")
    return d


def test_chain_edits_keep_the_input_first(doc: PipelineDoc) -> None:
    assert [s.id for s in doc.strips] == ["input", "iirfilter1", "notch1"]
    doc.move("notch1", 1)
    assert [s.id for s in doc.strips] == ["input", "notch1", "iirfilter1"]
    doc.move("notch1", 3)
    assert [s.id for s in doc.strips] == ["input", "iirfilter1", "notch1"]
    doc.insert(0, "meegxer.nodes.notch")  # cannot go before the input
    assert doc.strips[1].id == "notch2"
    with pytest.raises(ValueError):
        doc.move("input", 2)
    with pytest.raises(ValueError):
        doc.remove("input")
    with pytest.raises(ValueError):
        doc.insert(1, "meegxer.core.synthetic")


def test_mode_comes_from_the_input(doc: PipelineDoc) -> None:
    modes = [doc.mode]
    assert not doc.mode_is_fixed()
    doc.set_source("meegxer.core.file")
    modes.append(doc.mode)
    doc.set_source("meegxer.core.lsl_in")
    modes.append(doc.mode)
    assert modes == ["live", "offline", "live"] and doc.mode_is_fixed()
    doc.input_mode = "offline"
    assert str(doc.mode) == "live"  # LSL is always live


def test_strict_compatibility_with_the_adaptable_band_pass(doc: PipelineDoc) -> None:
    zero = doc.insert(3, "meegxer.nodes.iir_filter_zerophase")
    out = doc.insert(4, "meegxer.core.lsl_out")
    assert doc.incompatibility(zero) == "Offline only"
    assert doc.incompatibility(doc.get("iirfilter1")) is None
    doc.get("iirfilter1").params["phase"] = "zero"
    assert doc.incompatibility(doc.get("iirfilter1")) == "Zero-phase needs offline"
    doc.input_mode = "offline"
    assert doc.incompatibility(zero) is None
    assert doc.incompatibility(doc.get("iirfilter1")) is None
    assert doc.incompatibility(out) == "Live only"
    assert any("lsl" in p for p in doc.problems())


def test_the_menu_offers_one_strip_per_filter(doc: PipelineDoc) -> None:
    """The zero-phase and analytic variants are what a strip's phase or method
    picks offline: not offered, still loaded from a pipeline that names them;
    the notch's zero-phase phase and the envelope's analytic method are
    flagged live as the filters' zero phase is."""
    offered = {m["name"] for m in doc.nodes_for_palette()}
    assert not offered & OFFLINE_VARIANTS
    main = {"meegxer.nodes.fir_filter", "meegxer.nodes.iir_filter",
            "meegxer.nodes.notch", "meegxer.nodes.hilbert_envelope"}  # fmt: skip
    assert main <= offered
    assert set(doc.manifests) >= OFFLINE_VARIANTS  # a pipeline may name them
    notch = doc.insert(3, "meegxer.nodes.notch")
    envelope = doc.insert(4, "meegxer.nodes.hilbert_envelope")
    assert notch.params.get("phase", "causal") == "causal"
    assert doc.incompatibility(notch) is None
    notch.params["phase"] = "zero"
    assert doc.incompatibility(notch) == "Zero-phase needs offline"
    envelope.params["method"] = "analytic"
    assert doc.incompatibility(envelope) == "Analytic signal needs offline"
    doc.input_mode = "offline"
    assert doc.incompatibility(notch) is None
    assert doc.incompatibility(envelope) is None


def test_taps_follow_input_and_processors(doc: PipelineDoc) -> None:
    doc.insert(3, "meegxer.core.lsl_out")
    pipeline = doc.to_pipeline()
    ids = [n["id"] for n in pipeline["nodes"]]
    assert ids == [
        "input",
        tap_id("input"),
        "iirfilter1",
        tap_id("iirfilter1"),
        "notch1",
        tap_id("notch1"),
        "lslout1",
    ]
    saved = doc.to_pipeline(taps=False)
    assert all(n["node"] != "meegxer.core.probe" for n in saved["nodes"])
    again = PipelineDoc(list(doc.manifests.values()))
    again.load_pipeline(pipeline)
    assert [s.id for s in again.strips] == [s.id for s in doc.strips]


@pytest.mark.parametrize("data", [[1, 2], "x", {"nodes": "abc"}, {"nodes": [1]}])
def test_opening_a_json_file_that_is_not_a_pipeline_is_refused(
    doc: PipelineDoc, data: object
) -> None:
    before = [s.id for s in doc.strips]
    with pytest.raises(ValueError, match="not a pipeline"):
        doc.load_pipeline(data)  # type: ignore[arg-type]
    assert [s.id for s in doc.strips] == before


def test_strip_shows_crucial_or_picked_params(doc: PipelineDoc) -> None:
    hp = doc.get("iirfilter1")
    hp.params["kind"] = "highpass"
    assert doc.shown_params(hp, advanced=False) == ["kind", "low"]
    hp.strip_params = ["order", "phase"]
    assert doc.shown_params(hp, advanced=True) == ["order", "phase"]
    assert doc.shown_params(hp, advanced=False) == ["kind", "low"]
    assert doc.format_param(hp, "low") == "1 Hz"
    hp.strip_params = ["gone", "order"]  # renamed since (D3): dropped, not shown
    assert doc.shown_params(hp, advanced=True) == ["order"]
    hp.strip_params = ["gone"]
    assert doc.shown_params(hp, advanced=True) == ["kind", "low"]


def test_feature_strips_branch_off_untapped_and_build_a_graph(doc: PipelineDoc) -> None:
    from meegxer.core.graph import Graph

    psd = doc.insert(3, "meegxer.nodes.band_power")
    tsv = doc.insert(4, "meegxer.core.feature_tsv")
    tsv.params["path"] = "bands.tsv"
    reref = doc.insert(5, "meegxer.nodes.rereference")
    assert psd.id not in {s.id for s in doc.tappable()}
    graph = Graph.from_dict(doc.to_pipeline(), Registry.from_entry_points())
    inputs = {node.id: node.input for node in graph.nodes}
    assert inputs[tsv.id] == psd.id
    assert inputs[reref.id] == "notch1"  # the signal chain goes on


def test_synthetic_input_runs_forever_live_and_needs_a_duration_offline(
    doc: PipelineDoc,
) -> None:
    assert doc.source is not None
    assert doc.source.params["duration"] == 0.0  # the GUI's default: endless
    assert doc.problems() == []
    doc.input_mode = "offline"
    assert any("runs forever" in p for p in doc.problems())
    doc.source.params["duration"] = 30.0
    assert doc.problems() == []
    # an opened pipeline keeps the node's own default (60 s) when it omits it
    doc.load_pipeline({"nodes": [{"id": "input", "node": "meegxer.core.synthetic"}]})
    assert doc.source.params["duration"] == 60.0


def test_strips_that_need_positions_list_the_channels_without_them(
    doc: PipelineDoc,
) -> None:
    channels = [
        {"label": "Fp1", "type": "eeg", "bad": False, "position": None},
        {"label": "Cz", "type": "eeg", "bad": False, "position": [0, 0, 0.1]},
        {"label": "O1", "type": "eeg", "bad": True, "position": None},
        {"label": "VEOG", "type": "eog", "bad": False, "position": None},
    ]
    assert doc.missing_positions(channels) == {}  # no strip needs them yet
    doc.insert(3, "meegxer.nodes.ica")
    assert doc.missing_positions(channels) == {"ica1": ["Fp1"]}
    doc.get("ica1").channel_types = ["eeg", "eog"]
    assert doc.missing_positions(channels) == {"ica1": ["Fp1", "VEOG"]}


def test_groups_and_what_each_strip_reads_from(doc: PipelineDoc) -> None:
    """Feature extraction inserted between re-reference and ICA forks off after
    re-reference; ICA still reads from re-reference (one lane, forks drawn)."""
    for node in ["meegxer.nodes.rereference", "meegxer.nodes.band_power",
                 "meegxer.core.lsl_features_out", "meegxer.nodes.ica",
                 "meegxer.core.lsl_out"]:  # fmt: skip
        doc.insert(len(doc.strips), node)
    groups = {s.id: doc.group(s) for s in doc.strips}
    assert groups == {
        "input": "input", "iirfilter1": "preprocess", "notch1": "preprocess",
        "rereferenc1": "preprocess", "bandpower1": "features",
        "lslfeature1": "output", "ica1": "preprocess", "lslout1": "output",
    }  # fmt: skip
    reads = {s.id: doc.input_of(s) for s in doc.strips}
    assert reads["bandpower1"] == "rereferenc1"
    assert reads["lslfeature1"] == "bandpower1"
    assert reads["ica1"] == "rereferenc1"  # the main line continues
    assert reads["lslout1"] == "ica1"
    assert reads["input"] is None
    # and the pipeline the core builds agrees
    from meegxer.core.graph import Graph

    graph = Graph.from_dict(doc.to_pipeline(taps=False), Registry.from_entry_points())
    for strip in doc.strips[1:]:
        assert graph[strip.id].input == reads[strip.id], strip.id


def test_tap_delays_add_up_along_each_tap_path(doc: PipelineDoc) -> None:
    """Live legend estimate: computing time of the strips before a tap plus any
    declared built-in delay, relative to the input tap."""
    timing = {"input": 0.3, "iirfilter1": 0.5, "notch1": 0.25}
    delays = doc.tap_delays(timing, 500.0)
    assert delays["input"] == 0.0
    assert delays["iirfilter1"] == pytest.approx(0.5)
    assert delays["notch1"] == pytest.approx(0.75)
    doc.manifest(doc.get("iirfilter1"))["latency_samples"] = 50  # look-ahead
    assert doc.tap_delays(timing, 500.0)["notch1"] == pytest.approx(100.75)


def test_a_pipeline_saved_with_old_node_names_loads(doc: PipelineDoc) -> None:
    saved = doc.to_pipeline(taps=False)
    for entry in saved["nodes"]:
        entry["node"] = entry["node"].replace("meegxer.nodes.", "meegxer.sterile.")
    doc.load_pipeline(saved)
    assert [s.node for s in doc.strips][1:] == [
        "meegxer.nodes.iir_filter",
        "meegxer.nodes.notch",
    ]


def test_scripts_and_plugins_are_grouped_as_custom(doc: PipelineDoc) -> None:
    script = {**doc.manifest("meegxer.nodes.notch"), "name": "script.notch",
              "origin": "custom"}  # fmt: skip
    feature = {**doc.manifest("meegxer.nodes.band_power"), "name": "lab.bp",
               "origin": "plugin"}  # fmt: skip
    doc.set_manifests([*doc.manifests.values(), script, feature])
    assert doc.group_label("meegxer.nodes.notch") == "Preprocessing"
    assert doc.group_label("script.notch") == "Custom preprocessing"
    assert doc.group_label("lab.bp") == "Custom feature extraction"
    assert not doc.is_custom("meegxer.nodes.notch")


def test_the_add_strip_menu_is_grouped_by_category(doc: PipelineDoc) -> None:
    script = {**doc.manifest("meegxer.nodes.notch"), "name": "script.notch",
              "origin": "custom", "category": "filters"}  # fmt: skip
    plugin = {**doc.manifest("meegxer.nodes.band_power"), "name": "lab.bp",
              "origin": "plugin", "category": "my-measures"}  # fmt: skip
    loose = {**doc.manifest("meegxer.nodes.notch"), "name": "script.loose",
             "origin": "custom", "category": ""}  # fmt: skip
    doc.set_manifests([*doc.manifests.values(), script, plugin, loose])
    epochs_script = {**doc.manifest("meegxer.nodes.epochs"), "name": "script.ep",
                     "origin": "custom", "category": "epochs"}  # fmt: skip
    # an epochs script (process_epochs) with no category: it reads the epochs
    # rail, as Review epochs does (a Windows check put it under Feature
    # extraction > Other, D2)
    reads_epochs = {**doc.manifest("meegxer.core.epoch_review"), "name": "script.rej",
                    "origin": "custom", "category": ""}  # fmt: skip
    doc.set_manifests([*doc.manifests.values(), epochs_script, reads_epochs])
    sections = dict(doc.palette_sections())
    assert list(sections) == ["Preprocessing", "Epochs", "Feature extraction",
                              "Output"]  # fmt: skip
    pre = dict(sections["Preprocessing"])
    assert list(pre) == ["Filters", "Channels & reference", "Marking & review",
                         "Artifact removal", "Transforms", "Basic operations",
                         "Other"]  # fmt: skip
    # in the order strips usually run, the user's after the built-ins
    n = "meegxer.nodes."
    assert pre["Filters"] == [f"{n}fir_filter", f"{n}iir_filter", f"{n}notch",
                              "script.notch"]  # fmt: skip
    assert pre["Channels & reference"] == [
        f"{n}pick_channels",
        f"{n}rereference",
        f"{n}channel_maths",
        f"{n}interpolate_bads",
        f"{n}csd",
    ]
    assert pre["Marking & review"][-2:] == ["meegxer.core.review",
                                            "meegxer.core.reject_segments"]  # fmt: skip
    assert pre["Transforms"] == [f"{n}resample", f"{n}hilbert_envelope"]
    assert pre["Basic operations"] == [
        f"{n}maths",
        f"{n}smooth",
        f"{n}detrend",
        f"{n}normalize",
        f"{n}derivative",
        f"{n}threshold",
    ]
    assert pre["Other"] == ["script.loose"]  # no category: last
    # Epochs: listed in the section itself, from any group
    assert sections["Epochs"] == [("", [f"{n}epochs", "meegxer.core.epoch_review",
                                        "script.ep", "script.rej"])]  # fmt: skip
    assert not any("script.rej" in names for _, names in
                   dict(sections["Feature extraction"]).items())  # fmt: skip
    features = dict(sections["Feature extraction"])
    assert list(features) == [
        "Spectral",
        "Connectivity & complexity",
        "Decoding & BCI",
        "My measures",
    ]  # unknown: after
    assert features["Spectral"][-1] == f"{n}morlet"
    review = doc.insert(len(doc.strips), "meegxer.core.epoch_review")
    assert doc.writes_events(review)  # still, though listed under Epochs
    out = dict(sections["Output"])
    assert list(out) == ["Files", "BIDS derivatives", "Streams", "Actions"]
    assert all("bids" in name for name in out["BIDS derivatives"])
    assert not any("bids" in name for name in out["Files"])
    for _, submenus in sections.items():  # every built-in output says what it does
        for _, names in submenus:
            for name in names:
                if doc.group(name) == "output":
                    assert doc.manifest(name).get("description"), name
    assert doc.mark("script.notch") == "✎" and doc.mark("lab.bp") == "⬡"
    assert doc.mark("meegxer.nodes.notch") == ""


def test_a_node_can_process_more_than_eeg_by_default(doc: PipelineDoc) -> None:
    strip = doc.insert(len(doc.strips), "meegxer.nodes.eog_regression")
    assert doc.default_types(strip) == ["eeg", "eog"]
    assert doc.processed_types(strip) == ["eeg", "eog"]
    assert "channel_types" not in doc.to_pipeline(taps=False)["nodes"][-1]  # default
    strip.channel_types = ["eeg"]  # narrower than the node's default: saved
    assert doc.to_pipeline(taps=False)["nodes"][-1]["channel_types"] == ["eeg"]


def test_rails_start_at_feature_strips_one_lane_each(doc: PipelineDoc) -> None:
    """docs/RAILS.md: each feature strip starts a named rail on its own lane, the
    earliest highest, and feature and output strips sit below the signal."""
    psd = doc.insert(len(doc.strips), "meegxer.nodes.psd")
    tsv = doc.insert(len(doc.strips), "meegxer.core.feature_tsv")
    bp = doc.insert(len(doc.strips), "meegxer.nodes.band_power")
    bp2 = doc.insert(len(doc.strips), "meegxer.nodes.band_power")
    lsl = doc.insert(len(doc.strips), "meegxer.core.lsl_features_out")
    doc.set_input(lsl.id, bp.id)  # reads the first band power, past the second
    rails, needs = doc.rails()
    assert needs == {}
    by = {r.producer: r for r in rails}
    assert (by[psd.id].label, by[psd.id].readers, by[psd.id].lane) == (
        "PSD", [tsv.id], 2)  # fmt: skip
    assert by[bp.id].label == "Band power" and by[bp.id].readers == [lsl.id]
    assert by[bp.id].lane == 1
    assert by[bp2.id].label == "Band power·2" and by[bp2.id].readers == []
    assert by[bp2.id].lane == 0
    assert doc.rail_lanes() == 3
    assert [doc.lowered(s) for s in (doc.strips[1], psd, tsv, lsl)] == [
        False, True, True, True]  # fmt: skip
    assert doc.reads_signal(psd) and not doc.reads_signal(tsv)


def test_events_rail_comes_from_the_input_and_csp_needs_it(doc: PipelineDoc) -> None:
    csp = doc.insert(len(doc.strips), "meegxer.nodes.csp")
    rails, needs = doc.rails()
    assert needs == {csp.id: "Events"}
    assert doc.rail_lanes() == 2  # CSP's own features rail, a row for Events
    doc.input_events = 12
    rails, needs = doc.rails()
    events = next(r for r in rails if r.kind == "events")
    assert (events.producer, events.readers, needs) == ("input", [csp.id], {})


def test_a_review_starts_the_events_rail_or_adds_to_it(doc: PipelineDoc) -> None:
    """Labels are events: a strip writing events starts the Events rail when
    the input has none, and adds to it when it has."""
    early = doc.insert(len(doc.strips), "meegxer.nodes.csp")  # before any events
    amp = doc.insert(len(doc.strips), "meegxer.nodes.detect_amplitude")
    rev = doc.insert(len(doc.strips), "meegxer.core.review")
    rej = doc.insert(len(doc.strips), "meegxer.core.reject_segments")
    late = doc.insert(len(doc.strips), "meegxer.nodes.csp")
    rails, needs = doc.rails()
    events = next(r for r in rails if r.kind == "events")
    assert (events.producer, events.writers) == (amp.id, [rev.id, rej.id])
    # Reject segments both reads the rail (what to cut) and adds to it (boundaries)
    assert events.readers == [rej.id, late.id] and needs == {early.id: "Events"}
    doc.input_events = 3  # the recording's own events: the input starts it
    rails, needs = doc.rails()
    events = next(r for r in rails if r.kind == "events")
    assert (events.producer, events.writers) == ("input", [amp.id, rev.id, rej.id])
    assert events.readers == [early.id, rej.id, late.id] and needs == {}


def test_a_live_lsl_input_with_markers_starts_the_events_rail(
    doc: PipelineDoc,
) -> None:
    doc.set_source("meegxer.core.lsl_in")
    csp = doc.insert(len(doc.strips), "meegxer.nodes.csp")
    assert doc.rails()[1] == {csp.id: "Events"}
    assert doc.source is not None
    doc.source.params["marker_stream"] = "PsychoPy markers"
    rails, needs = doc.rails()
    events = next(r for r in rails if r.kind == "events")
    assert (events.readers, needs) == ([csp.id], {})


def test_rail_ports_draw_their_rails_and_readers() -> None:
    """Spec 0.2.17: an extra output starts a rail named by its port; later
    strips reading that rail draw from it; one with no earlier writer needs it."""
    registry = Registry.from_entry_points()
    base = [manifest_to_dict(registry.get(n).manifest) for n in registry.names()]

    def node(name: str, inputs: list[Any], outputs: list[Any]) -> dict[str, Any]:
        return {"spec_version": "1.0.0", "name": name, "version": "0.1.0",
                "type": "stream", "role": "processor", "params": [],
                "inputs": [{"name": "in", "type": "signal"}, *inputs],
                "outputs": [{"name": "out", "type": "signal"}, *outputs]}  # fmt: skip

    ics = {"name": "ics", "type": "signal", "rail": "ics", "space": "component"}
    doc = PipelineDoc([*base, node("lab.ica", [], [ics]), node("lab.rej", [ics], [])])
    doc.set_source("meegxer.core.synthetic")
    early = doc.insert(1, "lab.rej")
    ica = doc.insert(2, "lab.ica")
    rej = doc.insert(3, "lab.rej")
    rails, needs = doc.rails()
    rail = next(r for r in rails if r.kind == "signal")
    assert (rail.id, rail.label, rail.producer, rail.readers) == (
        f"{ica.id}:ics", "ICs", ica.id, [rej.id])  # fmt: skip
    assert needs == {early.id: "ICs"}


def test_a_spectrum_can_read_the_ics_rail(doc: PipelineDoc) -> None:
    """Spec 0.2.18: a signal strip may take a rail output (the ICs) as its input;
    it is saved as ``input: "ica1:ics"``, drawn as a reader of the ICs rail, and
    no longer pulls from the signal line."""
    ica = doc.insert(len(doc.strips), "meegxer.nodes.ica")
    psd = doc.insert(len(doc.strips), "meegxer.nodes.psd")
    assert doc.rail_choices(psd) == [f"{ica.id}:ics"]
    assert doc.choice_label(f"{ica.id}:ics") == "ICs (ICA + ICLabel)"
    assert doc.input_of(psd) == ica.id and doc.reads_signal(psd)  # the default
    doc.set_input(psd.id, f"{ica.id}:ics")
    assert not doc.reads_signal(psd)
    rails, _ = doc.rails()
    ics = next(r for r in rails if r.id == f"{ica.id}:ics")
    assert (ics.label, ics.kind, ics.readers) == ("ICs", "signal", [psd.id])
    entry = next(e for e in doc.to_pipeline()["nodes"] if e["id"] == psd.id)
    assert entry["input"] == f"{ica.id}:ics"
    graph = Graph.from_dict(doc.to_pipeline(), Registry.from_entry_points())
    assert graph[psd.id].input_port == "ics"
    doc.remove(ica.id)
    assert doc.get(psd.id).input == ""


def test_a_chosen_input_is_saved_loaded_and_dropped_with_its_strip(
    doc: PipelineDoc,
) -> None:
    bp = doc.insert(len(doc.strips), "meegxer.nodes.band_power")
    psd = doc.insert(len(doc.strips), "meegxer.nodes.psd")
    tsv = doc.insert(len(doc.strips), "meegxer.core.feature_tsv")
    tsv.params["path"] = "features.tsv"
    assert doc.input_choices(tsv) == [psd.id, bp.id]
    assert doc.input_of(tsv) == psd.id  # nearest by default
    doc.set_input(tsv.id, bp.id)
    entry = next(e for e in doc.to_pipeline()["nodes"] if e["id"] == tsv.id)
    assert entry["input"] == bp.id
    graph = Graph.from_dict(doc.to_pipeline(), Registry.from_entry_points())
    assert {n.id: n.input for n in graph.nodes}[tsv.id] == bp.id
    other = PipelineDoc(list(doc.manifests.values()))
    other.load_pipeline(doc.to_pipeline())
    assert other.get(tsv.id).input == bp.id
    with pytest.raises(ValueError, match="cannot read"):
        doc.set_input(tsv.id, doc.strips[1].id)  # a signal strip
    doc.remove(bp.id)
    assert doc.get(tsv.id).input == "" and doc.input_of(tsv) == psd.id


def test_an_epochs_writer_saves_the_rail_it_reads(doc: PipelineDoc) -> None:
    """The GUI shows an output reading the epochs rail when no strip's main
    output fits; the saved pipeline names that rail, since the core's default
    input takes main outputs only (so the pipeline runs as shown)."""
    epochs = doc.insert(len(doc.strips), "meegxer.nodes.epochs")
    writer = doc.insert(len(doc.strips), "meegxer.core.epochs_writer")
    writer.params["path"] = "out-epo.fif"
    assert doc.input_of(writer) == f"{epochs.id}:epochs"
    saved = {n["id"]: n for n in doc.to_pipeline()["nodes"]}
    assert saved[writer.id]["input"] == f"{epochs.id}:epochs"
    assert "input" not in saved[epochs.id]  # the chain's own default
    Graph.from_dict(doc.to_pipeline(), Registry.from_entry_points())  # it builds


def test_a_file_parameter_shows_its_name(doc: PipelineDoc) -> None:
    source = doc.set_source("meegxer.core.file", {"path": "C:\\data\\sub-01\\rec.set"})
    assert doc.format_param(source, "path") == "rec.set"
    source.params["path"] = ""
    assert doc.format_param(source, "path") == "not chosen"


def test_a_files_ics_rail_starts_at_the_input_and_ends_at_ica(
    doc: PipelineDoc,
) -> None:
    """M10.6: an EEGLAB file with a decomposition starts the ICs rail at the
    Input strip (describe_source's carries); an ICA strip after it rewrites
    it: the file's rail ends there and the ICA's starts on the same row."""
    doc.set_source("meegxer.core.file")
    psd = doc.insert(len(doc.strips), "meegxer.nodes.psd")
    assert "input:ics" not in doc.rail_choices(psd)  # the file carries none
    assert not any(n["node"] == "meegxer.core.probe" and n["input"] == "input:ics"
                   for n in doc.to_pipeline()["nodes"])  # fmt: skip
    doc.input_rails = ("ics",)  # a .set with icaweights
    assert doc.rail_choices(psd) == ["input:ics"]
    psd.input = "input:ics"
    rails, _ = doc.rails()
    files = next(r for r in rails if r.id == "input:ics")
    assert files.producer == "input" and files.readers == [psd.id] and not files.ends
    assert "input:ics" in doc.rail_taps() and doc.tap_kind("input:ics") == "rail"
    ica = doc.insert(len(doc.strips) - 1, "meegxer.nodes.ica")
    rails, _ = doc.rails()
    files = next(r for r in rails if r.id == "input:ics")
    assert files.ends == ica.id  # rewritten there
    own = next(r for r in rails if r.id == f"{ica.id}:ics")
    assert own.follows == files.id and own.lane == files.lane  # its row goes on
    assert doc.rail_lanes() == 1 + max(r.lane for r in rails if r.id != own.id)
    assert doc.rail_choices(psd)[:2] == [f"{ica.id}:ics", "input:ics"]  # nearest
    # electrode-only strips (spec 0.2.22: sensor space) are not offered the ICs
    reref = doc.insert(len(doc.strips), "meegxer.nodes.rereference")
    writer = doc.insert(len(doc.strips), "meegxer.core.ica_writer")
    assert doc.rail_choices(reref) == [] and doc.rail_choices(writer) == []


def test_a_classifier_reads_a_feature_strip(doc: PipelineDoc) -> None:
    """Spec 0.2.23: the LDA strip takes Features: it reads the nearest feature
    strip (CSP), or another one under *Reads*, and starts its own rail."""
    csp = doc.insert(len(doc.strips), "meegxer.nodes.csp")
    bp = doc.insert(len(doc.strips), "meegxer.nodes.band_power")
    lda = doc.insert(len(doc.strips), "meegxer.nodes.lda")
    assert doc.input_of(lda) == bp.id
    assert doc.input_choices(lda) == [bp.id, csp.id]
    labels = [doc.choice_label(c) for c in doc.input_choices(lda)]
    assert labels == ["Band power", "CSP"]
    doc.set_input(lda.id, csp.id)
    rails, missing = doc.rails()
    by_id = {r.id: r for r in rails}
    assert by_id[csp.id].readers == [lda.id] and by_id[lda.id].label == "LDA"
    assert missing[lda.id] == "Events"  # it learns from labelled trials
    doc.input_events = 40  # the recording has its cues
    rails, missing = doc.rails()
    events = next(r for r in rails if r.id == "events")
    assert lda.id in events.readers and lda.id in events.writers  # pred_ events
    assert lda.id not in missing
    graph = Graph.from_dict(doc.to_pipeline(), Registry.from_entry_points())
    assert graph[lda.id].input == csp.id


def test_ssvep_adds_to_events_only_with_its_detections(doc: PipelineDoc) -> None:
    ssvep = doc.insert(len(doc.strips), "meegxer.nodes.ssvep_cca")
    assert not doc.writes_events(ssvep)
    ssvep.params["detections"] = True
    assert doc.writes_events(ssvep)


def test_the_keyboard_reads_the_events_rail(doc: PipelineDoc) -> None:
    """An action sink acts on the Events rail (SSVEP's detections), so the
    chain draws it reading that rail, not pulling from the signal."""
    ssvep = doc.insert(len(doc.strips), "meegxer.nodes.ssvep_cca")
    ssvep.params["detections"] = True
    keys = doc.insert(len(doc.strips), "meegxer.nodes.keyboard")
    assert not doc.reads_signal(keys)
    rails, missing = doc.rails()
    events = next(r for r in rails if r.id == "events")
    assert events.producer == ssvep.id and keys.id in events.readers
    assert keys.id not in missing
    ssvep.params["detections"] = False  # nothing writes events: it needs some
    assert doc.rails()[1][keys.id] == "Events"


def test_empty_settings_say_what_they_mean(doc: PipelineDoc) -> None:
    epochs = doc.insert(1, "meegxer.nodes.epochs")
    assert doc.format_param(epochs, "events") == "every event"
    doc.set_source("meegxer.core.bids")
    assert doc.format_param(doc.strips[0], "subject") == "every subject"
    assert doc.input_missing() == "choose the BIDS dataset folder on the Input strip"
    assert doc.problems()[0] == doc.input_missing()
    doc.strips[0].params["root"] = "/data/ds"
    assert doc.input_missing() is None


def test_the_input_summary() -> None:
    from meegxer.gui.main_window import input_summary

    info = {"channels": [{}] * 32, "sfreq": 250.0, "duration_s": 120.4}
    assert input_summary(info) == "32 ch · 250 Hz · 2:00"
    assert input_summary({**info, "duration_s": 3725}) == "32 ch · 250 Hz · 1:02:05"
    assert input_summary(None) == ""


def test_a_pipeline_keeps_its_name_and_description(doc: PipelineDoc) -> None:
    """Opening a pipeline and saving it again kept only its nodes: its
    ``name`` and ``description`` were lost (docs/dev/SPEC_FREEZE.md, bugs)."""
    saved = doc.to_pipeline()
    assert "name" not in saved and "description" not in saved  # none: none written
    doc.load_pipeline({**saved, "name": "ERP study",
                       "description": "Band-pass, epochs, ERPs"})  # fmt: skip
    again = doc.to_pipeline()
    assert again["name"] == "ERP study"
    assert again["description"] == "Band-pass, epochs, ERPs"
    doc.load_pipeline(saved)  # another file: its own (none), not the last one's
    assert "name" not in doc.to_pipeline()
