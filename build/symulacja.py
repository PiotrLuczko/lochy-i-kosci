#!/usr/bin/env python3
"""
Symulator rozgrywki — „gra" botem we wszystkie wygenerowane lochy i mierzy balans.

Po co: wydruk trafia na papier i nie da się go poprawić. Zanim to nastąpi,
chcemy wiedzieć, czy mapy są przechodzalne, czy trudność faktycznie rośnie,
czy któraś klasa nie jest bezużyteczna i czy partia nie ciągnie się w nieskończoność.

    python3 build/symulacja.py                  # raport dla wszystkich systemów
    python3 build/symulacja.py --system crawl --powtorzen 500
    python3 build/symulacja.py --szczegoly       # rozbicie na pojedyncze mapy

Bot gra strategią „wyczyść loch, potem boss": zbiera co się da, leczy się przy
ogniskach gdy zdrowie spada, szuka klucza i na końcu wchodzi do bossa.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dungeon  # noqa: E402
from dungeon import DELTA  # noqa: E402

KORZEN = Path(__file__).resolve().parent.parent
DANE = KORZEN / "data"

MAKS_TUR = 300           # zabezpieczenie przed nieskończoną partią
PROG_LECZENIA = 0.45     # poniżej tylu % życia bot szuka ogniska

LUP_SREDNI = {"zloto": 3.5, "skarb": 6.0, "klejnot": 9.8, "kupiec": 0.0}


def wczytaj(nazwa: str) -> dict:
    return json.loads((DANE / f"{nazwa}.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- bohater


@dataclass
class Bohater:
    nazwa: str
    zycie_max: int
    atak: int
    obrona: int
    system: str
    atrybuty: dict = field(default_factory=lambda: {"sila": 0, "zrecznosc": 0, "umysl": 0})
    mana: int = 0

    zycie: int = 0
    zloto: float = 0.0
    pd: int = 0
    klucz: bool = False
    mikstury: int = 0
    mana_akt: int = 0

    # bonusy zdobyte w lochu i ładunki zdolności klasowych
    atak_akt: int = 0
    obrona_akt: int = 0
    zwoje: int = 0            # jednorazowe 3 obrażenia bez rzutu
    leczenia: int = 0         # jednorazowe uzdrowienia (Kapłan)
    ciosy_magiczne: int = 0   # jednorazowe 2 obrażenia (Mag)
    powtorki: int = 0         # anulowanie przegranej rundy (Wojownik)
    premia_pierwszej_rundy: int = 0

    def reset(self) -> None:
        self.zycie = self.zycie_max
        self.zloto = 0.0
        self.pd = 0
        self.klucz = False
        self.mikstury = 0
        self.mana_akt = self.mana
        self.atak_akt = self.atak
        self.obrona_akt = self.obrona
        self.zwoje = 0
        self.leczenia = 2 if self.nazwa == "Kapłan" and self.system == "crawl" else 0
        self.ciosy_magiczne = 3 if self.nazwa == "Mag" and self.system == "crawl" else 0
        self.powtorki = 1 if self.nazwa == "Wojownik" else 0
        self.premia_pierwszej_rundy = (
            2 if (self.nazwa == "Wojownik" and self.system == "rpg")
            else 3 if (self.nazwa == "Łotrzyk" and self.system == "rpg")
            else 0
        )


def bohaterowie(system: str, klasy: dict) -> list[Bohater]:
    if system == "crawl":
        return [
            Bohater(k["nazwa"], k["zycie"], k["atak"], k["obrona"], system)
            for k in klasy["crawl"]
        ]
    if system == "rpg":
        out = []
        for k in klasy["rpg"]:
            atr = k["atrybuty"]
            atak = k["bron_bonus"] + atr[k["atak_atrybut"]] // 2
            out.append(Bohater(k["nazwa"], k["zycie_baza"], atak, k["obrona"], system,
                               atrybuty=dict(atr), mana=atr["umysl"] if k["nazwa"] in ("Mag", "Kapłan") else 0))
        return out
    # dzieci: jeden uproszczony profil na klasę
    return [Bohater(k["nazwa"], k["serca"], 0, 0, system) for k in klasy["dzieci"]]


# ---------------------------------------------------------------- walka


def wybierz_potwora(rng: random.Random, potwory: dict, poziom: int) -> dict:
    suma = rng.randint(1, 6) + rng.randint(1, 6)
    tabela = potwory[f"poziom{poziom}"]
    return next(p for p in tabela if p["suma"] == suma)


def walka(rng: random.Random, b: Bohater, zycie_p: int, atak_p: int, moze_uciec: bool = True) -> tuple[bool, int]:
    """Zwraca (czy wygrana, ile rund). Bohater traci życie w miejscu.

    Modeluje też zasoby, które realny gracz ma do dyspozycji: OBRONĘ, zwoje,
    ładunki zdolności klasowych i mikstury wypijane w ostatniej chwili.
    """
    tarcze = b.obrona_akt
    powtorki = b.powtorki
    rundy = 0
    while zycie_p > 0 and b.zycie > 0 and rundy < 60:
        rundy += 1

        # ucieczka, gdy zostało jedno życie i przeciwnik wciąż silny
        if moze_uciec and b.zycie <= 1 and zycie_p >= 2 and not (b.mikstury or b.leczenia):
            if rng.randint(1, 6) >= 4:
                return False, rundy
            b.zycie -= 1
            continue

        # ratunek w ostatniej chwili
        if b.zycie <= 2:
            if b.mikstury > 0:
                b.mikstury -= 1
                b.zycie = min(b.zycie_max, b.zycie + 2)
                continue
            if b.leczenia > 0:
                b.leczenia -= 1
                b.zycie = min(b.zycie_max, b.zycie + 3)
                continue
            if b.mana_akt > 0 and b.system == "rpg":
                b.mana_akt -= 1
                b.zycie = min(b.zycie_max, b.zycie + 3)
                continue

        # zasoby ofensywne — gracz wykłada je na trudniejszych przeciwników
        if zycie_p >= 3:
            if b.zwoje > 0:
                b.zwoje -= 1
                zycie_p -= 3
                continue
            if b.ciosy_magiczne > 0:
                b.ciosy_magiczne -= 1
                zycie_p -= 2
                continue
            if b.mana_akt > 0 and b.system == "rpg":
                b.mana_akt -= 1
                zycie_p -= 3
                continue

        premia = b.premia_pierwszej_rundy if rundy == 1 else 0
        mj = rng.randint(1, 6) + b.atak_akt + premia
        mp = rng.randint(1, 6) + atak_p
        if mj > mp:
            zycie_p -= 2 if mj - mp >= 4 else 1
        elif mp > mj:
            if tarcze > 0:
                tarcze -= 1
            elif powtorki > 0:
                powtorki -= 1
            else:
                b.zycie -= 2 if mp - mj >= 4 else 1
    return zycie_p <= 0 and b.zycie > 0, rundy


def walka_dzieci(rng: random.Random, b: Bohater, serca_p: int) -> bool:
    while serca_p > 0 and b.zycie > 0:
        if rng.randint(1, 6) >= 3:
            serca_p -= 1
        else:
            b.zycie -= 1
    return serca_p <= 0


# ---------------------------------------------------------------- plansza


def sasiedzi(loch, x, y):
    # sorted(), bo kolejność iteracji zbioru `wyjscia` zależy od PYTHONHASHSEED —
    # a od niej zależy, którą najkrótszą drogą bot pójdzie i ile partii wygra.
    # Bez tego progi w TestBalans zapalały się losowo, raz na kilka przebiegów.
    for kier in sorted(loch.k(x, y).wyjscia):
        dx, dy = DELTA[kier]
        nx, ny = x + dx, y + dy
        if 0 <= nx < loch.szer and 0 <= ny < loch.wys:
            yield nx, ny


def sciezka(loch, start, cel, przez_drzwi: bool):
    """Najkrótsza droga BFS. Bez klucza nie wolno wchodzić na komnatę bossa."""
    if start == cel:
        return [start]
    poprz = {start: None}
    q = deque([start])
    while q:
        p = q.popleft()
        for n in sasiedzi(loch, *p):
            if n in poprz:
                continue
            if n == loch.boss and not przez_drzwi:
                continue
            poprz[n] = p
            if n == cel:
                droga = [n]
                while poprz[droga[-1]] is not None:
                    droga.append(poprz[droga[-1]])
                return list(reversed(droga))
            q.append(n)
    return None


# ---------------------------------------------------------------- rozgrywka


@dataclass
class Wynik:
    wygrana: bool = False
    tury: int = 0
    smierci: int = 0        # powroty do ogniska
    porazka_calkowita: bool = False
    zycie_przed_bossem: int = 0
    zloto: float = 0.0
    pd: int = 0
    rundy_walk: int = 0
    walki: int = 0


def zagraj(rng: random.Random, loch, b: Bohater, dane: dict) -> Wynik:
    system = b.system
    dziecko = system == "dzieci"
    b.reset()
    w = Wynik()

    rozpatrzone: set[tuple[int, int]] = {loch.start}
    ogniska_uzyte: set[tuple[int, int]] = set()
    ostatnie_ognisko: tuple[int, int] | None = None
    poz = loch.start
    bossy = dane["potwory"]["bossy"]

    while w.tury < MAKS_TUR:
        w.tury += 1

        # ---- wybór celu ----
        cel = None
        nisko = b.zycie <= b.zycie_max * PROG_LECZENIA
        wolne_ogniska = [
            (x, y) for y in range(loch.wys) for x in range(loch.szer)
            if loch.k(x, y).tresc == "ognisko" and (x, y) not in ogniska_uzyte
        ]
        if nisko and wolne_ogniska:
            cel = min(wolne_ogniska, key=lambda p: abs(p[0] - poz[0]) + abs(p[1] - poz[1]))
        else:
            # najbliższa nierozpatrzona komnata (bez bossa)
            kandydaci = [
                (x, y) for y in range(loch.wys) for x in range(loch.szer)
                if (x, y) not in rozpatrzone and (x, y) != loch.boss
            ]
            # przy niskim życiu bot omija potwory
            if nisko:
                kandydaci = [p for p in kandydaci if not loch.k(*p).tresc.startswith("potwor")]
            if kandydaci:
                cel = min(kandydaci, key=lambda p: abs(p[0] - poz[0]) + abs(p[1] - poz[1]))
            elif b.klucz:
                cel = loch.boss
            else:
                break  # klucza nie ma, a loch wyczyszczony — nie powinno się zdarzyć

        droga = sciezka(loch, poz, cel, przez_drzwi=b.klucz)
        if droga is None:
            break

        # ---- ruch: k6 kroków; zatrzymuje tylko komnata z ikoną ----
        # Pusta komnata (sama kropka) i komnata już rozpatrzona ruchu nie przerywają —
        # inaczej rzut kostką nie miałby żadnego znaczenia.
        kroki = rng.randint(1, 6)
        for nastepne in droga[1 : kroki + 1]:
            poz = nastepne
            if poz not in rozpatrzone and loch.k(*poz).tresc != "pusta":
                break

        if poz in rozpatrzone or loch.k(*poz).tresc == "pusta":
            rozpatrzone.add(poz)
            continue

        # ---- rozpatrzenie komnaty ----
        tresc = loch.k(*poz).tresc
        rozpatrzone.add(poz)

        if tresc.startswith("potwor"):
            poziom = int(tresc[-1])
            if dziecko:
                wygral = walka_dzieci(rng, b, poziom)
                w.walki += 1
            else:
                p = wybierz_potwora(rng, dane["potwory"], poziom)
                wygral, rundy = walka(rng, b, p["zycie"], p["atak"])
                w.walki += 1
                w.rundy_walk += rundy
                if wygral:
                    b.zloto += LUP_SREDNI["zloto"]
                    b.pd += p["pd"]
            if not wygral and b.zycie > 0:
                rozpatrzone.discard(poz)  # uciekł — potwór wciąż tam jest

        elif tresc == "boss":
            w.zycie_przed_bossem = b.zycie
            if dziecko:
                wygral = walka_dzieci(rng, b, 3)
            else:
                zyc = bossy["finalowy"]["zycie"] if loch.finalowy else bossy["zwykly"]["zycie"][loch.trudnosc - 1]
                atk = bossy["finalowy"]["atak"] if loch.finalowy else bossy["zwykly"]["atak"][loch.trudnosc - 1]
                wygral, rundy = walka(rng, b, zyc, atk, moze_uciec=False)
                w.rundy_walk += rundy
            w.walki += 1
            if wygral:
                w.wygrana = True
                break
            rozpatrzone.discard(poz)

        elif tresc == "skarb":
            # skrzynia to nie tylko złoto — z tabeli wychodzą stałe bonusy do ATAKU
            # i OBRONY, które realnie decydują o tym, czy loch da się skończyć
            suma = rng.randint(1, 6) + rng.randint(1, 6)
            if suma == 2:
                b.atak_akt += 2
            elif suma == 3:
                b.zwoje += 1
            elif suma == 4:
                b.obrona_akt += 1
            elif suma == 5:
                b.zloto += 8
            elif suma == 6:
                b.mikstury += 2
            elif suma == 7:
                b.zloto += 5
            elif suma == 8:
                b.klucz = True          # wytrych zastępuje klucz
            elif suma == 9:
                b.zloto += 2
            elif suma == 10:
                b.zwoje += 1
            elif suma == 11:
                b.powtorki += 3
            else:
                b.atak_akt += 1
                b.zloto += 30

        elif tresc in ("zloto", "klejnot"):
            b.zloto += LUP_SREDNI[tresc]
        elif tresc == "mikstura":
            b.mikstury += 1
        elif tresc == "kupiec":
            if b.zloto >= 6:
                b.zloto -= 6
                b.mikstury += 1
        elif tresc == "ognisko":
            ogniska_uzyte.add(poz)
            ostatnie_ognisko = poz
            b.zycie = min(b.zycie_max, b.zycie + (2 if dziecko else rng.choice([1, 2, 2, 3, 2, b.zycie_max])))
            b.mana_akt = b.mana
            if b.system == "crawl" and b.nazwa == "Kapłan":
                b.leczenia = max(b.leczenia, 1)
        elif tresc == "pulapka":
            if dziecko:
                b.zycie -= 1
            elif system == "rpg":
                atr = max(b.atrybuty["zrecznosc"], b.atrybuty["sila"])
                if rng.randint(1, 6) + atr < 8:
                    b.zycie -= 1
            elif rng.randint(1, 6) < 4:
                b.zycie -= 1
        elif tresc == "zagadka":
            if rng.randint(1, 6) >= 4:
                b.zloto += 3
            elif not dziecko:
                b.zycie -= 1 if rng.randint(1, 6) == 1 else 0
        elif tresc == "klucz":
            b.klucz = True
        elif tresc in ("woda", "czaszka", "pajeczyna", "oltarz"):
            r = rng.randint(1, 6)
            if r <= 2:
                b.zycie = max(1, b.zycie - 1)
            elif r >= 5:
                b.zycie = min(b.zycie_max, b.zycie + 1)

        # ---- mikstura w potrzebie ----
        if b.zycie <= 2 and b.mikstury > 0:
            b.mikstury -= 1
            b.zycie = min(b.zycie_max, b.zycie + 2)

        # ---- śmierć ----
        # Ognisko działa jak punkt kontrolny: dopóki do jakiegoś nie dotrzesz, śmierć
        # kończy wyprawę (tak kończy się ok. 1/5 partii). Później można próbować dalej.
        # Testowaliśmy twardy limit powrotów — spycha Szybki Loch do ~30 % zwycięstw,
        # więc został opisany na arkuszu jako wariant dla chętnych, a nie zasada domyślna.
        if b.zycie <= 0:
            w.smierci += 1
            if ostatnie_ognisko is None:
                w.porazka_calkowita = True
                break
            b.zycie = max(1, b.zycie_max // 2)
            b.zloto //= 2
            poz = ostatnie_ognisko

    w.zloto = b.zloto
    w.pd = b.pd
    return w


# ---------------------------------------------------------------- raport


def symuluj(system: str, powtorzen: int, dane: dict, seed: int = 12345):
    lochy = dungeon.zbuduj_zestaw(system, dane["kampanie"])
    postacie = bohaterowie(system, dane["klasy"])
    rng = random.Random(seed)

    na_mape: dict[int, list[Wynik]] = {}
    na_klase: dict[str, list[Wynik]] = {b.nazwa: [] for b in postacie}

    for loch in lochy:
        na_mape[loch.numer] = []
        for b in postacie:
            for _ in range(powtorzen):
                wyn = zagraj(rng, loch, b, dane)
                na_mape[loch.numer].append(wyn)
                na_klase[b.nazwa].append(wyn)
    return lochy, na_mape, na_klase


def proc(wyniki: list[Wynik], pole: str) -> float:
    return 100.0 * sum(1 for w in wyniki if getattr(w, pole)) / len(wyniki)


def sredn(wyniki: list[Wynik], pole: str) -> float:
    return statistics.fmean(getattr(w, pole) for w in wyniki)


def raport(system: str, powtorzen: int, dane: dict, szczegoly: bool) -> dict:
    lochy, na_mape, na_klase = symuluj(system, powtorzen, dane)
    wszystkie = [w for lista in na_mape.values() for w in lista]

    print(f"\n{'=' * 74}")
    print(f"  {system.upper()}  —  {len(lochy)} map × {len(na_klase)} klas × {powtorzen} partii "
          f"= {len(wszystkie)} rozgrywek")
    print("=" * 74)
    print(f"  Zwycięstwa:            {proc(wszystkie, 'wygrana'):5.1f} %")
    print(f"  Porażki całkowite:     {proc(wszystkie, 'porazka_calkowita'):5.1f} %")
    print(f"  Średnio tur na partię: {sredn(wszystkie, 'tury'):5.1f}")
    print(f"  Średnio walk:          {sredn(wszystkie, 'walki'):5.1f}")
    print(f"  Średnio powrotów do ogniska: {sredn(wszystkie, 'smierci'):.2f}")
    print(f"  Średnie życie przed bossem:  {sredn(wszystkie, 'zycie_przed_bossem'):.1f}")
    print(f"  Średnie złoto:         {sredn(wszystkie, 'zloto'):5.1f}")
    if system == "rpg":
        print(f"  Średnie PD:            {sredn(wszystkie, 'pd'):5.1f}")

    print("\n  Klasa            zwycięstwa   tury   walki  życie przed bossem")
    print("  " + "-" * 62)
    for nazwa, lista in na_klase.items():
        print(f"  {nazwa:16} {proc(lista, 'wygrana'):6.1f} %  {sredn(lista, 'tury'):6.1f} "
              f"{sredn(lista, 'walki'):6.1f}  {sredn(lista, 'zycie_przed_bossem'):8.1f}")

    # trudność wg pozycji mapy w wyprawie
    print("\n  Trudność w obrębie wyprawy (mapa 1 → 6):")
    print("  " + "-" * 62)
    for poz in range(1, 7):
        lista = [w for l in lochy if l.trudnosc == poz for w in na_mape[l.numer]]
        if lista:
            print(f"    mapa {poz}:  zwycięstwa {proc(lista, 'wygrana'):5.1f} %   "
                  f"tury {sredn(lista, 'tury'):5.1f}   powroty {sredn(lista, 'smierci'):.2f}")

    najgorsze = sorted(na_mape.items(), key=lambda kv: proc(kv[1], "wygrana"))[:5]
    print("\n  Najtrudniejsze mapy:")
    print("  " + "-" * 62)
    for numer, lista in najgorsze:
        loch = next(l for l in lochy if l.numer == numer)
        print(f"    {numer:2}. {loch.nazwa:28} {proc(lista, 'wygrana'):5.1f} %  "
              f"({loch.wyprawa})")

    if szczegoly:
        print("\n  Wszystkie mapy:")
        print("  " + "-" * 62)
        for loch in lochy:
            lista = na_mape[loch.numer]
            print(f"    {loch.numer:2}. {loch.nazwa:28} zwyc. {proc(lista, 'wygrana'):5.1f} %  "
                  f"tury {sredn(lista, 'tury'):5.1f}")

    return {
        "system": system,
        "wygrane": proc(wszystkie, "wygrana"),
        "porazki": proc(wszystkie, "porazka_calkowita"),
        "tury": sredn(wszystkie, "tury"),
        "na_mape": {n: proc(l, "wygrana") for n, l in na_mape.items()},
        "na_klase": {n: proc(l, "wygrana") for n, l in na_klase.items()},
        "wg_trudnosci": {
            poz: proc([w for l in lochy if l.trudnosc == poz for w in na_mape[l.numer]], "wygrana")
            for poz in range(1, 7)
            if any(l.trudnosc == poz for l in lochy)
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Symulator rozgrywki Lochy i Kości")
    ap.add_argument("--system", choices=dungeon.__dict__.get("SYSTEMY", ("dzieci", "crawl", "rpg")),
                    help="tylko jeden system")
    ap.add_argument("--powtorzen", type=int, default=60, help="partii na mapę i klasę")
    ap.add_argument("--szczegoly", action="store_true", help="wypisz wynik każdej mapy")
    ap.add_argument("--json", type=Path, help="zapisz surowe wyniki do pliku")
    args = ap.parse_args()

    dane = {n: wczytaj(n) for n in ("potwory", "skarby", "wydarzenia", "klasy", "czary", "kampanie")}
    systemy = [args.system] if args.system else ["dzieci", "crawl", "rpg"]

    wyniki = [raport(s, args.powtorzen, dane, args.szczegoly) for s in systemy]

    if args.json:
        args.json.write_text(json.dumps(wyniki, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nZapisano {args.json}")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
