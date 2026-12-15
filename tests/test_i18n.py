#!/usr/bin/env python3
"""Tests of the translator that turns the Polish source text into another language."""

from __future__ import annotations

import dataclasses
import random
import re
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "build"))
sys.path.insert(0, str(ROOT / "tests"))

from i18n import (LANGUAGES, POLISH_LETTERS, MissingTranslationError, Translator,  # noqa: E402
                  load_translator, normalize, translate_data)
from build import OUT, build_environment, load_data, output_path, parse_arguments  # noqa: E402
from i18n_sources import all_messages  # noqa: E402
from i18n_helpers import (MarkerTranslator, RecordingTranslator, render_all_documents,  # noqa: E402
                          visible_text, visible_text_outside_markers)
import example_game  # noqa: E402

# Catalog entries whose numbers differ from the source on purpose: each one needs its reason beside it.
NUMBER_EXCEPTIONS: frozenset[str] = frozenset()
MARKUP_AND_PLACEHOLDERS = re.compile(r"</?\w+[^>]*>|&\w+;|%\(\w+\)s|%%|\{\w*\}")
# Letters on the page that are not words of any language.
ALLOWED_UNMARKED: frozenset[str] = frozenset()
# The words of the example game: the game itself is what lies under them.
PRINTED_TEXT = frozenset({"description", "name", "hero_class", "monster", "quest_name", "boss_name"})


class TestTranslator(unittest.TestCase):
    def test_source_language_returns_the_message_itself(self):
        translator = load_translator("pl")
        for message in ["Karta postaci", "  dwie\n  linie ", "50 %%", ""]:
            self.assertIs(translator.translate(message), message)

    def test_english_returns_the_catalog_entry(self):
        self.assertEqual(Translator("en", {"Karta postaci": "Character sheet"}).translate("Karta postaci"),
                         "Character sheet")

    def test_english_ignores_whitespace_layout(self):
        self.assertEqual(Translator("en", {"Karta postaci": "Character sheet"}).translate("Karta\n    postaci"),
                         "Character sheet")

    def test_english_keeps_the_whitespace_around_the_message(self):
        translator = Translator("en", {"Lochy i Kości ·": "Dungeons & Dice ·"})
        self.assertEqual(translator.translate("Lochy i Kości · ") + "Quick Dungeon", "Dungeons & Dice · Quick Dungeon")

    def test_english_without_entry_raises(self):
        with self.assertRaises(MissingTranslationError):
            Translator("en", {}).translate("Brak")

    def test_unknown_language_raises(self):
        with self.assertRaises(ValueError):
            load_translator("de")

    def test_normalize_is_idempotent_for_any_text(self):
        rng = random.Random(7)
        for _ in range(500):
            text = "".join(rng.choice(" \n\tabąż%<>") for _ in range(rng.randint(0, 24)))
            self.assertEqual(normalize(normalize(text)), normalize(text))


class TestLanguageInBuild(unittest.TestCase):
    def test_output_path_uses_polish_names_for_polish(self):
        self.assertEqual(output_path("pl", "kids", "pocket", "01-rules"),
                         OUT / "pl" / "dzieci" / "kieszonkowe" / "01-zasady.pdf")

    def test_output_path_uses_identifiers_for_english(self):
        self.assertEqual(output_path("en", "kids", "pocket", "01-rules"),
                         OUT / "en" / "kids" / "pocket" / "01-rules.pdf")

    def test_html_lang_follows_language(self):
        environment = build_environment("full", load_data(), MarkerTranslator())
        html = environment.from_string('{% extends "base.html.j2" %}').render(title="x")
        self.assertIn('<html lang="en"', html)

    def test_language_option_leaves_the_systems_alone(self):
        arguments = parse_arguments(["--language", "en", "kids"])
        self.assertEqual((arguments.language, arguments.systems), (["en"], ["kids"]))

    def test_every_language_is_built_by_default(self):
        self.assertEqual(parse_arguments(["kids"]).language, list(LANGUAGES))



class TestCatalog(unittest.TestCase):
    def test_every_runtime_message_is_extracted(self):
        recorder = RecordingTranslator()
        render_all_documents(recorder)
        self.assertEqual(sorted(recorder.messages - all_messages(load_data())), [])

    def test_catalog_has_no_dead_entries(self):
        self.assertEqual(sorted(set(load_translator("en").catalog) - all_messages(load_data())), [])

    def test_catalog_covers_every_message(self):
        self.assertEqual(sorted(all_messages(load_data()) - set(load_translator("en").catalog)), [])

    def test_english_documents_have_no_polish_letters(self):
        for document, page in render_all_documents(load_translator("en")):
            self.assertNotRegex(visible_text(page), POLISH_LETTERS,
                                f"{document.system}/{document.format}/{document.stem}")

    def test_translation_keeps_numbers(self):
        for key, value in load_translator("en").catalog.items():
            if key not in NUMBER_EXCEPTIONS:
                self.assertEqual(Counter(re.findall(r"\d+", key)), Counter(re.findall(r"\d+", value)), key)

    def test_translation_keeps_markup_and_placeholders(self):
        for key, value in load_translator("en").catalog.items():
            self.assertEqual(Counter(MARKUP_AND_PLACEHOLDERS.findall(key)),
                             Counter(MARKUP_AND_PLACEHOLDERS.findall(value)), key)


class TestMarkedText(unittest.TestCase):
    def test_all_printed_text_is_marked(self):
        for document, page in render_all_documents(MarkerTranslator()):
            leftover = re.findall(r"[^\W\d_]{2,}", visible_text_outside_markers(page))
            self.assertEqual([w for w in leftover if w not in ALLOWED_UNMARKED], [],
                             f"{document.system}/{document.stem}")


class TestTranslatedData(unittest.TestCase):
    def test_only_printed_fields_are_translated(self):
        data = {"name": "Szczur", "id": "rat", "abilities": ["Gryzie."], "_description": "Notatka.",
                "sim_effect": {"test": "mind"}, "effect": {"life": 1}, "rows": [{"text": "Drzwi."}]}
        self.assertEqual(translate_data(data, MarkerTranslator().translate),
                         {"name": "⟦Szczur⟧", "id": "rat", "abilities": ["⟦Gryzie.⟧"],
                          "_description": "Notatka.", "sim_effect": {"test": "mind"}, "effect": {"life": 1},
                          "rows": [{"text": "⟦Drzwi.⟧"}]})

    def test_source_language_leaves_the_data_as_it_is(self):
        data = load_data()
        self.assertEqual(translate_data(data, load_translator("pl").translate), data)

    def test_fields_left_untranslated_have_no_polish_letters(self):
        marked = translate_data(load_data(), MarkerTranslator().translate)
        leftovers = [f"{key}: {text}" for key, text in texts_by_key(marked)
                     if not key.startswith("_") and not text.startswith("⟦") and POLISH_LETTERS.search(text)]
        self.assertEqual(leftovers, [])

    def test_example_game_is_the_same_in_every_translation(self):
        data = load_data()
        for system in ("crawl", "rpg"):
            source = example_game.template_data(system, data, load_translator("pl").translate)
            marked = example_game.template_data(system, data, MarkerTranslator().translate)
            self.assertEqual(without_printed_text(source), without_printed_text(marked), system)


def texts_by_key(value, key=""):
    """Every string in the data, with the key it sits under."""
    if isinstance(value, str):
        yield key, value
    elif isinstance(value, dict):
        for inner_key, inner_value in value.items():
            yield from texts_by_key(inner_value, inner_key)
    elif isinstance(value, list):
        for item in value:
            yield from texts_by_key(item, key)


def without_printed_text(value):
    """The example game without its words: the rolls, the moves and the result."""
    if dataclasses.is_dataclass(value):
        value = dataclasses.asdict(value)
    if isinstance(value, dict):
        return {key: without_printed_text(inner) for key, inner in value.items() if key not in PRINTED_TEXT}
    if isinstance(value, list):
        return [without_printed_text(item) for item in value]
    return value


if __name__ == "__main__":
    unittest.main(verbosity=2)
