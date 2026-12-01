"""Write the level graph and the state graph into a Relate store."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

import relate

from softlock import __version__
from softlock.expand import DEFAULT_MAX_STATES, StateGraph
from softlock.model import RESERVED_PREFIX, Level

BATCH = 2000
BATCH_BYTES = 8 * 1024 * 1024
_TEMPLATE = Path(__file__).parent / "_empty_json_store"

# Winnable marking: the goal states, then one backward step at a time until a step marks
# nothing. A single variable-length query (`(g {goal: true})<-[:MOVE*0..]-(s)`) enumerates
# paths and hit Relate's 256 MB expression limit on a 4,802-state level.
MARK_WINNABLE_SEED = "MATCH (s:State {goal: true}) SET s.winnable = true"

MARK_WINNABLE_STEP = """\
MATCH (s:State)-[:MOVE]->(w:State)
WHERE w.winnable = true AND s.winnable IS NULL
WITH DISTINCT s SET s.winnable = true
RETURN count(s) AS c"""

_INDEXES = (
    "CREATE INDEX state_id IF NOT EXISTS FOR (s:State) ON (s.id)",
    "CREATE INDEX room_name IF NOT EXISTS FOR (r:Room) ON (r.name)",
)

_DUMP_NODES = "MATCH (n) RETURN labels(n) AS l, properties(n) AS p"
_DUMP_EDGES = (
    "MATCH (a)-[r]->(b) RETURN labels(a) AS al, properties(a) AS ap, "
    "type(r) AS t, properties(r) AS rp, labels(b) AS bl, properties(b) AS bp"
)


def _batches(rows: list[dict]):
    """Chunks of at most BATCH rows and about BATCH_BYTES of UTF-8 JSON, so one write stays well
    under Relate's 64 MiB per-commit WAL limit even when state keys are long."""
    chunk: list[dict] = []
    size = 0
    for row in rows:
        n = len(json.dumps(row, ensure_ascii=False).encode("utf-8"))
        if chunk and (len(chunk) >= BATCH or size + n > BATCH_BYTES):
            yield chunk
            chunk, size = [], 0
        chunk.append(row)
        size += n
    if chunk:
        yield chunk


def _prepare_directory(path: Path) -> None:
    if path.exists():
        if not path.is_dir():
            raise ValueError(f"{path}: not a directory, refusing to replace it")
        if any(path.iterdir()) and not (path / "manifest.json").is_file():
            raise ValueError(
                f"{path}: directory is not empty and is not a Relate store; "
                "refusing to delete it"
            )
        shutil.rmtree(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(_TEMPLATE, path)


def _write_level(db: relate.Connection, level: Level, graph: StateGraph, max_states: int) -> None:
    run = db.execute
    run(
        "CREATE (:Level {name: $name, complete: $complete, max_states: $max, softlock_version: $ver, "
        "inventory: $inventory})",
        {"name": level.name, "complete": graph.complete, "max": max_states, "ver": __version__,
         "inventory": sorted(level.inventory)},
    )
    run("UNWIND $names AS n CREATE (:Room {name: n})", {"names": list(level.rooms)})
    run("UNWIND $names AS n CREATE (:ItemKind {name: n})", {"names": sorted(level.item_kinds)})
    run("UNWIND $names AS n CREATE (:Flag {name: n})", {"names": sorted(level.flags)})

    items, seen = [], {}
    for room, kinds in level.rooms.items():
        for kind in kinds:
            k = seen.get((room, kind), 0)
            seen[(room, kind)] = k + 1
            items.append({"id": f"{room}/{kind}#{k}", "name": kind, "room": room})
    run(
        "UNWIND $r AS e MATCH (k:ItemKind {name: e.name}), (room:Room {name: e.room}) "
        "CREATE (i:Item {id: e.id, name: e.name}), (i)-[:IS_A]->(k), (i)-[:LIES_IN]->(room)",
        {"r": items},
    )

    def needs(requires, consumes) -> list[str]:
        return sorted(set(requires.names()) | set(consumes))

    exits = [
        {"id": e.id, "src": e.src, "dst": e.dst, "requires": e.requires.source,
         "door": e.door, "passage": e.passage, "needs": needs(e.requires, e.consumes),
         "negated": sorted(e.requires.negated_names()),
         "consumes": sorted(set(e.consumes)), "sets": sorted(set(e.sets))}
        for e in level.exits
    ]
    run(
        "UNWIND $r AS e MATCH (a:Room {name: e.src}), (b:Room {name: e.dst}) "
        "CREATE (x:Exit {id: e.id, requires: e.requires, door: e.door, passage: e.passage}), "
        "(a)-[:HAS_EXIT]->(x), (x)-[:LEADS_TO]->(b)",
        {"r": exits},
    )
    actions = [
        {"id": a.id, "room": a.room, "requires": a.requires.source,
         "needs": needs(a.requires, a.consumes), "negated": sorted(a.requires.negated_names()),
         "consumes": sorted(set(a.consumes)), "sets": sorted(set(a.sets))}
        for a in level.actions
    ]
    run(
        "UNWIND $r AS e MATCH (room:Room {name: e.room}) "
        "CREATE (x:Action {id: e.id, requires: e.requires}), (x)-[:IN_ROOM]->(room)",
        {"r": actions},
    )
    # The goal is part of the level graph, so a reason query can name it as "the goal".
    run(
        "MATCH (room:Room {name: $room}) "
        "CREATE (g:Goal {room: $room, requires: $requires}), (g)-[:IN_ROOM]->(room) "
        "WITH g UNWIND $needs AS n MATCH (t {name: n}) WHERE t:ItemKind OR t:Flag "
        "CREATE (g)-[:NEEDS {negated: n IN $negated}]->(t)",
        {"room": level.goal.room, "requires": level.goal.requires.source,
         "needs": sorted(level.goal.requires.names()),
         "negated": sorted(level.goal.requires.negated_names())},
    )
    for label, rows in (("Exit", exits), ("Action", actions)):
        for rel, field, target in (
            ("NEEDS {negated: n IN e.negated}", "needs", "ItemKind"),
            ("NEEDS {negated: n IN e.negated}", "needs", "Flag"),
            ("CONSUMES", "consumes", "ItemKind"), ("SETS", "sets", "Flag"),
        ):
            run(
                f"UNWIND $r AS e MATCH (x:{label} {{id: e.id}}) "
                f"UNWIND e.{field} AS n MATCH (t:{target} {{name: n}}) "
                f"CREATE (x)-[:{rel}]->(t)",
                {"r": rows},
            )


# What ties a situation to the level: the items it holds, the flags set in it, the doors opened in it.
_STATE_LINKS = (
    "UNWIND $r AS e MATCH (s:State {id: e.id}) UNWIND e.holds AS h MATCH (k:ItemKind {name: h.name}) "
    "CREATE (s)-[:HOLDS {count: h.count}]->(k)",
    "UNWIND $r AS e MATCH (s:State {id: e.id}) UNWIND e.flags AS f MATCH (x:Flag {name: f}) CREATE (s)-[:HAS]->(x)",
    "UNWIND $r AS e MATCH (s:State {id: e.id}) UNWIND e.opened AS o MATCH (x:Exit {id: o}) CREATE (s)-[:OPENED]->(x)",
)


def _write_states(db: relate.Connection, level: Level, graph: StateGraph) -> None:
    doors: dict[str, list[str]] = {}
    for e in level.exits:
        if e.door is not None:
            doors.setdefault(f"{RESERVED_PREFIX}{e.door}", []).append(e.id)
    rows = []
    for i, s in enumerate(graph.states):
        inv = [name for name, qty in s.inv for _ in range(qty)]
        rows.append({
            "id": i, "key": s.key, "room": s.room, "inv": inv,
            "flags": sorted(s.flags), "start": i == graph.start,
            "goal": i in graph.goals, "holds": [{"name": name, "count": qty} for name, qty in s.inv],
            "opened": sorted({x for f in s.flags for x in doors.get(f, [])}),
        })
    for chunk in _batches(rows):
        db.execute(
            "UNWIND $r AS e MATCH (room:Room {name: e.room}) "
            "CREATE (s:State {id: e.id, key: e.key, room: e.room, inv: e.inv, "
            "flags: e.flags, start: e.start, goal: e.goal}), (s)-[:IN]->(room)",
            {"r": chunk},
        )
        for q in _STATE_LINKS:
            db.execute(q, {"r": chunk})
    moves = [
        {"a": m.src, "b": m.dst, "kind": m.kind, "label": m.label,
         "ref": m.ref, "consumed": list(m.consumed)}
        for m in graph.moves
    ]
    for chunk in _batches(moves):
        db.execute(
            "UNWIND $r AS e MATCH (a:State {id: e.a}), (b:State {id: e.b}) "
            "CREATE (a)-[:MOVE {kind: e.kind, label: e.label, ref: e.ref, "
            "consumed: e.consumed}]->(b)",
            {"r": chunk},
        )


def _mark_winnable(db: relate.Connection, states: int) -> None:
    """Run the seed, then repeat the step until it marks no new state.

    Every round but the last marks at least one state, so states + 1 rounds always suffice;
    the limit only guards against an engine that keeps reporting changes."""
    db.execute(MARK_WINNABLE_SEED)
    rounds = states + 1
    for _ in range(rounds):
        if db.execute(MARK_WINNABLE_STEP).single()["c"] == 0:
            return
    raise RuntimeError(f"MARK_WINNABLE_STEP did not finish after {rounds} rounds ({states} states)")


def build_store(
    level: Level,
    graph: StateGraph,
    path: str | os.PathLike = ":memory:",
    max_states: int | None = None,
) -> relate.Connection:
    """Create a fresh store, write both graphs, mark winnable states, return it.

    An existing directory at ``path`` is replaced, but only if it is empty or
    already a Relate store (it has ``manifest.json``).
    """
    if max_states is None:
        max_states = DEFAULT_MAX_STATES if graph.complete else len(graph.states)
    created: Path | None = None
    if str(path) == ":memory:":
        db = relate.connect(":memory:")
    else:
        created = Path(path)
        _prepare_directory(created)
        try:
            db = relate.connect(str(created))
        except BaseException:
            shutil.rmtree(created, ignore_errors=True)
            raise
    try:
        for q in _INDEXES:
            db.execute(q)
        _write_level(db, level, graph, max_states)
        _write_states(db, level, graph)
        if graph.complete:
            _mark_winnable(db, len(graph.states))
        db.flush()
    except BaseException:
        try:
            db.close()
        except Exception:
            pass  # do not mask the original error
        if created is not None:
            shutil.rmtree(created, ignore_errors=True)
        raise
    return db


def open_store(path: str | os.PathLike) -> relate.Connection:
    return relate.connect(str(path), read_only=True)


def fingerprint(db: relate.Connection) -> str:
    """sha256 of a canonical dump: all nodes and edges with properties, no internal ids."""
    def dump(row: dict) -> str:
        return json.dumps(row, sort_keys=True, ensure_ascii=False, default=str)

    nodes = sorted(dump(r) for r in db.execute(_DUMP_NODES).fetchall())
    edges = sorted(dump(r) for r in db.execute(_DUMP_EDGES).fetchall())
    blob = json.dumps([nodes, edges], ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()
