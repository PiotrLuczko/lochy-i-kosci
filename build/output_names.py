"""Folder and file names of the printed kit in each language.

The code names systems, formats and sheets with English identifiers. The Polish kit keeps the names it
was first published with, so links to its PDFs keep working; any other language uses the identifiers.
"""

from __future__ import annotations

import re

POLISH = "pl"

POLISH_NAMES = {
    "kids": "dzieci",
    "pocket": "kieszonkowe",
    "pocket-no-dice": "kieszonkowe-bez-kostek",
    "KIT": "KOMPLET",
    "contents": "spis-tresci",
    "rules": "zasady",
    "character-sheet": "karta-postaci",
    "quest-sheet": "arkusz-wyprawy",
    "classes-and-spells": "klasy-i-czary",
    "maps": "mapy",
    "grid": "kratkownica",
    "random-tables": "tabele-losowe",
    "campaign-sheet": "arkusz-kampanii",
    "tokens-and-die": "znaczniki-i-kostka",
    "example-game": "przykladowa-rozgrywka",
    "zine-GAME-pocket-dungeon": "zine-GRA-loch-w-kieszeni",
    "zine-kids": "zine-dzieci",
    "zine-rules": "zine-zasady",
    "zine-tables": "zine-tabele",
    "zine-spells": "zine-czary",
    "zine-no-dice": "zine-bez-kostek",
}

# The number in front of a sheet sets its place in the merged kit and is quoted in the printed text.
NUMBERED_STEM = re.compile(r"(\d+-)?(.+)")


def localized_name(identifier: str, language: str) -> str:
    """The folder or file name under which `identifier` is published in `language`."""
    if language == POLISH:
        return POLISH_NAMES.get(identifier, identifier)
    return identifier


def localized_stem(stem: str, language: str) -> str:
    """The file name of a sheet in `language`: the same number, the name localized."""
    number, name = NUMBERED_STEM.fullmatch(stem).groups()
    return (number or "") + localized_name(name, language)


def kit_file_name(system: str, language: str) -> str:
    """The file that joins all A4 sheets of one system."""
    return f"{localized_name('KIT', language)}-{localized_name(system, language)}.pdf"
