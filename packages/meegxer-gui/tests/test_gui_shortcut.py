"""``meegxer-gui --create-shortcut`` (M11.6): the Start menu and desktop on
Windows, the application menu on Linux, ~/Applications on macOS."""

from __future__ import annotations

import base64
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication

from meegxer.gui import shortcut
from meegxer.gui.app import main


def test_linux_desktop_entry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    made = shortcut.create_shortcuts("Linux", tmp_path)
    entry = tmp_path / ".local/share/applications/meegxer.desktop"
    assert made == [entry]
    text = entry.read_text()
    assert "Name=MeegXer" in text and "not a medical device" in text
    assert f'Exec="{sys.executable}" -m meegxer.gui.app' in text
    assert "Terminal=false" in text
    assert f"Icon={shortcut.icon_path()}" in text and shortcut.icon_path().is_file()
    assert shortcut.remove_shortcuts("Linux", tmp_path) == [entry]
    assert not entry.exists() and shortcut.remove_shortcuts("Linux", tmp_path) == []


def test_macos_app_bundle(tmp_path: Path, qapp: QApplication) -> None:
    [bundle] = shortcut.create_shortcuts("Darwin", tmp_path)
    assert bundle == tmp_path / "Applications/MeegXer.app"
    launcher = bundle / "Contents/MacOS/MeegXer"
    assert f'exec "{sys.executable}" -m meegxer.gui.app' in launcher.read_text()
    if os.name == "posix":  # Windows has no execute bit (chmod: read-only only)
        assert launcher.stat().st_mode & 0o111  # executable
    plist = (bundle / "Contents/Info.plist").read_text()
    assert "<string>MeegXer</string>" in plist
    icns = bundle / "Contents/Resources/meegxer.icns"
    if icns.is_file():  # where this Qt writes .icns (it is drawn, not shipped)
        assert icns.stat().st_size > 1000 and "CFBundleIconFile" in plist
    assert shortcut.remove_shortcuts("Darwin", tmp_path) == [bundle]
    assert not bundle.exists()


def test_windows_start_menu_and_desktop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, qapp: QApplication
) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("MEEGXER_DESKTOP_DIR", str(tmp_path / "Desktop"))
    scripts: list[str] = []

    def run(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        assert cmd[:3] == ["powershell", "-NoProfile", "-EncodedCommand"]
        scripts.append(base64.b64decode(cmd[3]).decode("utf-16-le"))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", run)
    made = shortcut.create_shortcuts("Windows", tmp_path)
    start = tmp_path / "Roaming/Microsoft/Windows/Start Menu/Programs/MeegXer.lnk"
    assert made == [start, tmp_path / "Desktop/MeegXer.lnk"]
    assert len(scripts) == 2 and f"CreateShortcut('{start}')" in scripts[0]
    assert "$s.Arguments = '-m meegxer.gui.app'" in scripts[0]
    assert "WScript.Shell" in scripts[1] and "$s.Save()" in scripts[1]
    from meegxer.core.settings import config_dir

    ico = config_dir() / "meegxer.ico"  # drawn by Qt from the SVG
    assert ico.read_bytes()[:4] == b"\x00\x00\x01\x00"  # an ICO file
    assert f"$s.IconLocation = '{ico},0'" in scripts[0]
    for link, script in zip(made, scripts, strict=True):  # the taskbar's tie
        assert f"[MeegXerAppId]::Set('{link}', '{shortcut.APP_ID}')" in script


def test_the_window_has_meegxer_s_icon(qapp: QApplication) -> None:
    from PySide6.QtGui import QIcon

    icon = QIcon(str(shortcut.icon_path()))
    assert not icon.isNull() and not icon.pixmap(32, 32).isNull()


def test_the_flag_makes_it_and_exits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    made: list[str] = []

    def create() -> list[Path]:
        made.append("x")
        return [tmp_path / "a.desktop"]

    monkeypatch.setattr(shortcut, "create_shortcuts", create)
    assert main(["--create-shortcut"]) == 0  # no window, no daemon
    assert made == ["x"] and "shortcut" in capsys.readouterr().out


def test_windows_taskbar_shows_meegxer_not_python(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On Windows the GUI process takes MeegXer's own AppUserModelID before
    its window exists, so the taskbar groups it as MeegXer with its icon,
    not under pythonw.exe (a Windows check of 0.5.0b4, AH7)."""
    import ctypes
    from types import SimpleNamespace

    from meegxer.gui import app

    given: list[str] = []

    def set_id(app_id: str) -> int:
        given.append(app_id)
        return 0  # S_OK

    shell32 = SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=set_id)
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(shell32=shell32),
                        raising=False)  # fmt: skip
    assert app.taskbar_identity("Windows") and given == [shortcut.APP_ID]
    assert not app.taskbar_identity("Linux") and given == [shortcut.APP_ID]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows shortcuts")
def test_windows_shortcuts_carry_meegxer_s_app_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, qapp: QApplication
) -> None:
    """Real .lnk files (PowerShell, the shell's property store): each carries
    the AppUserModelID the GUI process takes, so the taskbar shows the
    running window with the shortcut's icon, not the pythonw.exe launcher's
    blank one (a Windows check of 0.5.0b4: error 8)."""
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("MEEGXER_DESKTOP_DIR", str(tmp_path / "Desktop"))
    made = shortcut.create_shortcuts("Windows", tmp_path)
    for link in made:
        assert link.is_file()
        script = (f"Add-Type -TypeDefinition @'\n{shortcut.APP_ID_CSHARP}\n'@\n"
                  f"[MeegXerAppId]::Get('{link}')")  # fmt: skip
        out = subprocess.run(shortcut.powershell(script), capture_output=True,
                             text=True, check=True, timeout=60)  # fmt: skip
        assert out.stdout.strip() == shortcut.APP_ID, out.stderr
