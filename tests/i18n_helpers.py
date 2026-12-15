"""Translators and renders shared by the translation tests."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "build"))

from build import Document, build_environment, load_data, manifest, render_html  # noqa: E402
from i18n import SOURCE_LANGUAGE, normalize, translate_data  # noqa: E402

MARKER_OPEN, MARKER_CLOSE = "⟦", "⟧"


class MarkerTranslator:
    """Wraps every message in ⟦…⟧, so a test can tell the translated text from the rest."""

    language = "en"

    def translate(self, message: str) -> str:
        return f"{MARKER_OPEN}{message}{MARKER_CLOSE}"


class RecordingTranslator:
    """Keeps the source text and remembers the catalog key of every message it was asked for."""

    language = SOURCE_LANGUAGE

    def __init__(self) -> None:
        self.messages: set[str] = set()

    def translate(self, message: str) -> str:
        self.messages.add(normalize(message))
        return message


def render_all_documents(translator) -> list[tuple[Document, str]]:
    """Every sheet of every system rendered to HTML in the translator's language, without Chrome."""
    data = load_data()
    environment = build_environment("full", translate_data(data, translator.translate), translator)
    return [(document, render_html(document, environment))
            for document in manifest(data, translator.translate)]
