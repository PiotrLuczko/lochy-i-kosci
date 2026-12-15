#!/usr/bin/env python3
"""Tests of the translator that turns the Polish source text into another language."""

from __future__ import annotations

import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "build"))

from i18n import MissingTranslationError, Translator, load_translator, normalize  # noqa: E402


class TestTranslator(unittest.TestCase):
    def test_source_language_returns_the_message_itself(self):
        translator = load_translator("pl")
        for message in ["Karta postaci", "  dwie\n  linie ", "50 %%", ""]:
            self.assertIs(translator.translate(message), message)

    def test_english_returns_the_catalog_entry(self):
        self.assertEqual(Translator("en", {"Karta postaci": "Character sheet"}).translate("Karta postaci"),
                         "Character sheet")

    def test_english_ignores_whitespace_layout(self):
        self.assertEqual(Translator("en", {"Karta postaci": "Character sheet"}).translate("Karta\n    postaci "),
                         "Character sheet")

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
