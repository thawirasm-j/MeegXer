"""``meegxer-gui``: connect to the daemon (starting one if none answers) and open
the mixer window. Flags win over the settings (``meegxer.core.settings``)."""

from __future__ import annotations

import argparse
import json
import platform
import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from meegxer.core import settings as core_settings
from meegxer.core.control import DEFAULT_DISPLAY
from meegxer.gui.connection import DaemonLink, daemon_running, spawn_daemon
from meegxer.gui.shortcut import (
    APP_ID,
    icon_path,
    relaunch_details,
    set_window_relaunch,
)


def plain_numbers() -> None:
    """Numbers in Latin digits with a decimal point, whatever the system's
    regional format, as pipelines and the strips' own fields write them:
    Qt's number fields (QSpinBox, QDoubleSpinBox) format with the default
    QLocale, so on a Windows set to Thai with native digits they showed 2
    in Thai digits (an Arabic or Persian format the same; a German one
    ``8,0``), beside strip fields showing ``2``. Called before any widget
    exists (each takes the default locale when made)."""
    from PySide6.QtCore import QLocale

    QLocale.setDefault(QLocale.c())  # C: Latin digits, ".", no group separators


def taskbar_identity(system: str | None = None) -> bool:
    """On Windows, MeegXer's own AppUserModelID for this process, so the
    taskbar shows its window as MeegXer, with its icon, rather than in
    ``pythonw.exe``'s group (Python's icon). Before any window exists.
    Returns whether it was set."""
    if (system or platform.system()) != "Windows":
        return False
    import ctypes

    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return False
    result = windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    return bool(result == 0)  # S_OK


def taskbar_relaunch(window: QWidget, system: str | None = None) -> bool:
    """On Windows, the window says how the taskbar starts MeegXer again (the
    shortcuts' command and icon, its name and AppUserModelID), so a pin of it
    stays after the window closes: without these, a window with its own
    AppUserModelID was pinned only while it was open. Returns whether they
    were set."""
    if (system or platform.system()) != "Windows":
        return False
    try:
        set_window_relaunch(int(window.winId()), relaunch_details("Windows"))
    except OSError as exc:  # the pin is a convenience: never stop the window
        print(f"meegxer-gui: the taskbar pin details were not set: {exc}",
              file=sys.stderr)  # fmt: skip
        return False
    return True


def start_engine(connect: str, display: str) -> bool:
    """Start the processing engine (the daemon): once more if it stopped at
    once (a stray interruption, beta B23); else say why in one line, in a
    dialog too (a shortcut has no console). False: it did not start."""
    try:
        spawn_daemon(connect, display)
        return True
    except (RuntimeError, TimeoutError) as exc:
        print(f"meegxer-gui: {exc}; starting it once more", flush=True)
    try:
        spawn_daemon(connect, display)
        return True
    except (RuntimeError, TimeoutError, OSError) as exc:
        message = (f"MeegXer could not start its processing engine: {exc}. "
                   "Open MeegXer again; if it happens again, run "
                   f"`meegxer daemon --control {connect}` in a terminal to see "
                   "why.")  # fmt: skip
    print(f"meegxer-gui: {message}", file=sys.stderr, flush=True)
    QMessageBox.critical(None, "MeegXer", message)
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="meegxer-gui", description=__doc__)
    parser.add_argument(
        "--connect", help="daemon control endpoint (default: the setting)"
    )
    parser.add_argument(
        "--display",
        default=DEFAULT_DISPLAY,
        help="display endpoint for a daemon started by the GUI",
    )
    parser.add_argument(
        "--theme",
        help="dark, light, high-contrast-dark, high-contrast-light, system, or a "
        "theme JSON file (default: the setting)",
    )
    parser.add_argument("--pipeline", type=Path, help="pipeline JSON to open")
    parser.add_argument(
        "--start", action="store_true", help="start (or run offline) right away"
    )
    parser.add_argument(
        "--create-shortcut",
        action="store_true",
        help="add MeegXer to the Start menu and desktop (Windows), the "
        "application menu (Linux) or ~/Applications (macOS), then exit",
    )
    parser.add_argument(
        "--remove-shortcut",
        action="store_true",
        help="remove those shortcuts, then exit",
    )
    args = parser.parse_args(argv)
    if args.create_shortcut or args.remove_shortcut:
        from meegxer.gui.shortcut import create_shortcuts, remove_shortcuts

        if args.create_shortcut:
            for path in create_shortcuts():
                print(f"meegxer-gui: shortcut {path}")
        else:
            gone = remove_shortcuts()
            print("meegxer-gui: removed " + (", ".join(map(str, gone)) or "nothing"))
        return 0

    settings = core_settings.load_settings()
    connect = args.connect or settings["general"]["daemon"]
    taskbar_identity()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("MeegXer")
    app.setWindowIcon(QIcon(str(icon_path())))
    plain_numbers()
    owns = False
    if not daemon_running(connect):
        print(f"meegxer-gui: starting a daemon on {connect}", flush=True)
        if not start_engine(connect, args.display):
            return 1
        owns = True

    from meegxer.gui.main_window import MainWindow, resolve_theme

    window = MainWindow(
        DaemonLink(connect),
        resolve_theme(args.theme) if args.theme else None,
        owns_daemon=owns,
        settings=settings,
    )
    if args.pipeline is not None:
        window.doc.load_pipeline(json.loads(args.pipeline.read_text(encoding="utf-8")))
        window._default_taps()
        window.refresh_chain()
    window.show()
    taskbar_relaunch(window)
    if args.start:
        window.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
