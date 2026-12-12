"""The user guide's strip reference (``tools/strip_reference.py``, M12.8)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]


def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "strip_reference", ROOT / "tools" / "strip_reference.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_every_builtin_strip_has_one_entry() -> None:
    module = tool()
    manifests = module.builtin_manifests()
    text = module.render(manifests)
    names = [line.split("`")[1] for line in text.splitlines()
             if line.startswith("`") and " · " in line]  # fmt: skip
    assert sorted(names) == sorted(m["name"] for m in manifests)
    assert module.listed(text) == {m["name"] for m in manifests}


def test_an_entry_shows_the_window_s_names_units_and_references() -> None:
    module = tool()
    text = module.render()
    entry = text.split("#### Smooth\n", 1)[1].split("\n#### ", 1)[0]
    assert "`meegxer.nodes.smooth` · Live and offline." in entry
    assert "| Method (`method`) | Moving average |" in entry
    assert "| Window length (`window`) | 0.1 s | from 0.001 s |" in entry
    assert "[doi:10.1021/ac60214a047](https://doi.org/10.1021/ac60214a047)" in entry
    # an offline variant sits under the strip that picks it
    notch = text.split("#### Notch\n", 1)[1].split("\n#### ", 1)[0]
    assert "##### Notch (zero-phase)" in notch
    # seconds the window shows in ms are shown in ms
    assert "| Trial start (`tmin`) | -200 ms |" in text


def test_a_pipe_in_a_description_does_not_break_its_table() -> None:
    module = tool()
    assert module._cell("a | b\nc") == "a \\| b c"
