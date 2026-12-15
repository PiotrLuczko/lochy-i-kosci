"""Translates the Polish source text of the game into another language.

The Polish text in templates, data and scripts is the source; the other languages
live in catalogs under i18n/, keyed by the normalized Polish text.
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOGS = ROOT / "i18n"

SOURCE_LANGUAGE = "pl"
LANGUAGES = ("pl", "en")

WHITESPACE = re.compile(r"\s+")
# The letters of the source language that no other edition may show.
POLISH_LETTERS = re.compile("[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")

# The keys of data/*.json whose text reaches the printed sheets.
TRANSLATED_FIELDS = frozenset({
    "_rule", "abilities", "ability", "ability_text", "advancement", "boss", "description",
    "dungeon_adjective", "dungeon_level", "dungeon_noun", "effect", "epithet", "equipment",
    "final_loot", "final_phases", "key_and_end", "loot", "name", "name_prefix", "name_suffix",
    "penalty", "price", "quest_reason", "resistances", "return_to_boss", "reward", "test",
    "text", "value",
})
# The simulator's machine descriptions: never printed, so they keep their identifiers.
MACHINE_FIELDS = frozenset({"effect", "sim_effect"})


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
        # the key is trimmed, but a space at the edge of a message joins it to its neighbour
        leading = message[: len(message) - len(message.lstrip())]
        trailing = message[len(message.rstrip()):]
        return leading + self.catalog[key] + trailing


def translate_data(data: dict, translate: Callable[[str], str]) -> dict:
    """A deep copy of the data with the printed fields translated.

    Numbers, identifiers and the machine fields stay as they are, so the same rules
    apply in every language.
    """
    return _translated(data, "", translate)


def _translated(value, key: str, translate: Callable[[str], str]):
    if isinstance(value, str):
        return translate(value) if key in TRANSLATED_FIELDS else value
    if key in MACHINE_FIELDS:
        return copy.deepcopy(value)
    if isinstance(value, dict):
        return {inner_key: _translated(inner, inner_key, translate) for inner_key, inner in value.items()}
    if isinstance(value, list):
        # the items of a list are printed or not as the key of the whole list says
        return [_translated(item, key, translate) for item in value]
    return value


def load_translator(language: str) -> Translator:
    if language not in LANGUAGES:
        raise ValueError(f"unknown language: {language}")
    if language == SOURCE_LANGUAGE:
        return Translator(language, {})
    catalog = json.loads((CATALOGS / f"{language}.json").read_text(encoding="utf-8"))
    return Translator(language, catalog)
