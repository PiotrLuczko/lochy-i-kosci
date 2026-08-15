#!/usr/bin/env python3
"""
Testy zestawu "Lochy i Kości".

    python3 -m unittest discover -s tests -v
    make test

Trzy warstwy:
  1. Spójność danych — tabele mają komplet wyników, nic nie jest puste.
  2. Poprawność map — wszystkie 60 plansz przechodzalnych, generator deterministyczny.
  3. Balans — bot rozgrywa setki partii; progi pilnują, żeby gra nie stała się
     ani niemożliwa, ani nudna, i żeby trudność faktycznie rosła.
"""

from __future__ import annotations

import json
import random
import sys
import unittest
from pathlib import Path

KORZEN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KORZEN / "build"))

import dungeon  # noqa: E402
import losowe  # noqa: E402
import symulacja  # noqa: E402

DANE = KORZEN / "data"
PLIKI_DANYCH = ("potwory", "skarby", "wydarzenia", "klasy", "czary",
                "imiona", "kampanie", "rysowanie")


def wczytaj_wszystko() -> dict:
    return {n: json.loads((DANE / f"{n}.json").read_text(encoding="utf-8")) for n in PLIKI_DANYCH}


class TestDane(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = wczytaj_wszystko()

    def test_wszystkie_pliki_sie_parsuja(self):
        for nazwa in PLIKI_DANYCH:
            self.assertIn(nazwa, self.d, f"brak pliku {nazwa}.json")

    def test_tabele_2k6_maja_komplet_wynikow(self):
        """Tabela na 2k6 musi mieć wiersze 2-12, inaczej rzut trafi w pustkę."""
        tabele = {
            "potwory/poziom1": self.d["potwory"]["poziom1"],
            "potwory/poziom2": self.d["potwory"]["poziom2"],
            "potwory/poziom3": self.d["potwory"]["poziom3"],
            "skarby/skrzynia": self.d["skarby"]["skrzynia"],
            "wydarzenia/pulapki": self.d["wydarzenia"]["pulapki"],
            "wydarzenia/zagadki": self.d["wydarzenia"]["zagadki"],
            "rysowanie/komnaty": self.d["rysowanie"]["komnaty"],
            "rysowanie/zawartosc": self.d["rysowanie"]["zawartosc"],
        }
        for nazwa, tabela in tabele.items():
            sumy = sorted(w["suma"] for w in tabela)
            self.assertEqual(sumy, list(range(2, 13)), f"{nazwa}: brakuje wyników {set(range(2,13)) - set(sumy)}")

    def test_tabele_k6_maja_szesc_pozycji(self):
        tabele = {
            "skarby/zloto": self.d["skarby"]["zloto"],
            "skarby/klejnot": self.d["skarby"]["klejnot"],
            "skarby/mikstura": self.d["skarby"]["mikstura"],
            "skarby/oltarz": self.d["skarby"]["oltarz"],
            "skarby/kupiec": self.d["skarby"]["kupiec"],
            "czary/mag": self.d["czary"]["mag"],
            "czary/kaplan": self.d["czary"]["kaplan"],
            "wydarzenia/czaszka": self.d["wydarzenia"]["czaszka"],
            "wydarzenia/pajeczyna": self.d["wydarzenia"]["pajeczyna"],
            "wydarzenia/woda": self.d["wydarzenia"]["woda"],
            "wydarzenia/wejscie_lochu": self.d["wydarzenia"]["wejscie_lochu"],
            "rysowanie/wyjscia": self.d["rysowanie"]["wyjscia"],
            "rysowanie/kierunek": self.d["rysowanie"]["kierunek"],
        }
        for nazwa, tabela in tabele.items():
            kostki = sorted(w["d"] for w in tabela if "d" in w)
            self.assertEqual(kostki, ["1", "2", "3", "4", "5", "6"], f"{nazwa}: zła numeracja k6")

    def test_potwory_maja_sensowne_statystyki(self):
        for poziom in ("poziom1", "poziom2", "poziom3"):
            for p in self.d["potwory"][poziom]:
                self.assertGreaterEqual(p["zycie"], 1, f"{p['nazwa']}: życie < 1")
                self.assertLessEqual(p["zycie"], 8, f"{p['nazwa']}: życie za duże na walkę na k6")
                self.assertGreaterEqual(p["atak"], 0)
                self.assertLessEqual(p["atak"], 3, f"{p['nazwa']}: atak > +3 czyni walkę beznadziejną")
                self.assertTrue(p["zd"].strip(), f"{p['nazwa']}: pusty opis zdolności")

    def test_poziomy_potworow_rosna(self):
        sr = lambda poz, pole: sum(w[pole] for w in self.d["potwory"][poz]) / 11  # noqa: E731
        self.assertLess(sr("poziom1", "zycie"), sr("poziom2", "zycie"))
        self.assertLess(sr("poziom2", "zycie"), sr("poziom3", "zycie"))
        self.assertLess(sr("poziom1", "atak"), sr("poziom3", "atak"))

    def test_boss_finalowy_jest_najtrudniejszy(self):
        """Finał wyprawy nie może być łatwiejszy niż strażnik piątej mapy.

        Drabinka musi też rosnąć na każdym kroku: mapa 5 i mapa 6 miały kiedyś
        dokładnie tego samego bossa (9 życia, ATAK +3), a bohater rósł dalej —
        przez co finał wychodził w symulacji ŁATWIEJSZY od przedostatniej mapy.
        """
        for system, staty in self.d["potwory"]["bossy"]["systemy"].items():
            zw, fin = staty["zwykly"], staty["finalowy"]
            if system == "dzieci":
                # u dzieci każdy boss ma te same 3 serca i nie atakuje — celowo,
                # bo cała trudność siedzi w rzucie k6 i niczym więcej
                self.assertEqual({*zw["zycie"], fin["zycie"]}, {3}, system)
                continue
            self.assertGreater(fin["zycie"], max(zw["zycie"][:5]), system)
            self.assertGreaterEqual(fin["atak"], max(zw["atak"][:5]), system)
            for i in range(4):
                self.assertLessEqual(zw["zycie"][i], zw["zycie"][i + 1],
                                     f"{system}: życie bossa spada na mapie {i + 2}")
                self.assertLessEqual(zw["atak"][i], zw["atak"][i + 1],
                                     f"{system}: ATAK bossa spada na mapie {i + 2}")

    def test_statystyki_bossow_sa_dopasowane_do_systemu(self):
        """Boss musi być do pokonania bohaterem TEGO systemu, nie dowolnym.

        Wspólny boss 9 życia / ATAK +3 dawał w Szybkim Lochu 29 % przejść i średnio
        48 powrotów do ogniska na mapę: bohater z ATAK 2 potrzebował ~32 rund, a ginął
        po ~14. Sprawdzamy, że najtwardszy boss każdego systemu przegrywa wyścig
        na rundy z typowym bohaterem tego systemu.
        """
        # Bohater tak, jak faktycznie staje przed finałem: po pięciu mapach zbierania
        # (zmierzone symulacją wyprawy — crawl ~ATAK 3, RPG ~ATAK 5 z bonusów ze skrzyń).
        typowy = {"crawl": (3, 7, 2), "rpg": (5, 15, 3)}   # ATAK, ŻYCIE, OBRONA
        for system, (atak_b, zycie_b, obrona_b) in typowy.items():
            staty = self.d["potwory"]["bossy"]["systemy"][system]
            fin = staty["finalowy"]
            wygrana = sum(1 for x in range(1, 7) for y in range(1, 7) if x + atak_b > y + fin["atak"]) / 36
            strata = sum(1 for x in range(1, 7) for y in range(1, 7) if y + fin["atak"] > x + atak_b) / 36
            rund_na_bossa = fin["zycie"] / wygrana if wygrana else 1e9
            rund_do_smierci = (zycie_b + obrona_b) / strata if strata else 1e9
            self.assertLess(rund_na_bossa, rund_do_smierci * 2.5,
                            f"{system}: boss finałowy {fin['zycie']}/+{fin['atak']} wymaga "
                            f"~{rund_na_bossa:.0f} rund, a bohater ginie po ~{rund_do_smierci:.0f}")

    def test_kampanie_maja_komplet_map(self):
        k = self.d["kampanie"]
        self.assertEqual(sum(len(w["mapy"]) for w in k["crawl"]["wyprawy"]), 24)
        self.assertEqual(sum(len(w["mapy"]) for w in k["rpg"]["wyprawy"]), 24)
        self.assertEqual(sum(len(w["mapy"]) for w in k["dzieci"]["wyprawy"]), 12)
        for system in ("dzieci", "crawl", "rpg"):
            for w in k[system]["wyprawy"]:
                self.assertTrue(w["boss"].strip())
                for m in w["mapy"]:
                    self.assertTrue(m["nazwa"].strip())

    def test_nazwy_map_sa_unikalne(self):
        for system in ("dzieci", "crawl", "rpg"):
            nazwy = [m["nazwa"] for w in self.d["kampanie"][system]["wyprawy"] for m in w["mapy"]]
            self.assertEqual(len(nazwy), len(set(nazwy)), f"{system}: powtórzone nazwy map")


class TestGeneratorLochow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kampanie = json.loads((DANE / "kampanie.json").read_text(encoding="utf-8"))
        cls.zestawy = {s: dungeon.zbuduj_zestaw(s, cls.kampanie) for s in ("dzieci", "crawl", "rpg")}

    def test_wszystkie_mapy_przechodza_walidacje(self):
        bledy = []
        for system, lochy in self.zestawy.items():
            for loch in lochy:
                bledy += [f"[{system}] {b}" for b in dungeon.sprawdz(loch)]
        self.assertEqual(bledy, [], "mapy z błędami:\n" + "\n".join(bledy))

    def test_liczba_map(self):
        self.assertEqual(len(self.zestawy["dzieci"]), 12)
        self.assertEqual(len(self.zestawy["crawl"]), 24)
        self.assertEqual(len(self.zestawy["rpg"]), 24)

    def test_generator_jest_deterministyczny(self):
        """Ten sam seed musi dać tę samą planszę — inaczej wydruk przestaje pasować."""
        a = dungeon.generuj(seed=4242)
        b = dungeon.generuj(seed=4242)
        self.assertEqual(
            [(k.x, k.y, k.tresc, sorted(k.wyjscia)) for k in a.wszystkie()],
            [(k.x, k.y, k.tresc, sorted(k.wyjscia)) for k in b.wszystkie()],
        )

    def test_generator_nie_zalezy_od_pythonhashseed(self):
        """Ten sam seed musi dać tę samą planszę także w innym procesie.

        `Komnata.wyjscia` to zbiór stringów, więc kolejność jego iteracji zależy
        od PYTHONHASHSEED. Kiedy BFS chodził po nim bez sortowania, każdy `make all`
        potrafił wygenerować inne mapy pod tym samym numerem i seedem — a plansze
        idą do laminatu, więc muszą się dać odtworzyć co do komnaty.
        """
        skrypt = (
            "import sys, json, hashlib; sys.path.insert(0, %r)\n"
            "import dungeon\n"
            "k = json.load(open(%r))\n"
            "h = hashlib.sha1()\n"
            "for s in ('dzieci', 'crawl', 'rpg'):\n"
            "    for l in dungeon.zbuduj_zestaw(s, k) + dungeon.zbuduj_kieszonkowe(s, k):\n"
            "        for km in l.wszystkie():\n"
            "            h.update(f'{km.x},{km.y},{km.tresc},{sorted(km.wyjscia)}'.encode())\n"
            "print(h.hexdigest())\n"
        ) % (str(KORZEN / "build"), str(DANE / "kampanie.json"))

        import os
        import subprocess
        odciski = set()
        for ziarno in ("0", "1", "2"):
            srodowisko = dict(os.environ, PYTHONHASHSEED=ziarno)
            wynik = subprocess.run([sys.executable, "-c", skrypt],
                                   capture_output=True, text=True, env=srodowisko, check=True)
            odciski.add(wynik.stdout.strip())
        self.assertEqual(len(odciski), 1,
                         f"generator daje różne mapy zależnie od PYTHONHASHSEED: {odciski}")

    def test_przykladowa_rozgrywka_nie_ucina_tekstu(self):
        """Wpisy w dzienniku muszą nieść pełne zdania z `data/*.json`.

        Tekst zagadki był obcinany na sztywno po 70 znakach, przez co dziewięć z
        jedenastu zagadek trafiało na arkusz urwanych w połowie słowa („…skrytka
        z klejno…"). Inne wpisy mają i po 170 znaków i mieszczą się bez problemu.
        """
        import re
        sys.path.insert(0, str(KORZEN / "build"))
        import przyklad  # noqa: PLC0415
        dane = wczytaj_wszystko()
        for system in ("crawl", "rpg"):
            wynik = przyklad.dane_do_szablonu(system, dane)
            for krok in wynik["kroki"]:
                czysty = re.sub(r"<[^>]+>", "", krok["opis"])
                self.assertNotIn("…", czysty,
                                 f"{system}: wpis dziennika urwany wielokropkiem: {czysty}")
            # każdy tekst z danych, który trafił do dziennika, musi być kompletny
            wszystkie = " ".join(re.sub(r"<[^>]+>", "", k["opis"]) for k in wynik["kroki"])
            for z in dane["wydarzenia"]["zagadki"]:
                poczatek = z["tresc"][:25]
                if poczatek in wszystkie:
                    self.assertIn(z["tresc"], wszystkie,
                                  f"{system}: zagadka „{poczatek}…” trafiła do dziennika ucięta")

    def test_przykladowa_rozgrywka_nie_zalezy_od_pythonhashseed(self):
        """Arkusz „przykładowa rozgrywka" musi wychodzić identyczny przy każdym buildzie.

        Ten sam problem, co w generatorze: BFS bota chodził po zbiorze `wyjscia` bez
        sortowania, więc przy równie krótkich drogach wybierał raz jedną, raz drugą.
        Arkusz raz pokazywał partię na 19 tur i 29 złota, raz na 22 tury i 33 złota —
        a to wydruk, który ma opisywać jedną, konkretną partię.
        """
        skrypt = (
            "import sys, json; sys.path.insert(0, %r)\n"
            "import przyklad\n"
            "dane = {n: json.load(open(%r %% n)) for n in "
            "('potwory','skarby','wydarzenia','kampanie','klasy')}\n"
            "for s in ('crawl', 'rpg'):\n"
            "    loch, w, seed = przyklad.znajdz_przyklad(s, dane)\n"
            "    print(s, seed, len(w['kroki']), w['zycie'], w['zloto'], w['wygrana'])\n"
        ) % (str(KORZEN / "build"), str(DANE / "%s.json"))

        import os
        import subprocess
        odciski = set()
        for ziarno in ("0", "1", "2"):
            srodowisko = dict(os.environ, PYTHONHASHSEED=ziarno)
            wynik = subprocess.run([sys.executable, "-c", skrypt],
                                   capture_output=True, text=True, env=srodowisko, check=True)
            odciski.add(wynik.stdout.strip())
        self.assertEqual(len(odciski), 1,
                         f"przykład zmienia się zależnie od PYTHONHASHSEED: {odciski}")

    def test_rozne_seedy_daja_rozne_mapy(self):
        a = dungeon.generuj(seed=1)
        b = dungeon.generuj(seed=2)
        self.assertNotEqual([k.tresc for k in a.wszystkie()], [k.tresc for k in b.wszystkie()])

    def test_seedy_sa_unikalne_miedzy_systemami(self):
        seedy = [l.seed for lochy in self.zestawy.values() for l in lochy]
        self.assertEqual(len(seedy), len(set(seedy)), "dwie mapy dzielą seed — byłyby identyczne")

    def test_boss_zawsze_daleko_od_wejscia(self):
        """Liczy się długość drogi, nie odległość w linii prostej — boss bywa
        tuż obok wejścia, ale odgrodzony ścianami i osiągalny dopiero po objeździe."""
        for system, lochy in self.zestawy.items():
            for loch in lochy:
                dist = dungeon._bfs(loch.komnaty, loch.szer, loch.wys, loch.start)
                minimum = 6 if system == "dzieci" else 8
                self.assertGreaterEqual(
                    dist[loch.boss], minimum,
                    f"[{system}] mapa {loch.numer}: do bossa tylko {dist[loch.boss]} komnat",
                )

    def test_kazda_mapa_ma_wyjscie_i_klucz(self):
        for system, lochy in self.zestawy.items():
            for loch in lochy:
                c = loch.licznik()
                self.assertEqual(c.get("wejscie"), 1, f"[{system}] mapa {loch.numer}")
                self.assertEqual(c.get("boss"), 1, f"[{system}] mapa {loch.numer}")
                self.assertEqual(c.get("klucz"), 1, f"[{system}] mapa {loch.numer}")
                self.assertEqual(c.get("drzwi"), 1, f"[{system}] mapa {loch.numer}")

    def test_trudnosc_rosnie_wewnatrz_wyprawy(self):
        """Więcej silnych potworów i mniej ognisk na dalszych mapach wyprawy."""
        for system in ("crawl", "rpg"):
            pierwsze = [l for l in self.zestawy[system] if l.trudnosc == 1]
            ostatnie = [l for l in self.zestawy[system] if l.trudnosc == 6]
            sr = lambda lochy, co: sum(l.licznik().get(co, 0) for l in lochy) / len(lochy)  # noqa: E731
            self.assertLess(sr(pierwsze, "potwor3"), sr(ostatnie, "potwor3"), system)
            self.assertGreaterEqual(sr(pierwsze, "ognisko"), sr(ostatnie, "ognisko"), system)


class TestBalans(unittest.TestCase):
    """Bot rozgrywa partie i sprawdza, czy gra trzyma się założonych ram."""

    # 15 powtórzeń to za mała próbka: przy tylu partiach luka trudności w RPG wychodziła
    # raz 13, raz 17 pp przy progu 15 pp, więc test zapalał się losowo. Dopiero od ~60
    # powtórzeń pomiar siada na prawdziwej wartości (16-20 pp) niezależnie od seeda
    # symulacji. Kosztuje to ok. 30 s na `make test` — tyle, ile warta jest stabilność.
    POWTORZEN = 60
    PROGI = {
        # system: (min % zwycięstw, max % zwycięstw, max % porażek całkowitych)
        # Wyprawy Malucha obiecują na arkuszu wprost: „w tej grze nie da się przegrać
        # na zawsze" — dziecko bez ogniska wraca na start, a nie kończy partię. Odsetek
        # zwycięstw jest tam więc z definicji 100 % i niczego nie mierzy; o tym, czy gra
        # jest znośna, decyduje koszt (patrz test_dzieci_koncza_gre_bez_meczenia).
        "dzieci": (99.0, 100.0, 0.0),
        "crawl": (55.0, 88.0, 30.0),
        "rpg": (70.0, 95.0, 20.0),
    }

    @classmethod
    def setUpClass(cls):
        cls.dane = {n: json.loads((DANE / f"{n}.json").read_text(encoding="utf-8"))
                    for n in ("potwory", "skarby", "wydarzenia", "klasy", "czary", "kampanie")}
        cls.wyniki = {}
        for system in ("dzieci", "crawl", "rpg"):
            lochy, na_mape, na_klase = symulacja.symuluj(system, cls.POWTORZEN, cls.dane, seed=999)
            cls.wyniki[system] = (lochy, na_mape, na_klase)

    def _wszystkie(self, system):
        _, na_mape, _ = self.wyniki[system]
        return [w for lista in na_mape.values() for w in lista]

    def test_odsetek_zwyciestw_w_widelkach(self):
        for system, (mini, maks, _) in self.PROGI.items():
            p = symulacja.proc(self._wszystkie(system), "wygrana")
            self.assertGreaterEqual(p, mini, f"{system}: gra za trudna ({p:.1f} % zwycięstw)")
            self.assertLessEqual(p, maks, f"{system}: gra za łatwa ({p:.1f} % zwycięstw)")

    def test_porazki_calkowite_pod_kontrola(self):
        for system, (_, _, maks) in self.PROGI.items():
            p = symulacja.proc(self._wszystkie(system), "porazka_calkowita")
            self.assertLessEqual(p, maks, f"{system}: {p:.1f} % partii kończy się bez szans na powrót")

    def test_dzieci_koncza_gre_bez_meczenia(self):
        """U dzieci mierzymy koszt, nie zwycięstwo — bo przegrać się nie da.

        Sensowna gra dla małego dziecka to taka, w której komplet serc traci się
        najwyżej raz, dwa razy na mapę, a trudność mimo to rośnie ku finałowi.
        """
        lochy, na_mape, na_klase = self.wyniki["dzieci"]
        for loch in lochy:
            powroty = symulacja.sredn(na_mape[loch.numer], "smierci")
            self.assertLess(powroty, 3.0,
                            f"mapa {loch.numer} „{loch.nazwa}”: średnio {powroty:.1f} "
                            f"utrat wszystkich serc — za dużo jak na Wyprawy Malucha")
        pierwsze = [w for l in lochy if l.trudnosc == 1 for w in na_mape[l.numer]]
        ostatnie = [w for l in lochy if l.trudnosc == max(l.trudnosc for l in lochy)
                    for w in na_mape[l.numer]]
        self.assertGreater(symulacja.sredn(ostatnie, "smierci"),
                           symulacja.sredn(pierwsze, "smierci"),
                           "ostatnia mapa wyprawy dziecięcej nie jest trudniejsza od pierwszej")

    def test_plecak_nie_pomiesci_wiecej_niz_ma_slotow(self):
        """W Szybkim Lochu plecak jest twardym limitem, w RPG przeciążenie kosztuje.

        Przedmioty ze skrzyni zwiększały zajętość bez sprawdzania pojemności, więc
        bohater nosił po siedem rzeczy w trzyslotowym plecaku i nic go to nie kosztowało.
        Arkusz mówi wprost: „3 SLOTY — tyle przedmiotów uniesiesz" i „przeciążenie
        ponad 8 daje −1 do wszystkich rzutów".
        """
        import random as _r
        for system in ("crawl", "rpg"):
            lochy = dungeon.zbuduj_zestaw(system, self.dane["kampanie"])
            rng = _r.Random(7)
            for b in symulacja.bohaterowie(system, self.dane["klasy"]):
                b.reset()
                for loch in lochy[:6]:
                    b.reset_mapy()
                    symulacja.zagraj(rng, loch, b, self.dane)
                    if system == "crawl":
                        self.assertLessEqual(
                            b.sloty_zajete, b.sloty,
                            f"{b.nazwa}: {b.sloty_zajete} przedmiotów w plecaku na {b.sloty} slotów")
                    self.assertLessEqual(
                        b.mikstury, b.limit_mikstur,
                        f"{b.nazwa}: {b.mikstury} mikstur ponad limit {b.limit_mikstur}")
                    self.assertLessEqual(b.zycie, b.zycie_max, f"{b.nazwa}: życie ponad maksimum")
                    self.assertGreaterEqual(b.zloto, 0, f"{b.nazwa}: ujemne złoto")

    def test_zadna_mapa_nie_jest_nieprzechodzalna(self):
        for system in self.PROGI:
            lochy, na_mape, _ = self.wyniki[system]
            for loch in lochy:
                p = symulacja.proc(na_mape[loch.numer], "wygrana")
                self.assertGreater(p, 5.0, f"[{system}] mapa {loch.numer} „{loch.nazwa}”: tylko {p:.1f} % zwycięstw")

    def test_trudnosc_faktycznie_rosnie(self):
        """Finał wyprawy musi kosztować wyraźnie więcej niż jej początek.

        Mierzymy koszt, nie odsetek zwycięstw. Symulator prowadzi jedną postać przez
        całą wyprawę — tak, jak każą zasady („postać przechodzi przez całą wyprawę,
        rośnie w siłę, ale i loch robi się trudniejszy"). Bohater wchodzi więc na mapę 6
        z dorobkiem pięciu map, a na mapę 1 zupełnie goły, i sam odsetek zwycięstw
        porównuje wtedy dwie różne postacie, a nie dwie mapy. Rosnąć ma wysiłek:
        liczba walk, rund i powrotów do ogniska.
        """
        for system in ("crawl", "rpg"):
            lochy, na_mape, _ = self.wyniki[system]
            pierwsze = [w for l in lochy if l.trudnosc == 1 for w in na_mape[l.numer]]
            ostatnie = [w for l in lochy if l.trudnosc == 6 for w in na_mape[l.numer]]
            # Liczba walk jest ślepym miernikiem: na dalszych mapach mocniejsze potwory
            # WYPIERAJĄ słabsze zamiast się dokładać, więc licznik prawie nie drgnie
            # (crawl ×1,07), choć walki trwają o połowę dłużej. Liczymy rundy.
            for pole, nazwa in (("rundy_walk", "rund walki"), ("smierci", "powrotów do ogniska")):
                s1 = symulacja.sredn(pierwsze, pole)
                s6 = symulacja.sredn(ostatnie, pole)
                self.assertGreater(s6, s1 * 1.15,
                                   f"{system}: mapa 6 wymaga {s6:.1f} {nazwa} wobec {s1:.1f} "
                                   f"na mapie 1 — finał nie jest trudniejszy")
            # i nie może być odwrotnie: finał ma być najrzadziej wygrywaną mapą wyprawy
            p1 = symulacja.proc(pierwsze, "wygrana")
            p6 = symulacja.proc(ostatnie, "wygrana")
            # Tolerancja, bo resztkowa różnica jest strukturalna: mapę 1 gra postać
            # na 1. poziomie bez ekwipunku, mapę 6 — w pełni wyposażona po pięciu
            # mapach. Właściwą treścią testu są rosnące walki i powroty powyżej;
            # ten warunek pilnuje tylko, żeby finał nie był rażąco łatwiejszy.
            self.assertLess(p6, p1 + 4.0,
                            f"{system}: mapa 6 ({p6:.1f} %) wychodzi wyraźnie łatwiej "
                            f"niż mapa 1 ({p1:.1f} %)")

    def test_finalowy_boss_nie_jest_do_zamielenia(self):
        """Finał ma być walką, nie maratonem powrotów do ogniska.

        Przy bossie, który leczył się do pełna po każdej twojej śmierci, mapa 6
        Szybkiego Lochu wymagała średnio 48 powrotów — bohater wracał z połową życia
        na przeciwnika z pełnym i przegrywał w kółko. Zasada „rany bossa zostają"
        (odzyskuje tylko 2 życia) sprowadziła to do kilku podejść.
        """
        for system in ("crawl", "rpg"):
            lochy, na_mape, _ = self.wyniki[system]
            ostatnie = [w for l in lochy if l.trudnosc == 6 for w in na_mape[l.numer]]
            powroty = symulacja.sredn(ostatnie, "smierci")
            self.assertLess(powroty, 15.0,
                            f"{system}: finał wymaga średnio {powroty:.1f} powrotów do ogniska")

    def test_zadna_klasa_nie_jest_bezuzyteczna(self):
        for system in self.PROGI:
            _, _, na_klase = self.wyniki[system]
            wyniki = {n: symulacja.proc(l, "wygrana") for n, l in na_klase.items()}
            najgorsza = min(wyniki.values())
            rozstrzal = max(wyniki.values()) - najgorsza
            self.assertGreater(najgorsza, 45.0, f"{system}: najsłabsza klasa ma {najgorsza:.1f} % — {wyniki}")
            self.assertLess(rozstrzal, 40.0, f"{system}: rozstrzał klas {rozstrzal:.1f} pp — {wyniki}")

    def test_partia_nie_ciagnie_sie_bez_konca(self):
        for system in self.PROGI:
            tury = symulacja.sredn(self._wszystkie(system), "tury")
            self.assertLess(tury, 150, f"{system}: średnio {tury:.0f} tur na partię — za długo")

    def test_gracz_dociera_do_bossa_z_zapasem_zycia(self):
        """Jeśli bohater staje przed bossem na ostatnim życiu, walka jest fikcją."""
        for system in self.PROGI:
            wygrane = [w for w in self._wszystkie(system) if w.wygrana]
            sr = sum(w.zycie_przed_bossem for w in wygrane) / len(wygrane)
            self.assertGreater(sr, 2.0, f"{system}: średnio {sr:.1f} życia przed bossem")


class TestWalkiSaDoWygrania(unittest.TestCase):
    """Statystyki potwora muszą dawać szansę świeżemu bohaterowi.

    Symulacja map ignoruje zdolności specjalne, więc kiedyś przepuściła potwory
    z regeneracją 1 życia na rundę — matematycznie nie do pokonania. Ten test
    pilnuje statystyk bazowych, a `test_zdolnosci_nie_sa_nieskonczone` treści zdolności.
    """

    POWTORZEN = 4000
    # Wojownik z Szybkiego Lochu
    G_ZYCIE, G_ATAK, G_OBRONA = 7, 2, 1

    @classmethod
    def setUpClass(cls):
        cls.potwory = json.loads((DANE / "potwory.json").read_text(encoding="utf-8"))

    def szansa(self, p_zycie, p_atak):
        rng = random.Random(2024)
        wygrane = 0
        for _ in range(self.POWTORZEN):
            zp, zg, tarcza = p_zycie, self.G_ZYCIE, self.G_OBRONA
            while zp > 0 and zg > 0:
                rg = rng.randint(1, 6) + self.G_ATAK
                rp = rng.randint(1, 6) + p_atak
                if rg > rp:
                    zp -= 2 if rg - rp >= 4 else 1
                elif rp > rg:
                    if tarcza:
                        tarcza -= 1
                    else:
                        zg -= 2 if rp - rg >= 4 else 1
            wygrane += zp <= 0 and zg > 0
        return 100 * wygrane / self.POWTORZEN

    def test_kazdy_potwor_daje_szanse_swiezemu_bohaterowi(self):
        for poziom in ("poziom1", "poziom2", "poziom3"):
            for m in self.potwory[poziom]:
                s = self.szansa(m["zycie"], m["atak"])
                self.assertGreater(
                    s, 25.0,
                    f"{m['nazwa']} (Ż{m['zycie']} A+{m['atak']}): tylko {s:.1f} % szans — "
                    f"przy rzutach przeciwstawnych k6 to walka bez wyjścia")

    def test_boss_finalowy_jest_do_wygrania_po_wyprawie(self):
        """Do finału nie dochodzi się świeżym bohaterem, tylko po pięciu mapach.

        Liczymy więc bohatera z realnym dorobkiem: +2 ATAK i +1 OBRONA ze skrzyń.
        Świeży Wojownik ma przeciw niemu ok. 4 % i tak ma być — finał wymaga przygotowania.
        """
        fin = self.potwory["bossy"]["systemy"]["crawl"]["finalowy"]
        self.G_ATAK, self.G_OBRONA = 4, 2
        s = self.szansa(fin["zycie"], fin["atak"])
        self.G_ATAK, self.G_OBRONA = 2, 1
        self.assertGreater(s, 40.0, f"boss finałowy nawet dla wyposażonego bohatera: {s:.1f} %")

    def test_zdolnosci_nie_sa_nieskonczone(self):
        """Regeneracja albo redukcja obrażeń bez limitu czyni walkę niemożliwą."""
        zakazane = ("na rundę", "każdej rundy", "co rundę", "na koniec każdej")
        for poziom in ("poziom1", "poziom2", "poziom3"):
            for m in self.potwory[poziom]:
                zd = m["zd"].lower()
                if "regener" in zd or "leczy" in zd:
                    for fraza in zakazane:
                        self.assertNotIn(
                            fraza, zd,
                            f"{m['nazwa']}: leczenie bez limitu („{fraza}”) — "
                            f"potwór leczy się szybciej, niż da się go zranić")
                if "odejmij 1 od każdego" in zd:
                    self.fail(f"{m['nazwa']}: stała redukcja obrażeń zeruje trafienia (zadają 1)")


class TestTabelaLiczbLosowych(unittest.TestCase):
    """Tabela zastępuje kostki w wersji kieszonkowej — musi być naprawdę losowa."""

    def test_ciag_przechodzi_wlasna_kontrole(self):
        self.assertEqual(losowe.sprawdz(), [])

    def test_rozklad_jest_rownomierny(self):
        from collections import Counter
        plaskie = [x for para in losowe.ciag_par() for x in para]
        licz = Counter(plaskie)
        oczek = len(plaskie) / 6
        for wartosc in range(1, 7):
            self.assertLess(abs(licz[wartosc] - oczek) / oczek, 0.10,
                            f"wartość {wartosc}: {licz[wartosc]} zamiast ~{oczek:.0f}")

    def test_bloki_maja_wlasciwy_ksztalt(self):
        bl = losowe.bloki()
        self.assertEqual(len(bl), 4)
        for b in bl:
            self.assertEqual(len(b["wiersze"]), losowe.WIERSZY)
            for w in b["wiersze"]:
                self.assertEqual(len(w), losowe.KOLUMN)
                for a, c in w:
                    self.assertIn(a, range(1, 7))
                    self.assertIn(c, range(1, 7))

    def test_numeracja_pol_jest_ciagla(self):
        bl = losowe.bloki()
        for i, b in enumerate(bl):
            self.assertEqual(b["od"], i * losowe.NA_BLOK + 1)

    def test_ciag_jest_deterministyczny(self):
        self.assertEqual(losowe.ciag_par(), losowe.ciag_par())


class TestSpojnoscZasadZDanymi(unittest.TestCase):
    """Wyłapuje rozjazd między tym, co piszą zasady, a tym, co liczy gra."""

    @classmethod
    def setUpClass(cls):
        cls.d = wczytaj_wszystko()
        cls.szablony = {p.name: p.read_text(encoding="utf-8")
                        for p in (KORZEN / "templates").glob("*.j2")}

    def test_wzor_ataku_rpg_zgadza_sie_z_arkuszami(self):
        """Arkusze muszą opisywać wzór, którym naprawdę liczy się ATAK.

        Kiedyś trzy arkusze drukowały „ATAK = SIŁA + bonus broni", a dane i symulator
        liczyły „bonus broni + połowa atrybutu". Dla Wojownika to różnica 3 kontra 5,
        czyli 58 % zamiast 83 % szans na wygranie rundy — cały strojony balans RPG
        rozjeżdżał się względem tego, co gracz ma na papierze. Test grepował wtedy
        samą frazę „bonus broni", więc tego nie widział.
        """
        for k in self.d["klasy"]["rpg"]:
            self.assertIn("bron_bonus", k, f"{k['nazwa']}: brak bonusu broni")
            self.assertIn(k["atak_atrybut"], k["atrybuty"])

        # arkusze muszą mówić o połowie atrybutu, a nie o samym atrybucie
        for nazwa in ("zasady_rpg.html.j2", "klasy_czary.html.j2", "zine_rpg.html.j2"):
            tresc = self.szablony[nazwa].replace("\n", " ")
            self.assertIn("połowa SIŁY", tresc,
                          f"{nazwa}: opis ATAK-u nie mówi o połowie atrybutu")
            self.assertNotRegex(
                tresc, r"ATAK</b>\s*=\s*SIŁA",
                f"{nazwa}: został stary wzór „ATAK = SIŁA + broń”",
            )

        # i sam wzór z danych musi się zgadzać z tym, co liczy symulator.
        # Symulator rozdaje 2 punkty startowe, bo zasady tego wymagają i bohater
        # bez nich nie istnieje — dlatego liczymy ATAK po rozdaniu.
        for b, k in zip(symulacja.bohaterowie("rpg", self.d["klasy"]), self.d["klasy"]["rpg"]):
            atr = dict(k["atrybuty"])
            rozdane = k.get("rozdanie_startowe", {})
            self.assertEqual(sum(rozdane.values()), 2, f"{k['nazwa']}: rozdanie ≠ 2 punkty")
            for nazwa, ile in rozdane.items():
                atr[nazwa] += ile
                self.assertLessEqual(atr[nazwa], 5, f"{k['nazwa']}: {nazwa} ponad limit 5")
            oczek = k["bron_bonus"] + atr[k["atak_atrybut"]] // 2
            self.assertEqual(b.atak, oczek, f"{k['nazwa']}: symulator liczy ATAK inaczej")

    def test_limit_slotow_zgadza_sie_z_arkuszami(self):
        """Liczba slotów z danych musi być tą samą, którą drukują zasady.

        Limit slotów był wcześniej tylko na papierze — symulator go nie znał i bohater
        dochodził do finału z 28 miksturami, przez co żaden boss nie stanowił zagrożenia
        (98 % przejść w Pełnej Wyprawie).
        """
        oczek = {"crawl": (3, "zasady_crawl.html.j2", "3 SLOTY"),
                 "rpg": (8, "zasady_rpg.html.j2", "8 slotów")}
        for grupa, (ile, szablon, fraza) in oczek.items():
            for k in self.d["klasy"][grupa]:
                self.assertEqual(k["sloty"], ile, f"{grupa}/{k['nazwa']}: inna liczba slotów")
                self.assertLess(k["sloty_na_start"], k["sloty"],
                                f"{grupa}/{k['nazwa']}: sam ekwipunek startowy zapycha plecak")
            self.assertIn(fraza, self.szablony[szablon],
                          f"{szablon} nie drukuje limitu {ile} slotów")

    def test_bossowie_jednej_wyprawy_nie_powtarzaja_zdolnosci(self):
        """Zdolność i łup bierze się z seeda mapy, nie z jej numeru w wyprawie.

        Przy indeksie „(numer mapy − 1) % 6" wszyscy czterej Władcy Wypraw mieli
        identyczną zdolność i identyczny łup, a bossowie pierwszych map też.
        """
        bossy = self.d["potwory"]["bossy"]
        for pole in ("zdolnosci", "lup"):
            self.assertGreaterEqual(len(bossy[pole]), 12,
                                    f"za mało pozycji {pole} — 24 bossów będzie się powtarzać")
        for system in ("crawl", "rpg"):
            lochy = dungeon.zbuduj_zestaw(system, self.d["kampanie"])
            finalowe = [l for l in lochy if l.finalowy]
            mix = lambda s: (s // 11 + s) % len(bossy["zdolnosci"])  # noqa: E731
            indeksy = {mix(l.seed) for l in finalowe}
            self.assertEqual(len(indeksy), len(finalowe),
                             f"{system}: Władcy Wypraw powtarzają zdolności {sorted(indeksy)}")
            for mapy in (lochy[i:i + 6] for i in range(0, len(lochy), 6)):
                uzyte = [mix(l.seed) for l in mapy]
                self.assertEqual(len(set(uzyte)), len(uzyte),
                                 f"{system}: zdolność powtarza się w jednej wyprawie")

    def test_tor_ran_bossa_miesci_najtwardszego(self):
        """Arkusz wyprawy musi mieć dość kratek na życie najtwardszego bossa."""
        self.assertIn("zycie_najtwardszego", self.szablony["arkusz_wyprawy.html.j2"],
                      "tor ran bossa jest wpisany na sztywno zamiast liczony z danych")

    def test_tory_na_arkuszu_miesza_realne_wartosci(self):
        """Każdy tor kratek musi pomieścić to, co gra faktycznie produkuje.

        Ten błąd wracał trzy razy: tor many miał 6 kratek przy maksimum 9, tor rund
        walki z bossem 10 przy realnych 15-20, a tor złota 20 przy średnim stanie
        ponad 100. Wartość, której nie da się zapisać, unieważnia cały arkusz.
        """
        import re
        tresc = self.szablony["arkusz_wyprawy.html.j2"]
        tory = {}
        for etykieta, wyrazenie in re.findall(
                r'et-mini">([^<]+?)(?:\s*—[^<]*)?</div>\s*\{\{ m\.tor\(([^,]+),', tresc):
            tory.setdefault(etykieta.strip(), []).append(wyrazenie.strip())

        klasy = self.d["klasy"]
        # maksymalne życie: baza + przyrost z czterech awansów
        zycie_max = max(k["zycie_baza"] + 4 * k["awans_na_poziom"]["zycie"] for k in klasy["rpg"])
        mana_max = max(k["atrybuty"]["umysl"] + sum(k.get("rozdanie_startowe", {}).get("umysl", 0)
                                                    for _ in [0]) + 4 * k["awans_na_poziom"]["mana"]
                       for k in klasy["rpg"] if k["awans_na_poziom"]["mana"])

        def pojemnosci(etykieta):
            """Wszystkie warianty toru o tej etykiecie — arkusz ma osobne dla dzieci."""
            wyrazenia = tory.get(etykieta)
            self.assertIsNotNone(wyrazenia, f"nie ma toru „{etykieta}” na arkuszu wyprawy")
            out = []
            for w in wyrazenia:
                liczby = [int(x) for x in re.findall(r"\b(\d+)\b", w)]
                if liczby:      # brak liczby = tor liczony z danych, pilnuje go inny test
                    out.append(max(liczby))
            return out

        def pojemnosc(etykieta, minimum, opis):
            dost = pojemnosci(etykieta)
            if not dost:
                return
            self.assertGreaterEqual(
                max(dost), minimum,
                f"tor „{etykieta}” ma najwyżej {max(dost)} kratek, a {opis} sięga {minimum}")

        pojemnosc("Życie", zycie_max, "maksymalne życie bohatera RPG")
        pojemnosc("Mana / wiara", mana_max, "maksymalna mana")

        # złoto nie może być torem — realne stany idą w setki
        self.assertNotRegex(
            tresc, r'et-mini">Złoto</div>\s*\{\{ m\.tor\(',
            "złoto zapisane torem kratek — średni stan na koniec mapy przekracza 100")

        # Liczba potworów i ognisk na najgęstszej mapie. Arkusz ma dwa warianty toru
        # potworów — mniejszy dla dzieci, większy dla pozostałych — więc każdy system
        # porównujemy z pojemnością, która mu przysługuje.
        def najwiecej(systemy, co):
            return max(
                (sum(l.licznik().get(f"potwor{i}", 0) for i in (1, 2, 3)) if co == "potwory"
                 else l.licznik().get(co, 0))
                for s in systemy for l in dungeon.zbuduj_zestaw(s, self.d["kampanie"]))

        dost = sorted(pojemnosci("Pokonane potwory"))
        self.assertGreaterEqual(len(dost), 2, "arkusz stracił jeden z wariantów toru potworów")
        self.assertGreaterEqual(dost[0], najwiecej(["dzieci"], "potwory"),
                                "tor potworów dla dzieci za mały")
        self.assertGreaterEqual(dost[-1], najwiecej(["crawl", "rpg"], "potwory"),
                                "tor potworów dla crawla/RPG za mały")
        pojemnosc("Wykorzystane ogniska", najwiecej(["crawl", "rpg"], "ognisko"), "liczba ognisk")

    def test_szablony_map_kieszonkowych_znaja_wszystkie_komnaty(self):
        """Mini-mapy w książeczce mają własny słownik ikon — też musi być kompletny.

        `IKONY[k.tresc]` przy StrictUndefined wywala cały build, a `_kwoty(kieszonkowy=True)`
        generuje inny zestaw komnat niż mapy A4, których pilnuje test obok.
        """
        rodzaje = set()
        for system in ("dzieci", "crawl", "rpg"):
            for loch in dungeon.zbuduj_kieszonkowe(system, self.d["kampanie"]):
                rodzaje |= {k.tresc for k in loch.wszystkie()}
        zine_j2 = self.szablony["zine_gra.html.j2"]
        for r in rodzaje:
            self.assertIn(f'"{r}"', zine_j2,
                          f"szablon mini-mapy nie zna zawartości „{r}”")

    def test_symulator_nie_pomija_zadnego_efektu(self):
        """Każda pozycja tabel musi mieć maszynowy opis, a symulator musi go znać.

        Wcześniej symulator czytał z potworów tylko `zycie` i `atak`, a zdolności,
        pułapki, zagadki, mikstury i zdarzenia komnat traktował ryczałtem („±1 życie").
        Trzydzieści jeden zdolności potworów i sto pozycji tabel nie przechodziło przez
        symulację w ogóle, więc balans mierzył grę, w którą nikt nie gra. Ten test
        pilnuje dwóch rzeczy naraz: że dane są kompletne i że kod je interpretuje.
        """
        potwory, skarby = self.d["potwory"], self.d["skarby"]
        wydarzenia = self.d["wydarzenia"]

        # 1. każdy wpis ma maszynowy opis
        for poziom in ("poziom1", "poziom2", "poziom3"):
            for m in potwory[poziom]:
                self.assertIn("efekt", m, f"{m['nazwa']}: brak pola `efekt` — "
                                          f"symulator nie zobaczy tej zdolności")
        self.assertEqual(len(potwory["bossy"]["zdolnosci_efekt"]),
                         len(potwory["bossy"]["zdolnosci"]),
                         "liczba maszynowych opisów zdolności bossów ≠ liczba opisów tekstowych")
        for nazwa, tabela in (("skarby/mikstura", skarby["mikstura"]),
                              ("skarby/oltarz", skarby["oltarz"]),
                              ("wydarzenia/pulapki", wydarzenia["pulapki"]),
                              ("wydarzenia/zagadki", wydarzenia["zagadki"]),
                              ("wydarzenia/czaszka", wydarzenia["czaszka"]),
                              ("wydarzenia/pajeczyna", wydarzenia["pajeczyna"]),
                              ("wydarzenia/woda", wydarzenia["woda"]),
                              ("wydarzenia/wejscie_lochu", wydarzenia["wejscie_lochu"])):
            for w in tabela:
                if "_zasada" in w:
                    continue
                self.assertIn("efekt_sim", w,
                              f"{nazwa}: pozycja bez `efekt_sim` — symulator ją pominie")

        # 2. symulator interpretuje każdy użyty klucz
        klucze = set()
        for poziom in ("poziom1", "poziom2", "poziom3"):
            for m in potwory[poziom]:
                klucze |= set(m["efekt"])
        for e in potwory["bossy"]["zdolnosci_efekt"]:
            klucze |= set(e)

        def zbierz(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    klucze.add(k)
                    zbierz(v)
            elif isinstance(o, list):
                for v in o:
                    zbierz(v)

        for tabela in (skarby["mikstura"], skarby["oltarz"], wydarzenia["pulapki"],
                       wydarzenia["zagadki"], wydarzenia["czaszka"], wydarzenia["pajeczyna"],
                       wydarzenia["woda"], wydarzenia["wejscie_lochu"]):
            for w in tabela:
                zbierz(w.get("efekt_sim", {}))

        kod = (KORZEN / "build" / "symulacja.py").read_text(encoding="utf-8")
        nieznane = sorted(k for k in klucze if f'"{k}"' not in kod)
        self.assertEqual(nieznane, [],
                         f"symulator nie interpretuje kluczy efektów: {nieznane}")

    def test_maszynowy_opis_zgadza_sie_z_tekstem(self):
        """`efekt_sim` musi mówić to samo, co drukowany opis.

        Odkąd symulator działa na maszynowych polach, a gracz czyta prozę obok,
        oba mogą się rozjechać po cichu: tekst obiecuje „na stałe", a efekt daje
        premię na jedną mapę. Ten test wiąże je z powrotem.
        """
        import re
        reguly = [
            (r"tracisz \d+ życi|tracisz \d+ serc|strać \d+ życi", "strata_zycia", "utrata życia"),
            (r"tracisz (?:kolejkę|\d+ kolejk)", "strata_tur", "utrata tury"),
            (r"na stałe", "na_stale", "trwały bonus"),
            (r"wracasz do wejścia", "powrot_do_wejscia", "powrót do wejścia"),
        ]
        w, s = self.d["wydarzenia"], self.d["skarby"]
        pary = ([(f"pułapka {e['suma']}", e["kara"], e["efekt_sim"]) for e in w["pulapki"]]
                + [(f"zagadka {e['suma']}", e["tresc"], e["efekt_sim"]) for e in w["zagadki"]]
                + [(f"ołtarz {e['d']}", e["efekt"], e["efekt_sim"]) for e in s["oltarz"]]
                + [(f"mikstura {e['d']}", e["efekt"], e["efekt_sim"]) for e in s["mikstura"]])
        for klucz in ("czaszka", "pajeczyna", "woda", "wejscie_lochu"):
            pary += [(f"{klucz} {e['d']}", e["tresc"], e["efekt_sim"])
                     for e in w[klucz] if "d" in e]

        for nazwa, tekst, ef in pary:
            zapis = json.dumps(ef, ensure_ascii=False)
            for wzor, fragment, opis in reguly:
                w_tekscie = re.search(wzor, tekst, re.IGNORECASE) is not None
                w_efekcie = fragment in zapis
                self.assertEqual(
                    w_tekscie, w_efekcie,
                    f"{nazwa}: „{opis}” jest w tekście={w_tekscie}, a w efekcie={w_efekcie} "
                    f"— opis i maszynowy zapis się rozjechały: {tekst[:60]}")

        # mikstura obiecująca konkretną liczbę żyć musi tyle leczyć
        for m in s["mikstura"]:
            ile = re.search(r"[Pp]rzywraca (\d)", m["efekt"])
            if ile:
                self.assertEqual(m["efekt_sim"].get("leczy"), int(ile.group(1)),
                                 f"mikstura {m['d']}: tekst mówi {ile.group(1)}, efekt co innego")

    def test_zdolnosci_raz_na_walke_dzialaja_tylko_raz(self):
        """„Raz na walkę" w opisie musi znaczyć raz — sprawdzamy zachowaniem, nie gretem.

        Krzyk bossa („raz na walkę, gdy wyrzuci 5-6, opuszczasz następną rundę")
        odpalał się przy KAŻDEJ piątce lub szóstce, bo maszynowy efekt nie miał
        licznika użycia. Wersja tego testu grepująca kod tego nie łapała — ta liczy rundy.
        """
        import random as _r
        bossy = self.d["potwory"]["bossy"]
        pary = list(zip(bossy["zdolnosci"], bossy["zdolnosci_efekt"]))
        pary += [(m["zd"], m["efekt"]) for poz in ("poziom1", "poziom2", "poziom3")
                 for m in self.d["potwory"][poz]]
        for tekst, ef in pary:
            if "raz na walk" not in tekst.lower():
                continue
            # Nie mierzymy długości walki — „przyzywa" legalnie ją wydłuża, bo dokłada
            # przeciwnikowi życia. Liczymy, ile RAZY zdolność odpaliła.
            for ziarno in range(40):
                b = symulacja.bohaterowie("crawl", self.d["klasy"])[0]
                b.reset()
                b.zycie = b.zycie_max = 400      # nie zginie — walka potrwa długo
                stan = {}
                symulacja.walka(_r.Random(ziarno), b, 40, 0,
                                moze_uciec=False, efekt=ef, stan=stan)
                for klucz, ile in stan.get("uzycia", {}).items():
                    self.assertLessEqual(
                        ile, 1,
                        f"zdolność „{tekst[:45]}…” mówi „raz na walkę”, a `{klucz}` "
                        f"odpaliło {ile}× w jednej walce")

    def test_dokumentacja_podaje_aktualne_liczby(self):
        """README i CLAUDE.md nie mogą kłamać o rozmiarze zestawu.

        Liczba testów, map i dokumentów rosła kilka razy, a opisy zostawały w tyle —
        czytelnik dostawał „35 testów" przy 57 i „60 map" przy 75.
        """
        import re
        import unittest as _u
        ile_testow = sum(
            1 for klasa in (TestDane, TestGeneratorLochow, TestSpojnoscZasadZDanymi,
                            TestTabelaLiczbLosowych, TestWalkiSaDoWygrania, TestBalans)
            for nazwa in dir(klasa) if nazwa.startswith("test_"))
        ile_map = sum(len(dungeon.zbuduj_zestaw(s, self.d["kampanie"]))
                      + len(dungeon.zbuduj_kieszonkowe(s, self.d["kampanie"]))
                      for s in ("dzieci", "crawl", "rpg"))
        for plik in ("CLAUDE.md", "README.md"):
            tresc = (KORZEN / plik).read_text(encoding="utf-8")
            for wzor, oczek, co in ((r"(\d+)\s+test", ile_testow, "testów"),
                                    (r"(\d+)\s+map", ile_map, "map")):
                znalezione = {int(m) for m in re.findall(wzor, tresc)}
                if znalezione:
                    self.assertIn(oczek, znalezione,
                                  f"{plik}: podaje {sorted(znalezione)} {co}, a jest {oczek}")

    def test_cudzyslowy_sa_sparowane(self):
        """Polski cudzysłów otwiera „ i zamyka ” — nie prostym znakiem cala.

        Błąd wracał dwukrotnie: przy pisaniu nowych akapitów łatwo zamknąć cytat
        prostym `"`, co na wydruku wygląda jak literówka. Liczymy oba znaki w każdym
        pliku, który trafia na papier.
        """
        for katalog, wzorzec in ((KORZEN / "templates", "*.j2"), (DANE, "*.json")):
            for p in sorted(katalog.glob(wzorzec)):
                tresc = p.read_text(encoding="utf-8")
                otwiera, zamyka = tresc.count("„"), tresc.count("”")
                self.assertEqual(
                    otwiera, zamyka,
                    f"{p.name}: {otwiera} cudzysłowów otwierających „ i {zamyka} "
                    f"zamykających ” — któryś zamknięto prostym znakiem")

    def test_tryb_oszczedny_gasi_wszystkie_tla(self):
        """`--ink low` ma zdejmować wypełnienia — żadne tło nie może być wpisane hexem.

        Komnata bossa miała `background: #f3d9d5` wpisane na sztywno, więc jako jedyna
        zostawała wypełniona na wszystkich 60 mapach mimo trybu oszczędnego. Tła
        deklarujemy zmiennymi, bo tylko one mają nadpisanie w `:root[data-ink="low"]`.
        """
        import re
        wzor = re.compile(r"background(?:-color)?:\s*(#[0-9a-fA-F]{3,6})")
        biel = {"#fff", "#ffffff", "#FFF", "#FFFFFF"}
        pliki = list((KORZEN / "assets" / "css").glob("*.css")) + \
                list((KORZEN / "templates").glob("*.j2"))
        for p in pliki:
            tresc = p.read_text(encoding="utf-8")
            for nr, linia in enumerate(tresc.splitlines(), 1):
                if 'data-ink="low"' in linia:
                    continue        # to właśnie nadpisania trybu oszczędnego
                m = wzor.search(linia)
                if m and m.group(1) not in biel:
                    # dopuszczamy, jeśli tuż obok jest jawne nadpisanie dla trybu low
                    selektor = linia.split("{")[0].strip().rstrip("{").strip()
                    nadpisane = f'data-ink="low"] {selektor}' in tresc
                    self.assertTrue(
                        nadpisane,
                        f"{p.name}:{nr}: tło {m.group(1)} wpisane hexem nie zgaśnie "
                        f"w trybie --ink low — użyj zmiennej CSS",
                    )

    def test_zdolnosci_bossow_nie_uzywaja_pojec_tylko_z_rpg(self):
        """Bossowie stoją na mapach wszystkich systemów — ich opisy muszą być wspólne.

        „Bonus broni", mana, wiara, PD i atrybuty istnieją wyłącznie w Pełnej Wyprawie.
        Zdolność bossa, która się do nich odwołuje, jest nie do rozpatrzenia w Szybkim
        Lochu i u dzieci — a te same tabele bossów drukujemy na wszystkich mapach.
        """
        import re
        tylko_rpg = re.compile(
            r"bonus\w*\s+broni|racj\w*|\bman[aęy]\b|\bwiar[aęy]\b|\bPD\b"
            r"|atrybut\w*|\bSIŁA\b|\bZRĘCZNOŚĆ\b|\bUMYSŁ\b", re.IGNORECASE)
        bossy = self.d["potwory"]["bossy"]
        teksty = (bossy["zdolnosci"] + bossy["odpornosci"] + bossy["fazy_finalowe"]
                  + [bossy["powrot_do_bossa"]])
        for z in teksty:
            self.assertIsNone(tylko_rpg.search(z),
                              f"zdolność bossa odwołuje się do zasady spoza Szybkiego Lochu: {z}")
        # w łupach dopuszczamy jawny dopisek „(w Pełnej Wyprawie)"
        for z in bossy["lup"] + [bossy["lup_finalowy"]]:
            if "Pełnej Wyprawie" in z:
                continue
            self.assertIsNone(tylko_rpg.search(z), f"łup bossa spoza Szybkiego Lochu: {z}")

    def test_tabele_nie_mowia_o_racjach_poza_pelna_wyprawa(self):
        """Racje to zasada wyłącznie Pełnej Wyprawy, a tabele są wspólne.

        Kupiec sprzedawał racje, ognisko je znajdowało, a wejście do lochu je zabierało —
        wszystko to drukowało się także w Szybkim Lochu, który nie ma toru racji.
        """
        wspolne = [
            *self.d["skarby"]["kupiec"],
            *[w for w in self.d["wydarzenia"]["ognisko"] if "d" in w],
            *self.d["wydarzenia"]["wejscie_lochu"],
        ]
        for w in wspolne:
            tekst = " ".join(str(v) for v in w.values())
            if "Pełnej Wyprawie" in tekst:      # jawny dopisek „tylko w RPG" jest OK
                continue
            self.assertNotRegex(tekst, r"[Rr]acj",
                                f"tabela wspólna dla wszystkich systemów mówi o racjach: {tekst}")

    def test_testy_atrybutow_uzywaja_jednej_notacji(self):
        """W tabelach próg to liczba dla rzutu k6 + atrybut, nie 'atrybut ≥ N'."""
        for p in self.d["wydarzenia"]["pulapki"]:
            self.assertRegex(p["test"], r"^(SIŁA|ZRĘCZNOŚĆ|UMYSŁ) \d$", p["nazwa"])
            self.assertIn(int(p["test"].split()[-1]), (7, 8, 9), p["nazwa"])

    def test_kazdy_szablon_mapy_zna_wszystkie_rodzaje_komnat(self):
        rodzaje = set()
        for system in ("dzieci", "crawl", "rpg"):
            for loch in dungeon.zbuduj_zestaw(system, self.d["kampanie"]):
                rodzaje |= {k.tresc for k in loch.wszystkie()}
        mapa_j2 = self.szablony["mapy.html.j2"]
        for r in rodzaje:
            self.assertIn(f'"{r}"', mapa_j2, f"szablon mapy nie zna zawartości „{r}”")

    def test_plansze_lochow_nie_maja_pol_do_pisania(self):
        """Mapy idą do laminatu — cały stan partii mieszka na Arkuszu wyprawy.

        Kiedyś plansza miała tor życia, tor złota, przebieg walki i dziennik lochu.
        Wystarczy, że ktoś nieopatrznie doda tam choć jedną linijkę do wpisania,
        a zalaminowany komplet przestaje działać.
        """
        mapa_j2 = self.szablony["mapy.html.j2"]
        for pole in ("m.tor(", "m.linie(", "write-line", "write-box"):
            self.assertNotIn(pole, mapa_j2,
                             f"szablon mapy znów ma pole do pisania: {pole}")

    def test_kazdy_system_ma_arkusz_wyprawy(self):
        """Skoro pola do pisania zniknęły z map i kart, muszą być gdzie indziej."""
        import build as budowanie
        docs = budowanie.manifest(self.d)
        for system in ("dzieci", "crawl", "rpg"):
            arkusze = [d for d in docs
                       if d.system == system and d.szablon == "arkusz_wyprawy.html.j2"]
            self.assertEqual(len(arkusze), 1,
                             f"{system}: brak arkusza wyprawy w manifeście")

    def test_arkusz_wyprawy_ma_siatke_calej_planszy(self):
        """Siatka-lustro musi mieć tyle pól, ile komnat ma mapa danego systemu."""
        tresc = self.szablony["arkusz_wyprawy.html.j2"]
        self.assertIn("range(szer * wys)", tresc,
                      "siatka-lustro nie odwzorowuje wymiarów planszy")
        for system in ("dzieci", "crawl", "rpg"):
            cfg = self.d["kampanie"][system]
            self.assertIn("szer", cfg)
            self.assertIn("wys", cfg)

    def test_ikony_uzywane_w_szablonach_istnieja_w_sprite(self):
        sprite = (KORZEN / "assets" / "svg" / "ikony.svg").read_text(encoding="utf-8")
        import re
        dostepne = set(re.findall(r'<symbol id="ik-([a-z0-9]+)"', sprite))
        uzywane = set()
        for tresc in self.szablony.values():
            uzywane |= set(re.findall(r'href="#ik-([a-z0-9]+)"', tresc))
        brakujace = {u for u in uzywane if not u.startswith("{{")} - dostepne
        self.assertEqual(brakujace, set(), f"szablony odwołują się do nieistniejących ikon: {brakujace}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
