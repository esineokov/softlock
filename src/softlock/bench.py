"""Measured comparison: naive checks vs SoftLock on generated levels."""

from __future__ import annotations

from dataclasses import dataclass

from softlock.checks import analyze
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


@dataclass(frozen=True)
class BenchRow:
    seed: int
    verdict: str
    states: int
    map_reachable: bool
    winnable: bool  # the verdict is not UNBEATABLE
    traps: int


def run_bench(count: int = 200, first_seed: int = 1) -> list[BenchRow]:
    rows = []
    for seed in range(first_seed, first_seed + count):
        level = generate(seed)
        report = analyze(level, max_states=BENCH_MAX_STATES)
        rows.append(BenchRow(
            seed=seed, verdict=report.verdict, states=report.states,
            map_reachable=map_reachable(level),
            winnable=report.verdict != "UNBEATABLE",
            traps=len(report.traps),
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
    }


def render_results(
    rows: list[BenchRow], count: int, first_seed: int, out: str, seconds: float, today: str,
) -> str:
    from importlib.metadata import version

    s = summarize(rows)
    done = s["levels"] - s["incomplete"]
    command = f"softlock bench --count {count} --seed {first_seed} --out {out}"
    return f"""\
# Benchmark: naive checks vs SoftLock

{s['levels']} generated levels (seeds {first_seed}..{first_seed + count - 1}), {s['incomplete']} incomplete.
The levels are synthetic: random room maps with consumable keys, not real game levels.

| Check | Says "level is fine" | Of those, softlocked or unbeatable |
|---|---|---|
| Goal room reachable on the room map (conditions ignored) | {s['map_says_ok']} of {done} | {s['missed_by_map']} |
| A winning playthrough exists | {s['winnable_says_ok']} of {done} | {s['missed_by_winnable']} (softlocked) |
| SoftLock (no trap states) | {s['softlock_ok']} of {done} | 0 |

Main number: a winning playthrough exists in {s['winnable_says_ok']} levels, yet {s['missed_by_winnable']} of them hold a softlock that only SoftLock finds.

| Line | Count |
|---|---|
""" + "".join(f"| {k} | {v} |\n" for k, v in s.items()) + f"""
- Reproduce: `{command}`
- softlock {version('softlock')}, relate-db {version('relate-db')}
- Date: {today}
- Run time: {seconds:.1f} s (wall clock)
- State cap per level: {BENCH_MAX_STATES}
"""
