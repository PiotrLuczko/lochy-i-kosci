#!/usr/bin/env python3
"""Tests of the content check that reads the finished PDFs of one language edition."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "build"))

import check_content  # noqa: E402
from build import fix_metadata  # noqa: E402
from i18n import POLISH_LETTERS  # noqa: E402


def tagged_pdf(first_node: int) -> bytes:
    """The structure tree of a tagged PDF as Chrome writes it, numbered from `first_node`."""
    nodes = (first_node, first_node + 1, first_node + 3)
    elements = b"".join(b"<</Type /StructElem /ID (node%08d)>>\n" % node for node in nodes)
    id_tree = b"<</IDTree <</Names [" + b" ".join(b"(node%08d) 9 0 R" % node for node in nodes) + b"]>>>>\n"
    return b"%PDF-1.7\n" + elements + id_tree


def with_fixed_metadata(pdf_bytes: bytes) -> bytes:
    with tempfile.TemporaryDirectory() as directory:
        pdf = Path(directory) / "sheet.pdf"
        pdf.write_bytes(pdf_bytes)
        fix_metadata(pdf)
        return pdf.read_bytes()


def reproducibility_problem(pdf_bytes: bytes) -> str | None:
    with tempfile.TemporaryDirectory() as directory:
        pdf = Path(directory) / "sheet.pdf"
        pdf.write_bytes(pdf_bytes)
        return check_content.check_reproducibility(pdf)


class TestContentCheck(unittest.TestCase):
    def test_english_edition_expects_english_fragments(self):
        for pattern, entries in check_content.expected_entries("en").items():
            for description, fragment in entries:
                self.assertNotRegex(fragment, POLISH_LETTERS, f"{pattern}: {description}")

    def test_polish_words_are_the_words_with_polish_letters(self):
        self.assertEqual(check_content.polish_words("Bral-mir Łamikość, Warrior of Zatoka Beczek"),
                         ["Łamikość"])



class TestReproducibleStructure(unittest.TestCase):
    """Chrome numbers the structure elements of a tagged PDF from a global DOM node counter,
    which now and then starts one lower: the same sheet came out with different bytes."""

    def test_renders_numbered_from_different_nodes_give_the_same_bytes(self):
        self.assertEqual(with_fixed_metadata(tagged_pdf(160)), with_fixed_metadata(tagged_pdf(161)))

    def test_renumbering_keeps_the_file_length(self):
        self.assertEqual(len(with_fixed_metadata(tagged_pdf(161))), len(tagged_pdf(161)))

    def test_content_check_reports_unnumbered_structure(self):
        self.assertIsNotNone(reproducibility_problem(tagged_pdf(161)))
        self.assertIsNone(reproducibility_problem(with_fixed_metadata(tagged_pdf(161))))


if __name__ == "__main__":
    unittest.main()
