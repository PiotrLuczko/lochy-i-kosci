#!/usr/bin/env python3
"""
Game simulator: a bot "plays" every generated dungeon and measures the balance.

Why: the print goes on paper and cannot be patched. Before that happens we
want to know whether the maps can be beaten, whether the difficulty really rises,
whether some class is useless and whether a game drags on forever.

    python3 build/simulation.py                  # report for every system
    python3 build/simulation.py --system crawl --repeats 500
    python3 build/simulation.py --details        # broken down into single maps

The bot plays a "clear the dungeon, then the boss" strategy: it collects what it can,
heals at campfires when its life drops, looks for the key and enters the boss room last.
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
from dungeon import DELTA, build_set  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

MAX_TURNS = 300           # protection against a game that never ends
BOSS_REGENERATION = 2    # how much life the boss gets back before you return to it after a death
HEAL_THRESHOLD = 0.45     # below this share of life the bot looks for a campfire

AVERAGE_LOOT = {"gold": 3.5, "treasure": 6.0, "gem": 9.8, "merchant": 0.0}


def potion_healing(hero) -> int:
    """How much one potion heals. For kids the sheet says "+1 heart", not 2."""
    return 1 if hero.system == "kids" else 2


def load(name: str) -> dict:
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- hero


@dataclass
class Hero:
    name: str
    max_life: int
    attack: int
    defense: int
    system: str
    class_id: str = ""
    attributes: dict = field(default_factory=lambda: {"strength": 0, "dexterity": 0, "mind": 0})
    mana: int = 0
    spells: tuple[str, ...] = ()   # known spells (mage/priest), see STARTING_SPELLS
    advancement: dict = field(default_factory=dict)   # what one level gives
    # starting values that a new character goes back to
    base_life_value: int = 0
    base_mana: int = 0
    base_attack: int = 0
    base_attributes: dict = field(default_factory=dict)
    starting_slots_used: int = 0
    level: int = 1
    slots: int = 99          # backpack capacity from the rules sheet
    slots_used: int = 0    # weapon, armour and permanent items found
    attack_attribute: str = ""   # which attribute goes into ATTACK (rises on level-up)
    weapon_bonus: int = 0

    life: int = 0
    gold: float = 0.0
    xp: int = 0
    key: bool = False
    potions: int = 0
    mana_now: int = 0

    # bonuses won in the dungeon and charges of class abilities
    quest_attack_bonus: int = 0
    quest_defense_bonus: int = 0
    scrolls: int = 0            # one-off 3 damage without a roll
    heals_left: int = 0         # one-off heals (priest)
    magic_blows: int = 0   # one-off 2 damage (mage)
    rerolls_left: int = 0         # cancelling a lost round (warrior)
    first_round_bonus: int = 0
    surprise_bonus: int = 0   # Backstab: only after a successful roll of 4+
    undead_bonus: int = 0       # torch: +1 to rolls against the undead and trolls
    map_attack_bonus: int = 0          # "+1 ATTACK until the end of the dungeon": expires with the map
    permanent_purchases: set = field(default_factory=set)   # permanent upgrades: once per quest

    def reset(self) -> None:
        """A new character: the start of a quest, or a hero after a final death."""
        self.attributes = dict(self.base_attributes)
        self.attack = self.base_attack
        self.max_life = self.base_life_value
        self.gold = 0.0
        self.xp = 0
        self.level = 1
        self.mana = self.base_mana
        self.quest_attack_bonus = self.attack
        self.quest_defense_bonus = self.defense
        self.potions = 0
        self.scrolls = 0
        self.undead_bonus = 0
        self.slots_used = self.starting_slots_used
        self.permanent_purchases = set()
        self.reset_map()

    def reset_map(self) -> None:
        """A new map of the same quest.

        The rules: "Between maps: full life, full mana, a level-up if you have collected the XP".
        "Permanent" bonuses (+ATTACK, +DEFENSE), gold and equipment stay, which is why
        quest_attack_bonus, quest_defense_bonus, gold, potions and scrolls are NOT cleared here.
        """
        self.life = self.max_life
        self.key = False
        self.map_attack_bonus = 0
        self.undead_bonus = 0    # the torch burns for one dungeon
        self.mana_now = self.mana
        self.heals_left = 2 if self.class_id == "priest" and self.system == "crawl" else 0
        self.magic_blows = 3 if self.class_id == "mage" and self.system == "crawl" else 0
        self.rerolls_left = 1 if self.class_id == "warrior" else 0
        # The warrior's Charge always works (stepping onto an icon ends the move, so you strike
        # straight from the corridor). The rogue's Backstab needs a roll of 4+: the game has no
        # Game Master, so the condition "a monster that has not seen you" had no referee.
        self.first_round_bonus = 2 if (self.class_id == "warrior" and self.system == "rpg") else 0
        self.surprise_bonus = 3 if (self.class_id == "rogue" and self.system == "rpg") else 0

    @property
    def is_overloaded(self) -> bool:
        """Over the backpack capacity. The RPG sheet: −1 to all rolls."""
        return self.slots_used > self.slots

    def take_item(self) -> bool:
        """Takes an item that uses a slot. In Quick Dungeon the backpack is a hard limit.

        The rules say "3 SLOTS: that is how many items you can carry", and in Full Quest
        "overloading past 8 gives −1 to all rolls". Without this the hero carried
        seven items in a three-slot backpack at no cost.
        """
        if self.system != "rpg" and self.slots_used >= self.slots:
            return False
        self.slots_used += 1
        # A new item takes a slot, so there is less room for potions: the extra ones
        # stay in the room. Without this the hero carried 6 potions with a limit of 3.
        self.potions = min(self.potions, self.potion_limit)
        return True

    @property
    def potion_limit(self) -> int:
        """Potions and scrolls fit 3 to a free slot (a rule from the sheet)."""
        return max(0, (self.slots - self.slots_used) * 3)

    def add_potions(self, count: int = 1) -> None:
        """Adds potions, but only as many as fit in the backpack.

        Without this limit the hero reached map 6 with 28 potions and no boss
        was a threat to them: the quest came out at 98 % wins.
        """
        self.potions = min(self.potion_limit, self.potions + count)

    def level_up(self, levels: list[dict], advancement: dict) -> None:
        """Level-up at the campfire between maps: as many levels as the XP allows.

        Levels marked `attribute` raise the attack attribute, so every second level-up
        gives +1 ATTACK. The class sheet promised that growth from the start, but the data
        did not carry it, and the simulator took a hero with first-level ATTACK
        through the whole quest.
        """
        while True:
            next_level = next((p for p in levels if p["level"] == self.level + 1), None)
            if next_level is None or self.xp < next_level["xp"]:
                break
            self.level += 1
            self.max_life += advancement.get("life", 0)
            self.mana += advancement.get("mana", 0)
            if next_level.get("attribute") and self.attack_attribute:
                self.attributes[self.attack_attribute] += 1
                new_attack = self.weapon_bonus + self.attributes[self.attack_attribute] // 2
                self.quest_attack_bonus += new_attack - self.attack
                self.attack = new_attack


# The rules say "you know 3 spells at the start", and the sheet suggests "roll a d6 three times".
# So we take the first three entries of each class's table and model them for real.
# Mana used to be a generic "heal 3 or deal 3", so the mage got healing it does not
# have, and the priest damage it does not have, and both classes came out
# weaker in the report than they play in reality.
STARTING_SPELLS = {
    "mage":   ("fire_bolt", "arcane_shield", "sleep"),
    "priest": ("healing", "blessing", "turn_evil"),
}


def _finalize(hero: Hero) -> Hero:
    """Remembers the starting values, so that reset() can go back to them."""
    hero.base_life_value = hero.max_life
    hero.base_mana = hero.mana
    hero.base_attack = hero.attack
    hero.base_attributes = dict(hero.attributes)
    hero.slots_used = hero.starting_slots_used
    return hero


def heroes_for(system: str, classes: dict) -> list[Hero]:
    if system == "crawl":
        return [
            _finalize(Hero(c["name"], c["life"], c["attack"], c["defense"], system, class_id=c["id"],
                             slots=c["slots"], starting_slots_used=c["starting_slots"]))
            for c in classes["crawl"]
        ]
    if system == "rpg":
        out = []
        for c in classes["rpg"]:
            # The rules have you allocate 2 starting points, so a hero without them does not exist.
            # Computing the balance on bare attributes understated the ATTACK of the mage (1 instead of 2)
            # and of the priest (1 instead of 2), that is of exactly the classes that came out
            # weakest in the report.
            attributes_now = dict(c["attributes"])
            for name, count in c.get("starting_allocation", {}).items():
                attributes_now[name] += count
            attack = c["weapon_bonus"] + attributes_now[c["attack_attribute"]] // 2
            out.append(_finalize(Hero(
                c["name"], c["base_life"], attack, c["defense"], system, class_id=c["id"],
                attributes=attributes_now,
                mana=attributes_now["mind"] if c["id"] in ("mage", "priest") else 0,
                spells=STARTING_SPELLS.get(c["id"], ()),
                advancement=c.get("per_level", {}),
                attack_attribute=c["attack_attribute"], weapon_bonus=c["weapon_bonus"],
                slots=c["slots"], starting_slots_used=c["starting_slots"])))
        return out
    # kids: one simplified profile per class
    return [_finalize(Hero(c["name"], c["hearts"], 0, 0, system, class_id=c["id"])) for c in classes["kids"]]


# ---------------------------------------------------------------- fight


def apply_effect(rng: random.Random, hero: Hero, effect_spec: dict, data: dict, state: dict) -> None:
    """Carries out an effect described in the data. One place for all the tables.

    This way no table entry goes through the simulation unnoticed:
    a test makes sure every entry has a `sim_effect`, and this is its only interpretation.
    """
    if not effect_spec:
        return
    if "test" in effect_spec:
        attributes_now = hero.attributes.get(effect_spec["test"], 0) if hero.system == "rpg" else 0
        succeeded = (rng.randint(1, 6) + attributes_now >= effect_spec["threshold"]) if hero.system == "rpg" else rng.randint(1, 6) >= 4
        apply_effect(rng, hero, effect_spec.get("success" if succeeded else "failure", {}), data, state)
        return
    if "life_cost" in effect_spec:
        hero.life -= effect_spec["life_cost"]
        apply_effect(rng, hero, effect_spec.get("success", {}), data, state)
        return
    if "item_cost" in effect_spec:
        if hero.potions > 0:
            hero.potions -= 1
            apply_effect(rng, hero, effect_spec.get("success", {}), data, state)
        return
    if "gold_cost" in effect_spec:
        if hero.gold >= effect_spec["gold_cost"]:
            hero.gold -= effect_spec["gold_cost"]
            hero.life = min(hero.max_life, hero.life + effect_spec.get("heals", 0))
        return
    if "gold_chance" in effect_spec and rng.randint(1, 6) >= effect_spec["gold_chance"]["threshold"]:
        hero.gold += effect_spec["gold_chance"]["gold"]
    if "life_chance" in effect_spec:
        chance = effect_spec["life_chance"]
        if rng.randint(1, 6) % 2 == 0:
            hero.life = min(hero.max_life, hero.life + chance["gain"])
        else:
            hero.life -= chance["loss"]
    if "wager" in effect_spec:
        if rng.randint(1, 6) > rng.randint(1, 6):
            hero.gold += effect_spec["wager"]["gold_on_win"]
        else:
            hero.life -= effect_spec["wager"]["life_on_loss"]
    if "fight" in effect_spec:
        won_fight, rounds, _ = fight(rng, hero, effect_spec["fight"]["life"], effect_spec["fight"]["attack"], state=state)
        state["fights"] = state.get("fights", 0) + 1
        state["rounds"] = state.get("rounds", 0) + rounds
    if "fight_level" in effect_spec:
        monster = pick_monster(rng, data["monsters"], effect_spec["fight_level"])
        won_fight, rounds, _ = fight(rng, hero, monster["life"], monster["attack"],
                                 effect=monster.get("effect", {}), state=state)
        state["fights"] = state.get("fights", 0) + 1
        state["rounds"] = state.get("rounds", 0) + rounds
    if "trap" in effect_spec:
        roll_sum = rng.randint(1, 6) + rng.randint(1, 6)
        trap = next(x for x in data["events"]["traps"] if x["sum"] == roll_sum)
        apply_effect(rng, hero, trap["sim_effect"], data, state)

    hero.life -= effect_spec.get("life_loss", 0)
    if effect_spec.get("heals"):
        hero.life = min(hero.max_life, hero.life + effect_spec["heals"])
    if effect_spec.get("heals_fully"):
        hero.life = hero.max_life
    hero.gold += effect_spec.get("gold", 0)
    if effect_spec.get("gem"):
        hero.gold += AVERAGE_LOOT["gem"] * effect_spec["gem"]
    if effect_spec.get("potion"):
        hero.add_potions(effect_spec["potion"])
    hero.scrolls += effect_spec.get("scroll", 0)
    # "permanent" stays for the whole quest, "until the end of the dungeon" expires with the map:
    # kept in one field, the altar bonus worked for six maps instead of one
    hero.quest_attack_bonus += effect_spec.get("permanent_attack", 0)
    hero.map_attack_bonus += effect_spec.get("attack_until_dungeon_end", 0)
    if effect_spec.get("attack_one_fight"):
        state["attack_one_fight"] = state.get("attack_one_fight", 0) + effect_spec["attack_one_fight"]
    if effect_spec.get("damage_without_roll"):
        hero.scrolls += 1        # one-off damage without a roll = the same as a scroll
    if effect_spec.get("attack_next_fight"):
        state["attack_next_fight"] = effect_spec["attack_next_fight"]
    if effect_spec.get("roll_bonus"):
        state["roll_bonus"] = state.get("roll_bonus", 0) + effect_spec["roll_bonus"]
    if effect_spec.get("bonus_until_campfire"):
        state["bonus_until_campfire"] = state.get("bonus_until_campfire", 0) + effect_spec["bonus_until_campfire"]
    for penalty in ("penalty_next_fight", "penalty_until_campfire", "penalty_next_room",
                 "penalty_first_campfire"):
        if effect_spec.get(penalty):
            state[penalty] = state.get(penalty, 0) + effect_spec[penalty]
    if effect_spec.get("item_loss") and hero.potions > 0:
        hero.potions -= 1
    if effect_spec.get("lost_turns"):
        state["lost_turns"] = state.get("lost_turns", 0) + effect_spec["lost_turns"]
    if effect_spec.get("return_to_entrance"):
        state["return_to_entrance"] = True
    if effect_spec.get("teleport"):
        state["teleport"] = True
    if effect_spec.get("reroll"):
        hero.rerolls_left += effect_spec["reroll"]
    if effect_spec.get("undead_bonus"):
        hero.undead_bonus += effect_spec["undead_bonus"]


def pick_monster(rng: random.Random, monsters: dict, level: int) -> dict:
    roll_sum = rng.randint(1, 6) + rng.randint(1, 6)
    table = monsters[f"level{level}"]
    return next(p for p in table if p["sum"] == roll_sum)


def fight(rng: random.Random, hero: Hero, monster_life: int, monster_attack: int, can_flee: bool = True,
          boss: bool = False, two_phases: bool = False, dealt_before: int = 0,
          full_life: int | None = None, effect: dict | None = None,
          state: dict | None = None) -> tuple[bool, int, int]:
    """Returns (whether won, how many rounds, how much life was taken from the opponent in total).

    `dealt_before` and `full_life` serve bosses, who do not heal between
    your attempts: `monster_life` is the life they have left, and the second-phase threshold
    counts from the full pool.

    Models the resources a real player has at hand: DEFENSE, scrolls, class ability
    charges, potions drunk at the last moment and, for the mage and the
    priest, the actual spells from their starting list, each for a point of mana/faith.
    """
    shields = hero.quest_defense_bonus
    rerolls_left = hero.rerolls_left
    blessing = 0     # +2 to rolls until the end of this fight (priest)
    rounds = 0
    # The final boss has two phases described in the data: below half life it goes
    # berserk (+2 ATTACK), but from then on you hit it on a tie as well. The simulator
    # did not know this, so the finale came out easier than the map before it.
    effect_spec = effect or {}
    fight_state = state if state is not None else {}
    # modifiers collected from traps, riddles and events: this is where they finally work
    modifier = (fight_state.get("bonus_until_campfire", 0) + fight_state.get("roll_bonus", 0)
                   - fight_state.pop("penalty_next_fight", 0) - fight_state.get("penalty_until_campfire", 0)
                   - fight_state.pop("penalty_next_room", 0))
    attack_bonus = fight_state.pop("attack_next_fight", 0) + fight_state.get("attack_one_fight", 0)
    if hero.is_overloaded:
        modifier -= 1        # the RPG sheet: over 8 items = −1 to all rolls
    # the torch works against the undead and trolls; the priest turns only the undead
    if effect_spec.get("undead") or effect_spec.get("troll"):
        modifier += hero.undead_bonus
    if effect_spec.get("undead") and hero.class_id == "priest" and hero.system == "rpg":
        modifier += 2
    if fight_state.get("attack_one_fight"):
        fight_state["attack_one_fight"] = 0      # a rusty weapon breaks after the first fight
    # --- the opponent's abilities, straight from the `effect` field in monsters.json ---
    if effect_spec.get("no_escape"):
        can_flee = False
    monster_shield = effect_spec.get("shield", 0)          # this many first hits take no life
    cancellations = effect_spec.get("cancels_hits", 0)     # how many times it cancels your hit
    constant_penalty = effect_spec.get("constant_penalty", 0)          # −X to your rolls for the whole fight
    every_other_penalty = effect_spec.get("penalty_every_other_round", 0)
    rounds_to_take = effect_spec.get("takes_round", 0)     # how many times it can take a round from you
    heal_once = effect_spec.get("heals_once_at_life")
    heal_used = False
    # --- boss abilities (monsters.json → bosses.ability_effects) ---
    fury = effect_spec.get("fury_at_half", 0)
    fury_used = False
    second_skin = effect_spec.get("second_skin")
    skin_shed = False
    scream_used = False       # "once per fight": the text limits it, so the effect has to as well
    fight_state.setdefault("ability_uses", {})   # how many times each ability fired (for the tests)
    ones_in_a_row = 0
    monster_attack_now = monster_attack
    skipped = 0
    first_round = hero.first_round_bonus
    if hero.surprise_bonus and rng.randint(1, 6) >= 4:
        first_round += hero.surprise_bonus
    starting_life = full_life if full_life is not None else monster_life
    dealt = dealt_before
    phase_two = two_phases and dealt * 2 >= starting_life

    # Harpy: a roll before the fight; on a 1 you miss the first round
    if effect_spec.get("lose_round_at") and rng.randint(1, 6) <= effect_spec["lose_round_at"]:
        skipped += 1
    # Necromancer: a summoned skeleton adds life to the opponent and a penalty to your rolls
    if "summons" in effect_spec:
        monster_life += effect_spec["summons"]["life"]
        constant_penalty += effect_spec["summons"]["penalty"]
        fight_state["ability_uses"]["summons"] = fight_state["ability_uses"].get("summons", 0) + 1

    # --- spells cast on entry, before the first round ---
    if hero.mana_now > 0 and monster_life >= 3:
        if "blessing" in hero.spells:
            hero.mana_now -= 1
            blessing = 2
        elif "arcane_shield" in hero.spells:
            hero.mana_now -= 1
            shields += 1
    # Turn Evil: takes 2 life from a boss (we do not model the undead separately)
    if boss and "turn_evil" in hero.spells and hero.mana_now > 0:
        hero.mana_now -= 1
        monster_life -= 2
        dealt += 2

    while monster_life > 0 and hero.life > 0 and rounds < 60:
        rounds += 1

        # flee when one life is left and the opponent is still strong
        if can_flee and hero.life <= 1 and monster_life >= 2 and not (hero.potions or hero.heals_left):
            if rng.randint(1, 6) >= 4:
                return False, rounds, dealt
            hero.life -= 1
            continue

        # last-moment rescue
        if hero.life <= 2:
            if hero.potions > 0:
                hero.potions -= 1
                hero.life = min(hero.max_life, hero.life + potion_healing(hero))
                continue
            if hero.heals_left > 0:
                hero.heals_left -= 1
                hero.life = min(hero.max_life, hero.life + 3)
                continue
            # only the priest can heal with a spell: the mage has nothing like it on the list
            if hero.mana_now > 0 and "healing" in hero.spells:
                hero.mana_now -= 1
                hero.life = min(hero.max_life, hero.life + 3)
                continue

        # offensive resources: the player spends them on tougher opponents
        if monster_life >= 3:
            # Every source of damage adds to `dealt`: that is what carries the boss's wounds
            # between your attempts. When only melee hits counted,
            # the boss "got back" everything it took from a spell or a scroll.
            if hero.scrolls > 0:
                hero.scrolls -= 1
                monster_life -= 3
                dealt += 3
                continue
            if hero.magic_blows > 0:
                hero.magic_blows -= 1
                monster_life -= 2
                dealt += 2
                continue
            # only the mage can strike with a spell (Fire Bolt, 3 life without a roll)
            if hero.mana_now > 0 and "fire_bolt" in hero.spells:
                hero.mana_now -= 1
                monster_life -= 3
                dealt += 3
                continue

        if two_phases and not phase_two and dealt * 2 >= starting_life:
            phase_two = True      # berserk: +2 boss ATTACK, but a tie counts for you

        # The Stone Golem skips the first round; the Reaper Spider and the Basilisk take a round from you
        if effect_spec.get("skips_first_round") and rounds == 1:
            continue
        if skipped > 0:
            skipped -= 1
            continue

        penalty = constant_penalty + (every_other_penalty if every_other_penalty and rounds % 2 == 0 else 0)
        if effect_spec.get("penalty_first_three_rounds") and rounds <= 3:
            penalty += effect_spec["penalty_first_three_rounds"]          # Puts out torches
        bonus = (first_round if rounds == 1 else 0) + blessing - penalty + modifier
        my_roll = rng.randint(1, 6) + hero.quest_attack_bonus + hero.map_attack_bonus + attack_bonus + bonus
        monster_die_roll = rng.randint(1, 6)
        # Hydra: while it has more than half its life, it rolls two dice and takes the higher
        if effect_spec.get("higher_of_two_above_half") and monster_life * 2 > starting_life:
            monster_die_roll = max(monster_die_roll, rng.randint(1, 6))
        monster_bonus = effect_spec.get("first_round_bonus", 0) if rounds == 1 else 0
        if effect_spec.get("bonus_first_two_rounds") and rounds <= 2:
            monster_bonus += effect_spec["bonus_first_two_rounds"]    # Unshakeable
        # Fury and Second Skin switch on below half life
        if (fury or second_skin) and monster_life * 2 <= starting_life:
            if fury and not fury_used:
                fury_used = True
                monster_attack_now += fury
            if second_skin and not skin_shed:
                skin_shed = True
                monster_attack_now += second_skin["attack"]
        # Chimera: fiery breath on a high roll
        if "breath_at" in effect_spec and monster_die_roll >= effect_spec["breath_at"]["threshold"]:
            monster_bonus += effect_spec["breath_at"]["bonus"]
        monster_roll = monster_die_roll + monster_attack_now + monster_bonus + (2 if phase_two else 0)

        # Toad / Little Troll: heal when they roll a 6
        if effect_spec.get("heals_on_six") and monster_die_roll == 6 and monster_life < starting_life:
            monster_life += effect_spec["heals_on_six"]
            dealt = max(0, dealt - effect_spec["heals_on_six"])

        # Second Skin: once the armour is shed you hit it on a tie as well
        round_won = my_roll > monster_roll or ((phase_two or skin_shed) and my_roll == monster_roll)
        if round_won:
            if cancellations > 0:
                cancellations -= 1          # Imp: cancels one hit per fight
                fight_state["ability_uses"]["cancels_hits"] = fight_state["ability_uses"].get("cancels_hits", 0) + 1
            elif monster_shield > 0:
                monster_shield -= 1      # Wraith / Dark Knight / Armoured Skeleton
            else:
                damage = 2 if my_roll - monster_roll >= 4 else 1
                if effect_spec.get("reduced_critical"):
                    damage = 1        # Clay Golem
                monster_life -= damage
                dealt += damage
                # Berserk Orc: the first wound makes it stronger
                if effect_spec.get("attack_after_first_wound") and dealt == damage:
                    monster_attack_now += effect_spec["attack_after_first_wound"]
                # Troll: heals once per fight when it drops low
                if (heal_once and not heal_used
                        and 0 < monster_life <= heal_once["threshold"]):
                    heal_used = True
                    fight_state["ability_uses"]["heals_once_at_life"] = (
                        fight_state["ability_uses"].get("heals_once_at_life", 0) + 1)
                    monster_life += heal_once["count"]
                    dealt = max(0, dealt - heal_once["count"])
        elif monster_roll > my_roll:
            if shields > 0:
                shields -= 1
            elif rerolls_left > 0:
                rerolls_left -= 1
            else:
                heavy_blow = effect_spec.get("heavy_blow_from")     # Ogre: winning by 3+ takes 2 life
                threshold = heavy_blow if heavy_blow else 4
                hero.life -= 2 if monster_roll - my_roll >= threshold else 1
            if effect_spec.get("gold_on_loss"):
                hero.gold = max(0, hero.gold - effect_spec["gold_on_loss"])
            if rounds_to_take > 0:
                rounds_to_take -= 1
                skipped += 1          # the Reaper Spider wraps you up, and you lose the next round
                fight_state["ability_uses"]["takes_round"] = fight_state["ability_uses"].get("takes_round", 0) + 1
        else:
            if effect_spec.get("tie_goes_to_monster"):            # the Bat strikes first
                hero.life -= 1
            if effect_spec.get("tie_takes_item") and hero.potions > 0:
                hero.potions -= 1                        # Slider

        if effect_spec.get("takes_round_on_six") and monster_die_roll == 6:
            skipped += 1              # Basilisk: you turn to stone
        if (effect_spec.get("takes_round_from") and not scream_used
                and monster_die_roll >= effect_spec["takes_round_from"]):
            scream_used = True            # the boss's Scream, once per fight
            fight_state["ability_uses"]["takes_round_from"] = fight_state["ability_uses"].get("takes_round_from", 0) + 1
            skipped += 1
        if effect_spec.get("poisoned_blow_on_six") and monster_die_roll == 6:
            hero.life -= effect_spec["poisoned_blow_on_six"]
        if effect_spec.get("reflects_on_six") and monster_die_roll == 6 and round_won:
            hero.life -= effect_spec["reflects_on_six"]              # Reflects blows
        if effect_spec.get("steals_on_six") and monster_die_roll == 6:
            hero.gold = max(0, hero.gold - effect_spec["steals_on_six"])
        if effect_spec.get("penalty_after_critical") and round_won and my_roll - monster_roll >= 4:
            constant_penalty += effect_spec["penalty_after_critical"]             # Breaks the weapon
        # Backs off and heals when you roll two 1s in a row
        if effect_spec.get("heals_after_two_ones"):
            ones_in_a_row = ones_in_a_row + 1 if my_roll - hero.quest_attack_bonus - bonus == 1 else 0
            if ones_in_a_row >= 2:
                ones_in_a_row = 0
                monster_life += effect_spec["heals_after_two_ones"]
                dealt = max(0, dealt - effect_spec["heals_after_two_ones"])

        # Goblin Scout: flees at low life and takes gold with it
        if effect_spec.get("flees_at_life") and 0 < monster_life <= effect_spec["flees_at_life"]:
            hero.gold = max(0, hero.gold - effect_spec.get("steals_gold", 0))
            return True, rounds, dealt
    return monster_life <= 0 and hero.life > 0, rounds, dealt


def kids_fight(rng: random.Random, hero: Hero, monster_hearts: int) -> bool:
    while monster_hearts > 0 and hero.life > 0:
        if rng.randint(1, 6) >= 3:
            monster_hearts -= 1
        else:
            hero.life -= 1
    return monster_hearts <= 0


# ---------------------------------------------------------------- board


def neighbours(dungeon, x, y):
    # sorted(), because the iteration order of the `exits` set depends on PYTHONHASHSEED,
    # and that decides which shortest route the bot takes and how many games it wins.
    # Without it the TestBalance thresholds went off at random, once every few runs.
    for direction in sorted(dungeon.room_at(x, y).exits):
        dx, dy = DELTA[direction]
        nx, ny = x + dx, y + dy
        if 0 <= nx < dungeon.width and 0 <= ny < dungeon.height:
            yield nx, ny


def path(dungeon, start, target, through_door: bool):
    """The shortest BFS route. Without the key the boss room is off limits."""
    if start == target:
        return [start]
    previous = {start: None}
    q = deque([start])
    while q:
        p = q.popleft()
        for neighbour in neighbours(dungeon, *p):
            if neighbour in previous:
                continue
            if neighbour == dungeon.boss and not through_door:
                continue
            previous[neighbour] = p
            if neighbour == target:
                route = [neighbour]
                while previous[route[-1]] is not None:
                    route.append(previous[route[-1]])
                return list(reversed(route))
            q.append(neighbour)
    return None


# ---------------------------------------------------------------- game


@dataclass
class GameResult:
    won: bool = False
    turns: int = 0
    deaths: int = 0        # returns to a campfire
    total_defeat: bool = False
    life_before_boss: int = 0
    gold: float = 0.0
    xp: int = 0
    fight_rounds: int = 0
    fights: int = 0


def play_game(rng: random.Random, dungeon, hero: Hero, data: dict) -> GameResult:
    system = hero.system
    is_kids = system == "kids"
    result = GameResult()

    resolved: set[tuple[int, int]] = {dungeon.start}
    used_campfires: set[tuple[int, int]] = set()
    state: dict = {}         # short-lived modifiers from the tables (penalties, bonuses, lost turns)
    if not is_kids:
        # the dungeon entrance roll: the table was in the data, but the simulator did not use it
        entrance_rows = [x for x in data["events"]["dungeon_entrance"] if "d" in x]
        apply_effect(rng, hero, entrance_rows[rng.randint(0, 5)]["sim_effect"], data, state)
    boss_wounds = 0          # the boss's wounds stay between your attempts
    deaths_at_last_attempt = -1
    last_campfire: tuple[int, int] | None = None
    position = dungeon.start
    bosses = data["monsters"]["bosses"]

    while result.turns < MAX_TURNS:
        result.turns += 1
        if state.get("lost_turns"):
            state["lost_turns"] -= 1      # snare, cage, thick web
            continue
        if state.pop("return_to_entrance", False):
            position = dungeon.start
        if state.pop("teleport", False):
            free = [(x, y) for y in range(dungeon.height) for x in range(dungeon.width)]
            position = free[rng.randrange(len(free))]

        # ---- choosing a target ----
        target = None
        is_low = hero.life <= hero.max_life * HEAL_THRESHOLD
        free_campfires = [
            (x, y) for y in range(dungeon.height) for x in range(dungeon.width)
            if dungeon.room_at(x, y).content == "campfire" and (x, y) not in used_campfires
        ]
        if is_low and free_campfires:
            target = min(free_campfires, key=lambda p: abs(p[0] - position[0]) + abs(p[1] - position[1]))
        else:
            # the nearest unresolved room (not the boss)
            candidates = [
                (x, y) for y in range(dungeon.height) for x in range(dungeon.width)
                if (x, y) not in resolved and (x, y) != dungeon.boss
            ]
            # with low life the bot avoids monsters
            if is_low:
                candidates = [p for p in candidates if not dungeon.room_at(*p).content.startswith("monster")]
            if candidates:
                target = min(candidates, key=lambda p: abs(p[0] - position[0]) + abs(p[1] - position[1]))
            elif hero.key:
                target = dungeon.boss
            else:
                break  # no key, and the dungeon is cleared: should not happen

        route = path(dungeon, position, target, through_door=hero.key)
        if route is None:
            break

        # ---- move: d6 steps; only a room with an icon stops it ----
        # An empty room (just a dot) and a room already resolved do not stop the move,
        # otherwise the die roll would mean nothing at all.
        steps = rng.randint(1, 6)
        for next_cell in route[1 : steps + 1]:
            position = next_cell
            if position not in resolved and dungeon.room_at(*position).content != "empty":
                break

        if position in resolved or dungeon.room_at(*position).content == "empty":
            resolved.add(position)
            continue

        # ---- resolving the room ----
        content = dungeon.room_at(*position).content
        resolved.add(position)

        if content.startswith("monster"):
            level = int(content[-1])
            if is_kids:
                won_fight = kids_fight(rng, hero, level)
                result.fights += 1
            # Sleep: a level 1-2 monster falls asleep and you pass it without a fight. That gives
            # neither loot nor XP, so the bot casts the spell only when it is battered.
            elif ("sleep" in hero.spells and level <= 2 and hero.mana_now > 0
                  and hero.life <= hero.max_life * HEAL_THRESHOLD):
                hero.mana_now -= 1
                won_fight = True
            else:
                monster = pick_monster(rng, data["monsters"], level)
                # we add the monster type flags to the effect: the torch and the priest's
                # Turn Evil work on "the undead and trolls", not on a specific ability
                effect_spec = dict(monster.get("effect", {}))
                effect_spec["undead"] = monster.get("undead", False)
                effect_spec["troll"] = monster.get("troll", False)
                # Highway Robber: instead of fighting you can pay, and the bot pays when it is battered
                if "ransom" in effect_spec and hero.gold >= effect_spec["ransom"] and hero.life <= hero.max_life * HEAL_THRESHOLD:
                    hero.gold -= effect_spec["ransom"]
                    won_fight = True
                else:
                    # Young Dragon: breathes fire once per fight, before the exchange of blows begins
                    if "breathes_once" in effect_spec and rng.randint(1, 6) <= effect_spec["breathes_once"]["threshold"]:
                        hero.life -= effect_spec["breathes_once"]["damage"]
                    won_fight, rounds, _ = fight(rng, hero, monster["life"], monster["attack"], effect=effect_spec, state=state)
                    result.fights += 1
                    result.fight_rounds += rounds
                    # the Giant Rat comes in a pair: the second one right after the first
                    if won_fight and effect_spec.get("in_pair") and hero.life > 0:
                        won_fight, rounds2, _ = fight(rng, hero, monster["life"], monster["attack"], effect=effect_spec, state=state)
                        result.fights += 1
                        result.fight_rounds += rounds2
                    # Giant Spider: the venom works after the fight
                    if won_fight and "venom_after_fight" in effect_spec:
                        if rng.randint(1, 6) <= effect_spec["venom_after_fight"]["threshold"]:
                            hero.life -= effect_spec["venom_after_fight"]["damage"]
                if won_fight:
                    hero.gold += AVERAGE_LOOT["gold"]
                    hero.xp += monster["xp"]
            if not won_fight and hero.life > 0:
                resolved.discard(position)  # it fled: the monster is still there

        elif content == "boss":
            # Before the boss the player gets ready and drinks what they have, because there is
            # no retreat from this fight. Without it the bot came back after a death with half its life
            # (just above the heal threshold), walked straight at the boss and died over and over:
            # on map 6 of Full Quest that came to 27 returns to a campfire per game.
            while hero.life < hero.max_life and hero.potions > 0:
                hero.potions -= 1
                hero.life = min(hero.max_life, hero.life + potion_healing(hero))
            result.life_before_boss = hero.life
            if is_kids:
                won_fight = kids_fight(rng, hero, 3)
            else:
                stats = bosses["systems"][system]
                boss_life = stats["final"]["life"] if dungeon.final else stats["regular"]["life"][dungeon.difficulty - 1]
                boss_attack = stats["final"]["attack"] if dungeon.final else stats["regular"]["attack"][dungeon.difficulty - 1]
                # Wounds dealt in the previous attempt stay, but the boss has time to heal
                # a little. With full regeneration every attempt was worse than the one before
                # (you come back with half your life, the boss with all of it) and the finale
                # needed 20-30 returns; with none at all it could be worn down without risk.
                if result.deaths > deaths_at_last_attempt > -1:
                    boss_wounds = max(0, boss_wounds - BOSS_REGENERATION)
                deaths_at_last_attempt = result.deaths
                won_fight, rounds, boss_wounds = fight(
                    rng, hero, boss_life - boss_wounds, boss_attack, can_flee=False, boss=True,
                    two_phases=dungeon.final, dealt_before=boss_wounds, full_life=boss_life,
                    effect=bosses["ability_effects"][(dungeon.seed // 11 + dungeon.seed)
                                                   % len(bosses["ability_effects"])], state=state)
                result.fight_rounds += rounds
            result.fights += 1
            if won_fight:
                result.won = True
                break
            resolved.discard(position)

        elif content == "treasure" and is_kids:
            # In Little Heroes a chest is simply "colour in two gems":
            # there is no ATTACK, no DEFENSE and no lock pick standing in for the key.
            hero.gold += 2

        elif content == "treasure":
            # a chest is not only gold: the table gives permanent bonuses to ATTACK
            # and DEFENSE, which really decide whether the dungeon can be finished
            roll_sum = rng.randint(1, 6) + rng.randint(1, 6)
            if roll_sum == 2:
                if hero.take_item():   # the Runic Sword takes a slot
                    hero.quest_attack_bonus += 2
            elif roll_sum == 3:
                hero.scrolls += 1
            elif roll_sum == 4:
                if hero.take_item():   # the Dwarven Mail takes a slot
                    hero.quest_defense_bonus += 1
            elif roll_sum == 5:
                hero.gold += 8
            elif roll_sum == 6:
                hero.add_potions(2)
            elif roll_sum == 7:
                hero.gold += 5
            elif roll_sum == 8:
                hero.key = True          # a lock pick replaces the key
            elif roll_sum == 9:
                hero.undead_bonus += 1     # Everlasting Torch
            elif roll_sum == 10:
                hero.scrolls += 1
            elif roll_sum == 11:
                hero.rerolls_left += 3
            else:
                hero.quest_attack_bonus += 1
                hero.gold += 30

        elif content in ("gold", "gem"):
            hero.gold += AVERAGE_LOOT[content]
        elif content == "potion":
            # six kinds of potion from the table, not one generic one
            potion_row = data["treasures"]["potion"][rng.randint(0, 5)]
            apply_effect(rng, hero, potion_row["sim_effect"], data, state)
            if not any(k in potion_row["sim_effect"] for k in ("heals", "heals_fully")):
                hero.add_potions()   # combat potions are kept for later
        elif content == "merchant":
            # The merchant has a fixed price list and sells anything the player can afford; the d6
            # roll picks the ware of the day, that one item at half price. We model the shopping
            # the way a player would do it: permanent upgrades first, then potions.
            daily_ware = rng.randint(1, 6)
            price_list = data["treasures"]["merchant"]

            def price(number: int) -> int:
                full_price = int(price_list[number - 1]["price"].split()[0])
                return -(-full_price // 2) if number == daily_ware else full_price

            # 6: Master weapon (+1 ATTACK permanently), 5: Buckler (+1 DEFENSE permanently).
            # The merchant has one of each per quest, otherwise a rich hero buys them from every merchant.
            for number, field_name in ((6, "quest_attack_bonus"), (5, "quest_defense_bonus")):
                if number in hero.permanent_purchases:
                    continue
                if hero.gold >= price(number) and hero.take_item():
                    hero.permanent_purchases.add(number)
                    hero.gold -= price(number)
                    setattr(hero, field_name, getattr(hero, field_name) + 1)
            # 2: Healing Potion: the merchant has 2 in stock per visit
            for _ in range(2):
                if not (hero.gold >= price(2) and hero.potions < hero.potion_limit):
                    break
                hero.gold -= price(2)
                hero.add_potions()
        elif content == "campfire":
            used_campfires.add(position)
            last_campfire = position
            recovered = 2 if is_kids else rng.choice([1, 2, 2, 3, 2, hero.max_life])
            recovered = max(0, recovered - state.pop("penalty_first_campfire", 0))
            hero.life = min(hero.max_life, hero.life + recovered)
            state.pop("penalty_until_campfire", None)     # a curse ends at the campfire
            state.pop("bonus_until_campfire", None)   # and so does a bonus "until the next campfire"
            hero.mana_now = hero.mana
            # Mana comes back at a campfire (so say the RPG rules), but the Quick Dungeon priest's
            # ability is "twice PER DUNGEON", so a campfire does not renew it.
        elif content == "trap":
            if is_kids:
                hero.life -= 1
            else:
                roll_sum = rng.randint(1, 6) + rng.randint(1, 6)
                trap = next(x for x in data["events"]["traps"] if x["sum"] == roll_sum)
                attributes_now = max(hero.attributes["dexterity"], hero.attributes["strength"]) if system == "rpg" else 0
                threshold = int(trap["test"].split()[-1]) if system == "rpg" else 4
                if rng.randint(1, 6) + attributes_now < threshold:
                    apply_effect(rng, hero, trap["sim_effect"], data, state)
        elif content == "riddle":
            if is_kids:
                if rng.randint(1, 6) >= 4:
                    hero.gold += 1        # for kids a riddle gives a gem
            else:
                roll_sum = rng.randint(1, 6) + rng.randint(1, 6)
                riddle_row = next(x for x in data["events"]["riddles"] if x["sum"] == roll_sum)
                apply_effect(rng, hero, riddle_row["sim_effect"], data, state)
        elif content == "key":
            hero.key = True
        elif content in ("water", "skull", "web", "altar"):
            source = data["treasures"] if content == "altar" else data["events"]
            table = [x for x in source[content] if "d" in x]
            apply_effect(rng, hero, table[rng.randint(0, 5)]["sim_effect"], data, state)

        # ---- a potion in need ----
        if hero.life <= 2 and hero.potions > 0:
            hero.potions -= 1
            hero.life = min(hero.max_life, hero.life + potion_healing(hero))

        # ---- death ----
        # A campfire works as a checkpoint: until you reach one, death ends
        # the quest (about 1/5 of the games end this way). After that you can keep trying.
        # We tested a hard limit on returns: it pushes Quick Dungeon down to ~30 % wins,
        # so it is described on the sheet as an optional variant, not the default rule.
        if hero.life <= 0:
            result.deaths += 1
            if is_kids:
                # The Little Heroes sheet promises outright: "in this game you cannot lose
                # for good". Without a campfire the child simply goes back to the start with 2 hearts:
                # there is no game-ending defeat here, so the simulator has none either.
                hero.life = 2
                position = last_campfire or dungeon.start
            elif last_campfire is None:
                result.total_defeat = True
                break
            else:
                hero.life = max(1, hero.max_life // 2)
                hero.gold //= 2
                position = last_campfire

    result.gold = hero.gold
    result.xp = hero.xp
    return result


# ---------------------------------------------------------------- report


def simulate(system: str, repeats: int, data: dict, seed: int = 12345):
    """Plays whole quests, not single maps.

    Each map used to get a fresh level 1 character, so the report measured
    "how hard map 6 is for a beginner", while the rules say plainly that a character
    goes through the whole quest and grows stronger together with the dungeon. With a fresh
    character map 6 of Quick Dungeon came out at 29 % wins, because the hero faced
    the final boss without a single bonus collected on the way.
    """
    dungeons = build_set(system, data["campaigns"])
    heroes = heroes_for(system, data["classes"])
    levels = data["classes"].get("rpg_levels", [])
    rng = random.Random(seed)

    # maps grouped into quests, in the order they are played
    quests: dict[str, list] = {}
    for dungeon in dungeons:
        quests.setdefault(dungeon.quest_name, []).append(dungeon)

    by_map: dict[int, list[GameResult]] = {dungeon.number: [] for dungeon in dungeons}
    by_class: dict[str, list[GameResult]] = {hero.name: [] for hero in heroes}

    for maps in quests.values():
        for hero in heroes:
            for _ in range(repeats):
                hero.reset()
                for dungeon in maps:
                    hero.reset_map()
                    if system == "rpg":
                        hero.level_up(levels, hero.advancement)
                    game = play_game(rng, dungeon, hero, data)
                    by_map[dungeon.number].append(game)
                    by_class[hero.name].append(game)
                    # the hero has fallen for good: a new one takes the rest of the quest,
                    # as the rules sheet says ("a new hero starts one level lower")
                    if game.total_defeat:
                        hero.reset()
    return dungeons, by_map, by_class


def percent(results: list[GameResult], field_name: str) -> float:
    return 100.0 * sum(1 for game in results if getattr(game, field_name)) / len(results)


def mean(results: list[GameResult], field_name: str) -> float:
    return statistics.fmean(getattr(game, field_name) for game in results)


def report(system: str, repeats: int, data: dict, details: bool) -> dict:
    dungeons, by_map, by_class = simulate(system, repeats, data)
    all_games = [game for map_games in by_map.values() for game in map_games]

    def games_at_position(position: int) -> list[GameResult]:
        return [game for dungeon in dungeons if dungeon.difficulty == position for game in by_map[dungeon.number]]

    print(f"\n{'=' * 74}")
    print(f"  {system.upper()}  —  {len(dungeons)} maps × {len(by_class)} classes × {repeats} games "
          f"= {len(all_games)} games played")
    print("=" * 74)
    print(f"  Wins:                  {percent(all_games, 'won'):5.1f} %")
    print(f"  Total defeats:         {percent(all_games, 'total_defeat'):5.1f} %")
    print(f"  Mean turns per game:   {mean(all_games, 'turns'):5.1f}")
    print(f"  Mean fights:           {mean(all_games, 'fights'):5.1f}")
    print(f"  Mean returns to a campfire: {mean(all_games, 'deaths'):.2f}")
    print(f"  Mean life before the boss:  {mean(all_games, 'life_before_boss'):.1f}")
    print(f"  Mean gold:             {mean(all_games, 'gold'):5.1f}")
    if system == "rpg":
        print(f"  Mean XP:               {mean(all_games, 'xp'):5.1f}")

    print("\n  Class            wins         turns  fights  life before the boss")
    print("  " + "-" * 62)
    for name, games in by_class.items():
        print(f"  {name:16} {percent(games, 'won'):6.1f} %  {mean(games, 'turns'):6.1f} "
              f"{mean(games, 'fights'):6.1f}  {mean(games, 'life_before_boss'):8.1f}")

    # difficulty by the position of the map in the quest
    print("\n  Difficulty within a quest (map 1 → 6):")
    print("  " + "-" * 62)
    for position in range(1, 7):
        games = games_at_position(position)
        if games:
            print(f"    map {position}:  wins {percent(games, 'won'):5.1f} %   "
                  f"turns {mean(games, 'turns'):5.1f}   returns {mean(games, 'deaths'):.2f}")

    worst = sorted(by_map.items(), key=lambda entry: percent(entry[1], "won"))[:5]
    print("\n  Hardest maps:")
    print("  " + "-" * 62)
    for number, games in worst:
        dungeon = next(d for d in dungeons if d.number == number)
        print(f"    {number:2}. {dungeon.name:28} {percent(games, 'won'):5.1f} %  "
              f"({dungeon.quest_name})")

    if details:
        print("\n  All maps:")
        print("  " + "-" * 62)
        for dungeon in dungeons:
            games = by_map[dungeon.number]
            print(f"    {dungeon.number:2}. {dungeon.name:28} wins {percent(games, 'won'):5.1f} %  "
                  f"turns {mean(games, 'turns'):5.1f}")

    return {
        "system": system,
        "wins": percent(all_games, "won"),
        "total_defeats": percent(all_games, "total_defeat"),
        "turns": mean(all_games, "turns"),
        "by_map": {number: percent(games, "won") for number, games in by_map.items()},
        "by_class": {name: percent(games, "won") for name, games in by_class.items()},
        "by_difficulty": {
            position: percent(games_at_position(position), "won")
            for position in range(1, 7)
            if any(dungeon.difficulty == position for dungeon in dungeons)
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Game simulator for Dungeons & Dice")
    ap.add_argument("--system", choices=("kids", "crawl", "rpg"),
                    help="only one system")
    ap.add_argument("--repeats", type=int, default=60, help="games per map and class")
    ap.add_argument("--details", action="store_true", help="print the result of every map")
    ap.add_argument("--json", type=Path, help="save the raw results to a file")
    args = ap.parse_args()

    data = {n: load(n) for n in ("monsters", "treasures", "events", "classes", "spells", "campaigns")}
    systems = [args.system] if args.system else ["kids", "crawl", "rpg"]

    results = [report(s, args.repeats, data, args.details) for s in systems]

    if args.json:
        args.json.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nSaved {args.json}")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
