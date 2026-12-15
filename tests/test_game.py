#!/usr/bin/env python3
"""
Tests of the "Dungeons & Dice" kit.

    python3 -m unittest discover -s tests -v
    make test

Three layers:
  1. Data consistency: the tables have every result, nothing is empty.
  2. Map correctness: all 60 boards can be completed, the generator is deterministic.
  3. Balance: a bot plays hundreds of games; thresholds make sure the game becomes
     neither impossible nor boring, and that the difficulty really rises.
"""

from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "build"))

from dungeon import _bfs, generate, validate, build_pocket_set, build_set  # noqa: E402
import random_table  # noqa: E402
from i18n import SOURCE_LANGUAGE, load_translator  # noqa: E402
from output_names import kit_file_name, localized_name, localized_stem  # noqa: E402
import simulation  # noqa: E402

DATA = ROOT / "data"
DATA_FILES = ("monsters", "treasures", "events", "classes", "spells",
              "names", "campaigns", "drawing")
SYSTEMS = ("kids", "crawl", "rpg")
MONSTER_LEVELS = ("level1", "level2", "level3")
HASH_SEEDS = ("0", "1", "2")


def load_all() -> dict:
    return {n: json.loads((DATA / f"{n}.json").read_text(encoding="utf-8")) for n in DATA_FILES}


def outputs_under_hash_seeds(script: str) -> set[str]:
    """Runs `script` in fresh interpreters with different PYTHONHASHSEED values.

    One distinct output means the result does not depend on the order of iterating sets.
    """
    outputs = set()
    for hash_seed in HASH_SEEDS:
        environment = dict(os.environ, PYTHONHASHSEED=hash_seed)
        result = subprocess.run([sys.executable, "-c", script],
                                capture_output=True, text=True, env=environment, check=True)
        outputs.add(result.stdout.strip())
    return outputs


def without_tags(html: str) -> str:
    return re.sub(r"<[^>]+>", "", html)


class TestData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = load_all()

    def test_every_data_file_parses(self):
        for name in DATA_FILES:
            self.assertIn(name, self.d, f"{name}.json is missing")

    def test_2d6_tables_cover_every_result(self):
        """A 2d6 table must have rows 2-12, otherwise a roll lands on nothing."""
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
            sums = sorted(row["sum"] for row in table)
            self.assertEqual(sums, list(range(2, 13)), f"{name}: missing results {set(range(2, 13)) - set(sums)}")

    def test_d6_tables_have_six_entries(self):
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
            dice_values = sorted(row["d"] for row in table if "d" in row)
            self.assertEqual(dice_values, ["1", "2", "3", "4", "5", "6"], f"{name}: wrong d6 numbering")

    def test_monsters_have_sensible_stats(self):
        for level in MONSTER_LEVELS:
            for monster in self.d["monsters"][level]:
                self.assertGreaterEqual(monster["life"], 1, f"{monster['name']}: life < 1")
                self.assertLessEqual(monster["life"], 8, f"{monster['name']}: too much life for a d6 fight")
                self.assertGreaterEqual(monster["attack"], 0)
                self.assertLessEqual(monster["attack"], 3, f"{monster['name']}: attack > +3 makes the fight hopeless")
                self.assertTrue(monster["ability_text"].strip(), f"{monster['name']}: empty ability text")

    def test_monster_levels_get_stronger(self):
        def average(level, field_name):
            return sum(row[field_name] for row in self.d["monsters"][level]) / 11

        self.assertLess(average("level1", "life"), average("level2", "life"))
        self.assertLess(average("level2", "life"), average("level3", "life"))
        self.assertLess(average("level1", "attack"), average("level3", "attack"))

    def test_final_boss_is_the_hardest(self):
        """The finale of a quest must not be easier than the guardian of the fifth map.

        The ladder must also rise at every step: map 5 and map 6 once had
        exactly the same boss (9 life, ATTACK +3), while the hero kept growing,
        so the finale came out EASIER in the simulation than the map before it.
        """
        for system, stats in self.d["monsters"]["bosses"]["systems"].items():
            regular_stats, final_boss = stats["regular"], stats["final"]
            if system == "kids":
                # for kids every boss has the same 3 hearts and does not attack: on purpose,
                # because all the difficulty sits in the d6 roll and nothing else
                self.assertEqual({*regular_stats["life"], final_boss["life"]}, {3}, system)
                continue
            self.assertGreater(final_boss["life"], max(regular_stats["life"][:5]), system)
            self.assertGreaterEqual(final_boss["attack"], max(regular_stats["attack"][:5]), system)
            for i in range(4):
                self.assertLessEqual(regular_stats["life"][i], regular_stats["life"][i + 1],
                                     f"{system}: boss life drops on map {i + 2}")
                self.assertLessEqual(regular_stats["attack"][i], regular_stats["attack"][i + 1],
                                     f"{system}: boss ATTACK drops on map {i + 2}")

    def test_boss_stats_fit_their_system(self):
        """A boss must be beatable by a hero of THIS system, not of any system.

        A shared boss with 9 life / ATTACK +3 gave Quick Dungeon 29 % wins and on average
        48 returns to a campfire per map: a hero with ATTACK 2 needed ~32 rounds, and died
        after ~14. We check that the toughest boss of each system loses the race
        for rounds against a typical hero of that system.
        """
        # The hero as they really face the finale: after five maps of collecting
        # (measured by simulating the quest: crawl ~ATTACK 3, RPG ~ATTACK 5 from chest bonuses).
        typical = {"crawl": (3, 7, 2), "rpg": (5, 15, 3)}   # ATTACK, LIFE, DEFENSE
        for system, (hero_attack, hero_life, hero_defense) in typical.items():
            final_boss = self.d["monsters"]["bosses"]["systems"][system]["final"]
            won = sum(1 for x in range(1, 7) for y in range(1, 7) if x + hero_attack > y + final_boss["attack"]) / 36
            lost = sum(1 for x in range(1, 7) for y in range(1, 7) if y + final_boss["attack"] > x + hero_attack) / 36
            rounds_for_boss = final_boss["life"] / won if won else 1e9
            rounds_to_death = (hero_life + hero_defense) / lost if lost else 1e9
            self.assertLess(rounds_for_boss, rounds_to_death * 2.5,
                            f"{system}: the final boss {final_boss['life']}/+{final_boss['attack']} needs "
                            f"~{rounds_for_boss:.0f} rounds, and the hero dies after ~{rounds_to_death:.0f}")

    def test_campaigns_have_every_map(self):
        campaigns = self.d["campaigns"]
        self.assertEqual(sum(len(quest["maps"]) for quest in campaigns["crawl"]["quests"]), 24)
        self.assertEqual(sum(len(quest["maps"]) for quest in campaigns["rpg"]["quests"]), 24)
        self.assertEqual(sum(len(quest["maps"]) for quest in campaigns["kids"]["quests"]), 12)
        for system in SYSTEMS:
            for quest in campaigns[system]["quests"]:
                self.assertTrue(quest["boss"].strip())
                for map_entry in quest["maps"]:
                    self.assertTrue(map_entry["name"].strip())

    def test_map_names_are_unique(self):
        for system in SYSTEMS:
            map_names = [m["name"] for quest in self.d["campaigns"][system]["quests"] for m in quest["maps"]]
            self.assertEqual(len(map_names), len(set(map_names)), f"{system}: repeated map names")


class TestDungeonGenerator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.campaigns = json.loads((DATA / "campaigns.json").read_text(encoding="utf-8"))
        cls.dungeon_sets = {s: build_set(s, cls.campaigns) for s in SYSTEMS}

    def test_every_map_passes_validation(self):
        errors = []
        for system, dungeons in self.dungeon_sets.items():
            for dungeon in dungeons:
                errors += [f"[{system}] {error}" for error in validate(dungeon)]
        self.assertEqual(errors, [], "maps with errors:\n" + "\n".join(errors))

    def test_map_count(self):
        self.assertEqual(len(self.dungeon_sets["kids"]), 12)
        self.assertEqual(len(self.dungeon_sets["crawl"]), 24)
        self.assertEqual(len(self.dungeon_sets["rpg"]), 24)

    def test_generator_is_deterministic(self):
        """The same seed must give the same board, otherwise the print stops matching."""
        a = generate(seed=4242)
        b = generate(seed=4242)
        self.assertEqual(
            [(room.x, room.y, room.content, sorted(room.exits)) for room in a.all_rooms()],
            [(room.x, room.y, room.content, sorted(room.exits)) for room in b.all_rooms()],
        )

    def test_generator_does_not_depend_on_pythonhashseed(self):
        """The same seed must give the same board in another process as well.

        `Room.exits` is a set of strings, so the order of iterating it depends
        on PYTHONHASHSEED. When the BFS walked it without sorting, every `make all`
        could generate different maps under the same number and seed, and the boards
        go into lamination, so they must be reproducible down to the room.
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
        fingerprints = outputs_under_hash_seeds(script)
        self.assertEqual(len(fingerprints), 1,
                         f"the generator gives different maps depending on PYTHONHASHSEED: {fingerprints}")

    def test_example_game_does_not_cut_text(self):
        """Journal entries must carry the full sentences from `data/*.json`.

        The riddle text used to be cut hard after 70 characters, so nine of
        the eleven riddles reached the sheet broken off in the middle of a word ("…skrytka
        z klejno…"). Other entries run to 170 characters and fit without a problem.
        """
        import example_game  # noqa: PLC0415
        data = load_all()
        for system in ("crawl", "rpg"):
            result = example_game.template_data(system, data, load_translator(SOURCE_LANGUAGE).translate)
            for step in result["steps"]:
                clean = without_tags(step["description"])
                self.assertNotIn("…", clean,
                                 f"{system}: a journal entry broken off with an ellipsis: {clean}")
            # every text from the data that reached the journal must be complete
            all_descriptions = " ".join(without_tags(step["description"]) for step in result["steps"])
            for riddle in data["events"]["riddles"]:
                opening = riddle["text"][:25]
                if opening in all_descriptions:
                    self.assertIn(riddle["text"], all_descriptions,
                                  f"{system}: the riddle \"{opening}…\" reached the journal cut short")

    def test_example_game_does_not_depend_on_pythonhashseed(self):
        """The "example game" sheet must come out identical on every build.

        The same problem as in the generator: the bot's BFS walked the `exits` set without
        sorting, so with equally short routes it picked one or the other.
        The sheet showed a game of 19 turns and 29 gold one time, 22 turns and 33 gold the next,
        and it is a print meant to describe one specific game.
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
        fingerprints = outputs_under_hash_seeds(script)
        self.assertEqual(len(fingerprints), 1,
                         f"the example changes depending on PYTHONHASHSEED: {fingerprints}")

    def test_different_seeds_give_different_maps(self):
        a = generate(seed=1)
        b = generate(seed=2)
        self.assertNotEqual([room.content for room in a.all_rooms()], [room.content for room in b.all_rooms()])

    def test_seeds_are_unique_across_systems(self):
        seeds = [dungeon.seed for dungeons in self.dungeon_sets.values() for dungeon in dungeons]
        self.assertEqual(len(seeds), len(set(seeds)), "two maps share a seed, so they would be identical")

    def test_boss_is_always_far_from_the_entrance(self):
        """What counts is the length of the route, not the straight-line distance: the boss
        is sometimes right next to the entrance, but walled off and reachable only by a detour."""
        for system, dungeons in self.dungeon_sets.items():
            for dungeon in dungeons:
                distance = _bfs(dungeon.rooms, dungeon.width, dungeon.height, dungeon.start)
                minimum = 6 if system == "kids" else 8
                self.assertGreaterEqual(
                    distance[dungeon.boss], minimum,
                    f"[{system}] map {dungeon.number}: only {distance[dungeon.boss]} rooms to the boss",
                )

    def test_every_map_has_an_entrance_a_boss_a_key_and_a_door(self):
        for system, dungeons in self.dungeon_sets.items():
            for dungeon in dungeons:
                counts = dungeon.content_counts()
                for content in ("entrance", "boss", "key", "door"):
                    self.assertEqual(counts.get(content), 1, f"[{system}] map {dungeon.number}: {content}")

    def test_difficulty_rises_within_a_quest(self):
        """More strong monsters and fewer campfires on the later maps of a quest."""
        def average(dungeons, content):
            return sum(dungeon.content_counts().get(content, 0) for dungeon in dungeons) / len(dungeons)

        for system in ("crawl", "rpg"):
            first_maps = [dungeon for dungeon in self.dungeon_sets[system] if dungeon.difficulty == 1]
            last_maps = [dungeon for dungeon in self.dungeon_sets[system] if dungeon.difficulty == 6]
            self.assertLess(average(first_maps, "monster3"), average(last_maps, "monster3"), system)
            self.assertGreaterEqual(average(first_maps, "campfire"), average(last_maps, "campfire"), system)


class TestBalance(unittest.TestCase):
    """The bot plays games and checks that the game stays within the intended limits."""

    # 15 repeats is too small a sample: with that few games the RPG difficulty gap came out
    # 13 pp one time and 17 pp the next against a 15 pp threshold, so the test failed at random. Only from ~60
    # repeats does the measurement settle on the real value (16-20 pp) whatever the seed
    # of the simulation. It costs about 30 s per `make test`, which is what stability is worth.
    REPEATS = 60
    THRESHOLDS = {
        # system: (min % wins, max % wins, max % total defeats)
        # Little Heroes promise outright on the sheet: "in this game you cannot lose
        # for good", so a child without a campfire goes back to the start instead of ending the game. The share
        # of wins is therefore 100 % by definition there and measures nothing; whether the game
        # is bearable is decided by the cost (see test_kids_finish_without_wearing_out).
        "kids": (99.0, 100.0, 0.0),
        "crawl": (55.0, 88.0, 30.0),
        "rpg": (70.0, 95.0, 20.0),
    }

    @classmethod
    def setUpClass(cls):
        cls.data = {n: json.loads((DATA / f"{n}.json").read_text(encoding="utf-8"))
                    for n in ("monsters", "treasures", "events", "classes", "spells", "campaigns")}
        cls.results = {}
        for system in SYSTEMS:
            dungeons, by_map, by_class = simulation.simulate(system, cls.REPEATS, cls.data, seed=999)
            cls.results[system] = (dungeons, by_map, by_class)

    def _all_results(self, system):
        _, by_map, _ = self.results[system]
        return [game for games in by_map.values() for game in games]

    def _games_at_position(self, system, is_at_position):
        dungeons, by_map, _ = self.results[system]
        return [game for dungeon in dungeons if is_at_position(dungeon) for game in by_map[dungeon.number]]

    def test_win_rate_is_within_range(self):
        for system, (minimum, maximum, _) in self.THRESHOLDS.items():
            p = simulation.percent(self._all_results(system), "won")
            self.assertGreaterEqual(p, minimum, f"{system}: the game is too hard ({p:.1f} % wins)")
            self.assertLessEqual(p, maximum, f"{system}: the game is too easy ({p:.1f} % wins)")

    def test_total_defeats_stay_under_control(self):
        for system, (_, _, maximum) in self.THRESHOLDS.items():
            p = simulation.percent(self._all_results(system), "total_defeat")
            self.assertLessEqual(p, maximum, f"{system}: {p:.1f} % of games end with no chance to come back")

    def test_kids_finish_without_wearing_out(self):
        """For kids we measure the cost, not the win, because losing is impossible.

        A sensible game for a small child is one in which the full set of hearts is lost
        at most once or twice per map, and the difficulty still rises towards the finale.
        """
        dungeons, by_map, _ = self.results["kids"]
        for dungeon in dungeons:
            returns = simulation.mean(by_map[dungeon.number], "deaths")
            self.assertLess(returns, 3.0,
                            f"map {dungeon.number} \"{dungeon.name}\": on average {returns:.1f} "
                            f"losses of all hearts, too many for Little Heroes")
        last_position = max(dungeon.difficulty for dungeon in dungeons)
        first_maps = self._games_at_position("kids", lambda dungeon: dungeon.difficulty == 1)
        last_maps = self._games_at_position("kids", lambda dungeon: dungeon.difficulty == last_position)
        self.assertGreater(simulation.mean(last_maps, "deaths"),
                           simulation.mean(first_maps, "deaths"),
                           "the last map of a kids' quest is not harder than the first")

    def test_backpack_holds_no_more_than_its_slots(self):
        """In Quick Dungeon the backpack is a hard limit, in the RPG overloading costs.

        Items from a chest raised the slots used without checking the capacity, so
        the hero carried seven things in a three-slot backpack and paid nothing for it.
        The sheet says plainly: "3 SLOTS: that is how many items you can carry" and "overloading
        past 8 gives −1 to all rolls".
        """
        for system in ("crawl", "rpg"):
            dungeons = build_set(system, self.data["campaigns"])
            rng = random.Random(7)
            for hero in simulation.heroes_for(system, self.data["classes"]):
                hero.reset()
                for dungeon in dungeons[:6]:
                    hero.reset_map()
                    simulation.play_game(rng, dungeon, hero, self.data)
                    if system == "crawl":
                        self.assertLessEqual(
                            hero.slots_used, hero.slots,
                            f"{hero.name}: {hero.slots_used} items in the backpack for {hero.slots} slots")
                    self.assertLessEqual(
                        hero.potions, hero.potion_limit,
                        f"{hero.name}: {hero.potions} potions over the limit of {hero.potion_limit}")
                    self.assertLessEqual(hero.life, hero.max_life, f"{hero.name}: life over the maximum")
                    self.assertGreaterEqual(hero.gold, 0, f"{hero.name}: negative gold")

    def test_no_map_is_unbeatable(self):
        for system in self.THRESHOLDS:
            dungeons, by_map, _ = self.results[system]
            for dungeon in dungeons:
                p = simulation.percent(by_map[dungeon.number], "won")
                self.assertGreater(p, 5.0, f"[{system}] map {dungeon.number} \"{dungeon.name}\": only {p:.1f} % wins")

    def test_difficulty_really_rises(self):
        """The finale of a quest must cost clearly more than its start.

        We measure the cost, not the share of wins. The simulator takes one character through
        the whole quest, as the rules say ("a character goes through the whole quest,
        grows stronger, but the dungeon gets harder too"). So the hero enters map 6
        with what five maps gave them, and map 1 with nothing at all, and the share of wins on its own
        then compares two different characters, not two maps. What has to rise is the effort:
        the number of fights, rounds and returns to a campfire.
        """
        for system in ("crawl", "rpg"):
            first_maps = self._games_at_position(system, lambda dungeon: dungeon.difficulty == 1)
            last_maps = self._games_at_position(system, lambda dungeon: dungeon.difficulty == 6)
            # The number of fights is a blind measure: on later maps stronger monsters
            # REPLACE weaker ones instead of adding to them, so the counter barely moves
            # (crawl ×1.07), even though fights last half as long again. We count rounds.
            for field_name, name in (("fight_rounds", "fight rounds"), ("deaths", "returns to a campfire")):
                s1 = simulation.mean(first_maps, field_name)
                s6 = simulation.mean(last_maps, field_name)
                self.assertGreater(s6, s1 * 1.15,
                                   f"{system}: map 6 needs {s6:.1f} {name} against {s1:.1f} "
                                   f"on map 1, so the finale is not harder")
            # and it must not be the other way round: the finale is to be the least often won map of a quest
            p1 = simulation.percent(first_maps, "won")
            p6 = simulation.percent(last_maps, "won")
            # A tolerance, because the remaining difference is structural: map 1 is played by a character
            # at level 1 without equipment, map 6 by one fully equipped after five
            # maps. The real content of the test is the rising fights and returns above;
            # this condition only makes sure the finale is not glaringly easier.
            self.assertLess(p6, p1 + 4.0,
                            f"{system}: map 6 ({p6:.1f} %) comes out clearly easier "
                            f"than map 1 ({p1:.1f} %)")

    def test_final_boss_is_not_a_grind(self):
        """The finale is to be a fight, not a marathon of returns to a campfire.

        With a boss that healed fully after each of your deaths, map 6
        of Quick Dungeon needed on average 48 returns: the hero came back with half their life
        against an opponent with full life and lost over and over. The rule "the boss's wounds stay"
        (it gets back only 2 life) brought that down to a few attempts.
        """
        for system in ("crawl", "rpg"):
            last_maps = self._games_at_position(system, lambda dungeon: dungeon.difficulty == 6)
            returns = simulation.mean(last_maps, "deaths")
            self.assertLess(returns, 15.0,
                            f"{system}: the finale needs on average {returns:.1f} returns to a campfire")

    def test_no_class_is_useless(self):
        for system in self.THRESHOLDS:
            _, _, by_class = self.results[system]
            results = {name: simulation.percent(games, "won") for name, games in by_class.items()}
            weakest = min(results.values())
            spread = max(results.values()) - weakest
            self.assertGreater(weakest, 45.0, f"{system}: the weakest class has {weakest:.1f} %: {results}")
            self.assertLess(spread, 40.0, f"{system}: the classes spread {spread:.1f} pp: {results}")

    def test_game_does_not_drag_on(self):
        for system in self.THRESHOLDS:
            turns = simulation.mean(self._all_results(system), "turns")
            self.assertLess(turns, 150, f"{system}: on average {turns:.0f} turns per game, too long")

    def test_player_reaches_the_boss_with_life_to_spare(self):
        """If the hero faces the boss on their last life, the fight is a fiction."""
        for system in self.THRESHOLDS:
            won_games = [game for game in self._all_results(system) if game.won]
            average = sum(game.life_before_boss for game in won_games) / len(won_games)
            self.assertGreater(average, 2.0, f"{system}: on average {average:.1f} life before the boss")


class TestFightsAreWinnable(unittest.TestCase):
    """A monster's stats must give a fresh hero a chance.

    The map simulation used to ignore special abilities, so it once let through monsters
    regenerating 1 life per round: mathematically unbeatable. This test
    guards the base stats, and `test_abilities_are_not_unlimited` the ability texts.
    """

    REPEATS = 4000
    # the Quick Dungeon Warrior
    HERO_LIFE, HERO_ATTACK, HERO_DEFENSE = 7, 2, 1
    # a hero with what the quest really gave them: +2 ATTACK and +1 DEFENSE from chests
    EQUIPPED_HERO_ATTACK, EQUIPPED_HERO_DEFENSE = 4, 2

    @classmethod
    def setUpClass(cls):
        cls.monsters = json.loads((DATA / "monsters.json").read_text(encoding="utf-8"))

    def win_chance(self, monster_life, monster_attack, hero_attack=HERO_ATTACK, hero_defense=HERO_DEFENSE):
        rng = random.Random(2024)
        won_games = 0
        for _ in range(self.REPEATS):
            monster_life_left, hero_life, shield = monster_life, self.HERO_LIFE, hero_defense
            while monster_life_left > 0 and hero_life > 0:
                hero_total = rng.randint(1, 6) + hero_attack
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

    def test_every_monster_gives_a_fresh_hero_a_chance(self):
        for level in MONSTER_LEVELS:
            for monster in self.monsters[level]:
                chance = self.win_chance(monster["life"], monster["attack"])
                self.assertGreater(
                    chance, 25.0,
                    f"{monster['name']} (L{monster['life']} A+{monster['attack']}): only {chance:.1f} % chance; "
                    f"with opposed d6 rolls that is a fight with no way out")

    def test_final_boss_can_be_beaten_after_a_quest(self):
        """Nobody reaches the finale with a fresh hero, only after five maps.

        So we count a hero with real gains: +2 ATTACK and +1 DEFENSE from chests.
        A fresh Warrior has about 4 % against it, and so it should be: the finale needs preparation.
        """
        final_boss = self.monsters["bosses"]["systems"]["crawl"]["final"]
        chance = self.win_chance(final_boss["life"], final_boss["attack"],
                                 hero_attack=self.EQUIPPED_HERO_ATTACK, hero_defense=self.EQUIPPED_HERO_DEFENSE)
        self.assertGreater(chance, 40.0, f"the final boss, even for an equipped hero: {chance:.1f} %")

    def test_abilities_are_not_unlimited(self):
        """Regeneration or damage reduction without a limit makes the fight impossible."""
        forbidden = ("na rundę", "każdej rundy", "co rundę", "na koniec każdej")
        for level in MONSTER_LEVELS:
            for monster in self.monsters[level]:
                ability_text = monster["ability_text"].lower()
                if "regener" in ability_text or "heals" in ability_text:
                    for phrase in forbidden:
                        self.assertNotIn(
                            phrase, ability_text,
                            f"{monster['name']}: healing without a limit (\"{phrase}\"): "
                            f"the monster heals faster than it can be wounded")
                if "odejmij 1 od każdego" in ability_text:
                    self.fail(f"{monster['name']}: a constant damage reduction cancels hits (they deal 1)")


class TestRandomNumberTable(unittest.TestCase):
    """The table replaces dice in the pocket edition, so it must be truly random."""

    def test_sequence_passes_its_own_check(self):
        self.assertEqual(random_table.validate(), [])

    def test_distribution_is_uniform(self):
        flat = [x for pair in random_table.roll_pairs() for x in pair]
        tally = Counter(flat)
        expected = len(flat) / 6
        for value in range(1, 7):
            self.assertLess(abs(tally[value] - expected) / expected, 0.10,
                            f"value {value}: {tally[value]} instead of ~{expected:.0f}")

    def test_blocks_have_the_right_shape(self):
        blocks_list = random_table.blocks()
        self.assertEqual(len(blocks_list), 4)
        for block in blocks_list:
            self.assertEqual(len(block["rows"]), random_table.ROWS)
            for row in block["rows"]:
                self.assertEqual(len(row), random_table.COLUMNS)
                for first_die, second_die in row:
                    self.assertIn(first_die, range(1, 7))
                    self.assertIn(second_die, range(1, 7))

    def test_cell_numbering_is_continuous(self):
        blocks_list = random_table.blocks()
        for i, block in enumerate(blocks_list):
            self.assertEqual(block["first"], i * random_table.PER_BLOCK + 1)

    def test_sequence_is_deterministic(self):
        self.assertEqual(random_table.roll_pairs(), random_table.roll_pairs())


class TestRulesMatchData(unittest.TestCase):
    """Catches a gap between what the rules say and what the game computes."""

    @classmethod
    def setUpClass(cls):
        cls.d = load_all()
        cls.templates = {p.name: p.read_text(encoding="utf-8")
                         for p in (ROOT / "templates").glob("*.j2")}

    def test_rpg_attack_formula_matches_the_sheets(self):
        """The sheets must describe the formula that ATTACK is really computed with.

        Three sheets once printed "ATTACK = STRENGTH + weapon bonus", while the data and the simulator
        computed "weapon bonus + half the attribute". For the Warrior that is a difference of 3 against 5,
        that is 58 % instead of 83 % chance of winning a round: the whole tuned RPG balance
        drifted away from what the player has on paper. The test grepped back then
        for the phrase "weapon bonus" alone, so it did not see this.
        """
        for hero_class in self.d["classes"]["rpg"]:
            self.assertIn("weapon_bonus", hero_class, f"{hero_class['name']}: no weapon bonus")
            self.assertIn(hero_class["attack_attribute"], hero_class["attributes"])

        # the sheets must speak of half the attribute, not of the attribute itself
        for name in ("rules_rpg.html.j2", "classes_spells.html.j2", "zine_rpg.html.j2"):
            text = self.templates[name].replace("\n", " ")
            self.assertIn("połowa SIŁY", text,
                          f"{name}: the ATTACK description does not speak of half the attribute")
            self.assertNotRegex(
                text, r"ATAK</b>\s*=\s*SIŁA",
                f"{name}: the old formula \"ATTACK = STRENGTH + weapon\" is still there",
            )

        # and the formula from the data must agree with what the simulator computes.
        # The simulator allocates 2 starting points, because the rules require it and a hero
        # does not exist without them, which is why we compute ATTACK after the allocation.
        for hero, hero_class in zip(simulation.heroes_for("rpg", self.d["classes"]), self.d["classes"]["rpg"]):
            attributes_now = dict(hero_class["attributes"])
            allocated = hero_class.get("starting_allocation", {})
            self.assertEqual(sum(allocated.values()), 2, f"{hero_class['name']}: the allocation ≠ 2 points")
            for name, count in allocated.items():
                attributes_now[name] += count
                self.assertLessEqual(attributes_now[name], 5, f"{hero_class['name']}: {name} over the limit of 5")
            expected = hero_class["weapon_bonus"] + attributes_now[hero_class["attack_attribute"]] // 2
            self.assertEqual(hero.attack, expected, f"{hero_class['name']}: the simulator computes ATTACK differently")

    def test_slot_limit_matches_the_sheets(self):
        """The number of slots in the data must be the same one the rules print.

        The slot limit used to exist only on paper: the simulator did not know it and the hero
        reached the finale with 28 potions, so no boss was a threat
        (98 % wins in Full Quest).
        """
        expected = {"crawl": (3, "rules_crawl.html.j2", "3 SLOTY"),
                    "rpg": (8, "rules_rpg.html.j2", "8 slotów")}
        for group, (count, template, phrase) in expected.items():
            for hero_class in self.d["classes"][group]:
                self.assertEqual(hero_class["slots"], count, f"{group}/{hero_class['name']}: a different number of slots")
                self.assertLess(hero_class["starting_slots"], hero_class["slots"],
                                f"{group}/{hero_class['name']}: the starting equipment alone fills the backpack")
            self.assertIn(phrase, self.templates[template],
                          f"{template} does not print the limit of {count} slots")

    def test_boss_regeneration_matches_the_rules(self):
        """The simulator must give the boss back as much life as the rules print.

        Every sheet said the boss "regains only 2 life", while the simulator gave back 3:
        the measured win rates belonged to a harder game than the one on paper.
        """
        printed = {"monsters.json": self.d["monsters"]["bosses"]["return_to_boss"]}
        printed |= {name: self.templates[name]
                    for name in ("rules_crawl.html.j2", "rules_rpg.html.j2", "example_game.html.j2")}
        for name, text in printed.items():
            stated = {int(count) for count in re.findall(r"odzyskuje\s+tylko\s+(?:<b>)?(\d+)", text)}
            self.assertEqual(stated, {simulation.BOSS_REGENERATION},
                             f"{name}: the boss regains {sorted(stated)} life, "
                             f"the simulator gives back {simulation.BOSS_REGENERATION}")

    def test_bosses_of_one_quest_do_not_repeat_abilities(self):
        """The ability and the loot come from the map's seed, not from its number in the quest.

        With the index "(map number − 1) % 6" all four Quest Lords had
        the same ability and the same loot, and so did the bosses of the first maps.
        """
        bosses = self.d["monsters"]["bosses"]
        for field_name in ("abilities", "loot"):
            self.assertGreaterEqual(len(bosses[field_name]), 12,
                                    f"too few {field_name} entries: 24 bosses will repeat them")

        def mix(seed):
            return (seed // 11 + seed) % len(bosses["abilities"])

        for system in ("crawl", "rpg"):
            dungeons = build_set(system, self.d["campaigns"])
            final_dungeons = [dungeon for dungeon in dungeons if dungeon.final]
            indexes = {mix(dungeon.seed) for dungeon in final_dungeons}
            self.assertEqual(len(indexes), len(final_dungeons),
                             f"{system}: the Quest Lords repeat abilities {sorted(indexes)}")
            for maps in (dungeons[i:i + 6] for i in range(0, len(dungeons), 6)):
                used_indexes = [mix(dungeon.seed) for dungeon in maps]
                self.assertEqual(len(set(used_indexes)), len(used_indexes),
                                 f"{system}: an ability repeats within one quest")

    def test_boss_wound_track_fits_the_toughest_boss(self):
        """The quest sheet must have enough boxes for the life of the toughest boss."""
        self.assertIn("toughest_boss_life", self.templates["quest_sheet.html.j2"],
                      "the boss wound track is written in by hand instead of computed from the data")

    def test_sheet_tracks_hold_real_values(self):
        """Every track of boxes must hold what the game actually produces.

        This bug came back three times: the mana track had 6 boxes against a maximum of 9, the track of
        boss fight rounds 10 against a real 15-20, and the gold track 20 against an average of
        over 100. A value that cannot be written down makes the whole sheet useless.
        """
        text = self.templates["quest_sheet.html.j2"]
        tracks = {}
        for label, expression in re.findall(
                # the label is plain, in _("…") or opens a {% trans %} block
                r'field-label-mini">(?:\{\{ _\("|\{% trans [^%]*%\})?([^<"{]+?)(?:\s*—[^<"]*?)?'
                r'(?:"\) \}\}|\{% endtrans %\})?</div>\s*'
                r'\{\{ m\.track\(([^,]+),', text):
            tracks.setdefault(label.strip(), []).append(expression.strip())

        classes = self.d["classes"]
        # maximum life: the base plus the growth from four level-ups
        max_life = max(c["base_life"] + 4 * c["per_level"]["life"] for c in classes["rpg"])
        max_mana = max(c["attributes"]["mind"] + c.get("starting_allocation", {}).get("mind", 0)
                       + 4 * c["per_level"]["mana"]
                       for c in classes["rpg"] if c["per_level"]["mana"])

        def capacities(label):
            """Every variant of the track with this label: the sheet has separate ones for kids."""
            expressions = tracks.get(label)
            self.assertIsNotNone(expressions, f"there is no \"{label}\" track on the quest sheet")
            out = []
            for expression in expressions:
                numbers = [int(x) for x in re.findall(r"\b(\d+)\b", expression)]
                if numbers:      # no number = a track computed from the data, guarded by another test
                    out.append(max(numbers))
            return out

        def check_capacity(label, minimum, description):
            capacity_found = capacities(label)
            if not capacity_found:
                return
            self.assertGreaterEqual(
                max(capacity_found), minimum,
                f"the \"{label}\" track has at most {max(capacity_found)} boxes, and {description} reaches {minimum}")

        check_capacity("Życie", max_life, "the maximum life of an RPG hero")
        check_capacity("Mana / wiara", max_mana, "the maximum mana")

        # gold must not be a track: real amounts run into the hundreds
        self.assertNotRegex(
            text, r'field-label-mini">Złoto</div>\s*\{\{ m\.track\(',
            "gold is written as a track of boxes: the average amount at the end of a map passes 100")

        # The number of monsters and campfires on the densest map. The sheet has two variants of the
        # monster track, a smaller one for kids and a larger one for the rest, so each system
        # is compared with the capacity it is meant to have.
        def most(systems, kind):
            return max(
                (sum(dungeon.content_counts().get(f"monster{i}", 0) for i in (1, 2, 3)) if kind == "monsters"
                 else dungeon.content_counts().get(kind, 0))
                for s in systems for dungeon in build_set(s, self.d["campaigns"]))

        capacity_found = sorted(capacities("Pokonane potwory"))
        self.assertGreaterEqual(len(capacity_found), 2, "the sheet lost one of the monster track variants")
        self.assertGreaterEqual(capacity_found[0], most(["kids"], "monsters"),
                                "the monster track for kids is too small")
        self.assertGreaterEqual(capacity_found[-1], most(["crawl", "rpg"], "monsters"),
                                "the monster track for crawl/RPG is too small")
        check_capacity("Wykorzystane ogniska", most(["crawl", "rpg"], "campfire"), "the number of campfires")

    def test_pocket_map_templates_know_every_room(self):
        """The mini maps in the booklet have their own icon dictionary, and it must be complete too.

        `IKONY[k.content]` under StrictUndefined breaks the whole build, and `_quotas(is_pocket=True)`
        generates a different set of rooms than the A4 maps that the test next to this one guards.
        """
        kinds = set()
        for system in SYSTEMS:
            for dungeon in build_pocket_set(system, self.d["campaigns"]):
                kinds |= {room.content for room in dungeon.all_rooms()}
        zine_template = self.templates["zine_game.html.j2"]
        for kind in kinds:
            self.assertIn(f'"{kind}"', zine_template,
                          f"the mini map template does not know the content \"{kind}\"")

    def test_simulator_skips_no_effect(self):
        """Every table entry must have a machine description, and the simulator must know it.

        The simulator used to read only `life` and `attack` from monsters, and treated abilities,
        traps, riddles, potions and room events as a flat rate ("±1 life").
        Thirty-one monster abilities and a hundred table entries did not go through
        the simulation at all, so the balance measured a game nobody plays. This test
        guards two things at once: that the data is complete and that the code interprets it.
        """
        monsters, treasures = self.d["monsters"], self.d["treasures"]
        events = self.d["events"]
        effect_tables = (("treasures/potion", treasures["potion"]),
                         ("treasures/altar", treasures["altar"]),
                         ("events/traps", events["traps"]),
                         ("events/riddles", events["riddles"]),
                         ("events/skull", events["skull"]),
                         ("events/web", events["web"]),
                         ("events/water", events["water"]),
                         ("events/dungeon_entrance", events["dungeon_entrance"]))

        # 1. every entry has a machine description
        for level in MONSTER_LEVELS:
            for monster in monsters[level]:
                self.assertIn("effect", monster, f"{monster['name']}: no `effect` field, "
                                                 f"the simulator will not see this ability")
        self.assertEqual(len(monsters["bosses"]["ability_effects"]),
                         len(monsters["bosses"]["abilities"]),
                         "the number of machine descriptions of boss abilities ≠ the number of texts")
        for name, table in effect_tables:
            for row in table:
                if "_rule" in row:
                    continue
                self.assertIn("sim_effect", row,
                              f"{name}: an entry without `sim_effect`, the simulator will skip it")

        # 2. the simulator interprets every key in use
        seen_keys = set()
        for level in MONSTER_LEVELS:
            for monster in monsters[level]:
                seen_keys |= set(monster["effect"])
        for effect_spec in monsters["bosses"]["ability_effects"]:
            seen_keys |= set(effect_spec)

        def collect(value):
            if isinstance(value, dict):
                for key, nested in value.items():
                    seen_keys.add(key)
                    collect(nested)
            elif isinstance(value, list):
                for nested in value:
                    collect(nested)

        for _, table in effect_tables:
            for row in table:
                collect(row.get("sim_effect", {}))

        source_code = (ROOT / "build" / "simulation.py").read_text(encoding="utf-8")
        unknown_keys = sorted(key for key in seen_keys if f'"{key}"' not in source_code)
        self.assertEqual(unknown_keys, [],
                         f"the simulator does not interpret the effect keys: {unknown_keys}")

    def test_machine_effect_matches_the_text(self):
        """`sim_effect` must say the same thing as the printed description.

        Since the simulator works on machine fields while the player reads the prose next to them,
        the two can drift apart silently: the text promises "permanently", and the effect gives
        a bonus for one map. This test ties them back together.
        """
        rules = [
            (r"tracisz \d+ życi|tracisz \d+ serc|strać \d+ życi", "life_loss", "losing life"),
            (r"tracisz (?:kolejkę|\d+ kolejk)", "lost_turns", "losing a turn"),
            (r"na stałe", "permanent_attack", "a permanent bonus"),
            (r"wracasz do wejścia", "return_to_entrance", "going back to the entrance"),
        ]
        events, treasures = self.d["events"], self.d["treasures"]
        pairs = ([(f"trap {e['sum']}", e["penalty"], e["sim_effect"]) for e in events["traps"]]
                 + [(f"riddle {e['sum']}", e["text"], e["sim_effect"]) for e in events["riddles"]]
                 + [(f"altar {e['d']}", e["effect"], e["sim_effect"]) for e in treasures["altar"]]
                 + [(f"potion {e['d']}", e["effect"], e["sim_effect"]) for e in treasures["potion"]])
        for key in ("skull", "web", "water", "dungeon_entrance"):
            pairs += [(f"{key} {e['d']}", e["text"], e["sim_effect"])
                      for e in events[key] if "d" in e]

        for name, text_content, effect_spec in pairs:
            effect_json = json.dumps(effect_spec, ensure_ascii=False)
            for regex, fragment, description in rules:
                is_in_text = re.search(regex, text_content, re.IGNORECASE) is not None
                is_in_effect = fragment in effect_json
                self.assertEqual(
                    is_in_text, is_in_effect,
                    f"{name}: \"{description}\" is in the text={is_in_text} and in the effect={is_in_effect}; "
                    f"the description and the machine record drifted apart: {text_content[:60]}")

        # a potion that promises a specific amount of life must heal that much
        for potion in treasures["potion"]:
            count = re.search(r"[Pp]rzywraca (\d)", potion["effect"])
            if count:
                self.assertEqual(potion["sim_effect"].get("heals"), int(count.group(1)),
                                 f"potion {potion['d']}: the text says {count.group(1)}, the effect something else")

    def test_once_per_fight_abilities_fire_once(self):
        """"Once per fight" in the description must mean once: checked by behaviour, not by grep.

        The boss's Scream ("once per fight, on a roll of 5-6, you miss the next round")
        fired on EVERY five or six, because the machine effect had no
        use counter. The version of this test that grepped the code did not catch it; this one counts rounds.
        """
        bosses = self.d["monsters"]["bosses"]
        pairs = list(zip(bosses["abilities"], bosses["ability_effects"]))
        pairs += [(monster["ability_text"], monster["effect"]) for level in MONSTER_LEVELS
                  for monster in self.d["monsters"][level]]
        for text_content, effect_spec in pairs:
            if "raz na walk" not in text_content.lower():
                continue
            # We do not measure the length of the fight: "summons" legally makes it longer, because it adds
            # life to the opponent. We count how many TIMES the ability fired.
            for fight_seed in range(40):
                hero = simulation.heroes_for("crawl", self.d["classes"])[0]
                hero.reset()
                hero.life = hero.max_life = 400      # will not die, so the fight lasts long
                state = {}
                simulation.fight(random.Random(fight_seed), hero, 40, 0,
                                 can_flee=False, effect=effect_spec, state=state)
                for key, count in state.get("ability_uses", {}).items():
                    self.assertLessEqual(
                        count, 1,
                        f"the ability \"{text_content[:45]}…\" says \"once per fight\", and `{key}` "
                        f"fired {count}× in one fight")

    def test_documentation_states_current_numbers(self):
        """The READMEs must not lie about the size of the kit.

        The number of tests, maps and documents grew several times, and the descriptions fell behind:
        the reader got "35 tests" when there were 57 and "60 maps" when there were 75.
        """
        test_count = unittest.defaultTestLoader.discover(str(ROOT / "tests")).countTestCases()
        map_count = sum(len(build_set(s, self.d["campaigns"]))
                        + len(build_pocket_set(s, self.d["campaigns"]))
                        for s in SYSTEMS)
        for document in ("README.md", "README.pl.md"):
            text = (ROOT / document).read_text(encoding="utf-8")
            for regex, expected, kind in ((r"(\d+)\s+test", test_count, "tests"),
                                          (r"(\d+)\s+map", map_count, "maps")):
                found = {int(m) for m in re.findall(regex, text)}
                if found:
                    self.assertIn(expected, found,
                                  f"{document}: states {sorted(found)} {kind}, and there are {expected}")

    def test_quotation_marks_are_paired(self):
        """A Polish quotation opens with „ and closes with ”, not with a straight inch mark.

        The bug came back twice: when writing new paragraphs it is easy to close a quote
        with a straight `"`, which looks like a typo on the print. We count both characters in every
        file that goes on paper.
        """
        for directory, pattern in ((ROOT / "templates", "*.j2"), (DATA, "*.json")):
            for p in sorted(directory.glob(pattern)):
                text = p.read_text(encoding="utf-8")
                opening, closing = text.count("„"), text.count("”")
                self.assertEqual(
                    opening, closing,
                    f"{p.name}: {opening} opening quotation marks „ and {closing} "
                    f"closing ” marks: one was closed with a straight character")

    def test_low_ink_mode_clears_every_background(self):
        """`--ink low` is to remove fills, so no background may be written as a hex value.

        The boss room had `background: #f3d9d5` written in by hand, so it alone
        stayed filled on all 60 maps despite the low-ink mode. Backgrounds
        are declared with variables, because only those have an override in `:root[data-ink="low"]`.
        """
        regex = re.compile(r"background(?:-color)?:\s*(#[0-9a-fA-F]{3,6})")
        white = {"#fff", "#ffffff", "#FFF", "#FFFFFF"}
        files = list((ROOT / "assets" / "css").glob("*.css")) + \
            list((ROOT / "templates").glob("*.j2"))
        for p in files:
            text = p.read_text(encoding="utf-8")
            for number, line in enumerate(text.splitlines(), 1):
                if 'data-ink="low"' in line:
                    continue        # these are the low-ink overrides themselves
                m = regex.search(line)
                if m and m.group(1) not in white:
                    # allowed when there is an explicit override for the low mode next to it
                    selector = line.split("{")[0].strip().rstrip("{").strip()
                    is_overridden = f'data-ink="low"] {selector}' in text
                    self.assertTrue(
                        is_overridden,
                        f"{p.name}:{number}: the background {m.group(1)} written as hex will not clear "
                        f"in --ink low mode; use a CSS variable",
                    )

    def test_boss_abilities_use_no_rpg_only_terms(self):
        """Bosses stand on the maps of every system, so their descriptions must be shared.

        "Weapon bonus", mana, faith, XP and attributes exist only in Full Quest.
        A boss ability that refers to them cannot be resolved in Quick
        Dungeon or by kids, and the same boss tables are printed on all the maps.
        """
        rpg_only = re.compile(
            r"bonus\w*\s+broni|racj\w*|\bman[aęy]\b|\bwiar[aęy]\b|\bPD\b"
            r"|atrybut\w*|\bSIŁA\b|\bZRĘCZNOŚĆ\b|\bUMYSŁ\b", re.IGNORECASE)
        bosses = self.d["monsters"]["bosses"]
        texts = (bosses["abilities"] + bosses["resistances"] + bosses["final_phases"]
                 + [bosses["return_to_boss"]])
        for text in texts:
            self.assertIsNone(rpg_only.search(text),
                              f"a boss ability refers to a rule from outside Quick Dungeon: {text}")
        # in the loot an explicit note "(w Pełnej Wyprawie)" is allowed
        for text in bosses["loot"] + [bosses["final_loot"]]:
            if "Pełnej Wyprawie" in text:
                continue
            self.assertIsNone(rpg_only.search(text), f"boss loot from outside Quick Dungeon: {text}")

    def test_tables_mention_rations_only_in_full_quest(self):
        """Rations are a rule of Full Quest only, and the tables are shared.

        The merchant sold rations, the campfire found them, and the dungeon entrance took them away:
        all of it was printed in Quick Dungeon too, which has no ration track.
        """
        shared = [
            *self.d["treasures"]["merchant"],
            *[row for row in self.d["events"]["campfire"] if "d" in row],
            *self.d["events"]["dungeon_entrance"],
        ]
        for row in shared:
            text_content = " ".join(str(v) for v in row.values())
            if "Pełnej Wyprawie" in text_content:      # an explicit "RPG only" note is fine
                continue
            self.assertNotRegex(text_content, r"[Rr]acj",
                                f"a table shared by all systems speaks of rations: {text_content}")

    def test_attribute_tests_use_one_notation(self):
        """In the tables a threshold is a number for a d6 roll + attribute, not 'attribute ≥ N'."""
        for trap in self.d["events"]["traps"]:
            self.assertRegex(trap["test"], r"^(SIŁA|ZRĘCZNOŚĆ|UMYSŁ) \d$", trap["name"])
            self.assertIn(int(trap["test"].split()[-1]), (7, 8, 9), trap["name"])

    def test_map_template_knows_every_room_kind(self):
        kinds = set()
        for system in SYSTEMS:
            for dungeon in build_set(system, self.d["campaigns"]):
                kinds |= {room.content for room in dungeon.all_rooms()}
        map_template = self.templates["maps.html.j2"]
        for kind in kinds:
            self.assertIn(f'"{kind}"', map_template, f"the map template does not know the content \"{kind}\"")

    def test_dungeon_boards_have_no_fields_to_write_in(self):
        """Maps go into lamination: the whole state of a game lives on the Quest sheet.

        The board once had a life track, a gold track, a fight log and a dungeon journal.
        It is enough for someone to carelessly add a single line to write in there,
        and the laminated kit stops working.
        """
        map_template = self.templates["maps.html.j2"]
        for field_name in ("m.track(", "m.lines(", "write-line", "write-box"):
            self.assertNotIn(field_name, map_template,
                             f"the map template has a field to write in again: {field_name}")

    def test_every_system_has_a_quest_sheet(self):
        """Since the fields to write in are gone from the maps and cards, they must be somewhere else."""
        import build as build_script
        documents = build_script.manifest(self.d, load_translator(SOURCE_LANGUAGE).translate)
        for system in SYSTEMS:
            sheets = [d for d in documents
                      if d.system == system and d.template == "quest_sheet.html.j2"]
            self.assertEqual(len(sheets), 1,
                             f"{system}: no quest sheet in the manifest")

    def test_quest_sheet_has_a_grid_of_the_whole_board(self):
        """The mirror grid must have as many cells as the map of that system has rooms."""
        text = self.templates["quest_sheet.html.j2"]
        self.assertIn("range(width * height)", text,
                      "the mirror grid does not reproduce the size of the board")
        for system in SYSTEMS:
            config = self.d["campaigns"][system]
            self.assertIn("width", config)
            self.assertIn("height", config)

    def test_icons_used_in_templates_exist_in_the_sprite(self):
        sprite = (ROOT / "assets" / "svg" / "icons.svg").read_text(encoding="utf-8")
        available = set(re.findall(r'<symbol id="icon-([a-z0-9]+)"', sprite))
        used = set()
        for text in self.templates.values():
            used |= set(re.findall(r'href="#icon-([a-z0-9]+)"', text))
        missing_icons = {u for u in used if not u.startswith("{{")} - available
        self.assertEqual(missing_icons, set(), f"the templates refer to icons that do not exist: {missing_icons}")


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
