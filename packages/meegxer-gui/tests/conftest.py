import os
import socket
import subprocess
from collections.abc import Iterator

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def free_endpoints(n: int) -> list[str]:
    """n distinct free ports: all bound at once, since one bound and closed
    after another can come back the same (a daemon given one port for both
    its control and display sockets exits)."""
    socks = [socket.socket() for _ in range(n)]
    try:
        for s in socks:
            s.bind(("127.0.0.1", 0))
        return [f"tcp://127.0.0.1:{s.getsockname()[1]}" for s in socks]
    finally:
        for s in socks:
            s.close()


@pytest.fixture(autouse=True)
def own_config(tmp_path, monkeypatch):
    """Each test (and the daemon it starts) gets empty settings and state, so a
    window never reopens what another test left behind."""
    folder = tmp_path / "config"
    folder.mkdir()
    # no "close while running?" question: a modal box would wait forever offscreen
    (folder / "settings.json").write_text(
        '{"general": {"confirm_quit_running": false}}', encoding="utf-8"
    )
    monkeypatch.setenv("MEEGXER_CONFIG_DIR", str(folder))
    return folder


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    from meegxer.gui.app import plain_numbers

    app = QApplication.instance() or QApplication([])
    plain_numbers()  # as meegxer-gui does
    yield app


@pytest.fixture
def daemon() -> Iterator[tuple[str, subprocess.Popen[bytes]]]:
    from meegxer.gui.connection import spawn_daemon

    control, display = free_endpoints(2)
    proc = spawn_daemon(control, display)
    yield control, proc
    proc.terminate()
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        proc.kill()
