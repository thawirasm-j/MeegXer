"""Sphinx configuration for the MeegXer user guide (``docs/``).

Built with Sphinx, MyST (the guide's pages stay Markdown) and the PyData
theme (decided 2026-12-11, ``docs/ROADMAP.md`` M12.8):
``uv sync --all-packages --group docs``, then
``uv run sphinx-build -W --keep-going docs docs/_build/html``.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parent
ROOT = DOCS.parent
GITHUB = "https://github.com/thawirasm-j/MeegXer/blob/main/"

project = "MeegXer"
author = "MeegXer contributors"
copyright = "MeegXer contributors, GPL-3.0-or-later"

extensions = ["myst_parser", "sphinx_copybutton", "sphinx.ext.autodoc"]
source_suffix = {".md": "markdown"}
root_doc = "index"
myst_enable_extensions = ["colon_fence", "deflist", "attrs_inline"]
myst_heading_anchors = 3

# What is not a page of the guide: the process documents (for whoever works on
# MeegXer itself), one-time notes and stored results.
exclude_patterns = [
    "_build",
    "HANDOFF.md",
    "results",
    "REVIEW.md",
    "RELEASING.md",
    "ROADMAP.md",
    "SPEC_FREEZE.md",
    "TESTING.md",
    "USABILITY.md",
    "WORKPLAN.md",
]

html_theme = "pydata_sphinx_theme"
html_title = "MeegXer"
html_logo = "_static/meegxer.svg"
html_favicon = "_static/meegxer.svg"
html_static_path = ["_static"]
html_show_sourcelink = False
html_theme_options = {
    "github_url": "https://github.com/thawirasm-j/MeegXer",
    "navbar_align": "left",
    "show_toc_level": 2,
    "use_edit_page_button": True,
}
html_context = {
    "github_user": "thawirasm-j",
    "github_repo": "MeegXer",
    "github_version": "main",
    "doc_path": "docs",
}

# The Python API reference (api.md): the signatures as written, not every
# type alias spelled out
autodoc_typehints = "signature"
autodoc_member_order = "bysource"
# the spec's JSON examples elide with "..." (not JSON): shown unhighlighted
suppress_warnings = ["misc.highlighting_failure"]

# The specification, from the repository's spec/ folder (spec/README.md is its
# index): copied into docs/spec/ at each build, links to its JSON Schemas
# pointed at GitHub. Generated, not committed (.gitignore).
SPECS = ["README", "pipeline", "session", "manifest", "plugin-protocol",
         "bids-derivatives", "control-api", "display-protocol"]  # fmt: skip


def _write_specs() -> None:
    out = DOCS / "spec"
    out.mkdir(exist_ok=True)
    for name in SPECS:
        text = (ROOT / "spec" / f"{name}.md").read_text(encoding="utf-8")
        text = re.sub(r"\]\(([\w.-]+\.json)\)", rf"]({GITHUB}spec/\1)", text)
        if name == "README":
            text += "\n```{toctree}\n:hidden:\n\n" + "\n".join(SPECS[1:]) + "\n```\n"
        (out / f"{name}.md").write_text(text, encoding="utf-8")


def _write_strips() -> None:
    """The strip reference (strips.md), from the installed strips' manifests
    (``tools/strip_reference.py``)."""
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import strip_reference
    finally:
        sys.path.pop(0)
    (DOCS / "strips.md").write_text(strip_reference.render(), encoding="utf-8")


def setup(app: Any) -> None:
    _write_specs()
    _write_strips()
