"""The SSVEP → keypress demo; kept for old instructions. Use
``meegxer demo ssvep OUT_DIR`` (``meegxer.core.demos``), which this calls."""

from __future__ import annotations

import sys

from meegxer.cli import app

if __name__ == "__main__":
    app(["demo", "ssvep", *sys.argv[1:]])
