import re
import sys
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest

from meegxer.core.block import Block, SignalInfo
from meegxer.core.manifest import SPEC_VERSION, SpecVersionWarning
from meegxer.core.stage import Stage, signal_fingerprint
from meegxer.plugins.adapter import plugin_class, probe_manifest
from meegxer.plugins.worker import (
    ContainerLauncher,
    LocalLauncher,
    PluginCrashed,
    PluginError,
    PluginTimeout,
    PluginWorker,
)

INFO = SignalInfo(("Fz", "Cz"), 100.0)
DATA = np.random.default_rng(0).standard_normal((2, 400)) * 1e-5
BLOCK = Block(DATA, INFO, 0, 0.0)
FP = signal_fingerprint(INFO)


def test_local_plugins_need_explicit_permission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("MEEGXER_ALLOW_UNSANDBOXED", raising=False)
    with pytest.raises(PermissionError, match="unsandboxed"):
        LocalLauncher(("python", "x.py")).command("n")
    monkeypatch.setenv("MEEGXER_ALLOW_UNSANDBOXED", "1")
    assert LocalLauncher(("python", "x.py")).command("n") == ["python", "x.py"]


def test_container_command_is_locked_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")
    cmd = ContainerLauncher("lab/plugin:1", engine="podman", cpus=2).command("w1")
    assert cmd[:2] == ["podman", "run"] and cmd[-1] == "lab/plugin:1"
    joined = " ".join(cmd)
    for flag in ("--network none", "--read-only", "--cap-drop ALL", "--rm", "-i",
                 "--security-opt no-new-privileges", "--pids-limit", "--memory",
                 "--cpus 2"):  # fmt: skip
        assert flag in joined


def test_handshake_and_errors(plugin: Callable[..., LocalLauncher]) -> None:
    worker = PluginWorker(plugin("ema"), timeout=10)
    manifest = worker.start()
    assert manifest["name"] == "test.ema" and worker.sdk.startswith("meegxer-python/")
    bad = worker.raw_exchange({"type": "nonsense"})
    assert bad.type == "error" and bad.header["error"] == "bad_request"
    with pytest.raises(PluginError, match="plugin_error"):
        worker.request(
            {"type": "transform", "params": {}, "info": {}}
        )  # missing fields
    worker.close()
    assert worker.last_exit_code == 0 and not worker.alive


def test_crash_is_survived_with_host_held_state(
    plugin: Callable[..., LocalLauncher], tmp_path: Path
) -> None:
    marker = tmp_path / "crash"
    launcher = plugin("ema", CRASH_MARKER=str(marker))
    cls = plugin_class(
        probe_manifest(launcher), launcher, worker_options={"backoff": 0}
    )
    one_pass = Stage(cls()).transform(BLOCK, FP).block
    stage = Stage(cls())
    first = stage.transform(BLOCK.slice(0, 200), FP).block
    marker.touch()  # the next transform crashes the process
    second = stage.transform(BLOCK.slice(200, 400), FP).block
    assert isinstance(first, Block) and isinstance(second, Block)
    assert isinstance(one_pass, Block)
    joined = np.hstack([first.data, second.data])
    np.testing.assert_allclose(joined, one_pass.data, rtol=1e-6, atol=1e-12)
    processor = stage.processor
    assert processor.worker.restarts == 1  # type: ignore[attr-defined]
    processor.close()


def test_hang_times_out_and_restarts(
    plugin: Callable[..., LocalLauncher], tmp_path: Path
) -> None:
    marker = tmp_path / "hang"
    launcher = plugin("ema", HANG_MARKER=str(marker))
    cls = plugin_class(probe_manifest(launcher), launcher,
                       worker_options={"timeout": 1.0, "backoff": 0})  # fmt: skip
    stage = Stage(cls())
    stage.transform(BLOCK.slice(0, 100), FP)
    marker.touch()
    out = stage.transform(BLOCK.slice(100, 200), FP).block  # times out, retried
    assert isinstance(out, Block) and out.n_samples == 100
    stage.processor.close()


def test_retries_are_bounded(
    plugin: Callable[..., LocalLauncher], tmp_path: Path
) -> None:
    launcher = plugin("ema", HANG_MARKER=str(tmp_path / "hang"))
    worker = PluginWorker(launcher, timeout=0.5, max_restarts=1, backoff=0)
    worker.start()
    (tmp_path / "hang").touch()
    header = {
        "type": "transform", "params": {"alpha": 0.1}, "info": {}, "sample_index": 0,
        "timestamp": 0.0, "model_id": None, "state": None,
    }  # fmt: skip
    data = {"data": DATA[:, :10].astype(np.float32)}
    # first attempt hangs (marker consumed), the retry succeeds
    assert worker.request(header, data).type == "result"
    worker.close()


def test_stdout_pollution_is_a_protocol_error(
    plugin: Callable[..., LocalLauncher],
) -> None:
    launcher = plugin("printer")
    cls = plugin_class(probe_manifest(launcher), launcher,
                       worker_options={"max_restarts": 0})  # fmt: skip
    with pytest.raises(PluginError, match=r"protocol error|magic"):
        Stage(cls()).transform(BLOCK, FP)


def test_dead_worker_reports_crash() -> None:
    # a process that exits at once with an error (no "false" on Windows)
    dies = (sys.executable, "-c", "raise SystemExit(1)")
    worker = PluginWorker(LocalLauncher(dies, allow=True), max_restarts=0)
    with pytest.raises(PluginCrashed):
        worker.start()
    with pytest.raises((PluginCrashed, PluginTimeout)):
        worker.request({"type": "transform"})


def test_the_handshake_checks_the_spec_versions_both_ways(
    plugin: Callable[..., LocalLauncher],
) -> None:
    """plugin-protocol.md, hello (spec 0.2.24): the host refuses a plugin that
    speaks a newer series, naming it; the plugin refuses a host of an older
    series than its own; the host records the version the plugin speaks."""
    worker = PluginWorker(plugin("speaks", SPEAKS="2.0.0"), timeout=10)
    host = re.escape(SPEC_VERSION)
    with pytest.raises(PluginError, match=rf"refused the handshake: .*2\.0\.0.*{host}"):
        worker.start()  # the SDK refuses the older host
    lenient = plugin("speaks", SPEAKS="2.0.0", LENIENT="1")
    worker = PluginWorker(lenient, timeout=10)
    with pytest.raises(PluginError, match=r"plugin test\.speaks .*spec 2\.0\.0, newer"):
        worker.start()  # the host refuses the newer plugin
    assert not worker.alive

    worker = PluginWorker(plugin("speaks", SPEAKS="0.2.18"), timeout=10)
    with pytest.warns(SpecVersionWarning, match=r"0\.2\.18, deprecated"):
        worker.start()  # an older series still read (0.2.x under 1.x)
    assert worker.spec_version == "0.2.18"
    refused = worker.raw_exchange({"type": "hello", "spec_version": "0.1.9"})
    assert refused.type == "error"
    assert refused.header["error"] == "unsupported_version"
    assert "update MeegXer" in refused.header["message"]
    worker.close()


def test_a_field_newer_than_the_plugin_is_not_sent() -> None:
    """Signal info's ``filters`` (0.2.19) goes only to plugins that speak it."""
    from meegxer.core.block import SignalInfo
    from meegxer.plugins.adapter import _info_dict

    info = SignalInfo(("Fz",), 250.0, filters=(("highpass", 1.0, 0.0),))
    assert "filters" not in _info_dict(info, "0.2.18")
    assert _info_dict(info, "0.2.19")["filters"]
    assert _info_dict(info)["filters"]  # the host's own version
