"""Level model and loader: YAML (format v1) or a Tiled map."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from softlock import tiled
from softlock.expr import Expr, ExprError, parse

MAP_SUFFIX = ".tmj"
RESERVED_PREFIX = "open:"
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_KEYWORDS = frozenset({"true", "and", "or", "not"})
_URL = re.compile(r"https://[^\s\"']+")
_MAX_TITLE, _MAX_ABOUT, _MAX_SOURCE = 60, 200, 300
_TOP_KEYS = {"name", "title", "about", "source", "start", "goal", "inventory", "rooms", "exits", "actions"}
_GOAL_KEYS = {"room", "requires"}
_ROOM_KEYS = {"items"}
_EXIT_KEYS = {"from", "to", "requires", "consumes", "sets", "door", "both"}
_ACTION_KEYS = {"id", "room", "requires", "consumes", "sets"}


class LevelError(ValueError):
    """Raised when a level description is invalid."""


@dataclass(frozen=True)
class Exit:
    id: str
    src: str
    dst: str
    requires: Expr
    consumes: tuple[str, ...]
    door: str | None
    sets: tuple[str, ...]
    passage: str | None = None  # "a<->b" for both directions of a `both: true` exit


@dataclass(frozen=True)
class Action:
    id: str
    room: str
    requires: Expr
    consumes: tuple[str, ...]
    sets: tuple[str, ...]


@dataclass(frozen=True)
class Goal:
    room: str
    requires: Expr


@dataclass(frozen=True)
class Level:
    name: str
    start: str
    goal: Goal
    rooms: dict[str, tuple[str, ...]]
    exits: tuple[Exit, ...]
    actions: tuple[Action, ...]
    inventory: tuple[str, ...] = ()  # carried from the start, repeated by quantity
    # Texts for people, shown by the page only: no check, graph or store reads them.
    title: str | None = None
    about: str | None = None
    source: str | None = None

    @property
    def item_kinds(self) -> frozenset[str]:
        return frozenset(i for items in self.rooms.values() for i in items) | frozenset(self.inventory)

    @property
    def flags(self) -> frozenset[str]:
        names = {s for e in self.exits for s in e.sets}
        names |= {s for a in self.actions for s in a.sets}
        return frozenset(names)


def _name(value: Any, where: str) -> str:
    if not isinstance(value, str) or not _NAME.fullmatch(value) or value in _KEYWORDS:
        raise LevelError(
            f"{where}: invalid name {value!r} (use letters, digits and '_', "
            "not starting with a digit, and not true/and/or/not)"
        )
    return value


def _line(value: Any, most: int, where: str) -> str | None:
    if value is None:
        return None
    # isprintable: no line break of any kind, no tab, no control character
    if not isinstance(value, str) or not value.strip() or len(value) > most or not value.isprintable():
        raise LevelError(f"{where}: expected one line of 1 to {most} printable characters, got {value!r}")
    return value


def _url(value: Any, where: str) -> str | None:
    if value is None:
        return None
    if (
        not isinstance(value, str) or len(value) > _MAX_SOURCE
        or not _URL.fullmatch(value) or not value.isprintable()
    ):
        raise LevelError(
            f"{where}: expected an https:// URL of at most {_MAX_SOURCE} characters "
            f"without spaces or quotes, got {value!r}"
        )
    return value


def _only_keys(spec: dict, allowed: set[str], where: str) -> None:
    for key in spec:
        if key not in allowed:
            raise LevelError(f"{where}: unknown key {key!r}")


def _names(value: Any, where: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (_name(value, where),)
    if isinstance(value, list):
        return tuple(_name(v, where) for v in value)
    raise LevelError(f"{where}: expected a name or a list of names, got {value!r}")


def _expr(value: Any, where: str) -> Expr:
    if value is not None and not isinstance(value, str):
        raise LevelError(f"{where}: requires must be a string, got {value!r}")
    try:
        return parse(value)
    except ExprError as e:
        raise LevelError(f"{where}: {e}") from e


def _room(rooms: dict[str, tuple[str, ...]], value: Any, where: str) -> str:
    room = _name(value, where)
    if room not in rooms:
        raise LevelError(f"{where}: unknown room {room!r}")
    return room


def parse_level(data: dict, name: str) -> Level:
    if not isinstance(data, dict):
        raise LevelError(f"level {name}: top level must be a mapping")
    _only_keys(data, _TOP_KEYS, f"level {name}")
    for key in ("start", "goal", "rooms"):
        if data.get(key) is None:
            raise LevelError(f"level {name}: missing '{key}'")
    if not isinstance(data["rooms"], dict):
        raise LevelError("rooms: expected a mapping of room name to its description")
    if not isinstance(data["goal"], dict):
        raise LevelError("goal: expected a mapping like {room: <name>}")

    _only_keys(data["goal"], _GOAL_KEYS, "goal")
    rooms: dict[str, tuple[str, ...]] = {}
    for rname, body in data["rooms"].items():
        rname = _name(rname, "rooms")
        if body is None:
            body = {}
        if not isinstance(body, dict):
            raise LevelError(f"room {rname}: expected a mapping, got {body!r}")
        _only_keys(body, _ROOM_KEYS, f"room {rname}")
        rooms[rname] = _names(body.get("items"), f"room {rname} items")

    raw_inventory = data.get("inventory")
    if raw_inventory is None:
        raw_inventory = []
    if not isinstance(raw_inventory, list):
        raise LevelError(f"inventory: expected a list of item names, got {raw_inventory!r}")
    inventory = tuple(_name(v, "inventory") for v in raw_inventory)

    title = _line(data.get("title"), _MAX_TITLE, "title")
    about = _line(data.get("about"), _MAX_ABOUT, "about")
    source = _url(data.get("source"), "source")

    start = _room(rooms, data["start"], "start")
    goal = Goal(
        _room(rooms, data["goal"].get("room"), "goal"),
        _expr(data["goal"].get("requires"), "goal"),
    )

    exits: list[Exit] = []
    seen_pairs: dict[tuple[str, str], int] = {}

    def add_exit(a: str, b: str, spec: dict, door: str | None, where: str) -> None:
        n = seen_pairs.get((a, b), 0) + 1
        seen_pairs[(a, b)] = n
        eid = f"{a}->{b}" if n == 1 else f"{a}->{b}#{n}"
        consumes = _names(spec.get("consumes"), f"{where} consumes")
        exits.append(Exit(
            id=eid, src=a, dst=b,
            requires=_expr(spec.get("requires"), where),
            consumes=consumes,
            door=(spec.get("door") or door or eid) if consumes else None,
            sets=_names(spec.get("sets"), f"{where} sets"),
            passage=door,
        ))

    raw_exits = data.get("exits") or []
    if not isinstance(raw_exits, list):
        raise LevelError("exits: expected a list")
    for i, spec in enumerate(raw_exits):
        if not isinstance(spec, dict):
            raise LevelError(f"exit #{i + 1}: expected a mapping, got {spec!r}")
        a = _name(spec.get("from"), f"exit #{i + 1} from")
        b = _name(spec.get("to"), f"exit #{i + 1} to")
        where = f"exit {a}->{b}"
        _only_keys(spec, _EXIT_KEYS, where)
        if not isinstance(spec.get("both", False), bool):
            raise LevelError(f"{where}: 'both' must be true or false, got {spec['both']!r}")
        if spec.get("door") is not None:
            _name(spec["door"], f"{where} door")
            if spec.get("consumes") is None:
                raise LevelError(f"{where}: 'door' needs 'consumes' (only an exit that spends items is a door)")
        _room(rooms, a, where)
        _room(rooms, b, where)
        both = bool(spec.get("both"))
        add_exit(a, b, spec, f"{a}<->{b}" if both else None, where)
        if both:
            add_exit(b, a, spec, f"{a}<->{b}", f"exit {b}->{a}")

    actions: list[Action] = []
    raw_actions = data.get("actions") or []
    if not isinstance(raw_actions, list):
        raise LevelError("actions: expected a list")
    for i, spec in enumerate(raw_actions):
        if not isinstance(spec, dict):
            raise LevelError(f"action #{i + 1}: expected a mapping, got {spec!r}")
        aid = _name(spec.get("id"), f"action #{i + 1} id")
        where = f"action {aid}"
        _only_keys(spec, _ACTION_KEYS, where)
        if any(a.id == aid for a in actions):
            raise LevelError(f"{where}: duplicate action id")
        actions.append(Action(
            id=aid,
            room=_room(rooms, spec.get("room"), where),
            requires=_expr(spec.get("requires"), where),
            consumes=_names(spec.get("consumes"), f"{where} consumes"),
            sets=_names(spec.get("sets"), f"{where} sets"),
        ))

    level = Level(
        name=str(data.get("name") or name),
        start=start, goal=goal, rooms=rooms,
        exits=tuple(exits), actions=tuple(actions), inventory=inventory,
        title=title, about=about, source=source,
    )
    _check_names(level)
    return level


def _check_names(level: Level) -> None:
    items, flags = level.item_kinds, level.flags
    for n in sorted(items & flags):
        raise LevelError(f"name {n!r} is used both as an item and as a flag")
    for n in sorted(items | flags):
        if n.startswith(RESERVED_PREFIX):
            raise LevelError(f"name {n!r}: names starting with {RESERVED_PREFIX!r} are reserved")
    known = items | flags

    def check(where: str, requires: Expr, consumes: tuple[str, ...]) -> None:
        for n in sorted(requires.names()):
            if n not in known:
                raise LevelError(f"{where}: unknown name {n!r} in requires {requires.source!r}")
        for n in consumes:
            if n in flags:
                raise LevelError(f"{where}: cannot consume flag {n!r}")
            if n not in items:
                raise LevelError(f"{where}: unknown item {n!r} in consumes")

    check("goal", level.goal.requires, ())
    for e in level.exits:
        check(f"exit {e.id}", e.requires, e.consumes)
    for a in level.actions:
        check(f"action {a.id}", a.requires, a.consumes)


def parse_level_text(text: str, name: str, source: str | None = None) -> Level:
    """Parse the text of a level; `source` (default `name`) prefixes parse errors. A source ending in
    `.tmj` is a Tiled map, anything else is YAML."""
    where = source if source is not None else name
    if where.lower().endswith(MAP_SUFFIX):
        try:
            return parse_level(tiled.level_data(text), name)
        except tiled.TiledError as e:
            raise LevelError(f"{where}: {e}") from e
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise LevelError(f"{where}: cannot parse YAML: {e}") from e
    if not isinstance(data, dict):
        raise LevelError(f"{where}: top level must be a mapping")
    return parse_level(data, name)


def load_level(path: str | os.PathLike) -> Level:
    p = Path(path)
    try:
        text = p.read_bytes().decode("utf-8")
    except OSError as e:
        raise LevelError(f"{p}: cannot read file: {e.strerror or e}") from e
    except UnicodeDecodeError as e:
        raise LevelError(f"{p}: cannot parse YAML: {e}") from e
    try:
        return parse_level_text(text, p.stem, str(p))
    except LevelError as e:
        if str(e).startswith(f"{p}: "):
            raise
        raise LevelError(f"{p}: {e}") from e
