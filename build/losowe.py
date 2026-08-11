#!/usr/bin/env python3
"""
Tabela liczb losowych — kostka na papierze.

Wersja kieszonkowa ma działać w pociągu, w namiocie i przy braku prądu, więc
nie może zakładać, że gracz ma przy sobie kostki. Zamiast nich drukujemy gotowy
ciąg wyników k6: gracz czyta kolejną pozycję i zaznacza ołówkiem, gdzie skończył.

Ciąg jest generowany z ustalonego seeda i sprawdzany pod kątem:
  * równomierności — każda z sześciu wartości ma wypadać tak samo często,
  * braku długich serii — żadna wartość nie może się powtórzyć zbyt wiele razy,
  * pokrycia sum 2-12 — tabele na 2k6 muszą mieć z czego losować.

    python3 build/losowe.py --sprawdz
"""

from __future__ import annotations

import argparse
import random
from collections import Counter

SEED = 20260805
KOLUMN = 5
WIERSZY = 30
BLOKI = ("A", "B", "C", "D")

NA_BLOK = KOLUMN * WIERSZY


def ciag_par(seed: int = SEED, ile: int = NA_BLOK * len(BLOKI)) -> list[tuple[int, int]]:
    """Pary rzutów: pierwsza liczba to k6, suma obu to 2k6."""
    rng = random.Random(seed)
    return [(rng.randint(1, 6), rng.randint(1, 6)) for _ in range(ile)]


def bloki(seed: int = SEED) -> list[dict]:
    """Ciąg pocięty na bloki po KOLUMN×WIERSZY, gotowy do wstawienia w szablon.

    Każdy blok to lista wierszy; wiersz to lista par czytanych od lewej do prawej.
    """
    pary = ciag_par(seed)
    out = []
    for i, litera in enumerate(BLOKI):
        kawalek = pary[i * NA_BLOK : (i + 1) * NA_BLOK]
        wiersze = [kawalek[w * KOLUMN : (w + 1) * KOLUMN] for w in range(WIERSZY)]
        out.append({"litera": litera, "wiersze": wiersze, "od": i * NA_BLOK + 1})
    return out


def sprawdz(seed: int = SEED) -> list[str]:
    pary = ciag_par(seed)
    plaskie = [x for para in pary for x in para]
    problemy = []

    licz = Counter(plaskie)
    oczek = len(plaskie) / 6
    for wartosc in range(1, 7):
        odchylka = abs(licz[wartosc] - oczek) / oczek
        if odchylka > 0.08:
            problemy.append(
                f"wartość {wartosc} wypada {licz[wartosc]}× zamiast ~{oczek:.0f} "
                f"(odchyłka {odchylka:.1%})"
            )

    najdluzsza, biezaca = 1, 1
    for a, b in zip(plaskie, plaskie[1:]):
        biezaca = biezaca + 1 if a == b else 1
        najdluzsza = max(najdluzsza, biezaca)
    if najdluzsza > 5:
        problemy.append(f"seria {najdluzsza} takich samych wyników z rzędu — wygląda podejrzanie")

    sumy = {a + b for a, b in pary}
    brak = set(range(2, 13)) - sumy
    if brak:
        problemy.append(f"w ciągu nie ma sum 2k6: {sorted(brak)}")

    return problemy


def main() -> int:
    ap = argparse.ArgumentParser(description="Tabela liczb losowych")
    ap.add_argument("--sprawdz", action="store_true")
    ap.add_argument("--podglad", action="store_true")
    args = ap.parse_args()

    if args.podglad:
        for blok in bloki():
            print(f"\n--- blok {blok['litera']} (pozycje {blok['od']}-{blok['od'] + NA_BLOK - 1}) ---")
            for w in blok["wiersze"][:6]:
                print("  " + "   ".join(f"{a}{b}" for a, b in w))
            print("  ...")

    problemy = sprawdz()
    pary = ciag_par()
    licz = Counter(x for para in pary for x in para)
    print(f"\nCiąg: {len(pary)} par = {len(pary) * 2} rzutów k6, {len(BLOKI)} bloki po {NA_BLOK}")
    print("Rozkład: " + "  ".join(f"{w}: {licz[w]}" for w in range(1, 7)))
    for p in problemy:
        print("BŁĄD:", p)
    print("Kontrola:", "OK" if not problemy else f"{len(problemy)} problemów")
    return 1 if problemy else 0


if __name__ == "__main__":
    raise SystemExit(main())
