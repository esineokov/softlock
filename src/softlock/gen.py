"""Seeded random level generator for the benchmark.

The generator only builds structure. It never runs a check and never looks at a verdict,
so the mix of good and bad levels is whatever these structural parameters produce.
"""

from __future__ import annotations

import random

from softlock.model import Level, parse_level

MIN_ROOMS, MAX_ROOMS = 5, 9
MAX_DOORS = 3
MAX_ONE_WAY = 2

# Room i is always called ROOMS[i]: names are for reading and take nothing from the random numbers.
ROOMS = ("gatehouse", "armory", "chapel", "crypt", "library", "cistern", "forge", "barracks", "vault")


def generate(seed: int) -> Level:
    rng = random.Random(seed)
    n = rng.randint(MIN_ROOMS, MAX_ROOMS)
    rooms = list(ROOMS[:n])

    # Connected map: a random spanning tree, every tree edge walkable both ways.
    tree = [(rng.choice(rooms[:i]), rooms[i]) for i in range(1, n)]
    doors = set(rng.sample(range(len(tree)), rng.randint(1, min(MAX_DOORS, len(tree)))))
    exits: list[dict] = []
    for i, (a, b) in enumerate(tree):
        spec: dict = {"from": a, "to": b, "both": True}
        if i in doors:
            spec.update(requires="key", consumes="key")
        exits.append(spec)

    # One-way transitions between rooms (e.g. a chute), free to use.
    for _ in range(rng.randint(0, MAX_ONE_WAY)):
        a, b = rng.sample(rooms, 2)
        exits.append({"from": a, "to": b})

    # Keys: one fewer than the doors, or as many as the doors (at least one, so that the
    # name `key` exists in the level), scattered over the rooms.
    keys = rng.randint(max(1, len(doors) - 1), len(doors))
    items: dict[str, list[str]] = {r: [] for r in rooms}
    for _ in range(keys):
        items[rng.choice(rooms)].append("key")

    data = {
        "start": rooms[0],
        "goal": {"room": rng.choice(rooms[1:])},
        "rooms": {r: ({"items": items[r]} if items[r] else {}) for r in rooms},
        "exits": exits,
    }
    return parse_level(data, f"gen-{seed:04d}")
