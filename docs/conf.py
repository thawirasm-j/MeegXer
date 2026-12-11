"""Sphinx configuration for the MeegXer user guide (``docs/``).

Built with Sphinx, MyST (the guide's pages stay Markdown) and the PyData
theme (decided 2026-12-11, ``docs/ROADMAP.md`` M12.8):
``uv run --group docs sphinx-build -W docs docs/_build/html``.
"""

from __future__ import annotations

project = "MeegXer"
author = "MeegXer contributors"
copyright = "MeegXer contributors, GPL-3.0-or-later"

extensions = ["myst_parser", "sphinx_copybutton"]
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
