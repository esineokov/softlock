# SoftLock

SoftLock reads a game level (rooms, items, locked doors, switches; YAML or a Tiled map), builds every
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

[Play the browser demo](https://esineokov.github.io/softlock/) or run `softlock serve` locally.
Open the cellar, press **Check level**, then **Apply fix and replay**. Relate in WebAssembly
checks the second key and replays the cellar route to the garden ([details](docs/commands.md#play-it-in-the-browser)).

![The page after Play it on one-key-two-doors](docs/page-one-key-two-doors.png)

## Try it

Python 3.12 or newer, no server, no account. SoftLock uses no LLM, so no API key is needed.

```
git clone https://github.com/esineokov/softlock
cd softlock
python -m venv .venv            # Linux or macOS: python3 -m venv .venv
.venv\Scripts\activate          # Linux or macOS: source .venv/bin/activate
pip install -e .
softlock check levels-broken     # seven broken levels, every fatal move explained
softlock serve                   # the same check in the browser, http://127.0.0.1:8000/
```

`check` exits with 1 on purpose: the levels are broken. Expected output: [docs/commands.md](docs/commands.md).

## Case studies

**Zork I (1980), by the rules in its source code**, public under MIT since 2025. Only the thief can open the
jewelled egg unharmed. Kill him before he has it, and the game can never be finished; it does not say so.
The rule is in the code; that it loses the game, the shortest way into it and one fix are what SoftLock works out. It
also reports one such move in each of two other parts of the game. The levels are written from the game's rules.
A test compares every passage with the game's own table of 110 rooms. Levels `zork-1-*`; what is modelled, assumed and
left out, and who else describes these traps: [docs/case-zork.md](docs/case-zork.md).

**Metroid: Other M (2010).** Nintendo documented the sequence that could leave a door locked. The SoftLock level
reconstructs that sequence from the published description. [Case study](docs/case-other-m.md)

**Sandstorm Quest.** A Tiled pilot checked one rusty gate and caught a deliberately misplaced key. [Case study](docs/case-sandstorm.md)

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

Who it helps, by kind of trap. All cases are public. SoftLock was run on rules taken from the code of Zork I;
it was **not** run on the other games, where the last column only names the same kind of rule:

| Public case | Kind of trap | In SoftLock |
|---|---|---|
| Zork I, the egg and the thief | two ordinary steps in the wrong order | action with `not thief_dead` (`zork-1-egg`) |
| [Metroid: Other M](https://en-americas-support.nintendo.com/app/answers/detail/a_id/2921), Sector 3 door | steps done in an unforeseen order | flag and `not` in `requires` (`other-m-sector-3`) |
| [Hollow Knight: Silksong](https://store.steampowered.com/news/externalpost/steam_community_announcements/1813041031353886), 14 Oct 2025, Grand Gate | area visited before all switches were on | flags and `sets` |
| [Animal Well](https://store.steampowered.com/news/externalpost/steam_community_announcements/6890025005350641740), 14 Jun 2024, fallen stalactite | cut off from an item you need | one-way exit and an item (`the-well`) |

It does not replace playtesting or test bots. Of 56 softlock fixes found in the public patch notes of five
metroidvanias, 17 name a gate, an item, an order of steps or a place with no way out (a script may still be behind it),
13 do not say enough, and 26 name another cause, such as physics, input or loading, which SoftLock does not see. All
56, with links and how they were rated: [docs/patch-notes.md](docs/patch-notes.md).
The level is also written a second time, as YAML, and can drift from the game, unless rooms, exits and their rules are kept
as objects of its Tiled map, which is read as it is ([how](docs/level-format.md#a-level-drawn-in-tiled)).

## How it uses Relate

- **Mode:** directory, with the JSON snapshot codec; one store per level, committed in `stores/`.
  The browser page uses an in-memory Relate database (WebAssembly) filled from the same levels.
- **Why this mode:** a verdict stays inspectable next to the level it is about. Anyone can open the
  store read-only (Python as installed here; CLI or MCP 1.2.0 to 1.4.0, newer: [Setup and run](#setup-and-run)) and re-run the query behind a verdict.
- **What the graph models:** the level (rooms, exits, items, flags, goal) and every situation the player can reach, joined
  by moves, and tied to the level by the room, the items held, the flags set and the doors opened.

**Why a graph database:** a trap is not a wrong value, it is a missing path. The question is whether
a path to the goal exists, of any length and with loops; Cypher asks it in one statement and can
return the path itself. Compared with SQL, and what SQL does better: [docs/why-a-graph.md](docs/why-a-graph.md).
A fatal move, copied from the code (a test fails if they diverge):

```cypher
MATCH (a:State)-[m:MOVE]->(b:State)
WHERE EXISTS { MATCH ANY SHORTEST (a)-[:MOVE]->*(:State {goal: true}) }
  AND NOT EXISTS { MATCH ANY SHORTEST (b)-[:MOVE]->*(:State {goal: true}) }
RETURN a.id AS src, b.id AS dst, m.label AS label ORDER BY src, label
```

Python expands the level into states and moves and draws no conclusions; every conclusion is a
Cypher query. The verdict uses the same definition over marks, which is faster on big graphs: Cypher
marks every state that can still reach the goal (`winnable`), one step back at a time.
Ask the stored graph yourself (without a question, `softlock query LEVEL` prints four to try). The egg in hand, the thief
dead: how much of the level is still open to a player who has already lost? All 16 of its rooms:

```
$ softlock query stores/levels-broken/zork-1-egg "MATCH (t:State)-[:HOLDS]->(:ItemKind {name: 'egg'}) WHERE t.winnable IS NULL MATCH (t)-[:IN]->(r:Room) RETURN count(DISTINCT t) AS lost_situations, count(DISTINCT r) AS rooms"
lost_situations: 16
rooms: 16

1 row
```

The reason joins the two graphs: which spent item or changed flag is still needed by a door that a winning path uses.
All queries, the schema, and how to re-run a verdict without SoftLock: [docs/relate.md](docs/relate.md).

Relate features used, and where to see them:

- Directory store, JSON codec, read-only open, indexes: `stores/`, `src/softlock/store.py`
- Embedded Python API, in memory for a check and on disk for a store: `src/softlock/store.py`
- Cypher: `EXISTS` subqueries, `shortestPath`, `SHORTEST k`: `src/softlock/checks.py`
- WebAssembly build, the same query text in the browser: `web/engine.js`, `web/queries.js`
- CLI (v1.2.0 to v1.4.0), and MCP over stdio, on a committed store, read-only: [docs/relate.md](docs/relate.md#repeat-any-conclusion-by-hand), `examples/mcp.json`

## Setup and run

Python 3.12 or newer. No server, no account, no keys; SoftLock makes no network calls (installing the
dependencies from PyPI does). Relate: `relate-db` 1.2.0, pinned in `pyproject.toml`; every command, number and
committed store here comes from it. Relate 1.5.0 and newer (1.6.0 is current) refuse a read-only open of these
stores: copy the store folder and open the copy once without read-only ([checked with 1.6.0](docs/relate.md#repeat-any-conclusion-by-hand)).

```
pip install -e ".[dev]"          # after the first three commands of "Try it"
softlock check levels --verify-store
softlock build levels
pytest -q                       # about 5 minutes
```

To opt out of any Relate usage metrics, set `DO_NOT_TRACK=1` and `RELATE_TELEMETRY=0` (the CI workflow does).

Exit codes: `0` clean, `1` a level has a softlock or cannot be won, `2` `INCOMPLETE` or a
failure (bad YAML, stale store). With `--expect FILE`, findings that match the file do not fail the run; any mismatch exits with `1`.

Expected output of each command: [docs/commands.md](docs/commands.md). What else there is:

| Command | What it does |
|---|---|
| [`softlock serve`](docs/commands.md#play-it-in-the-browser) | Play a level in the browser; `Check level` runs the same queries in Relate's WebAssembly build. |
| [`softlock solve LEVEL`](docs/commands.md#walkthroughs-and-explanations) | Walkthroughs, shortest first. |
| [`softlock explain LEVEL`](docs/commands.md#walkthroughs-and-explanations) | The report of `check` plus every trap state. |
| [`softlock picture LEVEL -o FILE.html`](docs/commands.md#picture-of-the-graphs) | Room map and state graph in one HTML file. |
| [`softlock bisect LEVEL`](docs/commands.md#which-commit-broke-the-level) | The commit that broke a level tracked by git (a hint to confirm). |
| [`softlock suggest LEVEL`](docs/commands.md#single-edit-suggestions) | Single edits after which no softlock is reported, each re-checked; often there is none. |
| [`softlock query LEVEL`](docs/commands.md#ask-the-graph) | One Cypher question to the graph of a level or to a committed store. |
| [Relate MCP, read-only](docs/commands.md#ask-an-agent-mcp) | An agent queries a committed store; example in `examples/mcp.json`. |
| [GitHub Actions](docs/commands.md#checking-every-change) | A level edit that introduces a softlock fails the build; usable as an action from another repository. |

## Where the data lives

| Path | What |
|---|---|
| `levels/` | Levels that must be clean (`OK`). |
| `levels-broken/` | Deliberately broken versions, plus `expected.yaml` with the verdict and fatal moves checked by hand. |
| `levels-extra/` | Illustrative levels used in the docs (for example the slow `solve` case); of them CI checks only the Tiled map, and they have no committed stores. |
| `stores/levels/`, `stores/levels-broken/` | One Relate store per level, built by `softlock build`. |
| `web/` | The browser page. `web/data/` is derived from `levels/` and `levels-broken/` by `softlock web` and checked in CI by `softlock web --check`; `web/queries.js` is generated from the Python query constants. Neither is edited by hand. |
| `web/vendor/relate-wasm/` | Relate for WebAssembly, vendored unmodified (see the disclosure below). |
| `bench/` | `results.md`: the measured result below; `sql_compare.py`: the same questions in Cypher and SQL; `zork_rooms.py`: the room table of Zork I. |

The YAML files are the source of truth; a store is derived data, rebuilt by `softlock build <folder>`.
How to write a level: [docs/level-format.md](docs/level-format.md).

## Measured result

On 200 generated (synthetic) levels, 155 have a winning playthrough, and 30 of those still contain
a softlock that a "winning playthrough exists" check does not report. SoftLock's Cypher verdict
equals an independent Python search on 200 of 200, which validates the conclusions but not the
state expansion. Table, command and caveats: [docs/results-and-limits.md](docs/results-and-limits.md).

## Limits

- Level logic only: no physics, movement skill, combat, timers, randomness or enemies.
- Past the state cap (20000 by default) the verdict is `INCOMPLETE` and no claim is made.
- The check is only as good as the YAML; if it differs from the game, so does the verdict.
- The page loads levels of up to 2,000 states and was tested in Chrome and Edge only.

All limits, with timings: [docs/results-and-limits.md](docs/results-and-limits.md#limits).

## Prior work

Softlock detection is not a new idea: Mawhorter and Smith checked Super Metroid (FDG 2021), and
Cooper and Bazzaz generated levels with and without softlocks (FDG 2025). Links, and what is
specific to SoftLock: [docs/prior-work.md](docs/prior-work.md).

## AI and third-party disclosure

- Earlier code: none. The project was started during the contest period (first commit on 24 November
  2026), and no code written before 11 November 2026 was reused. Open-source components are listed below.
- The code and this README were written with two coding agents, Claude Code (Anthropic) and Codex
  (OpenAI), under the direction of the author.
- Libraries: [`relate-db`](https://pypi.org/project/relate-db/) 1.2.0 (Apache-2.0), the
  embedded graph database; [`pyyaml`](https://pyyaml.org/) (MIT) to read levels;
  [`pytest`](https://pytest.org/) (MIT) for tests. The Relate CLI (Apache-2.0) was used once to
  create the empty JSON-codec store template; it is optional and only needed to query the
  stores by hand.
- The browser page runs [`@relate/relate-wasm`](https://www.npmjs.com/package/@relate/relate-wasm)
  1.2.0 (Apache-2.0, the `license` field of its `package.json`), vendored unmodified in
  `web/vendor/relate-wasm/` with its version, checksums and how it was obtained in that folder's
  `README.md`; `LICENSE` and `THIRDPARTY-NOTICES.md` there come from the upstream `v1.2.0` tag (the
  npm tarball has none). No CDN, bundler or other JavaScript dependency; requests go only to the page's own origin.
- All levels in `levels/` and `levels-broken/` were written for this project; the benchmark
  levels are generated by `src/softlock/gen.py`. `zork-1-*` and `tests/data/zork1-rooms.json` are derived from the
  source of Zork I (MIT, Copyright (c) 2025 Microsoft, licence in `tests/data/zork1-LICENSE.txt`); no text of
  the game is used. `other-m-sector-3` uses only room names and the order of actions from Nintendo's support
  page. Zork and Metroid are trademarks of their owners; this project is not affiliated with them.

## License

MIT, see [LICENSE](LICENSE).
