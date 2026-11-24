"""Plain-text rendering of a Report and the process exit code."""

from __future__ import annotations

from softlock.checks import Report

_EXIT = {"OK": 0, "SOFTLOCK": 1, "UNBEATABLE": 1, "INCOMPLETE": 2}


def exit_code(r: Report) -> int:
    return _EXIT[r.verdict]


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def render(r: Report) -> str:
    lines: list[str] = []
    if r.verdict == "OK":
        lines.append(f"{r.level}: OK  ({_plural(r.states, 'state')}, no softlocks)")
        if r.walkthrough is not None:
            lines.append("")
            lines.append(
                f"Shortest walkthrough ({_plural(len(r.walkthrough), 'move')}): "
                + (", ".join(r.walkthrough) if r.walkthrough else "none, the start is already the goal")
            )
    elif r.verdict == "SOFTLOCK":
        lines.append(
            f"{r.level}: SOFTLOCK  ({_plural(r.states, 'state')}, "
            f"{_plural(len(r.traps), 'trap state')}, {_plural(len(r.fatal_moves), 'fatal move')})"
        )
        groups: dict[str, list] = {}
        for f in r.fatal_moves:
            groups.setdefault(f.ref, []).append(f)
        for members in groups.values():
            f = min(members, key=lambda m: (len(m.path), m.src))
            lines.append("")
            note = (f"  (fatal in {len(members)} different situations; the shortest is shown)"
                    if len(members) > 1 else "")
            lines.append(f"Fatal move: {f.label}{note}")
            lines.append("  how to get there: " + (", ".join(f.path) if f.path else "from the start"))
            lines.append(f"  why: {f.reason}")
    elif r.verdict == "UNBEATABLE":
        lines.append(
            f"{r.level}: UNBEATABLE  ({_plural(r.states, 'state')}; "
            "the goal cannot be reached from the start)"
        )
    else:
        lines.append(f"{r.level}: INCOMPLETE  (state limit {r.max_states} reached; nothing is guaranteed)")
    warnings = [f"Warning: room '{x}' is never reachable" for x in r.dead_rooms]
    warnings += [f"Warning: item '{x}' is never picked up" for x in r.dead_items]
    if warnings:
        lines.append("")
        lines.extend(warnings)
    return "\n".join(lines)
