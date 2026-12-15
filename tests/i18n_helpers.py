"""Translators and renders shared by the translation tests."""

from __future__ import annotations

import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "build"))

from build import Document, build_environment, load_data, manifest, render_html  # noqa: E402
from i18n import SOURCE_LANGUAGE, normalize, translate_data  # noqa: E402

MARKER_OPEN, MARKER_CLOSE = "⟦", "⟧"
INNERMOST_MARKED = re.compile(f"{MARKER_OPEN}[^{MARKER_OPEN}{MARKER_CLOSE}]*{MARKER_CLOSE}")
# The icon sprite holds no text, so SVG stays: its <text> labels are printed like any other.
INVISIBLE = re.compile(r"<(style|title)\b.*?</\1>|<!--.*?-->", re.DOTALL)
TAG = re.compile(r"<[^>]+>")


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


def visible_text(page: str) -> str:
    """The text a reader sees on the page: no styles, no tags, entities decoded."""
    # a tag becomes a space, so the letters of neighbouring cells do not run into one word
    return html.unescape(TAG.sub(" ", INVISIBLE.sub(" ", page)))


def visible_text_outside_markers(page: str) -> str:
    """The visible text that no translation produced: ⟦…⟧ fragments are dropped, the innermost first."""
    text = visible_text(page)
    while (unwrapped := INNERMOST_MARKED.sub(" ", text)) != text:
        text = unwrapped
    return text


def render_all_documents(translator) -> list[tuple[Document, str]]:
    """Every sheet of every system rendered to HTML in the translator's language, without Chrome."""
    data = load_data()
    environment = build_environment("full", translate_data(data, translator.translate), translator)
    return [(document, render_html(document, environment))
            for document in manifest(data, translator.translate)]
