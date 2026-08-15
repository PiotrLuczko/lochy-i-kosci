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
REGENERACJA_BOSSA = 2    # ile życia boss odzyskuje, zanim wrócisz do niego po śmierci
PROG_LECZENIA = 0.45     # poniżej tylu % życia bot szuka ogniska

LUP_SREDNI = {"zloto": 3.5, "skarb": 6.0, "klejnot": 9.8, "kupiec": 0.0}


def leczenie_mikstura(b) -> int:
    """Ile leczy jedna mikstura. U dzieci arkusz mówi „+1 serce", nie 2."""
    return 1 if b.system == "dzieci" else 2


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
    czary: tuple[str, ...] = ()   # znane czary (Mag/Kapłan) — patrz CZARY_STARTOWE
    awans: dict = field(default_factory=dict)   # co daje jeden poziom
    # wartości startowe, do których wraca się przy tworzeniu nowej postaci
    zycie_bazowe: int = 0
    mana_bazowa: int = 0
    atak_bazowy: int = 0
    atrybuty_bazowe: dict = field(default_factory=dict)
    sloty_zajete_start: int = 0
    poziom: int = 1
    sloty: int = 99          # pojemność plecaka z arkusza zasad
    sloty_zajete: int = 0    # broń, zbroja i zdobyte przedmioty stałe
    atak_atrybut: str = ""   # który atrybut wchodzi do ATAK-u (rośnie przy awansie)
    bron_bonus: int = 0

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
    premia_z_zaskoczenia: int = 0   # Cios w plecy — tylko po udanym rzucie 4+
    kupione_trwale: set = field(default_factory=set)   # trwałe ulepszenia: raz na wyprawę

    def reset(self) -> None:
        """Nowa postać — początek wyprawy albo bohater po ostatecznej śmierci."""
        self.atrybuty = dict(self.atrybuty_bazowe)
        self.atak = self.atak_bazowy
        self.zycie_max = self.zycie_bazowe
        self.zloto = 0.0
        self.pd = 0
        self.poziom = 1
        self.mana = self.mana_bazowa
        self.atak_akt = self.atak
        self.obrona_akt = self.obrona
        self.mikstury = 0
        self.zwoje = 0
        self.sloty_zajete = self.sloty_zajete_start
        self.kupione_trwale = set()
        self.reset_mapy()

    def reset_mapy(self) -> None:
        """Nowa mapa tej samej wyprawy.

        Zasady: „Między mapami: pełne życie, pełna mana, awans jeśli zebrałeś PD".
        Bonusy „na stałe" (+ATAK, +OBRONA), złoto i ekwipunek zostają — dlatego
        atak_akt, obrona_akt, zloto, mikstury i zwoje NIE są tu czyszczone.
        """
        self.zycie = self.zycie_max
        self.klucz = False
        self.mana_akt = self.mana
        self.leczenia = 2 if self.nazwa == "Kapłan" and self.system == "crawl" else 0
        self.ciosy_magiczne = 3 if self.nazwa == "Mag" and self.system == "crawl" else 0
        self.powtorki = 1 if self.nazwa == "Wojownik" else 0
        # Rozpęd Wojownika działa zawsze (wejście na ikonę kończy ruch, więc bijesz
        # prosto z korytarza). Cios w plecy Łotrzyka wymaga rzutu 4+ — gra jest bez
        # Mistrza Gry, więc warunek „potwór, który cię nie widział" nie miał arbitra.
        self.premia_pierwszej_rundy = 2 if (self.nazwa == "Wojownik" and self.system == "rpg") else 0
        self.premia_z_zaskoczenia = 3 if (self.nazwa == "Łotrzyk" and self.system == "rpg") else 0

    @property
    def limit_mikstur(self) -> int:
        """Mikstury i zwoje mieszczą się po 3 na wolny slot (zasada z arkusza)."""
        return max(0, (self.sloty - self.sloty_zajete) * 3)

    def doloz_mikstury(self, ile: int = 1) -> None:
        """Dokłada mikstury, ale tylko tyle, ile mieści się w plecaku.

        Bez tego limitu bohater dochodził do mapy 6 z 28 miksturami i żaden boss
        nie stanowił dla niego zagrożenia — wyprawa wychodziła na 98 % przejść.
        """
        self.mikstury = min(self.limit_mikstur, self.mikstury + ile)

    def awansuj(self, poziomy: list[dict], awans: dict) -> None:
        """Awans przy ognisku między mapami — tyle poziomów, ile pozwala PD.

        Poziomy oznaczone `atrybut` podnoszą atrybut ataku, więc co drugi awans
        daje +1 ATAK. Arkusz klas obiecywał ten przyrost od początku, ale dane go
        nie niosły i symulator prowadził przez całą wyprawę bohatera z ATAK-iem
        z pierwszego poziomu.
        """
        while True:
            nastepny = next((p for p in poziomy if p["poziom"] == self.poziom + 1), None)
            if nastepny is None or self.pd < nastepny["pd"]:
                break
            self.poziom += 1
            self.zycie_max += awans.get("zycie", 0)
            self.mana += awans.get("mana", 0)
            if nastepny.get("atrybut") and self.atak_atrybut:
                self.atrybuty[self.atak_atrybut] += 1
                nowy = self.bron_bonus + self.atrybuty[self.atak_atrybut] // 2
                self.atak_akt += nowy - self.atak
                self.atak = nowy


# Zasady mówią „na start znasz 3 czary", a arkusz podpowiada „rzuć k6 trzy razy".
# Bierzemy więc trzy pierwsze pozycje z tabeli każdej klasy i modelujemy je naprawdę.
# Wcześniej mana była generycznym „wylecz 3 albo zadaj 3", przez co Mag dostawał
# leczenie, którego nie ma, a Kapłan obrażenia, których nie ma — i obie klasy wychodziły
# w raporcie słabiej, niż grają w rzeczywistości.
CZARY_STARTOWE = {
    "Mag":    ("ognista_strzala", "tarcza_arkanow", "sen"),
    "Kapłan": ("uzdrowienie", "blogoslawienstwo", "odpedzenie_zla"),
}


def _domknij(b: Bohater) -> Bohater:
    """Zapamiętuje wartości startowe, żeby reset() umiał do nich wrócić."""
    b.zycie_bazowe = b.zycie_max
    b.mana_bazowa = b.mana
    b.atak_bazowy = b.atak
    b.atrybuty_bazowe = dict(b.atrybuty)
    b.sloty_zajete = b.sloty_zajete_start
    return b


def bohaterowie(system: str, klasy: dict) -> list[Bohater]:
    if system == "crawl":
        return [
            _domknij(Bohater(k["nazwa"], k["zycie"], k["atak"], k["obrona"], system,
                             sloty=k["sloty"], sloty_zajete_start=k["sloty_na_start"]))
            for k in klasy["crawl"]
        ]
    if system == "rpg":
        out = []
        for k in klasy["rpg"]:
            # Zasady każą rozdać 2 punkty startowe, więc bohater bez nich nie istnieje.
            # Liczenie balansu na gołych atrybutach zaniżało ATAK Maga (1 zamiast 2)
            # i Kapłana (1 zamiast 2), czyli akurat tych klas, które w raporcie
            # wychodziły najsłabiej.
            atr = dict(k["atrybuty"])
            for nazwa, ile in k.get("rozdanie_startowe", {}).items():
                atr[nazwa] += ile
            atak = k["bron_bonus"] + atr[k["atak_atrybut"]] // 2
            out.append(_domknij(Bohater(
                k["nazwa"], k["zycie_baza"], atak, k["obrona"], system,
                atrybuty=atr,
                mana=atr["umysl"] if k["nazwa"] in ("Mag", "Kapłan") else 0,
                czary=CZARY_STARTOWE.get(k["nazwa"], ()),
                awans=k.get("awans_na_poziom", {}),
                atak_atrybut=k["atak_atrybut"], bron_bonus=k["bron_bonus"],
                sloty=k["sloty"], sloty_zajete_start=k["sloty_na_start"])))
        return out
    # dzieci: jeden uproszczony profil na klasę
    return [_domknij(Bohater(k["nazwa"], k["serca"], 0, 0, system)) for k in klasy["dzieci"]]


# ---------------------------------------------------------------- walka


def wybierz_potwora(rng: random.Random, potwory: dict, poziom: int) -> dict:
    suma = rng.randint(1, 6) + rng.randint(1, 6)
    tabela = potwory[f"poziom{poziom}"]
    return next(p for p in tabela if p["suma"] == suma)


def walka(rng: random.Random, b: Bohater, zycie_p: int, atak_p: int, moze_uciec: bool = True,
          boss: bool = False, dwie_fazy: bool = False, zadane_wczesniej: int = 0,
          zycie_pelne: int | None = None) -> tuple[bool, int, int]:
    """Zwraca (czy wygrana, ile rund, ile życia łącznie zabrano przeciwnikowi).

    `zadane_wczesniej` i `zycie_pelne` służą bossom, którzy nie leczą się między
    twoimi podejściami: `zycie_p` to życie, jakie im zostało, a próg drugiej fazy
    liczy się od pełnej puli.

    Modeluje zasoby, które realny gracz ma do dyspozycji: OBRONĘ, zwoje, ładunki
    zdolności klasowych, mikstury wypijane w ostatniej chwili i — dla Maga oraz
    Kapłana — konkretne czary z ich listy startowej, każdy za punkt many/wiary.
    """
    tarcze = b.obrona_akt
    powtorki = b.powtorki
    blogoslawienstwo = 0     # +2 do rzutów do końca tej walki (Kapłan)
    rundy = 0
    # Boss finałowy ma dwie fazy opisane w danych: po zejściu do połowy życia wpada
    # w szał (+2 ATAK), ale od tej chwili trafiasz go już przy remisie. Symulator
    # tego nie znał, więc finał wychodził łatwiejszy od przedostatniej mapy.
    pierwsza_runda = b.premia_pierwszej_rundy
    if b.premia_z_zaskoczenia and rng.randint(1, 6) >= 4:
        pierwsza_runda += b.premia_z_zaskoczenia
    zycie_startowe = zycie_pelne if zycie_pelne is not None else zycie_p
    zadane = zadane_wczesniej
    faza_ii = dwie_fazy and zadane * 2 >= zycie_startowe

    # --- czary rzucane na wejściu, przed pierwszą rundą ---
    if b.mana_akt > 0 and zycie_p >= 3:
        if "blogoslawienstwo" in b.czary:
            b.mana_akt -= 1
            blogoslawienstwo = 2
        elif "tarcza_arkanow" in b.czary:
            b.mana_akt -= 1
            tarcze += 1
    # Odpędzenie Zła: bossowi zabiera 2 życia (nieumarłych nie modelujemy z osobna)
    if boss and "odpedzenie_zla" in b.czary and b.mana_akt > 0:
        b.mana_akt -= 1
        zycie_p -= 2
        zadane += 2

    while zycie_p > 0 and b.zycie > 0 and rundy < 60:
        rundy += 1

        # ucieczka, gdy zostało jedno życie i przeciwnik wciąż silny
        if moze_uciec and b.zycie <= 1 and zycie_p >= 2 and not (b.mikstury or b.leczenia):
            if rng.randint(1, 6) >= 4:
                return False, rundy, zadane
            b.zycie -= 1
            continue

        # ratunek w ostatniej chwili
        if b.zycie <= 2:
            if b.mikstury > 0:
                b.mikstury -= 1
                b.zycie = min(b.zycie_max, b.zycie + leczenie_mikstura(b))
                continue
            if b.leczenia > 0:
                b.leczenia -= 1
                b.zycie = min(b.zycie_max, b.zycie + 3)
                continue
            # leczyć czarem umie tylko Kapłan — Mag nie ma na liście nic takiego
            if b.mana_akt > 0 and "uzdrowienie" in b.czary:
                b.mana_akt -= 1
                b.zycie = min(b.zycie_max, b.zycie + 3)
                continue

        # zasoby ofensywne — gracz wykłada je na trudniejszych przeciwników
        if zycie_p >= 3:
            # Każde źródło obrażeń dopisuje się do `zadane`: to ono niesie rany bossa
            # między twoimi podejściami. Gdy liczyły się tylko trafienia w zwarciu,
            # boss „odzyskiwał" wszystko, co dostał czarem albo zwojem.
            if b.zwoje > 0:
                b.zwoje -= 1
                zycie_p -= 3
                zadane += 3
                continue
            if b.ciosy_magiczne > 0:
                b.ciosy_magiczne -= 1
                zycie_p -= 2
                zadane += 2
                continue
            # bić czarem umie tylko Mag (Ognista Strzała, 3 życia bez rzutu)
            if b.mana_akt > 0 and "ognista_strzala" in b.czary:
                b.mana_akt -= 1
                zycie_p -= 3
                zadane += 3
                continue

        if dwie_fazy and not faza_ii and zadane * 2 >= zycie_startowe:
            faza_ii = True      # szał: +2 ATAK bossa, ale remis liczy się dla ciebie

        premia = (pierwsza_runda if rundy == 1 else 0) + blogoslawienstwo
        mj = rng.randint(1, 6) + b.atak_akt + premia
        mp = rng.randint(1, 6) + atak_p + (2 if faza_ii else 0)
        if mj > mp or (faza_ii and mj == mp):
            obrazenia = 2 if mj - mp >= 4 else 1
            zycie_p -= obrazenia
            zadane += obrazenia
        elif mp > mj:
            if tarcze > 0:
                tarcze -= 1
            elif powtorki > 0:
                powtorki -= 1
            else:
                b.zycie -= 2 if mp - mj >= 4 else 1
    return zycie_p <= 0 and b.zycie > 0, rundy, zadane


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
    w = Wynik()

    rozpatrzone: set[tuple[int, int]] = {loch.start}
    ogniska_uzyte: set[tuple[int, int]] = set()
    rany_bossa = 0          # rany bossa zostają między twoimi próbami
    smierci_przy_ostatnim_podejsciu = -1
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
            # Sen: potwór poziomu 1-2 zasypia i mijasz go bez walki. Nie ma z tego
            # ani łupu, ani PD, więc bot sięga po czar tylko wtedy, gdy jest poobijany.
            elif ("sen" in b.czary and poziom <= 2 and b.mana_akt > 0
                  and b.zycie <= b.zycie_max * PROG_LECZENIA):
                b.mana_akt -= 1
                wygral = True
            else:
                p = wybierz_potwora(rng, dane["potwory"], poziom)
                wygral, rundy, _ = walka(rng, b, p["zycie"], p["atak"])
                w.walki += 1
                w.rundy_walk += rundy
                if wygral:
                    b.zloto += LUP_SREDNI["zloto"]
                    b.pd += p["pd"]
            if not wygral and b.zycie > 0:
                rozpatrzone.discard(poz)  # uciekł — potwór wciąż tam jest

        elif tresc == "boss":
            # Przed bossem gracz się przygotowuje: wypija, co ma, bo z walki nie ma
            # odwrotu. Bez tego bot wracał po śmierci z połową życia (czyli tuż nad
            # progiem leczenia), szedł prosto na bossa i ginął w kółko — na mapie 6
            # Pełnej Wyprawy wychodziło z tego 27 powrotów do ogniska na partię.
            while b.zycie < b.zycie_max and b.mikstury > 0:
                b.mikstury -= 1
                b.zycie = min(b.zycie_max, b.zycie + leczenie_mikstura(b))
            w.zycie_przed_bossem = b.zycie
            if dziecko:
                wygral = walka_dzieci(rng, b, 3)
            else:
                staty = bossy["systemy"][system]
                zyc = staty["finalowy"]["zycie"] if loch.finalowy else staty["zwykly"]["zycie"][loch.trudnosc - 1]
                atk = staty["finalowy"]["atak"] if loch.finalowy else staty["zwykly"]["atak"][loch.trudnosc - 1]
                # Rany zadane w poprzednim podejściu zostają, ale boss zdąży się trochę
                # podleczyć. Z pełną regeneracją każda kolejna próba była gorsza od
                # poprzedniej (ty wracasz z połową życia, boss z pełnym) i finał
                # wymagał 20-30 powrotów; bez żadnej — dało się go zamęczyć bez ryzyka.
                if w.smierci > smierci_przy_ostatnim_podejsciu > -1:
                    rany_bossa = max(0, rany_bossa - REGENERACJA_BOSSA)
                smierci_przy_ostatnim_podejsciu = w.smierci
                wygral, rundy, rany_bossa = walka(
                    rng, b, zyc - rany_bossa, atk, moze_uciec=False, boss=True,
                    dwie_fazy=loch.finalowy, zadane_wczesniej=rany_bossa, zycie_pelne=zyc)
                w.rundy_walk += rundy
            w.walki += 1
            if wygral:
                w.wygrana = True
                break
            rozpatrzone.discard(poz)

        elif tresc == "skarb" and dziecko:
            # W Wyprawach Malucha skrzynia to po prostu „zamaluj dwa klejnoty" —
            # nie ma tam ani ATAK-u, ani OBRONY, ani wytrycha zastępującego klucz.
            b.zloto += 2

        elif tresc == "skarb":
            # skrzynia to nie tylko złoto — z tabeli wychodzą stałe bonusy do ATAKU
            # i OBRONY, które realnie decydują o tym, czy loch da się skończyć
            suma = rng.randint(1, 6) + rng.randint(1, 6)
            if suma == 2:
                b.atak_akt += 2
                b.sloty_zajete += 1     # Miecz Runiczny zajmuje slot
            elif suma == 3:
                b.zwoje += 1
            elif suma == 4:
                b.obrona_akt += 1
                b.sloty_zajete += 1     # Kolczuga Krasnoludów zajmuje slot
            elif suma == 5:
                b.zloto += 8
            elif suma == 6:
                b.doloz_mikstury(2)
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
            b.doloz_mikstury()
        elif tresc == "kupiec":
            # Kupiec ma stały cennik i sprzedaje wszystko, na co gracza stać; rzut k6
            # wskazuje towar dnia — tę jedną pozycję za pół ceny. Modelujemy zakupy tak,
            # jak zrobiłby je gracz: najpierw trwałe ulepszenia, potem mikstury.
            towar_dnia = rng.randint(1, 6)
            cennik = dane["skarby"]["kupiec"]

            def cena(nr: int) -> int:
                pelna = int(cennik[nr - 1]["cena"].split()[0])
                return -(-pelna // 2) if nr == towar_dnia else pelna

            # 6: Mistrzowski oręż (+1 ATAK na stałe), 5: Puklerz (+1 OBRONA na stałe).
            # Kupiec ma po jednym na wyprawę — inaczej bogaty bohater kupuje je u każdego.
            for nr, pole in ((6, "atak_akt"), (5, "obrona_akt")):
                if nr in b.kupione_trwale:
                    continue
                if b.zloto >= cena(nr) and b.sloty_zajete < b.sloty:
                    b.kupione_trwale.add(nr)
                    b.zloto -= cena(nr)
                    setattr(b, pole, getattr(b, pole) + 1)
                    b.sloty_zajete += 1
            # 2: Mikstura Leczenia — kupiec ma w zapasie 2 sztuki na wizytę
            for _ in range(2):
                if not (b.zloto >= cena(2) and b.mikstury < b.limit_mikstur):
                    break
                b.zloto -= cena(2)
                b.doloz_mikstury()
        elif tresc == "ognisko":
            ogniska_uzyte.add(poz)
            ostatnie_ognisko = poz
            b.zycie = min(b.zycie_max, b.zycie + (2 if dziecko else rng.choice([1, 2, 2, 3, 2, b.zycie_max])))
            b.mana_akt = b.mana
            # Mana wraca przy ognisku (tak mówią zasady RPG), ale zdolność Kapłana
            # ze Szybkiego Lochu jest „dwa razy NA LOCH" — ognisko jej nie odnawia.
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
            b.zycie = min(b.zycie_max, b.zycie + leczenie_mikstura(b))

        # ---- śmierć ----
        # Ognisko działa jak punkt kontrolny: dopóki do jakiegoś nie dotrzesz, śmierć
        # kończy wyprawę (tak kończy się ok. 1/5 partii). Później można próbować dalej.
        # Testowaliśmy twardy limit powrotów — spycha Szybki Loch do ~30 % zwycięstw,
        # więc został opisany na arkuszu jako wariant dla chętnych, a nie zasada domyślna.
        if b.zycie <= 0:
            w.smierci += 1
            if dziecko:
                # Arkusz Wypraw Malucha obiecuje wprost: „w tej grze nie da się przegrać
                # na zawsze". Bez ogniska dziecko wraca po prostu na start z 2 sercami —
                # nie ma tu przegranej kończącej partię, więc symulator też jej nie ma.
                b.zycie = 2
                poz = ostatnie_ognisko or loch.start
            elif ostatnie_ognisko is None:
                w.porazka_calkowita = True
                break
            else:
                b.zycie = max(1, b.zycie_max // 2)
                b.zloto //= 2
                poz = ostatnie_ognisko

    w.zloto = b.zloto
    w.pd = b.pd
    return w


# ---------------------------------------------------------------- raport


def symuluj(system: str, powtorzen: int, dane: dict, seed: int = 12345):
    """Rozgrywa całe wyprawy, nie pojedyncze mapy.

    Wcześniej każda mapa dostawała świeżą postać na 1. poziomie, więc raport mierzył
    „jak trudna jest mapa 6 dla nowicjusza" — a zasady mówią wprost, że postać
    przechodzi całą wyprawę i rośnie w siłę razem z lochem. Przy świeżej postaci
    mapa 6 Szybkiego Lochu wychodziła na 29 % przejść, bo bohater stawał przed
    finałowym bossem bez ani jednego bonusu zebranego po drodze.
    """
    lochy = dungeon.zbuduj_zestaw(system, dane["kampanie"])
    postacie = bohaterowie(system, dane["klasy"])
    poziomy = dane["klasy"].get("poziomy_rpg", [])
    rng = random.Random(seed)

    # mapy pogrupowane w wyprawy, w kolejności rozgrywania
    wyprawy: dict[str, list] = {}
    for loch in lochy:
        wyprawy.setdefault(loch.wyprawa, []).append(loch)

    na_mape: dict[int, list[Wynik]] = {loch.numer: [] for loch in lochy}
    na_klase: dict[str, list[Wynik]] = {b.nazwa: [] for b in postacie}

    for mapy in wyprawy.values():
        for b in postacie:
            for _ in range(powtorzen):
                b.reset()
                for loch in mapy:
                    b.reset_mapy()
                    if system == "rpg":
                        b.awansuj(poziomy, b.awans)
                    wyn = zagraj(rng, loch, b, dane)
                    na_mape[loch.numer].append(wyn)
                    na_klase[b.nazwa].append(wyn)
                    # bohater poległ ostatecznie — dalszą część wyprawy bierze nowy,
                    # tak jak każe arkusz zasad („nowy bohater zaczyna o poziom niżej")
                    if wyn.porazka_calkowita:
                        b.reset()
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
