#!/usr/bin/env python3
"""
Checks that the content of `data/*.json` actually reached the PDF.

Why a separate tool: `make check-layout` measures how far the ink reaches on the page,
so it catches a sheet that spills over the paper. It cannot see text swallowed
*inside* an element, though, and `.page` and `.zine-panel` have `overflow: hidden`. A
booklet panel can therefore cut off the last three rows of a table and still measure clean.
That is exactly how the gold and gem tables once disappeared.

We check the ends of entries: clipping takes the end away, so if the last row of a table
is in the PDF, the rest is there too.

    python3 build/check_content.py --language pl

A translated edition is checked against the translated data, and every one of its PDFs
must be free of Polish words: a message the catalog missed shows up here.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "out"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from i18n import LANGUAGES, POLISH_LETTERS, SOURCE_LANGUAGE, load_translator, translate_data  # noqa: E402
from output_names import localized_name  # noqa: E402


POLISH_WORD = re.compile(rf"\w*{POLISH_LETTERS.pattern}\w*")
DATA_FILES = ("monsters", "treasures", "events", "spells", "classes", "drawing")


def load(name: str) -> dict:
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


def polish_words(text: str) -> list[str]:
    return POLISH_WORD.findall(text)


def normalize(text: str) -> str:
    """The PDF breaks lines and inserts hyphens, so we compare loosely."""
    text = re.sub(r"<[^>]+>", "", text)
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("­", "").replace("‑", "-")
    return re.sub(r"\s+", " ", text).strip()


def pdf_text(path: Path) -> str:
    result = subprocess.run(["pdftotext", str(path), "-"],
                           capture_output=True, text=True, check=True)
    return normalize(result.stdout)


def expected_entries(language: str) -> dict[str, list[tuple[str, str]]]:
    """Map: PDF path pattern under out/<language>/ -> list of (description, fragment that must be found).

    We take the last entries of the tables: clipping eats the end, not the beginning.
    """
    translate = load_translator(language).translate
    monsters, treasures, events, spells, classes, drawing = (
        translate_data(load(name), translate) for name in DATA_FILES)

    def last_entry(items, field_name="text"):
        return normalize(items[-1][field_name])

    tables = [
        ("monsters level 3, row 12", normalize(monsters["level3"][-1]["ability_text"])),
        ("chest, row 12", normalize(treasures["chest"][-1]["effect"])),
        ("gem, row 6", normalize(treasures["gem"][-1]["name"])),
        ("gold, row 6", normalize(treasures["gold"][-1]["name"])),
        ("potion, row 6", normalize(treasures["potion"][-1]["effect"])),
        ("altar, row 6", normalize(treasures["altar"][-1]["effect"])),
        ("merchant, row 6", normalize(treasures["merchant"][-1]["effect"])),
        ("traps, row 12", normalize(events["traps"][-1]["penalty"])),
        ("riddles, row 12", last_entry(events["riddles"])),
        ("dungeon entrance, row 6", last_entry(events["dungeon_entrance"])),
    ]
    def name(identifier):
        return localized_name(identifier, language)

    a4, pocket, rpg = name("a4"), name("pocket"), name("rpg")
    return {
        f"*/{a4}/*{name('random-tables')}.pdf": tables,
        f"{rpg}/{a4}/*{name('classes-and-spells')}.pdf": [
            ("mage spells, row 6", normalize(spells["mage"][-1]["effect"])),
            ("priest spells, row 6", normalize(spells["priest"][-1]["effect"])),
            ("advancement of the last class", normalize(classes["rpg"][-1]["advancement"])),
            ("last boss ability", normalize(monsters["bosses"]["abilities"][-1])),
        ],
        f"*/{a4}/*{name('grid')}.pdf": [
            ("room shape, row 12", last_entry(drawing["rooms"])),
            ("contents, row 12", last_entry(drawing["contents"])),
            ("direction, row 6", last_entry(drawing["direction"])),
            ("dungeon level, last point", normalize(drawing["dungeon_level"][-1])),
            ("key and end, last point", normalize(drawing["key_and_end"][-1])),
        ],
        f"{rpg}/{pocket}/{name('zine-rules')}.pdf": [
            ("advancement of the last class", normalize(classes["rpg"][-1]["advancement"])),
            ("last XP level", normalize(classes["rpg_levels"][-1]["reward"])),
        ],
        f"{rpg}/{pocket}/{name('zine-spells')}.pdf": [
            ("mage spells, row 6", normalize(spells["mage"][-1]["name"])),
            ("priest spells, row 6", normalize(spells["priest"][-1]["name"])),
        ],
        # The block letter sits in its own <b>, so pdftotext separates it from the word "BLOK".
        # We take the range of positions instead, without the word before it: it is one run of text,
        # the same in every language, and disappears with the block.
        f"*/{pocket}*/{name('zine-no-dice')}.pdf": [
            ("last block of the random number table (positions 451-600)", "451–600"),
        ],
    }


def check_reproducibility(pdf: Path) -> str | None:
    """Whether the file has fixed metadata: without it every build dirties the repo.

    Chrome writes the moment of rendering, and pdfunite a random /ID, so two runs on
    unchanged data gave files that differed byte for byte. `out/` is in the repo, so
    every `make all` dirtied all 40 files.
    """
    pdf_bytes = pdf.read_bytes()
    # pdfunite writes no dates into the merged kit: we check only what the file
    # actually contains, and each such field must be fixed.
    if re.search(rb"/CreationDate", pdf_bytes) and re.search(rb"/CreationDate\s*\(D:20000101000000", pdf_bytes) is None:
        return "creation date not zeroed"
    if re.search(rb"/ModDate", pdf_bytes) and re.search(rb"/ModDate\s*\(D:20000101000000", pdf_bytes) is None:
        return "modification date not zeroed"
    if re.search(rb"/ID\s*\[", pdf_bytes) and re.search(rb"/ID \[<0{32}> <0{32}>\]", pdf_bytes) is None:
        return "/ID not fixed"
    structure_nodes = re.findall(rb"\(node(\d{8})\)", pdf_bytes)
    if structure_nodes and min(structure_nodes) != b"00000001":
        return "structure nodes not renumbered"
    return None


def irreproducible_files(root: Path) -> list[str]:
    problems = []
    for pdf in sorted(root.glob("*/*/*.pdf")):
        problem = check_reproducibility(pdf)
        if problem:
            problems.append(f"{pdf.relative_to(OUT)}: {problem}, the build is not reproducible")
    return problems


def untranslated_files(root: Path) -> list[str]:
    """The PDFs of a translated edition that still show Polish words."""
    problems = []
    for pdf in sorted(root.glob("*/*/*.pdf")):
        words = polish_words(pdf_text(pdf))
        if words:
            problems.append(f"{pdf.relative_to(OUT)}: Polish words left: {' '.join(words[:8])}")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description="Checks that the content of data/ reached the PDFs")
    ap.add_argument("--language", choices=LANGUAGES, default=SOURCE_LANGUAGE, help="which edition to check")
    args = ap.parse_args()
    root = OUT / args.language
    if not root.exists():
        print(f"No {root.relative_to(ROOT)}/: run `make all` first.", file=sys.stderr)
        return 2

    missing_entries = irreproducible_files(root)
    if args.language != SOURCE_LANGUAGE:
        missing_entries += untranslated_files(root)
    checked = 0
    for pattern, entries in expected_entries(args.language).items():
        pdfs = sorted(root.glob(pattern))
        if not pdfs:
            missing_entries.append(f"no PDF matches {pattern}")
            continue
        for pdf in pdfs:
            text_content = pdf_text(pdf)
            for description, fragment in entries:
                checked += 1
                if fragment and fragment not in text_content:
                    missing_entries.append(
                        f"{pdf.relative_to(OUT)}: \"{description}\" did not make it, "
                        f"missing fragment: {fragment[:70]}"
                    )

    print(f"Checked {checked} content fragments in {len(list(root.glob('*/*/*.pdf')))} files.")
    for entry in missing_entries:
        print("MISSING:", entry, file=sys.stderr)
    print("Content check:", "OK" if not missing_entries else f"{len(missing_entries)} missing")
    return 1 if missing_entries else 0


if __name__ == "__main__":
    raise SystemExit(main())
