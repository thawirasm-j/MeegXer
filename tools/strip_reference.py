"""The strip reference of the user guide, generated from the installed
strips' manifests (``docs/dev/ROADMAP.md`` M12.8).

Each strip appears under the heading the GUI's *Add strip* menu gives it,
with the GUI's names for it and its settings, then its node name, where it
runs, its ports, its settings (defaults, allowed values, units) and what to
cite. The docs build writes it to ``docs/strips.md`` (``docs/conf.py``);
by hand::

    uv run python tools/strip_reference.py -o docs/strips.md
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from meegxer.core.control import manifest_to_dict
from meegxer.core.registry import Registry, node_origin
from meegxer.gui.labels import SHOWN_IN_MS, choice_label, param_label, unit_label
from meegxer.gui.names import title
from meegxer.gui.pipeline_doc import PipelineDoc

INTRO = """\
# Strip reference

Every built-in strip, under the heading the *Add strip* menu gives it, with
the names the window shows. Each entry gives the strip's node name (what a
pipeline file and `meegxer set` use), where it runs, its settings (the
setting's name in a pipeline file in brackets) and what to cite when you use
it. How each strip compares with its reference implementation is in the
[validation report](VALIDATION.md).

This page is generated from the strips' manifests
(`tools/strip_reference.py`), so it matches the installed MeegXer.
"""

RUNS = {"both": "Live and offline", "online": "Live only", "offline": "Offline only"}
TYPES = {"signal": "Signal", "features": "Features", "events": "Events"}
# an offline variant's suffix -> the setting that picks it on the strip
VARIANT_SETTING = {"_zerophase": "phase", "_analytic": "method"}


def _cell(text: object) -> str:
    """Text safe inside a Markdown table cell."""
    return str(text).replace("|", "\\|").replace("\n", " ").strip()


def _number(value: object) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _value(node: str, param: dict[str, Any], value: object) -> str:
    """A value as the window shows it: choices by their label, seconds the
    window shows in ms in ms, with the unit."""
    if param["type"] == "bool":
        return "on" if value else "off"
    if param["type"] == "enum":
        return choice_label(param["name"], value)
    if param["type"] == "string":
        return f"`{value}`" if value else "(empty)"
    if (node, param["name"]) in SHOWN_IN_MS and isinstance(value, int | float):
        return f"{_number(round(value * 1000, 6))} ms"
    unit = unit_label(param.get("unit"))
    return f"{_number(value)} {unit}".strip() if value is not None else ""


def _allowed(node: str, param: dict[str, Any]) -> str:
    if param["type"] == "enum":
        return ", ".join(choice_label(param["name"], c) for c in param["choices"])
    if param["type"] == "bool":
        return "on, off"
    if param["type"] == "string":
        if param.get("path"):
            kinds = ", ".join(param.get("extensions") or [])
            return f"a {param['path']} path" + (f" ({kinds})" if kinds else "")
        return "text"
    low, high = param.get("min"), param.get("max")
    if low is None and high is None:
        return "any number" if param["type"] == "float" else "any whole number"
    if high is None:
        return f"from {_value(node, param, low)}"
    if low is None:
        return f"up to {_value(node, param, high)}"
    return f"{_value(node, param, low)} to {_value(node, param, high)}"


def _ports(manifest: dict[str, Any]) -> list[str]:
    lines = []
    ins, outs = manifest["inputs"], manifest["outputs"]
    main_in = TYPES[ins[0]["type"]] if ins else "nothing"
    main_out = TYPES[outs[0]["type"]] if outs else "nothing"
    lines.append(f"- **Takes** {main_in}; **gives** {main_out}.")
    for port in ins[1:]:
        lines.append(f"- **Reads** the `{port.get('rail', port['name'])}` rail "
                     f"({TYPES[port['type']]}).")  # fmt: skip
    for port in outs[1:]:
        lines.append(f"- **Writes** the `{port.get('rail', port['name'])}` rail "
                     f"({TYPES[port['type']]}).")  # fmt: skip
    return lines


def _strip(manifest: dict[str, Any], heading: str, *, note: str = "") -> list[str]:
    node = manifest["name"]
    facts = [RUNS[manifest["availability"]]]
    if manifest["requires_fit"]:
        facts.append("needs calibration (fitted on the recording offline)")
    if manifest["requires_positions"]:
        facts.append("needs electrode positions")
    lines = [f"{heading} {title(node)}", "", f"`{node}` · {'; '.join(facts)}.", ""]
    if note:
        lines += [note, ""]
    if manifest["description"]:
        lines += [manifest["description"].strip(), ""]
    lines += [*_ports(manifest), ""]
    params = manifest["params"]
    if params:
        lines += ["| Setting | Default | Allowed | What it does |",
                  "|---|---|---|---|"]  # fmt: skip
        live = set(manifest.get("live_params") or ())
        for p in params:
            name = f"{param_label(p['name'], p)} (`{p['name']}`)"
            marks = []
            if p.get("advanced"):
                marks.append("advanced")
            if p["name"] in live:
                marks.append("changes live")
            what = p.get("description") or ""
            if marks:
                what = f"{what} *({', '.join(marks)})*".strip()
            cells = (name, _value(node, p, p["default"]), _allowed(node, p), what)
            lines.append("| " + " | ".join(_cell(c) for c in cells) + " |")
        lines.append("")
    refs = manifest["references"]
    if refs:
        lines += ["Cite:", ""]
        for ref in refs:
            link = ""
            if ref.get("doi"):
                link = f" [doi:{ref['doi']}](https://doi.org/{ref['doi']})"
            elif ref.get("url"):
                link = f" <{ref['url']}>"
            lines.append(f"- {ref['citation']}{link}")
        lines.append("")
    return lines


def _variants(parent: str, manifests: dict[str, dict[str, Any]]) -> list[str]:
    """The offline variants a strip's phase or method setting picks."""
    lines = []
    for suffix, setting in VARIANT_SETTING.items():
        variant = manifests.get(parent + suffix)
        if variant is None:
            continue
        note = (
            f"The offline form of *{title(parent)}*: the strip uses it when its "
            f"`{setting}` setting asks for it, so it is not in the menu."
        )
        lines += _strip(variant, "#####", note=note)
    return lines


def builtin_manifests(registry: Registry | None = None) -> list[dict[str, Any]]:
    """The built-in strips' manifests (no plugins or custom scripts)."""
    registry = registry or Registry.from_entry_points()
    return [manifest_to_dict(registry.get(n).manifest) for n in registry.names()
            if node_origin(registry.get(n)) == "builtin"]  # fmt: skip


def render(manifests: list[dict[str, Any]] | None = None) -> str:
    manifests = manifests if manifests is not None else builtin_manifests()
    by_name = {m["name"]: m for m in manifests}
    doc = PipelineDoc(manifests)
    lines = [INTRO]

    def section(heading: str, names: list[str], intro: str = "") -> None:
        nonlocal lines
        lines += [f"## {heading}", ""] + ([intro, ""] if intro else [])
        for name in names:
            lines += _strip(by_name[name], "###")

    sources = sorted(n for n, m in by_name.items() if m["role"] == "source")
    section("Input", sources, "The Input strip's modes: where the signal comes from.")
    for heading, submenus in doc.palette_sections():
        lines += [f"## {heading}", ""]
        for label, names in submenus:
            if label:
                lines += [f"### {label}", ""]
            level = "####" if label else "###"
            for name in names:
                lines += _strip(by_name[name], level)
                lines += _variants(name, by_name)
    probes = sorted(n for n, m in by_name.items() if m["role"] == "probe")
    section("Taps", probes, "What the window's views read from a strip (probe "
            "taps); the window adds them, not the menu.")  # fmt: skip
    return "\n".join(lines).rstrip() + "\n"


def listed(text: str) -> set[str]:
    """The node names a rendered reference has an entry for."""
    return {line.split("`")[1] for line in text.splitlines()
            if line.startswith("`") and " · " in line}  # fmt: skip


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-o", "--output", type=Path, help="write here (else stdout)")
    args = parser.parse_args()
    text = render()
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
