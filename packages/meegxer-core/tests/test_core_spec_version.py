"""The spec version gate (spec 0.2.24, ``docs/dev/SPEC_FREEZE.md`` B1): one rule for
manifests, pipelines and sessions; and the freeze (spec 1.0.0)."""

import re
import warnings
from typing import Any

import pytest

from meegxer.core.graph import Graph, GraphError
from meegxer.core.manifest import (
    SPEC_VERSION,
    Manifest,
    ManifestError,
    SpecVersionError,
    SpecVersionWarning,
    check_spec_version,
    gate_spec_version,
)
from meegxer.core.registry import Registry
from meegxer.core.session import SessionError, load_session


def manifest(version: str, **extra: Any) -> dict[str, Any]:
    return {"spec_version": version, "name": "lab.gain", "version": "1.0.0",
            "type": "stream", "inputs": [{"name": "in", "type": "signal"}],
            "outputs": [{"name": "out", "type": "signal"}], **extra}  # fmt: skip


def pipeline(version: str, **extra: Any) -> dict[str, Any]:
    nodes = [{"id": "input", "node": "meegxer.core.file",
              "params": {"path": "rec.fif"}}]  # fmt: skip
    return {"spec_version": version, "nodes": nodes, **extra}


@pytest.fixture(scope="module")
def registry() -> Registry:
    return Registry.from_entry_points()


@pytest.mark.parametrize("found", ["1.0.0", "1.3.2", SPEC_VERSION, "1.99.0"])
def test_the_same_series_is_read_without_a_warning(found: str) -> None:
    assert check_spec_version(found, "the pipeline") is None
    assert check_spec_version("0.2.0", "the pipeline", reader="0.2.24") is None


@pytest.mark.parametrize("found", ["0.2.0", "0.2.24"])
def test_under_1_x_a_0_2_file_loads_with_a_deprecation_warning(found: str) -> None:
    warning = check_spec_version(found, "the pipeline", reader="1.0.0")
    assert warning is not None
    assert f"spec {found}" in warning and "until 2.0" in warning
    with pytest.warns(SpecVersionWarning, match="deprecated since 1.x"):
        gate_spec_version(found, "the pipeline", reader="1.3.0")
    assert check_spec_version("1.7.2", "the pipeline", reader="1.0.0") is None


@pytest.mark.parametrize(
    ("found", "reader"), [("1.0.0", "0.2.24"), ("0.3.0", "0.2.24"), ("2.0.0", "1.4.0")]
)
def test_a_newer_series_is_refused_naming_the_version(found: str, reader: str) -> None:
    match = rf"spec {re.escape(found)}, newer .*update MeegXer"
    with pytest.raises(SpecVersionError, match=match):
        check_spec_version(found, "the pipeline", reader=reader)


@pytest.mark.parametrize(("found", "reader"), [("0.1.4", "0.2.24"), ("0.1.0", "1.0.0")])
def test_an_older_series_no_longer_read_is_refused(found: str, reader: str) -> None:
    with pytest.raises(SpecVersionError, match="no longer reads"):
        check_spec_version(found, "the pipeline", reader=reader)


def test_a_value_that_is_not_a_version_is_left_to_the_schema() -> None:
    assert check_spec_version("0.2", "the pipeline") is None
    assert check_spec_version(None, "the pipeline") is None
    with pytest.raises(ManifestError, match="spec_version"):
        Manifest.from_dict(manifest("1.0"))


def test_manifests_pipelines_and_sessions_refuse_a_newer_series(
    registry: Registry,
) -> None:
    with pytest.raises(
        ManifestError, match=r"manifest lab\.gain was written for spec 2"
    ):
        Manifest.from_dict(manifest("2.0.0"))
    with pytest.raises(GraphError, match=r"the pipeline was written for spec 2\.0\.0"):
        Graph.from_dict(pipeline("2.0.0"), registry)
    with pytest.raises(GraphError, match="newer"):  # not "does not match pattern"
        Graph.from_dict(pipeline("3.1.0"), registry)
    session = {"meegxer_session": "1.0", "spec_version": "2.2.0",
               "pipeline": pipeline("2.2.0")}  # fmt: skip
    with pytest.raises(SessionError, match=r"the session was written for spec 2\.2\.0"):
        load_session(session, registry)


def test_a_schema_error_in_a_newer_file_names_its_version(registry: Registry) -> None:
    """A field this MeegXer does not know yet, in a file for a later version of
    the same series: the error says the file is newer."""
    with pytest.raises(ManifestError, match=r"written for spec 1\.99\.0, newer"):
        Manifest.from_dict(manifest("1.99.0", later_field=True))
    with pytest.raises(GraphError, match=r"written for spec 1\.99\.0, newer"):
        Graph.from_dict(pipeline("1.99.0", later_field=True), registry)
    with pytest.raises(ManifestError) as error:  # the current file: no such note
        Manifest.from_dict(manifest(SPEC_VERSION, later_field=True))
    assert "newer" not in str(error.value)


def test_the_current_version_loads_quietly_and_0_2_with_a_warning(
    registry: Registry,
) -> None:
    """The freeze (spec 1.0.0; 1.1.0 adds to it): files written for 0.2.x still
    load, deprecated until 2.0 (docs/dev/SPEC_FREEZE.md, the deprecation
    policy), and 1.0.0 files quietly."""
    assert SPEC_VERSION == "1.1.0"
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        Manifest.from_dict(manifest("1.0.0"))
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        Manifest.from_dict(manifest(SPEC_VERSION))
        Graph.from_dict(pipeline(SPEC_VERSION), registry)
    with pytest.warns(SpecVersionWarning, match=r"spec 0\.2\.0, deprecated since 1\.x"):
        Manifest.from_dict(manifest("0.2.0"))
    with pytest.warns(SpecVersionWarning, match=r"spec 0\.2\.5, deprecated"):
        graph = Graph.from_dict(pipeline("0.2.5"), registry)
    assert graph.to_dict()["spec_version"] == SPEC_VERSION  # saved again: 1.x
    with pytest.raises(ManifestError, match="no longer reads"):
        Manifest.from_dict(manifest("0.1.0"))


def test_latency_samples_is_deprecated() -> None:
    """D11 (docs/dev/SPEC_FREEZE.md): informational, deprecated at 1.0."""
    with pytest.warns(SpecVersionWarning, match="latency_samples is deprecated"):
        found = Manifest.from_dict(manifest(SPEC_VERSION, latency_samples=4))
    assert found.latency_samples == 4  # still read until 2.0


def test_the_schemas_accept_0_2_and_1_x_only() -> None:
    from meegxer.core.graph import pipeline_schema
    from meegxer.core.manifest import manifest_schema
    from meegxer.core.session import session_schema

    for schema in (manifest_schema(), pipeline_schema(), session_schema()):
        pattern = schema["properties"]["spec_version"]["pattern"]
        for ok in ("0.2.0", "0.2.24", "1.0.0", "1.12.3"):
            assert re.search(pattern, ok), (pattern, ok)
        for bad in ("0.1.0", "0.3.0", "2.0.0", "1.0", "01.0.0"):
            assert not re.search(pattern, bad), (pattern, bad)


def test_a_session_s_version_governs_its_pipeline_s(registry: Registry) -> None:
    session = {"meegxer_session": "1.0", "spec_version": SPEC_VERSION,
               "pipeline": pipeline("0.2.5")}  # fmt: skip
    with pytest.raises(SessionError, match="must be the same"):
        load_session(session, registry)
    del session["spec_version"]  # a session without one: the pipeline's governs
    with pytest.warns(SpecVersionWarning, match="deprecated"):
        load_session(session, registry)


def test_every_built_in_carries_the_host_s_spec_version(registry: Registry) -> None:
    """Built-ins ship with the host, so they are written for its version
    (spec/README.md); the freeze restamps them all at once."""
    stamps = {
        name: registry.get(name).manifest.spec_version for name in registry.names()
    }
    assert stamps and {v for v in stamps.values()} == {SPEC_VERSION}, stamps


def test_x_fields_are_allowed_and_ignored_other_unknown_ones_refused(
    registry: Registry,
) -> None:
    """D1 (docs/dev/SPEC_FREEZE.md, B4): ``x-*`` is an extension space in every
    object the schemas close; any other unknown field is still refused."""
    data = manifest(SPEC_VERSION, **{"x-lab": {"owner": "me"}})
    data["inputs"][0]["x-note"] = "raw EEG"
    data["params"] = [{"name": "gain", "type": "float", "default": 1.0, "x-ui": 3}]
    assert Manifest.from_dict(data).params[0].name == "gain"

    nodes = [{"id": "input", "node": "meegxer.core.file", "x-colour": "red",
              "params": {"path": "rec.fif"}}]  # fmt: skip
    graph = Graph.from_dict(pipeline(SPEC_VERSION, nodes=nodes, **{"x-a": 1}), registry)
    assert "x-colour" not in graph.to_dict()["nodes"][0]  # ignored: not written back
    session = {"meegxer_session": "1.0", "spec_version": SPEC_VERSION,
               "pipeline": pipeline(SPEC_VERSION), "x-lab": "kept out"}  # fmt: skip
    load_session(session, registry)

    with pytest.raises(ManifestError, match="lab"):
        Manifest.from_dict(manifest(SPEC_VERSION, lab=1))
    with pytest.raises(GraphError, match="colour"):
        Graph.from_dict(pipeline(SPEC_VERSION, colour="red"), registry)
    with pytest.raises(SessionError, match="lab"):
        load_session({**session, "lab": 1}, registry)


def test_provenance_environment_and_references_are_closed() -> None:
    """D18 (docs/dev/SPEC_FREEZE.md): the session's last open objects take the
    fields the spec names and ``x-*``; any other field is refused."""
    import jsonschema

    from meegxer.core.session import session_schema

    validator = jsonschema.Draft202012Validator(session_schema())
    provenance = {"image": "lab/gain:1", "x-built-by": "ci"}
    reference = {"citation": "A. Author (2020)", "x-note": "ok"}
    environment = {"python": "3.14.0", "x-host": "lab-pc"}
    node = {"node": "lab.gain", "version": "1.0.0", "provenance": provenance,
            "references": [reference]}  # fmt: skip
    session = {"meegxer_session": "1.0", "spec_version": SPEC_VERSION,
               "pipeline": pipeline(SPEC_VERSION), "nodes": {"gain": node},
               "environment": environment}  # fmt: skip
    assert list(validator.iter_errors(session)) == []
    for where, extra in (
        (provenance, "builder"),
        (reference, "pages"),
        (environment, "hostname"),
    ):
        where[extra] = "x"
        assert [e.message for e in validator.iter_errors(session)], extra
        del where[extra]
