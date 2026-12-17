"""Installed plugins: a small JSON index plus the registry node provider.

``meegxer-plugin add IMAGE`` starts the image once, reads its manifest and records
it together with the image ID, so later runs use exactly that image.

Local plugins (``add --local COMMAND`` or ``add --script FILE``) run outside any
sandbox with the user's permissions (rule 9). They are recorded only after the
user accepts ``LOCAL_CODE_NOTICE``; the entry keeps that consent, and sessions
record the SHA-256 of the code files so a changed script is noticed. The
development switch ``MEEGXER_ALLOW_UNSANDBOXED=1`` still loads local entries
without recorded consent. The core finds
the plugins through the ``meegxer.node_providers`` entry point (``node_classes``),
which only exists when this package is installed (rule 9).

Index location: ``$MEEGXER_PLUGIN_INDEX``, else
``<user config dir>/meegxer/plugins.json``.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from meegxer.core.notices import LOCAL_CODE_NOTICE_VERSION
from meegxer.core.settings import config_dir
from meegxer.plugins.adapter import PluginProcessor, plugin_class, probe_manifest
from meegxer.plugins.worker import (
    UNSANDBOXED_ENV,
    ContainerLauncher,
    Launcher,
    LocalLauncher,
    find_engine,
)

INDEX_ENV = "MEEGXER_PLUGIN_INDEX"


def index_path() -> Path:
    """``plugins.json`` in the MeegXer config folder, next to the settings."""
    if os.environ.get(INDEX_ENV):
        return Path(os.environ[INDEX_ENV])
    return config_dir() / "plugins.json"


def accepted_path() -> Path:
    """Where the code the user accepted the local-code notice for is listed
    (by SHA-256), next to ``plugins.json``."""
    return index_path().with_name("accepted_code.json")


def code_accepted(sha256: str) -> bool:
    """Whether the user accepted the local-code notice for this exact code
    (``meegxer-plugin run|check|add --script``; red team I1)."""
    try:
        data = json.loads(accepted_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and sha256 in data.get("sha256", [])


def accept_code(sha256: str) -> None:
    """Remember that the notice was accepted for this code (the newest 1000)."""
    try:
        data = json.loads(accepted_path().read_text(encoding="utf-8"))
        known = [h for h in data.get("sha256", []) if isinstance(h, str)]
    except (OSError, ValueError, AttributeError):
        known = []
    known = [*[h for h in known if h != sha256][-999:], sha256]
    path = accepted_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"sha256": known}, indent=1), encoding="utf-8")


def load_index(path: Path | None = None) -> list[dict[str, Any]]:
    path = path or index_path()
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    entries = data.get("plugins", [])
    return entries if isinstance(entries, list) else []


def save_index(entries: list[dict[str, Any]], path: Path | None = None) -> Path:
    path = path or index_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"plugins": entries}, indent=2) + "\n", encoding="utf-8")
    return path


def image_id(image: str, engine: str | None = None) -> str:
    result = subprocess.run(
        [find_engine(engine), "image", "inspect", "--format", "{{.Id}}", image],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return result.stdout.strip()


def repo_digests(image: str, engine: str | None = None) -> list[str]:
    """Registry digests of a pulled image (empty for a locally built one)."""
    result = subprocess.run(
        [find_engine(engine), "image", "inspect", "--format",
         "{{json .RepoDigests}}", image],
        capture_output=True, text=True, check=False, timeout=60,
    )  # fmt: skip
    try:
        digests = json.loads(result.stdout or "null")
    except json.JSONDecodeError:
        return []
    return [str(d) for d in digests or []]


class ConsentRequired(PermissionError):
    """A local plugin needs the user to accept the local-code notice first."""


def code_entries(command: list[str]) -> list[tuple[str, Path]]:
    """The files a local command runs, by name: its arguments that are
    existing files (by file name; the interpreter itself excluded), and for a
    custom script, every file of the script folder it names (by the folder's
    name and its path in it, ``folder/helpers.py``;
    ``meegxer.plugins.script.folder_files``)."""
    from meegxer.plugins.script import folder_files

    found = []
    script = command[1:3] == ["-m", "meegxer.plugins.script"]
    for arg in command[1:]:
        path = Path(arg)
        if path.suffix and path.is_file():
            found.append((path.name, path.resolve()))
        elif script and path.is_dir():
            folder = path.resolve()
            found += [(f"{folder.name}/{rel}", file)
                      for rel, file in folder_files(folder)]  # fmt: skip
    return found


def code_files(command: list[str]) -> list[Path]:
    """The files of ``code_entries``."""
    return [path for _, path in code_entries(command)]


def code_sha256(command: list[str]) -> str:
    """One SHA-256 over the code files of a local command (in name order), so
    a session can tell whether the script, or any file of its folder,
    changed since it was saved."""
    digest = hashlib.sha256()
    for name, path in sorted(code_entries(command), key=lambda e: e[0]):
        digest.update(name.encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def origin_of(entry: dict[str, Any]) -> dict[str, Any]:
    """Where an index entry's plugin comes from, as sessions record it."""
    if "octave_script" in entry:  # an Octave script, in the Octave image
        from meegxer.plugins import octave_script

        path = Path(entry["octave_script"])
        try:
            return octave_script.origin_of(path)
        except OSError:  # gone: what the entry says
            return {"octave_script": str(path), "script": path.name}
    if "command" in entry:
        command = list(entry["command"])
        origin: dict[str, Any] = {"command": command, "unsandboxed": True}
        if code_files(command):
            origin["sha256"] = code_sha256(command)
        if entry.get("script"):
            origin["script"] = Path(entry["script"]).name
            from meegxer.plugins.requires import versions

            required = versions(Path(entry["script"]))  # its REQUIRES, as installed
            if required:
                origin["requires"] = required
        return origin
    origin = {"image": entry["image"]}
    for key in ("image_id", "repo_digests", "engine"):
        if entry.get(key):
            origin[key] = entry[key]
    return origin


def launcher_for_entry(entry: dict[str, Any]) -> Launcher:
    if "octave_script" in entry:
        from meegxer.plugins.octave_script import OctaveScriptLauncher

        return OctaveScriptLauncher(entry["octave_script"], engine=entry.get("engine"))
    if "command" in entry:
        if not entry.get("unsandboxed"):
            raise ValueError("local plugin entries must be marked 'unsandboxed'")
        return LocalLauncher(
            tuple(entry["command"]),
            allow=bool(entry.get("consent")),
            env=entry.get("env", {}),
        )
    return ContainerLauncher(
        entry.get("image_id") or entry["image"], entry.get("engine")
    )


def add_image(
    image: str, engine: str | None = None, path: Path | None = None
) -> dict[str, Any]:
    launcher = ContainerLauncher(image, engine)
    manifest = probe_manifest(launcher)
    plugin_class(manifest, launcher)  # validate before recording
    entry = {
        "image": image,
        "engine": engine,
        "image_id": image_id(image, engine),
        "repo_digests": repo_digests(image, engine),
        "manifest": manifest,
    }
    entries = [e for e in load_index(path) if e["manifest"]["name"] != manifest["name"]]
    save_index([*entries, entry], path)
    return entry


def script_command(script: Path) -> list[str]:
    """The command that runs a custom script (any of its conventions) as a plugin."""
    return [sys.executable, "-m", "meegxer.plugins.script", str(script.resolve())]


def add_local(
    command: list[str],
    path: Path | None = None,
    *,
    accept_risk: bool = False,
    script: Path | None = None,
) -> dict[str, Any]:
    """Register a local plugin, which runs unsandboxed with the user's
    permissions. Refused unless the user accepted ``LOCAL_CODE_NOTICE``."""
    if not accept_risk:
        raise ConsentRequired(
            "local plugins run outside any sandbox; accept the notice first"
        )
    launcher = LocalLauncher(tuple(command), allow=True)
    manifest = probe_manifest(launcher)
    plugin_class(manifest, launcher)
    entry: dict[str, Any] = {
        "command": command,
        "unsandboxed": True,
        "consent": {
            "accepted": datetime.now(UTC).isoformat(timespec="seconds"),
            "notice": LOCAL_CODE_NOTICE_VERSION,
        },
        "manifest": manifest,
    }
    if script is not None:
        from meegxer.plugins.requires import declared

        entry["script"] = str(script.resolve())
        required = [str(r) for r in declared(script)]
        if required:
            entry["requires"] = required  # what it declares (REQUIRES)
    entries = [e for e in load_index(path) if e["manifest"]["name"] != manifest["name"]]
    save_index([*entries, entry], path)
    return entry


def declared_requires(path: Path | None = None, *, but: str = "") -> list[str]:
    """Every package the added scripts declare (``REQUIRES``), in order, the
    script named ``but`` left out: what ``meegxer sterile build`` installs and
    an install command must name together."""
    found: list[str] = []
    for entry in load_index(path):
        if entry.get("consent") and entry["manifest"]["name"] != but:
            found += [str(r) for r in entry.get("requires", [])]
    return list(dict.fromkeys(found))


def add_octave_script(script: Path, path: Path | None = None) -> dict[str, Any]:
    """Record an Octave script (it runs sandboxed in the Octave image, so no
    local-code notice); its manifest comes from its help block."""
    from meegxer.plugins.octave_plugins import declared
    from meegxer.plugins.octave_script import script_manifest

    manifest = script_manifest(script)
    entry: dict[str, Any] = {
        "octave_script": str(script.resolve()),
        "added": datetime.now(UTC).isoformat(timespec="seconds"),
        "manifest": manifest,
    }
    plugins = declared(script)
    if plugins:  # what `meegxer-plugin octave build` fetches (Requires)
        entry["eeglab_plugins"] = [
            {
                "name": p.name,
                "url": p.url,
                "commit": p.commit,
                "licence": p.licence,
                **({"paths": list(p.paths)} if p.paths else {}),
            }
            for p in plugins
        ]
    entries = [e for e in load_index(path) if e["manifest"]["name"] != manifest["name"]]
    save_index([*entries, entry], path)
    return entry


def remove(name: str, path: Path | None = None) -> bool:
    entries = load_index(path)
    kept = [e for e in entries if e["manifest"]["name"] != name]
    save_index(kept, path)
    return len(kept) != len(entries)


def node_classes() -> list[type[PluginProcessor]]:
    """Entry point for ``meegxer.node_providers``: one class per installed plugin.

    Local entries load once the user has accepted the notice for them (or with
    MEEGXER_ALLOW_UNSANDBOXED=1, for development). A broken entry is reported on
    stderr and skipped rather than breaking the registry.
    """
    classes = []
    for entry in load_index():
        try:
            allowed = entry.get("consent") or os.environ.get(UNSANDBOXED_ENV) == "1"
            if "command" in entry and not allowed:
                continue
            classes.append(
                plugin_class(
                    entry["manifest"],
                    launcher_for_entry(entry),
                    origin=origin_of(entry),
                )
            )
        except Exception as exc:
            name = entry.get("manifest", {}).get("name", "?")
            print(f"meegxer: skipping plugin {name}: {exc}", file=sys.stderr)
    return classes
