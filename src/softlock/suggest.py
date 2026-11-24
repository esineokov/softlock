"""Single-edit fix suggestions: try each edit, judge it by a full re-check."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace

from softlock.checks import FatalMove, Report, analyze
from softlock.model import Exit, Level

MAX_CHECKS = 200


@dataclass(frozen=True)
class Suggestions:
    fixes: tuple[str, ...]
    checks: int  # analyze calls made here, the initial one included unless a report was passed
    exhausted: bool  # candidates were left untried because the budget ran out
    verdict: str  # verdict of the original level


def _needs_reverse(level: Level, e: Exit) -> bool:
    """True when the reverse exit that `both: true` would add is not already there."""
    return not any(
        x.src == e.dst and x.dst == e.src and x.requires.source == e.requires.source
        and not x.consumes
        for x in level.exits
    )


def _two_way(level: Level, e: Exit) -> Level:
    """Add the reverse exit exactly as `both: true` would (shared door if it consumes)."""
    n = 1 + sum(1 for x in level.exits if (x.src, x.dst) == (e.dst, e.src))
    eid = f"{e.dst}->{e.src}" if n == 1 else f"{e.dst}->{e.src}#{n}"
    door = None
    exits = level.exits
    if e.consumes:
        door = e.door if e.door and e.door != e.id else f"{e.src}<->{e.dst}"
        exits = tuple(replace(x, door=door) if x.id == e.id else x for x in exits)
    back = replace(e, id=eid, src=e.dst, dst=e.src, door=door)
    return replace(level, exits=exits + (back,))


def _candidates(level: Level, fatal: tuple[FatalMove, ...]) -> Iterator[tuple[str, Level]]:
    """(text, edited level) pairs: kinds (a), then (b), then (c), each sorted by text."""
    by_id = {e.id: e for e in level.exits}
    add: dict[str, Level] = {}
    two_way: dict[str, Level] = {}
    no_cost: dict[str, Level] = {}
    for f in fatal:
        for kind in f.consumed:
            in_rooms = False
            for room, items in level.rooms.items():
                if kind in items:
                    in_rooms = True
                    rooms = {**level.rooms, room: items + (kind,)}
                    add[f"add one more '{kind}' to {room}"] = replace(level, rooms=rooms)
            if not in_rooms and kind in level.inventory:
                add[f"add one more '{kind}' to the start inventory"] = replace(
                    level, inventory=level.inventory + (kind,))
        e = by_id.get(f.ref)
        if e is None:
            continue
        if not f.consumed:
            if _needs_reverse(level, e):
                two_way[f"make {e.id} two-way"] = _two_way(level, e)
            continue
        for kind in f.consumed:
            left = tuple(k for k in e.consumes if k != kind)
            edited = replace(e, consumes=left, door=e.door if left else None)
            exits = tuple(edited if x.id == e.id else x for x in level.exits)
            no_cost[f"make {e.id} not consume '{kind}'"] = replace(level, exits=exits)
    for group in (add, two_way, no_cost):
        yield from sorted(group.items())


def find_fixes(
    level: Level, limit: int = 5, max_checks: int = MAX_CHECKS, report: Report | None = None
) -> Suggestions:
    checks = 0
    if report is None:
        report = analyze(level)
        checks = 1
    if report.verdict != "SOFTLOCK":
        return Suggestions((), checks, False, report.verdict)
    found: list[str] = []
    exhausted = False
    for text, edited in _candidates(level, report.fatal_moves):
        if len(found) >= limit:
            break
        if checks >= max_checks:
            exhausted = True
            break
        checks += 1
        if analyze(edited).verdict == "OK":
            found.append(text)
    return Suggestions(tuple(found), checks, exhausted, report.verdict)


def suggest(level: Level, limit: int = 5) -> list[str]:
    return list(find_fixes(level, limit).fixes)
