import importlib.util
import io
import sys
from pathlib import Path
from types import ModuleType

import numpy as np
import pytest

from meegxer.plugins.wire import (
    WireError,
    encode,
    read_message,
    tree_from_wire,
    tree_to_wire,
)

SDK = Path(__file__).resolve().parents[1] / "sdk" / "python" / "meegxer_plugin.py"


def sdk() -> ModuleType:
    spec = importlib.util.spec_from_file_location("meegxer_plugin", SDK)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ARRAYS: dict[str, np.ndarray] = {
    "data": np.arange(12, dtype=np.float32).reshape(3, 4),
    "zi": np.linspace(0, 1, 8).reshape(2, 2, 2),
    "count": np.array([1, 2, 3], dtype=np.int64),
    "mask": np.array([True, False]),
}


def test_host_and_sdk_frames_interoperate() -> None:
    frame = encode({"type": "transform", "id": 4}, ARRAYS)
    header, arrays = sdk().read_frame(io.BytesIO(frame))
    assert header == {"type": "transform", "id": 4}
    for name, arr in ARRAYS.items():
        np.testing.assert_array_equal(arrays[name], arr)
        assert arrays[name].dtype == arr.dtype

    buffer = io.BytesIO()
    sdk().write_frame(buffer, {"type": "result", "id": 4}, ARRAYS)
    msg = read_message(io.BytesIO(buffer.getvalue()))
    assert msg.header == {"type": "result", "id": 4}
    for name, arr in ARRAYS.items():
        np.testing.assert_array_equal(msg.arrays[name], arr)
        assert msg.arrays[name].dtype == arr.dtype


def test_trees_round_trip_through_both_implementations() -> None:
    tree = {"zi": np.ones((2, 3)), "n": 5, "nan": float("nan"), "inf": float("-inf"),
            "nested": [np.zeros(2), {"label": "x"}]}  # fmt: skip
    arrays: dict[str, np.ndarray] = {}
    wire = tree_to_wire(tree, arrays, "s")
    assert wire["nan"] == {"mxfloat": "nan"} and wire["zi"] == {"mxarray": "s0"}
    via_sdk = sdk().from_wire(wire, arrays)  # what a Python plugin sees
    np.testing.assert_array_equal(via_sdk["zi"], tree["zi"])
    assert np.isnan(via_sdk["nan"]) and via_sdk["nested"][1] == {"label": "x"}
    restored = tree_from_wire(wire, arrays)
    np.testing.assert_array_equal(restored["zi"], tree["zi"])
    assert np.isnan(restored["nan"]) and restored["inf"] == float("-inf")
    assert restored["nested"][1] == {"label": "x"}


def test_malformed_frames_are_rejected() -> None:
    with pytest.raises(WireError, match="magic"):
        read_message(io.BytesIO(b"oops" + bytes(20)))
    with pytest.raises(EOFError):
        read_message(io.BytesIO(encode({"type": "x"}, ARRAYS)[:30]))
    with pytest.raises(EOFError):
        read_message(io.BytesIO(b""))
    with pytest.raises(WireError, match="dtype"):
        encode({"type": "x"}, {"c": np.array([1 + 2j])})
    with pytest.raises(WireError, match="missing array"):
        tree_from_wire({"mxarray": "nope"}, {})


@pytest.mark.skipif(sys.platform == "win32", reason="a POSIX shell (images run Linux)")
def test_the_python_sdk_writes_to_the_protocol_descriptor(tmp_path: Path) -> None:
    """With ``MEEGXER_PROTOCOL_FD`` set, the SDK writes its replies there, so
    bytes a library prints to stdout go to the log instead of the protocol
    (spec: plugin-protocol.md). It wrote to stdout regardless
    (docs/dev/SPEC_FREEZE.md, bugs): behind an image's ``exec 3>&1 1>&2`` the
    host got no reply."""
    import os
    import subprocess

    plugin = tmp_path / "noisy.py"
    plugin.write_text(
        "import os\n"
        "from meegxer_plugin import Plugin, run\n"
        "class Noisy(Plugin):\n"
        "    manifest = {'spec_version': '1.0.0', 'name': 'lab.noisy',\n"
        "                'version': '0.1.0', 'type': 'stream', 'role': 'processor',\n"
        "                'inputs': [{'name': 'in', 'type': 'signal'}],\n"
        "                'outputs': [{'name': 'out', 'type': 'signal'}],\n"
        "                'params': []}\n"
        "os.write(1, b'library noise\\n')  # as a C library printing to stdout\n"
        "run(Noisy())\n",
        encoding="utf-8",
    )
    command = f"exec 3>&1 1>&2; exec {sys.executable} {plugin}"
    env = {**os.environ, "PYTHONPATH": str(SDK.parent), "MEEGXER_PROTOCOL_FD": "3"}
    done = subprocess.run(
        ["sh", "-c", command],
        input=encode({"type": "hello", "id": 1, "spec_version": "1.0.0"}, {})
        + encode({"type": "shutdown", "id": 2}, {}),
        capture_output=True, env=env, timeout=60, check=True,
    )  # fmt: skip
    stream = io.BytesIO(done.stdout)  # the replies, and nothing else
    assert read_message(stream).header["manifest"]["name"] == "lab.noisy"
    assert read_message(stream).header == {"type": "ok", "id": 2}
    assert b"library noise" in done.stderr


def test_the_sdks_speak_the_host_s_spec_version() -> None:
    """Both SDKs ship with the host and speak its spec version (hello), so the
    freeze restamps them with it (docs/dev/SPEC_FREEZE.md, B3)."""
    import re

    from meegxer.core.manifest import SPEC_VERSION
    from meegxer.plugins import _sdk

    assert _sdk.SPEC_VERSION == SPEC_VERSION
    octave = SDK.parents[1] / "octave" / "meegxer_plugin_run.m"
    found = re.search(r'^  v = "([0-9.]+)";', octave.read_text(), re.M)
    assert found and found.group(1) == SPEC_VERSION
    # the SDK id the hello reply carries names that version too
    assert f"meegxer-python/{SPEC_VERSION}" == _sdk.SDK
    assert '"meegxer-octave/" MX_SPEC_VERSION()' in octave.read_text()
