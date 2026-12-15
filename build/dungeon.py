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
    exits: set[str] = field(default_factory=set)  # kierunki bez ściany
    text: str = "empty"
    moc: int = 0        # siła potwora 1-3 (0 = nie potwór)
    xp: int = 0         # punkty doświadczenia (tryb RPG)
    dystans: int = 0    # odległość BFS od wejścia

    @property
    def slepy_zaulek(self) -> bool:
        return len(self.exits) == 1


@dataclass
class Loch:
    numer: int
    name: str
    wyprawa: str
    theme: str
    trudnosc: int          # 1-6 w obrębie wyprawy
    width: int
    height: int
    seed: int
    rooms: list[list[Komnata]]
    start: tuple[int, int]
    boss: tuple[int, int]
    door: tuple[int, int]
    key: tuple[int, int]
    boss_nazwa: str = ""
    final: bool = False

    def k(self, x: int, y: int) -> Komnata:
        return self.rooms[y][x]

    def wszystkie(self):
        for rzad in self.rooms:
            yield from rzad

    def licznik(self) -> dict[str, int]:
        c: dict[str, int] = {}
        for km in self.wszystkie():
            c[km.text] = c.get(km.text, 0) + 1
        return c


# ---------------------------------------------------------------- labirynt


def _labirynt(rng: random.Random, width: int, height: int, petle: float) -> list[list[Komnata]]:
    """Randomized DFS (drzewo rozpinające) + dodatkowe przejścia tworzące pętle."""
    siatka = [[Komnata(x, y) for x in range(width)] for y in range(height)]

    start = (rng.randrange(width), rng.randrange(height))
    odwiedzone = {start}
    stos = [start]
    while stos:
        x, y = stos[-1]
        sasiedzi = []
        for kier, (dx, dy) in DELTA.items():
            nx, ny = x + dx, y + dy
            if 0 <= nx < width and 0 <= ny < height and (nx, ny) not in odwiedzone:
                sasiedzi.append((kier, nx, ny))
        if not sasiedzi:
            stos.pop()
            continue
        kier, nx, ny = rng.choice(sasiedzi)
        siatka[y][x].exits.add(kier)
        siatka[ny][nx].exits.add(PRZECIWNY[kier])
        odwiedzone.add((nx, ny))
        stos.append((nx, ny))

    # pętle: część ścian wewnętrznych burzymy, żeby nie było jednej długiej rurki
    sciany = []
    for y in range(height):
        for x in range(width):
            for kier in (E, S):
                dx, dy = DELTA[kier]
                nx, ny = x + dx, y + dy
                if 0 <= nx < width and 0 <= ny < height and kier not in siatka[y][x].exits:
                    sciany.append((x, y, kier, nx, ny))
    rng.shuffle(sciany)
    for x, y, kier, nx, ny in sciany[: int(len(sciany) * petle)]:
        siatka[y][x].exits.add(kier)
        siatka[ny][nx].exits.add(PRZECIWNY[kier])

    return siatka


def _bfs(siatka, width, height, zrodlo, blokada=None) -> dict[tuple[int, int], int]:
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
        for kier in sorted(siatka[y][x].exits):
            dx, dy = DELTA[kier]
            nx, ny = x + dx, y + dy
            if 0 <= nx < width and 0 <= ny < height and (nx, ny) not in dist:
                dist[(nx, ny)] = dist[(x, y)] + 1
                q.append((nx, ny))
    return dist


# ---------------------------------------------------------------- zawartość

# ile czego na planszy, w zależności od liczby komnat i trudności 1-6
def _kwoty(n: int, trudnosc: int, dziecko: bool, twardosc_systemu: float = 0.0,
           kieszonkowy: bool = False) -> list[tuple[str, int]]:
    def count(ulamek: float) -> int:
        return max(1, round(n * ulamek))

    if kieszonkowy:
        # mini-loch na panelu A7: tylko ikony, które da się rozpoznać przy 5 mm,
        # i tylko te, które obsługuje uproszczona zasada na jeden k6
        return [
            ("campfire", count(0.085)),
            ("treasure", count(0.12)),
            ("potion", count(0.06)),
            ("trap", count(0.085)),
            ("riddle", count(0.04)),
            ("monster1", count(0.13 - 0.03 * (trudnosc - 1) / 4)),
            ("monster2", count(0.09 + 0.02 * (trudnosc - 1) / 4)),
            ("monster3", count(0.03 + 0.04 * (trudnosc - 1) / 4)),
        ]

    if dziecko:
        return [
            ("campfire", count(0.10)),
            ("treasure", count(0.085)),
            ("gem", count(0.10)),
            ("potion", count(0.06)),
            ("monster1", count(0.13)),
            ("monster2", count(0.07 + 0.012 * trudnosc)),
            ("trap", count(0.06)),
            ("riddle", count(0.05)),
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
        ("campfire", max(2, count(0.07 - 0.02 * twardo))),
        ("merchant", count(0.022)),
        ("treasure", count(0.06)),
        ("gold", count(0.05)),
        ("gem", count(0.022)),
        ("potion", count(0.04)),
        ("altar", count(0.022)),
        ("riddle", count(0.038)),
        ("water", count(0.022)),
        ("web", count(0.022)),
        ("skull", count(0.022)),
        ("trap", count(0.06 + 0.025 * twardo)),
        ("monster1", count(0.10 - 0.035 * twardo)),
        ("monster2", count(0.075 + 0.010 * twardo)),
        ("monster3", count(0.035 + 0.045 * twardo)),
    ]


def _rozstaw_rozproszone(kandydaci, dist_fn, count):
    """Greedy farthest-point: ogniska mają być rozrzucone, nie w jednym kącie."""
    wybrane = []
    pula = list(kandydaci)
    if not pula:
        return wybrane
    pula.sort(key=lambda p: -dist_fn(p))
    wybrane.append(pula.pop(0))
    while len(wybrane) < count and pula:
        najlepszy = max(pula, key=lambda p: min(abs(p[0] - w[0]) + abs(p[1] - w[1]) for w in wybrane))
        pula.remove(najlepszy)
        wybrane.append(najlepszy)
    return wybrane


def _rozstaw_ogniska(kandydaci, dist_fn, count):
    """Ogniska rozrzucone po planszy, ale pierwsze z nich blisko wejścia.

    Ognisko jest punktem kontrolnym: dopóki bohater do żadnego nie dotrze, śmierć
    kończy całą wyprawę. Zwykły farthest-point stawiał pierwsze ognisko *najdalej*
    od wejścia, więc początek lochu był loterią — w Szybkim Lochu 20-42 % partii
    kończyło się śmiercią przed pierwszym odpoczynkiem, i to ta loteria, a nie
    projektowana trudność, decydowała o wyniku mapy. Jedno ognisko w bliższej
    połowie planszy zdejmuje loterię, nie ruszając reszty rozkładu.
    """
    pula = list(kandydaci)
    if not pula or count <= 0:
        return []
    threshold = max(dist_fn(p) for p in pula) * 0.5
    blisko = [p for p in pula if dist_fn(p) <= threshold]
    if not blisko:
        return _rozstaw_rozproszone(pula, dist_fn, count)
    # najdalsze z tych bliskich — żeby nie wypadło tuż obok wejścia
    pierwsze = max(blisko, key=lambda p: (dist_fn(p), p))
    pula.remove(pierwsze)
    return [pierwsze] + _rozstaw_rozproszone(pula, dist_fn, count - 1)


def generuj(
    seed: int,
    width: int = 7,
    height: int = 9,
    numer: int = 1,
    name: str = "Bezimienny Loch",
    wyprawa: str = "",
    theme: str = "crypts",
    trudnosc: int = 1,
    boss_nazwa: str = "Strażnik",
    final: bool = False,
    dziecko: bool = False,
    twardosc_systemu: float = 0.0,
    kieszonkowy: bool = False,
) -> Loch:
    rng = random.Random(seed)
    petle = 0.10 if dziecko else (0.13 if kieszonkowy else 0.16)
    siatka = _labirynt(rng, width, height, petle)

    # wejście zawsze w dolnym rzędzie — czytelny, powtarzalny punkt startu
    start = (rng.randrange(width), height - 1)

    dist = _bfs(siatka, width, height, start)
    # boss najdalej od wejścia
    boss = max(dist, key=lambda p: (dist[p], rng.random()))

    # boss musi być ślepym zaułkiem — zamurowujemy nadmiarowe przejścia
    bx, by = boss
    kb = siatka[by][bx]
    if len(kb.exits) > 1:
        # zostawiamy wyjście prowadzące w stronę wejścia (najmniejszy dystans)
        najlepsze = min(
            sorted(kb.exits),  # remis rozstrzygany alfabetycznie, nie kolejnością zbioru
            key=lambda kier: dist.get((bx + DELTA[kier][0], by + DELTA[kier][1]), 10**6),
        )
        for kier in sorted(kb.exits):
            if kier == najlepsze:
                continue
            dx, dy = DELTA[kier]
            siatka[by + dy][bx + dx].exits.discard(PRZECIWNY[kier])
            kb.exits.discard(kier)

    # zamknięte drzwi = jedyna komnata sąsiadująca z bossem
    kier = next(iter(kb.exits))
    door = (bx + DELTA[kier][0], by + DELTA[kier][1])

    # dystanse liczone bez przechodzenia przez drzwi (tak wygląda gra przed zdobyciem klucza)
    dist_bez = _bfs(siatka, width, height, start, blokada=door)
    dist = _bfs(siatka, width, height, start)
    for km in (siatka[y][x] for y in range(height) for x in range(width)):
        km.dystans = dist.get((km.x, km.y), 0)

    zajete = {start, boss, door}
    siatka[start[1]][start[0]].text = "entrance"
    siatka[by][bx].text = "boss"
    siatka[by][bx].moc = 3
    siatka[door[1]][door[0]].text = "door"

    # klucz: osiągalny bez przechodzenia przez drzwi, ale nie tuż przy wejściu
    kandydaci_klucz = [p for p in dist_bez if p not in zajete]
    maks = max(dist_bez[p] for p in kandydaci_klucz)
    daleko = [p for p in kandydaci_klucz if dist_bez[p] >= maks * 0.45]
    key = rng.choice(daleko or kandydaci_klucz)
    zajete.add(key)
    siatka[key[1]][key[0]].text = "key"

    # --- reszta zawartości ---
    wolne = [(x, y) for y in range(height) for x in range(width) if (x, y) not in zajete]
    rng.shuffle(wolne)
    slepe = [p for p in wolne if siatka[p[1]][p[0]].slepy_zaulek]

    for rodzaj, count in _kwoty(width * height, trudnosc, dziecko, twardosc_systemu, kieszonkowy):
        count = min(count, len(wolne))
        if count <= 0:
            continue
        if rodzaj == "campfire":
            wybor = _rozstaw_ogniska(wolne, lambda p: dist.get(p, 0), count)
        elif rodzaj in ("treasure", "gem", "gold"):
            # łupy chowamy w ślepych zaułkach — zbaczanie z trasy ma się opłacać,
            # ale rozrzucone po planszy, żeby nie zrobił się jeden róg pełen skrzyń
            preferowane = [p for p in slepe if p in wolne]
            wybor = _rozstaw_rozproszone(preferowane, lambda p: dist.get(p, 0), count)
            reszta = count - len(wybor)
            if reszta > 0:
                pozostale = [p for p in wolne if p not in wybor]
                wybor += _rozstaw_rozproszone(pozostale, lambda p: dist.get(p, 0), reszta)
        elif rodzaj == "monster1":
            wybor = sorted(wolne, key=lambda p: (dist.get(p, 0), rng.random()))[:count]
        elif rodzaj == "monster3":
            wybor = sorted(wolne, key=lambda p: (-dist.get(p, 0), rng.random()))[:count]
        else:
            wybor = wolne[:count]

        for p in wybor:
            km = siatka[p[1]][p[0]]
            km.text = rodzaj
            if rodzaj.startswith("monster"):
                km.moc = int(rodzaj[-1])
                km.xp = {1: 1, 2: 3, 3: 6}[km.moc]
            wolne.remove(p)
            if p in slepe:
                slepe.remove(p)

    siatka[by][bx].xp = 12 if final else 8

    return Loch(
        numer=numer, name=name, wyprawa=wyprawa, theme=theme, trudnosc=trudnosc,
        width=width, height=height, seed=seed, rooms=siatka,
        start=start, boss=boss, door=door, key=key,
        boss_nazwa=boss_nazwa, final=final,
    )


# ---------------------------------------------------------------- walidacja


def sprawdz(loch: Loch) -> list[str]:
    bledy = []
    dist = _bfs(loch.rooms, loch.width, loch.height, loch.start)
    if len(dist) != loch.width * loch.height:
        bledy.append(f"mapa {loch.numer}: {loch.width * loch.height - len(dist)} komnat odciętych")

    kb = loch.k(*loch.boss)
    if len(kb.exits) != 1:
        bledy.append(f"mapa {loch.numer}: boss ma {len(kb.exits)} wyjść (ma być ślepym zaułkiem)")

    bez_drzwi = _bfs(loch.rooms, loch.width, loch.height, loch.start, blokada=loch.door)
    if loch.boss in bez_drzwi:
        bledy.append(f"mapa {loch.numer}: boss osiągalny z pominięciem zamkniętych drzwi")
    if loch.key not in bez_drzwi:
        bledy.append(f"mapa {loch.numer}: klucz leży za drzwiami, których otwiera")

    c = loch.licznik()
    if c.get("campfire", 0) < 2:
        bledy.append(f"mapa {loch.numer}: za mało ognisk ({c.get('campfire', 0)})")
    loot = c.get("treasure", 0) + c.get("gold", 0) + c.get("gem", 0)
    if loot < 2:
        bledy.append(f"mapa {loch.numer}: za mało łupów ({loot})")
    if dist[loch.boss] < (loch.width + loch.height) // 2:
        bledy.append(f"mapa {loch.numer}: boss za blisko wejścia (dystans {dist[loch.boss]})")
    return bledy


# ---------------------------------------------------------------- kampanie


def wczytaj_kampanie(sciezka: Path | None = None) -> dict:
    sciezka = sciezka or Path(__file__).resolve().parent.parent / "data" / "campaigns.json"
    return json.loads(sciezka.read_text(encoding="utf-8"))


def zbuduj_zestaw(system: str, campaigns: dict | None = None) -> list[Loch]:
    """Wszystkie lochy dla danego systemu (dzieci / crawl / rpg)."""
    campaigns = campaigns or wczytaj_kampanie()
    cfg = campaigns[system]
    dziecko = system == "kids"
    lochy: list[Loch] = []
    numer = 0
    for wyp in cfg["quests"]:
        for i, mapa in enumerate(wyp["maps"], start=1):
            numer += 1
            ostatnia = i == len(wyp["maps"])
            lochy.append(
                generuj(
                    seed=cfg["base_seed"] + numer * 977,
                    width=cfg["width"], height=cfg["height"],
                    numer=numer,
                    name=mapa["name"],
                    wyprawa=wyp["name"],
                    theme=wyp["theme"],
                    trudnosc=i,
                    boss_nazwa=wyp["boss"] if ostatnia else mapa.get("boss", "Strażnik Komnaty"),
                    final=ostatnia,
                    dziecko=dziecko,
                    twardosc_systemu=cfg.get("toughness", 0.0),
                )
            )
    return lochy


def zbuduj_kieszonkowe(system: str, campaigns: dict | None = None) -> list[Loch]:
    """Pięć mini-lochów 6×8 na panele książeczki kieszonkowej."""
    campaigns = campaigns or wczytaj_kampanie()
    cfg = campaigns[system]
    lochy = []
    for i, mapa in enumerate(cfg["pocket"], start=1):
        lochy.append(
            generuj(
                seed=cfg["base_seed"] + 50_000 + i * 613,
                width=6, height=8,
                numer=i,
                name=mapa["name"],
                wyprawa="Loch w kieszeni",
                theme=mapa.get("theme", "crypts"),
                trudnosc=min(6, i + 1),
                boss_nazwa=mapa["boss"],
                final=(i == len(cfg["pocket"])),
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
            "entrance": "@", "boss": "B", "door": "D", "key": "k", "treasure": "$",
            "gold": "$", "gem": "*", "campfire": "f", "merchant": "m", "trap": "^",
            "altar": "A", "riddle": "?", "water": "~", "web": "w", "skull": "x",
            "potion": "p", "monster1": "1", "monster2": "2", "monster3": "3", "empty": ".",
        }
        for y in range(loch.height):
            gora, srodek = "", ""
            for x in range(loch.width):
                km = loch.k(x, y)
                gora += "+   " if N in km.exits else "+---"
                srodek += ("  %s " % znaki.get(km.text, "?")) if W in km.exits else (" | %s" % znaki.get(km.text, "?"))
            print(gora + "+")
            print(srodek + " |")
        print("+---" * loch.width + "+")
        for b in sprawdz(loch):
            print("BŁĄD:", b)
        return 0

    if args.check_all:
        bledy, razem = [], 0
        # Mini-lochy z książeczek też muszą być przechodzalne — mają własne kwoty
        # zawartości (`_kwoty(kieszonkowy=True)`) i własne rozmiary, więc zmiana,
        # która nie ruszy dużych map, potrafi zepsuć akurat te.
        for system in ("kids", "crawl", "rpg"):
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
