#!/usr/bin/env python3
"""
Przykładowa rozgrywka — arkusz „jak to działa w praktyce".

Zamiast wymyślać rzuty, rozgrywamy prawdziwą partię botem na konkretnej mapie
i zapisujemy każdą turę. Dzięki temu przykład na wydruku jest wewnętrznie spójny:
kolejne rzuty naprawdę prowadzą do opisanych wyników, a tor życia się zgadza.

    python3 build/przyklad.py            # wypisz przebieg tekstowo
"""

from __future__ import annotations

import json
import random
import sys
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dungeon  # noqa: E402
from dungeon import DELTA  # noqa: E402

DANE = Path(__file__).resolve().parent.parent / "data"
KOLUMNY = "ABCDEFGH"

BOHATER = {"name": "Bral-mir Łamikość", "klasa": "Wojownik",
           "zycie_max": 7, "attack": 2, "defense": 1}


def bohater_dla(system: str, dane: dict) -> dict:
    """Bohater przykładu — z klasy tego systemu, nie na sztywno.

    Arkusz RPG pokazywał wcześniej wojownika ze Szybkiego Lochu (Ż7 A+2 O1),
    czyli postać, której w Pełnej Wyprawie nie da się stworzyć.
    """
    if system != "rpg":
        return dict(BOHATER)
    k = next(k for k in dane["classes"]["rpg"] if k["name"] == "Wojownik")
    # ten sam wzór i to samo rozdanie 2 punktów startowych, co w symulatorze —
    # inaczej arkusz pokazywałby ATAK, którego nie da się uzyskać wg zasad
    atr = dict(k["attributes"])
    for name, count in k.get("starting_allocation", {}).items():
        atr[name] += count
    attack = k["weapon_bonus"] + atr[k["attack_attribute"]] // 2
    return {"name": BOHATER["name"], "klasa": k["name"],
            "zycie_max": k["base_life"], "attack": attack, "defense": k["defense"]}


def pole(x: int, y: int) -> str:
    return f"{KOLUMNY[x]}{y + 1}"


def _sasiedzi(loch, p):
    # sorted(), bo `wyjscia` to zbiór stringów, a kolejność iteracji zbioru zależy
    # od PYTHONHASHSEED. Bez tego BFS wybierał raz jedną, raz drugą równie krótką
    # drogę i arkusz „przykładowa rozgrywka" wychodził inny przy każdym buildzie
    # (19 tur i 29 złota albo 22 tury i 33 złota). Ten sam powód, co w dungeon.py.
    x, y = p
    for kier in sorted(loch.k(x, y).exits):
        dx, dy = DELTA[kier]
        nx, ny = x + dx, y + dy
        if 0 <= nx < loch.width and 0 <= ny < loch.height:
            yield nx, ny


def _sciezka(loch, start, cel, przez_drzwi):
    if start == cel:
        return [start]
    poprz, q = {start: None}, deque([start])
    while q:
        p = q.popleft()
        for n in _sasiedzi(loch, p):
            if n in poprz or (n == loch.boss and not przez_drzwi):
                continue
            poprz[n] = p
            if n == cel:
                d = [n]
                while poprz[d[-1]] is not None:
                    d.append(poprz[d[-1]])
                return list(reversed(d))
            q.append(n)
    return None


def rozegraj(seed_gry: int, loch, dane: dict, boh: dict | None = None,
             system: str = "crawl") -> dict | None:
    """Jedna partia. Zwraca dziennik albo None, jeśli przebieg nie nadaje się na przykład."""
    rng = random.Random(seed_gry)
    boh = boh or BOHATER
    life, gold, key = boh["zycie_max"], 0, False
    mikstury = 0
    rozpatrzone = {loch.start}
    ogniska_uzyte = set()
    pierwsza_runda = None
    poz = loch.start
    kroki: list[dict] = []
    postoje: dict[tuple[int, int], list[int]] = {loch.start: [0]}

    def zapisz(rzut, skad, dokad, text, description):
        kroki.append({
            "nr": len(kroki) + 1, "rzut": rzut,
            "skad": pole(*skad), "dokad": pole(*dokad),
            "text": text, "description": description,
            "life": life, "gold": gold,
        })

    for _ in range(40):
        if life <= 0 or len(kroki) >= 26:
            break

        # Przykład ma być czytelny, więc bohater idzie prosto do celu: najpierw klucz,
        # potem boss, a po drodze rozpatruje to, na czym się zatrzyma.
        nisko = life <= 3
        wolne_ogniska = [(x, y) for y in range(loch.height) for x in range(loch.width)
                         if loch.k(x, y).text == "campfire" and (x, y) not in ogniska_uzyte]
        if nisko and wolne_ogniska:
            cel = min(wolne_ogniska, key=lambda p: abs(p[0] - poz[0]) + abs(p[1] - poz[1]))
        elif not key:
            cel = loch.key
        else:
            cel = loch.boss

        droga = _sciezka(loch, poz, cel, przez_drzwi=key)
        if not droga:
            break

        rzut = rng.randint(1, 6)
        skad = poz
        for nastepne in droga[1: rzut + 1]:
            poz = nastepne
            if poz not in rozpatrzone and loch.k(*poz).text != "empty":
                break
        if poz in rozpatrzone or loch.k(*poz).text == "empty":
            rozpatrzone.add(poz)
            # przejście przez komnaty już rozpatrzone — też trzeba je pokazać,
            # bo inaczej w dzienniku robi się skok między polami
            if poz != skad:
                zapisz(rzut, skad, poz, "przejscie",
                       "Przechodzisz przez puste i już rozpatrzone komnaty — one nie zatrzymują ruchu.")
            continue

        text = loch.k(*poz).text
        rozpatrzone.add(poz)
        postoje.setdefault(poz, []).append(len(kroki) + 1)

        if text.startswith("monster"):
            level = int(text[-1])
            roll_sum = rng.randint(1, 6) + rng.randint(1, 6)
            m = next(w for w in dane["monsters"][f"level{level}"] if w["sum"] == roll_sum)
            zycie_m, shield, rundy = m["life"], boh["defense"], []
            while zycie_m > 0 and life > 0 and len(rundy) < 12:
                a, b = rng.randint(1, 6), rng.randint(1, 6)
                rundy.append(f"{a + boh['attack']}:{b + m['attack']}")
                # Składniki pierwszej rundy pierwszej walki trafiają na arkusz rozpisane
                # na czynniki — sam zapis „5:6" nic nie mówi komuś, kto nie grał.
                if pierwsza_runda is None:
                    pierwsza_runda = {
                        "potwor": m["name"], "kostka_ty": a, "atak_ty": boh["attack"],
                        "kostka_potwor": b, "atak_potwor": m["attack"],
                        "wynik_ty": a + boh["attack"], "wynik_potwor": b + m["attack"],
                        "zapis": f"{a + boh['attack']}:{b + m['attack']}",
                    }
                if a + boh["attack"] > b + m["attack"]:
                    zycie_m -= 1
                elif b + m["attack"] > a + boh["attack"]:
                    if shield:
                        shield -= 1
                    else:
                        life -= 1
            if zycie_m <= 0:
                loot = rng.randint(1, 6)
                gold += loot
                description = (f"2k6={roll_sum} → <b>{m['name']}</b> (Ż{m['life']} A+{m['attack']}). "
                        f"Rundy (ty:potwór) {', '.join(rundy)}. Pokonany, łup k6={loot} → {loot} złota.")
            elif life > 0:
                # walka się przeciąga — bohater woli się wycofać niż zginąć
                rozpatrzone.discard(poz)
                description = (f"2k6={roll_sum} → <b>{m['name']}</b> (Ż{m['life']} A+{m['attack']}). "
                        f"Rundy (ty:potwór) {', '.join(rundy)}. Idzie źle — <b>uciekasz</b>, komnata zostaje "
                        f"nierozpatrzona.")
            else:
                description = f"2k6={roll_sum} → <b>{m['name']}</b>. Rundy (ty:potwór) {', '.join(rundy)}. Padasz."
        elif text == "boss":
            staty = dane["monsters"]["bosses"]["systems"][system]
            zycie_b = (staty["final"]["life"] if loch.final
                       else staty["regular"]["life"][loch.trudnosc - 1])
            atak_b = (staty["final"]["attack"] if loch.final
                      else staty["regular"]["attack"][loch.trudnosc - 1])
            zycie_b0, shield, rundy = zycie_b, boh["defense"], []
            while zycie_b > 0 and life > 0 and len(rundy) < 24:
                a, b = rng.randint(1, 6), rng.randint(1, 6)
                rundy.append(f"{a + boh['attack']}:{b + atak_b}")
                if a + boh["attack"] > b + atak_b:
                    zycie_b -= 1
                elif b + atak_b > a + boh["attack"]:
                    if shield:
                        shield -= 1
                    else:
                        life -= 1
            description = (f"<b>{loch.boss_nazwa}</b> (Ż{zycie_b0} A+{atak_b}). "
                    f"Rundy (ty:boss) {', '.join(rundy)}. "
                    + ("<b>Loch zaliczony!</b>" if zycie_b <= 0 else "Padasz przed bossem."))
        elif text == "treasure":
            roll_sum = rng.randint(1, 6) + rng.randint(1, 6)
            s = next(w for w in dane["treasures"]["chest"] if w["sum"] == roll_sum)
            description = f"2k6={roll_sum} → <b>{s['name']}</b>. {s['effect']}"
            if "złota" in s["name"]:
                gold += int(s["name"].split()[1])
        elif text in ("gold", "gem"):
            r = rng.randint(1, 6)
            tab = dane["treasures"]["gold" if text == "gold" else "gem"]
            w = next(x for x in tab if x["d"] == str(r))
            gold += int(w["value"].split()[0])
            description = f"k6={r} → <b>{w['name']}</b>, {w['value']}."
        elif text == "potion":
            r = rng.randint(1, 6)
            w = next(x for x in dane["treasures"]["potion"] if x["d"] == str(r))
            mikstury += 1
            description = f"k6={r} → <b>{w['name']}</b>. {w['effect']} Chowasz na potem."
        elif text == "campfire":
            r = rng.randint(1, 6)
            odzysk = {1: 1, 2: 2, 3: 2, 4: 3, 5: 2, 6: boh["zycie_max"]}[r]
            przed = life
            life = min(boh["zycie_max"], life + odzysk)
            ogniska_uzyte.add(poz)
            description = f"k6={r} → odpoczynek, {przed} → {life} życia. Ognisko wypalone."
        elif text == "trap":
            roll_sum = rng.randint(1, 6) + rng.randint(1, 6)
            t = next(w for w in dane["events"]["traps"] if w["sum"] == roll_sum)
            unik = rng.randint(1, 6)
            if unik >= 4:
                description = f"2k6={roll_sum} → <b>{t['name']}</b>. Unik k6={unik} — udany."
            else:
                life -= 1
                description = f"2k6={roll_sum} → <b>{t['name']}</b>. Unik k6={unik} — pudło, −1 życie."
        elif text == "riddle":
            roll_sum = rng.randint(1, 6) + rng.randint(1, 6)
            z = next(w for w in dane["events"]["riddles"] if w["sum"] == roll_sum)
            # Bez ucinania: dziewięć z jedenastu zagadek jest dłuższych niż 70 znaków,
            # a inne wpisy w dzienniku mają i po 170 — tabela mieści je bez problemu.
            description = f"2k6={roll_sum} → {z['text']}"
        elif text == "key":
            key = True
            description = "<b>Klucz!</b> Teraz możesz otworzyć zamknięte drzwi."
        elif text == "door":
            description = ("Zamknięte drzwi — masz klucz, przechodzisz."
                    if key else "Zamknięte drzwi, a klucza brak. Zawracasz.")
            if not key:
                rozpatrzone.discard(poz)
        elif text == "merchant":
            r = rng.randint(1, 6)
            k = next(x for x in dane["treasures"]["merchant"] if x["d"] == str(r))
            description = f"k6={r} → kupiec ma <b>{k['name']}</b> za {k['price']}."
        else:
            r = rng.randint(1, 6)
            description = {"empty": "Pusto. Idziesz dalej.",
                    "water": f"Woda, k6={r}.",
                    "skull": f"Stare kości, k6={r}.",
                    "web": f"Pajęczyna, k6={r}.",
                    "altar": f"Ołtarz, k6={r}."}.get(text, "Idziesz dalej.")

        zapisz(rzut, skad, poz, text, description)
        if text == "boss" and life > 0:
            break

    if not kroki:
        return None
    return {"kroki": kroki, "postoje": postoje, "life": life, "gold": gold,
            "pierwsza_runda": pierwsza_runda,
            "key": key, "mikstury": mikstury,
            "wygrana": kroki[-1]["text"] == "boss" and life > 0}


def znajdz_przyklad(system: str, dane: dict) -> tuple:
    """Szuka partii, która nadaje się na arkusz: wygrana, sensowna długość, jest ognisko."""
    loch = dungeon.zbuduj_kieszonkowe(system, dane["campaigns"])[0]
    boh = bohater_dla(system, dane)
    najlepsza = None
    for seed in range(1, 4000):
        wynik = rozegraj(seed, loch, dane, boh, system)
        if not wynik or not wynik["wygrana"]:
            continue
        tresci = {k["text"] for k in wynik["kroki"]}
        if not (12 <= len(wynik["kroki"]) <= 22):
            continue
        if not {"campfire", "key"} <= tresci:
            continue
        if not tresci & {"treasure", "gold", "gem", "potion"}:
            continue
        if "monster1" not in tresci and "monster2" not in tresci:
            continue
        najlepsza = (loch, wynik, seed)
        break
    return najlepsza or (loch, rozegraj(1, loch, dane, boh, system), 1)


def dane_do_szablonu(system: str, dane: dict) -> dict:
    """Gotowy komplet dla szablonu: mapa, dziennik i numery postojów na polach."""
    loch, wynik, seed = znajdz_przyklad(system, dane)
    postoje = {f"{x}-{y}": nry for (x, y), nry in wynik["postoje"].items()}

    # przykłady do panelu objaśniającego — wyszukane w faktycznym dzienniku,
    # żeby tekst nie rozjechał się z tabelą przy kolejnym przeliczeniu partii
    stop_na_ikonie = next((k for k in wynik["kroki"]
                           if k["rzut"] >= 3 and k["text"] not in ("przejscie", "empty")), None)
    przejscie = next((k for k in wynik["kroki"] if k["text"] == "przejscie"), None)
    fight = next((k for k in wynik["kroki"] if k["text"].startswith("monster")), None)

    return {"loch": loch, "kroki": wynik["kroki"], "postoje": postoje,
            "objasnienia": {"stop": stop_na_ikonie, "przejscie": przejscie, "fight": fight,
                            "runda": wynik.get("pierwsza_runda")},
            "koniec": {"life": wynik["life"], "gold": wynik["gold"],
                       "wygrana": wynik["wygrana"], "mikstury": wynik["mikstury"]},
            "bohater": bohater_dla(system, dane), "seed_partii": seed}


def main() -> int:
    dane = {n: json.loads((DANE / f"{n}.json").read_text(encoding="utf-8"))
            for n in ("monsters", "treasures", "events", "campaigns", "classes")}
    loch, w, seed = znajdz_przyklad("crawl", dane)
    print(f"Mapa: {loch.name} (seed {loch.seed}), partia seed {seed}")
    print(f"Tur: {len(w['kroki'])}, koniec: życie {w['life']}, złoto {w['gold']}, "
          f"{'ZWYCIĘSTWO' if w['wygrana'] else 'porażka'}\n")
    for k in w["kroki"]:
        import re
        print(f"  {k['nr']:2}. k6={k['rzut']}  {k['skad']}→{k['dokad']:3} "
              f"[{k['text']:9}] {re.sub('<[^>]+>', '', k['description'])[:88]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
