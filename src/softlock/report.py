"""Plain-text rendering of a Report and the process exit code."""

from __future__ import annotations

from softlock import checks
from softlock.checks import FatalMove, Report

_EXIT = {"OK": 0, "SOFTLOCK": 1, "UNBEATABLE": 1, "INCOMPLETE": 2}


def exit_code(r: Report) -> int:
    return _EXIT[r.verdict]


def plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def warning_lines(r: Report) -> list[str]:
    warnings = [f"Warning: room '{x}' is never reachable" for x in r.dead_rooms]
    return warnings + [f"Warning: item '{x}' is never picked up" for x in r.dead_items]


def fatal_groups(r: Report) -> list[tuple[FatalMove, int]]:
    """One entry per exit/item/action that is fatal: its shortest explained occurrence (any
    occurrence if none is explained) and the count of all occurrences."""
    groups: dict[str, list[FatalMove]] = {}
    for f in r.fatal_moves:
        groups.setdefault(f.ref, []).append(f)
    out = []
    for m in groups.values():
        explained = [x for x in m if x.path is not None]
        shown = min(explained, key=lambda x: (len(x.path), x.src)) if explained else min(m, key=lambda x: x.src)
        out.append((shown, len(m)))
    return out


def _how_to_get_there(f: FatalMove) -> str:
    if f.path is None:
        return "  how to get there: (not computed)"
    return "  how to get there: " + (", ".join(f.path) if f.path else "from the start")


def render_explain(r: Report, traps: list[dict]) -> str:
    """The report plus every trap state (`traps` are the rows of Q_TRAPS)."""
    if r.verdict == "OK":
        head = f"{r.level}: OK  (nothing to explain, no softlocks)"
        return "\n".join([head, "", *warning_lines(r)]) if warning_lines(r) else head
    text = render(r)
    if r.verdict == "UNBEATABLE":
        return text + "\n\nNo fatal moves to explain: no state is winnable."
    if r.verdict == "INCOMPLETE":
        return text
    lines = ["", f"Trap states ({len(traps)}), from which the goal can no longer be reached:"]
    lines += [
        f"  state {t['id']}: room {t['room']}, carrying {', '.join(t['inv']) if t['inv'] else 'nothing'}"
        for t in traps
    ]
    return text + "\n" + "\n".join(lines)


def fatal_count(r: Report) -> str:
    """`1 fatal move`, or `1 fatal move in 6 situations` when it is fatal in more than one."""
    moves, situations = len(fatal_groups(r)), len({f.src for f in r.fatal_moves})
    return plural(moves, "fatal move") + (f" in {situations} situations" if situations > moves else "")


def render(r: Report) -> str:
    lines: list[str] = []
    if r.verdict == "OK":
        lines.append(f"{r.level}: OK  ({plural(r.states, 'state')}, no softlocks)")
        if r.walkthrough is not None:
            lines.append("")
            lines.append(
                f"Shortest walkthrough ({plural(len(r.walkthrough), 'move')}): "
                + (", ".join(r.walkthrough) if r.walkthrough else "none, the start is already the goal")
            )
    elif r.verdict == "SOFTLOCK":
        lines.append(
            f"{r.level}: SOFTLOCK  ({plural(r.states, 'state')}, "
            f"{plural(len(r.traps), 'trap state')}, {fatal_count(r)})"
        )
        for f, n in fatal_groups(r):
            lines.append("")
            note = (f"  (fatal in {n} different situations; the shortest is shown)" if n > 1 else "")
            lines.append(f"Fatal move: {f.label}{note}")
            lines.append(_how_to_get_there(f))
            lines.append(f"  why: {f.reason if f.reason is not None else '(not computed)'}")
    elif r.verdict == "UNBEATABLE":
        lines.append(
            f"{r.level}: UNBEATABLE  ({plural(r.states, 'state')}; "
            "the goal cannot be reached from the start)"
        )
    else:
        lines.append(f"{r.level}: INCOMPLETE  (state limit {r.max_states} reached; nothing is guaranteed)")
    warnings = warning_lines(r)
    if warnings:
        lines.append("")
        lines.extend(warnings)
    if r.verdict == "SOFTLOCK" and r.explained < len(r.fatal_moves):
        lines.append("")
        lines.append(f"Note: {r.explained} of {len(r.fatal_moves)} fatal moves, counted in every situation, were explained "
                     f"(limit {checks.MAX_EXPLAINED}); the verdict and the list of fatal moves are complete.")
    return "\n".join(lines)
