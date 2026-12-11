"""Render the README's screenshot of the window, in the dark and light themes.

``uv run python tools/readme_screenshot.py [OUT_DIR]`` (default
``docs/images``) writes ``window-dark.png`` and ``window-light.png``: the demo
recording (``tools/gui_screenshot.py``'s, 32 channels with target and standard
events) run offline through a high-pass, a notch and an average reference,
the re-reference's tap Main and the Input compared with it in the spectrum
(the notch took the 50 Hz line, the alpha peak stays, with its head plot),
and the band power's rail above the chain. Run it again for each release so the README
shows the window as it is. Uses a throwaway config folder and its own daemon.
"""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gui_screenshot import demo_recording, free_port, pump
from PySide6.QtWidgets import QApplication

from meegxer.gui.connection import DaemonLink, spawn_daemon
from meegxer.gui.theme import load_theme

CHAIN = [
    ("meegxer.nodes.iir_filter", {"kind": "highpass", "low": 1.0}),
    ("meegxer.nodes.notch", {}),
    ("meegxer.nodes.rereference", {}),
    ("meegxer.nodes.band_power", {}),
]


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/images")
    out.mkdir(parents=True, exist_ok=True)
    control = f"tcp://127.0.0.1:{free_port()}"
    display = f"tcp://127.0.0.1:{free_port()}"
    proc = spawn_daemon(control, display)
    app = QApplication(sys.argv[:1])
    from meegxer.gui.app import plain_numbers

    plain_numbers()
    from meegxer.gui.main_window import MainWindow

    win = MainWindow(DaemonLink(control), load_theme("dark"), owns_daemon=True)
    win.resize(1440, 860)
    win.show()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            rec = demo_recording(Path(tmp) / "demo_raw.fif")
            win.change_source("meegxer.core.file")
            assert win.doc.source is not None
            win.doc.source.params["path"] = str(rec)
            win.doc.input_mode = "offline"
            for sid in [s.id for s in win.doc.strips[1:]]:
                win.remove_strip(sid)
            for node, params in CHAIN:
                win.insert_strip(len(win.doc.strips), node)
                for key, value in params.items():
                    win.change_param(win.doc.strips[-1].id, key, value)
            win.refresh_chain()
            win.start()
            end = time.monotonic() + 120
            while "Offline run done" not in win.logbox.toPlainText():
                if time.monotonic() > end:
                    print(win.logbox.toPlainText(), file=sys.stderr)
                    return 1
                pump(app, 0.3)
            main = win.doc.strips[3].id  # after the average reference
            win.click_tap(main, True)
            win.select(main)
            win.view._set_mode("spectrum")  # the notch took the 50 Hz line
            pump(app, 2.0)
            win.grab().save(str(out / "window-dark.png"))
            win.apply_theme(load_theme("light"))
            pump(app, 1.0)
            win.grab().save(str(out / "window-light.png"))
    finally:
        win.close()
        pump(app, 0.3)
        if proc.poll() is None:
            proc.terminate()
    print(f"wrote {out / 'window-dark.png'} and {out / 'window-light.png'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
