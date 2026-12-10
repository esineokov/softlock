# How SoftLock uses Relate

Back to the [README](../README.md).

## Storage mode

Each level gets its own Relate **directory store** with the **JSON snapshot codec**, at
`stores/<folder>/<level name>/`. The stores are committed to the repository next to the YAML, so
the graph behind every verdict can be opened and queried by anyone, without running SoftLock.

- The Python package `relate-db` cannot choose the snapshot codec. The Relate CLI can
  (`--snapshot-format json`, empty directory only), so it was used once to create an empty
  JSON-codec store. That empty store ships inside the package (`src/softlock/_empty_json_store`),
  and `softlock build` copies it and then writes the level into it through the Python API.
- Stores are committed together with `wal/` and `.cypherlite.lock`, because Relate's read-only
  open needs them. `.gitattributes` marks `stores/**` as `-text`, so line-ending conversion
  cannot corrupt them.
- `graph.json` is written as a single line; see [Limits](results-and-limits.md#limits) for a readable diff.

## What the graph models

The store holds two graphs: the level as written, and the state graph built from it. Each situation is tied to the
level by the room it is in, the items it holds, the flags set in it and the doors opened in it.

![Nodes and relationships of the store](model.svg)

| Node / edge | Properties |
|---|---|
| `(:Level)` | `name`, `complete` (bool), `max_states`, `softlock_version`, `inventory` (start inventory: item names, repeated by quantity, sorted; empty list if none) |
| `(:Room)` | `name` |
| `(:ItemKind)` | `name` (every item kind, including those only in the start inventory) |
| `(:Item)-[:IS_A]->(:ItemKind)`, `(:Item)-[:LIES_IN]->(:Room)` | `id` (one per item instance in a room; start inventory items have none), `name` |
| `(:Flag)` | `name` |
| `(:Room)-[:HAS_EXIT]->(:Exit)-[:LEADS_TO]->(:Room)` | `Exit.id`, `Exit.requires` (source text), `Exit.door`, `Exit.passage` (`a<->b` for both directions of a `both: true` exit) |
| `(:Action)-[:IN_ROOM]->(:Room)` | `Action.id`, `Action.requires` |
| `(:Goal)-[:IN_ROOM]->(:Room)` | `Goal.room`, `Goal.requires` (source text); one per level |
| `(:Exit or :Action or :Goal)-[:NEEDS]->(:ItemKind or :Flag)` | one edge per name in `requires` and per consumed item; `negated` (`true` if the name appears under an odd number of `not` in `requires`) |
| `(:Exit or :Action)-[:CONSUMES]->(:ItemKind)`, `-[:SETS]->(:Flag)` | none |
| `(:State)-[:IN]->(:Room)` | `id` (int), `key`, `room`, `inv` (item names, repeated by quantity), `flags` (sorted list), `start` (bool), `goal` (bool), `winnable` (`true` or absent) |
| `(:State)-[:HOLDS]->(:ItemKind)`, `-[:HAS]->(:Flag)`, `-[:OPENED]->(:Exit)` | `HOLDS.count`; `OPENED` for every exit of a door opened in that situation |
| `(:State)-[:MOVE]->(:State)` | `kind` (`go`, `take`, `do`), `label`, `ref` (the exit, item or action used), `consumed` (list) |

## Where the line is drawn: Python expands, Cypher concludes

Python (`src/softlock/expand.py`) does one thing: a breadth-first expansion of the level into
states (room, inventory, flags, items already taken) and the moves between them, up to a state
cap. It writes them to the store and draws no conclusions.

Every conclusion is a Cypher query. The queries below are copied from the code
(`src/softlock/store.py` and `src/softlock/checks.py`); a test fails if this page and the
code diverge.

Winnable marking, run when the store is built, marks every state from which some goal state can
be reached. `MARK_WINNABLE_SEED` marks the goal states:

```cypher
MATCH (s:State {goal: true}) SET s.winnable = true
```

`MARK_WINNABLE_STEP` marks every unmarked state with a move into a marked one and returns how
many it marked. Python runs it again until it returns 0 (at most one run per state, plus one),
so the marks are still set by Cypher; Python only repeats the same query. It used to be one
variable-length query (`(g:State {goal: true})<-[:MOVE*0..]-(s:State)`), but that query
enumerates paths and exceeded Relate's 256 MB limit for a single value on a 4,802-state level.

```cypher
MATCH (s:State)-[:MOVE]->(w:State)
WHERE w.winnable = true AND s.winnable IS NULL
WITH DISTINCT s SET s.winnable = true
RETURN count(s) AS c
```

`Q_TRAPS`: trap states are the reachable states that are not winnable.

```cypher
MATCH (s:State) WHERE s.winnable IS NULL
RETURN s.id AS id, s.room AS room, s.inv AS inv, s.flags AS flags ORDER BY id
```

`Q_FATAL_MOVES`: a fatal move leads from a winnable state to a trap state.

```cypher
MATCH (a:State)-[m:MOVE]->(b:State)
WHERE a.winnable = true AND b.winnable IS NULL
RETURN a.id AS src, b.id AS dst, b.room AS dst_room, m.kind AS kind, m.label AS label,
       m.ref AS ref, m.consumed AS consumed ORDER BY src, label
```

`Q_FATAL_PATHS`: the same definition as one statement over paths, without the marks: a path to the
goal exists before the move and none exists after it. It gives the same moves (tests compare the two
on every shipped level and on generated ones), but asks for two paths per move, so the verdict uses
the marks: on 4,802 states it took 2.0 s, marking and `Q_FATAL_MOVES` together 0.28 s. The page shows
it and, on levels of up to 500 states, checks the marks against it. Why this is a question for a
graph database: [why-a-graph.md](why-a-graph.md).

```cypher
MATCH (a:State)-[m:MOVE]->(b:State)
WHERE EXISTS { MATCH ANY SHORTEST (a)-[:MOVE]->*(:State {goal: true}) }
  AND NOT EXISTS { MATCH ANY SHORTEST (b)-[:MOVE]->*(:State {goal: true}) }
RETURN a.id AS src, b.id AS dst, m.label AS label ORDER BY src, label
```

`Q_REASON`: why a move is fatal. It joins the state graph with the level graph: which spent
item is still needed by the goal (only when no copy of it is left after the move), or by an exit
or action that a winning path uses. Skipped are doors already opened, the other side of the door
being opened, and actions whose flags are already set (that use was already made).

```cypher
MATCH (a:State {id: $src})-[m:MOVE]->(b:State {id: $dst})
UNWIND m.consumed AS lost
WITH DISTINCT a, m, b, lost
MATCH (x)-[d:NEEDS]->(k:ItemKind {name: lost})
WHERE (d.negated = false OR EXISTS { MATCH (x)-[:CONSUMES]->(k) })
  AND ((x:Goal AND NOT EXISTS { MATCH (b)-[:HOLDS]->(k) }) OR ((x:Exit OR x:Action) AND x.id <> m.ref
  AND NOT EXISTS { MATCH (a)-[:OPENED]->(x) }
  AND NOT (x:Exit AND x.door IS NOT NULL AND EXISTS { MATCH (e:Exit {id: m.ref}) WHERE e.door = x.door })
  AND NOT (x:Action AND EXISTS { MATCH (x)-[:SETS]->(:Flag) }
           AND NOT EXISTS { MATCH (x)-[:SETS]->(f:Flag) WHERE NOT EXISTS { MATCH (a)-[:HAS]->(f) } })
  AND EXISTS { MATCH (:State {winnable: true})-[w:MOVE {ref: x.id}]->(:State {winnable: true}) }))
RETURN DISTINCT lost, CASE WHEN x:Goal THEN 'the goal' ELSE x.id END AS needed_by
ORDER BY needed_by
```

`Q_REASON_CHANGED`: the same question for what a move adds instead of what it spends: a flag the
move sets that was not set before, or the item a `take` picks up, and the exits, actions or goal
that use that name under `not` (`NEEDS {negated: true}`). Setting a flag or picking up an item
can only close such a use, so a plain `requires: alarm` is never blamed. Both directions of one
`both: true` exit count as one, named by the smaller exit id. The query does not evaluate the
whole expression: the needer may still be open for another reason.

```cypher
MATCH (a:State {id: $src})-[m:MOVE]->(:State {id: $dst})
MATCH (via)-[r:SETS|IS_A]->(n)
WHERE (via:Exit OR via:Action OR via:Item) AND via.id = m.ref
  AND ((type(r) = 'SETS' AND NOT EXISTS { MATCH (a)-[:HAS]->(n) }) OR (type(r) = 'IS_A' AND m.kind = 'take'))
WITH DISTINCT a, m, n
MATCH (x)-[d:NEEDS]->(n)
WHERE d.negated = true AND (x:Goal OR ((x:Exit OR x:Action) AND x.id <> m.ref
  AND NOT EXISTS { MATCH (a)-[:OPENED]->(x) }
  AND EXISTS { MATCH (:State {winnable: true})-[w:MOVE {ref: x.id}]->(:State {winnable: true}) }))
WITH n, CASE WHEN x:Goal THEN 'the goal' ELSE coalesce(x.passage, x.id) END AS needer,
     min(CASE WHEN x:Goal THEN 'the goal' ELSE x.id END) AS needed_by
RETURN CASE WHEN n:Flag THEN 'flag' ELSE 'item' END AS what, n.name AS name, needed_by
ORDER BY what, name, needed_by
```

If neither query returns a row for a move between rooms, `Q_WAY_BACK` looks for a way back into the room it left:

```cypher
MATCH (a:State {id: $src})
MATCH p = ANY SHORTEST (b:State {id: $dst})-[:MOVE]->*(:State {room: a.room})
RETURN length(p) AS steps ORDER BY steps LIMIT 1
```

No row: "no way back from <room>". Otherwise, and for any other move without a row: "after this move the goal can no longer be
reached".

The verdict is `OK` (no trap states), `SOFTLOCK` (the start is winnable, but trap states exist),
`UNBEATABLE` (the start is not winnable) or `INCOMPLETE` (the state cap was reached; then no
claim about softlocks is made). Other queries in `checks.py` give the shortest walkthrough, the
path to each fatal move, and rooms or items that are never reached.

## The same queries in the browser

The page runs the queries above unchanged. `softlock web` writes `web/queries.js` from the same
Python constants (`MARK_WINNABLE_SEED`, `MARK_WINNABLE_STEP`, `Q_TRAPS`, `Q_FATAL_MOVES`,
`Q_FATAL_PATHS`, `Q_REASON`, `Q_REASON_CHANGED`, `Q_WAY_BACK` and the page's own move and map queries), so the
Cypher text is not written twice. The same text therefore runs in two Relate builds: the Python package
(`relate-db`) in the command line, and the WebAssembly build (`@relate/relate-wasm`) in the page.

The WASM build cannot open a `graph.json` store directly, so `softlock web` exports each level
as JSON (`web/data/`) and the page re-creates the graph in an in-memory Relate database with
`UNWIND ... CREATE`. That loader Cypher (index creation, `UNWIND ... CREATE`, `REMOVE n._i`)
lives in `web/engine.js`; it only loads data and draws no conclusion. `winnable` is not shipped:
the exported data has no marks, and the browser computes them by running `MARK_WINNABLE_SEED` and
`MARK_WINNABLE_STEP` in Relate. JavaScript keeps the current state, formats text and draws. For the
state graph under the dungeon (`Q_WEB_GRAPH_STATES`, `Q_WEB_GRAPH_MOVES`) it also works out where
each state stands (its distance from the start) and in which order the checked states light up
(their distance to the goal); that is geometry only: what is a trap and which move is fatal are the
`winnable` and `fatal` columns of those rows, and a test on every shipped level requires the order
to cover exactly the states Cypher marked. While the WASM file loads, the first map is drawn from
the exported JSON; a test requires it to equal the rows of the page's queries. A test
(`tests/test_web_parity.py`, every level of `levels/` and `levels-broken/` and six more) runs the page's engine under
Node and requires the same verdict, trap states and fatal moves as the Python build; it is
skipped when Node is not installed, unless `SOFTLOCK_REQUIRE_NODE=1` (CI sets it).

## Repeat any conclusion by hand

The committed stores can be queried without SoftLock. With the Relate CLI (a separate download
from the [Relate releases](https://github.com/relatedb/relate/releases); tested with v1.2.0),
opened read-only. Use v1.2.0 to v1.4.0: Relate 1.5.0 renamed the store lock markers
(`.cypherlite.lock` to `.relate.lock`) and refuses a read-only open of these stores until one
writable open adopts them, after which Relate 1.2.0 can no longer open them. To use 1.5.0 or later, copy the
store folder first and open the copy without `--read-only` once (checked from Python with `relate-db` 1.6.0:
after one writable open of a copy, `softlock query` on the copy returns the same rows).

```
$ relate --database stores/levels-broken/one-key-two-doors --read-only --mode table -c "MATCH (a:State)-[m:MOVE]->(b:State) WHERE a.winnable = true AND b.winnable IS NULL RETURN a.id AS src, b.id AS dst, m.label AS label"
+-----+-----+------------------------+
| src | dst | label                  |
+-----+-----+------------------------+
| 1   | 2   | "open kitchen->cellar" |
+-----+-----+------------------------+
```

Parameters go in with `--param`. Here `<Q_REASON>` stands for the `Q_REASON` text above:

```
$ relate --database stores/levels-broken/one-key-two-doors --read-only --mode table --param src=1 --param dst=2 -c "<Q_REASON>"
+-------+-------------------+
| lost  | needed_by         |
+-------+-------------------+
| "key" | "kitchen->garden" |
+-------+-------------------+
```

Or from Python, with the package SoftLock already depends on:

```python
import relate
from softlock.checks import Q_FATAL_MOVES, Q_REASON

db = relate.connect("stores/levels-broken/one-key-two-doors", read_only=True)
for m in db.execute(Q_FATAL_MOVES).fetchall():
    print(m["label"], db.execute(Q_REASON, {"src": m["src"], "dst": m["dst"]}).fetchall())
db.close()
```

```
open kitchen->cellar [{'lost': 'key', 'needed_by': 'kitchen->garden'}]
```
