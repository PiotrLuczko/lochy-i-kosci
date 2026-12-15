"""Translates the Polish source text of the game into another language.

The Polish text in templates, data and scripts is the source; the other languages
live in catalogs under i18n/, keyed by the normalized Polish text.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOGS = ROOT / "i18n"

SOURCE_LANGUAGE = "pl"
LANGUAGES = ("pl", "en")

WHITESPACE = re.compile(r"\s+")


class MissingTranslationError(KeyError):
    """The catalog of a language has no entry for a message."""


def normalize(message: str) -> str:
    """The catalog key of a message: whitespace runs become one space, the ends are trimmed."""
    return WHITESPACE.sub(" ", message).strip()


@dataclass(frozen=True)
class Translator:
    language: str
    catalog: Mapping[str, str]

    def translate(self, message: str) -> str:
        if self.language == SOURCE_LANGUAGE:
            return message
        key = normalize(message)
        if key not in self.catalog:
            raise MissingTranslationError(message)
        return self.catalog[key]


def load_translator(language: str) -> Translator:
    if language not in LANGUAGES:
        raise ValueError(f"unknown language: {language}")
    if language == SOURCE_LANGUAGE:
        return Translator(language, {})
    catalog = json.loads((CATALOGS / f"{language}.json").read_text(encoding="utf-8"))
    return Translator(language, catalog)
