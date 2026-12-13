"""``meegxer-plugin``: install, list, remove and check plugins."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated, Any

import typer

from meegxer.core.notices import LOCAL_CODE_NOTICE
from meegxer.plugins import index
from meegxer.plugins.conformance import format_report, run_conformance
from meegxer.plugins.scaffold import KINDS, new_script
from meegxer.plugins.worker import ContainerLauncher, LocalLauncher


def _params(items: list[str]) -> dict[str, object]:
    params: dict[str, object] = {}
    for item in items:
        name, _, value = item.partition("=")
        try:
            params[name] = json.loads(value)
        except ValueError:
            params[name] = value
    return params


def _octave(script: Path | None) -> bool:
    """An Octave/EEGLAB script (``.m``): it runs in the Octave image."""
    return script is not None and script.suffix.lower() == ".m"


def _missing(script: Path) -> str:
    """Why ``script`` cannot run here (its ``REQUIRES`` not installed, or
    written wrong), or empty. An Octave script needs none: its image holds
    everything it may use."""
    if _octave(script):
        return ""
    from meegxer.plugins.requires import installed
    from meegxer.plugins.script import ScriptError

    try:
        installed(script, also=index.declared_requires())
    except ScriptError as exc:
        return str(exc)
    return ""


def _add_octave(script: Path) -> int:
    """Add an Octave script: its settings read from its help block, then the
    conformance suite in the Octave image. A script whose declared EEGLAB
    plugins the image lacks is added unchecked, saying to build (which
    fetches them, as it does for added scripts) and check (decided
    2026-11-27; Windows check AE)."""
    from meegxer.plugins import octave_image
    from meegxer.plugins.octave_image import default_image
    from meegxer.plugins.octave_plugins import declared
    from meegxer.plugins.octave_script import OctaveScriptLauncher, script_manifest
    from meegxer.plugins.script import ScriptError

    try:
        script_manifest(script)
        wanted = declared(script)
    except ScriptError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    try:
        has = octave_image.image_plugins(default_image()) if wanted else {}
    except FileNotFoundError:  # no Docker or Podman: the suite says so
        has = {p.name: p.commit for p in wanted}
    lacking = [p.name for p in wanted if has.get(p.name) != p.commit]
    if lacking:
        entry = index.add_octave_script(script)
        print(f"installed {entry['manifest']['name']} "
              f"{entry['manifest']['version']} (Octave, sandboxed in "
              f"{default_image()}) into {index.index_path()}, not checked yet: "
              f"the image lacks the EEGLAB plugin {', '.join(lacking)} it "
              "declares.\nRun `meegxer-plugin octave build` (it fetches them), "
              f"then `meegxer-plugin check --script {script}`.")  # fmt: skip
        return 0
    checks = run_conformance(OctaveScriptLauncher(str(script.resolve())))
    if not all(c.passed for c in checks):
        print(format_report(checks), file=sys.stderr)
        print(f"\n{script.name} was not added: fix what failed above "
              "(docs/OCTAVE.md)", file=sys.stderr)  # fmt: skip
        return 1
    entry = index.add_octave_script(script)
    print(f"installed {entry['manifest']['name']} {entry['manifest']['version']} "
          f"(Octave, sandboxed in {default_image()}) into "
          f"{index.index_path()}")  # fmt: skip
    return 0


def _accepted(accept_risk: bool, what: str = "add this plugin") -> bool:
    """Show the local-code notice; accepted with --accept-risk or a typed yes."""
    print(LOCAL_CODE_NOTICE, file=sys.stderr)
    if accept_risk:
        return True
    again = "\nRead the notice, then run again with --accept-risk."
    if not sys.stdin.isatty():
        print(again, file=sys.stderr)
        return False
    try:
        answer = input(f"\nType yes to {what}: ")
    except EOFError:  # no one to answer: Windows' NUL device says it is a terminal
        print(again, file=sys.stderr)
        return False
    return answer.strip().lower() == "yes"


def _may_run(accept_risk: bool, script: Path) -> bool:
    """A Python script runs as a local process with the user's permissions:
    the first run or check of each version of it asks for the local-code
    notice, as adding one does (red team I1). An Octave script runs
    sandboxed: no notice."""
    if _octave(script):
        return True
    sha256 = index.code_sha256(index.script_command(script))
    if index.code_accepted(sha256):
        return True
    print(f"{script.name} (this version of it) has not run here before.\n",
          file=sys.stderr)  # fmt: skip
    if not _accepted(accept_risk, "run it"):
        return False
    index.accept_code(sha256)
    return True


app = typer.Typer(
    name="meegxer-plugin",
    no_args_is_help=True,
    add_completion=False,
    help="Install, list, remove and check plugins.",
)

_SCRIPT_HELP = (
    "A custom script: a .py file, or a folder (its helpers and data files with it)."
)
_LOCAL_HELP = ("Run a local command instead (unsandboxed): every word after "
               "--local is the command.")  # fmt: skip

ImageArg = Annotated[str | None, typer.Argument(help="A container image.")]
EngineOpt = Annotated[str | None, typer.Option("--engine", help="docker or podman.")]
ScriptOpt = Annotated[Path | None, typer.Option("--script", help=_SCRIPT_HELP)]
ParamOpt = Annotated[
    list[str] | None, typer.Option("--param", metavar="NAME=VALUE", help="A setting.")
]
LocalOpt = Annotated[bool, typer.Option("--local", help=_LOCAL_HELP)]


def _done(code: int) -> None:
    if code:
        raise typer.Exit(code)


def _usage(message: str, option: str) -> None:
    """A wrong command line: said as Typer says it ("Invalid value for
    OPTION: …"), exit code 2."""
    raise typer.BadParameter(message, param_hint=option)


def _local_command(ctx: typer.Context, local: bool) -> list[str]:
    return list((ctx.obj or {}).get("local", [])) if local else []


@app.command()
def check(
    ctx: typer.Context,
    image: ImageArg = None,
    engine: EngineOpt = None,
    script: ScriptOpt = None,
    param: ParamOpt = None,
    accept_risk: Annotated[
        bool,
        typer.Option(
            "--accept-risk",
            help="Accept the local-code notice (a Python script runs unsandboxed).",
        ),
    ] = False,
    local: LocalOpt = False,
) -> None:
    """Run the conformance suite on an image, a custom script or a local
    command."""
    command = _local_command(ctx, local)
    if script and (reason := _missing(script)):
        print(f"error: {reason}", file=sys.stderr)
        _done(1)
    if script and not _may_run(accept_risk, script):
        _done(1)
    launcher: Any
    if script and _octave(script):
        from meegxer.plugins.octave_script import OctaveScriptLauncher

        launcher = OctaveScriptLauncher(str(script.resolve()))
    elif script:
        launcher = LocalLauncher(tuple(index.script_command(script)), allow=True)
    elif command:
        launcher = LocalLauncher(tuple(command), allow=True)
    elif image:
        launcher = ContainerLauncher(image, engine)
    else:
        _usage("give an image, --script FILE or --local COMMAND", "IMAGE")
    checks = run_conformance(launcher, _params(param or []))
    print(format_report(checks))
    _done(0 if all(c.passed for c in checks) else 1)


@app.command()
def add(
    ctx: typer.Context,
    image: ImageArg = None,
    engine: EngineOpt = None,
    script: ScriptOpt = None,
    accept_risk: Annotated[
        bool,
        typer.Option(
            "--accept-risk",
            help="Accept the local-code notice (local plugins run unsandboxed).",
        ),
    ] = False,
    local: LocalOpt = False,
) -> None:
    """Install a plugin: an image, a custom script or a local command."""
    command = _local_command(ctx, local)
    if script or command:
        if script and not script.exists():
            _usage(f"no such file or folder {script}", "--script")
        if script and (reason := _missing(script)):
            print(f"error: {reason}", file=sys.stderr)
            _done(1)
        if script and _octave(script):  # sandboxed in the Octave image: no notice
            _done(_add_octave(script))
            return
        if not _accepted(accept_risk):
            _done(1)
        if script:  # accepted for this version: run and check need not ask
            command = index.script_command(script)
            index.accept_code(index.code_sha256(command))
            # a script must pass the conformance suite to be added
            checks = run_conformance(LocalLauncher(tuple(command), allow=True))
            if not all(c.passed for c in checks):
                print(format_report(checks), file=sys.stderr)
                print(f"\n{script.name} was not added: fix what failed above "
                      "(docs/CUSTOM_SCRIPTS.md)", file=sys.stderr)  # fmt: skip
                _done(1)
        entry = index.add_local(command, accept_risk=True, script=script)
        print(f"installed {entry['manifest']['name']} {entry['manifest']['version']} "
              f"(local, unsandboxed) into {index.index_path()}")  # fmt: skip
        return
    if not image:
        _usage("give an image, --script FILE or --local COMMAND", "IMAGE")
    assert image is not None
    entry = index.add_image(image, engine)
    print(f"installed {entry['manifest']['name']} {entry['manifest']['version']} "
          f"({entry['image_id'][:19]}) into {index.index_path()}")  # fmt: skip


@app.command()
def new(
    name: Annotated[str, typer.Argument(help="The script's name, e.g. my_filter.")],
    kind: Annotated[
        str,
        typer.Option(
            "--kind",
            help="process: the whole recording (MNE Raw), offline; transform: "
            "block by block, live and offline; calibrated: fit, then transform; "
            "features: values per window; epochs: the epochs an Epochs strip "
            "cut (MNE Epochs), offline; octave: an Octave/EEGLAB script (.m, "
            "EEG), offline, in the Octave image; octave-live: an Octave script "
            "block by block, live and offline. One of: " + ", ".join(KINDS) + ".",
        ),
    ] = "process",
    folder: Annotated[
        Path, typer.Option("--folder", help="Where to write it.")
    ] = Path(),
) -> None:
    """Write a custom script from a template (docs/PORTING.md)."""
    if kind not in KINDS:
        _usage(f"one of {', '.join(KINDS)}", "--kind")
    try:
        path = new_script(name, kind, folder)
    except (ValueError, FileExistsError) as exc:
        _usage(str(exc), "NAME")
    article = "an" if kind[0] in "aeiou" else "a"
    print(f"wrote {path} ({article} {kind} script): put your code where it "
          "says, then\n"
          f"  meegxer-plugin run --script {path} -i RECORDING\n"
          f"  meegxer-plugin add --script {path}")  # fmt: skip


@app.command("run")
def run_script(
    script: Annotated[Path, typer.Option("--script", help=_SCRIPT_HELP)],
    input: Annotated[Path, typer.Option("-i", "--input", help="A recording.")],
    output: Annotated[
        Path | None,
        typer.Option(
            "-o",
            "--output",
            help="Write the result (.set/.edf, .tsv "
            "for features, -epo.fif/.set for epochs).",
        ),
    ] = None,
    param: ParamOpt = None,
    epochs: Annotated[
        list[str] | None,
        typer.Option(
            "--epochs",
            metavar="NAME=VALUE",
            help="An epochs script: a setting of the Epochs strip "
            "before it (tmin, tmax, events, baseline).",
        ),
    ] = None,
    overwrite: Annotated[
        bool, typer.Option("--overwrite", help="Replace the output file.")
    ] = False,
    accept_risk: Annotated[
        bool,
        typer.Option(
            "--accept-risk",
            help="Accept the local-code notice (a Python script runs unsandboxed).",
        ),
    ] = False,
) -> None:
    """Try a custom script on a recording (nothing is added)."""
    if not script.exists():
        _usage(f"no such file or folder {script}", "--script")
    if reason := _missing(script):
        print(f"error: {reason}", file=sys.stderr)
        _done(1)
    if not _may_run(accept_risk, script):
        _done(1)
    from meegxer.plugins.trial import try_script

    try:
        done = try_script(script, input, out=output, params=_params(param or []),
                          overwrite=overwrite,
                          epochs=_params(epochs or []))  # fmt: skip
    except Exception as exc:  # the script's own error, in its words
        print(f"error: {exc}", file=sys.stderr)
        _done(1)
        return
    print(done.summary())


@app.command()
def octave(
    action: Annotated[str, typer.Argument(help="build or check.")],
    engine: Annotated[
        str | None,
        typer.Option("--engine", help="docker or podman (default: the one found)."),
    ] = None,
    tag: Annotated[
        str | None,
        typer.Option(
            "--tag", help="The image's tag (default: meegxer-octave:VERSION)."
        ),
    ] = None,
    plugins: Annotated[
        list[str] | None,
        typer.Option(
            "--with",
            metavar="PLUGIN",
            help="build: also fetch this EEGLAB plugin (a name MeegXer "
            "knows, e.g. clean_rawdata), besides those the added "
            "scripts declare.",
        ),
    ] = None,
) -> None:
    """The Octave image Octave/EEGLAB scripts run in (docs/OCTAVE.md)."""
    if action not in ("build", "check"):
        _usage("build or check", "ACTION")
    from meegxer.plugins import octave_image
    from meegxer.plugins.sterile import SterileError

    try:
        tag = tag or octave_image.default_image()
        if action == "build":
            from meegxer.plugins.octave_plugins import merged, named

            asked = [named(n) for n in plugins or []]
            wanted = merged([*octave_image.scripts_plugins(), *asked])
            octave_image.build_image(tag=tag, engine=engine, plugins=wanted)
            print(f"built {tag}")
            return
        found = octave_image.self_check(tag, engine=engine)
    except (SterileError, ValueError) as exc:  # ValueError: a bad --with
        print(f"error: {exc}", file=sys.stderr)
        _done(1)
        return
    if not found.get("filter_ok"):
        print(f"error: {tag}: EEGLAB's pop_eegfiltnew gave a "
              "wrong result in the image", file=sys.stderr)  # fmt: skip
        _done(1)
    has = octave_image.image_plugins(tag, engine)
    extra = f", with {', '.join(sorted(has))}" if has else ""
    print(f"ok: {tag} is up to date (GNU Octave "
          f"{found['octave']}, signal {found['signal']}, EEGLAB "
          f"{found['eeglab']}{extra}; pop_eegfiltnew works)")  # fmt: skip
    try:  # the added scripts' plugins the image lacks: say what to do
        octave_image.check_image(tag, engine, octave_image.scripts_plugins())
    except (SterileError, ValueError) as exc:  # ValueError: scripts disagree
        print(f"note: {exc}", file=sys.stderr)


@app.command("list")
def list_plugins(
    as_json: Annotated[
        bool, typer.Option("--json", help="One JSON array (name, version, ...).")
    ] = False,
) -> None:
    """List installed plugins."""
    if as_json:
        print(json.dumps([{
            "name": e["manifest"]["name"],
            "version": e["manifest"]["version"],
            "where": e.get("image") or e.get("octave_script")
            or " ".join(e.get("command", [])),
            "unsandboxed": bool(e.get("unsandboxed")),
            "description": e["manifest"].get("description", ""),
        } for e in index.load_index()]))  # fmt: skip
        return
    for entry in index.load_index():
        where = (entry.get("image") or entry.get("octave_script")
                 or " ".join(entry.get("command", [])))  # fmt: skip
        flag = "  local, unsandboxed" if entry.get("unsandboxed") else ""
        name, version = entry["manifest"]["name"], entry["manifest"]["version"]
        print(f"{name:40} {version:8} {where}{flag}")


@app.command()
def remove(name: Annotated[str, typer.Argument(help="The plugin's name.")]) -> None:
    """Uninstall a plugin by name."""
    if not index.remove(name):
        print(f"no plugin named {name}", file=sys.stderr)
        _done(1)
    print(f"removed {name}")


def _split_local(argv: list[str]) -> tuple[list[str], list[str]]:
    """``check``/``add`` ``--local COMMAND…``: every word after ``--local`` is
    the command, options included (they are the command's, not ours)."""
    if argv[:1] in (["check"], ["add"]) and "--local" in argv:
        at = argv.index("--local")
        return argv[: at + 1], argv[at + 1 :]
    return argv, []


def main(argv: list[str] | None = None) -> int:
    """The ``meegxer-plugin`` command; returns its exit code (0 done, 1 failed,
    2 a wrong command line)."""
    from meegxer.core.console import never_fail_to_print

    never_fail_to_print()
    args, local = _split_local(list(sys.argv[1:] if argv is None else argv))
    try:
        app(args, prog_name="meegxer-plugin", obj={"local": local})
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else (0 if code is None else 1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
