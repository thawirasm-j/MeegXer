"""``meegxer-gui --create-shortcut`` (M11.6): start MeegXer like any other app.

- **Windows:** ``MeegXer.lnk`` in the Start menu (``%APPDATA%\\Microsoft\\Windows\\
  Start Menu\\Programs``) and on the desktop, written by PowerShell's
  ``WScript.Shell`` (no extra package). It runs ``pythonw.exe -m
  meegxer.gui.app`` (no console window).
- **Linux:** ``meegxer.desktop`` in ``$XDG_DATA_HOME/applications`` (default
  ``~/.local/share/applications``): the desktop's application menu.
- **macOS:** ``~/Applications/MeegXer.app``, a small launcher bundle.

Each runs the Python that ran this command, so the shortcut starts the
MeegXer it was made from, with MeegXer's icon (``icons/meegxer.svg``: the
``.desktop`` file names it; Qt draws it as ``meegxer.ico`` in the config
folder for Windows, and as the bundle's ``meegxer.icns`` on macOS where Qt
can write that format). ``--remove-shortcut`` removes them again.
"""

from __future__ import annotations

import base64
import os
import platform
import shutil
import subprocess
import sys
from importlib import resources
from pathlib import Path

NAME = "MeegXer"
COMMENT = (
    "A user-friendly mixer for EEG processing (research software, not a medical device)"
)
MODULE = "meegxer.gui.app"
# Windows' AppUserModelID for MeegXer: the GUI process takes it (meegxer.gui.app)
# and the Start menu shortcut carries it, so the taskbar ties the running
# window to the shortcut: its icon and its relaunch command (a pin)
APP_ID = "io.github.meegxer.MeegXer"
# a shortcut's System.AppUserModel.ID, which WScript.Shell cannot set: through
# the shell's property store (SHGetPropertyStoreFromParsingName, IPropertyStore)
APP_ID_CSHARP = r"""
using System;
using System.Runtime.InteropServices;
public static class MeegXerAppId {
  [StructLayout(LayoutKind.Sequential, Pack = 4)]
  public struct PropKey { public Guid fmtid; public uint pid; }
  [StructLayout(LayoutKind.Explicit)]
  public struct PropVariant {
    [FieldOffset(0)] public ushort vt;
    [FieldOffset(8)] public IntPtr ptr;
    [FieldOffset(16)] public IntPtr pad;  // PROPVARIANT is 24 bytes on x64
  }
  [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"),
   InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  internal interface IPropertyStore {
    void GetCount(out uint count);
    void GetAt(uint index, out PropKey key);
    void GetValue(ref PropKey key, out PropVariant value);
    void SetValue(ref PropKey key, ref PropVariant value);
    void Commit();
  }
  [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
  static extern void SHGetPropertyStoreFromParsingName(string path, IntPtr bc,
    int flags, ref Guid iid,
    [MarshalAs(UnmanagedType.Interface)] out IPropertyStore store);
  static PropKey AppIdKey() {  // PKEY_AppUserModel_ID
    PropKey k;
    k.fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3");
    k.pid = 5;
    return k;
  }
  static IPropertyStore Open(string path, int flags) {
    Guid iid = typeof(IPropertyStore).GUID; IPropertyStore store;
    SHGetPropertyStoreFromParsingName(path, IntPtr.Zero, flags, ref iid, out store);
    return store;
  }
  public static void Set(string path, string id) {
    IPropertyStore store = Open(path, 2);  // GPS_READWRITE
    PropKey key = AppIdKey();
    PropVariant value = new PropVariant();
    value.vt = 31;  // VT_LPWSTR
    value.ptr = Marshal.StringToCoTaskMemUni(id);
    try { store.SetValue(ref key, ref value); store.Commit(); }
    finally { Marshal.FreeCoTaskMem(value.ptr); Marshal.ReleaseComObject(store); }
  }
  public static string Get(string path) {
    IPropertyStore store = Open(path, 0);  // GPS_DEFAULT
    PropKey key = AppIdKey();
    PropVariant value;
    try {
      store.GetValue(ref key, out value);
      return value.vt == 31 ? Marshal.PtrToStringUni(value.ptr) : null;
    } finally { Marshal.ReleaseComObject(store); }
  }
}
"""


def icon_path() -> Path:
    """MeegXer's icon (SVG), as installed with the GUI."""
    return Path(str(resources.files("meegxer.gui").joinpath("icons/meegxer.svg")))


def draw_icon(target: Path, size: int = 256) -> Path | None:
    """The icon drawn by Qt at ``size`` pixels into ``target`` (its suffix
    names the format: ``.ico``, ``.icns``, ``.png``); None when this Qt
    cannot write that format."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QImageWriter, QPainter
    from PySide6.QtSvg import QSvgRenderer
    from PySide6.QtWidgets import QApplication

    fmt = target.suffix.lstrip(".").lower()
    if fmt.encode() not in {
        bytes(f.data()) for f in QImageWriter.supportedImageFormats()
    }:
        return None
    _app = QApplication.instance() or QApplication([])  # kept: Qt draws in it
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    QSvgRenderer(str(icon_path())).render(painter)
    painter.end()
    target.parent.mkdir(parents=True, exist_ok=True)
    return target if image.save(str(target)) else None  # format: the suffix


def _python(system: str) -> Path:
    """The interpreter the shortcut runs: this one (``pythonw`` on Windows)."""
    exe = Path(sys.executable)
    if system == "Windows":
        windowed = exe.with_name("pythonw.exe")
        if windowed.exists():
            return windowed
    return exe


def shortcut_paths(system: str | None = None, home: Path | None = None) -> list[Path]:
    """Where the shortcuts go on ``system`` (``platform.system()`` names)."""
    system = system or platform.system()
    home = home or Path.home()
    if system == "Windows":
        appdata = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
        start = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        return [start / f"{NAME}.lnk", _desktop(home) / f"{NAME}.lnk"]
    if system == "Darwin":
        return [home / "Applications" / f"{NAME}.app"]
    data = Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share")
    return [data / "applications" / "meegxer.desktop"]


def _desktop(home: Path) -> Path:
    """The Windows desktop folder (it may be redirected, e.g. to OneDrive)."""
    found = os.environ.get("MEEGXER_DESKTOP_DIR")  # tests, odd setups
    if found:
        return Path(found)
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "[Environment]::GetFolderPath('Desktop')"],
            capture_output=True, text=True, check=True, timeout=30,
        )  # fmt: skip
        if out.stdout.strip():
            return Path(out.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    return home / "Desktop"


def desktop_entry(python: Path) -> str:
    """The Linux ``.desktop`` file (freedesktop.org Desktop Entry)."""
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={NAME}\n"
        "GenericName=EEG mixer\n"
        f"Comment={COMMENT}\n"
        f'Exec="{python}" -m {MODULE}\n'
        f"Icon={icon_path()}\n"
        "Terminal=false\n"
        "Categories=Science;Education;\n"
        f"StartupWMClass={NAME}\n"
    )


# a window's System.AppUserModel.* properties (PKEY_AppUserModel_*: the
# format id, then each property's id)
APP_USER_MODEL = "{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"
RELAUNCH_COMMAND, RELAUNCH_ICON, RELAUNCH_NAME, ID = 2, 3, 4, 5


def relaunch_details(system: str | None = None) -> dict[int, str]:
    """How the taskbar starts MeegXer again from a pin: the shortcuts'
    command and icon, MeegXer's name and AppUserModelID. A window with its own
    AppUserModelID and none of these is pinned only while it is open (the
    maintainer's check of 0.5.0b4: the pin went with the window)."""
    from meegxer.core.settings import config_dir

    system = system or platform.system()
    icon = config_dir() / "meegxer.ico"
    if not icon.exists():
        draw_icon(icon)
    return {  # the ID last: the shell reads the others when the ID is set
        RELAUNCH_COMMAND: f'"{_python(system)}" -m {MODULE}',
        RELAUNCH_NAME: NAME,
        RELAUNCH_ICON: f"{icon},0",
        ID: APP_ID,
    }


def set_window_relaunch(hwnd: int, details: dict[int, str]) -> None:
    """Write ``details`` (property id -> text, in order) to the window's
    property store (SHGetPropertyStoreForWindow, IPropertyStore::SetValue, as
    Microsoft's sample: a window's store takes no Commit). Windows only;
    raises OSError naming the call and its HRESULT if one fails."""
    if sys.platform != "win32":
        raise OSError("a window's property store is Windows only")
    import ctypes
    import uuid
    from ctypes import wintypes

    class Guid(ctypes.Structure):
        _fields_ = [("data", ctypes.c_ubyte * 16)]

    class PropertyKey(ctypes.Structure):
        _fields_ = [("fmtid", Guid), ("pid", wintypes.DWORD)]

    class PropVariant(ctypes.Structure):  # 24 bytes on x64, as PROPVARIANT
        _fields_ = [("vt", wintypes.USHORT), ("reserved", wintypes.WORD * 3),
                    ("text", ctypes.c_wchar_p), ("pad", ctypes.c_void_p)]  # fmt: skip

    def guid(text: str) -> Guid:
        return Guid.from_buffer_copy(uuid.UUID(text).bytes_le)

    iid = guid("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")  # IID_IPropertyStore
    store = ctypes.c_void_p()
    # a prototype of its own: setting argtypes on the shared windll function
    # would bind every caller in the process to this module's Guid class
    get_store = ctypes.WINFUNCTYPE(
        ctypes.c_long, wintypes.HWND, ctypes.POINTER(Guid),
        ctypes.POINTER(ctypes.c_void_p),
    )(("SHGetPropertyStoreForWindow", ctypes.windll.shell32))  # fmt: skip
    hr = get_store(hwnd, ctypes.byref(iid), ctypes.byref(store))
    if hr != 0 or not store:
        raise OSError(f"SHGetPropertyStoreForWindow failed: 0x{hr & 0xFFFFFFFF:08X}")
    table = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    set_value = ctypes.WINFUNCTYPE(
        ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(PropertyKey),
        ctypes.POINTER(PropVariant),
    )(table[6])  # fmt: skip
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])
    try:
        for pid, text in details.items():
            key = PropertyKey(guid(APP_USER_MODEL), pid)
            value = PropVariant(vt=31, text=text)  # VT_LPWSTR: the store copies it
            hr = set_value(store, ctypes.byref(key), ctypes.byref(value))
            if hr != 0:
                raise OSError(f"SetValue of property {pid} failed: "
                              f"0x{hr & 0xFFFFFFFF:08X}")  # fmt: skip
    finally:
        release(store)


def powershell(script: str) -> list[str]:
    """The command that runs a PowerShell script, passed encoded (UTF-16LE, base64)
    so that no quote or line break in it meets Windows' argument quoting."""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    return ["powershell", "-NoProfile", "-EncodedCommand", encoded]


def _powershell_link(link: Path, python: Path, icon: Path | None = None) -> str:
    def quoted(text: object) -> str:
        return "'" + str(text).replace("'", "''") + "'"

    return (
        f"New-Item -ItemType Directory -Force -Path {quoted(link.parent)} | Out-Null; "
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut("
        f"{quoted(link)}); "
        f"$s.TargetPath = {quoted(python)}; "
        f"$s.Arguments = {quoted('-m ' + MODULE)}; "
        f"$s.WorkingDirectory = {quoted(Path.home())}; "
        f"$s.Description = {quoted(COMMENT)}; "
        + (f"$s.IconLocation = {quoted(f'{icon},0')}; " if icon else "")
        + "$s.Save()\n"
        # the AppUserModelID the GUI process takes, so the taskbar shows the
        # running window with this shortcut's icon (not pythonw.exe's)
        + f"Add-Type -TypeDefinition @'\n{APP_ID_CSHARP}\n'@\n"
        + f"[MeegXerAppId]::Set({quoted(link)}, {quoted(APP_ID)})"
    )


def _mac_app(bundle: Path, python: Path) -> None:
    icon = draw_icon(bundle / "Contents" / "Resources" / "meegxer.icns", 512)
    macos = bundle / "Contents" / "MacOS"
    macos.mkdir(parents=True, exist_ok=True)
    launcher = macos / NAME
    launcher.write_text(f'#!/bin/sh\nexec "{python}" -m {MODULE} "$@"\n')
    launcher.chmod(0o755)
    (bundle / "Contents" / "Info.plist").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
        '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0"><dict>\n'
        f"<key>CFBundleName</key><string>{NAME}</string>\n"
        f"<key>CFBundleDisplayName</key><string>{NAME}</string>\n"
        f"<key>CFBundleExecutable</key><string>{NAME}</string>\n"
        "<key>CFBundleIdentifier</key><string>io.github.meegxer</string>\n"
        "<key>CFBundlePackageType</key><string>APPL</string>\n"
        + ("<key>CFBundleIconFile</key><string>meegxer.icns</string>\n" if icon else "")
        + "</dict></plist>\n"
    )


def create_shortcuts(system: str | None = None, home: Path | None = None) -> list[Path]:
    """Make the shortcuts; returns where they are."""
    system = system or platform.system()
    python = _python(system)
    paths = shortcut_paths(system, home)
    if system == "Windows":
        from meegxer.core.settings import config_dir

        icon = draw_icon(config_dir() / "meegxer.ico")
        for link in paths:
            script = _powershell_link(link, python, icon)
            subprocess.run(powershell(script), check=True, capture_output=True,
                           timeout=60)  # fmt: skip
    elif system == "Darwin":
        _mac_app(paths[0], python)
    else:
        paths[0].parent.mkdir(parents=True, exist_ok=True)
        paths[0].write_text(desktop_entry(python), encoding="utf-8")
        paths[0].chmod(0o755)
    return paths


def remove_shortcuts(system: str | None = None, home: Path | None = None) -> list[Path]:
    """Remove the shortcuts; returns those that were there."""
    removed = []
    for path in shortcut_paths(system, home):
        if path.is_dir():
            shutil.rmtree(path)
            removed.append(path)
        elif path.exists():
            path.unlink()
            removed.append(path)
    return removed
