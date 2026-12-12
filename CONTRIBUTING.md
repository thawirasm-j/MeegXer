# Contributing to MeegXer

Thank you for helping. Bug reports, questions, documentation fixes and code are
all welcome. By taking part you agree to follow the
[code of conduct](CODE_OF_CONDUCT.md).

## Reporting bugs and asking for features

Open an issue with the *Bug report* or *Feature request* form. For a bug, the
version, your operating system, the pipeline (or session file) and the steps
that show the problem help most. Security problems go privately, see
[`SECURITY.md`](SECURITY.md); please do not attach recordings of real people.

## Setting up

MeegXer is a [uv](https://docs.astral.sh/uv/) workspace (Python 3.13 or newer;
development uses 3.14):

```
git clone https://github.com/thawirasm-j/MeegXer
cd MeegXer
uv sync --all-packages
uv run meegxer-gui
```

`uv run pre-commit install` runs the checks below on each commit (optional).
Inside the workspace every command runs through `uv run` (`uv run meegxer
nodes`, `uv run meegxer run …`); [`docs/COMMAND_LINE.md`](docs/COMMAND_LINE.md)
lists them.

| Package | Role |
|---|---|
| `packages/meegxer-core` | headless engine, schedulers, I/O, control API, `meegxer.api` (no GUI) |
| `packages/meegxer-nodes` | built-in strips |
| `packages/meegxer-plugins` | plugin runtime, SDKs and reference plugins |
| `packages/meegxer-gui` | PySide6 + pyqtgraph window |
| `packages/meegxer-cli` | the `meegxer` command |
| `packages/meegxer` | the bundle that installs them all |

## Before you open a pull request

Run what CI runs:

```
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run mypy --platform win32
uv run lint-imports
uv run pytest
```

- **One change per pull request**, with tests for it (a fix comes with a test
  that fails without it). Roadmap items keep their IDs (`M9.8`, …) in the title.
- **Fix the cause.** Describe what was wrong and why the change fixes it; keep
  the change to what the fix needs.
- **Match the code around you**: naming, comments and the existing style.
- **Docs and specs move with the code.** A change to a format or protocol
  updates `spec/` (with its version) and the release notes
  (`docs/RELEASE_NOTES.md`).

## Screenshots

`uv run python tools/readme_screenshot.py` renders the README's window images
(`docs/images/`, dark and light) offscreen with its own daemon; run it again
when the window changes. `uv run python tools/gui_screenshot.py OUT_DIR` renders
the window's views offscreen, for checking a change by eye.

## The user guide

The pages in `docs/` are the user guide, built with Sphinx, MyST (pages stay
Markdown) and the PyData theme (`docs/conf.py`; its `exclude_patterns` keep
the process documents out). Build it as CI does, with the workspace installed:

```
uv sync --all-packages --group docs
uv run sphinx-build -W --keep-going docs docs/_build/html
```

Each build writes two parts of the Reference itself (not committed): the strip
reference, `docs/strips.md`, from the installed strips' manifests
(`tools/strip_reference.py`: a strip's entry changes with its manifest), and
`docs/spec/`, the repository's `spec/` pages. The Python API reference
(`docs/api.md`) is read from `meegxer.api`'s docstrings (autodoc).

A new page goes into the toctree of its section (`get-started.md`,
`how-to.md`, `reference.md`, `explanation.md`). The *Docs* workflow builds the
guide on every pull request and publishes it to GitHub Pages from `main` once
Pages is on: Settings → Pages → Source *GitHub Actions*, and the repository
variable `DOCS_PAGES` set to `true`.

## The architecture rules

`CLAUDE.md` lists the rules the design rests on (a headless core that never
waits for the GUI, one node implementation for live and offline runs, plugins as
untrusted code that only emit events, Sterile mode as isolation, a
language-neutral plugin spec). Changing one of them needs a discussion in an
issue first; `docs/DESIGN.md` has the reasons behind each.

## New nodes and plugins

Built-in nodes register in the `meegxer.nodes` entry-point group and implement
the fit/transform contract (`docs/DESIGN.md` §3.3); one that runs live must pass
`meegxer.core.conformance.check_blockwise_equivalence`. Plugins follow
`spec/plugin-protocol.md` and pass `meegxer-plugin check IMAGE`; custom scripts
are described in `docs/CUSTOM_SCRIPTS.md`.

## Licence

MeegXer is licensed under the GNU General Public License v3.0 or later
([`LICENSE`](LICENSE)). Contributions are accepted under the same licence.
