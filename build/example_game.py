#!/usr/bin/env python3
"""
Example game: the "how it works in practice" sheet.

Instead of making up rolls, a bot plays a real game on a specific map and we
record every turn. That keeps the printed example consistent with itself:
the rolls really lead to the described results, and the life track adds up.

    python3 build/example_game.py            # print the game as text
"""

from __future__ import annotations

import json
import random
import re
import sys
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dungeon import DELTA, build_pocket_set  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
COLUMN_LETTERS = "ABCDEFGH"

DEFAULT_HERO = {"name": "Bral-mir Łamikość", "hero_class": "Wojownik",
           "max_life": 7, "attack": 2, "defense": 1}


def hero_for(system: str, data: dict) -> dict:
    """The hero of the example, built from a class of this system, not hard-coded.

    The RPG sheet used to show the Quick Dungeon warrior (L7 A+2 D1),
    a character that cannot be created in Full Quest.
    """
    if system != "rpg":
        return dict(DEFAULT_HERO)
    warrior = next(c for c in data["classes"]["rpg"] if c["name"] == "Wojownik")
    # the same formula and the same allocation of the 2 starting points as in the simulator,
    # otherwise the sheet would show an ATTACK that the rules cannot produce
    attributes_now = dict(warrior["attributes"])
    for name, count in warrior.get("starting_allocation", {}).items():
        attributes_now[name] += count
    attack = warrior["weapon_bonus"] + attributes_now[warrior["attack_attribute"]] // 2
    return {"name": DEFAULT_HERO["name"], "hero_class": warrior["name"],
            "max_life": warrior["base_life"], "attack": attack, "defense": warrior["defense"]}


def cell_label(x: int, y: int) -> str:
    return f"{COLUMN_LETTERS[x]}{y + 1}"


def _neighbours(dungeon, p):
    # sorted(), because `exits` is a set of strings, and the iteration order of a set
    # depends on PYTHONHASHSEED. Without it the BFS picked one or another equally short
    # route, and the "example game" sheet came out different on every build
    # (19 turns and 29 gold, or 22 turns and 33 gold). The same reason as in dungeon.py.
    x, y = p
    for direction in sorted(dungeon.room_at(x, y).exits):
        dx, dy = DELTA[direction]
        nx, ny = x + dx, y + dy
        if 0 <= nx < dungeon.width and 0 <= ny < dungeon.height:
            yield nx, ny


def _path(dungeon, start, target, through_door):
    if start == target:
        return [start]
    previous, q = {start: None}, deque([start])
    while q:
        p = q.popleft()
        for neighbour in _neighbours(dungeon, p):
            if neighbour in previous or (neighbour == dungeon.boss and not through_door):
                continue
            previous[neighbour] = p
            if neighbour == target:
                route = [neighbour]
                while previous[route[-1]] is not None:
                    route.append(previous[route[-1]])
                return list(reversed(route))
            q.append(neighbour)
    return None


def play(game_seed: int, dungeon, data: dict, hero: dict | None = None,
             system: str = "crawl") -> dict | None:
    """One game. Returns its log, or None if the game is no good as an example."""
    rng = random.Random(game_seed)
    hero = hero or DEFAULT_HERO
    life, gold, key = hero["max_life"], 0, False
    potions = 0
    resolved = {dungeon.start}
    used_campfires = set()
    first_round = None
    position = dungeon.start
    steps: list[dict] = []
    stops: dict[tuple[int, int], list[int]] = {dungeon.start: [0]}

    def record(roll, origin, destination, content, description):
        steps.append({
            "number": len(steps) + 1, "roll": roll,
            "from": cell_label(*origin), "to": cell_label(*destination),
            "content": content, "description": description,
            "life": life, "gold": gold,
        })

    for _ in range(40):
        if life <= 0 or len(steps) >= 26:
            break

        # The example has to be easy to follow, so the hero goes straight for the goal: first
        # the key, then the boss, resolving whatever they stop on along the way.
        is_low = life <= 3
        free_campfires = [(x, y) for y in range(dungeon.height) for x in range(dungeon.width)
                         if dungeon.room_at(x, y).content == "campfire" and (x, y) not in used_campfires]
        if is_low and free_campfires:
            target = min(free_campfires, key=lambda p: abs(p[0] - position[0]) + abs(p[1] - position[1]))
        elif not key:
            target = dungeon.key
        else:
            target = dungeon.boss

        route = _path(dungeon, position, target, through_door=key)
        if not route:
            break

        roll = rng.randint(1, 6)
        origin = position
        for next_cell in route[1: roll + 1]:
            position = next_cell
            if position not in resolved and dungeon.room_at(*position).content != "empty":
                break
        if position in resolved or dungeon.room_at(*position).content == "empty":
            resolved.add(position)
            # a move through rooms already resolved has to be shown too,
            # otherwise the log jumps between cells
            if position != origin:
                record(roll, origin, position, "passage",
                       "Przechodzisz przez puste i już rozpatrzone komnaty — one nie zatrzymują ruchu.")
            continue

        content = dungeon.room_at(*position).content
        resolved.add(position)
        stops.setdefault(position, []).append(len(steps) + 1)

        if content.startswith("monster"):
            level = int(content[-1])
            roll_sum = rng.randint(1, 6) + rng.randint(1, 6)
            m = next(w for w in data["monsters"][f"level{level}"] if w["sum"] == roll_sum)
            monster_life, shield, rounds = m["life"], hero["defense"], []
            while monster_life > 0 and life > 0 and len(rounds) < 12:
                a, b = rng.randint(1, 6), rng.randint(1, 6)
                rounds.append(f"{a + hero['attack']}:{b + m['attack']}")
                # The parts of the first round of the first fight go on the sheet broken
                # down into factors: the bare score "5:6" tells nothing to someone who has not played.
                if first_round is None:
                    first_round = {
                        "monster": m["name"], "your_die": a, "your_attack": hero["attack"],
                        "monster_die": b, "monster_attack": m["attack"],
                        "your_total": a + hero["attack"], "monster_total": b + m["attack"],
                        "score": f"{a + hero['attack']}:{b + m['attack']}",
                    }
                if a + hero["attack"] > b + m["attack"]:
                    monster_life -= 1
                elif b + m["attack"] > a + hero["attack"]:
                    if shield:
                        shield -= 1
                    else:
                        life -= 1
            if monster_life <= 0:
                loot = rng.randint(1, 6)
                gold += loot
                description = (f"2k6={roll_sum} → <b>{m['name']}</b> (Ż{m['life']} A+{m['attack']}). "
                        f"Rundy (ty:potwór) {', '.join(rounds)}. Pokonany, łup k6={loot} → {loot} złota.")
            elif life > 0:
                # the fight drags on, and the hero would rather retreat than die
                resolved.discard(position)
                description = (f"2k6={roll_sum} → <b>{m['name']}</b> (Ż{m['life']} A+{m['attack']}). "
                        f"Rundy (ty:potwór) {', '.join(rounds)}. Idzie źle — <b>uciekasz</b>, komnata zostaje "
                        f"nierozpatrzona.")
            else:
                description = f"2k6={roll_sum} → <b>{m['name']}</b>. Rundy (ty:potwór) {', '.join(rounds)}. Padasz."
        elif content == "boss":
            stats = data["monsters"]["bosses"]["systems"][system]
            boss_life = (stats["final"]["life"] if dungeon.final
                       else stats["regular"]["life"][dungeon.difficulty - 1])
            boss_attack = (stats["final"]["attack"] if dungeon.final
                      else stats["regular"]["attack"][dungeon.difficulty - 1])
            boss_life_start, shield, rounds = boss_life, hero["defense"], []
            while boss_life > 0 and life > 0 and len(rounds) < 24:
                a, b = rng.randint(1, 6), rng.randint(1, 6)
                rounds.append(f"{a + hero['attack']}:{b + boss_attack}")
                if a + hero["attack"] > b + boss_attack:
                    boss_life -= 1
                elif b + boss_attack > a + hero["attack"]:
                    if shield:
                        shield -= 1
                    else:
                        life -= 1
            description = (f"<b>{dungeon.boss_name}</b> (Ż{boss_life_start} A+{boss_attack}). "
                    f"Rundy (ty:boss) {', '.join(rounds)}. "
                    + ("<b>Loch zaliczony!</b>" if boss_life <= 0 else "Padasz przed bossem."))
        elif content == "treasure":
            roll_sum = rng.randint(1, 6) + rng.randint(1, 6)
            chest = next(w for w in data["treasures"]["chest"] if w["sum"] == roll_sum)
            description = f"2k6={roll_sum} → <b>{chest['name']}</b>. {chest['effect']}"
            gold += chest.get("gold", 0)
        elif content in ("gold", "gem"):
            r = rng.randint(1, 6)
            table = data["treasures"]["gold" if content == "gold" else "gem"]
            row = next(x for x in table if x["d"] == str(r))
            gold += int(row["value"].split()[0])
            description = f"k6={r} → <b>{row['name']}</b>, {row['value']}."
        elif content == "potion":
            r = rng.randint(1, 6)
            row = next(x for x in data["treasures"]["potion"] if x["d"] == str(r))
            potions += 1
            description = f"k6={r} → <b>{row['name']}</b>. {row['effect']} Chowasz na potem."
        elif content == "campfire":
            r = rng.randint(1, 6)
            recovered = {1: 1, 2: 2, 3: 2, 4: 3, 5: 2, 6: hero["max_life"]}[r]
            before = life
            life = min(hero["max_life"], life + recovered)
            used_campfires.add(position)
            description = f"k6={r} → odpoczynek, {before} → {life} życia. Ognisko wypalone."
        elif content == "trap":
            roll_sum = rng.randint(1, 6) + rng.randint(1, 6)
            trap = next(w for w in data["events"]["traps"] if w["sum"] == roll_sum)
            dodge = rng.randint(1, 6)
            if dodge >= 4:
                description = f"2k6={roll_sum} → <b>{trap['name']}</b>. Unik k6={dodge} — udany."
            else:
                life -= 1
                description = f"2k6={roll_sum} → <b>{trap['name']}</b>. Unik k6={dodge} — pudło, −1 życie."
        elif content == "riddle":
            roll_sum = rng.randint(1, 6) + rng.randint(1, 6)
            riddle = next(w for w in data["events"]["riddles"] if w["sum"] == roll_sum)
            # No cutting: nine of the eleven riddles are longer than 70 characters,
            # and other log entries run to 170, so the table holds them without trouble.
            description = f"2k6={roll_sum} → {riddle['text']}"
        elif content == "key":
            key = True
            description = "<b>Klucz!</b> Teraz możesz otworzyć zamknięte drzwi."
        elif content == "door":
            description = ("Zamknięte drzwi — masz klucz, przechodzisz."
                    if key else "Zamknięte drzwi, a klucza brak. Zawracasz.")
            if not key:
                resolved.discard(position)
        elif content == "merchant":
            r = rng.randint(1, 6)
            ware = next(x for x in data["treasures"]["merchant"] if x["d"] == str(r))
            description = f"k6={r} → kupiec ma <b>{ware['name']}</b> za {ware['price']}."
        else:
            r = rng.randint(1, 6)
            description = {"empty": "Pusto. Idziesz dalej.",
                    "water": f"Woda, k6={r}.",
                    "skull": f"Stare kości, k6={r}.",
                    "web": f"Pajęczyna, k6={r}.",
                    "altar": f"Ołtarz, k6={r}."}.get(content, "Idziesz dalej.")

        record(roll, origin, position, content, description)
        if content == "boss" and life > 0:
            break

    if not steps:
        return None
    return {"steps": steps, "stops": stops, "life": life, "gold": gold,
            "first_round": first_round,
            "key": key, "potions": potions,
            "won": steps[-1]["content"] == "boss" and life > 0}


def find_example(system: str, data: dict) -> tuple:
    """Looks for a game that fits the sheet: won, of a sensible length, with a campfire."""
    dungeon = build_pocket_set(system, data["campaigns"])[0]
    hero = hero_for(system, data)
    best = None
    for seed in range(1, 4000):
        result = play(seed, dungeon, data, hero, system)
        if not result or not result["won"]:
            continue
        contents_seen = {k["content"] for k in result["steps"]}
        if not (12 <= len(result["steps"]) <= 22):
            continue
        if not {"campfire", "key"} <= contents_seen:
            continue
        if not contents_seen & {"treasure", "gold", "gem", "potion"}:
            continue
        if "monster1" not in contents_seen and "monster2" not in contents_seen:
            continue
        best = (dungeon, result, seed)
        break
    return best or (dungeon, play(1, dungeon, data, hero, system), 1)


def template_data(system: str, data: dict) -> dict:
    """Everything the template needs: the map, the log and the stop numbers on the cells."""
    dungeon, result, seed = find_example(system, data)
    stops = {f"{x}-{y}": numbers for (x, y), numbers in result["stops"].items()}

    # examples for the explanation panel, looked up in the actual log,
    # so the text does not drift away from the table when the game is replayed
    icon_stop = next((k for k in result["steps"]
                           if k["roll"] >= 3 and k["content"] not in ("passage", "empty")), None)
    passage = next((k for k in result["steps"] if k["content"] == "passage"), None)
    fight = next((k for k in result["steps"] if k["content"].startswith("monster")), None)

    return {"dungeon": dungeon, "steps": result["steps"], "stops": stops,
            "explanations": {"stop": icon_stop, "passage": passage, "fight": fight,
                             "round": result.get("first_round")},
            "end": {"life": result["life"], "gold": result["gold"],
                       "won": result["won"], "potions": result["potions"]},
            "hero": hero_for(system, data), "game_seed": seed}


def main() -> int:
    data = {n: json.loads((DATA / f"{n}.json").read_text(encoding="utf-8"))
            for n in ("monsters", "treasures", "events", "campaigns", "classes")}
    dungeon, game, seed = find_example("crawl", data)
    print(f"Map: {dungeon.name} (seed {dungeon.seed}), game seed {seed}")
    print(f"Turns: {len(game['steps'])}, end: life {game['life']}, gold {game['gold']}, "
          f"{'VICTORY' if game['won'] else 'defeat'}\n")
    for step in game["steps"]:
        print(f"  {step['number']:2}. d6={step['roll']}  {step['from']}→{step['to']:3} "
              f"[{step['content']:9}] {re.sub('<[^>]+>', '', step['description'])[:88]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
