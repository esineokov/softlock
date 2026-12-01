# Why a graph database

Back to the [README](../README.md).

A trap is not a wrong value. It is a missing path.

SoftLock stores a level as a graph of situations. A node (`:State`) is one situation: the room the
player is in, what is in the pockets, which flags are set. A relationship (`:MOVE`) is one move
into another situation: walk, take, open, pull. Nothing in a trap situation looks wrong; often the
player can still walk around and open doors. What is missing is a path to the goal: of any length,
with any detours and loops. A fatal move has such a path before it and none after it. This is
`Q_FATAL_PATHS` in `src/softlock/checks.py`:

```cypher
MATCH (a:State)-[m:MOVE]->(b:State)
WHERE EXISTS { MATCH ANY SHORTEST (a)-[:MOVE]->*(:State {goal: true}) }
  AND NOT EXISTS { MATCH ANY SHORTEST (b)-[:MOVE]->*(:State {goal: true}) }
RETURN a.id AS src, b.id AS dst, m.label AS label ORDER BY src, label
```

It reads like the definition and needs no prepared data. The verdict itself comes from the
`winnable` marks (`Q_FATAL_MOVES`, see [How SoftLock uses Relate](relate.md)), which are faster on
big graphs: 0.28 s against 2.0 s on 4,802 states. Tests require both to give the same moves on every
shipped level and on generated ones.

## The same questions in SQL

`bench/sql_compare.py` loads the same graph into SQLite and asks seven questions in both languages.
All rows agree on four levels of `levels-broken/` (170 states). Times are medians for asking the
question on all four. Not counted: the winnable states, kept on both sides (marks in Relate, 5 lines
and a loop; a view in SQLite, 3 lines), which rows 4 to 6 use.

| Question | Cypher lines, chars | SQL lines, chars | Cypher ms | SQL ms | Result |
|---|---|---|---|---|---|
| fatal moves | 4, 251 | 5, 210 | 17 | 0.4 | draw: one recursive statement of about the same length |
| shortest way to each fatal move | 2, 127 | 10, 566 | 1.9 | 181 | Cypher clearly shorter |
| shortest walkthrough | 2, 157 | 10, 633 | 1.3 | 29 | Cypher clearly shorter |
| every way into a trap, at most 6 moves | 3, 199 | 6, 345 | 3.7 | 1.4 | Cypher clearly shorter |
| wrong turns off a shortest win | 7, 449 | 9, 634 | 5.3 | 63 | Cypher shorter |
| why: spent item still needed | 13, 822 | 13, 796 | 20 | 4.7 | draw: a fixed number of hops |
| rooms and items never reached | 3, 256 | 2, 172 | 2.8 | 0.2 | SQL simpler (there are none in these levels) |

Speed is not the reason. SQLite is faster in four rows and loads the data in 7 ms instead of 185 ms
(the marks included); a dozen lines of plain Python find the fatal moves in 0.1 ms. In the other
three rows SQLite is slow because that SQL walks around loops to stay correct. Other SQL is faster or
shorter but leans on something: for the ways to the fatal moves, a text that depends on SQLite's
queue order (9 lines) needs 1.9 ms, like Relate; a 5-line text tries simple walks one by one.

## Why the graph stays in Relate

- A path is a value: one pattern finds it, and the query returns it, counts it or filters it.
- A new question is a new pattern on the stored graph and needs no new code (two examples below; on the page,
  type one under `Ask the graph your own question`).
- The graph is committed next to the level. The Relate CLI, Python or an agent over
  [MCP](agent-questions.md) can query it without running SoftLock, and the page loads it in the browser.
- The same Cypher text runs in the Python package and in the WebAssembly build; a test
  (`tests/test_web_parity.py`) checks that the verdicts agree.

## Limits we found (Relate 1.2.0)

- `EXISTS { (a)-[:MOVE*0..]->(:State {goal: true}) }`, without `ANY SHORTEST`, gave no answer after
  60 s on 119 states. `allShortestPaths` hit the 256 MB limit for one value on 200 states.
- A shortest path that filters its moves (`WHERE m.ref <> ...`) is slow: no answer after 40 s on
  119 states.
- The state graph is built by Python; Cypher only draws the conclusions.
- A situation is joined to the level by stored edges (`IN`, `HOLDS`, `HAS`, `OPENED`). A move is an edge, so the exit, item or
  action it uses is named in its property `ref`, not linked.

## Two questions to paste

Open `stores/levels-broken/the-manor` read-only. The shortest way into each trap (35 rows):

```cypher
MATCH p = ANY SHORTEST (:State {start: true})-[:MOVE]->*(t:State)
WHERE t.winnable IS NULL
RETURN t.id AS trap, t.room AS room, [m IN relationships(p) | m.label] AS way ORDER BY size(way), trap
```

First row: trap 7, cellar, `take key in hall`, `open hall->cellar`. How far the player can still
wander after a fatal move, without being told that the level is lost (6 rows):

```cypher
MATCH (a:State {winnable: true})-[m:MOVE]->(b:State) WHERE b.winnable IS NULL
MATCH ANY SHORTEST (b)-[:MOVE]->*(t:State)
RETURN a.id AS src, m.label AS fatal_move, count(t) AS situations, count(DISTINCT t.room) AS rooms ORDER BY src
```

First row: after `open hall->cellar` in state 1 there are 30 situations in 9 of the 10 rooms.

Run the comparison: `python bench/sql_compare.py` (or with level files as arguments; some of the SQL is slow: minutes on `zork-1-dam`).
