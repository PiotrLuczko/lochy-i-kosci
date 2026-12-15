#!/usr/bin/env python3
"""
Builds the "Dungeons & Dice" PDF kit.

    python3 build/build.py                 # everything
    python3 build/build.py crawl rpg       # chosen systems
    python3 build/build.py --ink low       # ink-saving mode
    python3 build/build.py --keep-html     # keep the intermediate HTML to look at in a browser

Rendering: jinja2 -> HTML -> headless Chrome --print-to-pdf -> PDF.
At the end pdfunite merges the kit into one file to print in a single run.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dungeon import build_pocket_set, build_set  # noqa: E402
import random_table  # noqa: E402
import example_game  # noqa: E402
from i18n import LANGUAGES, SOURCE_LANGUAGE, Translator, load_translator, translate_data  # noqa: E402
from output_names import kit_file_name, localized_name, localized_stem  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "templates"
ASSETS = ROOT / "assets"
DATA = ROOT / "data"
HTML_DIR = ROOT / "build" / "_html"
OUT = ROOT / "out"

CHROME = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")

SYSTEMS = ("kids", "crawl", "rpg")

# Pages have a fixed height and `overflow: hidden`, so extra content disappears
# without a trace: that is how the gold and gem tables once vanished. In diagnostic
# mode we lift the clipping: content that does not fit spills onto an extra
# PDF page, and the page count check catches it at once.
DIAGNOSTIC_CSS = """
@page { size: 210mm 600mm !important; margin: 0 !important; }
.page  { overflow: visible !important; height: auto !important; min-height: 0 !important; }
.zine  { overflow: visible !important; height: auto !important; min-height: 0 !important; }
.zine-panel { overflow: visible !important; }
.instrukcja { height: auto !important; min-height: 0 !important; }
"""

# the sheet height in diagnostic mode, and the line the content has to stay above
DIAGNOSTIC_SHEET_MM = 600
VERTICAL_LIMIT_MM = {"a4": 297,
                    "pocket": 210, "pocket-no-dice": 210}


def system_names(translate: Callable[[str], str]) -> dict[str, str]:
    return {
        "kids": translate("Wyprawy Malucha"),
        "crawl": translate("Szybki Loch"),
        "rpg": translate("Pełna Wyprawa"),
    }


# ---------------------------------------------------------------- documents


@dataclass
class Document:
    stem: str              # English file name without extension, e.g. "04-maps"
    template: str
    title: str
    system: str
    format: str            # "a4" | "pocket" | "pocket-no-dice"
    pages: int            # expected number of pages, checked after rendering
    context: dict = field(default_factory=dict)
    landscape: bool = False
    language: str = SOURCE_LANGUAGE

    @property
    def pdf_path(self) -> Path:
        return output_path(self.language, self.system, self.format, self.stem)

    @property
    def html_path(self) -> Path:
        return HTML_DIR / f"{self.language}-{self.system}-{self.format}-{self.stem}.html"


def output_path(language: str, system: str, format: str, stem: str) -> Path:
    """Where a sheet is published: out/<language>/ with the folder and file names of that language."""
    return (OUT / language / localized_name(system, language) / localized_name(format, language)
            / f"{localized_stem(stem, language)}.pdf")


def load_data() -> dict:
    data = {}
    for name in ("monsters", "treasures", "events", "classes", "spells",
                  "names", "campaigns", "drawing"):
        data[name] = json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))
    return data


def manifest(data: dict, translate: Callable[[str], str]) -> list[Document]:
    """Every sheet of the kit, with its title and context in the language of `translate`.

    `data` is the source data: the example game is played on it, so it is the same in every language.
    """
    documents: list[Document] = []
    # the names do not seed the maps, so translated campaigns give the same boards
    campaigns = translate_data(data["campaigns"], translate)
    dungeons = {s: build_set(s, campaigns) for s in SYSTEMS}
    pocket_dungeons = {s: build_pocket_set(s, campaigns) for s in SYSTEMS}
    # Example game: a real game played by a bot. Each system gets its own:
    # the hero, the map and the stats on the sheet have to come from that system,
    # otherwise the RPG kit shows the warrior and the map of Quick Dungeon.
    examples = {s: example_game.template_data(s, data, translate) for s in ("crawl", "rpg")}

    # ---------------- KIDS ----------------
    kids_dungeons = dungeons["kids"]
    documents += [
        Document("01-rules", "rules_kids.html.j2", translate("Zasady dla małych bohaterów"),
                 "kids", "a4", 1),
        Document("02-character-sheet", "character_sheet_kids.html.j2", translate("Karta bohatera"),
                 "kids", "a4", 1),
        Document("03-quest-sheet", "quest_sheet.html.j2", translate("Arkusz wyprawy"),
                 "kids", "a4", 1, {"system": "kids"}),
        Document("04-maps", "maps.html.j2", translate("Mapy — Wyprawy Malucha"),
                 "kids", "a4", len(kids_dungeons), {"dungeons": kids_dungeons, "system": "kids"}),
        Document("05-tokens-and-die", "tokens.html.j2", translate("Znaczniki i kostka"),
                 "kids", "a4", 2, {"system": "kids"}),
        Document("zine-GAME-pocket-dungeon", "zine_game.html.j2", translate("Loch w kieszeni"),
                 "kids", "pocket", 2, {"pocket_dungeons": pocket_dungeons["kids"]}, landscape=True),
        Document("zine-kids", "zine_kids.html.j2", translate("Książeczka kieszonkowa"),
                 "kids", "pocket", 2, {"dungeons": kids_dungeons}, landscape=True),
        Document("zine-no-dice", "zine_no_dice.html.j2", translate("Bez kostek"),
                 "kids", "pocket-no-dice", 2, {"system": "kids"}, landscape=True),
    ]

    # ---------------- CRAWL ----------------
    crawl_dungeons = dungeons["crawl"]
    documents += [
        Document("00-contents", "contents.html.j2", translate("Spis treści i lista wydruku"),
                 "crawl", "a4", 1, {"system": "crawl", "dungeons": crawl_dungeons}),
        Document("01-rules", "rules_crawl.html.j2", translate("Zasady — Szybki Loch"),
                 "crawl", "a4", 1),
        Document("02-character-sheet", "character_sheet_crawl.html.j2", translate("Karta postaci"),
                 "crawl", "a4", 1),
        Document("03-quest-sheet", "quest_sheet.html.j2", translate("Arkusz wyprawy"),
                 "crawl", "a4", 1, {"system": "crawl"}),
        Document("04-maps", "maps.html.j2", translate("Mapy — 24 lochy"),
                 "crawl", "a4", len(crawl_dungeons), {"dungeons": crawl_dungeons, "system": "crawl"}),
        Document("05-grid", "grid.html.j2", translate("Rysuj własny loch"),
                 "crawl", "a4", 4, {"system": "crawl"}),
        Document("06-random-tables", "tables.html.j2", translate("Tabele losowe"),
                 "crawl", "a4", 5, {"system": "crawl"}),
        Document("07-campaign-sheet", "campaign.html.j2", translate("Dziennik wyprawy"),
                 "crawl", "a4", 1, {"system": "crawl", "dungeons": crawl_dungeons}),
        Document("08-tokens-and-die", "tokens.html.j2", translate("Znaczniki i kostka"),
                 "crawl", "a4", 2, {"system": "crawl"}),
        Document("09-example-game", "example_game.html.j2", translate("Przykładowa rozgrywka"),
                 "crawl", "a4", 2, {"system": "crawl", "example_game": examples["crawl"]}),
        Document("zine-GAME-pocket-dungeon", "zine_game.html.j2", translate("Loch w kieszeni"),
                 "crawl", "pocket", 2, {"pocket_dungeons": pocket_dungeons["crawl"]}, landscape=True),
        Document("zine-rules", "zine_crawl.html.j2", translate("Zasady w kieszeni"),
                 "crawl", "pocket", 2, {}, landscape=True),
        Document("zine-tables", "zine_tables.html.j2", translate("Tabele w kieszeni"),
                 "crawl", "pocket", 2, {"system": "crawl"}, landscape=True),
        Document("zine-no-dice", "zine_no_dice.html.j2", translate("Bez kostek"),
                 "crawl", "pocket-no-dice", 2, {"system": "crawl"}, landscape=True),
    ]

    # ---------------- RPG ----------------
    rpg_dungeons = dungeons["rpg"]
    documents += [
        Document("00-contents", "contents.html.j2", translate("Spis treści i lista wydruku"),
                 "rpg", "a4", 1, {"system": "rpg", "dungeons": rpg_dungeons}),
        Document("01-rules", "rules_rpg.html.j2", translate("Zasady — Pełna Wyprawa"),
                 "rpg", "a4", 2),
        Document("02-character-sheet", "character_sheet_rpg.html.j2", translate("Karta postaci"),
                 "rpg", "a4", 1),
        Document("03-quest-sheet", "quest_sheet.html.j2", translate("Arkusz wyprawy"),
                 "rpg", "a4", 1, {"system": "rpg"}),
        Document("04-classes-and-spells", "classes_spells.html.j2", translate("Klasy, zdolności i czary"),
                 "rpg", "a4", 2),
        Document("05-maps", "maps.html.j2", translate("Mapy — 24 lochy"),
                 "rpg", "a4", len(rpg_dungeons), {"dungeons": rpg_dungeons, "system": "rpg"}),
        Document("06-grid", "grid.html.j2", translate("Rysuj własny loch"),
                 "rpg", "a4", 4, {"system": "rpg"}),
        Document("07-random-tables", "tables.html.j2", translate("Tabele losowe"),
                 "rpg", "a4", 5, {"system": "rpg"}),
        Document("08-campaign-sheet", "campaign.html.j2", translate("Dziennik wyprawy"),
                 "rpg", "a4", 1, {"system": "rpg", "dungeons": rpg_dungeons}),
        Document("09-tokens-and-die", "tokens.html.j2", translate("Znaczniki i kostka"),
                 "rpg", "a4", 2, {"system": "rpg"}),
        Document("10-example-game", "example_game.html.j2", translate("Przykładowa rozgrywka"),
                 "rpg", "a4", 2, {"system": "rpg", "example_game": examples["rpg"]}),
        Document("zine-GAME-pocket-dungeon", "zine_game.html.j2", translate("Loch w kieszeni"),
                 "rpg", "pocket", 2, {"pocket_dungeons": pocket_dungeons["rpg"]}, landscape=True),
        Document("zine-rules", "zine_rpg.html.j2", translate("Zasady w kieszeni"),
                 "rpg", "pocket", 2, {}, landscape=True),
        Document("zine-spells", "zine_spells.html.j2", translate("Czary w kieszeni"),
                 "rpg", "pocket", 2, {}, landscape=True),
        Document("zine-no-dice", "zine_no_dice.html.j2", translate("Bez kostek"),
                 "rpg", "pocket-no-dice", 2, {"system": "rpg"}, landscape=True),
    ]

    return documents


# ---------------------------------------------------------------- render


def refuse_plural(singular: str, plural: str, n: int) -> str:
    raise NotImplementedError("Polish has three plural forms: write one _() per form")


def template_environment() -> Environment:
    """How the templates are parsed: shared by the build and by the extraction of messages."""
    env = Environment(
        loader=FileSystemLoader(TEMPLATES),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        extensions=["jinja2.ext.i18n"],
    )
    # the catalog key is the trimmed text, so a line break in a template does not change it
    env.policies["ext.i18n.trimmed"] = True
    # new-style gettext always formats, so a {% trans %} keeps "%%" in its message: the extraction
    # has to parse the same way, or its keys would differ from the ones the build asks for
    env.newstyle_gettext = True
    return env


def build_environment(ink: str, data: dict, translator: Translator, diagnostics: bool = False) -> Environment:
    """The environment that renders the sheets; `data` is already translated by `translate_data`."""
    env = template_environment()
    env.install_gettext_callables(translator.translate, refuse_plural, newstyle=True)
    env.globals.update(
        language=translator.language,
        css_print=(ASSETS / "css" / "print.css").read_text(encoding="utf-8")
        + (DIAGNOSTIC_CSS if diagnostics else ""),
        css_map=(ASSETS / "css" / "map.css").read_text(encoding="utf-8"),
        css_zine=(ASSETS / "css" / "zine.css").read_text(encoding="utf-8"),
        sprite=(ASSETS / "svg" / "icons.svg").read_text(encoding="utf-8"),
        random_blocks=random_table.blocks(),
        css_extra="",  # none by default: templates override it with {% set css_extra %}
        ink=ink,
        data=data,
        system_names=system_names(translator.translate),
        **data,
    )
    return env


# Chrome writes the moment of rendering into the PDF, so two runs on unchanged data
# gave files that differed byte for byte with identical content. A reproducible build lets
# two builds be compared byte for byte: a refactoring proves it changed nothing on paper,
# and a release can be rebuilt from its tag. The date has a fixed length, so we replace it in place: the offsets in the
# xref table stay intact, and the build becomes reproducible byte for byte.
FIXED_DATE = b"D:20000101000000+00'00'"
# pdfunite adds a random /ID to the trailer, so the merged kits differed
# even after the date was fixed. /ID is informational (it serves incremental updates
# and encryption), so it is safe to fix it. The hexadecimal form needs no
# escaping, which keeps the file the same length every time.
FIXED_ID = b"/ID [<" + b"0" * 32 + b"> <" + b"0" * 32 + b">]"
# Chrome names the structure elements of a tagged PDF after a global DOM node counter, which
# now and then starts one lower, so a sheet with the same content came out with other bytes.
# We number them from 1 in the order of the old numbers: the width stays the same (so does the
# xref table), and the /IDTree, whose keys must stay sorted, keeps its order.
STRUCTURE_NODE = re.compile(rb"(?<=\()node\d{8}(?=\))")


def fix_metadata(pdf: Path) -> None:
    """Zeroes the timestamps and the /ID and renumbers the structure nodes,
    so the build is reproducible byte for byte."""
    original = pdf.read_bytes()
    updated = re.sub(rb"(/(?:CreationDate|ModDate)\s*\()[^)]*(\))",
                  lambda m: m.group(1) + FIXED_DATE + m.group(2), original)
    # Only the trailer /ID. A PDF string may contain escaped parentheses: pdfunite
    # writes the ID as 16 random bytes, so every dozen builds or so a `)` byte
    # came out as `\)`. The pattern `\([^)]*\)` stopped at it, and that one file
    # kept a random ID, breaking reproducibility every now and then.
    pdf_string = rb"\((?:[^()\\]|\\.)*\)|<[0-9A-Fa-f]*>"
    updated = re.sub(rb"/ID\s*\[\s*(?:" + pdf_string + rb")\s*(?:" + pdf_string + rb")\s*\]",
                  FIXED_ID, updated)
    updated = renumbered_structure_nodes(updated)
    if updated != original:
        pdf.write_bytes(updated)


def renumbered_structure_nodes(pdf_bytes: bytes) -> bytes:
    nodes = sorted(set(STRUCTURE_NODE.findall(pdf_bytes)))
    new_names = {node: b"node%08d" % number for number, node in enumerate(nodes, 1)}
    return STRUCTURE_NODE.sub(lambda match: new_names[match.group(0)], pdf_bytes)


def render_pdf(document: Document, profile: Path) -> tuple[Document, bool, str]:
    document.pdf_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        CHROME,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--no-pdf-header-footer",
        "--run-all-compositor-stages-before-draw",
        "--virtual-time-budget=5000",
        f"--user-data-dir={profile}",
        f"--print-to-pdf={document.pdf_path}",
        document.html_path.as_uri(),
    ]
    chrome = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if not document.pdf_path.exists():
        return document, False, (chrome.stderr or "Chrome produced no file")[-400:]
    fix_metadata(document.pdf_path)
    return document, True, ""


def check_pdf(document: Document) -> list[str]:
    """Check after rendering: the A4 page size and the page count against the manifest."""
    out = subprocess.run(["pdfinfo", str(document.pdf_path)], capture_output=True, text=True).stdout
    info = {}
    for line in out.splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            info[key.strip()] = value.strip()

    problems = []
    page_count = int(info.get("Pages", 0))
    if page_count != document.pages:
        problems.append(f"{document.stem}: {page_count} pages, the manifest says {document.pages}")

    # Chrome writes A4 as 594.96 x 841.92 pt, so we compare with a tolerance of 1 pt
    size = info.get("Page size", "")
    numbers = re.findall(r"[\d.]+", size)
    expected = (841.89, 595.28) if document.landscape else (595.28, 841.89)
    if len(numbers) < 2:
        problems.append(f"{document.stem}: could not read the page size ('{size}')")
    else:
        width, height = float(numbers[0]), float(numbers[1])
        if abs(width - expected[0]) > 1 or abs(height - expected[1]) > 1:
            problems.append(
                f"{document.stem}: size {width:.0f}×{height:.0f} pt, expected {expected[0]:.0f}×{expected[1]:.0f}"
            )
    return problems


def content_extent_mm(pdf: Path, dpi: int = 30) -> list[float]:
    """How far down the ink reaches on each page, in millimetres.

    Counting pages is no good for detecting clipping: a block that does not fit in
    the rest of a page is moved whole to the next one by Chrome, which raises a false alarm.
    Instead we render the sheet on a very tall page and look for the lowest pixel
    that is not white.
    """
    from PIL import Image

    with tempfile.TemporaryDirectory() as tmp:
        prefix = Path(tmp) / "s"
        subprocess.run(["pdftoppm", "-png", "-r", str(dpi), str(pdf), str(prefix)],
                       check=True, capture_output=True)
        results = []
        for page_image in sorted(Path(tmp).glob("s-*.png")):
            image = Image.open(page_image).convert("L")
            pixels = image.load()
            lowest = 0
            for y in range(image.height - 1, -1, -1):
                if any(pixels[x, y] < 245 for x in range(0, image.width, 2)):
                    lowest = y + 1
                    break
            results.append(lowest / dpi * 25.4)
        return results


def merge_kits(documents: list[Document], languages: list[str], systems: list[str]) -> None:
    for language in languages:
        for system in systems:
            merge_kit(documents, language, system)


def merge_kit(documents: list[Document], language: str, system: str) -> None:
    parts = [d for d in documents if d.language == language and d.system == system and d.format == "a4"]
    parts.sort(key=lambda d: d.stem)
    pdf_files = [str(d.pdf_path) for d in parts if d.pdf_path.exists()]
    if not pdf_files:
        return
    target = parts[0].pdf_path.parent / kit_file_name(system, language)
    subprocess.run(["pdfunite", *pdf_files, str(target)], check=True)
    fix_metadata(target)
    info = subprocess.run(
        ["pdfinfo", str(target)], capture_output=True, text=True
    ).stdout
    pages = next((line.split(":")[1].strip() for line in info.splitlines() if line.startswith("Pages")), "?")
    print(f"  {target.name}: {pages} pages")


def render_html(document: Document, environment: Environment) -> str:
    return environment.get_template(document.template).render(title=document.title, **document.context)


# ---------------------------------------------------------------- main


def parse_arguments(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Builds the Dungeons & Dice PDFs")
    ap.add_argument("systems", nargs="*", default=None,
                    help=f"which systems to build ({', '.join(SYSTEMS)}); all by default")
    ap.add_argument("--ink", choices=["full", "low"], default="full",
                    help="full = colour, low = ink saving (outlines only)")
    ap.add_argument("--keep-html", action="store_true", help="do not delete the intermediate HTML")
    ap.add_argument("--jobs", type=int, default=4, help="how many Chrome instances run in parallel")
    ap.add_argument("--check-layout", action="store_true",
                    help="turn off page clipping and report the pages whose content does not fit")
    # one value per option: a list option would swallow the systems that follow it
    ap.add_argument("--language", action="append", choices=LANGUAGES,
                    help="a language to build the kit in; repeat it for more (all by default)")
    arguments = ap.parse_args(argv)
    arguments.language = arguments.language or list(LANGUAGES)
    return arguments


def main() -> int:
    args = parse_arguments(sys.argv[1:])

    if not CHROME:
        print("Chrome/Chromium not found in PATH.", file=sys.stderr)
        return 2

    systems = args.systems or list(SYSTEMS)
    unknown = [s for s in systems if s not in SYSTEMS]
    if unknown:
        print(f"Unknown system: {', '.join(unknown)}", file=sys.stderr)
        return 2

    data = load_data()
    translators = {language: load_translator(language) for language in args.language}
    documents = [replace(d, language=language) for language, translator in translators.items()
                 for d in manifest(data, translator.translate) if d.system in systems]

    HTML_DIR.mkdir(parents=True, exist_ok=True)

    print(f"Rendering HTML ({len(documents)} documents)…")
    for language, translator in translators.items():
        environment = build_environment(args.ink, translate_data(data, translator.translate), translator,
                                        diagnostics=args.check_layout)
        for document in (d for d in documents if d.language == language):
            document.html_path.write_text(render_html(document, environment), encoding="utf-8")

    print(f"Chrome -> PDF (in parallel ×{args.jobs})…")
    problems: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            # every render gets its own profile directory: a shared one ends in
            # a SingletonLock collision and Chrome aborts
            jobs = [
                pool.submit(render_pdf, document, Path(tmp) / f"profile{i}")
                for i, document in enumerate(documents)
            ]
            for future in jobs:
                document, ok, err = future.result()
                if not ok:
                    problems.append(f"{document.language}/{document.system}/{document.stem}: {err}")
                    print(f"  ✗ {document.language}/{document.system}/{document.format}/{document.stem}")
                else:
                    print(f"  ✓ {document.language}/{document.system}/{document.format}/{document.stem}")

    # In diagnostics the sheet is 210×600 mm on purpose, so both the page size and the
    # page count are bound to disagree with the manifest. Running this check then
    # reported every document, and the whole layout check failed even
    # with zero overflows, that is exactly when the layout was fine.
    if not args.check_layout:
        print("Checking the PDFs…")
        for document in documents:
            if document.pdf_path.exists():
                problems += check_pdf(document)

    if args.check_layout:
        print("\nLayout diagnostics: how far the content reaches on each sheet:")
        overflowing = 0
        for document in documents:
            if not document.pdf_path.exists():
                continue
            limit = VERTICAL_LIMIT_MM.get(document.format, 297)
            extents = content_extent_mm(document.pdf_path)
            bad = [(i + 1, extent) for i, extent in enumerate(extents) if extent > limit]
            if bad:
                overflowing += 1
                description = ", ".join(f"p. {n}: {extent:.0f} mm" for n, extent in bad[:4])
                print(f"  ✗ {document.language}/{document.system}/{document.stem}: content goes past {limit} mm ({description})")
            else:
                print(f"  ✓ {document.language}/{document.system}/{document.stem}  (max {max(extents):.0f}/{limit} mm)")
        print(f"\nSheets that overflow: {overflowing}")
        print("NOTE: the PDFs from this run are diagnostic. Rebuild with a plain 'make all'.")

    print("Merging the kits…")
    merge_kits(documents, args.language, systems)

    if not args.keep_html:
        shutil.rmtree(HTML_DIR, ignore_errors=True)

    if problems:
        print("\nPROBLEMS:", file=sys.stderr)
        for problem in problems:
            print("  !", problem, file=sys.stderr)
        return 1

    print("\nDone. Files are in out/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
