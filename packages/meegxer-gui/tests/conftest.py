import faulthandler
import os
import socket
import subprocess
import sys
from collections.abc import Iterator

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_STATUS = pytest.StashKey[int]()


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    session.config.stash[_STATUS] = int(exitstatus)


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config: pytest.Config) -> None:
    """Leave with pytest's status once every result is reported, without
    Python freeing the Qt objects (``os._exit``, as ``pyqtgraph.exit()``
    does: "a variety of bugs in PyQt and PySide that cause crashes on
    exit"). Left to interpreter exit, the windows the tests made are freed
    in no set order, some after the application, and one's destructor could
    crash the process after every test passed (CI: exit 139 on Linux, 1 on
    Windows). The atexit callbacks are skipped too: one of them freeing a
    window crashed the same way (a plugin a test left running reads EOF on
    its stdin and exits). On Windows ``os._exit`` still detaches every DLL,
    running Qt's global destructors under the live windows, so the process
    is ended with ``TerminateProcess``, which does not."""
    status = config.stash.get(_STATUS, None)
    if status is None:
        return
    sys.stderr.write(f"conftest: leaving with pytest's status {status}\n")
    sys.stdout.flush()
    sys.stderr.flush()
    faulthandler.enable()  # pytest's own was switched off before this hook
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
        kernel32.TerminateProcess.restype = wintypes.BOOL
        kernel32.TerminateProcess(kernel32.GetCurrentProcess(), status)
        sys.stderr.write(
            f"conftest: TerminateProcess failed ({ctypes.get_last_error()})\n"
        )
        sys.stderr.flush()
    os._exit(status)


_OWN_PROCESS = "MEEGXER_TEST_OWN_PROCESS"  # set in the child running it


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "own_process: runs in a fresh pytest process (no other test's windows)",
    )


@pytest.hookimpl(tryfirst=True)
def pytest_pyfunc_call(pyfuncitem: pytest.Function) -> bool | None:
    """A test marked ``own_process`` runs in a fresh pytest process. The
    tests that restyle the whole application (``qapp.setStyleSheet``) need
    it: Qt repolishes every widget alive, and the windows earlier tests
    left (never freed: freeing them under their Python wrappers crashed)
    reached 35,000 widgets, so on a slow Windows runner one such test went
    past the 120 s timeout (CI on PR #300; rc1's known issue on the lab
    PC). In a process of its own it restyles only its own windows."""
    if pyfuncitem.get_closest_marker("own_process") is None or os.environ.get(
        _OWN_PROCESS
    ):
        return None
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
         pyfuncitem.nodeid],
        cwd=pyfuncitem.config.rootpath,
        env={**os.environ, _OWN_PROCESS: "1"},
        capture_output=True,
        text=True,
        check=False,
    )  # fmt: skip
    if result.returncode != 0:
        pytest.fail(
            f"in its own process (exit {result.returncode}):\n"
            f"{result.stdout[-6000:]}\n{result.stderr[-3000:]}",
            pytrace=False,
        )
    return True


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
