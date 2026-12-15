#!/usr/bin/env python3
"""
Random number table: dice on paper.

The pocket edition has to work on a train, in a tent and without power, so it
cannot assume the player carries dice. Instead we print a ready-made sequence of
d6 results: the player reads the next position and marks with a pencil where they stopped.

The sequence comes from a fixed seed and is checked for:
  * evenness: each of the six values must come up equally often,
  * no long runs: no value may repeat too many times in a row,
  * coverage of the sums 2-12: the 2d6 tables need something to roll on.

    python3 build/random_table.py --check
"""

from __future__ import annotations

import argparse
import random
from collections import Counter

SEED = 20260805
COLUMNS = 5
ROWS = 30
BLOCKS = ("A", "B", "C", "D")

PER_BLOCK = COLUMNS * ROWS


def roll_pairs(seed: int = SEED, count: int = PER_BLOCK * len(BLOCKS)) -> list[tuple[int, int]]:
    """Pairs of rolls: the first number is a d6, the sum of both is a 2d6."""
    rng = random.Random(seed)
    return [(rng.randint(1, 6), rng.randint(1, 6)) for _ in range(count)]


def blocks(seed: int = SEED) -> list[dict]:
    """The sequence cut into blocks of COLUMNS×ROWS, ready to put into a template.

    Each block is a list of rows; a row is a list of pairs read from left to right.
    """
    pairs = roll_pairs(seed)
    out = []
    for i, letter in enumerate(BLOCKS):
        chunk = pairs[i * PER_BLOCK : (i + 1) * PER_BLOCK]
        rows = [chunk[row * COLUMNS : (row + 1) * COLUMNS] for row in range(ROWS)]
        out.append({"letter": letter, "rows": rows, "first": i * PER_BLOCK + 1})
    return out


def validate(seed: int = SEED) -> list[str]:
    pairs = roll_pairs(seed)
    flat = [x for pair in pairs for x in pair]
    problems = []

    tally = Counter(flat)
    expected = len(flat) / 6
    for value in range(1, 7):
        deviation = abs(tally[value] - expected) / expected
        if deviation > 0.08:
            problems.append(
                f"value {value} comes up {tally[value]}× instead of ~{expected:.0f} "
                f"(deviation {deviation:.1%})"
            )

    longest, current = 1, 1
    for a, b in zip(flat, flat[1:]):
        current = current + 1 if a == b else 1
        longest = max(longest, current)
    if longest > 5:
        problems.append(f"a run of {longest} identical results in a row looks suspicious")

    sums = {a + b for a, b in pairs}
    missing = set(range(2, 13)) - sums
    if missing:
        problems.append(f"the sequence has no 2d6 sums: {sorted(missing)}")

    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description="Random number table")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--preview", action="store_true")
    args = ap.parse_args()

    if args.preview:
        for block in blocks():
            print(f"\n--- block {block['letter']} (positions {block['first']}-{block['first'] + PER_BLOCK - 1}) ---")
            for row in block["rows"][:6]:
                print("  " + "   ".join(f"{a}{b}" for a, b in row))
            print("  ...")

    problems = validate()
    pairs = roll_pairs()
    tally = Counter(x for pair in pairs for x in pair)
    print(f"\nSequence: {len(pairs)} pairs = {len(pairs) * 2} d6 rolls, {len(BLOCKS)} blocks of {PER_BLOCK}")
    print("Distribution: " + "  ".join(f"{value}: {tally[value]}" for value in range(1, 7)))
    for problem in problems:
        print("ERROR:", problem)
    print("Check:", "OK" if not problems else f"{len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
