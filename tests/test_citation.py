"""CITATION.cff and .zenodo.json name the same authors (M12.10, Zenodo DOI).

Zenodo's GitHub integration archives each published release and reads
`.zenodo.json` (it wins over `CITATION.cff`); GitHub's *Cite this repository*
reads `CITATION.cff`. Both must say the same thing, and every ORCID iD must be
well formed (its check digit, ISO 7064 MOD 11-2).
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parents[1]
CFF = yaml.safe_load((ROOT / "CITATION.cff").read_text(encoding="utf-8"))
ZENODO = json.loads((ROOT / ".zenodo.json").read_text(encoding="utf-8"))
ORCID_URL = "https://orcid.org/"


def orcid_ok(orcid: str) -> bool:
    """The check digit of an ORCID iD (ORCID's own algorithm, ISO 7064 MOD 11-2)."""
    digits = orcid.replace("-", "")
    if len(digits) != 16 or not digits[:15].isdigit():
        return False
    total = 0
    for d in digits[:15]:
        total = (total + int(d)) * 2
    check = (12 - total % 11) % 11
    return digits[15] == ("X" if check == 10 else str(check))


def test_the_orcid_check_digit_is_checked() -> None:
    assert orcid_ok("0000-0002-1825-0097")  # ORCID's documented example
    assert not orcid_ok("0000-0002-1825-0098")
    assert not orcid_ok("0000-0002-1825-009")


def test_both_files_name_the_same_authors_in_the_same_order() -> None:
    cff = [
        (f"{a['family-names']}, {a['given-names']}", a["affiliation"],
         a["orcid"].removeprefix(ORCID_URL))
        for a in CFF["authors"]
    ]  # fmt: skip
    zenodo = [(c["name"], c["affiliation"], c["orcid"]) for c in ZENODO["creators"]]
    assert cff == zenodo
    for _, _, orcid in cff:
        assert orcid_ok(orcid), orcid
    for author in CFF["authors"]:
        assert author["orcid"].startswith(ORCID_URL)


def test_the_contact_is_an_author() -> None:
    assert CFF["contact"]
    for person in CFF["contact"]:
        assert person in CFF["authors"]


def test_title_licence_and_keywords_agree() -> None:
    assert CFF["title"] == ZENODO["title"]
    assert CFF["license"] == ZENODO["license"] == "GPL-3.0-or-later"
    assert CFF["keywords"] == ZENODO["keywords"]
    assert ZENODO["upload_type"] == "software"
    assert " ".join(CFF["abstract"].split()) == ZENODO["description"]
