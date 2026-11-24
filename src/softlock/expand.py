"""Breadth-first expansion of a level into its state graph (pure Python)."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from softlock.model import RESERVED_PREFIX, Level

DEFAULT_MAX_STATES = 20000


@dataclass(frozen=True)
class State:
    room: str
    inv: tuple[tuple[str, int], ...]
    flags: frozenset[str]
    taken: frozenset[str]

    @property
    def key(self) -> str:
        parts = [self.room]
        parts += [f"{name}={qty}" for name, qty in self.inv]
        parts += sorted(self.flags)
        parts += sorted(self.taken)
        return "|".join(parts)


@dataclass(frozen=True)
class Move:
    src: int
    dst: int
    kind: str  # "go", "take" or "do"
    label: str
    ref: str
    consumed: tuple[str, ...]


@dataclass(frozen=True)
class StateGraph:
    states: list[State]
    moves: list[Move]
    start: int
    goals: frozenset[int]
    complete: bool


def _spend(inv: dict[str, int], consumes: tuple[str, ...]) -> dict[str, int] | None:
    """Return inventory after consuming, or None if something is missing."""
    out = dict(inv)
    for name in consumes:
        if out.get(name, 0) < 1:
            return None
        out[name] -= 1
    return out


def _pack(inv: dict[str, int]) -> tuple[tuple[str, int], ...]:
    return tuple(sorted((n, q) for n, q in inv.items() if q > 0))


def expand(level: Level, max_states: int = DEFAULT_MAX_STATES) -> StateGraph:
    carried: dict[str, int] = {}
    for item in level.inventory:  # the start inventory: no room instance, no `take` move
        carried[item] = carried.get(item, 0) + 1
    start = State(level.start, _pack(carried), frozenset(), frozenset())
    states: list[State] = [start]
    index: dict[State, int] = {start: 0}
    moves: list[Move] = []
    goals: set[int] = set()
    complete = True

    def is_goal(s: State) -> bool:
        return s.room == level.goal.room and level.goal.requires.evaluate(dict(s.inv), s.flags)

    if is_goal(start):
        goals.add(0)

    queue: deque[int] = deque([0])
    while queue:
        src = queue.popleft()
        if src in goals:
            continue  # reaching the goal ends the level: a goal state has no outgoing moves
        s = states[src]
        inv = dict(s.inv)

        # Candidate successors in the required order: take, go, do.
        succ: list[tuple[str, str, str, tuple[str, ...], State]] = []

        counts: dict[str, int] = {}
        for item in level.rooms[s.room]:
            counts[item] = counts.get(item, 0) + 1
        for item in sorted(counts):
            for k in range(counts[item]):
                ref = f"{s.room}/{item}#{k}"
                if ref in s.taken:
                    continue
                new_inv = dict(inv)
                new_inv[item] = new_inv.get(item, 0) + 1
                succ.append(("take", f"take {item} in {s.room}", ref, (),
                             State(s.room, _pack(new_inv), s.flags, s.taken | {ref})))
                break  # only the lowest-numbered untaken instance

        for e in level.exits:
            if e.src != s.room:
                continue
            if e.door is not None and f"{RESERVED_PREFIX}{e.door}" in s.flags:
                new_inv, flags, label, consumed = inv, s.flags | frozenset(e.sets), f"go {e.id}", ()
            else:
                if not e.requires.evaluate(inv, s.flags):
                    continue
                spent = _spend(inv, e.consumes)
                if spent is None:
                    continue
                new_inv, consumed = spent, e.consumes
                flags = s.flags | frozenset(e.sets)
                if e.door is None:
                    label = f"go {e.id}"
                else:
                    flags |= {f"{RESERVED_PREFIX}{e.door}"}
                    label = f"open {e.id}"
            succ.append(("go", label, e.id, consumed,
                         State(e.dst, _pack(new_inv), flags, s.taken)))

        for a in level.actions:
            if a.room != s.room or not a.requires.evaluate(inv, s.flags):
                continue
            spent = _spend(inv, a.consumes)
            if spent is None:
                continue
            nxt = State(s.room, _pack(spent), s.flags | frozenset(a.sets), s.taken)
            if nxt == s:
                continue
            succ.append(("do", f"do {a.id}", a.id, a.consumes, nxt))

        for kind, label, ref, consumed, nxt in succ:
            dst = index.get(nxt)
            if dst is None:
                if len(states) >= max_states:
                    complete = False
                    queue.clear()
                    break
                dst = len(states)
                states.append(nxt)
                index[nxt] = dst
                queue.append(dst)
                if is_goal(nxt):
                    goals.add(dst)
            moves.append(Move(src, dst, kind, label, ref, consumed))

    return StateGraph(states, moves, 0, frozenset(goals), complete)
