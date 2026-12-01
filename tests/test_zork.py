"""The Zork I levels against the room table of the game's own source (tests/data/zork1-rooms.json)."""

import json
from pathlib import Path

import pytest

from softlock.checks import analyze
from softlock.model import load_level

ROOT = Path(__file__).resolve().parent.parent
TABLE = json.loads((ROOT / "tests" / "data" / "zork1-rooms.json").read_text(encoding="utf-8"))
ROOMS = TABLE["rooms"]
NAMES = ("zork-1-egg", "zork-1-dam", "zork-1-hades")

# Rooms of a level that stand for several rooms of the game, and rooms whose name is not enough.
MAZE = {f"MAZE-{i}" for i in range(1, 16)} | {f"DEAD-END-{i}" for i in range(1, 5)} | {"GRATING-ROOM"}
MINE = {"MINE-ENTRANCE", "SQUEEKY-ROOM", "BAT-ROOM", "SHAFT-ROOM", "SMELLY-ROOM", "GAS-ROOM", "MINE-1", "MINE-2", "MINE-3",
        "MINE-4", "LADDER-TOP", "LADDER-BOTTOM", "DEAD-END-5", "TIMBER-ROOM", "LOWER-SHAFT"}
PLACES = {
    "zork-1-egg": {"maze": MAZE},
    "zork-1-dam": {"coal_mine": MINE, "cave": {"SMALL-CAVE"}, "mirror_room": {"MIRROR-ROOM-1"}},
    "zork-1-hades": {"cave": {"TINY-CAVE"}, "mirror_room": {"MIRROR-ROOM-2"}},
}
# Exits the table gives as a routine (`PER`), with the room the routine returns.
ROUTINES = {"TRAP-DOOR-EXIT": "CELLAR", "UP-CHIMNEY-FUNCTION": "KITCHEN"}
# Conditions of the game a level takes as already met.
MET = {
    "zork-1-egg": {"KITCHEN-WINDOW IS OPEN": "the window is open", "PER TRAP-DOOR-EXIT": "the rug is moved, the trap door open"},
    "zork-1-dam": {"TROLL-FLAG": "the troll is dead by now", "EMPTY-HANDED": "the basket carries the load past the narrow passage"},
    "zork-1-hades": {"DOME-FLAG": "the rope is tied to the railing", "COFFIN-CURE": "no coffin is carried"},
}
# Passages of the game between two rooms of a level that the level leaves out.
LEFT_OUT = {
    "zork-1-egg": {
        ("KITCHEN", "STUDIO"): "IF FALSE-FLAG: never open",
        ("CELLAR", "LIVING-ROOM"): "barred behind the player; a second way up besides the chimney and the strange passage",
    },
    "zork-1-dam": {},
    "zork-1-hades": {("LAND-OF-LIVING-DEAD", "ENTRANCE-TO-HADES"): "the goal is reached"},
}


def _ids(name: str, room: str) -> set[str]:
    if room in PLACES[name]:
        return PLACES[name][room]
    found = {i for i, r in ROOMS.items() if r["name"].lower().removeprefix("the ").replace("-", "_").replace(" ", "_") == room}
    assert len(found) == 1, (room, found)
    return found


def _passages(name: str) -> dict[tuple[str, str], set[str]]:
    """(room, room) of the level -> the conditions of the passages the game has between them."""
    level = load_level(ROOT / "levels-broken" / f"{name}.yaml")
    where = {i: room for room in level.rooms for i in _ids(name, room)}
    out: dict[tuple[str, str], set[str]] = {}
    for i, room in where.items():
        for _, to, condition in ROOMS[i]["exits"]:
            to = to or ROUTINES.get(condition.removeprefix("PER "))
            if to in where and where[to] != room:
                out.setdefault((room, where[to]), set()).add(condition)
    return out


def test_the_table_is_the_whole_map_and_says_where_it_is_from():
    assert len(ROOMS) == 110 and sum(len(r["exits"]) for r in ROOMS.values()) == 315
    assert "97b7b3d68c075dd9af7da499c3e9690ada3471fd/1dungeon.zil" in TABLE["from"]["source"]
    licence = (ROOT / "tests" / "data" / "zork1-LICENSE.txt").read_text(encoding="utf-8")
    assert licence.startswith("MIT License") and "Copyright (c) 2025 Microsoft" in licence


@pytest.mark.parametrize("folder", ["levels", "levels-broken"])
@pytest.mark.parametrize("name", NAMES)
def test_every_passage_of_a_level_is_a_passage_of_the_game(folder, name):
    level = load_level(ROOT / folder / f"{name}.yaml")
    game = _passages(name)
    mine = {}
    for e in level.exits:
        mine.setdefault((e.src, e.dst), []).append(e)
    assert all(len(v) == 1 for v in mine.values())
    for (a, b), (e,) in mine.items():
        assert (a, b) in game, f"{a}->{b} is not in the game"
        open_for_all = "" in game[a, b] or game[a, b] <= set(MET[name])
        if not e.requires.names():
            assert open_for_all, f"{a}->{b} needs {game[a, b]} in the game"
        elif (a, b) != ("dam_lobby", "maintenance_room"):  # the flood is a routine, not an exit condition
            assert "" not in game[a, b], f"{a}->{b} is always open in the game"
    missing = set(game) - set(mine)
    left = {tuple(next(r for r in level.rooms if i in _ids(name, r)) for i in pair) for pair in LEFT_OUT[name]}
    assert missing == left, f"passages of the game the level does not have: {missing - left}; listed but present: {left - missing}"


@pytest.mark.parametrize("group,first,last", [(MAZE, "MAZE-1", "MAZE-15"), (MINE, "MINE-ENTRANCE", "LOWER-SHAFT"),
                                              (MINE, "LADDER-BOTTOM", "DEAD-END-5")])
def test_a_room_that_stands_for_several_is_one_connected_place(group, first, last):
    def reach(start: str) -> set[str]:
        seen, todo = {start}, [start]
        while todo:
            for _, to, _ in ROOMS[todo.pop()]["exits"]:
                if to in group and to not in seen:
                    seen.add(to)
                    todo.append(to)
        return seen

    assert last in reach(first) and first in reach(last)


@pytest.mark.parametrize("name,label,reason", [
    ("zork-1-egg", "do kill_the_thief", "flag 'thief_dead' is now set, but give_the_egg_to_the_thief needs it unset"),
    ("zork-1-dam", "do wait_while_the_water_rises", "flag 'room_full_of_water' is now set, but dam_lobby->maintenance_room needs it unset"),
    ("zork-1-hades", "do light_the_candles_with_the_torch", "candles is spent, but light_the_candles_with_a_match still needs it"),
])
def test_the_one_fatal_move_is_the_one_the_guides_warn_about(name, label, reason):
    broken, fixed = (analyze(load_level(ROOT / f / f"{name}.yaml")) for f in ("levels-broken", "levels"))
    assert broken.verdict == "SOFTLOCK" and {f.label for f in broken.fatal_moves} == {label}
    assert broken.fatal_moves[0].reason == reason
    assert fixed.verdict == "OK"


def test_the_thief_is_fatal_only_before_he_has_the_egg():
    r = analyze(load_level(ROOT / "levels-broken" / "zork-1-egg.yaml"))
    assert all("do give_the_egg_to_the_thief" not in f.path for f in r.fatal_moves)
    level = load_level(ROOT / "levels" / "zork-1-egg.yaml")
    way = analyze(level).walkthrough
    assert way.index("do give_the_egg_to_the_thief") < way.index("do kill_the_thief") < way.index("do take_the_canary")


@pytest.mark.parametrize("name", NAMES)
def test_the_fixed_level_differs_in_one_rule(name):
    """Two rules for the dam: the flood is an action and the condition it breaks."""
    broken, fixed = (load_level(ROOT / f / f"{name}.yaml") for f in ("levels-broken", "levels"))
    assert broken.rooms == fixed.rooms and broken.goal == fixed.goal and broken.inventory == fixed.inventory
    changed = set(broken.actions) ^ set(fixed.actions), set(broken.exits) ^ set(fixed.exits)
    assert {a.id for a in changed[0]} == {{"zork-1-egg": "kill_the_thief", "zork-1-dam": "wait_while_the_water_rises",
                                           "zork-1-hades": "light_the_candles_with_the_torch"}[name]}
    assert {(e.src, e.dst) for e in changed[1]} == ({("dam_lobby", "maintenance_room")} if name == "zork-1-dam" else set())
