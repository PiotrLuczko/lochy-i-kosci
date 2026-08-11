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
        """Finał wyprawy nie może być łatwiejszy niż strażnik piątej mapy."""
        zw = self.d["potwory"]["bossy"]["zwykly"]
        fin = self.d["potwory"]["bossy"]["finalowy"]
        self.assertGreater(fin["zycie"], max(zw["zycie"][:5]))
        self.assertGreaterEqual(fin["atak"], max(zw["atak"][:5]))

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
        "dzieci": (80.0, 99.0, 20.0),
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

    def test_zadna_mapa_nie_jest_nieprzechodzalna(self):
        for system in self.PROGI:
            lochy, na_mape, _ = self.wyniki[system]
            for loch in lochy:
                p = symulacja.proc(na_mape[loch.numer], "wygrana")
                self.assertGreater(p, 5.0, f"[{system}] mapa {loch.numer} „{loch.nazwa}”: tylko {p:.1f} % zwycięstw")

    def test_trudnosc_faktycznie_rosnie(self):
        """Ostatnia mapa wyprawy musi być wyraźnie trudniejsza od pierwszej."""
        for system in ("crawl", "rpg"):
            lochy, na_mape, _ = self.wyniki[system]
            pierwsze = [w for l in lochy if l.trudnosc == 1 for w in na_mape[l.numer]]
            ostatnie = [w for l in lochy if l.trudnosc == 6 for w in na_mape[l.numer]]
            p1 = symulacja.proc(pierwsze, "wygrana")
            p6 = symulacja.proc(ostatnie, "wygrana")
            self.assertGreater(p1 - p6, 15.0,
                               f"{system}: mapa 1 {p1:.1f} % vs mapa 6 {p6:.1f} % — za płaska krzywa")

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
        fin = self.potwory["bossy"]["finalowy"]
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
        for k in self.d["klasy"]["rpg"]:
            self.assertIn("bron_bonus", k, f"{k['nazwa']}: brak bonusu broni")
            self.assertIn(k["atak_atrybut"], k["atrybuty"])
        tresc = self.szablony["zasady_rpg.html.j2"]
        self.assertIn("bonus broni", tresc,
                      "arkusz zasad RPG nie opisuje aktualnego wzoru na ATAK")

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
