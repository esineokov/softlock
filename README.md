# SoftLock

SoftLock reads a game level written as YAML (rooms, items, locked doors, switches), builds every
situation a player can reach (up to a state cap), stores that state graph in a [Relate](https://github.com/relatedb/relate)
embedded graph database, and uses Cypher queries to find the move after which the level can no
longer be finished: a softlock.

```yaml
# levels-broken/one-key-two-doors.yaml
name: one-key-two-doors
start: kitchen
goal: {room: garden}
rooms:
  kitchen: {items: [key]}
  cellar: {}
  garden: {}
exits:
  - {from: kitchen, to: cellar, requires: key, consumes: key}
  - {from: cellar, to: kitchen}
  - {from: kitchen, to: garden, requires: key, consumes: key}
```

```
$ softlock check levels-broken/one-key-two-doors.yaml
one-key-two-doors: SOFTLOCK  (5 states, 2 trap states, 1 fatal move)

Fatal move: open kitchen->cellar
  how to get there: take key in kitchen
  why: key is spent, but kitchen->garden still needs it
```

The level can be won (take the key, open the garden door), so a "does a winning playthrough
exist" test passes it. SoftLock also reports the other branch: spending the only key on the
cellar leaves the player alive, free to walk around, and unable to ever reach the garden.
With a second key in the kitchen (`levels/one-key-two-doors.yaml`) the same command prints:

```
$ softlock check levels/one-key-two-doors.yaml
one-key-two-doors: OK  (10 states, no softlocks)

Shortest walkthrough (2 moves): take key in kitchen, open kitchen->garden
```

The same Cypher also runs in the browser, through Relate's WebAssembly build: `softlock serve`
starts a local page where you play the level, press `Check level` and get the same verdict and
fatal move, with every query it ran listed on the page ([details](#play-it-in-the-browser)).

![The page after Play it on one-key-two-doors](docs/page-one-key-two-doors.png)

## Try it

Python 3.12, no server, no account. SoftLock uses no LLM, so no API key is needed.

```
git clone <this repository> softlock
cd softlock
python -m venv .venv
.venv\Scripts\activate          # Linux or macOS: source .venv/bin/activate
pip install -e .
softlock check levels-broken     # four broken levels, four explained traps
softlock serve                   # the same check in the browser, http://127.0.0.1:8000/
```

Use `python3` instead of `python` on Linux or macOS. `softlock check levels-broken` exits with 1 on
purpose: the levels are broken. Details and expected output: [Setup and run](#setup-and-run).

## Case study: a real softlock, rebuilt from Nintendo's description

In Metroid: Other M (Wii, 2010) a door in Sector 3 could stay red and locked for good. Nintendo
published a [support page](https://en-americas-support.nintendo.com/app/answers/detail/a_id/2921)
with an apology and the exact order of actions: unlock the Ice Beam, go two rooms ahead, defeat
the enemies that unlock the door at the end of that room, then go back to the Ice Beam room
instead of through that door. No glitch is needed; every step is a normal move.

`levels-broken/other-m-sector-3.yaml` models that area as rooms, flags and exits, and SoftLock
finds the same order on its own:

```
$ softlock check levels-broken/other-m-sector-3.yaml
other-m-sector-3: SOFTLOCK  (35 states, 15 trap states, 1 fatal move)

Fatal move: go next_room->ice_beam_room#2
  how to get there: go lava_area->ice_beam_room, do battle_space_pirates, go ice_beam_room->next_room, go next_room->enemy_room, do defeat_enemies, go enemy_room->next_room
  why: flag 'basement_door_stuck' is now set, but refinery_basement->past_red_door needs it unset
```

Read it honestly: this is a **reconstruction from the published description**, not a finding in
the game's data. Nintendo's page gives the order of actions, not the code, so the flag that gets
stuck and the rooms in between are our assumptions, and the window "door unlocked, not yet passed"
is written into the level by hand as a second exit along the same corridor (hence `#2`). What the
example shows is that once a designer writes down which step depends on which, this kind of
order-of-actions trap is found before anyone plays, with the shortest way into it.
`levels/other-m-sector-3.yaml` is the same area working as intended (`OK`, 18 states).

The page finds the same move in the browser; below, after `Check level` and `Play it`, the
traveller is back in the Ice Beam room with `basement_door_stuck` set:

![The page after Play it on other-m-sector-3](docs/page-other-m-sector-3.png)

## Use case, and what it does not cover

A softlock is a state the player can reach but cannot win from, and the game does not say so:
the last key went into the wrong door, a quest step was done in an unforeseen order, or the
player dropped into a pit with no way back. A playtest only walks the paths someone thought of,
so such a state can stay unnoticed.

SoftLock checks the **logic** of a level at design time: rooms, items, keys, doors, switches,
quest flags and the order in which they can be used. It is meant for levels that are built on
that logic: puzzle games, adventure games, metroidvania-like maps, single dungeons and quests,
and randomizer logic. It runs on every change, locally or in CI, and points at the exact move
that makes the level unwinnable, with a reason.

It does not replace playtesting or test bots. A hand count of softlock fixes in public Steam
patch notes (our own sample of a few dozen games, one rater, November 2026) put item, key, door
and quest-order logic at roughly 13-20% of the fixes; the larger share came from scripts,
cutscenes and triggers, physics and collision, menus and input, and saving and loading, none of
which SoftLock sees. In lock-and-key genres the logic share was higher, about a third. The level
is also written a second time, as YAML, and can drift from the game; there is no importer from a
level editor yet.

## How it uses Relate

- **Mode:** directory, with the JSON snapshot codec; one store per level, committed in `stores/`.
  The browser page uses an in-memory Relate database (WebAssembly) filled from the same levels.
- **Why this mode:** a verdict stays inspectable next to the level it is about. Anyone can open the
  store with the Relate CLI, Python or MCP, read-only, and re-run the query behind a verdict.
- **What the graph models:** the level (rooms, exits, items, flags, goal) and every situation the
  player can reach, joined by the moves between them. A softlock is a move from a state that can
  still reach the goal to one that cannot.

### Storage mode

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
- `graph.json` is written as a single line; see [Limits](#limits) for a readable diff.

### What the graph models

The store holds two graphs side by side: the level as written, and the state graph built from it.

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
| `(:State)-[:MOVE]->(:State)` | `kind` (`go`, `take`, `do`), `label`, `ref` (the exit, item or action used), `consumed` (list) |

### Where the line is drawn: Python expands, Cypher concludes

Python (`src/softlock/expand.py`) does one thing: a breadth-first expansion of the level into
states (room, inventory, flags, items already taken) and the moves between them, up to a state
cap. It writes them to the store and draws no conclusions.

Every conclusion is a Cypher query. The queries below are copied from the code
(`src/softlock/store.py` and `src/softlock/checks.py`); a test fails if this README and the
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

`Q_REASON`: why a move is fatal. It joins the state graph with the level graph: which spent
item is still needed by the goal (only when no copy of it is left after the move), or by an exit
or action that a winning path uses. Skipped are doors already opened, the other side of the door
being opened, and actions whose flags are already set (that use was already made).

```cypher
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
  AND ((type(r) = 'SETS' AND NOT n.name IN a.flags) OR (type(r) = 'IS_A' AND m.kind = 'take'))
WITH DISTINCT a, m, n
MATCH (x)-[d:NEEDS]->(n)
WHERE d.negated = true AND (x:Goal OR ((x:Exit OR x:Action) AND x.id <> m.ref
  AND NOT (x:Exit AND x.door IS NOT NULL AND ('open:' + x.door) IN a.flags)
  AND EXISTS { MATCH (:State {winnable: true})-[w:MOVE {ref: x.id}]->(:State {winnable: true}) }))
WITH n, CASE WHEN x:Goal THEN 'the goal' ELSE coalesce(x.passage, x.id) END AS needer,
     min(CASE WHEN x:Goal THEN 'the goal' ELSE x.id END) AS needed_by
RETURN CASE WHEN n:Flag THEN 'flag' ELSE 'item' END AS what, n.name AS name, needed_by
ORDER BY what, name, needed_by
```

If neither query returns a row, the report says "no way back from <room>" for a move between
rooms, and "after this move the goal can no longer be reached" for any other move.

The verdict is `OK` (no trap states), `SOFTLOCK` (the start is winnable, but trap states exist),
`UNBEATABLE` (the start is not winnable) or `INCOMPLETE` (the state cap was reached; then no
claim about softlocks is made). Other queries in `checks.py` give the shortest walkthrough, the
path to each fatal move, and rooms or items that are never reached.

### The same queries in the browser

The page runs the queries above unchanged. `softlock web` writes `web/queries.js` from the same
Python constants (`MARK_WINNABLE_SEED`, `MARK_WINNABLE_STEP`, `Q_TRAPS`, `Q_FATAL_MOVES`,
`Q_REASON`, `Q_REASON_CHANGED` and the page's own move and map queries), so the Cypher text is
not written twice. The same text therefore runs in two Relate builds: the Python package
(`relate-db`) in the command line, and the WebAssembly build (`@relate/relate-wasm`) in the page.

The WASM build cannot open a `graph.json` store directly, so `softlock web` exports each level
as JSON (`web/data/`) and the page re-creates the graph in an in-memory Relate database with
`UNWIND ... CREATE`. That loader Cypher (index creation, `UNWIND ... CREATE`, `REMOVE n._i`)
lives in `web/engine.js`; it only loads data and draws no conclusion. `winnable` is not shipped:
the exported data has no marks, and the browser computes them by running `MARK_WINNABLE_SEED` and
`MARK_WINNABLE_STEP` in Relate. JavaScript keeps the current state and formats text; it does not
search the graph. A test (`tests/test_web_parity.py`, eleven levels) runs the page's engine under
Node and requires the same verdict, trap states and fatal moves as the Python build; it is
skipped when Node is not installed, unless `SOFTLOCK_REQUIRE_NODE=1` (CI sets it).

### Repeat any conclusion by hand

The committed stores can be queried without SoftLock. With the Relate CLI (a separate download
from the [Relate releases](https://github.com/relatedb/relate/releases); tested with v1.2.0),
opened read-only:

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

## Setup and run

Python 3.12. No server, no account, no keys; SoftLock makes no network calls (installing the
dependencies from PyPI does).

```
git clone <this repository> softlock
cd softlock

# Windows (PowerShell)
python -m venv .venv
.venv\Scripts\activate

# Linux or macOS
python3 -m venv .venv
source .venv/bin/activate

pip install -e ".[dev]"

softlock check levels-broken
softlock check levels --verify-store
softlock build levels
pytest -q
```

To opt out of any Relate usage metrics, set `DO_NOT_TRACK=1` and `RELATE_TELEMETRY=0` (the CI
workflow does).

`softlock check levels-broken` prints (exit code 1, because these levels are broken on purpose):

```
one-key-two-doors: SOFTLOCK  (5 states, 2 trap states, 1 fatal move)

Fatal move: open kitchen->cellar
  how to get there: take key in kitchen
  why: key is spent, but kitchen->garden still needs it

other-m-sector-3: SOFTLOCK  (35 states, 15 trap states, 1 fatal move)

Fatal move: go next_room->ice_beam_room#2
  how to get there: go lava_area->ice_beam_room, do battle_space_pirates, go ice_beam_room->next_room, go next_room->enemy_room, do defeat_enemies, go enemy_room->next_room
  why: flag 'basement_door_stuck' is now set, but refinery_basement->past_red_door needs it unset

the-manor: SOFTLOCK  (119 states, 35 trap states, 6 fatal moves)

Fatal move: open hall->cellar  (fatal in 6 different situations; the shortest is shown)
  how to get there: take key in hall
  why: key is spent, but hall->study still needs it; key is spent, but library->gallery still needs it

the-well: SOFTLOCK  (11 states, 2 trap states, 1 fatal move)

Fatal move: go yard->well_bottom
  how to get there: from the start
  why: no way back from well_bottom
```

`softlock check levels --verify-store` checks the clean levels and also fails if a committed
store differs from a fresh build (exit code 0 here):

```
one-key-two-doors: OK  (10 states, no softlocks)

Shortest walkthrough (2 moves): take key in kitchen, open kitchen->garden

other-m-sector-3: OK  (18 states, no softlocks)

Shortest walkthrough (9 moves): go lava_area->ice_beam_room, do battle_space_pirates, go ice_beam_room->next_room, go next_room->enemy_room, do defeat_enemies, go enemy_room->refinery_top, do defeat_crustacean_bosses, go refinery_top->refinery_basement, go refinery_basement->past_red_door

the-manor: OK  (353 states, no softlocks)

Shortest walkthrough (9 moves): take key in hall, open hall->study, do pull_lever, go study->hall, go hall->library, take key in library, open library->gallery, go gallery->balcony, go balcony->garden

the-well: OK  (25 states, no softlocks)

Shortest walkthrough (5 moves): go yard->well_bottom, take rope in well_bottom, take gem in well_bottom, go well_bottom->yard, go yard->gate
```

`softlock build levels` rewrites the stores:

```
built one-key-two-doors: 10 states -> stores\levels\one-key-two-doors
built other-m-sector-3: 18 states -> stores\levels\other-m-sector-3
built the-manor: 353 states -> stores\levels\the-manor
built the-well: 25 states -> stores\levels\the-well
```

Exit codes: `0` clean, `1` a level has a softlock or cannot be won, `2` `INCOMPLETE` or a
failure (bad YAML, stale store). With `--expect FILE`, findings that match the file do not fail
the run; any mismatch exits with `1`.

### Play it in the browser

```
$ softlock serve
serving web at http://127.0.0.1:8000/ (Ctrl-C to stop)
```

Open the printed address. Nothing is installed in the browser and no server logic runs: `softlock
serve` only hands out the files of `web/`, and Relate itself runs inside the page as WebAssembly.
The level is shown as a small dungeon seen from above: stone rooms joined by corridors, doors
with a sign for what they need, a portcullis for a flag, items on the floor, a lever, a drop
marked with chevrons where there is no way back, and a hooded traveller with a lantern who walks
where you send him. All of it is original inline SVG drawn for this project (no images, sprites
or fonts are loaded). The rooms are laid out on a grid from the positions in the level file
(a map of more than six columns is folded, so a long level stays on the stage), and
one corridor is drawn for each of the level's passages; this drawing step finds nothing out
about the level. You play with the mouse or the keyboard (click a lit passage, an item or the
lever on the map, or a move in the list; `Undo`, `Restart`; pick a level and its version "with
the trap" or "fixed"). The scene shows nothing about traps until you press `Check level`: then
the verdict appears, trap rooms fill with red mist, a warning sign marks a fatal move, and
walking into a trap turns the room red, with the words "You are stuck" under the scene
(`Play it` replays the way into the trap). `Show walkthrough` gives a way to win.
`Random level` loads one of 30 generated levels, never the one already shown
(15 with a softlock and 15 without); a generated level has a single version. The 30 levels come from the
same seeded generator as the benchmark and are chosen at export time by Python, but the page learns
nothing from that choice: whether a level has a trap is found in the browser by Relate when you press
`Check level`. The list "Queries run by Relate in this tab" shows every Cypher query that
produced what is on screen, with its text. The screenshot near the top of this README shows
the page after `Play it` on `one-key-two-doors`.

### Walkthroughs and explanations

`softlock solve LEVEL [-k N] [--timeout SECONDS]` prints up to `N` (1 to 20, default 3) different
walkthroughs, shortest first. The first is always the shortest walkthrough that `check` prints
(`Q_SHORTEST`). The others come from a `SHORTEST` path query (`Q_WALKTHROUGHS`) that keeps only
walkthroughs which never visit the same state twice, so a pointless back-and-forth is not listed as an
alternative: the `N` shortest among the first 1000 walks per goal state that the engine returns, ordered
by length and then by move text, without the one already listed; on a level with more shorter walks than
that, some could be missed.

This query can run for minutes when many walks are equally short (measured with `-k 3`: 0.9 s on the
353-state `the-manor`, but 33 s on the 200-state `levels-extra/two-stacks.yaml`), and the pinned Relate
1.2.0 has no query timeout. So for `N` above 1, `solve` runs it in a child process that loads the level file and
builds its own in-memory store. It waits at most `--timeout SECONDS` (1 to 600, default 10), and the
limit covers the whole child, rebuilding the level's graph included; after that it kills the child and
prints the shortest walkthrough with the line
`Note: alternative walkthroughs took longer than <N> s and were skipped; showing the shortest one.`
If the child fails, the line is `Note: alternative walkthroughs could not be computed (<reason>).`
Exit code 0 (with a note if the level has a softlock); 1 with `no walkthrough exists` if the goal cannot
be reached; 2 for `INCOMPLETE`.

```
$ softlock solve levels/the-well.yaml
the-well: 3 walkthroughs, shortest first
1. go yard->well_bottom, take rope in well_bottom, take gem in well_bottom, go well_bottom->yard, go yard->gate
2. go yard->well_bottom, take gem in well_bottom, take rope in well_bottom, go well_bottom->yard, go yard->gate
3. go yard->shed, take rope in shed, go shed->yard, go yard->well_bottom, take gem in well_bottom, go well_bottom->yard, go yard->gate
```

```
$ softlock solve levels/the-manor.yaml
the-manor: 3 walkthroughs, shortest first
1. take key in hall, open hall->study, do pull_lever, go study->hall, go hall->library, take key in library, open library->gallery, go gallery->balcony, go balcony->garden
2. go hall->library, take key in library, go library->hall, open hall->study, do pull_lever, go study->hall, take key in hall, go hall->library, open library->gallery, go gallery->balcony, go balcony->garden
3. go hall->library, take key in library, go library->hall, take key in hall, open hall->study, do pull_lever, go study->hall, go hall->library, open library->gallery, go gallery->balcony, go balcony->garden
```

On `levels-extra/two-stacks.yaml` (200 states: 18 items in room `a`, a free exit to the goal room `g`):

```
$ softlock solve levels-extra/two-stacks.yaml
two-stacks: 1 walkthrough, shortest first
1. go a->g
Note: alternative walkthroughs took longer than 10 s and were skipped; showing the shortest one.
```

`softlock explain LEVEL` prints the same report as `check` and then lists every trap state (room and
inventory). Exit code 1 for a softlock, 0 (`nothing to explain`, plus any `Warning:` lines) for a clean
level, 2 for `INCOMPLETE`.

```
$ softlock explain levels-broken/one-key-two-doors.yaml
one-key-two-doors: SOFTLOCK  (5 states, 2 trap states, 1 fatal move)

Fatal move: open kitchen->cellar
  how to get there: take key in kitchen
  why: key is spent, but kitchen->garden still needs it

Trap states (2), from which the goal can no longer be reached:
  state 2: room cellar, carrying nothing
  state 4: room kitchen, carrying nothing
```

### Picture of the graphs

`softlock picture LEVEL -o FILE.html` writes one standalone HTML file: no JavaScript, no external
resources, inline CSS and two inline SVG pictures (it also prints when opened from disk). The first is
the room map (start room with a thick border, goal room gold, each exit labelled with what it
requires). The second is the state graph: the column of a state is its distance from the start in
moves, the row is the order of its id; green states can still reach the goal, red states are traps,
gold is the goal, the start has a thick ring, and each fatal move is a thick red arrow with its label.
Hover a state for its room, inventory and flags. The colours come from `Q_TRAPS` and `Q_FATAL_MOVES`;
the drawing only does the layout. Above 400 states the state graph is not drawn and the file says
`state graph too large to draw (N states)`; an `INCOMPLETE` level gets a banner and no red or green.
The exit code is 0 whenever the file was written, whatever the verdict.

```
softlock picture levels-broken/one-key-two-doors.yaml -o docs/one-key-two-doors.html
```

The result: [docs/one-key-two-doors.html](docs/one-key-two-doors.html) (screenshot below).

![Room map and state graph of one-key-two-doors](docs/one-key-two-doors.png)

### Ask an agent (MCP)

`examples/mcp.json` is an example MCP server entry (`softlock-level`) for an AI agent that
speaks the Model Context Protocol. It starts the Relate CLI with `relate serve --mcp stdio --read-only`
on the committed store `stores/levels-broken/one-key-two-doors`. The agent gets two tools,
`get_schema` and `read_cypher`, and can only read: a write query is rejected. The `relate` CLI is a
separate download from the [Relate releases](https://github.com/relatedb/relate/releases); it must
be on your `PATH`, and the config is meant to be used from the repository root. [docs/agent-questions.md](docs/agent-questions.md) lists four questions (why
a state is a trap, which move is fatal, what else needs the spent item, how many states are still
winnable), each with the Cypher an agent would run and the rows the store returns. The server was
checked by hand over stdio with Relate 1.2.0 and these queries; no particular AI client has been tested.
Everything else in SoftLock works without an agent.

### Which commit broke the level

`softlock bisect LEVEL` finds the commit that broke the current version of a level file tracked by
git: the most recent step from an `OK` version to one that is not `OK`. It reads the commits of the
file from the newest back (`git log --follow --first-parent`, so a rename is followed), takes each
version with `git show <commit>:<path>`, runs the same analysis on it as `check`, and stops at the
nearest `OK` version; the commit right after it is the one named. A version that does not parse
counts as `INVALID`, which is also not `OK`. It prints `breaking commit: <sha7> <subject> -> <verdict>`,
the report of that version and a line `Confirm with: git show <sha7> -- :/<path>` (`:/` makes the
path relative to the repository root), and exits with 1. If the newest committed version is `OK` it
prints `the current version is OK; nothing to find`; if no version is `OK` it prints
`no good-to-bad transition found (the first version is already <verdict>)`; both exit with 0. Errors
(git not installed, not a repository, file not tracked, path outside the repository) exit with 2.

Limits, in plain words. The answer is a hint to check, not a proof:

- The scan follows one line of history (the first parent). With merges, the commit that is named may
  be a merge, and a change made on a side branch shows up at the merge, not at its own commit.
- `--follow` guesses renames and copies from the file contents. If a similar file was added as a copy,
  its history can be attributed to this level, and the named commit may never have touched this file.
  Confirm it with `git show <sha7> -- <file>` before blaming anyone.
- Commits that delete the file are skipped.
- Only committed versions are looked at: an uncommitted edit in the working tree is ignored.

The scan is linear, one analysis per commit of the file, and only read-only git commands are used
(`rev-parse`, `log`, `show`). The run below is from a throwaway repository with three commits of one
level file: `first version` (`OK`), `move the key` (`SOFTLOCK`) and `add a comment` (still `SOFTLOCK`):

```
$ softlock bisect levels/kitchen.yaml
breaking commit: 296cc0b move the key -> SOFTLOCK

one-key-two-doors: SOFTLOCK  (5 states, 2 trap states, 1 fatal move)

Fatal move: open kitchen->cellar
  how to get there: take key in kitchen
  why: key is spent, but kitchen->garden still needs it

Confirm with: git show 296cc0b -- :/levels/kitchen.yaml
```

### Single-edit suggestions

`softlock suggest LEVEL` lists single edits after which SoftLock reports no softlocks in that level.
Which edits to try comes from the fatal moves of the original report: add one more copy of a spent item
to a room where it already lies (or to the start inventory, if it lies in no room), make a one-way exit two-way, or make a door not consume the item that
a fatal move spent. Each candidate is applied to a copy of the level and checked again from scratch with
the same analysis as `check`; only candidates whose verdict is `OK` are listed (at most 5). The list is
ordered: item edits, then two-way edits, then door edits, each alphabetically. At most 200 re-checks are
made in total; if that budget runs out before every edit was tried, the output says so
(`(stopped after N re-checks; other fixes may exist)`, or `stopped after N re-checks without finding a fix;
untried edits remain` when nothing was found) instead of claiming that no fix exists.

A suggestion means "after this one edit, SoftLock reports no softlocks", not "this is the right design
fix": the edit may change how the level plays, and a level with no suggestion may still be fixable some
other way. For an `OK` level it prints `nothing to fix` and exits with 0; for an `UNBEATABLE` or
`INCOMPLETE` level it prints why there is nothing to suggest and exits with 1 or 2. For a `SOFTLOCK`
level it exits with 1, because the level as written is still broken.

```
$ softlock suggest levels-broken/the-manor.yaml
Single edits that remove every softlock:
1. add one more 'key' to hall
2. add one more 'key' to pantry
3. make hall->cellar not consume 'key'
```

### Checking every change

`.github/workflows/softlock.yml` runs on every push and pull request: install,
`softlock check levels --stores stores --verify-store` (the real levels must be clean and their
stores fresh), `softlock check levels-broken --expect levels-broken/expected.yaml` (the
broken levels must produce exactly the expected findings), `softlock web --check` (the data
of the page is up to date), `node --test "web/tests/*.test.mjs"` (the page's JavaScript tests,
Node 22), and `pytest -q`. A level edit that
introduces a softlock fails the `Check levels` step, with the report in the job log.

All of these steps, `softlock web --check` and the Node tests included, passed on GitHub Actions
(`ubuntu-latest`) on 25 and 26 November 2026. `.github/workflows/pages.yml` publishes `web/` to
GitHub Pages, but only when started by hand (`workflow_dispatch`); it builds nothing and it has
never been run.

The first version of the workflow (without those two steps) was run there too (Python 3.12, 24 November 2026):
`main` passes, including opening the committed stores that were built on Windows, and the
`demo/trap` branch, which moves the only key of `one-key-two-doors` behind a door that eats
it, fails at `Check levels` with the softlock report shown at the top of this page. The same
commands also pass locally on Windows 11.

## Where the data lives

| Path | What |
|---|---|
| `levels/` | Levels that must be clean (`OK`). |
| `levels-broken/` | Deliberately broken versions, plus `expected.yaml` with the verdict and fatal moves checked by hand. |
| `levels-extra/` | Illustrative levels used in this README (for example the slow `solve` case); the CI workflow does not check them and they have no committed stores. |
| `stores/levels/`, `stores/levels-broken/` | One Relate store per level, built by `softlock build`. |
| `web/` | The browser page. `web/data/` is derived from `levels/` and `levels-broken/` by `softlock web` and checked in CI by `softlock web --check`; `web/queries.js` is generated from the Python query constants. Neither is edited by hand. |
| `web/vendor/relate-wasm/` | Relate for WebAssembly, vendored unmodified (see the disclosure below). |
| `bench/results.md` | The measured result below. |

The YAML files are the source of truth. A store is derived data: `softlock build <folder>`
rebuilds it in one command, and `softlock check <folder> --verify-store` reports `STALE` and
exits with `2` if the committed store no longer matches the YAML.

Level format, in short: `rooms` hold `items`; `exits` go `from`/`to` a room and may have
`requires` (an expression over items and flags: `and`, `or`, `not`, parentheses, `key >= 2`),
`consumes` (items spent on use; such an exit is a door that stays open afterwards, and an
opened door ignores `requires` from then on), `door` (a name, only together with `consumes`:
exits with the same `door` name open together), `sets` (flags) and `both: true` for a two-way
passage (with `consumes`, both directions share one door); `actions` (`id`, `room`, `requires`,
`consumes`, `sets`) are things done in a room, like pulling a lever; `goal` is a room,
optionally with `requires`. Reaching the goal ends the level: no move is made from a goal
state, so what happens after the goal is never reported as a softlock.

`inventory` (optional) lists the items the player carries from the start; repeat a name for
more than one. They lie in no room and are never taken, so the player cannot leave them behind,
and `requires` and `consumes` may name an item that exists only there:

```yaml
inventory: [key, key]
exits: [{from: hall, to: vault, requires: key >= 2, consumes: key}]
```

## Measured result

From `bench/results.md`, reproduced with `softlock bench --count 200 --seed 1 --out bench/results.md`
(200 generated levels, seeds 1..200, 0 incomplete, state cap 5000 per level, 3.5 s).

| Check | Says "level is fine" | Of those, softlocked |
|---|---|---|
| A winning playthrough exists | 155 of 200 | 30 |
| Goal room reachable on the room map (weak baseline, see below) | 200 of 200 | 75 (softlocked or unbeatable) |

The main number: 155 levels have a winning playthrough, and 30 of them still contain a softlock
that the winning-playthrough check does not report (`missed_by_winnable` = 30). SoftLock finds
a trap state in each of those 30 levels and calls 125 levels fine.

Read this with its limits:

- The levels are **synthetic**: random room maps with consumable keys, not real game levels.
- The map-reachability baseline (`missed_by_map` = 75) is trivial by construction of the
  generator: the map is always a connected tree walkable both ways, so it passes every level.
  It is not evidence of anything.
- Cross-check: SoftLock's Cypher verdict and trap count equal an independent pure-Python search
  (reverse BFS over the same expanded state graph) on 200 of 200 levels. This validates the
  Cypher conclusions, **not** the state expansion, which both paths share and which is covered
  by unit tests only.

## Limits

- The page loads levels of up to 2,000 states (`WEB_MAX_STATES`); `softlock web` refuses larger
  or `INCOMPLETE` levels. It is a static page and must be served over http (`softlock serve`, or
  any static server). Opened from disk (`file://`), it only shows
  `This page must be served over http. Run: softlock serve` (checked in Chrome and Edge).
- Unlike the command line (`MAX_EXPLAINED`), the page explains every fatal move, with two or
  three queries each, and has no cap, so a heavily broken level near the 2,000-state limit could
  make the tab unresponsive during `Check level`; the shipped demo levels have at most 6 fatal
  moves.
- Browsers the page was tested in (headless, with `node web/tests/smoke.mjs`, on Windows 11,
  26 November 2026): Chrome and Edge only. The other browsers were not tested here.

  | Browser | Version | Result |
  |---|---|---|
  | Chrome | 157.0.8103.80 | pass (also under the sub-path `/softlock/`) |
  | Edge | 158.0.4370.33 | pass (also under the sub-path `/softlock/`) |
  | Firefox | not installed | not tested |
  | Safari | not available on Windows | not tested |

- Only level logic: rooms, items, flags, doors, actions. No physics, movement skill, combat,
  timers, randomness or enemies. A softlock that depends on any of these is out of scope.
- The number of states grows quickly with items and flags. The default cap is 20000 states
  (`--max-states` changes it); past the cap the verdict is `INCOMPLETE`, exit code 2, and no
  claim about softlocks is made. A level with exactly 20000 states (four item stacks in one
  room) was checked end to end in about 8 s; a softlocked 18954-state level with 6561 fatal
  moves in about 36 s.
- Winnable marking runs one query per move of distance from the goal, so very deep graphs are
  slow to build: a one-way corridor of 2000 rooms took 5.8 s to mark (0.18 s with the old
  single query, which fails on wide graphs instead).
- Only the first 200 fatal moves (`MAX_EXPLAINED`, closest to the start first) get "how to get
  there" and "why"; the rest are counted and grouped but show `(not computed)`, and the report
  ends with a `Note:` line saying how many were explained. The verdict, trap states and the list
  of fatal moves are always complete.
- The check is only as good as the YAML: if the description of the level differs from the
  game, so does the verdict.
- The "why" line lists other uses of the spent item (or of the changed flag or picked-up item)
  that occur on some winning path. It is an explanation aid, not a minimal cause.
- `stores/**/graph.json` is a single line, so a plain `git diff` is unreadable. Enable a
  readable diff locally (`.gitattributes` already maps these files to the `json` diff driver):

  ```
  git config diff.json.textconv "python -m json.tool"
  ```

## Prior work

Softlock detection is not a new idea; this project builds on it.

- Ross Mawhorter and Adam Smith, "Softlock Detection for Super Metroid with Computation Tree
  Logic", FDG 2021 (16th International Conference on the Foundations of Digital Games),
  [doi:10.1145/3472538.3472542](https://doi.org/10.1145/3472538.3472542).
- Seth Cooper and Mahsa Bazzaz, "Stuck in the Middle: Generating Levels without (or with)
  Softlocks", FDG 2025 (20th International Conference on the Foundations of Digital Games),
  [doi:10.1145/3723498.3723844](https://doi.org/10.1145/3723498.3723844);
  [PDF in the PCG Workshop archive](https://pcgworkshop.com/archive/cooper2025softlocks.pdf).
- Item randomizers, and multi-game frameworks such as
  [Archipelago](https://github.com/ArchipelagoMW/Archipelago), describe game progression as
  regions, locations and access rules, and generate seeds that their logic considers
  completable.

What is specific to SoftLock: a small, game-independent level format; a check meant to run on
every change of a level, with a reason for each fatal move; the state graph kept in the
repository as a Relate store next to the level; and conclusions as plain Cypher queries that a
person or an agent can re-run on that store.

## AI and third-party disclosure

- Earlier code: none. The project was started during the contest period (first commit on 24 November
  2026), and no code written before 11 November 2026 was reused. Open-source components are listed below.
- The code and this README were written with Claude Code (Anthropic's coding agent) under the
  direction of the author.
- Libraries: [`relate-db`](https://pypi.org/project/relate-db/) 1.2.0 (Apache-2.0), the
  embedded graph database; [`pyyaml`](https://pyyaml.org/) (MIT) to read levels;
  [`pytest`](https://pytest.org/) (MIT) for tests. The Relate CLI (Apache-2.0) was used once to
  create the empty JSON-codec store template; it is optional and only needed to query the
  stores by hand.
- The browser page runs [`@relate/relate-wasm`](https://www.npmjs.com/package/@relate/relate-wasm)
  1.2.0 (Apache-2.0, the `license` field of its `package.json`), vendored unmodified in
  `web/vendor/relate-wasm/` with its version, checksums and how it was obtained in that folder's
  `README.md`. The npm tarball ships no licence file, so that folder also holds `LICENSE` and
  `THIRDPARTY-NOTICES.md` copied from the upstream repository at its `v1.2.0` tag. No CDN, no bundler and no other JavaScript
  dependency; the page makes requests only to its own origin.
- All levels in `levels/` and `levels-broken/` were written for this project; the benchmark
  levels are generated by `src/softlock/gen.py`. `other-m-sector-3` is a reconstruction of the
  bug described on Nintendo's public support page (linked in the level file); it uses only room
  names and the order of actions from that page, no game data, art or code. Metroid is a
  trademark of Nintendo; this project is not affiliated with Nintendo.

## License

MIT, see [LICENSE](LICENSE).
