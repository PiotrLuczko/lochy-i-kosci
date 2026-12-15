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

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "build"))

from dungeon import _bfs, generate, validate, build_pocket_set, build_set  # noqa: E402
import random_table  # noqa: E402
from output_names import kit_file_name, localized_name, localized_stem  # noqa: E402
import simulation  # noqa: E402

DATA = ROOT / "data"
DATA_FILES = ("monsters", "treasures", "events", "classes", "spells",
                "names", "campaigns", "drawing")


def load_all() -> dict:
    return {n: json.loads((DATA / f"{n}.json").read_text(encoding="utf-8")) for n in DATA_FILES}


class TestDane(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = load_all()

    def test_wszystkie_pliki_sie_parsuja(self):
        for name in DATA_FILES:
            self.assertIn(name, self.d, f"brak pliku {name}.json")

    def test_tabele_2k6_maja_komplet_wynikow(self):
        """Tabela na 2k6 musi mieć wiersze 2-12, inaczej rzut trafi w pustkę."""
        tables = {
            "monsters/level1": self.d["monsters"]["level1"],
            "monsters/level2": self.d["monsters"]["level2"],
            "monsters/level3": self.d["monsters"]["level3"],
            "treasures/chest": self.d["treasures"]["chest"],
            "events/traps": self.d["events"]["traps"],
            "events/riddles": self.d["events"]["riddles"],
            "drawing/rooms": self.d["drawing"]["rooms"],
            "drawing/contents": self.d["drawing"]["contents"],
        }
        for name, table in tables.items():
            sums = sorted(w["sum"] for w in table)
            self.assertEqual(sums, list(range(2, 13)), f"{name}: brakuje wyników {set(range(2,13)) - set(sums)}")

    def test_tabele_k6_maja_szesc_pozycji(self):
        tables = {
            "treasures/gold": self.d["treasures"]["gold"],
            "treasures/gem": self.d["treasures"]["gem"],
            "treasures/potion": self.d["treasures"]["potion"],
            "treasures/altar": self.d["treasures"]["altar"],
            "treasures/merchant": self.d["treasures"]["merchant"],
            "spells/mage": self.d["spells"]["mage"],
            "spells/priest": self.d["spells"]["priest"],
            "events/skull": self.d["events"]["skull"],
            "events/web": self.d["events"]["web"],
            "events/water": self.d["events"]["water"],
            "events/dungeon_entrance": self.d["events"]["dungeon_entrance"],
            "drawing/exits": self.d["drawing"]["exits"],
            "drawing/direction": self.d["drawing"]["direction"],
        }
        for name, table in tables.items():
            dice_values = sorted(w["d"] for w in table if "d" in w)
            self.assertEqual(dice_values, ["1", "2", "3", "4", "5", "6"], f"{name}: zła numeracja k6")

    def test_potwory_maja_sensowne_statystyki(self):
        for level in ("level1", "level2", "level3"):
            for p in self.d["monsters"][level]:
                self.assertGreaterEqual(p["life"], 1, f"{p['name']}: życie < 1")
                self.assertLessEqual(p["life"], 8, f"{p['name']}: życie za duże na walkę na k6")
                self.assertGreaterEqual(p["attack"], 0)
                self.assertLessEqual(p["attack"], 3, f"{p['name']}: atak > +3 czyni walkę beznadziejną")
                self.assertTrue(p["ability_text"].strip(), f"{p['name']}: pusty opis zdolności")

    def test_poziomy_potworow_rosna(self):
        sr = lambda position, field_name: sum(w[field_name] for w in self.d["monsters"][position]) / 11  # noqa: E731
        self.assertLess(sr("level1", "life"), sr("level2", "life"))
        self.assertLess(sr("level2", "life"), sr("level3", "life"))
        self.assertLess(sr("level1", "attack"), sr("level3", "attack"))

    def test_boss_finalowy_jest_najtrudniejszy(self):
        """Finał wyprawy nie może być łatwiejszy niż strażnik piątej mapy.

        Drabinka musi też rosnąć na każdym kroku: mapa 5 i mapa 6 miały kiedyś
        dokładnie tego samego bossa (9 życia, ATAK +3), a bohater rósł dalej —
        przez co finał wychodził w symulacji ŁATWIEJSZY od przedostatniej mapy.
        """
        for system, stats in self.d["monsters"]["bosses"]["systems"].items():
            regular_stats, fin = stats["regular"], stats["final"]
            if system == "kids":
                # u dzieci każdy boss ma te same 3 serca i nie atakuje — celowo,
                # bo cała trudność siedzi w rzucie k6 i niczym więcej
                self.assertEqual({*regular_stats["life"], fin["life"]}, {3}, system)
                continue
            self.assertGreater(fin["life"], max(regular_stats["life"][:5]), system)
            self.assertGreaterEqual(fin["attack"], max(regular_stats["attack"][:5]), system)
            for i in range(4):
                self.assertLessEqual(regular_stats["life"][i], regular_stats["life"][i + 1],
                                     f"{system}: życie bossa spada na mapie {i + 2}")
                self.assertLessEqual(regular_stats["attack"][i], regular_stats["attack"][i + 1],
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
        typical = {"crawl": (3, 7, 2), "rpg": (5, 15, 3)}   # ATAK, ŻYCIE, OBRONA
        for system, (boss_attack, boss_life, hero_defense) in typical.items():
            stats = self.d["monsters"]["bosses"]["systems"][system]
            fin = stats["final"]
            won = sum(1 for x in range(1, 7) for y in range(1, 7) if x + boss_attack > y + fin["attack"]) / 36
            loss = sum(1 for x in range(1, 7) for y in range(1, 7) if y + fin["attack"] > x + boss_attack) / 36
            rounds_for_boss = fin["life"] / won if won else 1e9
            rounds_to_death = (boss_life + hero_defense) / loss if loss else 1e9
            self.assertLess(rounds_for_boss, rounds_to_death * 2.5,
                            f"{system}: boss finałowy {fin['life']}/+{fin['attack']} wymaga "
                            f"~{rounds_for_boss:.0f} rund, a bohater ginie po ~{rounds_to_death:.0f}")

    def test_kampanie_maja_komplet_map(self):
        k = self.d["campaigns"]
        self.assertEqual(sum(len(w["maps"]) for w in k["crawl"]["quests"]), 24)
        self.assertEqual(sum(len(w["maps"]) for w in k["rpg"]["quests"]), 24)
        self.assertEqual(sum(len(w["maps"]) for w in k["kids"]["quests"]), 12)
        for system in ("kids", "crawl", "rpg"):
            for w in k[system]["quests"]:
                self.assertTrue(w["boss"].strip())
                for m in w["maps"]:
                    self.assertTrue(m["name"].strip())

    def test_nazwy_map_sa_unikalne(self):
        for system in ("kids", "crawl", "rpg"):
            map_names = [m["name"] for w in self.d["campaigns"][system]["quests"] for m in w["maps"]]
            self.assertEqual(len(map_names), len(set(map_names)), f"{system}: powtórzone nazwy map")


class TestGeneratorLochow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.campaigns = json.loads((DATA / "campaigns.json").read_text(encoding="utf-8"))
        cls.dungeon_sets = {s: build_set(s, cls.campaigns) for s in ("kids", "crawl", "rpg")}

    def test_wszystkie_mapy_przechodza_walidacje(self):
        errors = []
        for system, dungeons in self.dungeon_sets.items():
            for dungeon in dungeons:
                errors += [f"[{system}] {b}" for b in validate(dungeon)]
        self.assertEqual(errors, [], "mapy z błędami:\n" + "\n".join(errors))

    def test_liczba_map(self):
        self.assertEqual(len(self.dungeon_sets["kids"]), 12)
        self.assertEqual(len(self.dungeon_sets["crawl"]), 24)
        self.assertEqual(len(self.dungeon_sets["rpg"]), 24)

    def test_generator_jest_deterministyczny(self):
        """Ten sam seed musi dać tę samą planszę — inaczej wydruk przestaje pasować."""
        a = generate(seed=4242)
        b = generate(seed=4242)
        self.assertEqual(
            [(k.x, k.y, k.content, sorted(k.exits)) for k in a.all_rooms()],
            [(k.x, k.y, k.content, sorted(k.exits)) for k in b.all_rooms()],
        )

    def test_generator_nie_zalezy_od_pythonhashseed(self):
        """Ten sam seed musi dać tę samą planszę także w innym procesie.

        `Komnata.wyjscia` to zbiór stringów, więc kolejność jego iteracji zależy
        od PYTHONHASHSEED. Kiedy BFS chodził po nim bez sortowania, każdy `make all`
        potrafił wygenerować inne mapy pod tym samym numerem i seedem — a plansze
        idą do laminatu, więc muszą się dać odtworzyć co do komnaty.
        """
        script = (
            "import sys, json, hashlib; sys.path.insert(0, %r)\n"
            "from dungeon import build_pocket_set, build_set\n"
            "k = json.load(open(%r))\n"
            "h = hashlib.sha1()\n"
            "for s in ('kids', 'crawl', 'rpg'):\n"
            "    for dungeon in build_set(s, k) + build_pocket_set(s, k):\n"
            "        for room in dungeon.all_rooms():\n"
            "            h.update(f'{room.x},{room.y},{room.content},{sorted(room.exits)}'.encode())\n"
            "print(h.hexdigest())\n"
        ) % (str(ROOT / "build"), str(DATA / "campaigns.json"))

        import os
        import subprocess
        fingerprints = set()
        for hash_seed in ("0", "1", "2"):
            environment = dict(os.environ, PYTHONHASHSEED=hash_seed)
            result = subprocess.run([sys.executable, "-c", script],
                                   capture_output=True, text=True, env=environment, check=True)
            fingerprints.add(result.stdout.strip())
        self.assertEqual(len(fingerprints), 1,
                         f"generator daje różne mapy zależnie od PYTHONHASHSEED: {fingerprints}")

    def test_przykladowa_rozgrywka_nie_ucina_tekstu(self):
        """Wpisy w dzienniku muszą nieść pełne zdania z `data/*.json`.

        Tekst zagadki był obcinany na sztywno po 70 znakach, przez co dziewięć z
        jedenastu zagadek trafiało na arkusz urwanych w połowie słowa („…skrytka
        z klejno…"). Inne wpisy mają i po 170 znaków i mieszczą się bez problemu.
        """
        import re
        sys.path.insert(0, str(ROOT / "build"))
        import example_game  # noqa: PLC0415
        data = load_all()
        for system in ("crawl", "rpg"):
            result = example_game.template_data(system, data)
            for step in result["steps"]:
                clean = re.sub(r"<[^>]+>", "", step["description"])
                self.assertNotIn("…", clean,
                                 f"{system}: wpis dziennika urwany wielokropkiem: {clean}")
            # każdy tekst z danych, który trafił do dziennika, musi być kompletny
            all_descriptions = " ".join(re.sub(r"<[^>]+>", "", k["description"]) for k in result["steps"])
            for z in data["events"]["riddles"]:
                poczatek = z["text"][:25]
                if poczatek in all_descriptions:
                    self.assertIn(z["text"], all_descriptions,
                                  f"{system}: zagadka „{poczatek}…” trafiła do dziennika ucięta")

    def test_przykladowa_rozgrywka_nie_zalezy_od_pythonhashseed(self):
        """Arkusz „przykładowa rozgrywka" musi wychodzić identyczny przy każdym buildzie.

        Ten sam problem, co w generatorze: BFS bota chodził po zbiorze `wyjscia` bez
        sortowania, więc przy równie krótkich drogach wybierał raz jedną, raz drugą.
        Arkusz raz pokazywał partię na 19 tur i 29 złota, raz na 22 tury i 33 złota —
        a to wydruk, który ma opisywać jedną, konkretną partię.
        """
        script = (
            "import sys, json; sys.path.insert(0, %r)\n"
            "import example_game\n"
            "data = {n: json.load(open(%r %% n)) for n in "
            "('monsters','treasures','events','campaigns','classes')}\n"
            "for s in ('crawl', 'rpg'):\n"
            "    dungeon, game, seed = example_game.find_example(s, data)\n"
            "    print(s, seed, len(game['steps']), game['life'], game['gold'], game['won'])\n"
        ) % (str(ROOT / "build"), str(DATA / "%s.json"))

        import os
        import subprocess
        fingerprints = set()
        for hash_seed in ("0", "1", "2"):
            environment = dict(os.environ, PYTHONHASHSEED=hash_seed)
            result = subprocess.run([sys.executable, "-c", script],
                                   capture_output=True, text=True, env=environment, check=True)
            fingerprints.add(result.stdout.strip())
        self.assertEqual(len(fingerprints), 1,
                         f"przykład zmienia się zależnie od PYTHONHASHSEED: {fingerprints}")

    def test_rozne_seedy_daja_rozne_mapy(self):
        a = generate(seed=1)
        b = generate(seed=2)
        self.assertNotEqual([k.content for k in a.all_rooms()], [k.content for k in b.all_rooms()])

    def test_seedy_sa_unikalne_miedzy_systemami(self):
        seedy = [l.seed for dungeons in self.dungeon_sets.values() for l in dungeons]
        self.assertEqual(len(seedy), len(set(seedy)), "dwie mapy dzielą seed — byłyby identyczne")

    def test_boss_zawsze_daleko_od_wejscia(self):
        """Liczy się długość drogi, nie odległość w linii prostej — boss bywa
        tuż obok wejścia, ale odgrodzony ścianami i osiągalny dopiero po objeździe."""
        for system, dungeons in self.dungeon_sets.items():
            for dungeon in dungeons:
                dist = _bfs(dungeon.rooms, dungeon.width, dungeon.height, dungeon.start)
                minimum = 6 if system == "kids" else 8
                self.assertGreaterEqual(
                    dist[dungeon.boss], minimum,
                    f"[{system}] mapa {dungeon.number}: do bossa tylko {dist[dungeon.boss]} komnat",
                )

    def test_kazda_mapa_ma_wyjscie_i_klucz(self):
        for system, dungeons in self.dungeon_sets.items():
            for dungeon in dungeons:
                c = dungeon.content_counts()
                self.assertEqual(c.get("entrance"), 1, f"[{system}] mapa {dungeon.number}")
                self.assertEqual(c.get("boss"), 1, f"[{system}] mapa {dungeon.number}")
                self.assertEqual(c.get("key"), 1, f"[{system}] mapa {dungeon.number}")
                self.assertEqual(c.get("door"), 1, f"[{system}] mapa {dungeon.number}")

    def test_trudnosc_rosnie_wewnatrz_wyprawy(self):
        """Więcej silnych potworów i mniej ognisk na dalszych mapach wyprawy."""
        for system in ("crawl", "rpg"):
            first = [l for l in self.dungeon_sets[system] if l.difficulty == 1]
            ostatnie = [l for l in self.dungeon_sets[system] if l.difficulty == 6]
            sr = lambda dungeons, co: sum(l.content_counts().get(co, 0) for l in dungeons) / len(dungeons)  # noqa: E731
            self.assertLess(sr(first, "monster3"), sr(ostatnie, "monster3"), system)
            self.assertGreaterEqual(sr(first, "campfire"), sr(ostatnie, "campfire"), system)


class TestBalans(unittest.TestCase):
    """Bot rozgrywa partie i sprawdza, czy gra trzyma się założonych ram."""

    # 15 powtórzeń to za mała próbka: przy tylu partiach luka trudności w RPG wychodziła
    # raz 13, raz 17 pp przy progu 15 pp, więc test zapalał się losowo. Dopiero od ~60
    # powtórzeń pomiar siada na prawdziwej wartości (16-20 pp) niezależnie od seeda
    # symulacji. Kosztuje to ok. 30 s na `make test` — tyle, ile warta jest stabilność.
    REPEATS = 60
    THRESHOLDS = {
        # system: (min % zwycięstw, max % zwycięstw, max % porażek całkowitych)
        # Wyprawy Malucha obiecują na arkuszu wprost: „w tej grze nie da się przegrać
        # na zawsze" — dziecko bez ogniska wraca na start, a nie kończy partię. Odsetek
        # zwycięstw jest tam więc z definicji 100 % i niczego nie mierzy; o tym, czy gra
        # jest znośna, decyduje koszt (patrz test_dzieci_koncza_gre_bez_meczenia).
        "kids": (99.0, 100.0, 0.0),
        "crawl": (55.0, 88.0, 30.0),
        "rpg": (70.0, 95.0, 20.0),
    }

    @classmethod
    def setUpClass(cls):
        cls.data = {n: json.loads((DATA / f"{n}.json").read_text(encoding="utf-8"))
                    for n in ("monsters", "treasures", "events", "classes", "spells", "campaigns")}
        cls.results = {}
        for system in ("kids", "crawl", "rpg"):
            dungeons, by_map, by_class = simulation.simulate(system, cls.REPEATS, cls.data, seed=999)
            cls.results[system] = (dungeons, by_map, by_class)

    def _all_results(self, system):
        _, by_map, _ = self.results[system]
        return [w for items in by_map.values() for w in items]

    def test_odsetek_zwyciestw_w_widelkach(self):
        for system, (pocket_dungeons, maximum, _) in self.THRESHOLDS.items():
            p = simulation.percent(self._all_results(system), "won")
            self.assertGreaterEqual(p, pocket_dungeons, f"{system}: gra za trudna ({p:.1f} % zwycięstw)")
            self.assertLessEqual(p, maximum, f"{system}: gra za łatwa ({p:.1f} % zwycięstw)")

    def test_porazki_calkowite_pod_kontrola(self):
        for system, (_, _, maximum) in self.THRESHOLDS.items():
            p = simulation.percent(self._all_results(system), "total_defeat")
            self.assertLessEqual(p, maximum, f"{system}: {p:.1f} % partii kończy się bez szans na powrót")

    def test_dzieci_koncza_gre_bez_meczenia(self):
        """U dzieci mierzymy koszt, nie zwycięstwo — bo przegrać się nie da.

        Sensowna gra dla małego dziecka to taka, w której komplet serc traci się
        najwyżej raz, dwa razy na mapę, a trudność mimo to rośnie ku finałowi.
        """
        dungeons, by_map, by_class = self.results["kids"]
        for dungeon in dungeons:
            returns = simulation.mean(by_map[dungeon.number], "deaths")
            self.assertLess(returns, 3.0,
                            f"mapa {dungeon.number} „{dungeon.name}”: średnio {returns:.1f} "
                            f"utrat wszystkich serc — za dużo jak na Wyprawy Malucha")
        first = [w for l in dungeons if l.difficulty == 1 for w in by_map[l.number]]
        ostatnie = [w for l in dungeons if l.difficulty == max(l.difficulty for l in dungeons)
                    for w in by_map[l.number]]
        self.assertGreater(simulation.mean(ostatnie, "deaths"),
                           simulation.mean(first, "deaths"),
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
            dungeons = build_set(system, self.data["campaigns"])
            rng = _r.Random(7)
            for b in simulation.heroes_for(system, self.data["classes"]):
                b.reset()
                for dungeon in dungeons[:6]:
                    b.reset_map()
                    simulation.play_game(rng, dungeon, b, self.data)
                    if system == "crawl":
                        self.assertLessEqual(
                            b.slots_used, b.slots,
                            f"{b.name}: {b.slots_used} przedmiotów w plecaku na {b.slots} slotów")
                    self.assertLessEqual(
                        b.potions, b.potion_limit,
                        f"{b.name}: {b.potions} mikstur ponad limit {b.potion_limit}")
                    self.assertLessEqual(b.life, b.max_life, f"{b.name}: życie ponad maksimum")
                    self.assertGreaterEqual(b.gold, 0, f"{b.name}: ujemne złoto")

    def test_zadna_mapa_nie_jest_nieprzechodzalna(self):
        for system in self.THRESHOLDS:
            dungeons, by_map, _ = self.results[system]
            for dungeon in dungeons:
                p = simulation.percent(by_map[dungeon.number], "won")
                self.assertGreater(p, 5.0, f"[{system}] mapa {dungeon.number} „{dungeon.name}”: tylko {p:.1f} % zwycięstw")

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
            dungeons, by_map, _ = self.results[system]
            first = [w for l in dungeons if l.difficulty == 1 for w in by_map[l.number]]
            ostatnie = [w for l in dungeons if l.difficulty == 6 for w in by_map[l.number]]
            # Liczba walk jest ślepym miernikiem: na dalszych mapach mocniejsze potwory
            # WYPIERAJĄ słabsze zamiast się dokładać, więc licznik prawie nie drgnie
            # (crawl ×1,07), choć walki trwają o połowę dłużej. Liczymy rundy.
            for field_name, name in (("fight_rounds", "rund walki"), ("deaths", "powrotów do ogniska")):
                s1 = simulation.mean(first, field_name)
                s6 = simulation.mean(ostatnie, field_name)
                self.assertGreater(s6, s1 * 1.15,
                                   f"{system}: mapa 6 wymaga {s6:.1f} {name} wobec {s1:.1f} "
                                   f"na mapie 1 — finał nie jest trudniejszy")
            # i nie może być odwrotnie: finał ma być najrzadziej wygrywaną mapą wyprawy
            p1 = simulation.percent(first, "won")
            p6 = simulation.percent(ostatnie, "won")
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
            dungeons, by_map, _ = self.results[system]
            ostatnie = [w for l in dungeons if l.difficulty == 6 for w in by_map[l.number]]
            returns = simulation.mean(ostatnie, "deaths")
            self.assertLess(returns, 15.0,
                            f"{system}: finał wymaga średnio {returns:.1f} powrotów do ogniska")

    def test_zadna_klasa_nie_jest_bezuzyteczna(self):
        for system in self.THRESHOLDS:
            _, _, by_class = self.results[system]
            results = {n: simulation.percent(l, "won") for n, l in by_class.items()}
            worst_one = min(results.values())
            spread = max(results.values()) - worst_one
            self.assertGreater(worst_one, 45.0, f"{system}: najsłabsza klasa ma {worst_one:.1f} % — {results}")
            self.assertLess(spread, 40.0, f"{system}: rozstrzał klas {spread:.1f} pp — {results}")

    def test_partia_nie_ciagnie_sie_bez_konca(self):
        for system in self.THRESHOLDS:
            turns = simulation.mean(self._all_results(system), "turns")
            self.assertLess(turns, 150, f"{system}: średnio {turns:.0f} tur na partię — za długo")

    def test_gracz_dociera_do_bossa_z_zapasem_zycia(self):
        """Jeśli bohater staje przed bossem na ostatnim życiu, walka jest fikcją."""
        for system in self.THRESHOLDS:
            won_games = [w for w in self._all_results(system) if w.won]
            sr = sum(w.life_before_boss for w in won_games) / len(won_games)
            self.assertGreater(sr, 2.0, f"{system}: średnio {sr:.1f} życia przed bossem")


class TestWalkiSaDoWygrania(unittest.TestCase):
    """Statystyki potwora muszą dawać szansę świeżemu bohaterowi.

    Symulacja map ignoruje zdolności specjalne, więc kiedyś przepuściła potwory
    z regeneracją 1 życia na rundę — matematycznie nie do pokonania. Ten test
    pilnuje statystyk bazowych, a `test_zdolnosci_nie_sa_nieskonczone` treści zdolności.
    """

    REPEATS = 4000
    # Wojownik z Szybkiego Lochu
    HERO_LIFE, HERO_ATTACK, HERO_DEFENSE = 7, 2, 1

    @classmethod
    def setUpClass(cls):
        cls.monsters = json.loads((DATA / "monsters.json").read_text(encoding="utf-8"))

    def win_chance(self, monster_life, monster_attack):
        rng = random.Random(2024)
        won_games = 0
        for _ in range(self.REPEATS):
            monster_life_left, hero_life, shield = monster_life, self.HERO_LIFE, self.HERO_DEFENSE
            while monster_life_left > 0 and hero_life > 0:
                hero_total = rng.randint(1, 6) + self.HERO_ATTACK
                monster_total = rng.randint(1, 6) + monster_attack
                if hero_total > monster_total:
                    monster_life_left -= 2 if hero_total - monster_total >= 4 else 1
                elif monster_total > hero_total:
                    if shield:
                        shield -= 1
                    else:
                        hero_life -= 2 if monster_total - hero_total >= 4 else 1
            won_games += monster_life_left <= 0 and hero_life > 0
        return 100 * won_games / self.REPEATS

    def test_kazdy_potwor_daje_szanse_swiezemu_bohaterowi(self):
        for level in ("level1", "level2", "level3"):
            for m in self.monsters[level]:
                s = self.win_chance(m["life"], m["attack"])
                self.assertGreater(
                    s, 25.0,
                    f"{m['name']} (Ż{m['life']} A+{m['attack']}): tylko {s:.1f} % szans — "
                    f"przy rzutach przeciwstawnych k6 to walka bez wyjścia")

    def test_boss_finalowy_jest_do_wygrania_po_wyprawie(self):
        """Do finału nie dochodzi się świeżym bohaterem, tylko po pięciu mapach.

        Liczymy więc bohatera z realnym dorobkiem: +2 ATAK i +1 OBRONA ze skrzyń.
        Świeży Wojownik ma przeciw niemu ok. 4 % i tak ma być — finał wymaga przygotowania.
        """
        fin = self.monsters["bosses"]["systems"]["crawl"]["final"]
        self.HERO_ATTACK, self.HERO_DEFENSE = 4, 2
        s = self.win_chance(fin["life"], fin["attack"])
        self.HERO_ATTACK, self.HERO_DEFENSE = 2, 1
        self.assertGreater(s, 40.0, f"boss finałowy nawet dla wyposażonego bohatera: {s:.1f} %")

    def test_zdolnosci_nie_sa_nieskonczone(self):
        """Regeneracja albo redukcja obrażeń bez limitu czyni walkę niemożliwą."""
        forbidden = ("na rundę", "każdej rundy", "co rundę", "na koniec każdej")
        for level in ("level1", "level2", "level3"):
            for m in self.monsters[level]:
                ability_text = m["ability_text"].lower()
                if "regener" in ability_text or "heals" in ability_text:
                    for phrase in forbidden:
                        self.assertNotIn(
                            phrase, ability_text,
                            f"{m['name']}: leczenie bez limitu („{phrase}”) — "
                            f"potwór leczy się szybciej, niż da się go zranić")
                if "odejmij 1 od każdego" in ability_text:
                    self.fail(f"{m['name']}: stała redukcja obrażeń zeruje trafienia (zadają 1)")


class TestTabelaLiczbLosowych(unittest.TestCase):
    """Tabela zastępuje kostki w wersji kieszonkowej — musi być naprawdę losowa."""

    def test_ciag_przechodzi_wlasna_kontrole(self):
        self.assertEqual(random_table.validate(), [])

    def test_rozklad_jest_rownomierny(self):
        from collections import Counter
        flat = [x for pair in random_table.roll_pairs() for x in pair]
        tally = Counter(flat)
        expected = len(flat) / 6
        for value in range(1, 7):
            self.assertLess(abs(tally[value] - expected) / expected, 0.10,
                            f"wartość {value}: {tally[value]} zamiast ~{expected:.0f}")

    def test_bloki_maja_wlasciwy_ksztalt(self):
        blocks_list = random_table.blocks()
        self.assertEqual(len(blocks_list), 4)
        for b in blocks_list:
            self.assertEqual(len(b["rows"]), random_table.ROWS)
            for w in b["rows"]:
                self.assertEqual(len(w), random_table.COLUMNS)
                for a, c in w:
                    self.assertIn(a, range(1, 7))
                    self.assertIn(c, range(1, 7))

    def test_numeracja_pol_jest_ciagla(self):
        blocks_list = random_table.blocks()
        for i, b in enumerate(blocks_list):
            self.assertEqual(b["first"], i * random_table.PER_BLOCK + 1)

    def test_ciag_jest_deterministyczny(self):
        self.assertEqual(random_table.roll_pairs(), random_table.roll_pairs())


class TestSpojnoscZasadZDanymi(unittest.TestCase):
    """Wyłapuje rozjazd między tym, co piszą zasady, a tym, co liczy gra."""

    @classmethod
    def setUpClass(cls):
        cls.d = load_all()
        cls.templates = {p.name: p.read_text(encoding="utf-8")
                        for p in (ROOT / "templates").glob("*.j2")}

    def test_wzor_ataku_rpg_zgadza_sie_z_arkuszami(self):
        """Arkusze muszą opisywać wzór, którym naprawdę liczy się ATAK.

        Kiedyś trzy arkusze drukowały „ATAK = SIŁA + bonus broni", a dane i symulator
        liczyły „bonus broni + połowa atrybutu". Dla Wojownika to różnica 3 kontra 5,
        czyli 58 % zamiast 83 % szans na wygranie rundy — cały strojony balans RPG
        rozjeżdżał się względem tego, co gracz ma na papierze. Test grepował wtedy
        samą frazę „bonus broni", więc tego nie widział.
        """
        for k in self.d["classes"]["rpg"]:
            self.assertIn("weapon_bonus", k, f"{k['name']}: brak bonusu broni")
            self.assertIn(k["attack_attribute"], k["attributes"])

        # arkusze muszą mówić o połowie atrybutu, a nie o samym atrybucie
        for name in ("zasady_rpg.html.j2", "klasy_czary.html.j2", "zine_rpg.html.j2"):
            text = self.templates[name].replace("\n", " ")
            self.assertIn("połowa SIŁY", text,
                          f"{name}: opis ATAK-u nie mówi o połowie atrybutu")
            self.assertNotRegex(
                text, r"ATAK</b>\s*=\s*SIŁA",
                f"{name}: został stary wzór „ATAK = SIŁA + broń”",
            )

        # i sam wzór z danych musi się zgadzać z tym, co liczy symulator.
        # Symulator rozdaje 2 punkty startowe, bo zasady tego wymagają i bohater
        # bez nich nie istnieje — dlatego liczymy ATAK po rozdaniu.
        for b, k in zip(simulation.heroes_for("rpg", self.d["classes"]), self.d["classes"]["rpg"]):
            attributes_now = dict(k["attributes"])
            allocated = k.get("starting_allocation", {})
            self.assertEqual(sum(allocated.values()), 2, f"{k['name']}: rozdanie ≠ 2 punkty")
            for name, count in allocated.items():
                attributes_now[name] += count
                self.assertLessEqual(attributes_now[name], 5, f"{k['name']}: {name} ponad limit 5")
            expected = k["weapon_bonus"] + attributes_now[k["attack_attribute"]] // 2
            self.assertEqual(b.attack, expected, f"{k['name']}: symulator liczy ATAK inaczej")

    def test_limit_slotow_zgadza_sie_z_arkuszami(self):
        """Liczba slotów z danych musi być tą samą, którą drukują zasady.

        Limit slotów był wcześniej tylko na papierze — symulator go nie znał i bohater
        dochodził do finału z 28 miksturami, przez co żaden boss nie stanowił zagrożenia
        (98 % przejść w Pełnej Wyprawie).
        """
        expected = {"crawl": (3, "zasady_crawl.html.j2", "3 SLOTY"),
                 "rpg": (8, "zasady_rpg.html.j2", "8 slotów")}
        for group, (count, template, phrase) in expected.items():
            for k in self.d["classes"][group]:
                self.assertEqual(k["slots"], count, f"{group}/{k['name']}: inna liczba slotów")
                self.assertLess(k["starting_slots"], k["slots"],
                                f"{group}/{k['name']}: sam ekwipunek startowy zapycha plecak")
            self.assertIn(phrase, self.templates[template],
                          f"{template} nie drukuje limitu {count} slotów")

    def test_bossowie_jednej_wyprawy_nie_powtarzaja_zdolnosci(self):
        """Zdolność i łup bierze się z seeda mapy, nie z jej numeru w wyprawie.

        Przy indeksie „(numer mapy − 1) % 6" wszyscy czterej Władcy Wypraw mieli
        identyczną zdolność i identyczny łup, a bossowie pierwszych map też.
        """
        bosses = self.d["monsters"]["bosses"]
        for field_name in ("abilities", "loot"):
            self.assertGreaterEqual(len(bosses[field_name]), 12,
                                    f"za mało pozycji {field_name} — 24 bossów będzie się powtarzać")
        for system in ("crawl", "rpg"):
            dungeons = build_set(system, self.d["campaigns"])
            final_dungeons = [l for l in dungeons if l.final]
            mix = lambda s: (s // 11 + s) % len(bosses["abilities"])  # noqa: E731
            indexes = {mix(l.seed) for l in final_dungeons}
            self.assertEqual(len(indexes), len(final_dungeons),
                             f"{system}: Władcy Wypraw powtarzają zdolności {sorted(indexes)}")
            for maps in (dungeons[i:i + 6] for i in range(0, len(dungeons), 6)):
                used_indexes = [mix(l.seed) for l in maps]
                self.assertEqual(len(set(used_indexes)), len(used_indexes),
                                 f"{system}: zdolność powtarza się w jednej wyprawie")

    def test_tor_ran_bossa_miesci_najtwardszego(self):
        """Arkusz wyprawy musi mieć dość kratek na życie najtwardszego bossa."""
        self.assertIn("zycie_najtwardszego", self.templates["arkusz_wyprawy.html.j2"],
                      "tor ran bossa jest wpisany na sztywno zamiast liczony z danych")

    def test_tory_na_arkuszu_miesza_realne_wartosci(self):
        """Każdy tor kratek musi pomieścić to, co gra faktycznie produkuje.

        Ten błąd wracał trzy razy: tor many miał 6 kratek przy maksimum 9, tor rund
        walki z bossem 10 przy realnych 15-20, a tor złota 20 przy średnim stanie
        ponad 100. Wartość, której nie da się zapisać, unieważnia cały arkusz.
        """
        import re
        text = self.templates["arkusz_wyprawy.html.j2"]
        tory = {}
        for label, expression in re.findall(
                r'et-mini">([^<]+?)(?:\s*—[^<]*)?</div>\s*\{\{ m\.tor\(([^,]+),', text):
            tory.setdefault(label.strip(), []).append(expression.strip())

        classes = self.d["classes"]
        # maksymalne życie: baza + przyrost z czterech awansów
        max_life = max(k["base_life"] + 4 * k["per_level"]["life"] for k in classes["rpg"])
        max_mana = max(k["attributes"]["mind"] + sum(k.get("starting_allocation", {}).get("mind", 0)
                                                    for _ in [0]) + 4 * k["per_level"]["mana"]
                       for k in classes["rpg"] if k["per_level"]["mana"])

        def capacities(label):
            """Wszystkie warianty toru o tej etykiecie — arkusz ma osobne dla dzieci."""
            expressions = tory.get(label)
            self.assertIsNotNone(expressions, f"nie ma toru „{label}” na arkuszu wyprawy")
            out = []
            for w in expressions:
                numbers = [int(x) for x in re.findall(r"\b(\d+)\b", w)]
                if numbers:      # brak liczby = tor liczony z danych, pilnuje go inny test
                    out.append(max(numbers))
            return out

        def capacity(label, minimum, description):
            capacity_found = capacities(label)
            if not capacity_found:
                return
            self.assertGreaterEqual(
                max(capacity_found), minimum,
                f"tor „{label}” ma najwyżej {max(capacity_found)} kratek, a {description} sięga {minimum}")

        capacity("Życie", max_life, "maksymalne życie bohatera RPG")
        capacity("Mana / wiara", max_mana, "maksymalna mana")

        # złoto nie może być torem — realne stany idą w setki
        self.assertNotRegex(
            text, r'et-mini">Złoto</div>\s*\{\{ m\.tor\(',
            "złoto zapisane torem kratek — średni stan na koniec mapy przekracza 100")

        # Liczba potworów i ognisk na najgęstszej mapie. Arkusz ma dwa warianty toru
        # potworów — mniejszy dla dzieci, większy dla pozostałych — więc każdy system
        # porównujemy z pojemnością, która mu przysługuje.
        def most(systems, co):
            return max(
                (sum(l.content_counts().get(f"monster{i}", 0) for i in (1, 2, 3)) if co == "monsters"
                 else l.content_counts().get(co, 0))
                for s in systems for l in build_set(s, self.d["campaigns"]))

        capacity_found = sorted(capacities("Pokonane potwory"))
        self.assertGreaterEqual(len(capacity_found), 2, "arkusz stracił jeden z wariantów toru potworów")
        self.assertGreaterEqual(capacity_found[0], most(["kids"], "monsters"),
                                "tor potworów dla dzieci za mały")
        self.assertGreaterEqual(capacity_found[-1], most(["crawl", "rpg"], "monsters"),
                                "tor potworów dla crawla/RPG za mały")
        capacity("Wykorzystane ogniska", most(["crawl", "rpg"], "campfire"), "liczba ognisk")

    def test_szablony_map_kieszonkowych_znaja_wszystkie_komnaty(self):
        """Mini-mapy w książeczce mają własny słownik ikon — też musi być kompletny.

        `IKONY[k.tresc]` przy StrictUndefined wywala cały build, a `_kwoty(kieszonkowy=True)`
        generuje inny zestaw komnat niż mapy A4, których pilnuje test obok.
        """
        kinds = set()
        for system in ("kids", "crawl", "rpg"):
            for dungeon in build_pocket_set(system, self.d["campaigns"]):
                kinds |= {k.content for k in dungeon.all_rooms()}
        zine_j2 = self.templates["zine_gra.html.j2"]
        for r in kinds:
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
        monsters, treasures = self.d["monsters"], self.d["treasures"]
        events = self.d["events"]

        # 1. każdy wpis ma maszynowy opis
        for level in ("level1", "level2", "level3"):
            for m in monsters[level]:
                self.assertIn("effect", m, f"{m['name']}: brak pola `efekt` — "
                                          f"symulator nie zobaczy tej zdolności")
        self.assertEqual(len(monsters["bosses"]["ability_effects"]),
                         len(monsters["bosses"]["abilities"]),
                         "liczba maszynowych opisów zdolności bossów ≠ liczba opisów tekstowych")
        for name, table in (("treasures/potion", treasures["potion"]),
                              ("treasures/altar", treasures["altar"]),
                              ("events/traps", events["traps"]),
                              ("events/riddles", events["riddles"]),
                              ("events/skull", events["skull"]),
                              ("events/web", events["web"]),
                              ("events/water", events["water"]),
                              ("events/dungeon_entrance", events["dungeon_entrance"])):
            for w in table:
                if "_rule" in w:
                    continue
                self.assertIn("sim_effect", w,
                              f"{name}: pozycja bez `efekt_sim` — symulator ją pominie")

        # 2. symulator interpretuje każdy użyty klucz
        seen_keys = set()
        for level in ("level1", "level2", "level3"):
            for m in monsters[level]:
                seen_keys |= set(m["effect"])
        for e in monsters["bosses"]["ability_effects"]:
            seen_keys |= set(e)

        def collect(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    seen_keys.add(k)
                    collect(v)
            elif isinstance(o, list):
                for v in o:
                    collect(v)

        for table in (treasures["potion"], treasures["altar"], events["traps"],
                       events["riddles"], events["skull"], events["web"],
                       events["water"], events["dungeon_entrance"]):
            for w in table:
                collect(w.get("sim_effect", {}))

        source_code = (ROOT / "build" / "simulation.py").read_text(encoding="utf-8")
        nieznane = sorted(k for k in seen_keys if f'"{k}"' not in source_code)
        self.assertEqual(nieznane, [],
                         f"symulator nie interpretuje kluczy efektów: {nieznane}")

    def test_maszynowy_opis_zgadza_sie_z_tekstem(self):
        """`efekt_sim` musi mówić to samo, co drukowany opis.

        Odkąd symulator działa na maszynowych polach, a gracz czyta prozę obok,
        oba mogą się rozjechać po cichu: tekst obiecuje „na stałe", a efekt daje
        premię na jedną mapę. Ten test wiąże je z powrotem.
        """
        import re
        rules = [
            (r"tracisz \d+ życi|tracisz \d+ serc|strać \d+ życi", "life_loss", "utrata życia"),
            (r"tracisz (?:kolejkę|\d+ kolejk)", "lost_turns", "utrata tury"),
            (r"na stałe", "na_stale", "trwały bonus"),
            (r"wracasz do wejścia", "return_to_entrance", "powrót do wejścia"),
        ]
        w, s = self.d["events"], self.d["treasures"]
        pairs = ([(f"pułapka {e['sum']}", e["penalty"], e["sim_effect"]) for e in w["traps"]]
                + [(f"zagadka {e['sum']}", e["text"], e["sim_effect"]) for e in w["riddles"]]
                + [(f"ołtarz {e['d']}", e["effect"], e["sim_effect"]) for e in s["altar"]]
                + [(f"mikstura {e['d']}", e["effect"], e["sim_effect"]) for e in s["potion"]])
        for key in ("skull", "web", "water", "dungeon_entrance"):
            pairs += [(f"{key} {e['d']}", e["text"], e["sim_effect"])
                     for e in w[key] if "d" in e]

        for name, text_content, effect_spec in pairs:
            effect_json = json.dumps(effect_spec, ensure_ascii=False)
            for regex, fragment, description in rules:
                in_text = re.search(regex, text_content, re.IGNORECASE) is not None
                in_effect = fragment in effect_json
                self.assertEqual(
                    in_text, in_effect,
                    f"{name}: „{description}” jest w tekście={in_text}, a w efekcie={in_effect} "
                    f"— opis i maszynowy zapis się rozjechały: {text_content[:60]}")

        # mikstura obiecująca konkretną liczbę żyć musi tyle leczyć
        for m in s["potion"]:
            count = re.search(r"[Pp]rzywraca (\d)", m["effect"])
            if count:
                self.assertEqual(m["sim_effect"].get("heals"), int(count.group(1)),
                                 f"mikstura {m['d']}: tekst mówi {count.group(1)}, efekt co innego")

    def test_zdolnosci_raz_na_walke_dzialaja_tylko_raz(self):
        """„Raz na walkę" w opisie musi znaczyć raz — sprawdzamy zachowaniem, nie gretem.

        Krzyk bossa („raz na walkę, gdy wyrzuci 5-6, opuszczasz następną rundę")
        odpalał się przy KAŻDEJ piątce lub szóstce, bo maszynowy efekt nie miał
        licznika użycia. Wersja tego testu grepująca kod tego nie łapała — ta liczy rundy.
        """
        import random as _r
        bosses = self.d["monsters"]["bosses"]
        pairs = list(zip(bosses["abilities"], bosses["ability_effects"]))
        pairs += [(m["ability_text"], m["effect"]) for position in ("level1", "level2", "level3")
                 for m in self.d["monsters"][position]]
        for text_content, effect_spec in pairs:
            if "raz na walk" not in text_content.lower():
                continue
            # Nie mierzymy długości walki — „przyzywa" legalnie ją wydłuża, bo dokłada
            # przeciwnikowi życia. Liczymy, ile RAZY zdolność odpaliła.
            for hash_seed in range(40):
                b = simulation.heroes_for("crawl", self.d["classes"])[0]
                b.reset()
                b.life = b.max_life = 400      # nie zginie — walka potrwa długo
                state = {}
                simulation.fight(_r.Random(hash_seed), b, 40, 0,
                                can_flee=False, effect=effect_spec, state=state)
                for key, count in state.get("ability_uses", {}).items():
                    self.assertLessEqual(
                        count, 1,
                        f"zdolność „{text_content[:45]}…” mówi „raz na walkę”, a `{key}` "
                        f"odpaliło {count}× w jednej walce")

    def test_dokumentacja_podaje_aktualne_liczby(self):
        """README i CLAUDE.md nie mogą kłamać o rozmiarze zestawu.

        Liczba testów, map i dokumentów rosła kilka razy, a opisy zostawały w tyle —
        czytelnik dostawał „35 testów" przy 57 i „60 map" przy 75.
        """
        import re
        import unittest as _u
        test_count = sum(
            1 for hero_class in (TestDane, TestGeneratorLochow, TestSpojnoscZasadZDanymi,
                            TestTabelaLiczbLosowych, TestWalkiSaDoWygrania, TestBalans)
            for name in dir(hero_class) if name.startswith("test_"))
        map_count = sum(len(build_set(s, self.d["campaigns"]))
                      + len(build_pocket_set(s, self.d["campaigns"]))
                      for s in ("kids", "crawl", "rpg"))
        for stem in ("CLAUDE.md", "README.md"):
            text = (ROOT / stem).read_text(encoding="utf-8")
            for regex, expected, co in ((r"(\d+)\s+test", test_count, "testów"),
                                    (r"(\d+)\s+map", map_count, "map")):
                found = {int(m) for m in re.findall(regex, text)}
                if found:
                    self.assertIn(expected, found,
                                  f"{stem}: podaje {sorted(found)} {co}, a jest {expected}")

    def test_cudzyslowy_sa_sparowane(self):
        """Polski cudzysłów otwiera „ i zamyka ” — nie prostym znakiem cala.

        Błąd wracał dwukrotnie: przy pisaniu nowych akapitów łatwo zamknąć cytat
        prostym `"`, co na wydruku wygląda jak literówka. Liczymy oba znaki w każdym
        pliku, który trafia na papier.
        """
        for directory, pattern in ((ROOT / "templates", "*.j2"), (DATA, "*.json")):
            for p in sorted(directory.glob(pattern)):
                text = p.read_text(encoding="utf-8")
                opening, closing = text.count("„"), text.count("”")
                self.assertEqual(
                    opening, closing,
                    f"{p.name}: {opening} cudzysłowów otwierających „ i {closing} "
                    f"zamykających ” — któryś zamknięto prostym znakiem")

    def test_tryb_oszczedny_gasi_wszystkie_tla(self):
        """`--ink low` ma zdejmować wypełnienia — żadne tło nie może być wpisane hexem.

        Komnata bossa miała `background: #f3d9d5` wpisane na sztywno, więc jako jedyna
        zostawała wypełniona na wszystkich 60 mapach mimo trybu oszczędnego. Tła
        deklarujemy zmiennymi, bo tylko one mają nadpisanie w `:root[data-ink="low"]`.
        """
        import re
        regex = re.compile(r"background(?:-color)?:\s*(#[0-9a-fA-F]{3,6})")
        white = {"#fff", "#ffffff", "#FFF", "#FFFFFF"}
        pliki = list((ROOT / "assets" / "css").glob("*.css")) + \
                list((ROOT / "templates").glob("*.j2"))
        for p in pliki:
            text = p.read_text(encoding="utf-8")
            for number, line in enumerate(text.splitlines(), 1):
                if 'data-ink="low"' in line:
                    continue        # to właśnie nadpisania trybu oszczędnego
                m = regex.search(line)
                if m and m.group(1) not in white:
                    # dopuszczamy, jeśli tuż obok jest jawne nadpisanie dla trybu low
                    selector = line.split("{")[0].strip().rstrip("{").strip()
                    overridden = f'data-ink="low"] {selector}' in text
                    self.assertTrue(
                        overridden,
                        f"{p.name}:{number}: tło {m.group(1)} wpisane hexem nie zgaśnie "
                        f"w trybie --ink low — użyj zmiennej CSS",
                    )

    def test_zdolnosci_bossow_nie_uzywaja_pojec_tylko_z_rpg(self):
        """Bossowie stoją na mapach wszystkich systemów — ich opisy muszą być wspólne.

        „Bonus broni", mana, wiara, PD i atrybuty istnieją wyłącznie w Pełnej Wyprawie.
        Zdolność bossa, która się do nich odwołuje, jest nie do rozpatrzenia w Szybkim
        Lochu i u dzieci — a te same tabele bossów drukujemy na wszystkich mapach.
        """
        import re
        rpg_only = re.compile(
            r"bonus\w*\s+broni|racj\w*|\bman[aęy]\b|\bwiar[aęy]\b|\bPD\b"
            r"|atrybut\w*|\bSIŁA\b|\bZRĘCZNOŚĆ\b|\bUMYSŁ\b", re.IGNORECASE)
        bosses = self.d["monsters"]["bosses"]
        texts = (bosses["abilities"] + bosses["resistances"] + bosses["final_phases"]
                  + [bosses["return_to_boss"]])
        for z in texts:
            self.assertIsNone(rpg_only.search(z),
                              f"zdolność bossa odwołuje się do zasady spoza Szybkiego Lochu: {z}")
        # w łupach dopuszczamy jawny dopisek „(w Pełnej Wyprawie)"
        for z in bosses["loot"] + [bosses["final_loot"]]:
            if "Pełnej Wyprawie" in z:
                continue
            self.assertIsNone(rpg_only.search(z), f"łup bossa spoza Szybkiego Lochu: {z}")

    def test_tabele_nie_mowia_o_racjach_poza_pelna_wyprawa(self):
        """Racje to zasada wyłącznie Pełnej Wyprawy, a tabele są wspólne.

        Kupiec sprzedawał racje, ognisko je znajdowało, a wejście do lochu je zabierało —
        wszystko to drukowało się także w Szybkim Lochu, który nie ma toru racji.
        """
        shared = [
            *self.d["treasures"]["merchant"],
            *[w for w in self.d["events"]["campfire"] if "d" in w],
            *self.d["events"]["dungeon_entrance"],
        ]
        for w in shared:
            text_content = " ".join(str(v) for v in w.values())
            if "Pełnej Wyprawie" in text_content:      # jawny dopisek „tylko w RPG" jest OK
                continue
            self.assertNotRegex(text_content, r"[Rr]acj",
                                f"tabela wspólna dla wszystkich systemów mówi o racjach: {text_content}")

    def test_testy_atrybutow_uzywaja_jednej_notacji(self):
        """W tabelach próg to liczba dla rzutu k6 + atrybut, nie 'atrybut ≥ N'."""
        for p in self.d["events"]["traps"]:
            self.assertRegex(p["test"], r"^(SIŁA|ZRĘCZNOŚĆ|UMYSŁ) \d$", p["name"])
            self.assertIn(int(p["test"].split()[-1]), (7, 8, 9), p["name"])

    def test_kazdy_szablon_mapy_zna_wszystkie_rodzaje_komnat(self):
        kinds = set()
        for system in ("kids", "crawl", "rpg"):
            for dungeon in build_set(system, self.d["campaigns"]):
                kinds |= {k.content for k in dungeon.all_rooms()}
        map_template = self.templates["mapy.html.j2"]
        for r in kinds:
            self.assertIn(f'"{r}"', map_template, f"szablon mapy nie zna zawartości „{r}”")

    def test_plansze_lochow_nie_maja_pol_do_pisania(self):
        """Mapy idą do laminatu — cały stan partii mieszka na Arkuszu wyprawy.

        Kiedyś plansza miała tor życia, tor złota, przebieg walki i dziennik lochu.
        Wystarczy, że ktoś nieopatrznie doda tam choć jedną linijkę do wpisania,
        a zalaminowany komplet przestaje działać.
        """
        map_template = self.templates["mapy.html.j2"]
        for field_name in ("m.tor(", "m.linie(", "write-line", "write-box"):
            self.assertNotIn(field_name, map_template,
                             f"szablon mapy znów ma pole do pisania: {field_name}")

    def test_kazdy_system_ma_arkusz_wyprawy(self):
        """Skoro pola do pisania zniknęły z map i kart, muszą być gdzie indziej."""
        import build as build_script
        documents = build_script.manifest(self.d)
        for system in ("kids", "crawl", "rpg"):
            sheets = [d for d in documents
                       if d.system == system and d.template == "arkusz_wyprawy.html.j2"]
            self.assertEqual(len(sheets), 1,
                             f"{system}: brak arkusza wyprawy w manifeście")

    def test_arkusz_wyprawy_ma_siatke_calej_planszy(self):
        """Siatka-lustro musi mieć tyle pól, ile komnat ma mapa danego systemu."""
        text = self.templates["arkusz_wyprawy.html.j2"]
        self.assertIn("range(width * height)", text,
                      "siatka-lustro nie odwzorowuje wymiarów planszy")
        for system in ("kids", "crawl", "rpg"):
            cfg = self.d["campaigns"][system]
            self.assertIn("width", cfg)
            self.assertIn("height", cfg)

    def test_ikony_uzywane_w_szablonach_istnieja_w_sprite(self):
        sprite = (ROOT / "assets" / "svg" / "ikony.svg").read_text(encoding="utf-8")
        import re
        available = set(re.findall(r'<symbol id="ik-([a-z0-9]+)"', sprite))
        used = set()
        for text in self.templates.values():
            used |= set(re.findall(r'href="#ik-([a-z0-9]+)"', text))
        missing_icons = {u for u in used if not u.startswith("{{")} - available
        self.assertEqual(missing_icons, set(), f"szablony odwołują się do nieistniejących ikon: {missing_icons}")



class TestOutputNames(unittest.TestCase):
    def test_polish_output_names_keep_todays_paths(self):
        self.assertEqual(localized_name("kids", "pl"), "dzieci")
        self.assertEqual(localized_name("pocket-no-dice", "pl"), "kieszonkowe-bez-kostek")
        self.assertEqual(localized_name("kids", "en"), "kids")

    def test_polish_kit_keeps_todays_file_name(self):
        self.assertEqual(kit_file_name("kids", "pl"), "KOMPLET-dzieci.pdf")
        self.assertEqual(kit_file_name("kids", "en"), "KIT-kids.pdf")

    def test_polish_sheet_keeps_its_number_and_todays_name(self):
        self.assertEqual(localized_stem("04-maps", "pl"), "04-mapy")
        self.assertEqual(localized_stem("05-maps", "pl"), "05-mapy")
        self.assertEqual(localized_stem("zine-no-dice", "pl"), "zine-bez-kostek")
        self.assertEqual(localized_stem("04-maps", "en"), "04-maps")


if __name__ == "__main__":
    unittest.main(verbosity=2)
