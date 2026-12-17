"""Acceptance test 5, step A8 (docs/dev/TESTING.md): a containerized plugin in
the GUI. Inserted while the chain runs, the chain restarts and the signal
flows through it; Stop and Start again give no errors. Needs the reference
image (``MEEGXER_TEST_IMAGES``); the nightly Windows job runs it."""

from __future__ import annotations

import os
import socket
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication

IMAGE = "meegxer/example-average-reference:0.1.0"
NODE = "examples.average_reference"

pytestmark = pytest.mark.skipif(
    IMAGE not in os.environ.get("MEEGXER_TEST_IMAGES", "").split(","),
    reason=f"set MEEGXER_TEST_IMAGES to include {IMAGE} (built with Docker)",
)


@pytest.fixture
def plugin_daemon(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """A daemon whose plugin index (its own) holds the image, as after
    ``meegxer-plugin add IMAGE``."""
    from meegxer.gui.connection import spawn_daemon
    from meegxer.plugins.index import add_image

    monkeypatch.setenv("MEEGXER_PLUGIN_INDEX", str(tmp_path / "plugins.json"))
    add_image(IMAGE)
    socks = [socket.socket(), socket.socket()]  # both bound: distinct ports
    for s in socks:
        s.bind(("127.0.0.1", 0))
    control, display = (f"tcp://127.0.0.1:{s.getsockname()[1]}" for s in socks)
    for s in socks:
        s.close()
    proc = spawn_daemon(control, display)
    yield control
    proc.terminate()
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        proc.kill()


def wait_for(qapp: QApplication, what: Any, seconds: float) -> None:
    end = time.monotonic() + seconds
    while not what():
        assert time.monotonic() < end, "timed out"
        qapp.processEvents()
        time.sleep(0.05)


def test_a_plugin_strip_inserted_while_running_carries_the_signal(
    qapp: QApplication, plugin_daemon: str
) -> None:
    from meegxer.gui.connection import DaemonLink
    from meegxer.gui.main_window import MainWindow

    win = MainWindow(DaemonLink(plugin_daemon))
    try:
        win.show()
        if win.doc.mode != "live":
            win.toggle_mode()
        win.change_source("meegxer.core.synthetic")
        assert NODE in win.doc.manifests  # listed, as under Add strip
        win.start()
        assert win.running

        def samples() -> int:
            return int(win.call("status").get("samples") or 0)

        wait_for(qapp, lambda: samples() > 0, 30)
        win.insert_strip(len(win.doc.strips), NODE)  # while running
        strip = next(s for s in win.doc.strips if s.node == NODE)
        log = win.logbox.toPlainText()
        assert "Restarting to apply the change" in log
        assert win.running

        def through_plugin() -> bool:
            status = win.call("status")
            node = next(
                (n for n in status.get("nodes", []) if n["id"] == strip.id), None
            )
            return (
                bool(status.get("running"))
                and node is not None
                and (status.get("samples") or 0) > 0
            )

        wait_for(qapp, through_plugin, 60)  # the container starts
        before = samples()
        wait_for(qapp, lambda: samples() > before, 30)  # and keeps flowing
        assert not win.call("status").get("errors")

        win.select(strip.id)  # click its strip, change nothing
        win.stop()
        assert not win.running
        win.start()
        assert win.running
        wait_for(qapp, lambda: samples() > 0 and through_plugin(), 60)
        status = win.call("status")
        assert not status.get("errors"), status.get("errors")
        win.stop()
        assert "error" not in win.logbox.toPlainText().lower()
    finally:
        win.close()
