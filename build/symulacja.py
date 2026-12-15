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
REGENERACJA_BOSSA = 3    # ile życia boss odzyskuje, zanim wrócisz do niego po śmierci
PROG_LECZENIA = 0.45     # poniżej tylu % życia bot szuka ogniska

LUP_SREDNI = {"gold": 3.5, "treasure": 6.0, "gem": 9.8, "merchant": 0.0}


def leczenie_mikstura(b) -> int:
    """Ile leczy jedna mikstura. U dzieci arkusz mówi „+1 serce", nie 2."""
    return 1 if b.system == "kids" else 2


def wczytaj(name: str) -> dict:
    return json.loads((DANE / f"{name}.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- bohater


@dataclass
class Bohater:
    name: str
    zycie_max: int
    attack: int
    defense: int
    system: str
    attributes: dict = field(default_factory=lambda: {"strength": 0, "dexterity": 0, "mind": 0})
    mana: int = 0
    spells: tuple[str, ...] = ()   # znane czary (Mag/Kapłan) — patrz CZARY_STARTOWE
    advancement: dict = field(default_factory=dict)   # co daje jeden poziom
    # wartości startowe, do których wraca się przy tworzeniu nowej postaci
    zycie_bazowe: int = 0
    mana_bazowa: int = 0
    atak_bazowy: int = 0
    atrybuty_bazowe: dict = field(default_factory=dict)
    sloty_zajete_start: int = 0
    level: int = 1
    slots: int = 99          # pojemność plecaka z arkusza zasad
    sloty_zajete: int = 0    # broń, zbroja i zdobyte przedmioty stałe
    attack_attribute: str = ""   # który atrybut wchodzi do ATAK-u (rośnie przy awansie)
    weapon_bonus: int = 0

    life: int = 0
    gold: float = 0.0
    xp: int = 0
    key: bool = False
    mikstury: int = 0
    mana_akt: int = 0

    # bonusy zdobyte w lochu i ładunki zdolności klasowych
    atak_akt: int = 0
    obrona_akt: int = 0
    zwoje: int = 0            # jednorazowe 3 obrażenia bez rzutu
    leczenia: int = 0         # jednorazowe uzdrowienia (Kapłan)
    ciosy_magiczne: int = 0   # jednorazowe 2 obrażenia (Mag)
    powtorki: int = 0         # anulowanie przegranej rundy (Wojownik)
    first_round_bonus: int = 0
    premia_z_zaskoczenia: int = 0   # Cios w plecy — tylko po udanym rzucie 4+
    undead_bonus: int = 0       # pochodnia: +1 do rzutów przeciw nieumarłym i trollom
    atak_tej_mapy: int = 0          # „+1 ATAK do końca lochu" — wygasa razem z mapą
    kupione_trwale: set = field(default_factory=set)   # trwałe ulepszenia: raz na wyprawę

    def reset(self) -> None:
        """Nowa postać — początek wyprawy albo bohater po ostatecznej śmierci."""
        self.attributes = dict(self.atrybuty_bazowe)
        self.attack = self.atak_bazowy
        self.zycie_max = self.zycie_bazowe
        self.gold = 0.0
        self.xp = 0
        self.level = 1
        self.mana = self.mana_bazowa
        self.atak_akt = self.attack
        self.obrona_akt = self.defense
        self.mikstury = 0
        self.zwoje = 0
        self.undead_bonus = 0
        self.sloty_zajete = self.sloty_zajete_start
        self.kupione_trwale = set()
        self.reset_mapy()

    def reset_mapy(self) -> None:
        """Nowa mapa tej samej wyprawy.

        Zasady: „Między mapami: pełne życie, pełna mana, awans jeśli zebrałeś PD".
        Bonusy „na stałe" (+ATAK, +OBRONA), złoto i ekwipunek zostają — dlatego
        atak_akt, obrona_akt, zloto, mikstury i zwoje NIE są tu czyszczone.
        """
        self.life = self.zycie_max
        self.key = False
        self.atak_tej_mapy = 0
        self.undead_bonus = 0    # pochodnia świeci przez jeden loch
        self.mana_akt = self.mana
        self.leczenia = 2 if self.name == "Kapłan" and self.system == "crawl" else 0
        self.ciosy_magiczne = 3 if self.name == "Mag" and self.system == "crawl" else 0
        self.powtorki = 1 if self.name == "Wojownik" else 0
        # Rozpęd Wojownika działa zawsze (wejście na ikonę kończy ruch, więc bijesz
        # prosto z korytarza). Cios w plecy Łotrzyka wymaga rzutu 4+ — gra jest bez
        # Mistrza Gry, więc warunek „potwór, który cię nie widział" nie miał arbitra.
        self.first_round_bonus = 2 if (self.name == "Wojownik" and self.system == "rpg") else 0
        self.premia_z_zaskoczenia = 3 if (self.name == "Łotrzyk" and self.system == "rpg") else 0

    @property
    def przeciazony(self) -> bool:
        """Ponad pojemność plecaka. Arkusz RPG: −1 do wszystkich rzutów."""
        return self.sloty_zajete > self.slots

    def wez_przedmiot(self) -> bool:
        """Bierze przedmiot zajmujący slot. W Szybkim Lochu plecak jest twardym limitem.

        Zasady mówią „3 SLOTY — tyle przedmiotów uniesiesz", a w Pełnej Wyprawie
        „przeciążenie ponad 8 daje −1 do wszystkich rzutów". Bez tego bohater nosił
        po siedem przedmiotów w trzyslotowym plecaku i nic go to nie kosztowało.
        """
        if self.system != "rpg" and self.sloty_zajete >= self.slots:
            return False
        self.sloty_zajete += 1
        # Nowy przedmiot zabiera slot, więc miejsca na mikstury ubywa — nadmiar
        # zostaje w komnacie. Bez tego bohater niósł 6 mikstur przy limicie 3.
        self.mikstury = min(self.mikstury, self.limit_mikstur)
        return True

    @property
    def limit_mikstur(self) -> int:
        """Mikstury i zwoje mieszczą się po 3 na wolny slot (zasada z arkusza)."""
        return max(0, (self.slots - self.sloty_zajete) * 3)

    def doloz_mikstury(self, count: int = 1) -> None:
        """Dokłada mikstury, ale tylko tyle, ile mieści się w plecaku.

        Bez tego limitu bohater dochodził do mapy 6 z 28 miksturami i żaden boss
        nie stanowił dla niego zagrożenia — wyprawa wychodziła na 98 % przejść.
        """
        self.mikstury = min(self.limit_mikstur, self.mikstury + count)

    def awansuj(self, poziomy: list[dict], advancement: dict) -> None:
        """Awans przy ognisku między mapami — tyle poziomów, ile pozwala PD.

        Poziomy oznaczone `atrybut` podnoszą atrybut ataku, więc co drugi awans
        daje +1 ATAK. Arkusz klas obiecywał ten przyrost od początku, ale dane go
        nie niosły i symulator prowadził przez całą wyprawę bohatera z ATAK-iem
        z pierwszego poziomu.
        """
        while True:
            nastepny = next((p for p in poziomy if p["level"] == self.level + 1), None)
            if nastepny is None or self.xp < nastepny["xp"]:
                break
            self.level += 1
            self.zycie_max += advancement.get("life", 0)
            self.mana += advancement.get("mana", 0)
            if nastepny.get("attribute") and self.attack_attribute:
                self.attributes[self.attack_attribute] += 1
                nowy = self.weapon_bonus + self.attributes[self.attack_attribute] // 2
                self.atak_akt += nowy - self.attack
                self.attack = nowy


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
    b.atak_bazowy = b.attack
    b.atrybuty_bazowe = dict(b.attributes)
    b.sloty_zajete = b.sloty_zajete_start
    return b


def bohaterowie(system: str, classes: dict) -> list[Bohater]:
    if system == "crawl":
        return [
            _domknij(Bohater(k["name"], k["life"], k["attack"], k["defense"], system,
                             slots=k["slots"], sloty_zajete_start=k["starting_slots"]))
            for k in classes["crawl"]
        ]
    if system == "rpg":
        out = []
        for k in classes["rpg"]:
            # Zasady każą rozdać 2 punkty startowe, więc bohater bez nich nie istnieje.
            # Liczenie balansu na gołych atrybutach zaniżało ATAK Maga (1 zamiast 2)
            # i Kapłana (1 zamiast 2), czyli akurat tych klas, które w raporcie
            # wychodziły najsłabiej.
            atr = dict(k["attributes"])
            for name, count in k.get("starting_allocation", {}).items():
                atr[name] += count
            attack = k["weapon_bonus"] + atr[k["attack_attribute"]] // 2
            out.append(_domknij(Bohater(
                k["name"], k["base_life"], attack, k["defense"], system,
                attributes=atr,
                mana=atr["mind"] if k["name"] in ("Mag", "Kapłan") else 0,
                spells=CZARY_STARTOWE.get(k["name"], ()),
                advancement=k.get("per_level", {}),
                attack_attribute=k["attack_attribute"], weapon_bonus=k["weapon_bonus"],
                slots=k["slots"], sloty_zajete_start=k["starting_slots"])))
        return out
    # dzieci: jeden uproszczony profil na klasę
    return [_domknij(Bohater(k["name"], k["hearts"], 0, 0, system)) for k in classes["kids"]]


# ---------------------------------------------------------------- walka


def zastosuj(rng: random.Random, b: Bohater, ef: dict, dane: dict, stan: dict) -> None:
    """Wykonuje efekt opisany w danych. Jedno miejsce dla wszystkich tabel.

    Dzięki temu żadna pozycja tabeli nie przechodzi przez symulację niezauważona:
    test pilnuje, że każdy wpis ma `efekt_sim`, a tu jest jego jedyna interpretacja.
    """
    if not ef:
        return
    if "test" in ef:
        atr = b.attributes.get(ef["test"], 0) if b.system == "rpg" else 0
        udany = (rng.randint(1, 6) + atr >= ef["threshold"]) if b.system == "rpg" else rng.randint(1, 6) >= 4
        zastosuj(rng, b, ef.get("success" if udany else "failure", {}), dane, stan)
        return
    if "life_cost" in ef:
        b.life -= ef["life_cost"]
        zastosuj(rng, b, ef.get("success", {}), dane, stan)
        return
    if "item_cost" in ef:
        if b.mikstury > 0:
            b.mikstury -= 1
            zastosuj(rng, b, ef.get("success", {}), dane, stan)
        return
    if "gold_cost" in ef:
        if b.gold >= ef["gold_cost"]:
            b.gold -= ef["gold_cost"]
            b.life = min(b.zycie_max, b.life + ef.get("heals", 0))
        return
    if "gold_chance" in ef and rng.randint(1, 6) >= ef["gold_chance"]["threshold"]:
        b.gold += ef["gold_chance"]["gold"]
    if "life_chance" in ef:
        s = ef["life_chance"]
        if rng.randint(1, 6) % 2 == 0:
            b.life = min(b.zycie_max, b.life + s["gain"])
        else:
            b.life -= s["loss"]
    if "wager" in ef:
        if rng.randint(1, 6) > rng.randint(1, 6):
            b.gold += ef["wager"]["gold_on_win"]
        else:
            b.life -= ef["wager"]["life_on_loss"]
    if "fight" in ef:
        wygral, rundy, _ = fight(rng, b, ef["fight"]["life"], ef["fight"]["attack"], stan=stan)
        stan["walki"] = stan.get("walki", 0) + 1
        stan["rundy"] = stan.get("rundy", 0) + rundy
    if "fight_level" in ef:
        pot = wybierz_potwora(rng, dane["monsters"], ef["fight_level"])
        wygral, rundy, _ = fight(rng, b, pot["life"], pot["attack"],
                                 effect=pot.get("effect", {}), stan=stan)
        stan["walki"] = stan.get("walki", 0) + 1
        stan["rundy"] = stan.get("rundy", 0) + rundy
    if "trap" in ef:
        roll_sum = rng.randint(1, 6) + rng.randint(1, 6)
        pu = next(x for x in dane["events"]["traps"] if x["sum"] == roll_sum)
        zastosuj(rng, b, pu["sim_effect"], dane, stan)

    b.life -= ef.get("life_loss", 0)
    if ef.get("heals"):
        b.life = min(b.zycie_max, b.life + ef["heals"])
    if ef.get("heals_fully"):
        b.life = b.zycie_max
    b.gold += ef.get("gold", 0)
    if ef.get("gem"):
        b.gold += LUP_SREDNI["gem"] * ef["gem"]
    if ef.get("potion"):
        b.doloz_mikstury(ef["potion"])
    b.zwoje += ef.get("scroll", 0)
    # „na stałe" zostaje na całą wyprawę, „do końca lochu" wygasa razem z mapą —
    # trzymane w jednym polu premia z ołtarza działała przez sześć map zamiast jednej
    b.atak_akt += ef.get("atak_na_stale", 0)
    b.atak_tej_mapy += ef.get("attack_until_dungeon_end", 0)
    if ef.get("attack_one_fight"):
        stan["attack_one_fight"] = stan.get("attack_one_fight", 0) + ef["attack_one_fight"]
    if ef.get("damage_without_roll"):
        b.zwoje += 1        # jednorazowe obrażenia bez rzutu = to samo co zwój
    if ef.get("attack_next_fight"):
        stan["attack_next_fight"] = ef["attack_next_fight"]
    if ef.get("roll_bonus"):
        stan["roll_bonus"] = stan.get("roll_bonus", 0) + ef["roll_bonus"]
    if ef.get("bonus_until_campfire"):
        stan["bonus_until_campfire"] = stan.get("bonus_until_campfire", 0) + ef["bonus_until_campfire"]
    for penalty in ("penalty_next_fight", "penalty_until_campfire", "penalty_next_room",
                 "penalty_first_campfire"):
        if ef.get(penalty):
            stan[penalty] = stan.get(penalty, 0) + ef[penalty]
    if ef.get("item_loss") and b.mikstury > 0:
        b.mikstury -= 1
    if ef.get("lost_turns"):
        stan["lost_turns"] = stan.get("lost_turns", 0) + ef["lost_turns"]
    if ef.get("return_to_entrance"):
        stan["return_to_entrance"] = True
    if ef.get("teleport"):
        stan["teleport"] = True
    if ef.get("reroll"):
        b.powtorki += ef["reroll"]
    if ef.get("undead_bonus"):
        b.undead_bonus += ef["undead_bonus"]


def wybierz_potwora(rng: random.Random, monsters: dict, level: int) -> dict:
    roll_sum = rng.randint(1, 6) + rng.randint(1, 6)
    tabela = monsters[f"level{level}"]
    return next(p for p in tabela if p["sum"] == roll_sum)


def fight(rng: random.Random, b: Bohater, zycie_p: int, atak_p: int, moze_uciec: bool = True,
          boss: bool = False, dwie_fazy: bool = False, zadane_wczesniej: int = 0,
          zycie_pelne: int | None = None, effect: dict | None = None,
          stan: dict | None = None) -> tuple[bool, int, int]:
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
    ef = effect or {}
    st = stan if stan is not None else {}
    # modyfikatory zebrane z pułapek, zagadek i zdarzeń — tu wreszcie działają
    modyfikator = (st.get("bonus_until_campfire", 0) + st.get("roll_bonus", 0)
                   - st.pop("penalty_next_fight", 0) - st.get("penalty_until_campfire", 0)
                   - st.pop("penalty_next_room", 0))
    bonus_atak = st.pop("attack_next_fight", 0) + st.get("attack_one_fight", 0)
    if b.przeciazony:
        modyfikator -= 1        # arkusz RPG: ponad 8 przedmiotów = −1 do wszystkich rzutów
    # pochodnia działa przeciw nieumarłym i trollom; Kapłan odpędza samych nieumarłych
    if ef.get("undead") or ef.get("troll"):
        modyfikator += b.undead_bonus
    if ef.get("undead") and b.name == "Kapłan" and b.system == "rpg":
        modyfikator += 2
    if st.get("attack_one_fight"):
        st["attack_one_fight"] = 0      # zardzewiały oręż psuje się po pierwszej walce
    # --- zdolności przeciwnika, wprost z pola `efekt` w potwory.json ---
    if ef.get("no_escape"):
        moze_uciec = False
    tarcza_potwora = ef.get("shield", 0)          # tyle pierwszych trafień nie zabiera życia
    anulowania = ef.get("cancels_hits", 0)     # ile razy anuluje twoje trafienie
    constant_penalty = ef.get("constant_penalty", 0)          # −X do twoich rzutów przez całą walkę
    kara_co_druga = ef.get("penalty_every_other_round", 0)
    zabiera_rund = ef.get("takes_round", 0)     # ile razy może zabrać ci rundę
    leczenia_raz = ef.get("heals_once_at_life")
    leczenie_uzyte = False
    # --- zdolności bossów (potwory.json → bossy.zdolnosci_efekt) ---
    furia = ef.get("fury_at_half", 0)
    furia_uzyta = False
    second_skin = ef.get("second_skin")
    skora_zdjeta = False
    krzyk_uzyty = False       # „raz na walkę" — tekst ogranicza, więc efekt też musi
    st.setdefault("uzycia", {})   # ile razy odpaliła która zdolność (do testów)
    jedynki_z_rzedu = 0
    atak_potwora = atak_p
    pominietych = 0
    pierwsza_runda = b.first_round_bonus
    if b.premia_z_zaskoczenia and rng.randint(1, 6) >= 4:
        pierwsza_runda += b.premia_z_zaskoczenia
    zycie_startowe = zycie_pelne if zycie_pelne is not None else zycie_p
    zadane = zadane_wczesniej
    faza_ii = dwie_fazy and zadane * 2 >= zycie_startowe

    # Harpia: przed walką rzut — przy 1 opuszczasz pierwszą rundę
    if ef.get("lose_round_at") and rng.randint(1, 6) <= ef["lose_round_at"]:
        pominietych += 1
    # Nekromanta: przyzwany szkielet dokłada życia przeciwnikowi i karę do twoich rzutów
    if "summons" in ef:
        zycie_p += ef["summons"]["life"]
        constant_penalty += ef["summons"]["penalty"]
        st["uzycia"]["summons"] = st["uzycia"].get("summons", 0) + 1

    # --- czary rzucane na wejściu, przed pierwszą rundą ---
    if b.mana_akt > 0 and zycie_p >= 3:
        if "blogoslawienstwo" in b.spells:
            b.mana_akt -= 1
            blogoslawienstwo = 2
        elif "tarcza_arkanow" in b.spells:
            b.mana_akt -= 1
            tarcze += 1
    # Odpędzenie Zła: bossowi zabiera 2 życia (nieumarłych nie modelujemy z osobna)
    if boss and "odpedzenie_zla" in b.spells and b.mana_akt > 0:
        b.mana_akt -= 1
        zycie_p -= 2
        zadane += 2

    while zycie_p > 0 and b.life > 0 and rundy < 60:
        rundy += 1

        # ucieczka, gdy zostało jedno życie i przeciwnik wciąż silny
        if moze_uciec and b.life <= 1 and zycie_p >= 2 and not (b.mikstury or b.leczenia):
            if rng.randint(1, 6) >= 4:
                return False, rundy, zadane
            b.life -= 1
            continue

        # ratunek w ostatniej chwili
        if b.life <= 2:
            if b.mikstury > 0:
                b.mikstury -= 1
                b.life = min(b.zycie_max, b.life + leczenie_mikstura(b))
                continue
            if b.leczenia > 0:
                b.leczenia -= 1
                b.life = min(b.zycie_max, b.life + 3)
                continue
            # leczyć czarem umie tylko Kapłan — Mag nie ma na liście nic takiego
            if b.mana_akt > 0 and "uzdrowienie" in b.spells:
                b.mana_akt -= 1
                b.life = min(b.zycie_max, b.life + 3)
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
            if b.mana_akt > 0 and "ognista_strzala" in b.spells:
                b.mana_akt -= 1
                zycie_p -= 3
                zadane += 3
                continue

        if dwie_fazy and not faza_ii and zadane * 2 >= zycie_startowe:
            faza_ii = True      # szał: +2 ATAK bossa, ale remis liczy się dla ciebie

        # Kamienny Golem pomija pierwszą rundę; Pająk Kosarz i Bazyliszek zabierają ci rundę
        if ef.get("skips_first_round") and rundy == 1:
            continue
        if pominietych > 0:
            pominietych -= 1
            continue

        penalty = constant_penalty + (kara_co_druga if kara_co_druga and rundy % 2 == 0 else 0)
        if ef.get("penalty_first_three_rounds") and rundy <= 3:
            penalty += ef["penalty_first_three_rounds"]          # Gasi pochodnie
        bonus = (pierwsza_runda if rundy == 1 else 0) + blogoslawienstwo - penalty + modyfikator
        mj = rng.randint(1, 6) + b.atak_akt + b.atak_tej_mapy + bonus_atak + bonus
        kostka_p = rng.randint(1, 6)
        # Hydra: dopóki ma więcej niż połowę życia, rzuca dwiema i bierze wyższą
        if ef.get("higher_of_two_above_half") and zycie_p * 2 > zycie_startowe:
            kostka_p = max(kostka_p, rng.randint(1, 6))
        premia_p = ef.get("first_round_bonus", 0) if rundy == 1 else 0
        if ef.get("bonus_first_two_rounds") and rundy <= 2:
            premia_p += ef["bonus_first_two_rounds"]    # Nie do ruszenia
        # Furia i Druga skóra włączają się po zejściu do połowy życia
        if (furia or second_skin) and zycie_p * 2 <= zycie_startowe:
            if furia and not furia_uzyta:
                furia_uzyta = True
                atak_potwora += furia
            if second_skin and not skora_zdjeta:
                skora_zdjeta = True
                atak_potwora += second_skin["attack"]
        # Chimera: ognisty oddech przy wysokim rzucie
        if "breath_at" in ef and kostka_p >= ef["breath_at"]["threshold"]:
            premia_p += ef["breath_at"]["bonus"]
        mp = kostka_p + atak_potwora + premia_p + (2 if faza_ii else 0)

        # Ropuch / Trollik: leczą się, gdy wyrzucą 6
        if ef.get("heals_on_six") and kostka_p == 6 and zycie_p < zycie_startowe:
            zycie_p += ef["heals_on_six"]
            zadane = max(0, zadane - ef["heals_on_six"])

        # Druga skóra: po zrzuceniu pancerza trafiasz go już przy remisie
        wygrana_rundy = mj > mp or ((faza_ii or skora_zdjeta) and mj == mp)
        if wygrana_rundy:
            if anulowania > 0:
                anulowania -= 1          # Chochlik: raz na walkę anuluje trafienie
                st["uzycia"]["cancels_hits"] = st["uzycia"].get("cancels_hits", 0) + 1
            elif tarcza_potwora > 0:
                tarcza_potwora -= 1      # Upiór / Mroczny Rycerz / Zbrojny Szkielet
            else:
                damage = 2 if mj - mp >= 4 else 1
                if ef.get("reduced_critical"):
                    damage = 1        # Golem Gliniany
                zycie_p -= damage
                zadane += damage
                # Ork Berserk: pierwsza rana czyni go silniejszym
                if ef.get("attack_after_first_wound") and zadane == damage:
                    atak_potwora += ef["attack_after_first_wound"]
                # Troll: raz na walkę leczy się, gdy spadnie nisko
                if (leczenia_raz and not leczenie_uzyte
                        and 0 < zycie_p <= leczenia_raz["threshold"]):
                    leczenie_uzyte = True
                    st["uzycia"]["heals_once_at_life"] = (
                        st["uzycia"].get("heals_once_at_life", 0) + 1)
                    zycie_p += leczenia_raz["count"]
                    zadane = max(0, zadane - leczenia_raz["count"])
        elif mp > mj:
            if tarcze > 0:
                tarcze -= 1
            elif powtorki > 0:
                powtorki -= 1
            else:
                ciezki = ef.get("heavy_blow_from")     # Ogr: wygrana o 3+ zabiera 2 życia
                threshold = ciezki if ciezki else 4
                b.life -= 2 if mp - mj >= threshold else 1
            if ef.get("gold_on_loss"):
                b.gold = max(0, b.gold - ef["gold_on_loss"])
            if zabiera_rund > 0:
                zabiera_rund -= 1
                pominietych += 1          # Pająk Kosarz oplata cię — tracisz następną
                st["uzycia"]["takes_round"] = st["uzycia"].get("takes_round", 0) + 1
        else:
            if ef.get("tie_goes_to_monster"):            # Nietoperz atakuje pierwszy
                b.life -= 1
            if ef.get("tie_takes_item") and b.mikstury > 0:
                b.mikstury -= 1                        # Ślizgacz

        if ef.get("takes_round_on_six") and kostka_p == 6:
            pominietych += 1              # Bazyliszek: kamieniejesz
        if (ef.get("takes_round_from") and not krzyk_uzyty
                and kostka_p >= ef["takes_round_from"]):
            krzyk_uzyty = True            # Krzyk bossa — raz na walkę
            st["uzycia"]["takes_round_from"] = st["uzycia"].get("takes_round_from", 0) + 1
            pominietych += 1
        if ef.get("poisoned_blow_on_six") and kostka_p == 6:
            b.life -= ef["poisoned_blow_on_six"]
        if ef.get("reflects_on_six") and kostka_p == 6 and wygrana_rundy:
            b.life -= ef["reflects_on_six"]              # Odbija ciosy
        if ef.get("steals_on_six") and kostka_p == 6:
            b.gold = max(0, b.gold - ef["steals_on_six"])
        if ef.get("penalty_after_critical") and wygrana_rundy and mj - mp >= 4:
            constant_penalty += ef["penalty_after_critical"]             # Rozbija broń
        # Cofa się i leczy, gdy wyrzucisz dwie 1 z rzędu
        if ef.get("heals_after_two_ones"):
            jedynki_z_rzedu = jedynki_z_rzedu + 1 if mj - b.atak_akt - bonus == 1 else 0
            if jedynki_z_rzedu >= 2:
                jedynki_z_rzedu = 0
                zycie_p += ef["heals_after_two_ones"]
                zadane = max(0, zadane - ef["heals_after_two_ones"])

        # Goblin Zwiadowca: ucieka przy niskim życiu i zabiera złoto
        if ef.get("flees_at_life") and 0 < zycie_p <= ef["flees_at_life"]:
            b.gold = max(0, b.gold - ef.get("steals_gold", 0))
            return True, rundy, zadane
    return zycie_p <= 0 and b.life > 0, rundy, zadane


def walka_dzieci(rng: random.Random, b: Bohater, serca_p: int) -> bool:
    while serca_p > 0 and b.life > 0:
        if rng.randint(1, 6) >= 3:
            serca_p -= 1
        else:
            b.life -= 1
    return serca_p <= 0


# ---------------------------------------------------------------- plansza


def sasiedzi(loch, x, y):
    # sorted(), bo kolejność iteracji zbioru `wyjscia` zależy od PYTHONHASHSEED —
    # a od niej zależy, którą najkrótszą drogą bot pójdzie i ile partii wygra.
    # Bez tego progi w TestBalans zapalały się losowo, raz na kilka przebiegów.
    for kier in sorted(loch.k(x, y).exits):
        dx, dy = DELTA[kier]
        nx, ny = x + dx, y + dy
        if 0 <= nx < loch.width and 0 <= ny < loch.height:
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
    gold: float = 0.0
    xp: int = 0
    rundy_walk: int = 0
    walki: int = 0


def zagraj(rng: random.Random, loch, b: Bohater, dane: dict) -> Wynik:
    system = b.system
    dziecko = system == "kids"
    w = Wynik()

    rozpatrzone: set[tuple[int, int]] = {loch.start}
    ogniska_uzyte: set[tuple[int, int]] = set()
    stan: dict = {}         # doraźne modyfikatory z tabel (kary, premie, stracone tury)
    if not dziecko:
        # rzut na wejście do lochu — tabela była w danych, ale symulator jej nie stosował
        wej = [x for x in dane["events"]["dungeon_entrance"] if "d" in x]
        zastosuj(rng, b, wej[rng.randint(0, 5)]["sim_effect"], dane, stan)
    rany_bossa = 0          # rany bossa zostają między twoimi próbami
    smierci_przy_ostatnim_podejsciu = -1
    ostatnie_ognisko: tuple[int, int] | None = None
    poz = loch.start
    bosses = dane["monsters"]["bosses"]

    while w.tury < MAKS_TUR:
        w.tury += 1
        if stan.get("lost_turns"):
            stan["lost_turns"] -= 1      # sidła, klatka, gęsta sieć
            continue
        if stan.pop("return_to_entrance", False):
            poz = loch.start
        if stan.pop("teleport", False):
            wolne = [(x, y) for y in range(loch.height) for x in range(loch.width)]
            poz = wolne[rng.randrange(len(wolne))]

        # ---- wybór celu ----
        cel = None
        nisko = b.life <= b.zycie_max * PROG_LECZENIA
        wolne_ogniska = [
            (x, y) for y in range(loch.height) for x in range(loch.width)
            if loch.k(x, y).text == "campfire" and (x, y) not in ogniska_uzyte
        ]
        if nisko and wolne_ogniska:
            cel = min(wolne_ogniska, key=lambda p: abs(p[0] - poz[0]) + abs(p[1] - poz[1]))
        else:
            # najbliższa nierozpatrzona komnata (bez bossa)
            kandydaci = [
                (x, y) for y in range(loch.height) for x in range(loch.width)
                if (x, y) not in rozpatrzone and (x, y) != loch.boss
            ]
            # przy niskim życiu bot omija potwory
            if nisko:
                kandydaci = [p for p in kandydaci if not loch.k(*p).text.startswith("monster")]
            if kandydaci:
                cel = min(kandydaci, key=lambda p: abs(p[0] - poz[0]) + abs(p[1] - poz[1]))
            elif b.key:
                cel = loch.boss
            else:
                break  # klucza nie ma, a loch wyczyszczony — nie powinno się zdarzyć

        droga = sciezka(loch, poz, cel, przez_drzwi=b.key)
        if droga is None:
            break

        # ---- ruch: k6 kroków; zatrzymuje tylko komnata z ikoną ----
        # Pusta komnata (sama kropka) i komnata już rozpatrzona ruchu nie przerywają —
        # inaczej rzut kostką nie miałby żadnego znaczenia.
        kroki = rng.randint(1, 6)
        for nastepne in droga[1 : kroki + 1]:
            poz = nastepne
            if poz not in rozpatrzone and loch.k(*poz).text != "empty":
                break

        if poz in rozpatrzone or loch.k(*poz).text == "empty":
            rozpatrzone.add(poz)
            continue

        # ---- rozpatrzenie komnaty ----
        text = loch.k(*poz).text
        rozpatrzone.add(poz)

        if text.startswith("monster"):
            level = int(text[-1])
            if dziecko:
                wygral = walka_dzieci(rng, b, level)
                w.walki += 1
            # Sen: potwór poziomu 1-2 zasypia i mijasz go bez walki. Nie ma z tego
            # ani łupu, ani PD, więc bot sięga po czar tylko wtedy, gdy jest poobijany.
            elif ("sen" in b.spells and level <= 2 and b.mana_akt > 0
                  and b.life <= b.zycie_max * PROG_LECZENIA):
                b.mana_akt -= 1
                wygral = True
            else:
                p = wybierz_potwora(rng, dane["monsters"], level)
                # flagi typu potwora dokładamy do efektu — pochodnia i Odpędzenie
                # Kapłana działają na „nieumarłych i trolle", a nie na konkretną zdolność
                ef = dict(p.get("effect", {}))
                ef["undead"] = p.get("undead", False)
                ef["troll"] = p.get("troll", False)
                # Zbój z Traktu: zamiast walki można zapłacić — bot płaci, gdy jest poobijany
                if "ransom" in ef and b.gold >= ef["ransom"] and b.life <= b.zycie_max * PROG_LECZENIA:
                    b.gold -= ef["ransom"]
                    wygral = True
                else:
                    # Młody Smok: raz na walkę zieje ogniem, zanim zacznie się wymiana ciosów
                    if "breathes_once" in ef and rng.randint(1, 6) <= ef["breathes_once"]["threshold"]:
                        b.life -= ef["breathes_once"]["damage"]
                    wygral, rundy, _ = fight(rng, b, p["life"], p["attack"], effect=ef, stan=stan)
                    w.walki += 1
                    w.rundy_walk += rundy
                    # Wielki Szczur pojawia się w parze — druga sztuka od razu po pierwszej
                    if wygral and ef.get("in_pair") and b.life > 0:
                        wygral, rundy2, _ = fight(rng, b, p["life"], p["attack"], effect=ef, stan=stan)
                        w.walki += 1
                        w.rundy_walk += rundy2
                    # Wielki Pająk: jad działa po walce
                    if wygral and "venom_after_fight" in ef:
                        if rng.randint(1, 6) <= ef["venom_after_fight"]["threshold"]:
                            b.life -= ef["venom_after_fight"]["damage"]
                if wygral:
                    b.gold += LUP_SREDNI["gold"]
                    b.xp += p["xp"]
            if not wygral and b.life > 0:
                rozpatrzone.discard(poz)  # uciekł — potwór wciąż tam jest

        elif text == "boss":
            # Przed bossem gracz się przygotowuje: wypija, co ma, bo z walki nie ma
            # odwrotu. Bez tego bot wracał po śmierci z połową życia (czyli tuż nad
            # progiem leczenia), szedł prosto na bossa i ginął w kółko — na mapie 6
            # Pełnej Wyprawy wychodziło z tego 27 powrotów do ogniska na partię.
            while b.life < b.zycie_max and b.mikstury > 0:
                b.mikstury -= 1
                b.life = min(b.zycie_max, b.life + leczenie_mikstura(b))
            w.zycie_przed_bossem = b.life
            if dziecko:
                wygral = walka_dzieci(rng, b, 3)
            else:
                staty = bosses["systems"][system]
                zyc = staty["final"]["life"] if loch.final else staty["regular"]["life"][loch.trudnosc - 1]
                atk = staty["final"]["attack"] if loch.final else staty["regular"]["attack"][loch.trudnosc - 1]
                # Rany zadane w poprzednim podejściu zostają, ale boss zdąży się trochę
                # podleczyć. Z pełną regeneracją każda kolejna próba była gorsza od
                # poprzedniej (ty wracasz z połową życia, boss z pełnym) i finał
                # wymagał 20-30 powrotów; bez żadnej — dało się go zamęczyć bez ryzyka.
                if w.smierci > smierci_przy_ostatnim_podejsciu > -1:
                    rany_bossa = max(0, rany_bossa - REGENERACJA_BOSSA)
                smierci_przy_ostatnim_podejsciu = w.smierci
                wygral, rundy, rany_bossa = fight(
                    rng, b, zyc - rany_bossa, atk, moze_uciec=False, boss=True,
                    dwie_fazy=loch.final, zadane_wczesniej=rany_bossa, zycie_pelne=zyc,
                    effect=bosses["ability_effects"][(loch.seed // 11 + loch.seed)
                                                   % len(bosses["ability_effects"])], stan=stan)
                w.rundy_walk += rundy
            w.walki += 1
            if wygral:
                w.wygrana = True
                break
            rozpatrzone.discard(poz)

        elif text == "treasure" and dziecko:
            # W Wyprawach Malucha skrzynia to po prostu „zamaluj dwa klejnoty" —
            # nie ma tam ani ATAK-u, ani OBRONY, ani wytrycha zastępującego klucz.
            b.gold += 2

        elif text == "treasure":
            # skrzynia to nie tylko złoto — z tabeli wychodzą stałe bonusy do ATAKU
            # i OBRONY, które realnie decydują o tym, czy loch da się skończyć
            roll_sum = rng.randint(1, 6) + rng.randint(1, 6)
            if roll_sum == 2:
                if b.wez_przedmiot():   # Miecz Runiczny zajmuje slot
                    b.atak_akt += 2
            elif roll_sum == 3:
                b.zwoje += 1
            elif roll_sum == 4:
                if b.wez_przedmiot():   # Kolczuga Krasnoludów zajmuje slot
                    b.obrona_akt += 1
            elif roll_sum == 5:
                b.gold += 8
            elif roll_sum == 6:
                b.doloz_mikstury(2)
            elif roll_sum == 7:
                b.gold += 5
            elif roll_sum == 8:
                b.key = True          # wytrych zastępuje klucz
            elif roll_sum == 9:
                b.undead_bonus += 1     # Pochodnia Wieczysta
            elif roll_sum == 10:
                b.zwoje += 1
            elif roll_sum == 11:
                b.powtorki += 3
            else:
                b.atak_akt += 1
                b.gold += 30

        elif text in ("gold", "gem"):
            b.gold += LUP_SREDNI[text]
        elif text == "potion":
            # sześć rodzajów mikstur z tabeli, a nie jedna generyczna
            mik = dane["treasures"]["potion"][rng.randint(0, 5)]
            zastosuj(rng, b, mik["sim_effect"], dane, stan)
            if not any(k in mik["sim_effect"] for k in ("heals", "heals_fully")):
                b.doloz_mikstury()   # mikstury bojowe chowa się na potem
        elif text == "merchant":
            # Kupiec ma stały cennik i sprzedaje wszystko, na co gracza stać; rzut k6
            # wskazuje towar dnia — tę jedną pozycję za pół ceny. Modelujemy zakupy tak,
            # jak zrobiłby je gracz: najpierw trwałe ulepszenia, potem mikstury.
            towar_dnia = rng.randint(1, 6)
            cennik = dane["treasures"]["merchant"]

            def price(nr: int) -> int:
                pelna = int(cennik[nr - 1]["price"].split()[0])
                return -(-pelna // 2) if nr == towar_dnia else pelna

            # 6: Mistrzowski oręż (+1 ATAK na stałe), 5: Puklerz (+1 OBRONA na stałe).
            # Kupiec ma po jednym na wyprawę — inaczej bogaty bohater kupuje je u każdego.
            for nr, pole in ((6, "atak_akt"), (5, "obrona_akt")):
                if nr in b.kupione_trwale:
                    continue
                if b.gold >= price(nr) and b.wez_przedmiot():
                    b.kupione_trwale.add(nr)
                    b.gold -= price(nr)
                    setattr(b, pole, getattr(b, pole) + 1)
            # 2: Mikstura Leczenia — kupiec ma w zapasie 2 sztuki na wizytę
            for _ in range(2):
                if not (b.gold >= price(2) and b.mikstury < b.limit_mikstur):
                    break
                b.gold -= price(2)
                b.doloz_mikstury()
        elif text == "campfire":
            ogniska_uzyte.add(poz)
            ostatnie_ognisko = poz
            odzysk = 2 if dziecko else rng.choice([1, 2, 2, 3, 2, b.zycie_max])
            odzysk = max(0, odzysk - stan.pop("penalty_first_campfire", 0))
            b.life = min(b.zycie_max, b.life + odzysk)
            stan.pop("penalty_until_campfire", None)     # klątwa mija przy ognisku
            stan.pop("bonus_until_campfire", None)   # i premia „do najbliższego ogniska" też
            b.mana_akt = b.mana
            # Mana wraca przy ognisku (tak mówią zasady RPG), ale zdolność Kapłana
            # ze Szybkiego Lochu jest „dwa razy NA LOCH" — ognisko jej nie odnawia.
        elif text == "trap":
            if dziecko:
                b.life -= 1
            else:
                roll_sum = rng.randint(1, 6) + rng.randint(1, 6)
                pu = next(x for x in dane["events"]["traps"] if x["sum"] == roll_sum)
                atr = max(b.attributes["dexterity"], b.attributes["strength"]) if system == "rpg" else 0
                threshold = int(pu["test"].split()[-1]) if system == "rpg" else 4
                if rng.randint(1, 6) + atr < threshold:
                    zastosuj(rng, b, pu["sim_effect"], dane, stan)
        elif text == "riddle":
            if dziecko:
                if rng.randint(1, 6) >= 4:
                    b.gold += 1        # u dzieci zagadka daje klejnot
            else:
                roll_sum = rng.randint(1, 6) + rng.randint(1, 6)
                za = next(x for x in dane["events"]["riddles"] if x["sum"] == roll_sum)
                zastosuj(rng, b, za["sim_effect"], dane, stan)
        elif text == "key":
            b.key = True
        elif text in ("water", "skull", "web", "altar"):
            zrodlo = dane["treasures"] if text == "altar" else dane["events"]
            tabela = [x for x in zrodlo[text] if "d" in x]
            zastosuj(rng, b, tabela[rng.randint(0, 5)]["sim_effect"], dane, stan)

        # ---- mikstura w potrzebie ----
        if b.life <= 2 and b.mikstury > 0:
            b.mikstury -= 1
            b.life = min(b.zycie_max, b.life + leczenie_mikstura(b))

        # ---- śmierć ----
        # Ognisko działa jak punkt kontrolny: dopóki do jakiegoś nie dotrzesz, śmierć
        # kończy wyprawę (tak kończy się ok. 1/5 partii). Później można próbować dalej.
        # Testowaliśmy twardy limit powrotów — spycha Szybki Loch do ~30 % zwycięstw,
        # więc został opisany na arkuszu jako wariant dla chętnych, a nie zasada domyślna.
        if b.life <= 0:
            w.smierci += 1
            if dziecko:
                # Arkusz Wypraw Malucha obiecuje wprost: „w tej grze nie da się przegrać
                # na zawsze". Bez ogniska dziecko wraca po prostu na start z 2 sercami —
                # nie ma tu przegranej kończącej partię, więc symulator też jej nie ma.
                b.life = 2
                poz = ostatnie_ognisko or loch.start
            elif ostatnie_ognisko is None:
                w.porazka_calkowita = True
                break
            else:
                b.life = max(1, b.zycie_max // 2)
                b.gold //= 2
                poz = ostatnie_ognisko

    w.gold = b.gold
    w.xp = b.xp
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
    lochy = dungeon.zbuduj_zestaw(system, dane["campaigns"])
    postacie = bohaterowie(system, dane["classes"])
    poziomy = dane["classes"].get("rpg_levels", [])
    rng = random.Random(seed)

    # mapy pogrupowane w wyprawy, w kolejności rozgrywania
    quests: dict[str, list] = {}
    for loch in lochy:
        quests.setdefault(loch.wyprawa, []).append(loch)

    na_mape: dict[int, list[Wynik]] = {loch.numer: [] for loch in lochy}
    na_klase: dict[str, list[Wynik]] = {b.name: [] for b in postacie}

    for maps in quests.values():
        for b in postacie:
            for _ in range(powtorzen):
                b.reset()
                for loch in maps:
                    b.reset_mapy()
                    if system == "rpg":
                        b.awansuj(poziomy, b.advancement)
                    wyn = zagraj(rng, loch, b, dane)
                    na_mape[loch.numer].append(wyn)
                    na_klase[b.name].append(wyn)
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
    print(f"  Średnie złoto:         {sredn(wszystkie, 'gold'):5.1f}")
    if system == "rpg":
        print(f"  Średnie PD:            {sredn(wszystkie, 'xp'):5.1f}")

    print("\n  Klasa            zwycięstwa   tury   walki  życie przed bossem")
    print("  " + "-" * 62)
    for name, lista in na_klase.items():
        print(f"  {name:16} {proc(lista, 'wygrana'):6.1f} %  {sredn(lista, 'tury'):6.1f} "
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
        print(f"    {numer:2}. {loch.name:28} {proc(lista, 'wygrana'):5.1f} %  "
              f"({loch.wyprawa})")

    if szczegoly:
        print("\n  Wszystkie mapy:")
        print("  " + "-" * 62)
        for loch in lochy:
            lista = na_mape[loch.numer]
            print(f"    {loch.numer:2}. {loch.name:28} zwyc. {proc(lista, 'wygrana'):5.1f} %  "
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
    ap.add_argument("--system", choices=dungeon.__dict__.get("SYSTEMY", ("kids", "crawl", "rpg")),
                    help="tylko jeden system")
    ap.add_argument("--powtorzen", type=int, default=60, help="partii na mapę i klasę")
    ap.add_argument("--szczegoly", action="store_true", help="wypisz wynik każdej mapy")
    ap.add_argument("--json", type=Path, help="zapisz surowe wyniki do pliku")
    args = ap.parse_args()

    dane = {n: wczytaj(n) for n in ("monsters", "treasures", "events", "classes", "spells", "campaigns")}
    systems = [args.system] if args.system else ["kids", "crawl", "rpg"]

    wyniki = [raport(s, args.powtorzen, dane, args.szczegoly) for s in systems]

    if args.json:
        args.json.write_text(json.dumps(wyniki, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nZapisano {args.json}")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
