"""Export for the browser page: the generated query file and one graph dump per level.

The page loads these files into Relate's WebAssembly build and runs the same Cypher the
command line runs. Nothing here draws or concludes anything; it only dumps the graph.
"""

from __future__ import annotations

import functools
import json
from pathlib import Path

from softlock.checks import (
    Q_DEAD_ITEMS, Q_DEAD_ROOMS, Q_FATAL_MOVES, Q_FATAL_PATHS, Q_LEVEL, Q_PATH_TO_STATE, Q_REASON,
    Q_REASON_CHANGED, Q_SHORTEST, Q_START, Q_STATE_COUNT, Q_TRAPS, Q_WAY_BACK, analyze,
)
from softlock.expand import DEFAULT_MAX_STATES, expand
from softlock.gen import generate
from softlock.model import MAP_SUFFIX, Level, LevelError, load_level
from softlock.picture import Q_PIC_EXITS, Q_PIC_GOAL, Q_PIC_INVENTORY, Q_PIC_ROOMS, room_layout
from softlock.store import MARK_WINNABLE_SEED, MARK_WINNABLE_STEP, build_store

WEB_MAX_STATES = 2000
FORMAT = 1
EXPECT_FILE = "expected.yaml"

# The "Random level" button: 15 SOFTLOCK and 15 OK levels of the benchmark generator.
GENERATED_COUNT = 30
GENERATED_FIRST_SEED = 1
GENERATED_MAX_SEEDS = 2000  # give up (an error, never a loop) if the walk needs more seeds
GENERATED_MIN_STATES, GENERATED_MAX_STATES = 12, 400

Q_WEB_STATE = """\
MATCH (s:State {id: $id})
RETURN s.id AS id, s.room AS room, s.inv AS inv, s.flags AS flags, s.goal AS goal, s.winnable AS winnable"""

# The moves out of one state. `fatal` is the condition of Q_FATAL_MOVES (a winnable state, a
# destination that is not); it is false for every move until the states are marked.
Q_WEB_MOVES = """\
MATCH (a:State {id: $id})-[m:MOVE]->(b:State)
RETURN b.id AS dst, m.kind AS kind, m.label AS label, m.ref AS ref,
       CASE WHEN a.winnable = true AND b.winnable IS NULL THEN true ELSE false END AS fatal
ORDER BY label, dst"""

# Rooms in which every reachable state is a trap.
Q_WEB_TRAP_ROOMS = """\
MATCH (s:State)-[:IN]->(r:Room)
WITH r.name AS name, count(s) AS n, sum(CASE WHEN s.winnable IS NULL THEN 1 ELSE 0 END) AS t
WHERE t = n RETURN name ORDER BY name"""

# Items lying in rooms at the start, by id; the page hides those the player has taken.
Q_WEB_ITEMS = """MATCH (i:Item)-[:LIES_IN]->(r:Room)
RETURN i.id AS id, i.name AS name, r.name AS room ORDER BY room, id"""

# Q_PIC_EXITS plus the passage both directions of a `both: true` exit share, so the page can
# draw them as one corridor, the door an exit that spends items opens (flag `open:<door>`) and
# what it spends, so a door is drawn for an exit that takes an item without requiring it.
Q_WEB_EXITS = """MATCH (a:Room)-[:HAS_EXIT]->(x:Exit)-[:LEADS_TO]->(b:Room)
OPTIONAL MATCH (x)-[:CONSUMES]->(k:ItemKind)
RETURN x.id AS id, a.name AS src, b.name AS dst, x.requires AS requires, x.passage AS passage,
       x.door AS door, collect(k.name) AS consumes
ORDER BY id"""

# The actions of the level, each with the room it is in, so the page can draw them as objects
# (a lever, a pedestal). `sets` and `consumes` only choose the drawing.
Q_WEB_ACTIONS = """MATCH (x:Action)-[:IN_ROOM]->(r:Room)
OPTIONAL MATCH (x)-[:SETS]->(f:Flag)
OPTIONAL MATCH (x)-[:CONSUMES]->(k:ItemKind)
RETURN x.id AS id, r.name AS room, x.requires AS requires,
       collect(DISTINCT f.name) AS sets, collect(DISTINCT k.name) AS consumes
ORDER BY id"""

# Every state, so the page can draw the whole state graph. `winnable` is null for every state
# until the states are marked, and for the trap states after that.
Q_WEB_GRAPH_STATES = """MATCH (s:State)
RETURN s.id AS id, s.room AS room, s.inv AS inv, s.flags AS flags,
       s.start AS start, s.goal AS goal, s.winnable AS winnable
ORDER BY id"""

# Every move of the state graph; `fatal` is the same column as in Q_WEB_MOVES.
Q_WEB_GRAPH_MOVES = """MATCH (a:State)-[m:MOVE]->(b:State)
RETURN a.id AS src, b.id AS dst, m.kind AS kind, m.label AS label, m.ref AS ref,
       CASE WHEN a.winnable = true AND b.winnable IS NULL THEN true ELSE false END AS fatal
ORDER BY src, dst, label"""

QUERIES: dict[str, str] = {
    "MARK_WINNABLE_SEED": MARK_WINNABLE_SEED,
    "MARK_WINNABLE_STEP": MARK_WINNABLE_STEP,
    "Q_LEVEL": Q_LEVEL,
    "Q_STATE_COUNT": Q_STATE_COUNT,
    "Q_START": Q_START,
    "Q_TRAPS": Q_TRAPS,
    "Q_FATAL_MOVES": Q_FATAL_MOVES,
    "Q_FATAL_PATHS": Q_FATAL_PATHS,
    "Q_REASON": Q_REASON,
    "Q_REASON_CHANGED": Q_REASON_CHANGED,
    "Q_WAY_BACK": Q_WAY_BACK,
    "Q_DEAD_ROOMS": Q_DEAD_ROOMS,
    "Q_DEAD_ITEMS": Q_DEAD_ITEMS,
    "Q_SHORTEST": Q_SHORTEST,
    "Q_PATH_TO_STATE": Q_PATH_TO_STATE,
    "Q_PIC_ROOMS": Q_PIC_ROOMS,
    "Q_PIC_GOAL": Q_PIC_GOAL,
    "Q_PIC_INVENTORY": Q_PIC_INVENTORY,
    "Q_WEB_STATE": Q_WEB_STATE,
    "Q_WEB_MOVES": Q_WEB_MOVES,
    "Q_WEB_TRAP_ROOMS": Q_WEB_TRAP_ROOMS,
    "Q_WEB_ITEMS": Q_WEB_ITEMS,
    "Q_WEB_EXITS": Q_WEB_EXITS,
    "Q_WEB_ACTIONS": Q_WEB_ACTIONS,
    "Q_WEB_GRAPH_STATES": Q_WEB_GRAPH_STATES,
    "Q_WEB_GRAPH_MOVES": Q_WEB_GRAPH_MOVES,
}

_DUMP_NODES = "MATCH (n) RETURN id(n) AS i, labels(n) AS l, properties(n) AS p"
_DUMP_RELS = "MATCH (a)-[r]->(b) RETURN type(r) AS t, id(a) AS a, id(b) AS b, properties(r) AS p"


def _json(obj: object) -> str:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False, sort_keys=True)


def export_graph(level: Level, set_name: str) -> dict:
    """The whole graph of a level as plain data (format 1).

    Raises LevelError if the graph is incomplete or has more than WEB_MAX_STATES states."""
    graph = expand(level, DEFAULT_MAX_STATES)
    if not graph.complete:
        raise LevelError(f"{level.name}: the state graph is incomplete (state limit {DEFAULT_MAX_STATES} "
                         "reached); the page needs a complete graph")
    n = len(graph.states)
    if n > WEB_MAX_STATES:
        raise LevelError(f"{level.name}: {n} states is more than the {WEB_MAX_STATES} the page supports")
    db = build_store(level, graph, ":memory:", DEFAULT_MAX_STATES)
    try:
        nodes = [{"i": r["i"], "l": r["l"], "p": {k: v for k, v in r["p"].items() if k != "winnable"}}
                 for r in db.execute(_DUMP_NODES).fetchall()]
        rels = [{"t": r["t"], "a": r["a"], "b": r["b"], "p": r["p"]} for r in db.execute(_DUMP_RELS).fetchall()]
        rooms = [r["name"] for r in db.execute(Q_PIC_ROOMS).fetchall()]
        exits = [(r["src"], r["dst"]) for r in db.execute(Q_PIC_EXITS).fetchall()]
        start = db.execute(Q_START).single()["id"]
        start_room = db.execute(Q_WEB_STATE, {"id": start}).single()["room"]
    finally:
        db.close()
    nodes.sort(key=lambda x: x["i"])
    rels.sort(key=lambda x: (x["a"], x["b"], x["t"], _json(x["p"])))
    layout = room_layout(rooms, exits, start_room)
    return {
        "format": FORMAT, "level": level.name, "set": set_name, "states": n,
        "nodes": nodes, "rels": rels, "layout": {k: list(v) for k, v in layout.items()},
    }


def pick_generated() -> list[Level]:
    """The levels behind the "Random level" button, in seed order.

    Walks seeds upward from GENERATED_FIRST_SEED and keeps the first GENERATED_COUNT // 2 levels
    whose verdict is SOFTLOCK and the first GENERATED_COUNT // 2 whose verdict is OK, skipping
    every other verdict and levels outside GENERATED_MIN_STATES..GENERATED_MAX_STATES states.
    The verdict only chooses here; it is never written to the site.

    The selection is expensive (about 130 full analyses), so it is memoized per set of constants."""
    return list(_pick_cached(GENERATED_COUNT, GENERATED_FIRST_SEED, GENERATED_MAX_SEEDS,
                             GENERATED_MIN_STATES, GENERATED_MAX_STATES))


def _pick(count: int, first_seed: int, max_seeds: int, min_states: int, max_states: int) -> tuple[Level, ...]:
    each = count // 2
    found: dict[str, list[Level]] = {"SOFTLOCK": [], "OK": []}
    for seed in range(first_seed, first_seed + max_seeds):
        level = generate(seed)
        r = analyze(level)
        if r.verdict not in found or len(found[r.verdict]) >= each:
            continue
        if not min_states <= r.states <= max_states:
            continue
        found[r.verdict].append(level)
        if all(len(v) >= each for v in found.values()):
            return tuple(sorted((lv for v in found.values() for lv in v), key=lambda lv: lv.name))
    raise LevelError(f"found only {len(found['SOFTLOCK'])} SOFTLOCK and {len(found['OK'])} OK generated "
                     f"levels within {max_seeds} seeds from seed {first_seed}; need {each} of each")


_pick_cached = functools.lru_cache(maxsize=None)(_pick)


def render_queries_js() -> str:
    lines = [f"  {json.dumps(name)}: {json.dumps(q)}" for name, q in QUERIES.items()]
    return ('// Generated by "softlock web" from the Python query constants. Do not edit.\n'
            "export const QUERIES = Object.freeze({\n" + ",\n".join(lines) + "\n});\n")


def _level_files(folder: Path) -> list[Path]:
    if not folder.is_dir():
        raise LevelError(f"{folder}: no such folder")
    found = sorted(p for p in folder.iterdir() if p.suffix.lower() in (".yaml", MAP_SUFFIX) and p.is_file() and p.name != EXPECT_FILE)
    if not found:
        raise LevelError(f"{folder}: no level files (*.yaml, *.tmj) found")
    return found


def _load_set(folder: Path) -> dict[str, Level]:
    out: dict[str, Level] = {}
    for p in _level_files(folder):
        level = load_level(p)
        name = level.name
        if name in ("", ".", "..") or Path(name).name != name or "/" in name or "\\" in name:
            raise LevelError(f"{p}: level name {name!r} cannot be used as a file name")
        if name in out:
            raise LevelError(f"{p}: level name {name!r} is used twice in {folder}")
        out[name] = level
    return out


def _file_bytes(obj: object) -> bytes:
    return (_json(obj) + "\n").encode("utf-8")


def _texts(fixed: Level, broken: Level | None) -> dict:
    """What the page says about a level; `title` and `source` come from the fixed file if it has them."""
    def first(key: str) -> str | None:
        return getattr(fixed, key) or (getattr(broken, key) if broken else None)

    return {"title": first("title"), "source": first("source"),
            "about": {"fixed": fixed.about, "broken": broken.about if broken else None}}


def render_site(levels: Path, broken: Path) -> dict[str, bytes]:
    """Relative path (with `/`) -> file content, for everything `softlock web` writes."""
    fixed = _load_set(levels)
    bad = _load_set(broken)
    unpaired = sorted(set(bad) - set(fixed))
    if unpaired:
        raise LevelError(f"{broken}: no fixed version in {levels} for {', '.join(unpaired)}")
    files: dict[str, bytes] = {"queries.js": render_queries_js().encode("utf-8")}
    entries: list[tuple[int, dict]] = []
    for name, level in fixed.items():
        g = export_graph(level, "levels")
        files[f"data/levels/{name}.json"] = _file_bytes(g)
        entry = {"name": name, "fixed": f"data/levels/{name}.json", "broken": None,
                 "states": {"fixed": g["states"]}, **_texts(level, bad.get(name))}
        if name in bad:
            b = export_graph(bad[name], "levels-broken")
            files[f"data/levels-broken/{name}.json"] = _file_bytes(b)
            entry["broken"] = f"data/levels-broken/{name}.json"
            entry["states"]["broken"] = b["states"]
        entries.append((g["states"], entry))
    entries.sort(key=lambda e: (e[0], e[1]["name"]))
    generated = []
    for level in pick_generated():
        g = export_graph(level, "generated")
        files[f"data/generated/{level.name}.json"] = _file_bytes(g)
        generated.append({"name": level.name, "file": f"data/generated/{level.name}.json", "states": g["states"]})
    files["data/index.json"] = _file_bytes({"format": FORMAT, "levels": [e for _, e in entries],
                                            "generated": generated})
    return files


# `softlock web` (write mode) deletes orphan level files in these folders of `<out>/data/` only.
PRUNED = ("levels", "levels-broken", "generated")


def write_site(levels: Path, broken: Path, out: Path) -> list[Path]:
    return write_files(render_site(levels, broken), out)


def write_files(files: dict[str, bytes], out: Path) -> list[Path]:
    written = []
    for rel, data in files.items():
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        written.append(target)
    return written


def stale_files(files: dict[str, bytes], out: Path) -> list[Path]:
    """Files that are missing from `out` or differ from `files` (the output of render_site)."""
    stale = []
    for rel, data in files.items():
        target = out / rel
        if not target.is_file() or target.read_bytes() != data:
            stale.append(target)
    return stale


def orphan_files(files: dict[str, bytes], out: Path) -> list[Path]:
    """Files under `<out>/data/` that `softlock web` would not write (for example a renamed level)."""
    data = out / "data"
    if not data.is_dir():
        return []
    expected = {(out / rel).resolve() for rel in files}
    return sorted(p for p in data.rglob("*") if p.is_file() and p.resolve() not in expected)


def remove_orphans(files: dict[str, bytes], out: Path) -> tuple[list[Path], list[Path]]:
    """Deletes the orphan `.json` files in `<out>/data/levels`, `levels-broken` and `generated`.

    Returns (removed, kept): every other orphan is left alone and returned as kept."""
    folders = {(out / "data" / name).resolve() for name in PRUNED}
    removed, kept = [], []
    for p in orphan_files(files, out):
        if p.suffix == ".json" and p.parent.resolve() in folders:
            p.unlink()
            removed.append(p)
        else:
            kept.append(p)
    return removed, kept
