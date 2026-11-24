"""Measured comparison: naive checks vs SoftLock on generated levels."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from softlock.checks import analyze
from softlock.expand import expand
from softlock.gen import generate
from softlock.model import Level

BENCH_MAX_STATES = 5000


def map_reachable(level: Level) -> bool:
    """The naive check: is the goal room reachable on the room map, ignoring every condition."""
    links: dict[str, set[str]] = {}
    for e in level.exits:
        links.setdefault(e.src, set()).add(e.dst)
    seen, todo = {level.start}, [level.start]
    while todo:
        for nxt in links.get(todo.pop(), ()):
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    return level.goal.room in seen


def reference_verdict(level: Level, max_states: int = BENCH_MAX_STATES) -> tuple[str, int]:
    """Verification only: verdict and trap count by a plain reverse BFS over the state graph.

    Shares the state expansion with the product but none of the Cypher conclusions.
    """
    graph = expand(level, max_states)
    if not graph.complete:
        return "INCOMPLETE", 0
    back: dict[int, list[int]] = {}
    for m in graph.moves:
        back.setdefault(m.dst, []).append(m.src)
    can_win = set(graph.goals)
    todo = deque(graph.goals)
    while todo:
        for prev in back.get(todo.popleft(), ()):
            if prev not in can_win:
                can_win.add(prev)
                todo.append(prev)
    traps = len(graph.states) - len(can_win)
    if graph.start not in can_win:
        return "UNBEATABLE", traps
    return ("SOFTLOCK" if traps else "OK"), traps


@dataclass(frozen=True)
class BenchRow:
    seed: int
    verdict: str
    states: int
    map_reachable: bool
    winnable: bool  # the verdict is not UNBEATABLE
    traps: int
    agrees: bool = True  # Cypher verdict and trap count equal the pure-Python reference


def run_bench(count: int = 200, first_seed: int = 1) -> list[BenchRow]:
    rows = []
    for seed in range(first_seed, first_seed + count):
        level = generate(seed)
        report = analyze(level, max_states=BENCH_MAX_STATES)
        ref = reference_verdict(level)
        rows.append(BenchRow(
            seed=seed, verdict=report.verdict, states=report.states,
            map_reachable=map_reachable(level),
            winnable=report.verdict != "UNBEATABLE",
            traps=len(report.traps),
            agrees=ref == (report.verdict, len(report.traps)),
        ))
    return rows


def summarize(rows: list[BenchRow]) -> dict[str, int]:
    """INCOMPLETE levels are counted on their own and left out of every other line."""
    done = [r for r in rows if r.verdict != "INCOMPLETE"]
    return {
        "levels": len(rows),
        "incomplete": len(rows) - len(done),
        "map_says_ok": sum(r.map_reachable for r in done),
        "winnable_says_ok": sum(r.winnable for r in done),
        "softlock_ok": sum(r.verdict == "OK" for r in done),
        "missed_by_map": sum(r.map_reachable and r.verdict in ("SOFTLOCK", "UNBEATABLE") for r in done),
        "missed_by_winnable": sum(r.winnable and r.verdict == "SOFTLOCK" for r in done),
        "cross_check_agree": sum(r.agrees for r in done),
    }


def render_results(
    rows: list[BenchRow], count: int, first_seed: int, out: str, seconds: float, today: str,
) -> str:
    from importlib.metadata import version

    s = summarize(rows)
    done = s["levels"] - s["incomplete"]
    command = f"softlock bench --count {count} --seed {first_seed} --out {out}"
    raw = "".join(f"| {k} | {v} |\n" for k, v in s.items())
    return f"""\
# Benchmark: winning-playthrough check vs SoftLock

{s['levels']} generated levels (seeds {first_seed}..{first_seed + count - 1}), {s['incomplete']} incomplete.
The levels are synthetic: random room maps with consumable keys, not real game levels.

## Main comparison

| Check | Says "level is fine" | Of those, softlocked |
|---|---|---|
| A winning playthrough exists | {s['winnable_says_ok']} of {done} | {s['missed_by_winnable']} |

{s['winnable_says_ok']} levels have a winning playthrough, yet {s['missed_by_winnable']} of them hold a softlock that the winning-playthrough check does not report.
SoftLock finds a trap state in each of those {s['missed_by_winnable']} levels, and calls {s['softlock_ok']} levels fine.

## Cross-check

SoftLock's Cypher verdict and trap count equal an independent pure-Python search (reverse BFS over the same expanded state graph) on {s['cross_check_agree']} of {done} levels.

## Trivial baseline (not evidence)

A check that only asks whether the goal room is reachable on the room map, ignoring all conditions, says "fine" for {s['map_says_ok']} of {done} levels, and {s['missed_by_map']} of those are softlocked or unbeatable. This passes every level by construction of the generator: the map is always a connected tree walkable both ways, so the goal room is always reachable. It says nothing about how good a map check is.

## Raw counts

| Line | Count |
|---|---|
{raw}
- Reproduce: `{command}`
- softlock {version('softlock')}, relate-db {version('relate-db')}
- Date: {today}
- Run time: {seconds:.1f} s (wall clock, measurement only, without writing this file)
- State cap per level: {BENCH_MAX_STATES}
"""
