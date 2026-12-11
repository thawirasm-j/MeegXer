# Installing MeegXer

MeegXer is on PyPI as `meegxer`. The [uv](https://docs.astral.sh/uv/) tool installs
it with its own Python (3.14) into a private folder and puts the commands on your
PATH; nothing else on the system changes.

## Windows 10/11

1. Open **PowerShell** (Start menu, type "PowerShell").
2. Install uv:

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

   Close and reopen PowerShell so `uv` is found.
3. Install MeegXer (the first run downloads Python and the packages, a few hundred
   MB; `--prerelease allow` is needed while MeegXer is a pre-release):

   ```powershell
   uv tool install --python 3.14 --prerelease allow meegxer
   ```

4. Start the mixer:

   ```powershell
   meegxer-gui
   ```

   The GUI starts the processing engine (the daemon) in the background if none is
   running. Closing the GUI while a pipeline runs leaves the engine running; stop
   it with `meegxer stop`, or `meegxer shutdown` to end the daemon.
5. Optional: put MeegXer in the Start menu and on the desktop
   (`meegxer-gui --remove-shortcut` takes them away again):

   ```powershell
   meegxer-gui --create-shortcut
   ```

- **Network drives:** Python cannot load its libraries from a network share
  ("DLL load failed ... The parameter is incorrect"). If your user folder is on a
  network drive (common on university PCs), keep uv's Python and tools on a local
  folder instead; run this before step 3 (or set both permanently in *Edit
  environment variables for your account*):

  ```powershell
  $env:UV_PYTHON_INSTALL_DIR = "$env:LOCALAPPDATA\uv\python"
  $env:UV_TOOL_DIR = "$env:LOCALAPPDATA\uv\tools"
  ```
- **Windows Firewall:** the first time an LSL stream is opened, Windows may ask
  whether Python may use the network. Allow **private networks** so LSL can find
  amplifiers on your lab network. The control and display channels themselves only
  listen on this computer (`127.0.0.1`).
- **Update:** `uv tool upgrade meegxer`.
- **Ports in use:** the daemon uses TCP ports 5555 (control) and 5556 (display). If
  another program holds them, start with other ports:
  `meegxer-gui --connect tcp://127.0.0.1:5565 --display tcp://127.0.0.1:5566`.
  Then give `meegxer` commands the same control port, e.g.
  `meegxer stop --control tcp://127.0.0.1:5565`.

## macOS and Linux

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
uv tool install --python 3.14 --prerelease allow meegxer
meegxer-gui
```

On a minimal Linux install the GUI may need the Qt system libraries
(Debian/Ubuntu: `sudo apt install libegl1 libgl1 libxkbcommon0 libfontconfig1`).

## Plugins and Sterile mode

MeegXer itself, the built-in strips, custom scripts and LSL need nothing more.
Plugin images and Sterile mode run in containers, so they need Docker (on
Windows, [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/)
with the WSL 2 backend) or Podman: see [`STERILE.md`](STERILE.md) and
[`CUSTOM_SCRIPTS.md`](CUSTOM_SCRIPTS.md). Octave/EEGLAB scripts run in their own
image ([`OCTAVE.md`](OCTAVE.md)).

## Upgrading

`uv tool upgrade meegxer`; [`RELEASE_NOTES.md`](RELEASE_NOTES.md) says what each
release needs (for example, rebuilding the Sterile image).

From 0.2.0 or earlier: `meegxer-sterile` is now `meegxer-nodes` and
`meegxer-runtime` is now `meegxer-plugins`. Old pipelines and sessions still load.
The old packages can be removed (`pip uninstall meegxer-sterile meegxer-runtime`;
a `uv tool install` reinstall drops them by itself).
