# Commands

Back to the [README](../README.md).

## Setup and expected output

Python 3.12. No server, no account, no keys; SoftLock makes no network calls (installing the
dependencies from PyPI does).

```
git clone https://github.com/esineokov/softlock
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

Seven levels that are broken on purpose (exit code 1):

```
$ softlock check levels-broken
one-key-two-doors: SOFTLOCK  (5 states, 2 trap states, 1 fatal move)

Fatal move: open kitchen->cellar
  how to get there: take key in kitchen
  why: key is spent, but kitchen->garden still needs it

other-m-sector-3: SOFTLOCK  (35 states, 15 trap states, 1 fatal move)

Fatal move: go next_room->ice_beam_room#2
  how to get there: go lava_area->ice_beam_room, do battle_space_pirates, go ice_beam_room->next_room, go next_room->enemy_room, do defeat_enemies, go enemy_room->next_room
  why: flag 'basement_door_stuck' is now set, but refinery_basement->past_red_door needs it unset

the-manor: SOFTLOCK  (119 states, 35 trap states, 1 fatal move in 6 situations)

Fatal move: open hall->cellar  (fatal in 6 different situations; the shortest is shown)
  how to get there: take key in hall
  why: key is spent, but hall->study still needs it; key is spent, but library->gallery still needs it

the-well: SOFTLOCK  (11 states, 2 trap states, 1 fatal move)

Fatal move: go yard->well_bottom
  how to get there: from the start
  why: no way back from well_bottom

zork-1-dam: SOFTLOCK  (684 states, 113 trap states, 1 fatal move in 11 situations)

Fatal move: do wait_while_the_water_rises  (fatal in 11 different situations; the shortest is shown)
  how to get there: go dam->dam_lobby, go dam_lobby->maintenance_room, do press_the_blue_button, go maintenance_room->dam_lobby
  why: flag 'room_full_of_water' is now set, but dam_lobby->maintenance_room needs it unset

zork-1-egg: SOFTLOCK  (188 states, 32 trap states, 1 fatal move in 2 situations)

Fatal move: do kill_the_thief  (fatal in 2 different situations; the shortest is shown)
  how to get there: go west_of_house->north_of_house, go north_of_house->behind_house, go behind_house->kitchen, go kitchen->living_room, take sword in living_room, go living_room->cellar, go cellar->troll_room, do kill_the_troll, go troll_room->maze, go maze->cyclops_room, do scare_the_cyclops, go cyclops_room->treasure_room
  why: flag 'thief_dead' is now set, but give_the_egg_to_the_thief needs it unset

zork-1-hades: SOFTLOCK  (322 states, 20 trap states, 1 fatal move in 2 situations)

Fatal move: do light_the_candles_with_the_torch  (fatal in 2 different situations; the shortest is shown)
  how to get there: go round_room->engravings_cave, go engravings_cave->dome_room, go dome_room->torch_room, take torch in torch_room, go torch_room->temple, take bell in temple, go temple->altar, take candles in altar, go altar->cave, go cave->entrance_to_hades, do ring_the_bell
  why: candles is spent, but light_the_candles_with_a_match still needs it
```

The same levels with the trap removed. `--verify-store` also fails if a committed store differs from a fresh
build (exit code 0 here):

```
$ softlock check levels --verify-store
one-key-two-doors: OK  (10 states, no softlocks)

Shortest walkthrough (2 moves): take key in kitchen, open kitchen->garden

other-m-sector-3: OK  (18 states, no softlocks)

Shortest walkthrough (9 moves): go lava_area->ice_beam_room, do battle_space_pirates, go ice_beam_room->next_room, go next_room->enemy_room, do defeat_enemies, go enemy_room->refinery_top, do defeat_crustacean_bosses, go refinery_top->refinery_basement, go refinery_basement->past_red_door

the-manor: OK  (353 states, no softlocks)

Shortest walkthrough (9 moves): take key in hall, open hall->study, do pull_lever, go study->hall, go hall->library, take key in library, open library->gallery, go gallery->balcony, go balcony->garden

the-well: OK  (25 states, no softlocks)

Shortest walkthrough (5 moves): go yard->well_bottom, take rope in well_bottom, take gem in well_bottom, go well_bottom->yard, go yard->gate

zork-1-dam: OK  (468 states, no softlocks)

Shortest walkthrough (24 moves): go dam->dam_lobby, go dam_lobby->maintenance_room, do press_the_yellow_button, take wrench in maintenance_room, take screwdriver in maintenance_room, go maintenance_room->dam_lobby, go dam_lobby->dam, do turn_the_bolt, go dam->reservoir_south, go reservoir_south->reservoir, take trunk in reservoir, go reservoir->reservoir_north, go reservoir_north->atlantis_room, go atlantis_room->cave, go cave->mirror_room, go mirror_room->cold_passage, go cold_passage->slide_room, go slide_room->coal_mine, take coal in coal_mine, go coal_mine->machine_room, do run_the_machine_on_the_coal, go machine_room->coal_mine, go coal_mine->slide_room, go slide_room->cellar

zork-1-egg: OK  (156 states, no softlocks)

Shortest walkthrough (23 moves): go west_of_house->north_of_house, go north_of_house->forest_path, go forest_path->up_a_tree, take egg in up_a_tree, go up_a_tree->forest_path, go forest_path->north_of_house, go north_of_house->behind_house, go behind_house->kitchen, go kitchen->living_room, take sword in living_room, go living_room->cellar, go cellar->troll_room, do kill_the_troll, go troll_room->maze, go maze->cyclops_room, do scare_the_cyclops, go cyclops_room->treasure_room, do give_the_egg_to_the_thief, do kill_the_thief, do take_the_canary, go treasure_room->cyclops_room, go cyclops_room->strange_passage, go strange_passage->living_room

zork-1-hades: OK  (302 states, no softlocks)

Shortest walkthrough (14 moves): go round_room->engravings_cave, go engravings_cave->dome_room, go dome_room->torch_room, go torch_room->temple, take bell in temple, go temple->altar, take candles in altar, take book in altar, go altar->cave, go cave->entrance_to_hades, do ring_the_bell, do light_the_candles_with_a_match, do read_the_book, go entrance_to_hades->land_of_the_dead
```

`softlock build levels` rewrites the stores:

```
built one-key-two-doors: 10 states -> stores\levels\one-key-two-doors
built other-m-sector-3: 18 states -> stores\levels\other-m-sector-3
built the-manor: 353 states -> stores\levels\the-manor
built the-well: 25 states -> stores\levels\the-well
built zork-1-dam: 468 states -> stores\levels\zork-1-dam
built zork-1-egg: 156 states -> stores\levels\zork-1-egg
built zork-1-hades: 302 states -> stores\levels\zork-1-hades
```

Exit codes: `0` clean, `1` a level has a softlock or cannot be won, `2` `INCOMPLETE` or a
failure (bad YAML, stale store). With `--expect FILE`, findings that match the file do not fail
the run; any mismatch exits with `1`.

## Play it in the browser

```
$ softlock serve
serving web at http://127.0.0.1:8000/ (Ctrl-C to stop)
```

Open the printed address. Nothing is installed in the browser and no server logic runs: `softlock
serve` only hands out the files of `web/`, and Relate itself runs inside the page as WebAssembly.
The level is shown as a small dungeon seen from above: stone rooms joined by corridors, doors
with a sign for what they need, a portcullis for a flag, items on the floor, a lever, a drop
(chevrons) where a passage goes one way only, and a hooded traveller with a lantern who walks
where you send him. All of it is original inline SVG drawn for this project (no images, sprites
or fonts are loaded). Under the dungeon stands the graph of every situation the player can reach,
one mark per state, a column per number of moves from the start; it follows the game, and a click on
a mark (or the arrow keys and Enter) takes the game there along a shortest path. The rooms are laid out on a grid from the positions in the level file
(a map of more than six columns is folded, so a long level stays on the stage), and
one corridor is drawn for each of the level's passages; this drawing step finds nothing out
about the level. You play with the mouse or the keyboard (click a lit passage, an item or the
lever on the map, or a move in the list; `Undo`, `Restart`; pick a level and its version "with
the trap" or "fixed"). Nothing is shown about traps until you press `Check level` (or `Ask`): then the verdict
appears with the query that found it, and the graph lights up from the goal backwards: circles for
states that can still win, red diamonds for traps, a thick red line for a fatal move. On the map, rooms
that are always a trap fill with red mist, a warning sign marks a fatal move, and walking into a trap
turns the room red, with the words "You are stuck" under the scene (`Play it` replays the way into
the trap). In **One key, two doors**, `Apply fix and replay` loads the version with a second key
in the kitchen, checks it in Relate and opens the cellar first again before continuing to the garden.
`Show walkthrough` gives a way to win.
`Random level` loads one of 30 generated levels, never the one already shown
(15 with a softlock and 15 without); a generated level has a single version. The 30 levels come from the
same seeded generator as the benchmark and are chosen at export time by Python, but the page learns
nothing from that choice: whether a level has a trap is found in the browser by Relate when you press
`Check level`. `Ask the graph your own question`, under the graph, runs a Cypher query typed there (four examples).
It is asked of a copy of the level's graph in a worker, so it can neither stop the page nor change what the page shows; after
10 s without an answer it is stopped, and a query with `CREATE`, `SET`, `DELETE` and the like is refused. Its lines for "there is
a path to the goal" and "there is none" wear the colours of the graph. The rows stand in a table; the paths and the
situations in the answer are lit on the graph. The list "Queries run by Relate in this tab" shows every Cypher query that
produced what is on screen, with its text. The screenshot near the top of the [README](../README.md) shows
the page after `Play it` on `one-key-two-doors`.

## Walkthroughs and explanations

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

## Picture of the graphs

`softlock picture LEVEL -o FILE.html` writes one standalone HTML file: no JavaScript, no external
resources, inline CSS and inline SVG. It follows the light or dark theme of the system and prints in
the light one.

- The head: the verdict, one sentence that says what it means, and under it what `softlock check`
  prints (each different fatal move with the shortest way to it and the reason, or the shortest
  walkthrough, and the warnings).
- The room map: the start room has a thick border and the goal room a double gold one, both with their
  name above; the text at an arrow is what the exit requires.
- The state graph: the column of a state is its distance from the start in moves, the order inside a
  column is chosen so that fewer lines cross. A circle (green) can still reach the goal, a square
  (red) is a trap, a star (gold) is the goal, the start has a ring, and a fatal move is a thick red
  arrow. Each different fatal move is labelled once, if there is a free place for the label; the other
  arrows have their text in the tooltip.
- The table of states: the graph as text, one row for each drawn state with its room, items, flags,
  class and moves. Hover over a state for the same facts, or select it (click, tap, or Tab and Enter)
  to go to its row; the number in the row leads back to the state.

The graphs of the four small levels fit a window about 1280 px wide (those of Zork I are wider, and `zork-1-dam` is
over the limit below); on a narrower screen a
picture shrinks until its text is 9 px and then scrolls in its box. The verdict and the classes come
from the same queries as `softlock check` (`Q_TRAPS`, `Q_FATAL_MOVES`); the drawing only does the
layout. Above 400 states the state graph and the table are left out and the file says
`state graph too large to draw (N states)`. An `INCOMPLETE` level gets a banner, and its states are
dashed circles without a class. The exit code is 0 whenever the file was written, whatever the verdict.

```
softlock picture levels-broken/one-key-two-doors.yaml -o docs/one-key-two-doors.html
```

The result: [docs/one-key-two-doors.html](one-key-two-doors.html) (screenshot below).

![Report of one-key-two-doors: verdict, fatal move, room map, state graph and table of states](one-key-two-doors.png)

## Ask an agent (MCP)

`examples/mcp.json` is an example MCP server entry (`softlock-level`) for an AI agent that
speaks the Model Context Protocol. It starts the Relate CLI with `relate serve --mcp stdio --read-only`
on the committed store `stores/levels-broken/one-key-two-doors`. The agent gets two tools,
`get_schema` and `read_cypher`, and can only read: a write query is rejected. The `relate` CLI is a
separate download from the [Relate releases](https://github.com/relatedb/relate/releases); it must
be on your `PATH`, and the config is meant to be used from the repository root. [docs/agent-questions.md](agent-questions.md) lists four questions (why
a state is a trap, which move is fatal, what else needs the spent item, how many states are still
winnable), each with the Cypher an agent would run and the rows the store returns. The server was
checked by hand over stdio with Relate 1.2.0 and these queries; no particular AI client has been tested.
Use a Relate CLI from v1.2.0 to v1.4.0: 1.5.0 refuses a read-only open of the committed stores
([why](relate.md#repeat-any-conclusion-by-hand)).
Everything else in SoftLock works without an agent.

## Which commit broke the level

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

## Single-edit suggestions

`softlock suggest LEVEL` lists single edits after which SoftLock reports no softlocks in that level.
Which edits to try comes from the fatal moves of the original report: add one more copy of a spent item
to a room where it already lies (or to the start inventory, if it lies in no room), make a one-way exit two-way, make a door not consume the item that
a fatal move spent, or make the fatal exit or action ask for one more item or flag (an edit after which it can never be used does not count). Each candidate is applied to a copy of the level and checked again from scratch with
the same analysis as `check`; only candidates whose verdict is `OK` are listed (at most 5). The list is
ordered: item edits, then two-way edits, door edits and edits of what is asked for, each alphabetically. At most 200 re-checks are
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

For the egg of Zork I it finds the rule that `levels/zork-1-egg.yaml` has:

```
$ softlock suggest levels-broken/zork-1-egg.yaml
Single edits that remove every softlock:
1. make kill_the_thief require 'thief_has_egg'
```

## Ask the graph

`softlock query LEVEL "<Cypher>"` asks the graph of a level one question. A level file is expanded into a fresh graph in memory;
the folder of a committed store is opened read-only. Without a question it prints four to try. A path is printed as its moves.

What do stuck players still carry, and which exits not opened yet and actions with a flag still to set ask for it? The question crosses both graphs:
situation, item, exit. (A level file is asked in memory, so a query that writes changes nothing on disk.)

```
$ softlock query stores/levels-broken/the-manor "MATCH (t:State)-[:HOLDS]->(k:ItemKind)<-[n:NEEDS]-(x) WHERE (x:Exit OR x:Action) AND t.winnable IS NULL AND n.negated = false AND NOT EXISTS { MATCH (t)-[:OPENED]->(x) } AND (x:Exit OR EXISTS { MATCH (x)-[:SETS]->(f:Flag) WHERE NOT EXISTS { MATCH (t)-[:HAS]->(f) } }) WITH k.name AS item, x.id AS asker, t ORDER BY asker RETURN item, collect(DISTINCT asker) AS asked_for_by, count(DISTINCT t) AS trap_states ORDER BY item"
item: key
asked_for_by: hall->study, library->gallery
trap_states: 5

1 row
```

## Checking every change

In the repository of a game, `action.yml` makes the check one step of a workflow; a level edit that adds a trap fails it,
with the move and the reason in the log:

```yaml
- uses: actions/checkout@v4
- uses: esineokov/softlock@main
  with:
    levels: levels        # a file or a folder: YAML levels, Tiled maps (.tmj)
```

In this repository:

`.github/workflows/softlock.yml` runs on every push and pull request: install,
`softlock check levels --stores stores --verify-store` (the real levels must be clean and their
stores fresh), `softlock check levels-broken --expect levels-broken/expected.yaml` (the
broken levels must produce exactly the expected findings), the same check through `action.yml`, a check of
the Tiled map `levels-extra/one-key-two-doors.tmj`, `softlock web --check` (the data
of the page is up to date), `node --test "web/tests/*.test.mjs"` (the page's JavaScript tests,
Node 22), and `pytest -q`. A level edit that
introduces a softlock fails the `Check levels` step, with the report in the job log.

The workflow passed on GitHub Actions (`ubuntu-latest`) for `main` on 25 and 26 November and 1 December 2026. The steps for
the action and for the Tiled map were added after that. `.github/workflows/pages.yml` publishes `web/` to
GitHub Pages, but only when started by hand (`workflow_dispatch`); it builds nothing and it has
never been run.

The first version of the workflow (without those two steps) was run there too (Python 3.12, 24 November 2026):
`main` passes, including opening the committed stores that were built on Windows, and the
`demo/trap` branch, which takes the second key out of `one-key-two-doors`, fails at `Check levels` with the softlock report shown at the top of the README. The same
commands also pass locally on Windows 11.
