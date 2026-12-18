"""Dependency licence audit (M12.10): every package MeegXer installs, and
whether its licence lets it be combined with MeegXer's GPL-3.0-or-later.

The packages are the runtime closure of MeegXer's six packages in
``uv.lock`` (their dependencies, transitively, on every platform; the
development groups left out). Each one's licence is read from its installed
metadata (``License-Expression``, else ``License``, else the trove
classifiers) and named by its SPDX identifier, or from its licence file
where the metadata names none (``READ``). A package some platforms do not
install takes the licence its PyPI page gives (``ELSEWHERE``), on every
platform, so the table does not depend on where it is made.

    uv run python tools/licence_audit.py            # the table, and any problem
    uv run python tools/licence_audit.py --write    # update docs/LICENSES.md

``tests/test_licence_audit.py`` fails when a package's licence is unknown
or not GPL-3.0-compatible, or when ``docs/LICENSES.md``'s table is not what
``--write`` would write: a new dependency is looked at in the PR that adds it.
"""

from __future__ import annotations

import argparse
import sys
import tomllib
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "uv.lock"
DOC = ROOT / "docs" / "LICENSES.md"
BEGIN = "<!-- licence-audit: begin (tools/licence_audit.py --write) -->"
END = "<!-- licence-audit: end -->"
SHIPPED = ("meegxer", "meegxer-cli", "meegxer-core", "meegxer-gui",
           "meegxer-nodes", "meegxer-plugins")  # fmt: skip

# Licences that can be combined with GPL-3.0-or-later (the FSF's list of
# GPL-compatible licences; Apache-2.0 and the LGPL and MPL-2.0 with GPL-3.0).
COMPATIBLE = {
    "0BSD", "Apache-2.0", "Apache-2.0 WITH LLVM-exception", "BSD-2-Clause",
    "BSD-3-Clause", "CC0-1.0", "GPL-2.0-or-later", "GPL-3.0-only",
    "GPL-3.0-or-later", "HPND", "ISC", "LGPL-2.0-or-later", "LGPL-2.1-or-later",
    "LGPL-3.0-only", "LGPL-3.0-or-later", "MIT", "MIT-0", "MIT-CMU", "MPL-2.0",
    "PSF-2.0", "Unlicense", "Zlib",
}  # fmt: skip

# What a package's ``License`` field or classifier says, as SPDX. Only
# spellings met in MeegXer's dependencies; a new one is reported unknown.
SPELLINGS = {
    "3-clause bsd license": "BSD-3-Clause",
    "apache 2.0": "Apache-2.0",
    "apache license, 2.0": "Apache-2.0",
    "apache software license": "Apache-2.0",
    "bsd (3-clause)": "BSD-3-Clause",
    "bsd 3-clause license": "BSD-3-Clause",
    "gnu lesser general public license v2 or later (lgplv2+)": "LGPL-2.0-or-later",
    "gnu lesser general public license v3 (lgplv3)": "LGPL-3.0-only",
    "isc license": "ISC",
    "isc license (iscl)": "ISC",
    "lgplv2+": "LGPL-2.0-or-later",
    "lgplv3": "LGPL-3.0-only",
    "mit license": "MIT",
    "mozilla public license 2.0 (mpl 2.0)": "MPL-2.0",
    "python software foundation license": "PSF-2.0",
}

# Packages whose metadata names no licence in a form above, read from their
# own licence files (the version in uv.lock), checked 2026-12-18.
READ = {
    "colorama": "BSD-3-Clause",
    "cycler": "BSD-3-Clause",
    "jinja2": "BSD-3-Clause",
    "kiwisolver": "BSD-3-Clause",
    "matplotlib": "PSF-2.0",  # matplotlib's licence, based on the PSF's
    "numba": "BSD-2-Clause",  # its vendored code: LICENSES.third-party
    "python-dateutil": "Apache-2.0 AND BSD-3-Clause",  # older code BSD
    "scipy": "BSD-3-Clause",
}

# Packages that some platforms do not install (macOS, Linux, Windows or
# PyPy only): the licence their PyPI page gives (the version in uv.lock),
# checked 2026-12-18. Used on every platform, so the table is the same
# wherever it is made.
ELSEWHERE = {
    "cffi": "MIT-0",
    "evdev": "BSD-3-Clause",
    "pycparser": "BSD-3-Clause",
    "pyobjc-core": "MIT",
    "pyobjc-framework-applicationservices": "MIT",
    "pyobjc-framework-cocoa": "MIT",
    "pyobjc-framework-coretext": "MIT",
    "pyobjc-framework-quartz": "MIT",
    "python-xlib": "LGPL-2.0-or-later",
    "tzdata": "Apache-2.0",
}


def closure(lock: Path = LOCK) -> list[str]:
    """The packages MeegXer's six install, on any platform, sorted."""
    packages = {p["name"]: p for p in tomllib.loads(lock.read_text("utf-8"))["package"]}
    Need = tuple[str, tuple[str, ...]]  # a package, with the extras asked of it
    seen: set[Need] = set()
    todo: list[Need] = [(name, ()) for name in SHIPPED]
    while todo:
        name, extras = todo.pop()
        package = packages[name]
        edges = list(package.get("dependencies", []))
        for extra in extras:
            edges += package.get("optional-dependencies", {}).get(extra, [])
        for edge in edges:
            need: Need = (edge["name"], tuple(edge.get("extra", ())))
            if need not in seen:
                seen.add(need)
                todo.append(need)
    return sorted({n for n, _ in seen} - set(SHIPPED))


def spdx(text: str) -> str | None:
    """``text`` as an SPDX expression, when it is one or a known spelling."""
    text = text.strip()
    if text.lower() in SPELLINGS:
        return SPELLINGS[text.lower()]
    words = text.replace("(", " ").replace(")", " ").split()
    ids = [w for w in words if w not in ("AND", "OR", "WITH")]
    known = COMPATIBLE | {"GPL-2.0-only", "LLVM-exception"}
    if ids and all(i in known for i in ids):
        return text
    return None


def licence(name: str) -> tuple[str | None, str]:
    """The package's licence (SPDX, or None when unknown) and where it was
    read: metadata, licence file, or PyPI."""
    if name in ELSEWHERE:
        return ELSEWHERE[name], "PyPI (some platforms only)"
    if name in READ:
        return READ[name], "licence file"
    try:
        meta = distribution(name).metadata
    except PackageNotFoundError:
        return None, "not installed here, and not in ELSEWHERE"
    for field in (meta.get("License-Expression") or "", meta.get("License") or ""):
        found = spdx(field.splitlines()[0]) if field.strip() else None
        if found:
            return found, "metadata"
    classifiers = [c.split(" :: ")[-1] for c in meta.get_all("Classifier") or []
                   if c.startswith("License ::")]  # fmt: skip
    found_all = [spdx(c) for c in classifiers if c != "OSI Approved"]
    if found_all and all(found_all):
        return " OR ".join(sorted(set(f for f in found_all if f))), "metadata"
    return None, "metadata"


def compatible(expression: str) -> bool:
    """Whether MeegXer may combine with a package under ``expression``: for
    OR, one choice compatible; for AND, every part."""
    choices = [c.strip() for c in expression.split(" OR ")]
    return any(
        all(part.strip() in COMPATIBLE for part in choice.split(" AND "))
        for choice in choices
    )


def audit() -> tuple[list[tuple[str, str, str]], list[str]]:
    """The rows (package, licence, where read) and the problems."""
    rows, problems = [], []
    for name in closure():
        found, where = licence(name)
        if found is None:
            problems.append(f"{name}: licence unknown ({where}); read it and add it")
            rows.append((name, "unknown", where))
        else:
            if not compatible(found):
                problems.append(f"{name}: {found} is not GPL-3.0-compatible")
            rows.append((name, found, where))
    return rows, problems


def table(rows: list[tuple[str, str, str]]) -> str:
    lines = [f"{len(rows)} packages, on any platform.", "",
             "| Package | Licence (SPDX) | Read from |", "|---|---|---|"]  # fmt: skip
    lines += [f"| {n} | {lic} | {where} |" for n, lic, where in rows]
    return "\n".join(lines)


def written(doc: Path = DOC) -> str:
    text = doc.read_text("utf-8")
    return text[text.index(BEGIN) + len(BEGIN) : text.index(END)].strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--write", action="store_true",
                        help="update the table in docs/LICENSES.md")  # fmt: skip
    args = parser.parse_args(argv)
    rows, problems = audit()
    text = table(rows)
    if args.write:
        doc = DOC.read_text("utf-8")
        start, stop = doc.index(BEGIN) + len(BEGIN), doc.index(END)
        DOC.write_text(doc[:start] + "\n" + text + "\n" + doc[stop:], encoding="utf-8")
    else:
        print(text)
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
