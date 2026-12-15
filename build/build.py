#!/usr/bin/env python3
"""
Budowanie zestawu PDF "Lochy i Kości".

    python3 build/build.py                 # wszystko
    python3 build/build.py crawl rpg       # wybrane systemy
    python3 build/build.py --ink low       # tryb oszczędny tuszem
    python3 build/build.py --keep-html     # zostaw pośredni HTML do podglądu w przeglądarce

Renderowanie: jinja2 -> HTML -> Chrome headless --print-to-pdf -> PDF.
Na koniec pdfunite skleja komplet do wydruku jednym ciągiem.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dungeon  # noqa: E402
import losowe  # noqa: E402
import przyklad  # noqa: E402
from output_names import POLISH, kit_file_name, localized_name  # noqa: E402

KORZEN = Path(__file__).resolve().parent.parent
SZABLONY = KORZEN / "templates"
ASSETS = KORZEN / "assets"
DANE = KORZEN / "data"
HTML_TMP = KORZEN / "build" / "_html"
OUT = KORZEN / "out"

CHROME = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")

SYSTEMY = ("kids", "crawl", "rpg")

# Strony mają ustaloną wysokość i `overflow: hidden`, więc nadmiar treści znika
# bez śladu — tak zniknęły kiedyś tabele złota i klejnotów. W trybie diagnostyki
# zdejmujemy przycinanie: treść, która się nie mieści, rozlewa się na dodatkową
# stronę PDF, a kontrola liczby stron natychmiast to wyłapuje.
CSS_DIAGNOSTYKA = """
@page { size: 210mm 600mm !important; margin: 0 !important; }
.page  { overflow: visible !important; height: auto !important; min-height: 0 !important; }
.zine  { overflow: visible !important; height: auto !important; min-height: 0 !important; }
.zine-panel { overflow: visible !important; }
.instrukcja { height: auto !important; min-height: 0 !important; }
"""

# wysokość arkusza w trybie diagnostyki i granica, poniżej której treść musi się zmieścić
DIAG_ARKUSZ_MM = 600
LIMIT_PIONOWY_MM = {"a4": 297,
                    "pocket": 210, "pocket-no-dice": 210}

NAZWY_SYSTEMOW = {
    "kids": "Wyprawy Malucha",
    "crawl": "Szybki Loch",
    "rpg": "Pełna Wyprawa",
}


# ---------------------------------------------------------------- dokumenty


@dataclass
class Dokument:
    plik: str              # nazwa pliku bez rozszerzenia
    szablon: str
    tytul: str
    system: str
    format: str            # "a4" | "pocket" | "pocket-no-dice"
    strony: int            # oczekiwana liczba stron — sprawdzana po renderze
    ctx: dict = field(default_factory=dict)
    landscape: bool = False

    @property
    def sciezka_pdf(self) -> Path:
        return (OUT / localized_name(self.system, POLISH) / localized_name(self.format, POLISH)
                / f"{self.plik}.pdf")

    @property
    def sciezka_html(self) -> Path:
        return HTML_TMP / f"{self.system}-{self.format}-{self.plik}.html"


def wczytaj_dane() -> dict:
    dane = {}
    for name in ("monsters", "treasures", "events", "classes", "spells",
                  "names", "campaigns", "drawing"):
        dane[name] = json.loads((DANE / f"{name}.json").read_text(encoding="utf-8"))
    return dane


def manifest(dane: dict) -> list[Dokument]:
    docs: list[Dokument] = []
    lochy = {s: dungeon.zbuduj_zestaw(s, dane["campaigns"]) for s in SYSTEMY}
    mini = {s: dungeon.zbuduj_kieszonkowe(s, dane["campaigns"]) for s in SYSTEMY}
    # Przykładowa rozgrywka: prawdziwa partia rozegrana botem. Każdy system dostaje
    # własną — bohater, mapa i statystyki na arkuszu muszą pochodzić z tego systemu,
    # inaczej komplet RPG pokazuje wojownika i mapę ze Szybkiego Lochu.
    demo = {s: przyklad.dane_do_szablonu(s, dane) for s in ("crawl", "rpg")}

    # ---------------- DZIECI ----------------
    d = lochy["kids"]
    docs += [
        Dokument("01-zasady", "zasady_dzieci.html.j2", "Zasady dla małych bohaterów",
                 "kids", "a4", 1),
        Dokument("02-karta-postaci", "karta_dzieci.html.j2", "Karta bohatera",
                 "kids", "a4", 1),
        Dokument("03-arkusz-wyprawy", "arkusz_wyprawy.html.j2", "Arkusz wyprawy",
                 "kids", "a4", 1, {"system": "kids"}),
        Dokument("04-mapy", "mapy.html.j2", "Mapy — Wyprawy Malucha",
                 "kids", "a4", len(d), {"lochy": d, "system": "kids"}),
        Dokument("05-znaczniki-i-kostka", "znaczniki.html.j2", "Znaczniki i kostka",
                 "kids", "a4", 2, {"system": "kids"}),
        Dokument("zine-GRA-loch-w-kieszeni", "zine_gra.html.j2", "Loch w kieszeni",
                 "kids", "pocket", 2, {"lochy_mini": mini["kids"]}, landscape=True),
        Dokument("zine-dzieci", "zine_dzieci.html.j2", "Książeczka kieszonkowa",
                 "kids", "pocket", 2, {"lochy": d}, landscape=True),
        Dokument("zine-bez-kostek", "zine_bez_kostek.html.j2", "Bez kostek",
                 "kids", "pocket-no-dice", 2, {"system": "kids"}, landscape=True),
    ]

    # ---------------- CRAWL ----------------
    c = lochy["crawl"]
    docs += [
        Dokument("00-spis-tresci", "spis.html.j2", "Spis treści i lista wydruku",
                 "crawl", "a4", 1, {"system": "crawl", "lochy": c}),
        Dokument("01-zasady", "zasady_crawl.html.j2", "Zasady — Szybki Loch",
                 "crawl", "a4", 1),
        Dokument("02-karta-postaci", "karta_crawl.html.j2", "Karta postaci",
                 "crawl", "a4", 1),
        Dokument("03-arkusz-wyprawy", "arkusz_wyprawy.html.j2", "Arkusz wyprawy",
                 "crawl", "a4", 1, {"system": "crawl"}),
        Dokument("04-mapy", "mapy.html.j2", "Mapy — 24 lochy",
                 "crawl", "a4", len(c), {"lochy": c, "system": "crawl"}),
        Dokument("05-kratkownica", "kratkownica.html.j2", "Rysuj własny loch",
                 "crawl", "a4", 4, {"system": "crawl"}),
        Dokument("06-tabele-losowe", "tabele.html.j2", "Tabele losowe",
                 "crawl", "a4", 5, {"system": "crawl"}),
        Dokument("07-arkusz-kampanii", "kampania.html.j2", "Dziennik wyprawy",
                 "crawl", "a4", 1, {"system": "crawl", "lochy": c}),
        Dokument("08-znaczniki-i-kostka", "znaczniki.html.j2", "Znaczniki i kostka",
                 "crawl", "a4", 2, {"system": "crawl"}),
        Dokument("09-przykladowa-rozgrywka", "przyklad.html.j2", "Przykładowa rozgrywka",
                 "crawl", "a4", 2, {"system": "crawl", "przyklad": demo["crawl"]}),
        Dokument("zine-GRA-loch-w-kieszeni", "zine_gra.html.j2", "Loch w kieszeni",
                 "crawl", "pocket", 2, {"lochy_mini": mini["crawl"]}, landscape=True),
        Dokument("zine-zasady", "zine_crawl.html.j2", "Zasady w kieszeni",
                 "crawl", "pocket", 2, {}, landscape=True),
        Dokument("zine-tabele", "zine_tabele.html.j2", "Tabele w kieszeni",
                 "crawl", "pocket", 2, {"system": "crawl"}, landscape=True),
        Dokument("zine-bez-kostek", "zine_bez_kostek.html.j2", "Bez kostek",
                 "crawl", "pocket-no-dice", 2, {"system": "crawl"}, landscape=True),
    ]

    # ---------------- RPG ----------------
    r = lochy["rpg"]
    docs += [
        Dokument("00-spis-tresci", "spis.html.j2", "Spis treści i lista wydruku",
                 "rpg", "a4", 1, {"system": "rpg", "lochy": r}),
        Dokument("01-zasady", "zasady_rpg.html.j2", "Zasady — Pełna Wyprawa",
                 "rpg", "a4", 2),
        Dokument("02-karta-postaci", "karta_rpg.html.j2", "Karta postaci",
                 "rpg", "a4", 1),
        Dokument("03-arkusz-wyprawy", "arkusz_wyprawy.html.j2", "Arkusz wyprawy",
                 "rpg", "a4", 1, {"system": "rpg"}),
        Dokument("04-klasy-i-czary", "klasy_czary.html.j2", "Klasy, zdolności i czary",
                 "rpg", "a4", 2),
        Dokument("05-mapy", "mapy.html.j2", "Mapy — 24 lochy",
                 "rpg", "a4", len(r), {"lochy": r, "system": "rpg"}),
        Dokument("06-kratkownica", "kratkownica.html.j2", "Rysuj własny loch",
                 "rpg", "a4", 4, {"system": "rpg"}),
        Dokument("07-tabele-losowe", "tabele.html.j2", "Tabele losowe",
                 "rpg", "a4", 5, {"system": "rpg"}),
        Dokument("08-arkusz-kampanii", "kampania.html.j2", "Dziennik wyprawy",
                 "rpg", "a4", 1, {"system": "rpg", "lochy": r}),
        Dokument("09-znaczniki-i-kostka", "znaczniki.html.j2", "Znaczniki i kostka",
                 "rpg", "a4", 2, {"system": "rpg"}),
        Dokument("10-przykladowa-rozgrywka", "przyklad.html.j2", "Przykładowa rozgrywka",
                 "rpg", "a4", 2, {"system": "rpg", "przyklad": demo["rpg"]}),
        Dokument("zine-GRA-loch-w-kieszeni", "zine_gra.html.j2", "Loch w kieszeni",
                 "rpg", "pocket", 2, {"lochy_mini": mini["rpg"]}, landscape=True),
        Dokument("zine-zasady", "zine_rpg.html.j2", "Zasady w kieszeni",
                 "rpg", "pocket", 2, {}, landscape=True),
        Dokument("zine-czary", "zine_czary.html.j2", "Czary w kieszeni",
                 "rpg", "pocket", 2, {}, landscape=True),
        Dokument("zine-bez-kostek", "zine_bez_kostek.html.j2", "Bez kostek",
                 "rpg", "pocket-no-dice", 2, {"system": "rpg"}, landscape=True),
    ]

    return docs


# ---------------------------------------------------------------- render


def zbuduj_srodowisko(ink: str, dane: dict, diagnostyka: bool = False) -> Environment:
    env = Environment(
        loader=FileSystemLoader(SZABLONY),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.globals.update(
        css_print=(ASSETS / "css" / "print.css").read_text(encoding="utf-8")
        + (CSS_DIAGNOSTYKA if diagnostyka else ""),
        css_mapa=(ASSETS / "css" / "mapa.css").read_text(encoding="utf-8"),
        css_zine=(ASSETS / "css" / "zine.css").read_text(encoding="utf-8"),
        sprite=(ASSETS / "svg" / "ikony.svg").read_text(encoding="utf-8"),
        bloki_losowe=losowe.bloki(),
        css_extra="",  # domyślnie brak — szablony nadpisują przez {% set css_extra %}
        ink=ink,
        dane=dane,
        nazwy_systemow=NAZWY_SYSTEMOW,
        **dane,
    )
    return env


# Chrome wpisuje do PDF-a moment renderu, więc dwa przebiegi na niezmienionych danych
# dawały pliki różne co do bajtu przy identycznej treści. Ponieważ `out/` jest w repo,
# każdy `make all` brudził wszystkie 40 plików i commit tonął w szumie (.git urósł do
# 132 MB). Data ma stałą długość, więc podmieniamy ją w miejscu — offsety w tablicy
# xref zostają nienaruszone, a build staje się powtarzalny co do bajtu.
DATA_STALA = b"D:20000101000000+00'00'"
# pdfunite dokłada do trailera losowe /ID, więc sklejone komplety różniły się
# nawet po ustaleniu daty. /ID jest informacyjne (służy aktualizacjom przyrostowym
# i szyfrowaniu), więc bezpiecznie je ustalamy. Forma szesnastkowa nie wymaga
# escapowania, dzięki czemu plik ma zawsze tę samą długość.
ID_STALE = b"/ID [<" + b"0" * 32 + b"> <" + b"0" * 32 + b">]"


def ustal_metadane(pdf: Path) -> None:
    """Zeruje znaczniki czasu i /ID, żeby build był powtarzalny co do bajtu."""
    d = pdf.read_bytes()
    nowe = re.sub(rb"(/(?:CreationDate|ModDate)\s*\()[^)]*(\))",
                  lambda m: m.group(1) + DATA_STALA + m.group(2), d)
    # Tylko /ID z trailera. Łańcuch PDF-a może zawierać escapowane nawiasy — pdfunite
    # zapisuje ID jako 16 losowych bajtów, więc co kilkanaście buildów trafiał się bajt
    # `)` zapisany jako `\)`. Wzorzec `\([^)]*\)` urywał się na nim i akurat ten plik
    # zostawał z losowym ID, psując powtarzalność raz na jakiś czas.
    lancuch = rb"\((?:[^()\\]|\\.)*\)|<[0-9A-Fa-f]*>"
    nowe = re.sub(rb"/ID\s*\[\s*(?:" + lancuch + rb")\s*(?:" + lancuch + rb")\s*\]",
                  ID_STALE, nowe)
    if nowe != d:
        pdf.write_bytes(nowe)


def do_pdf(dok: Dokument, profil: Path) -> tuple[Dokument, bool, str]:
    dok.sciezka_pdf.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        CHROME,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--no-pdf-header-footer",
        "--run-all-compositor-stages-before-draw",
        "--virtual-time-budget=5000",
        f"--user-data-dir={profil}",
        f"--print-to-pdf={dok.sciezka_pdf}",
        dok.sciezka_html.as_uri(),
    ]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if not dok.sciezka_pdf.exists():
        return dok, False, (p.stderr or "Chrome nie wygenerował pliku")[-400:]
    ustal_metadane(dok.sciezka_pdf)
    return dok, True, ""


def sprawdz_pdf(dok: Dokument) -> list[str]:
    """Kontrola po renderze: rozmiar strony A4 i zgodność liczby stron z manifestem."""
    out = subprocess.run(["pdfinfo", str(dok.sciezka_pdf)], capture_output=True, text=True).stdout
    info = {}
    for linia in out.splitlines():
        if ":" in linia:
            k, _, v = linia.partition(":")
            info[k.strip()] = v.strip()

    problemy = []
    stron = int(info.get("Pages", 0))
    if stron != dok.strony:
        problemy.append(f"{dok.plik}: {stron} stron, manifest mówi {dok.strony}")

    # Chrome zapisuje A4 jako 594.96 x 841.92 pt — porównujemy z tolerancją 1 pt
    rozmiar = info.get("Page size", "")
    liczby = re.findall(r"[\d.]+", rozmiar)
    oczek = (841.89, 595.28) if dok.landscape else (595.28, 841.89)
    if len(liczby) < 2:
        problemy.append(f"{dok.plik}: nie udało się odczytać rozmiaru strony ('{rozmiar}')")
    else:
        width, height = float(liczby[0]), float(liczby[1])
        if abs(width - oczek[0]) > 1 or abs(height - oczek[1]) > 1:
            problemy.append(
                f"{dok.plik}: rozmiar {width:.0f}×{height:.0f} pt, oczekiwano {oczek[0]:.0f}×{oczek[1]:.0f}"
            )
    return problemy


def zasieg_tresci_mm(pdf: Path, dpi: int = 30) -> list[float]:
    """Jak daleko w dół sięga tusz na każdej stronie, w milimetrach.

    Liczenie stron nie nadaje się do wykrywania ucinania: blok, który nie mieści się
    w resztce strony, Chrome przenosi w całości dalej i wychodzi fałszywy alarm.
    Zamiast tego renderujemy arkusz na bardzo wysokiej stronie i szukamy najniższego
    piksela, który nie jest biały.
    """
    from PIL import Image

    with tempfile.TemporaryDirectory() as tmp:
        prefiks = Path(tmp) / "s"
        subprocess.run(["pdftoppm", "-png", "-r", str(dpi), str(pdf), str(prefiks)],
                       check=True, capture_output=True)
        wyniki = []
        for plik in sorted(Path(tmp).glob("s-*.png")):
            im = Image.open(plik).convert("L")
            px = im.load()
            najnizszy = 0
            for y in range(im.height - 1, -1, -1):
                if any(px[x, y] < 245 for x in range(0, im.width, 2)):
                    najnizszy = y + 1
                    break
            wyniki.append(najnizszy / dpi * 25.4)
        return wyniki


def sklej_komplety(docs: list[Dokument], systems: list[str]) -> None:
    for system in systems:
        czesci = [d for d in docs if d.system == system and d.format == "a4"]
        czesci.sort(key=lambda d: d.plik)
        pliki = [str(d.sciezka_pdf) for d in czesci if d.sciezka_pdf.exists()]
        if not pliki:
            continue
        cel = OUT / localized_name(system, POLISH) / "a4" / kit_file_name(system, POLISH)
        subprocess.run(["pdfunite", *pliki, str(cel)], check=True)
        ustal_metadane(cel)
        stron = subprocess.run(
            ["pdfinfo", str(cel)], capture_output=True, text=True
        ).stdout
        n = next((l.split(":")[1].strip() for l in stron.splitlines() if l.startswith("Pages")), "?")
        print(f"  {cel.name} — {n} stron")


# ---------------------------------------------------------------- main


def main() -> int:
    ap = argparse.ArgumentParser(description="Buduje PDF-y Lochy i Kości")
    ap.add_argument("systems", nargs="*", default=None,
                    help=f"które systemy zbudować ({', '.join(SYSTEMY)}); domyślnie wszystkie")
    ap.add_argument("--ink", choices=["full", "low"], default="full",
                    help="full = kolor, low = oszczędny tusz (same kontury)")
    ap.add_argument("--keep-html", action="store_true", help="nie kasuj pośredniego HTML")
    ap.add_argument("--jobs", type=int, default=4, help="ile instancji Chrome równolegle")
    ap.add_argument("--sprawdz-uklad", action="store_true",
                    help="wyłącz przycinanie stron i zgłoś te, których treść się nie mieści")
    args = ap.parse_args()

    if not CHROME:
        print("Nie znaleziono Chrome/Chromium w PATH.", file=sys.stderr)
        return 2

    systems = args.systems or list(SYSTEMY)
    nieznane = [s for s in systems if s not in SYSTEMY]
    if nieznane:
        print(f"Nieznany system: {', '.join(nieznane)}", file=sys.stderr)
        return 2

    dane = wczytaj_dane()
    env = zbuduj_srodowisko(args.ink, dane, diagnostyka=args.sprawdz_uklad)
    docs = [d for d in manifest(dane) if d.system in systems]

    HTML_TMP.mkdir(parents=True, exist_ok=True)

    print(f"Render HTML ({len(docs)} dokumentów)…")
    for dok in docs:
        szablon = env.get_template(dok.szablon)
        html = szablon.render(title=dok.tytul, **dok.ctx)
        dok.sciezka_html.write_text(html, encoding="utf-8")

    print(f"Chrome -> PDF (równolegle ×{args.jobs})…")
    problemy: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            # każdy render dostaje własny katalog profilu — współdzielony kończy się
            # kolizją na SingletonLock i Chrome przerywa pracę
            zadania = [
                pool.submit(do_pdf, dok, Path(tmp) / f"profil{i}")
                for i, dok in enumerate(docs)
            ]
            for fut in zadania:
                dok, ok, err = fut.result()
                if not ok:
                    problemy.append(f"{dok.system}/{dok.plik}: {err}")
                    print(f"  ✗ {dok.system}/{dok.format}/{dok.plik}")
                else:
                    print(f"  ✓ {dok.system}/{dok.format}/{dok.plik}")

    # W diagnostyce arkusz ma celowo 210×600 mm, więc i rozmiar strony, i liczba
    # stron muszą się rozjechać z manifestem. Uruchamianie tej kontroli zgłaszało
    # wtedy każdy dokument i cały `make sprawdz-uklad` kończył się błędem nawet
    # przy zerze przepełnień — czyli dokładnie wtedy, gdy układ był w porządku.
    if not args.sprawdz_uklad:
        print("Kontrola PDF…")
        for dok in docs:
            if dok.sciezka_pdf.exists():
                problemy += sprawdz_pdf(dok)

    if args.sprawdz_uklad:
        print("\nDiagnostyka układu — dokąd sięga treść na każdym arkuszu:")
        przepelnione = 0
        for dok in docs:
            if not dok.sciezka_pdf.exists():
                continue
            limit = LIMIT_PIONOWY_MM.get(dok.format, 297)
            zasiegi = zasieg_tresci_mm(dok.sciezka_pdf)
            zle = [(i + 1, z) for i, z in enumerate(zasiegi) if z > limit]
            if zle:
                przepelnione += 1
                description = ", ".join(f"str. {n}: {z:.0f} mm" for n, z in zle[:4])
                print(f"  ✗ {dok.system}/{dok.plik}: treść wychodzi poza {limit} mm ({description})")
            else:
                print(f"  ✓ {dok.system}/{dok.plik}  (max {max(zasiegi):.0f}/{limit} mm)")
        print(f"\nArkuszy z przepełnieniem: {przepelnione}")
        print("UWAGA: PDF-y z tego przebiegu są diagnostyczne. Przebuduj zwykłym 'make all'.")

    print("Sklejanie kompletów…")
    sklej_komplety(docs, systems)

    if not args.keep_html:
        shutil.rmtree(HTML_TMP, ignore_errors=True)

    if problemy:
        print("\nUWAGI:", file=sys.stderr)
        for p in problemy:
            print("  !", p, file=sys.stderr)
        return 1

    print("\nGotowe. Pliki w out/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
