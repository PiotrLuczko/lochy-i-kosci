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

BOHATER = {"nazwa": "Bral-mir Łamikość", "klasa": "Wojownik",
           "zycie_max": 7, "atak": 2, "obrona": 1}


def bohater_dla(system: str, dane: dict) -> dict:
    """Bohater przykładu — z klasy tego systemu, nie na sztywno.

    Arkusz RPG pokazywał wcześniej wojownika ze Szybkiego Lochu (Ż7 A+2 O1),
    czyli postać, której w Pełnej Wyprawie nie da się stworzyć.
    """
    if system != "rpg":
        return dict(BOHATER)
    k = next(k for k in dane["klasy"]["rpg"] if k["nazwa"] == "Wojownik")
    # ten sam wzór i to samo rozdanie 2 punktów startowych, co w symulatorze —
    # inaczej arkusz pokazywałby ATAK, którego nie da się uzyskać wg zasad
    atr = dict(k["atrybuty"])
    for nazwa, ile in k.get("rozdanie_startowe", {}).items():
        atr[nazwa] += ile
    atak = k["bron_bonus"] + atr[k["atak_atrybut"]] // 2
    return {"nazwa": BOHATER["nazwa"], "klasa": k["nazwa"],
            "zycie_max": k["zycie_baza"], "atak": atak, "obrona": k["obrona"]}


def pole(x: int, y: int) -> str:
    return f"{KOLUMNY[x]}{y + 1}"


def _sasiedzi(loch, p):
    # sorted(), bo `wyjscia` to zbiór stringów, a kolejność iteracji zbioru zależy
    # od PYTHONHASHSEED. Bez tego BFS wybierał raz jedną, raz drugą równie krótką
    # drogę i arkusz „przykładowa rozgrywka" wychodził inny przy każdym buildzie
    # (19 tur i 29 złota albo 22 tury i 33 złota). Ten sam powód, co w dungeon.py.
    x, y = p
    for kier in sorted(loch.k(x, y).wyjscia):
        dx, dy = DELTA[kier]
        nx, ny = x + dx, y + dy
        if 0 <= nx < loch.szer and 0 <= ny < loch.wys:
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
    zycie, zloto, klucz = boh["zycie_max"], 0, False
    mikstury = 0
    rozpatrzone = {loch.start}
    ogniska_uzyte = set()
    pierwsza_runda = None
    poz = loch.start
    kroki: list[dict] = []
    postoje: dict[tuple[int, int], list[int]] = {loch.start: [0]}

    def zapisz(rzut, skad, dokad, tresc, opis):
        kroki.append({
            "nr": len(kroki) + 1, "rzut": rzut,
            "skad": pole(*skad), "dokad": pole(*dokad),
            "tresc": tresc, "opis": opis,
            "zycie": zycie, "zloto": zloto,
        })

    for _ in range(40):
        if zycie <= 0 or len(kroki) >= 26:
            break

        # Przykład ma być czytelny, więc bohater idzie prosto do celu: najpierw klucz,
        # potem boss, a po drodze rozpatruje to, na czym się zatrzyma.
        nisko = zycie <= 3
        wolne_ogniska = [(x, y) for y in range(loch.wys) for x in range(loch.szer)
                         if loch.k(x, y).tresc == "ognisko" and (x, y) not in ogniska_uzyte]
        if nisko and wolne_ogniska:
            cel = min(wolne_ogniska, key=lambda p: abs(p[0] - poz[0]) + abs(p[1] - poz[1]))
        elif not klucz:
            cel = loch.klucz
        else:
            cel = loch.boss

        droga = _sciezka(loch, poz, cel, przez_drzwi=klucz)
        if not droga:
            break

        rzut = rng.randint(1, 6)
        skad = poz
        for nastepne in droga[1: rzut + 1]:
            poz = nastepne
            if poz not in rozpatrzone and loch.k(*poz).tresc != "pusta":
                break
        if poz in rozpatrzone or loch.k(*poz).tresc == "pusta":
            rozpatrzone.add(poz)
            # przejście przez komnaty już rozpatrzone — też trzeba je pokazać,
            # bo inaczej w dzienniku robi się skok między polami
            if poz != skad:
                zapisz(rzut, skad, poz, "przejscie",
                       "Przechodzisz przez puste i już rozpatrzone komnaty — one nie zatrzymują ruchu.")
            continue

        tresc = loch.k(*poz).tresc
        rozpatrzone.add(poz)
        postoje.setdefault(poz, []).append(len(kroki) + 1)

        if tresc.startswith("potwor"):
            poziom = int(tresc[-1])
            suma = rng.randint(1, 6) + rng.randint(1, 6)
            m = next(w for w in dane["potwory"][f"poziom{poziom}"] if w["suma"] == suma)
            zycie_m, tarcza, rundy = m["zycie"], boh["obrona"], []
            while zycie_m > 0 and zycie > 0 and len(rundy) < 12:
                a, b = rng.randint(1, 6), rng.randint(1, 6)
                rundy.append(f"{a + boh['atak']}:{b + m['atak']}")
                # Składniki pierwszej rundy pierwszej walki trafiają na arkusz rozpisane
                # na czynniki — sam zapis „5:6" nic nie mówi komuś, kto nie grał.
                if pierwsza_runda is None:
                    pierwsza_runda = {
                        "potwor": m["nazwa"], "kostka_ty": a, "atak_ty": boh["atak"],
                        "kostka_potwor": b, "atak_potwor": m["atak"],
                        "wynik_ty": a + boh["atak"], "wynik_potwor": b + m["atak"],
                        "zapis": f"{a + boh['atak']}:{b + m['atak']}",
                    }
                if a + boh["atak"] > b + m["atak"]:
                    zycie_m -= 1
                elif b + m["atak"] > a + boh["atak"]:
                    if tarcza:
                        tarcza -= 1
                    else:
                        zycie -= 1
            if zycie_m <= 0:
                lup = rng.randint(1, 6)
                zloto += lup
                opis = (f"2k6={suma} → <b>{m['nazwa']}</b> (Ż{m['zycie']} A+{m['atak']}). "
                        f"Rundy (ty:potwór) {', '.join(rundy)}. Pokonany, łup k6={lup} → {lup} złota.")
            elif zycie > 0:
                # walka się przeciąga — bohater woli się wycofać niż zginąć
                rozpatrzone.discard(poz)
                opis = (f"2k6={suma} → <b>{m['nazwa']}</b> (Ż{m['zycie']} A+{m['atak']}). "
                        f"Rundy (ty:potwór) {', '.join(rundy)}. Idzie źle — <b>uciekasz</b>, komnata zostaje "
                        f"nierozpatrzona.")
            else:
                opis = f"2k6={suma} → <b>{m['nazwa']}</b>. Rundy (ty:potwór) {', '.join(rundy)}. Padasz."
        elif tresc == "boss":
            staty = dane["potwory"]["bossy"]["systemy"][system]
            zycie_b = (staty["finalowy"]["zycie"] if loch.finalowy
                       else staty["zwykly"]["zycie"][loch.trudnosc - 1])
            atak_b = (staty["finalowy"]["atak"] if loch.finalowy
                      else staty["zwykly"]["atak"][loch.trudnosc - 1])
            zycie_b0, tarcza, rundy = zycie_b, boh["obrona"], []
            while zycie_b > 0 and zycie > 0 and len(rundy) < 24:
                a, b = rng.randint(1, 6), rng.randint(1, 6)
                rundy.append(f"{a + boh['atak']}:{b + atak_b}")
                if a + boh["atak"] > b + atak_b:
                    zycie_b -= 1
                elif b + atak_b > a + boh["atak"]:
                    if tarcza:
                        tarcza -= 1
                    else:
                        zycie -= 1
            opis = (f"<b>{loch.boss_nazwa}</b> (Ż{zycie_b0} A+{atak_b}). "
                    f"Rundy (ty:boss) {', '.join(rundy)}. "
                    + ("<b>Loch zaliczony!</b>" if zycie_b <= 0 else "Padasz przed bossem."))
        elif tresc == "skarb":
            suma = rng.randint(1, 6) + rng.randint(1, 6)
            s = next(w for w in dane["skarby"]["skrzynia"] if w["suma"] == suma)
            opis = f"2k6={suma} → <b>{s['nazwa']}</b>. {s['efekt']}"
            if "złota" in s["nazwa"]:
                zloto += int(s["nazwa"].split()[1])
        elif tresc in ("zloto", "klejnot"):
            r = rng.randint(1, 6)
            tab = dane["skarby"]["zloto" if tresc == "zloto" else "klejnot"]
            w = next(x for x in tab if x["d"] == str(r))
            zloto += int(w["wartosc"].split()[0])
            opis = f"k6={r} → <b>{w['nazwa']}</b>, {w['wartosc']}."
        elif tresc == "mikstura":
            r = rng.randint(1, 6)
            w = next(x for x in dane["skarby"]["mikstura"] if x["d"] == str(r))
            mikstury += 1
            opis = f"k6={r} → <b>{w['nazwa']}</b>. {w['efekt']} Chowasz na potem."
        elif tresc == "ognisko":
            r = rng.randint(1, 6)
            odzysk = {1: 1, 2: 2, 3: 2, 4: 3, 5: 2, 6: boh["zycie_max"]}[r]
            przed = zycie
            zycie = min(boh["zycie_max"], zycie + odzysk)
            ogniska_uzyte.add(poz)
            opis = f"k6={r} → odpoczynek, {przed} → {zycie} życia. Ognisko wypalone."
        elif tresc == "pulapka":
            suma = rng.randint(1, 6) + rng.randint(1, 6)
            t = next(w for w in dane["wydarzenia"]["pulapki"] if w["suma"] == suma)
            unik = rng.randint(1, 6)
            if unik >= 4:
                opis = f"2k6={suma} → <b>{t['nazwa']}</b>. Unik k6={unik} — udany."
            else:
                zycie -= 1
                opis = f"2k6={suma} → <b>{t['nazwa']}</b>. Unik k6={unik} — pudło, −1 życie."
        elif tresc == "zagadka":
            suma = rng.randint(1, 6) + rng.randint(1, 6)
            z = next(w for w in dane["wydarzenia"]["zagadki"] if w["suma"] == suma)
            # Bez ucinania: dziewięć z jedenastu zagadek jest dłuższych niż 70 znaków,
            # a inne wpisy w dzienniku mają i po 170 — tabela mieści je bez problemu.
            opis = f"2k6={suma} → {z['tresc']}"
        elif tresc == "klucz":
            klucz = True
            opis = "<b>Klucz!</b> Teraz możesz otworzyć zamknięte drzwi."
        elif tresc == "drzwi":
            opis = ("Zamknięte drzwi — masz klucz, przechodzisz."
                    if klucz else "Zamknięte drzwi, a klucza brak. Zawracasz.")
            if not klucz:
                rozpatrzone.discard(poz)
        elif tresc == "kupiec":
            r = rng.randint(1, 6)
            k = next(x for x in dane["skarby"]["kupiec"] if x["d"] == str(r))
            opis = f"k6={r} → kupiec ma <b>{k['nazwa']}</b> za {k['cena']}."
        else:
            r = rng.randint(1, 6)
            opis = {"pusta": "Pusto. Idziesz dalej.",
                    "woda": f"Woda, k6={r}.",
                    "czaszka": f"Stare kości, k6={r}.",
                    "pajeczyna": f"Pajęczyna, k6={r}.",
                    "oltarz": f"Ołtarz, k6={r}."}.get(tresc, "Idziesz dalej.")

        zapisz(rzut, skad, poz, tresc, opis)
        if tresc == "boss" and zycie > 0:
            break

    if not kroki:
        return None
    return {"kroki": kroki, "postoje": postoje, "zycie": zycie, "zloto": zloto,
            "pierwsza_runda": pierwsza_runda,
            "klucz": klucz, "mikstury": mikstury,
            "wygrana": kroki[-1]["tresc"] == "boss" and zycie > 0}


def znajdz_przyklad(system: str, dane: dict) -> tuple:
    """Szuka partii, która nadaje się na arkusz: wygrana, sensowna długość, jest ognisko."""
    loch = dungeon.zbuduj_kieszonkowe(system, dane["kampanie"])[0]
    boh = bohater_dla(system, dane)
    najlepsza = None
    for seed in range(1, 4000):
        wynik = rozegraj(seed, loch, dane, boh, system)
        if not wynik or not wynik["wygrana"]:
            continue
        tresci = {k["tresc"] for k in wynik["kroki"]}
        if not (12 <= len(wynik["kroki"]) <= 22):
            continue
        if not {"ognisko", "klucz"} <= tresci:
            continue
        if not tresci & {"skarb", "zloto", "klejnot", "mikstura"}:
            continue
        if "potwor1" not in tresci and "potwor2" not in tresci:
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
                           if k["rzut"] >= 3 and k["tresc"] not in ("przejscie", "pusta")), None)
    przejscie = next((k for k in wynik["kroki"] if k["tresc"] == "przejscie"), None)
    walka = next((k for k in wynik["kroki"] if k["tresc"].startswith("potwor")), None)

    return {"loch": loch, "kroki": wynik["kroki"], "postoje": postoje,
            "objasnienia": {"stop": stop_na_ikonie, "przejscie": przejscie, "walka": walka,
                            "runda": wynik.get("pierwsza_runda")},
            "koniec": {"zycie": wynik["zycie"], "zloto": wynik["zloto"],
                       "wygrana": wynik["wygrana"], "mikstury": wynik["mikstury"]},
            "bohater": bohater_dla(system, dane), "seed_partii": seed}


def main() -> int:
    dane = {n: json.loads((DANE / f"{n}.json").read_text(encoding="utf-8"))
            for n in ("potwory", "skarby", "wydarzenia", "kampanie", "klasy")}
    loch, w, seed = znajdz_przyklad("crawl", dane)
    print(f"Mapa: {loch.nazwa} (seed {loch.seed}), partia seed {seed}")
    print(f"Tur: {len(w['kroki'])}, koniec: życie {w['zycie']}, złoto {w['zloto']}, "
          f"{'ZWYCIĘSTWO' if w['wygrana'] else 'porażka'}\n")
    for k in w["kroki"]:
        import re
        print(f"  {k['nr']:2}. k6={k['rzut']}  {k['skad']}→{k['dokad']:3} "
              f"[{k['tresc']:9}] {re.sub('<[^>]+>', '', k['opis'])[:88]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
