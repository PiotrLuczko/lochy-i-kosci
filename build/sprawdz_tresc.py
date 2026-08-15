#!/usr/bin/env python3
"""
Kontrola, czy treść z `data/*.json` faktycznie doszła do PDF-u.

Po co osobne narzędzie: `make sprawdz-uklad` mierzy, dokąd sięga tusz na stronie,
więc łapie arkusz, który wylewa się poza kartkę. Nie widzi za to tekstu połkniętego
*wewnątrz* elementu — a `.page` i `.zine-panel` mają `overflow: hidden`. Panel
książeczki potrafi więc uciąć trzy ostatnie wiersze tabeli i wyjść na pomiarze czysto.
Dokładnie tak zniknęły kiedyś tabele złota i klejnotów.

Sprawdzamy końcówki wpisów: obcięcie zabiera koniec, więc jeśli ostatni wiersz tabeli
jest w PDF-ie, to reszta też.

    python3 build/sprawdz_tresc.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

KORZEN = Path(__file__).resolve().parent.parent
DANE = KORZEN / "data"
OUT = KORZEN / "out"


def wczytaj(nazwa: str) -> dict:
    return json.loads((DANE / f"{nazwa}.json").read_text(encoding="utf-8"))


def normalizuj(t: str) -> str:
    """PDF łamie wiersze i wstawia dywizy — porównujemy na luźno."""
    t = re.sub(r"<[^>]+>", "", t)
    t = unicodedata.normalize("NFKC", t)
    t = t.replace("­", "").replace("‑", "-")
    return re.sub(r"\s+", " ", t).strip()


def tekst_pdf(sciezka: Path) -> str:
    wynik = subprocess.run(["pdftotext", str(sciezka), "-"],
                           capture_output=True, text=True, check=True)
    return normalizuj(wynik.stdout)


def oczekiwane() -> dict[str, list[tuple[str, str]]]:
    """Mapa: wzorzec ścieżki PDF -> lista (opis, fragment, który musi się znaleźć).

    Bierzemy ostatnie pozycje tabel — obcięcie zjada koniec, nie początek.
    """
    potwory, skarby = wczytaj("potwory"), wczytaj("skarby")
    wydarzenia, czary = wczytaj("wydarzenia"), wczytaj("czary")
    klasy, rysowanie = wczytaj("klasy"), wczytaj("rysowanie")

    def ost(lista, pole="tresc"):
        return normalizuj(lista[-1][pole])

    tabele = [
        ("potwory poz.3, wiersz 12", normalizuj(potwory["poziom3"][-1]["zd"])),
        ("skrzynia, wiersz 12", normalizuj(skarby["skrzynia"][-1]["efekt"])),
        ("klejnot, wiersz 6", normalizuj(skarby["klejnot"][-1]["nazwa"])),
        ("zloto, wiersz 6", normalizuj(skarby["zloto"][-1]["nazwa"])),
        ("mikstura, wiersz 6", normalizuj(skarby["mikstura"][-1]["efekt"])),
        ("oltarz, wiersz 6", normalizuj(skarby["oltarz"][-1]["efekt"])),
        ("kupiec, wiersz 6", normalizuj(skarby["kupiec"][-1]["efekt"])),
        ("pulapki, wiersz 12", normalizuj(wydarzenia["pulapki"][-1]["kara"])),
        ("zagadki, wiersz 12", ost(wydarzenia["zagadki"])),
        ("wejscie do lochu, wiersz 6", ost(wydarzenia["wejscie_lochu"])),
    ]
    return {
        "*/a4/*tabele-losowe.pdf": tabele,
        "rpg/a4/*klasy-i-czary.pdf": [
            ("czary maga, wiersz 6", normalizuj(czary["mag"][-1]["efekt"])),
            ("czary kaplana, wiersz 6", normalizuj(czary["kaplan"][-1]["efekt"])),
            ("awans ostatniej klasy", normalizuj(klasy["rpg"][-1]["awans"])),
            ("ostatnia zdolnosc bossa", normalizuj(potwory["bossy"]["zdolnosci"][-1])),
        ],
        "*/a4/*kratkownica.pdf": [
            ("ksztalt komnaty, wiersz 12", ost(rysowanie["komnaty"])),
            ("zawartosc, wiersz 12", ost(rysowanie["zawartosc"])),
            ("kierunek, wiersz 6", ost(rysowanie["kierunek"])),
            ("poziom lochu, ostatni punkt", normalizuj(rysowanie["poziom_lochu"][-1])),
            ("klucz i koniec, ostatni punkt", normalizuj(rysowanie["klucz_i_koniec"][-1])),
        ],
        "rpg/kieszonkowe/zine-zasady.pdf": [
            ("awans ostatniej klasy", normalizuj(klasy["rpg"][-1]["awans"])),
            ("ostatni poziom PD", normalizuj(klasy["poziomy_rpg"][-1]["nagroda"])),
        ],
        "rpg/kieszonkowe/zine-czary.pdf": [
            ("czary maga, wiersz 6", normalizuj(czary["mag"][-1]["nazwa"])),
            ("czary kaplana, wiersz 6", normalizuj(czary["kaplan"][-1]["nazwa"])),
        ],
        # Litera bloku siedzi w osobnym <b>, więc pdftotext rozdziela ją od słowa „BLOK".
        # Bierzemy zakres pól — on jest jednym ciągiem tekstu i znika razem z blokiem.
        "*/kieszonkowe*/zine-bez-kostek.pdf": [
            ("ostatni blok tabeli losowej (pola 451-600)", "pola 451–600"),
        ],
    }


def sprawdz_powtarzalnosc(pdf: Path) -> str | None:
    """Czy plik ma ustalone metadane — bez nich każdy build brudzi repo.

    Chrome wpisuje moment renderu, a pdfunite losowe /ID, więc dwa przebiegi na
    niezmienionych danych dawały pliki różne co do bajtu. `out/` jest w repo, więc
    każdy `make all` brudził wszystkie 40 plików.
    """
    d = pdf.read_bytes()
    # pdfunite nie zapisuje dat w sklejonym komplecie — sprawdzamy tylko to,
    # co plik faktycznie zawiera; każde takie pole musi być ustalone.
    if re.search(rb"/CreationDate", d) and re.search(rb"/CreationDate\s*\(D:20000101000000", d) is None:
        return "niezerowana data utworzenia"
    if re.search(rb"/ModDate", d) and re.search(rb"/ModDate\s*\(D:20000101000000", d) is None:
        return "niezerowana data modyfikacji"
    if re.search(rb"/ID\s*\[", d) and re.search(rb"/ID \[<0{32}> <0{32}>\]", d) is None:
        return "nieustalone /ID"
    return None


def main() -> int:
    if not OUT.exists():
        print("Brak out/ — najpierw `make all`.", file=sys.stderr)
        return 2

    braki: list[str] = []
    for pdf in sorted(OUT.glob("*/*/*.pdf")):
        problem = sprawdz_powtarzalnosc(pdf)
        if problem:
            braki.append(f"{pdf.relative_to(OUT)}: {problem} — build nie jest powtarzalny")
    sprawdzonych = 0
    for wzorzec, pozycje in oczekiwane().items():
        pliki = sorted(OUT.glob(wzorzec))
        if not pliki:
            braki.append(f"nie ma żadnego PDF-u pasującego do {wzorzec}")
            continue
        for pdf in pliki:
            tekst = tekst_pdf(pdf)
            for opis, fragment in pozycje:
                sprawdzonych += 1
                if fragment and fragment not in tekst:
                    braki.append(
                        f"{pdf.relative_to(OUT)}: nie doszło „{opis}” — "
                        f"brakuje fragmentu: {fragment[:70]}"
                    )

    print(f"Sprawdzono {sprawdzonych} fragmentów treści w {len(list(OUT.glob('*/*/*.pdf')))} plikach.")
    for b in braki:
        print("BRAK:", b, file=sys.stderr)
    print("Kontrola treści:", "OK" if not braki else f"{len(braki)} braków")
    return 1 if braki else 0


if __name__ == "__main__":
    raise SystemExit(main())
