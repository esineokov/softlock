"""Softlock checks: every conclusion is a read-only Cypher query against the store."""

from __future__ import annotations

import os
from dataclasses import dataclass

import relate

from softlock.expand import DEFAULT_MAX_STATES, expand
from softlock.model import Level
from softlock.store import build_store

Q_LEVEL = "MATCH (l:Level) RETURN l.name AS name, l.complete AS complete, l.max_states AS max_states"

Q_STATE_COUNT = "MATCH (s:State) RETURN count(s) AS n"

Q_START = "MATCH (s:State {start: true}) RETURN s.id AS id, s.winnable AS winnable, s.goal AS goal"

Q_TRAPS = """\
MATCH (s:State) WHERE s.winnable IS NULL
RETURN s.id AS id, s.room AS room, s.inv AS inv, s.flags AS flags ORDER BY id"""

Q_FATAL_MOVES = """\
MATCH (a:State)-[m:MOVE]->(b:State)
WHERE a.winnable = true AND b.winnable IS NULL
RETURN a.id AS src, b.id AS dst, b.room AS dst_room, m.kind AS kind, m.label AS label,
       m.ref AS ref, m.consumed AS consumed ORDER BY src, label"""

# What else needed the spent item and is used on a winning path: joins the state graph
# with the level graph. A needer is an exit or action that a winning path uses, or the goal.
# Skipped: the move itself, a door already open in the source state, the other side of the
# door being opened, and an action whose flags are all already set (that use was made). The
# goal is named only when no copy of the item is left after the move.
Q_REASON = """\
MATCH (a:State {id: $src})-[m:MOVE]->(b:State {id: $dst})
UNWIND m.consumed AS lost
WITH DISTINCT a, m, b, lost
MATCH (x)-[:NEEDS]->(:ItemKind {name: lost})
WHERE (x:Goal AND NOT lost IN b.inv) OR ((x:Exit OR x:Action) AND x.id <> m.ref
  AND NOT (x:Exit AND x.door IS NOT NULL AND ('open:' + x.door) IN a.flags)
  AND NOT (x:Exit AND x.door IS NOT NULL AND EXISTS { MATCH (e:Exit {id: m.ref}) WHERE e.door = x.door })
  AND NOT (x:Action AND EXISTS { MATCH (x)-[:SETS]->(:Flag) }
           AND NOT EXISTS { MATCH (x)-[:SETS]->(f:Flag) WHERE NOT f.name IN a.flags })
  AND EXISTS { MATCH (:State {winnable: true})-[w:MOVE {ref: x.id}]->(:State {winnable: true}) })
RETURN DISTINCT lost, CASE WHEN x:Goal THEN 'the goal' ELSE x.id END AS needed_by
ORDER BY needed_by"""

# What the move changed that something else needs absent: a flag the move sets (exit or action
# SETS) that was not set before, or the item kind of a `take`; and a needer that uses that name
# under `not` (NEEDS {negated: true}) and that a winning path uses (an exit or action on a
# winnable -> winnable move), or the goal. Setting a flag or picking up an item can only close
# a needer through a `not`, so a needer that only requires the name plainly is never named.
# It does not evaluate the whole expression: the needer may still be open for another reason.
# Both directions of one `both: true` exit are one needer, named by the smaller exit id.
Q_REASON_CHANGED = """\
MATCH (a:State {id: $src})-[m:MOVE]->(:State {id: $dst})
MATCH (via)-[r:SETS|IS_A]->(n)
WHERE (via:Exit OR via:Action OR via:Item) AND via.id = m.ref
  AND ((type(r) = 'SETS' AND NOT n.name IN a.flags) OR (type(r) = 'IS_A' AND m.kind = 'take'))
WITH DISTINCT a, m, n
MATCH (x)-[d:NEEDS]->(n)
WHERE d.negated = true AND (x:Goal OR ((x:Exit OR x:Action) AND x.id <> m.ref
  AND NOT (x:Exit AND x.door IS NOT NULL AND ('open:' + x.door) IN a.flags)
  AND EXISTS { MATCH (:State {winnable: true})-[w:MOVE {ref: x.id}]->(:State {winnable: true}) }))
WITH n, CASE WHEN x:Goal THEN 'the goal' ELSE coalesce(x.passage, x.id) END AS needer,
     min(CASE WHEN x:Goal THEN 'the goal' ELSE x.id END) AS needed_by
RETURN CASE WHEN n:Flag THEN 'flag' ELSE 'item' END AS what, n.name AS name, needed_by
ORDER BY what, name, needed_by"""

Q_DEAD_ROOMS = "MATCH (r:Room) WHERE NOT EXISTS { MATCH (:State)-[:IN]->(r) } RETURN r.name AS name ORDER BY name"

# OPTIONAL MATCH keeps one row (empty list) when the level has no `take` moves at all.
Q_DEAD_ITEMS = """\
OPTIONAL MATCH ()-[m:MOVE]->() WHERE m.kind = 'take' WITH collect(DISTINCT m.ref) AS taken
MATCH (i:Item) WHERE NOT i.id IN taken RETURN i.id AS id ORDER BY id"""

Q_SHORTEST = """\
MATCH p = shortestPath((s:State {start: true})-[:MOVE*]->(g:State {goal: true}))
RETURN [m IN relationships(p) | m.label] AS steps ORDER BY length(p) LIMIT 1"""

Q_PATH_TO_STATE = """\
MATCH p = shortestPath((s:State {start: true})-[:MOVE*]->(t:State {id: $id}))
RETURN [m IN relationships(p) | m.label] AS steps"""

# A walkthrough never visits the same state twice (the `all/single` filter), so back-and-forth
# detours are not "alternatives". `SHORTEST n` keeps n walks per (start, goal state) pair and the
# filter runs after it, so n is a fixed pool (WALK_POOL), much larger than any k, from which the
# outer ORDER BY / LIMIT picks the k shortest by (length, labels): the result does not depend on
# how the engine breaks ties at the cutoff. Limitation: the result is the k shortest among the
# simple paths inside that pool; a level with more than WALK_POOL shorter walks per goal state
# could miss some. (`SHORTEST n ACYCLIC` is valid in Relate 1.2.0 but did not finish on the
# 353-state manor.) This is a template: its only caller, walkthroughs(), validates k.
WALK_POOL = 1000

# Above this many states walkthroughs() does not run Q_WALKTHROUGHS (Relate has no query
# timeout, and the pooled query can run for minutes): it returns only Q_SHORTEST's walk.
# Measured with k=3 on this project's development machine: a square item lattice (n copies
# each of two items in one room) took 0.9 s at 98 states, 2.9 s at 128, 8.1 s at 162 and 33 s
# at 200; the-manor (353 states) took 0.9 s. The cost depends on the number of equally short
# walks more than on the state count, so the threshold follows the worst shape measured.
WALK_MAX_STATES = 100

Q_WALKTHROUGHS = """MATCH p = SHORTEST {pool} (s:State {{start: true}})-[:MOVE]->+(g:State {{goal: true}})
WHERE all(n IN nodes(p) WHERE single(m IN nodes(p) WHERE m = n))
WITH [m IN relationships(p) | m.label] AS steps
RETURN DISTINCT steps ORDER BY size(steps), steps LIMIT $k"""


@dataclass(frozen=True)
class FatalMove:
    src: int
    dst: int
    label: str
    ref: str
    consumed: tuple[str, ...]
    path: tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class Report:
    level: str
    verdict: str  # "OK" | "SOFTLOCK" | "UNBEATABLE" | "INCOMPLETE"
    states: int
    traps: tuple[int, ...]
    fatal_moves: tuple[FatalMove, ...]
    dead_rooms: tuple[str, ...]
    dead_items: tuple[str, ...]
    walkthrough: tuple[str, ...] | None
    max_states: int = 0


def _rows(db: relate.Connection, q: str, **params) -> list:
    return db.execute(q, params).fetchall()


def _steps(db: relate.Connection, q: str, name: str, **params) -> tuple[str, ...]:
    rows = _rows(db, q, **params)
    if not rows:
        raise RuntimeError(f"{name} returned no path where one must exist; store is inconsistent")
    return tuple(rows[0]["steps"])


def _reason(db: relate.Connection, src: int, dst: int, dst_room: str, kind: str) -> str:
    parts = [f"{r['lost']} is spent, but {r['needed_by']} still needs it"
             for r in _rows(db, Q_REASON, src=src, dst=dst)]
    for r in _rows(db, Q_REASON_CHANGED, src=src, dst=dst):
        if r["what"] == "flag":
            parts.append(f"flag '{r['name']}' is now set, but {r['needed_by']} needs it unset")
        else:
            parts.append(f"item '{r['name']}' is now carried, but {r['needed_by']} needs it absent")
    if parts:
        return "; ".join(parts)
    if kind == "go":
        return f"no way back from {dst_room}"
    return "after this move the goal can no longer be reached"


class Walkthroughs(list):
    """The walkthroughs (a list of move-label tuples), plus the level's state count and
    whether alternatives were skipped because the level has more than WALK_MAX_STATES states."""

    def __init__(self, walks, states: int, alternatives_skipped: bool = False):
        super().__init__(walks)
        self.states = states
        self.alternatives_skipped = alternatives_skipped


def walkthroughs(db: relate.Connection, k: int = 3) -> Walkthroughs:
    """Up to k different walkthroughs that never repeat a state, shortest first.

    Empty if the goal is unreachable; a start that is already the goal gives one walkthrough
    of zero moves. Above WALK_MAX_STATES states only the shortest walkthrough (Q_SHORTEST) is
    returned and `alternatives_skipped` is set."""
    if type(k) is not int or not 1 <= k <= 20:
        raise ValueError(f"k must be an integer from 1 to 20, got {k!r}")
    states = db.execute(Q_STATE_COUNT).single()["n"]
    if _rows(db, Q_START)[0]["goal"] is True:
        return Walkthroughs([()], states)  # the one walkthrough of zero moves; paths need a move
    if states > WALK_MAX_STATES:
        return Walkthroughs([tuple(r["steps"]) for r in _rows(db, Q_SHORTEST)], states, True)
    return Walkthroughs(
        [tuple(r["steps"]) for r in _rows(db, Q_WALKTHROUGHS.format(pool=WALK_POOL), k=k)], states)


def run_checks(db: relate.Connection) -> Report:
    """Run all checks on a built store (read-only queries only)."""
    lvl = db.execute(Q_LEVEL).single()
    name, complete, cap = lvl["name"], bool(lvl["complete"]), lvl["max_states"]
    states = db.execute(Q_STATE_COUNT).single()["n"]
    if not complete:
        # An unfinished graph proves nothing: no traps, no dead-content claims.
        return Report(name, "INCOMPLETE", states, (), (), (), (), None, cap)

    start = db.execute(Q_START).single()
    traps = tuple(r["id"] for r in _rows(db, Q_TRAPS))
    dead_rooms = tuple(r["name"] for r in _rows(db, Q_DEAD_ROOMS))
    dead_items = tuple(r["id"] for r in _rows(db, Q_DEAD_ITEMS))

    if start["winnable"] is not True:
        return Report(name, "UNBEATABLE", states, traps, (), dead_rooms, dead_items, None, cap)

    fatal = tuple(
        FatalMove(
            src=r["src"], dst=r["dst"], label=r["label"], ref=r["ref"],
            consumed=tuple(r["consumed"] or ()),
            path=_steps(db, Q_PATH_TO_STATE, "Q_PATH_TO_STATE", id=r["src"]) if r["src"] != start["id"] else (),
            reason=_reason(db, r["src"], r["dst"], r["dst_room"], r["kind"]),
        )
        for r in _rows(db, Q_FATAL_MOVES)
    )
    if traps:
        return Report(name, "SOFTLOCK", states, traps, fatal, dead_rooms, dead_items, None, cap)
    walkthrough = () if start["goal"] is True else _steps(db, Q_SHORTEST, "Q_SHORTEST")
    return Report(name, "OK", states, (), (), dead_rooms, dead_items, walkthrough, cap)


def analyze(
    level: Level,
    path: str | os.PathLike = ":memory:",
    max_states: int = DEFAULT_MAX_STATES,
) -> Report:
    graph = expand(level, max_states)
    db = build_store(level, graph, path, max_states)
    try:
        return run_checks(db)
    finally:
        db.close()
