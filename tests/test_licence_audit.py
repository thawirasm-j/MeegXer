"""The dependency licence audit (M12.10, docs/LICENSES.md): every package
MeegXer installs has a known, GPL-3.0-compatible licence, and the table in
docs/LICENSES.md is current. A new dependency fails here until its licence
is looked at (tools/licence_audit.py --write)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]


def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "licence_audit", ROOT / "tools" / "licence_audit.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_every_dependency_has_a_gpl_compatible_licence() -> None:
    rows, problems = tool().audit()
    assert len(rows) > 50  # the closure was walked
    assert problems == []


def test_the_table_in_docs_is_current() -> None:
    module = tool()
    rows, _ = module.audit()
    assert module.written() == module.table(rows), (
        "docs/LICENSES.md is out of date: uv run python tools/licence_audit.py --write"
    )


def test_licence_expressions() -> None:
    module = tool()
    assert module.compatible("MIT")
    assert module.compatible("LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only")
    assert module.compatible("MPL-2.0 AND MIT")
    assert not module.compatible("GPL-2.0-only")
    assert not module.compatible("MIT AND GPL-2.0-only")
    assert module.spdx("BSD (3-clause)") == "BSD-3-Clause"
    assert module.spdx("Proprietary") is None
    assert module.spdx("LicenseRef-Commercial") is None


def test_the_closure_follows_extras(tmp_path: Path) -> None:
    lock = tmp_path / "uv.lock"
    lock.write_text(
        "\n".join(
            f'[[package]]\nname = "{name}"\n{deps}\n'
            for name, deps in [
                ("meegxer", 'dependencies = [{ name = "meegxer-core" }]'),
                ("meegxer-cli", ""), ("meegxer-gui", ""), ("meegxer-nodes", ""),
                ("meegxer-plugins", ""),
                ("meegxer-core", 'dependencies = [{ name = "a", extra = ["x"] }]'),
                ("a", 'dependencies = [{ name = "b" }]\n'
                      '[package.optional-dependencies]\nx = [{ name = "c" }]'),
                ("b", ""), ("c", ""),
            ]
        ),
        encoding="utf-8",
    )  # fmt: skip
    assert tool().closure(lock) == ["a", "b", "c"]
