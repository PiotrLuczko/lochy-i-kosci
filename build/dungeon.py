#!/usr/bin/env python3
"""
Procedural dungeon generator for "Dungeons & Dice".

The same seed always gives the same board, so a printed PDF can be reproduced
forever without keeping the output files.

Guarantees checked by --check-all:
  * every room can be reached from the entrance,
  * the boss is a dead end behind a locked door,
  * the key lies on the entrance side (it can be picked up before the door),
  * there are enough campfires and treasures for the dungeon to be beatable.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------- directions

N, E, S, W = "N", "E", "S", "W"
DELTA = {N: (0, -1), E: (1, 0), S: (0, 1), W: (-1, 0)}
OPPOSITE = {N: S, S: N, E: W, W: E}


@dataclass
class Room:
    x: int
    y: int
    exits: set[str] = field(default_factory=set)  # directions without a wall
    content: str = "empty"
    strength_level: int = 0        # monster strength 1-3 (0 = not a monster)
    xp: int = 0         # experience points (RPG mode)
    distance: int = 0    # BFS distance from the entrance

    @property
    def is_dead_end(self) -> bool:
        return len(self.exits) == 1


@dataclass
class Dungeon:
    number: int
    name: str
    quest_name: str
    theme: str
    difficulty: int          # 1-6 within a quest
    width: int
    height: int
    seed: int
    rooms: list[list[Room]]
    start: tuple[int, int]
    boss: tuple[int, int]
    door: tuple[int, int]
    key: tuple[int, int]
    boss_name: str = ""
    final: bool = False

    def room_at(self, x: int, y: int) -> Room:
        return self.rooms[y][x]

    def all_rooms(self):
        for row in self.rooms:
            yield from row

    def content_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for room in self.all_rooms():
            counts[room.content] = counts.get(room.content, 0) + 1
        return counts


# ---------------------------------------------------------------- maze


def _maze(rng: random.Random, width: int, height: int, loop_ratio: float) -> list[list[Room]]:
    """Randomized DFS (a spanning tree) plus extra passages that make loops."""
    grid = [[Room(x, y) for x in range(width)] for y in range(height)]

    start = (rng.randrange(width), rng.randrange(height))
    visited = {start}
    stack = [start]
    while stack:
        x, y = stack[-1]
        neighbours = []
        for direction, (dx, dy) in DELTA.items():
            nx, ny = x + dx, y + dy
            if 0 <= nx < width and 0 <= ny < height and (nx, ny) not in visited:
                neighbours.append((direction, nx, ny))
        if not neighbours:
            stack.pop()
            continue
        direction, nx, ny = rng.choice(neighbours)
        grid[y][x].exits.add(direction)
        grid[ny][nx].exits.add(OPPOSITE[direction])
        visited.add((nx, ny))
        stack.append((nx, ny))

    # loops: we knock down some inner walls so the maze is not one long tube
    walls = []
    for y in range(height):
        for x in range(width):
            for direction in (E, S):
                dx, dy = DELTA[direction]
                nx, ny = x + dx, y + dy
                if 0 <= nx < width and 0 <= ny < height and direction not in grid[y][x].exits:
                    walls.append((x, y, direction, nx, ny))
    rng.shuffle(walls)
    for x, y, direction, nx, ny in walls[: int(len(walls) * loop_ratio)]:
        grid[y][x].exits.add(direction)
        grid[ny][nx].exits.add(OPPOSITE[direction])

    return grid


def _bfs(grid, width, height, source, blocked=None) -> dict[tuple[int, int], int]:
    dist = {source: 0}
    q = deque([source])
    while q:
        x, y = q.popleft()
        if blocked and (x, y) == blocked and (x, y) != source:
            continue  # we do not walk through the locked door
        # sorted(), because `exits` is a set of strings: the iteration order of a set
        # depends on PYTHONHASHSEED, and the insertion order into `dist` depends on it.
        # Without this the same seed gave different maps in different processes, that is
        # on every `make all`. A laminated board has to be reproducible.
        for direction in sorted(grid[y][x].exits):
            dx, dy = DELTA[direction]
            nx, ny = x + dx, y + dy
            if 0 <= nx < width and 0 <= ny < height and (nx, ny) not in dist:
                dist[(nx, ny)] = dist[(x, y)] + 1
                q.append((nx, ny))
    return dist


# ---------------------------------------------------------------- contents

# how much of what goes on the board, depending on the number of rooms and the difficulty 1-6
def _quotas(n: int, difficulty: int, is_kids: bool, system_toughness: float = 0.0,
           is_pocket: bool = False) -> list[tuple[str, int]]:
    def count(fraction: float) -> int:
        return max(1, round(n * fraction))

    if is_pocket:
        # a mini dungeon on an A7 panel: only icons that can be recognised at 5 mm,
        # and only the ones the simplified one-d6 rule handles
        return [
            ("campfire", count(0.085)),
            ("treasure", count(0.12)),
            ("potion", count(0.06)),
            ("trap", count(0.085)),
            ("riddle", count(0.04)),
            ("monster1", count(0.13 - 0.03 * (difficulty - 1) / 4)),
            ("monster2", count(0.09 + 0.02 * (difficulty - 1) / 4)),
            ("monster3", count(0.03 + 0.04 * (difficulty - 1) / 4)),
        ]

    if is_kids:
        return [
            ("campfire", count(0.10)),
            ("treasure", count(0.085)),
            ("gem", count(0.10)),
            ("potion", count(0.06)),
            ("monster1", count(0.13)),
            ("monster2", count(0.07 + 0.012 * difficulty)),
            ("trap", count(0.06)),
            ("riddle", count(0.05)),
        ]

    # 0.0 on the first map of a quest, 1.0 on the last; system_toughness raises
    # the whole dungeon: RPG heroes are stronger, so they get denser resistance.
    # The ceiling is only there to prevent an absurd density, not to cancel the progression.
    # With `system_toughness` 1.2 the old ceiling of 1.5 already bound from map 4, so maps
    # 4, 5 and 6 had identical contents and the difficulty stopped rising.
    density = min(2.5, (difficulty - 1) / 5.0 + system_toughness)
    # Mind the density: stepping onto an icon ends the move, so on a crowded board
    # the d6 roll stops meaning anything, because the hero moves one cell anyway.
    # About a quarter of the rooms stays empty so that moving makes sense.
    return [
        ("campfire", max(2, count(0.07 - 0.02 * density))),
        ("merchant", count(0.022)),
        ("treasure", count(0.06)),
        ("gold", count(0.05)),
        ("gem", count(0.022)),
        ("potion", count(0.04)),
        ("altar", count(0.022)),
        ("riddle", count(0.038)),
        ("water", count(0.022)),
        ("web", count(0.022)),
        ("skull", count(0.022)),
        ("trap", count(0.06 + 0.025 * density)),
        ("monster1", count(0.10 - 0.035 * density)),
        ("monster2", count(0.075 + 0.010 * density)),
        ("monster3", count(0.035 + 0.045 * density)),
    ]


def _place_spread(candidates, dist_fn, count):
    """Greedy farthest point: campfires are to be spread out, not in one corner."""
    chosen = []
    pool = list(candidates)
    if not pool:
        return chosen
    pool.sort(key=lambda p: -dist_fn(p))
    chosen.append(pool.pop(0))
    while len(chosen) < count and pool:
        farthest = max(pool, key=lambda p: min(abs(p[0] - c[0]) + abs(p[1] - c[1]) for c in chosen))
        pool.remove(farthest)
        chosen.append(farthest)
    return chosen


def _place_campfires(candidates, dist_fn, count):
    """Campfires spread over the board, but the first of them close to the entrance.

    A campfire is a checkpoint: until the hero reaches one, death ends the whole
    quest. Plain farthest point put the first campfire *farthest* from the entrance,
    so the start of the dungeon was a lottery: in Quick Dungeon 20-42 % of games
    ended in death before the first rest, and that lottery, not the designed
    difficulty, decided the result of the map. One campfire in the nearer half of
    the board removes the lottery without touching the rest of the layout.
    """
    pool = list(candidates)
    if not pool or count <= 0:
        return []
    threshold = max(dist_fn(p) for p in pool) * 0.5
    near = [p for p in pool if dist_fn(p) <= threshold]
    if not near:
        return _place_spread(pool, dist_fn, count)
    # the farthest of the near ones, so that it does not land right next to the entrance
    first = max(near, key=lambda p: (dist_fn(p), p))
    pool.remove(first)
    return [first] + _place_spread(pool, dist_fn, count - 1)


def generate(
    seed: int,
    width: int = 7,
    height: int = 9,
    number: int = 1,
    name: str = "Nameless Dungeon",
    quest_name: str = "",
    theme: str = "crypts",
    difficulty: int = 1,
    boss_name: str = "Guardian",
    final: bool = False,
    is_kids: bool = False,
    system_toughness: float = 0.0,
    is_pocket: bool = False,
) -> Dungeon:
    rng = random.Random(seed)
    loop_ratio = 0.10 if is_kids else (0.13 if is_pocket else 0.16)
    grid = _maze(rng, width, height, loop_ratio)

    # the entrance is always in the bottom row: a clear, repeatable starting point
    start = (rng.randrange(width), height - 1)

    dist = _bfs(grid, width, height, start)
    # the boss farthest from the entrance
    boss = max(dist, key=lambda p: (dist[p], rng.random()))

    # the boss has to be a dead end, so we wall up the extra passages
    bx, by = boss
    boss_room = grid[by][bx]
    if len(boss_room.exits) > 1:
        # we keep the exit leading towards the entrance (the smallest distance)
        exit_kept = min(
            sorted(boss_room.exits),  # a tie is broken alphabetically, not by set order
            key=lambda direction: dist.get((bx + DELTA[direction][0], by + DELTA[direction][1]), 10**6),
        )
        for direction in sorted(boss_room.exits):
            if direction == exit_kept:
                continue
            dx, dy = DELTA[direction]
            grid[by + dy][bx + dx].exits.discard(OPPOSITE[direction])
            boss_room.exits.discard(direction)

    # the locked door = the only room next to the boss
    direction = next(iter(boss_room.exits))
    door = (bx + DELTA[direction][0], by + DELTA[direction][1])

    # distances counted without going through the door (that is the game before the key is found)
    distance_without_door = _bfs(grid, width, height, start, blocked=door)
    dist = _bfs(grid, width, height, start)
    for room in (grid[y][x] for y in range(height) for x in range(width)):
        room.distance = dist.get((room.x, room.y), 0)

    taken = {start, boss, door}
    grid[start[1]][start[0]].content = "entrance"
    grid[by][bx].content = "boss"
    grid[by][bx].strength_level = 3
    grid[door[1]][door[0]].content = "door"

    # the key: reachable without going through the door, but not right next to the entrance
    key_candidates = [p for p in distance_without_door if p not in taken]
    maximum = max(distance_without_door[p] for p in key_candidates)
    far = [p for p in key_candidates if distance_without_door[p] >= maximum * 0.45]
    key = rng.choice(far or key_candidates)
    taken.add(key)
    grid[key[1]][key[0]].content = "key"

    # --- the rest of the contents ---
    free = [(x, y) for y in range(height) for x in range(width) if (x, y) not in taken]
    rng.shuffle(free)
    dead_ends = [p for p in free if grid[p[1]][p[0]].is_dead_end]

    for kind, count in _quotas(width * height, difficulty, is_kids, system_toughness, is_pocket):
        count = min(count, len(free))
        if count <= 0:
            continue
        if kind == "campfire":
            choice = _place_campfires(free, lambda p: dist.get(p, 0), count)
        elif kind in ("treasure", "gem", "gold"):
            # we hide loot in dead ends, so leaving the route pays off,
            # but spread over the board, so that no single corner fills up with chests
            preferred = [p for p in dead_ends if p in free]
            choice = _place_spread(preferred, lambda p: dist.get(p, 0), count)
            rest = count - len(choice)
            if rest > 0:
                remaining = [p for p in free if p not in choice]
                choice += _place_spread(remaining, lambda p: dist.get(p, 0), rest)
        elif kind == "monster1":
            choice = sorted(free, key=lambda p: (dist.get(p, 0), rng.random()))[:count]
        elif kind == "monster3":
            choice = sorted(free, key=lambda p: (-dist.get(p, 0), rng.random()))[:count]
        else:
            choice = free[:count]

        for p in choice:
            room = grid[p[1]][p[0]]
            room.content = kind
            if kind.startswith("monster"):
                room.strength_level = int(kind[-1])
                room.xp = {1: 1, 2: 3, 3: 6}[room.strength_level]
            free.remove(p)
            if p in dead_ends:
                dead_ends.remove(p)

    grid[by][bx].xp = 12 if final else 8

    return Dungeon(
        number=number, name=name, quest_name=quest_name, theme=theme, difficulty=difficulty,
        width=width, height=height, seed=seed, rooms=grid,
        start=start, boss=boss, door=door, key=key,
        boss_name=boss_name, final=final,
    )


# ---------------------------------------------------------------- validation


def validate(dungeon: Dungeon) -> list[str]:
    errors = []
    dist = _bfs(dungeon.rooms, dungeon.width, dungeon.height, dungeon.start)
    if len(dist) != dungeon.width * dungeon.height:
        errors.append(f"map {dungeon.number}: {dungeon.width * dungeon.height - len(dist)} rooms cut off")

    boss_room = dungeon.room_at(*dungeon.boss)
    if len(boss_room.exits) != 1:
        errors.append(f"map {dungeon.number}: the boss has {len(boss_room.exits)} exits (it must be a dead end)")

    without_door = _bfs(dungeon.rooms, dungeon.width, dungeon.height, dungeon.start, blocked=dungeon.door)
    if dungeon.boss in without_door:
        errors.append(f"map {dungeon.number}: the boss can be reached around the locked door")
    if dungeon.key not in without_door:
        errors.append(f"map {dungeon.number}: the key lies behind the door it opens")

    counts = dungeon.content_counts()
    if counts.get("campfire", 0) < 2:
        errors.append(f"map {dungeon.number}: too few campfires ({counts.get('campfire', 0)})")
    loot = counts.get("treasure", 0) + counts.get("gold", 0) + counts.get("gem", 0)
    if loot < 2:
        errors.append(f"map {dungeon.number}: too little loot ({loot})")
    if dist[dungeon.boss] < (dungeon.width + dungeon.height) // 2:
        errors.append(f"map {dungeon.number}: the boss is too close to the entrance (distance {dist[dungeon.boss]})")
    return errors


# ---------------------------------------------------------------- campaigns


def load_campaigns(path: Path | None = None) -> dict:
    path = path or Path(__file__).resolve().parent.parent / "data" / "campaigns.json"
    return json.loads(path.read_text(encoding="utf-8"))


def build_set(system: str, campaigns: dict | None = None) -> list[Dungeon]:
    """All dungeons of one system (kids / crawl / rpg)."""
    campaigns = campaigns or load_campaigns()
    cfg = campaigns[system]
    is_kids = system == "kids"
    dungeons: list[Dungeon] = []
    number = 0
    for quest in cfg["quests"]:
        for i, map_entry in enumerate(quest["maps"], start=1):
            number += 1
            is_last = i == len(quest["maps"])
            dungeons.append(
                generate(
                    seed=cfg["base_seed"] + number * 977,
                    width=cfg["width"], height=cfg["height"],
                    number=number,
                    name=map_entry["name"],
                    quest_name=quest["name"],
                    theme=quest["theme"],
                    difficulty=i,
                    boss_name=quest["boss"] if is_last else map_entry["boss"],
                    final=is_last,
                    is_kids=is_kids,
                    system_toughness=cfg.get("toughness", 0.0),
                )
            )
    return dungeons


def build_pocket_set(system: str, campaigns: dict | None = None) -> list[Dungeon]:
    """Five 6×8 mini dungeons for the panels of the pocket booklet."""
    campaigns = campaigns or load_campaigns()
    cfg = campaigns[system]
    pocket = cfg["pocket"]
    dungeons = []
    for i, map_entry in enumerate(pocket["maps"], start=1):
        dungeons.append(
            generate(
                seed=cfg["base_seed"] + 50_000 + i * 613,
                width=6, height=8,
                number=i,
                name=map_entry["name"],
                quest_name=pocket["name"],
                theme=map_entry.get("theme", "crypts"),
                difficulty=min(6, i + 1),
                boss_name=map_entry["boss"],
                final=(i == len(pocket["maps"])),
                is_pocket=True,
            )
        )
    return dungeons


def main() -> int:
    ap = argparse.ArgumentParser(description="Dungeon generator for Dungeons & Dice")
    ap.add_argument("--check-all", action="store_true", help="validate every map of the campaigns")
    ap.add_argument("--seed", type=int, help="print one map as text")
    args = ap.parse_args()

    if args.seed is not None:
        dungeon = generate(seed=args.seed)
        symbols = {
            "entrance": "@", "boss": "B", "door": "D", "key": "k", "treasure": "$",
            "gold": "$", "gem": "*", "campfire": "f", "merchant": "m", "trap": "^",
            "altar": "A", "riddle": "?", "water": "~", "web": "w", "skull": "x",
            "potion": "p", "monster1": "1", "monster2": "2", "monster3": "3", "empty": ".",
        }
        for y in range(dungeon.height):
            top, middle = "", ""
            for x in range(dungeon.width):
                room = dungeon.room_at(x, y)
                top += "+   " if N in room.exits else "+---"
                middle += ("  %s " % symbols.get(room.content, "?")) if W in room.exits else (" | %s" % symbols.get(room.content, "?"))
            print(top + "+")
            print(middle + " |")
        print("+---" * dungeon.width + "+")
        for error in validate(dungeon):
            print("ERROR:", error)
        return 0

    if args.check_all:
        errors, total = [], 0
        # The booklet mini dungeons also have to be beatable: they have their own content
        # quotas (`_quotas(is_pocket=True)`) and their own sizes, so a change that leaves
        # the big maps alone can break exactly these.
        for system in ("kids", "crawl", "rpg"):
            for dungeon in build_set(system):
                total += 1
                errors += [f"[{system}] {error}" for error in validate(dungeon)]
            for dungeon in build_pocket_set(system):
                total += 1
                errors += [f"[{system}/pocket] {error}" for error in validate(dungeon)]
        for error in errors:
            print("ERROR:", error, file=sys.stderr)
        print(f"Checked {total} maps, errors: {len(errors)}")
        return 1 if errors else 0

    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
