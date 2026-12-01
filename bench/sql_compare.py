"""The same questions about a level, asked in Cypher (Relate) and in SQL (SQLite).

    python bench/sql_compare.py [levels...]        (default: the four levels of the table in docs/why-a-graph.md)

Both databases live in memory and are filled from the same expanded state graph. Every question is
asked in both, the answers are compared, and one table is printed: the size of each text (lines as
written, characters with runs of whitespace counted as one) and the median time to ask the question
on all the levels. Not part of the package: SoftLock itself does not use SQL.
"""

from __future__ import annotations

import argparse
import sqlite3
import statistics
import sys
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import relate

from softlock.checks import (
    Q_DEAD_ITEMS, Q_DEAD_ROOMS, Q_FATAL_PATHS, Q_PATH_TO_STATE, Q_REASON, Q_SHORTEST,
)
from softlock.expand import StateGraph, expand
from softlock.model import Level, load_level
from softlock.store import MARK_WINNABLE_SEED, MARK_WINNABLE_STEP, build_store

ROOT = Path(__file__).resolve().parent.parent
REPEATS = 5

SCHEMA = """
CREATE TABLE rooms(name TEXT PRIMARY KEY);
CREATE TABLE items(id TEXT PRIMARY KEY);
CREATE TABLE exits(id TEXT PRIMARY KEY, door TEXT);
CREATE TABLE needs(owner TEXT, type TEXT, name TEXT, plain INTEGER);  -- type: exit, action or goal; plain: 0 if named under `not` and not consumed
CREATE TABLE sets(owner TEXT, flag TEXT);
CREATE TABLE states(id INTEGER PRIMARY KEY, room TEXT, start INT, goal INT);
CREATE TABLE state_items(state INT, item TEXT);
CREATE TABLE state_flags(state INT, flag TEXT);
CREATE TABLE moves(id INTEGER PRIMARY KEY, src INT, dst INT, kind TEXT, label TEXT, ref TEXT);
CREATE TABLE move_consumed(move INT, item TEXT);
CREATE INDEX m_src ON moves(src);
CREATE INDEX m_dst ON moves(dst);
CREATE INDEX m_ref ON moves(ref);
CREATE INDEX si ON state_items(state);
CREATE INDEX sf ON state_flags(state);
"""

# The SQL counterpart of the `winnable` marks.
SQL_WIN_VIEW = """\
CREATE VIEW win AS WITH RECURSIVE w(id) AS (
  SELECT id FROM states WHERE goal UNION SELECT m.src FROM w JOIN moves m ON m.dst = w.id)
SELECT id FROM w"""

SQL_FATAL_MOVES = """\
WITH RECURSIVE win(id) AS (
  SELECT id FROM states WHERE goal
  UNION SELECT m.src FROM win JOIN moves m ON m.dst = win.id)
SELECT src, dst, label FROM moves
WHERE src IN win AND dst NOT IN win ORDER BY src, label"""

# Distances first (`UNION` drops repeats, so this stays polynomial), then one parent per step back.
# It goes around loops up to the number of states, which is why it is slow. Five lines are enough
# if listing simple walks is fine (exponential in the worst case) or if the moves are known to be
# inserted in breadth-first order.
SQL_PATH_TO_STATE = """\
WITH RECURSIVE
 reach(id, d) AS (
  SELECT id, 0 FROM states WHERE start
  UNION SELECT m.dst, d + 1 FROM reach JOIN moves m ON m.src = reach.id WHERE d < (SELECT count(*) FROM states)),
 dist AS MATERIALIZED (SELECT id, min(d) AS d FROM reach GROUP BY id),
 back(id, d, label) AS (
  SELECT id, d, NULL FROM dist WHERE id = :id
  UNION ALL SELECT p.src, back.d - 1, p.label FROM back JOIN moves p ON p.id = (
    SELECT m.id FROM moves m JOIN dist ON dist.id = m.src WHERE m.dst = back.id AND dist.d = back.d - 1 LIMIT 1))
SELECT label FROM back WHERE label IS NOT NULL ORDER BY d"""

SQL_SHORTEST = SQL_PATH_TO_STATE.replace(
    "SELECT id, d, NULL FROM dist WHERE id = :id",
    "SELECT * FROM (SELECT id, d, NULL FROM dist WHERE id IN (SELECT id FROM states WHERE goal) ORDER BY d LIMIT 1)")

# The same answer much faster, but it takes the order in which SQLite happens to extend a recursive
# query for a breadth-first order; the SQLite manual says not to depend on that.
SQL_PATH_QUEUE_ORDER = """\
WITH RECURSIVE
 reach(id) AS (SELECT id FROM states WHERE start
  UNION SELECT m.dst FROM reach JOIN moves m ON m.src = reach.id),
 found AS MATERIALIZED (SELECT id, row_number() OVER () AS n FROM reach),
 back(id, label, k) AS (SELECT :id, NULL, 0
  UNION ALL SELECT p.src, p.label, k + 1 FROM back JOIN moves p ON p.id = (
    SELECT m.id FROM moves m JOIN found ON found.id = m.src WHERE m.dst = back.id ORDER BY found.n LIMIT 1)
  WHERE back.id NOT IN (SELECT id FROM states WHERE start))
SELECT label FROM back WHERE label IS NOT NULL ORDER BY k DESC"""

CYPHER_WAYS_IN = """\
MATCH p = (:State {start: true})-[:MOVE*1..6]->(t:State)
WHERE t.winnable IS NULL AND all(n IN nodes(p)[..-1] WHERE n.winnable)
RETURN [m IN relationships(p) | m.label] AS way ORDER BY size(way), way"""

SQL_WAYS_IN = """\
WITH RECURSIVE walk(id, d, used, way) AS (
  SELECT id, 0, ',', '' FROM states WHERE start
  UNION ALL SELECT m.dst, d + 1, used || m.id || ',', way || ' / ' || m.label
  FROM walk JOIN moves m ON m.src = walk.id
  WHERE d < 6 AND walk.id IN win AND instr(used, ',' || m.id || ',') = 0)
SELECT way FROM walk WHERE d > 0 AND id NOT IN win ORDER BY d, way"""

# A five-line text with allShortestPaths gives the same rows, but it keeps every equally short win
# and hit Relate's 256 MB limit for one value on the 200 states of levels-extra/two-stacks.yaml.
CYPHER_WRONG_TURNS = """\
MATCH w = ANY SHORTEST (:State {start: true})-[:MOVE]->*(:State {goal: true})
WITH min(length(w)) AS best
MATCH (a:State {winnable: true})-[m:MOVE]->(b:State) WHERE b.winnable IS NULL
MATCH p = ANY SHORTEST (:State {start: true})-[:MOVE]->*(a)
MATCH q = ANY SHORTEST (a)-[:MOVE]->*(:State {goal: true})
WITH best, a, m, length(p) AS before, min(length(q)) AS after WHERE before + after = best
RETURN a.id AS src, m.label AS label ORDER BY src, label"""

SQL_WRONG_TURNS = """\
WITH RECURSIVE
 f(id, d) AS (SELECT id, 0 FROM states WHERE start
  UNION SELECT m.dst, d + 1 FROM f JOIN moves m ON m.src = f.id WHERE d < (SELECT count(*) FROM states)),
 g(id, d) AS (SELECT id, 0 FROM states WHERE goal
  UNION SELECT m.src, d + 1 FROM g JOIN moves m ON m.dst = g.id WHERE d < (SELECT count(*) FROM states)),
 via AS MATERIALIZED (SELECT a.id, a.d + b.d AS d FROM (SELECT id, min(d) AS d FROM f GROUP BY id) a
                      JOIN (SELECT id, min(d) AS d FROM g GROUP BY id) b ON a.id = b.id)
SELECT m.src, m.label FROM moves m JOIN via ON via.id = m.src
WHERE via.d = (SELECT min(d) FROM via) AND m.dst NOT IN win ORDER BY m.src, m.label"""

SQL_REASON = """\
SELECT DISTINCT c.item AS lost, n.owner AS needed_by
FROM moves m JOIN move_consumed c ON c.move = m.id JOIN needs n ON n.name = c.item
LEFT JOIN exits x ON x.id = n.owner LEFT JOIN exits via ON via.id = m.ref
WHERE m.src = :src AND m.dst = :dst AND n.plain AND CASE n.type
 WHEN 'goal' THEN c.item NOT IN (SELECT item FROM state_items WHERE state = m.dst)
 ELSE n.owner <> m.ref
  AND NOT EXISTS (SELECT 1 FROM state_flags WHERE state = m.src AND flag = 'open:' || x.door)
  AND coalesce(x.door <> via.door, 1)
  AND (n.type = 'exit' OR n.owner NOT IN (SELECT owner FROM sets)
       OR EXISTS (SELECT flag FROM sets WHERE owner = n.owner
                  EXCEPT SELECT flag FROM state_flags WHERE state = m.src))
  AND EXISTS (SELECT 1 FROM moves w WHERE w.ref = n.owner AND w.src IN win AND w.dst IN win) END
ORDER BY needed_by"""

SQL_DEAD_ROOMS = "SELECT name FROM rooms WHERE name NOT IN (SELECT room FROM states) ORDER BY name"
SQL_DEAD_ITEMS = "SELECT id FROM items WHERE id NOT IN (SELECT ref FROM moves WHERE kind = 'take') ORDER BY id"


@dataclass(frozen=True)
class Case:
    """One level in both databases. `fatal` comes from neither: it is a reverse search in Python."""
    level: Level
    graph: StateGraph
    relate: relate.Connection
    sqlite: sqlite3.Connection
    fatal: list[tuple[int, int, str]]

    def ask_relate(self, q: str, **params) -> list[tuple]:
        return [tuple(tuple(v) if isinstance(v, list) else v for v in dict(r).values())
                for r in self.relate.execute(q, params).fetchall()]

    def ask_sqlite(self, q: str, **params) -> list[tuple]:
        return self.sqlite.execute(q, params).fetchall()

    def close(self) -> None:
        self.relate.close()
        self.sqlite.close()


def python_fatal_moves(graph: StateGraph) -> list[tuple[int, int, str]]:
    """The third answer to the first question: a reverse search from the goals in plain Python."""
    back: dict[int, list[int]] = {}
    for m in graph.moves:
        back.setdefault(m.dst, []).append(m.src)
    win, todo = set(graph.goals), deque(graph.goals)
    while todo:
        for src in back.get(todo.popleft(), ()):
            if src not in win:
                win.add(src)
                todo.append(src)
    fatal = [(m.src, m.dst, m.label) for m in graph.moves if m.src in win and m.dst not in win]
    return sorted(fatal, key=lambda row: (row[0], row[2]))  # the order of Q_FATAL_PATHS


def build_sqlite(level: Level, graph: StateGraph) -> sqlite3.Connection:
    """The parts of the level graph and the state graph that the SQL texts use."""
    db = sqlite3.connect(":memory:")
    db.executescript(SCHEMA)

    def insert(table: str, rows: list[tuple]) -> None:
        if rows:
            db.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * len(rows[0]))})", rows)

    insert("rooms", [(room,) for room in level.rooms])
    insert("items", [(f"{room}/{kind}#{i}",) for room, kinds in level.rooms.items()
                     for kind in sorted(set(kinds)) for i in range(kinds.count(kind))])
    insert("exits", [(e.id, e.door) for e in level.exits])
    for kind, owners in (("exit", level.exits), ("action", level.actions)):
        insert("needs", [(x.id, kind, n, n not in x.requires.negated_names() or n in x.consumes)
                         for x in owners for n in sorted(x.requires.names() | set(x.consumes))])
        insert("sets", [(x.id, n) for x in owners for n in sorted(set(x.sets))])
    insert("needs", [("the goal", "goal", n, n not in level.goal.requires.negated_names()) for n in sorted(level.goal.requires.names())])
    insert("states", [(i, s.room, i == graph.start, i in graph.goals) for i, s in enumerate(graph.states)])
    insert("state_items", [(i, n) for i, s in enumerate(graph.states) for n, _ in s.inv])
    insert("state_flags", [(i, f) for i, s in enumerate(graph.states) for f in sorted(s.flags)])
    insert("moves", [(i, m.src, m.dst, m.kind, m.label, m.ref) for i, m in enumerate(graph.moves)])
    insert("move_consumed", [(i, n) for i, m in enumerate(graph.moves) for n in m.consumed])
    db.execute(SQL_WIN_VIEW)
    db.commit()
    return db


def load_case(level: Level) -> Case:
    graph = expand(level)
    if not graph.complete:
        raise ValueError(f"{level.name}: the state graph is incomplete; there is nothing to compare")
    return Case(level, graph, build_store(level, graph), build_sqlite(level, graph), python_fatal_moves(graph))


Ask = Callable[..., list[tuple]]


def _steps(rows: list[tuple]) -> tuple[str, ...]:
    """A path: one row with a list in Cypher, one row per step in SQL."""
    if rows and isinstance(rows[0][0], tuple):
        return rows[0][0]
    return tuple(r[0] for r in rows)


def _rows(ask: Ask, texts: tuple[str, ...], case: Case) -> list:
    return [row for q in texts for row in ask(q)]


def _ways_to_fatal_moves(ask: Ask, texts: tuple[str, ...], case: Case) -> list:
    sources = [src for src, _, _ in case.fatal if src != case.graph.start]
    return [(src, _steps(ask(texts[0], id=src))) for src in sources]


def _walkthrough(ask: Ask, texts: tuple[str, ...], case: Case) -> list:
    if case.graph.start in case.graph.goals:
        return []  # zero moves; Q_SHORTEST is not asked for it
    steps = _steps(ask(texts[0]))
    return [(None, steps)] if steps else []


def _ways_in(ask: Ask, texts: tuple[str, ...], case: Case) -> list:
    return sorted(w if isinstance(w, tuple) else tuple(w.split(" / ")[1:]) for w, in ask(texts[0]))


def _reasons(ask: Ask, texts: tuple[str, ...], case: Case) -> list:
    return [(src, dst, row) for src, dst, _ in case.fatal for row in sorted(ask(texts[0], src=src, dst=dst))]


def _walk_ends_at(graph: StateGraph, steps: tuple[str, ...]) -> int | None:
    """The state a list of move labels leads to from the start, None if a move does not exist."""
    by = {(m.src, m.label): m.dst for m in graph.moves}
    at: int | None = graph.start
    for label in steps:
        at = by.get((at, label))
        if at is None:
            return None
    return at


def _same_paths(case: Case, a: list, b: list) -> bool:
    """Equally short paths differ between engines, so a path is compared by its length and both
    must be real walks from the start to the wanted state (`None`: to some goal state)."""
    def arrives(target: int | None, steps: tuple[str, ...]) -> bool:
        end = _walk_ends_at(case.graph, steps)
        return end == target if target is not None else end in case.graph.goals

    return ([(t, len(s)) for t, s in a] == [(t, len(s)) for t, s in b]
            and all(arrives(t, s) for t, s in a + b))


def _same_rows(case: Case, a: list, b: list) -> bool:
    return a == b


@dataclass(frozen=True)
class Question:
    title: str
    cypher: tuple[str, ...]
    sql: tuple[str, ...]
    answer: Callable[[Ask, tuple[str, ...], Case], list]
    same: Callable[[Case, list, list], bool] = _same_rows

    def cypher_answer(self, case: Case) -> list:
        return self.answer(case.ask_relate, self.cypher, case)

    def sql_answer(self, case: Case) -> list:
        return self.answer(case.ask_sqlite, self.sql, case)

    def agrees(self, case: Case) -> bool:
        return self.same(case, self.cypher_answer(case), self.sql_answer(case))


WAYS = Question("shortest way to each fatal move", (Q_PATH_TO_STATE,), (SQL_PATH_TO_STATE,),
                _ways_to_fatal_moves, _same_paths)
WAYS_QUEUE_ORDER = replace(WAYS, sql=(SQL_PATH_QUEUE_ORDER,))

QUESTIONS = (
    Question("fatal moves", (Q_FATAL_PATHS,), (SQL_FATAL_MOVES,), _rows),
    WAYS,
    Question("shortest walkthrough", (Q_SHORTEST,), (SQL_SHORTEST,), _walkthrough, _same_paths),
    Question("every way into a trap, at most 6 moves", (CYPHER_WAYS_IN,), (SQL_WAYS_IN,), _ways_in),
    Question("wrong turns off a shortest win", (CYPHER_WRONG_TURNS,), (SQL_WRONG_TURNS,), _rows),
    Question("why: spent item still needed", (Q_REASON,), (SQL_REASON,), _reasons),
    Question("rooms and items never reached", (Q_DEAD_ROOMS, Q_DEAD_ITEMS), (SQL_DEAD_ROOMS, SQL_DEAD_ITEMS), _rows),
)


def size(texts: tuple[str, ...]) -> tuple[int, int]:
    """Lines as written, and characters with every run of whitespace counted as one."""
    return (sum(len([x for x in q.splitlines() if x.strip()]) for q in texts),
            sum(len(" ".join(q.split())) for q in texts))


def _median_ms(run: Callable[[], object]) -> float:
    times = []
    for _ in range(REPEATS):
        t = time.perf_counter()
        run()
        times.append((time.perf_counter() - t) * 1000)
    return statistics.median(times)


def render(cases: list[Case]) -> str:
    def yes(same: bool) -> str:
        return "yes" if same else "NO"

    lines = ["| Question | Cypher lines, chars | SQL lines, chars | answers | same | Cypher ms | SQL ms |",
             "|---|---|---|---|---|---|---|"]
    for q in QUESTIONS:
        answers = sum(len(q.cypher_answer(c)) for c in cases)
        cypher = _median_ms(lambda: [q.cypher_answer(c) for c in cases])
        sql = _median_ms(lambda: [q.sql_answer(c) for c in cases])
        (cl, cc), (sl, sc) = size(q.cypher), size(q.sql)
        lines.append(f"| {q.title} | {cl}, {cc} | {sl}, {sc} | {answers} | {yes(all(map(q.agrees, cases)))} "
                     f"| {cypher:.1f} | {sql:.1f} |")

    (ml, mc), (vl, vc) = size((MARK_WINNABLE_SEED, MARK_WINNABLE_STEP)), size((SQL_WIN_VIEW,))
    ql, qc = size(WAYS_QUEUE_ORDER.sql)
    queue = _median_ms(lambda: [WAYS_QUEUE_ORDER.sql_answer(c) for c in cases])
    python = _median_ms(lambda: [python_fatal_moves(c.graph) for c in cases])
    relate_load = _median_ms(lambda: [build_store(c.level, c.graph).close() for c in cases])
    sqlite_load = _median_ms(lambda: [build_sqlite(c.level, c.graph).close() for c in cases])
    return "\n".join([
        *lines,
        "",
        f"Levels: {', '.join(f'{c.level.name} ({len(c.graph.states)} states)' for c in cases)}.",
        f"Times: median of {REPEATS} runs over all these levels, databases already loaded.",
        f"Loading: Relate {relate_load:.1f} ms (marks included), SQLite {sqlite_load:.1f} ms.",
        f"Winnable states, not counted above: marks in Relate ({ml} lines, {mc} chars, one statement "
        f"repeated), a view in SQLite ({vl} lines, {vc} chars).",
        f"{WAYS.title}, with SQL that depends on SQLite's queue order ({ql} lines, {qc} chars): "
        f"{queue:.1f} ms, same: {yes(all(map(WAYS_QUEUE_ORDER.agrees, cases)))}.",
        f"fatal moves in plain Python: {python:.1f} ms, same: "
        f"{yes(all(c.fatal == c.ask_relate(Q_FATAL_PATHS) for c in cases))}.",
        f"SQLite {sqlite3.sqlite_version}, relate {relate.__version__}.",
    ])


def default_levels() -> list[Path]:
    """The four levels of the published table; any other level file can be named on the command line."""
    return [ROOT / "levels-broken" / f"{n}.yaml" for n in ("one-key-two-doors", "other-m-sector-3", "the-manor", "the-well")]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The same questions in Cypher (Relate) and in SQL (SQLite).")
    parser.add_argument("levels", nargs="*", type=Path, help="level files (default: the four of the table)")
    args = parser.parse_args(argv)
    cases = [load_case(load_level(p)) for p in args.levels or default_levels()]
    try:
        print(render(cases))
        return 0 if all(q.agrees(c) for q in QUESTIONS for c in cases) else 1
    finally:
        for c in cases:
            c.close()


if __name__ == "__main__":
    sys.exit(main())
