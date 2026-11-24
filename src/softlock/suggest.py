"""Single-edit fix suggestions: try each edit, judge it by a full re-check."""

from __future__ import annotations

from dataclasses import replace

from softlock.checks import FatalMove, analyze
from softlock.expr import parse
from softlock.model import Exit, Level

MAX_CHECKS = 200
_FREE = parse(None).source


def _is_free(e: Exit) -> bool:
    return e.requires.source == _FREE and not e.consumes


def _two_way(level: Level, e: Exit) -> Level:
    n = 1 + sum(1 for x in level.exits if (x.src, x.dst) == (e.dst, e.src))
    eid = f"{e.dst}->{e.src}" if n == 1 else f"{e.dst}->{e.src}#{n}"
    back = replace(e, id=eid, src=e.dst, dst=e.src)
    return replace(level, exits=level.exits + (back,))


def _candidates(level: Level, fatal: tuple[FatalMove, ...]):
    """(text, edited level) pairs: kinds (a), then (b), then (c), each sorted by text."""
    by_id = {e.id: e for e in level.exits}
    add, two_way, no_cost = {}, {}, {}
    for f in fatal:
        for kind in f.consumed:
            for room, items in level.rooms.items():
                if kind in items:
                    rooms = {**level.rooms, room: items + (kind,)}
                    add[f"add one more '{kind}' to {room}"] = replace(level, rooms=rooms)
        e = by_id.get(f.ref)
        if e is None:
            continue
        if not f.consumed:
            if not any(x.src == e.dst and x.dst == e.src and _is_free(x) for x in level.exits):
                two_way[f"make {e.id} two-way"] = _two_way(level, e)
            continue
        for kind in f.consumed:
            left = tuple(k for k in e.consumes if k != kind)
            edited = replace(e, consumes=left, door=e.door if left else None)
            exits = tuple(edited if x.id == e.id else x for x in level.exits)
            no_cost[f"make {e.id} not consume '{kind}'"] = replace(level, exits=exits)
    for group in (add, two_way, no_cost):
        yield from sorted(group.items())


def suggest(level: Level, limit: int = 5, max_checks: int = MAX_CHECKS) -> list[str]:
    report = analyze(level)
    if report.verdict != "SOFTLOCK":
        return []
    found: list[str] = []
    checks = 0
    for text, edited in _candidates(level, report.fatal_moves):
        if checks >= max_checks or len(found) >= limit:
            break
        checks += 1
        if analyze(edited).verdict == "OK":
            found.append(text)
    return found
