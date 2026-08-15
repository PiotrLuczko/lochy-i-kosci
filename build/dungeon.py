#!/usr/bin/env python3
"""
Proceduralny generator lochów dla "Lochy i Kości".

Ten sam seed zawsze daje tę samą planszę, więc wydrukowany PDF da się odtworzyć
w nieskończoność bez trzymania plików wynikowych.

Gwarancje sprawdzane przez --check-all:
  * każda komnata jest osiągalna z wejścia,
  * boss jest ślepym zaułkiem za zamkniętymi drzwiami,
  * klucz leży po stronie wejścia (da się go zdobyć przed drzwiami),
  * jest dość ognisk i skarbów, żeby loch dało się przejść.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------- kierunki

N, E, S, W = "N", "E", "S", "W"
DELTA = {N: (0, -1), E: (1, 0), S: (0, 1), W: (-1, 0)}
PRZECIWNY = {N: S, S: N, E: W, W: E}


@dataclass
class Komnata:
    x: int
    y: int
    wyjscia: set[str] = field(default_factory=set)  # kierunki bez ściany
    tresc: str = "pusta"
    moc: int = 0        # siła potwora 1-3 (0 = nie potwór)
    pd: int = 0         # punkty doświadczenia (tryb RPG)
    dystans: int = 0    # odległość BFS od wejścia

    @property
    def slepy_zaulek(self) -> bool:
        return len(self.wyjscia) == 1


@dataclass
class Loch:
    numer: int
    nazwa: str
    wyprawa: str
    motyw: str
    trudnosc: int          # 1-6 w obrębie wyprawy
    szer: int
    wys: int
    seed: int
    komnaty: list[list[Komnata]]
    start: tuple[int, int]
    boss: tuple[int, int]
    drzwi: tuple[int, int]
    klucz: tuple[int, int]
    boss_nazwa: str = ""
    finalowy: bool = False

    def k(self, x: int, y: int) -> Komnata:
        return self.komnaty[y][x]

    def wszystkie(self):
        for rzad in self.komnaty:
            yield from rzad

    def licznik(self) -> dict[str, int]:
        c: dict[str, int] = {}
        for km in self.wszystkie():
            c[km.tresc] = c.get(km.tresc, 0) + 1
        return c


# ---------------------------------------------------------------- labirynt


def _labirynt(rng: random.Random, szer: int, wys: int, petle: float) -> list[list[Komnata]]:
    """Randomized DFS (drzewo rozpinające) + dodatkowe przejścia tworzące pętle."""
    siatka = [[Komnata(x, y) for x in range(szer)] for y in range(wys)]

    start = (rng.randrange(szer), rng.randrange(wys))
    odwiedzone = {start}
    stos = [start]
    while stos:
        x, y = stos[-1]
        sasiedzi = []
        for kier, (dx, dy) in DELTA.items():
            nx, ny = x + dx, y + dy
            if 0 <= nx < szer and 0 <= ny < wys and (nx, ny) not in odwiedzone:
                sasiedzi.append((kier, nx, ny))
        if not sasiedzi:
            stos.pop()
            continue
        kier, nx, ny = rng.choice(sasiedzi)
        siatka[y][x].wyjscia.add(kier)
        siatka[ny][nx].wyjscia.add(PRZECIWNY[kier])
        odwiedzone.add((nx, ny))
        stos.append((nx, ny))

    # pętle: część ścian wewnętrznych burzymy, żeby nie było jednej długiej rurki
    sciany = []
    for y in range(wys):
        for x in range(szer):
            for kier in (E, S):
                dx, dy = DELTA[kier]
                nx, ny = x + dx, y + dy
                if 0 <= nx < szer and 0 <= ny < wys and kier not in siatka[y][x].wyjscia:
                    sciany.append((x, y, kier, nx, ny))
    rng.shuffle(sciany)
    for x, y, kier, nx, ny in sciany[: int(len(sciany) * petle)]:
        siatka[y][x].wyjscia.add(kier)
        siatka[ny][nx].wyjscia.add(PRZECIWNY[kier])

    return siatka


def _bfs(siatka, szer, wys, zrodlo, blokada=None) -> dict[tuple[int, int], int]:
    dist = {zrodlo: 0}
    q = deque([zrodlo])
    while q:
        x, y = q.popleft()
        if blokada and (x, y) == blokada and (x, y) != zrodlo:
            continue  # przez zamknięte drzwi nie przechodzimy
        # sorted(), bo `wyjscia` to zbiór stringów: kolejność iteracji zbioru zależy
        # od PYTHONHASHSEED, a od niej zależy kolejność wstawiania do `dist`.
        # Bez tego ten sam seed dawał różne mapy w różnych procesach — czyli przy
        # każdym `make all`. Zalaminowana plansza musi się dać odtworzyć.
        for kier in sorted(siatka[y][x].wyjscia):
            dx, dy = DELTA[kier]
            nx, ny = x + dx, y + dy
            if 0 <= nx < szer and 0 <= ny < wys and (nx, ny) not in dist:
                dist[(nx, ny)] = dist[(x, y)] + 1
                q.append((nx, ny))
    return dist


# ---------------------------------------------------------------- zawartość

# ile czego na planszy, w zależności od liczby komnat i trudności 1-6
def _kwoty(n: int, trudnosc: int, dziecko: bool, twardosc_systemu: float = 0.0,
           kieszonkowy: bool = False) -> list[tuple[str, int]]:
    def ile(ulamek: float) -> int:
        return max(1, round(n * ulamek))

    if kieszonkowy:
        # mini-loch na panelu A7: tylko ikony, które da się rozpoznać przy 5 mm,
        # i tylko te, które obsługuje uproszczona zasada na jeden k6
        return [
            ("ognisko", ile(0.085)),
            ("skarb", ile(0.12)),
            ("mikstura", ile(0.06)),
            ("pulapka", ile(0.085)),
            ("zagadka", ile(0.04)),
            ("potwor1", ile(0.13 - 0.03 * (trudnosc - 1) / 4)),
            ("potwor2", ile(0.09 + 0.02 * (trudnosc - 1) / 4)),
            ("potwor3", ile(0.03 + 0.04 * (trudnosc - 1) / 4)),
        ]

    if dziecko:
        return [
            ("ognisko", ile(0.10)),
            ("skarb", ile(0.085)),
            ("klejnot", ile(0.10)),
            ("mikstura", ile(0.06)),
            ("potwor1", ile(0.13)),
            ("potwor2", ile(0.07 + 0.012 * trudnosc)),
            ("pulapka", ile(0.06)),
            ("zagadka", ile(0.05)),
        ]

    # 0.0 na pierwszej mapie wyprawy, 1.0 na ostatniej; twardosc_systemu podnosi
    # cały loch — bohaterowie RPG są mocniejsi, więc dostają gęstszy opór
    # Sufit ma tylko chronić przed absurdalną gęstością, a nie kasować progresję.
    # Przy `twardosc_systemu` 1.2 stary sufit 1.5 wiązał już od mapy 4, więc mapy
    # 4, 5 i 6 miały identyczną zawartość i trudność przestawała rosnąć.
    twardo = min(2.5, (trudnosc - 1) / 5.0 + twardosc_systemu)
    # Uwaga na gęstość: wejście na ikonę kończy ruch, więc przy zapełnionej planszy
    # rzut k6 przestaje cokolwiek znaczyć — bohater i tak przechodzi jedno pole.
    # Około jednej czwartej komnat zostaje pusta, żeby ruch miał sens.
    return [
        ("ognisko", max(2, ile(0.07 - 0.02 * twardo))),
        ("kupiec", ile(0.022)),
        ("skarb", ile(0.06)),
        ("zloto", ile(0.05)),
        ("klejnot", ile(0.022)),
        ("mikstura", ile(0.04)),
        ("oltarz", ile(0.022)),
        ("zagadka", ile(0.038)),
        ("woda", ile(0.022)),
        ("pajeczyna", ile(0.022)),
        ("czaszka", ile(0.022)),
        ("pulapka", ile(0.06 + 0.025 * twardo)),
        ("potwor1", ile(0.10 - 0.035 * twardo)),
        ("potwor2", ile(0.075 + 0.010 * twardo)),
        ("potwor3", ile(0.035 + 0.045 * twardo)),
    ]


def _rozstaw_rozproszone(kandydaci, dist_fn, ile):
    """Greedy farthest-point: ogniska mają być rozrzucone, nie w jednym kącie."""
    wybrane = []
    pula = list(kandydaci)
    if not pula:
        return wybrane
    pula.sort(key=lambda p: -dist_fn(p))
    wybrane.append(pula.pop(0))
    while len(wybrane) < ile and pula:
        najlepszy = max(pula, key=lambda p: min(abs(p[0] - w[0]) + abs(p[1] - w[1]) for w in wybrane))
        pula.remove(najlepszy)
        wybrane.append(najlepszy)
    return wybrane


def _rozstaw_ogniska(kandydaci, dist_fn, ile):
    """Ogniska rozrzucone po planszy, ale pierwsze z nich blisko wejścia.

    Ognisko jest punktem kontrolnym: dopóki bohater do żadnego nie dotrze, śmierć
    kończy całą wyprawę. Zwykły farthest-point stawiał pierwsze ognisko *najdalej*
    od wejścia, więc początek lochu był loterią — w Szybkim Lochu 20-42 % partii
    kończyło się śmiercią przed pierwszym odpoczynkiem, i to ta loteria, a nie
    projektowana trudność, decydowała o wyniku mapy. Jedno ognisko w bliższej
    połowie planszy zdejmuje loterię, nie ruszając reszty rozkładu.
    """
    pula = list(kandydaci)
    if not pula or ile <= 0:
        return []
    prog = max(dist_fn(p) for p in pula) * 0.5
    blisko = [p for p in pula if dist_fn(p) <= prog]
    if not blisko:
        return _rozstaw_rozproszone(pula, dist_fn, ile)
    # najdalsze z tych bliskich — żeby nie wypadło tuż obok wejścia
    pierwsze = max(blisko, key=lambda p: (dist_fn(p), p))
    pula.remove(pierwsze)
    return [pierwsze] + _rozstaw_rozproszone(pula, dist_fn, ile - 1)


def generuj(
    seed: int,
    szer: int = 7,
    wys: int = 9,
    numer: int = 1,
    nazwa: str = "Bezimienny Loch",
    wyprawa: str = "",
    motyw: str = "krypty",
    trudnosc: int = 1,
    boss_nazwa: str = "Strażnik",
    finalowy: bool = False,
    dziecko: bool = False,
    twardosc_systemu: float = 0.0,
    kieszonkowy: bool = False,
) -> Loch:
    rng = random.Random(seed)
    petle = 0.10 if dziecko else (0.13 if kieszonkowy else 0.16)
    siatka = _labirynt(rng, szer, wys, petle)

    # wejście zawsze w dolnym rzędzie — czytelny, powtarzalny punkt startu
    start = (rng.randrange(szer), wys - 1)

    dist = _bfs(siatka, szer, wys, start)
    # boss najdalej od wejścia
    boss = max(dist, key=lambda p: (dist[p], rng.random()))

    # boss musi być ślepym zaułkiem — zamurowujemy nadmiarowe przejścia
    bx, by = boss
    kb = siatka[by][bx]
    if len(kb.wyjscia) > 1:
        # zostawiamy wyjście prowadzące w stronę wejścia (najmniejszy dystans)
        najlepsze = min(
            sorted(kb.wyjscia),  # remis rozstrzygany alfabetycznie, nie kolejnością zbioru
            key=lambda kier: dist.get((bx + DELTA[kier][0], by + DELTA[kier][1]), 10**6),
        )
        for kier in sorted(kb.wyjscia):
            if kier == najlepsze:
                continue
            dx, dy = DELTA[kier]
            siatka[by + dy][bx + dx].wyjscia.discard(PRZECIWNY[kier])
            kb.wyjscia.discard(kier)

    # zamknięte drzwi = jedyna komnata sąsiadująca z bossem
    kier = next(iter(kb.wyjscia))
    drzwi = (bx + DELTA[kier][0], by + DELTA[kier][1])

    # dystanse liczone bez przechodzenia przez drzwi (tak wygląda gra przed zdobyciem klucza)
    dist_bez = _bfs(siatka, szer, wys, start, blokada=drzwi)
    dist = _bfs(siatka, szer, wys, start)
    for km in (siatka[y][x] for y in range(wys) for x in range(szer)):
        km.dystans = dist.get((km.x, km.y), 0)

    zajete = {start, boss, drzwi}
    siatka[start[1]][start[0]].tresc = "wejscie"
    siatka[by][bx].tresc = "boss"
    siatka[by][bx].moc = 3
    siatka[drzwi[1]][drzwi[0]].tresc = "drzwi"

    # klucz: osiągalny bez przechodzenia przez drzwi, ale nie tuż przy wejściu
    kandydaci_klucz = [p for p in dist_bez if p not in zajete]
    maks = max(dist_bez[p] for p in kandydaci_klucz)
    daleko = [p for p in kandydaci_klucz if dist_bez[p] >= maks * 0.45]
    klucz = rng.choice(daleko or kandydaci_klucz)
    zajete.add(klucz)
    siatka[klucz[1]][klucz[0]].tresc = "klucz"

    # --- reszta zawartości ---
    wolne = [(x, y) for y in range(wys) for x in range(szer) if (x, y) not in zajete]
    rng.shuffle(wolne)
    slepe = [p for p in wolne if siatka[p[1]][p[0]].slepy_zaulek]

    for rodzaj, ile in _kwoty(szer * wys, trudnosc, dziecko, twardosc_systemu, kieszonkowy):
        ile = min(ile, len(wolne))
        if ile <= 0:
            continue
        if rodzaj == "ognisko":
            wybor = _rozstaw_ogniska(wolne, lambda p: dist.get(p, 0), ile)
        elif rodzaj in ("skarb", "klejnot", "zloto"):
            # łupy chowamy w ślepych zaułkach — zbaczanie z trasy ma się opłacać,
            # ale rozrzucone po planszy, żeby nie zrobił się jeden róg pełen skrzyń
            preferowane = [p for p in slepe if p in wolne]
            wybor = _rozstaw_rozproszone(preferowane, lambda p: dist.get(p, 0), ile)
            reszta = ile - len(wybor)
            if reszta > 0:
                pozostale = [p for p in wolne if p not in wybor]
                wybor += _rozstaw_rozproszone(pozostale, lambda p: dist.get(p, 0), reszta)
        elif rodzaj == "potwor1":
            wybor = sorted(wolne, key=lambda p: (dist.get(p, 0), rng.random()))[:ile]
        elif rodzaj == "potwor3":
            wybor = sorted(wolne, key=lambda p: (-dist.get(p, 0), rng.random()))[:ile]
        else:
            wybor = wolne[:ile]

        for p in wybor:
            km = siatka[p[1]][p[0]]
            km.tresc = rodzaj
            if rodzaj.startswith("potwor"):
                km.moc = int(rodzaj[-1])
                km.pd = {1: 1, 2: 3, 3: 6}[km.moc]
            wolne.remove(p)
            if p in slepe:
                slepe.remove(p)

    siatka[by][bx].pd = 12 if finalowy else 8

    return Loch(
        numer=numer, nazwa=nazwa, wyprawa=wyprawa, motyw=motyw, trudnosc=trudnosc,
        szer=szer, wys=wys, seed=seed, komnaty=siatka,
        start=start, boss=boss, drzwi=drzwi, klucz=klucz,
        boss_nazwa=boss_nazwa, finalowy=finalowy,
    )


# ---------------------------------------------------------------- walidacja


def sprawdz(loch: Loch) -> list[str]:
    bledy = []
    dist = _bfs(loch.komnaty, loch.szer, loch.wys, loch.start)
    if len(dist) != loch.szer * loch.wys:
        bledy.append(f"mapa {loch.numer}: {loch.szer * loch.wys - len(dist)} komnat odciętych")

    kb = loch.k(*loch.boss)
    if len(kb.wyjscia) != 1:
        bledy.append(f"mapa {loch.numer}: boss ma {len(kb.wyjscia)} wyjść (ma być ślepym zaułkiem)")

    bez_drzwi = _bfs(loch.komnaty, loch.szer, loch.wys, loch.start, blokada=loch.drzwi)
    if loch.boss in bez_drzwi:
        bledy.append(f"mapa {loch.numer}: boss osiągalny z pominięciem zamkniętych drzwi")
    if loch.klucz not in bez_drzwi:
        bledy.append(f"mapa {loch.numer}: klucz leży za drzwiami, których otwiera")

    c = loch.licznik()
    if c.get("ognisko", 0) < 2:
        bledy.append(f"mapa {loch.numer}: za mało ognisk ({c.get('ognisko', 0)})")
    lup = c.get("skarb", 0) + c.get("zloto", 0) + c.get("klejnot", 0)
    if lup < 2:
        bledy.append(f"mapa {loch.numer}: za mało łupów ({lup})")
    if dist[loch.boss] < (loch.szer + loch.wys) // 2:
        bledy.append(f"mapa {loch.numer}: boss za blisko wejścia (dystans {dist[loch.boss]})")
    return bledy


# ---------------------------------------------------------------- kampanie


def wczytaj_kampanie(sciezka: Path | None = None) -> dict:
    sciezka = sciezka or Path(__file__).resolve().parent.parent / "data" / "kampanie.json"
    return json.loads(sciezka.read_text(encoding="utf-8"))


def zbuduj_zestaw(system: str, kampanie: dict | None = None) -> list[Loch]:
    """Wszystkie lochy dla danego systemu (dzieci / crawl / rpg)."""
    kampanie = kampanie or wczytaj_kampanie()
    cfg = kampanie[system]
    dziecko = system == "dzieci"
    lochy: list[Loch] = []
    numer = 0
    for wyp in cfg["wyprawy"]:
        for i, mapa in enumerate(wyp["mapy"], start=1):
            numer += 1
            ostatnia = i == len(wyp["mapy"])
            lochy.append(
                generuj(
                    seed=cfg["seed_bazowy"] + numer * 977,
                    szer=cfg["szer"], wys=cfg["wys"],
                    numer=numer,
                    nazwa=mapa["nazwa"],
                    wyprawa=wyp["nazwa"],
                    motyw=wyp["motyw"],
                    trudnosc=i,
                    boss_nazwa=wyp["boss"] if ostatnia else mapa.get("boss", "Strażnik Komnaty"),
                    finalowy=ostatnia,
                    dziecko=dziecko,
                    twardosc_systemu=cfg.get("twardosc", 0.0),
                )
            )
    return lochy


def zbuduj_kieszonkowe(system: str, kampanie: dict | None = None) -> list[Loch]:
    """Pięć mini-lochów 6×8 na panele książeczki kieszonkowej."""
    kampanie = kampanie or wczytaj_kampanie()
    cfg = kampanie[system]
    lochy = []
    for i, mapa in enumerate(cfg["kieszonkowe"], start=1):
        lochy.append(
            generuj(
                seed=cfg["seed_bazowy"] + 50_000 + i * 613,
                szer=6, wys=8,
                numer=i,
                nazwa=mapa["nazwa"],
                wyprawa="Loch w kieszeni",
                motyw=mapa.get("motyw", "krypty"),
                trudnosc=min(6, i + 1),
                boss_nazwa=mapa["boss"],
                finalowy=(i == len(cfg["kieszonkowe"])),
                kieszonkowy=True,
            )
        )
    return lochy


def main() -> int:
    ap = argparse.ArgumentParser(description="Generator lochów Lochy i Kości")
    ap.add_argument("--check-all", action="store_true", help="zwaliduj wszystkie mapy z kampanii")
    ap.add_argument("--seed", type=int, help="wypisz jedną mapę tekstowo")
    args = ap.parse_args()

    if args.seed is not None:
        loch = generuj(seed=args.seed)
        znaki = {
            "wejscie": "@", "boss": "B", "drzwi": "D", "klucz": "k", "skarb": "$",
            "zloto": "$", "klejnot": "*", "ognisko": "f", "kupiec": "m", "pulapka": "^",
            "oltarz": "A", "zagadka": "?", "woda": "~", "pajeczyna": "w", "czaszka": "x",
            "mikstura": "p", "potwor1": "1", "potwor2": "2", "potwor3": "3", "pusta": ".",
        }
        for y in range(loch.wys):
            gora, srodek = "", ""
            for x in range(loch.szer):
                km = loch.k(x, y)
                gora += "+   " if N in km.wyjscia else "+---"
                srodek += ("  %s " % znaki.get(km.tresc, "?")) if W in km.wyjscia else (" | %s" % znaki.get(km.tresc, "?"))
            print(gora + "+")
            print(srodek + " |")
        print("+---" * loch.szer + "+")
        for b in sprawdz(loch):
            print("BŁĄD:", b)
        return 0

    if args.check_all:
        bledy, razem = [], 0
        # Mini-lochy z książeczek też muszą być przechodzalne — mają własne kwoty
        # zawartości (`_kwoty(kieszonkowy=True)`) i własne rozmiary, więc zmiana,
        # która nie ruszy dużych map, potrafi zepsuć akurat te.
        for system in ("dzieci", "crawl", "rpg"):
            for loch in zbuduj_zestaw(system):
                razem += 1
                bledy += [f"[{system}] {b}" for b in sprawdz(loch)]
            for loch in zbuduj_kieszonkowe(system):
                razem += 1
                bledy += [f"[{system}/kieszonkowe] {b}" for b in sprawdz(loch)]
        for b in bledy:
            print("BŁĄD:", b, file=sys.stderr)
        print(f"Sprawdzono {razem} map, błędów: {len(bledy)}")
        return 1 if bledy else 0

    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
