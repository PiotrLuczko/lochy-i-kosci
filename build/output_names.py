"""Folder and file names of the printed kit in each language.

The code names systems, formats and sheets with English identifiers. The Polish kit keeps the names it
was first published with, so links to its PDFs keep working; any other language uses the identifiers.
"""

from __future__ import annotations

POLISH = "pl"

POLISH_NAMES = {
    "kids": "dzieci",
    "pocket": "kieszonkowe",
    "pocket-no-dice": "kieszonkowe-bez-kostek",
    "KIT": "KOMPLET",
}


def localized_name(identifier: str, language: str) -> str:
    """The folder or file name under which `identifier` is published in `language`."""
    if language == POLISH:
        return POLISH_NAMES.get(identifier, identifier)
    return identifier


def kit_file_name(system: str, language: str) -> str:
    """The file that joins all A4 sheets of one system."""
    return f"{localized_name('KIT', language)}-{localized_name(system, language)}.pdf"
