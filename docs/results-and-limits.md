# Measured result and limits

Back to the [README](../README.md).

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
  make the tab unresponsive during `Check level`; a move of the shipped levels is fatal in at most
  11 situations.
- Browsers the page was tested in (headless, with `node web/tests/smoke.mjs`, on Windows 11,
  1 December 2026): Chrome and Edge only. The other browsers were not tested here.

  | Browser | Version | Result |
  |---|---|---|
  | Chrome | 158.0.8127.88 | pass (also under the sub-path `/softlock/`) |
  | Edge | 158.0.4370.45 | pass (also under the sub-path `/softlock/`) |
  | Firefox | not installed | not tested |
  | Safari | not available on Windows | not tested |

- Only level logic: rooms, items, flags, doors, actions. No physics, movement skill, combat,
  timers, randomness or enemies. A softlock that depends on any of these is out of scope.
- The number of states grows quickly with items and flags. The default cap is 20000 states
  (`--max-states` changes it); past the cap the verdict is `INCOMPLETE`, exit code 2, and no
  claim about softlocks is made. A level with exactly 20000 states (four item stacks in one
  room) is checked end to end in 23 s (1 December; 13 s without the links from situations to items, flags and
  doors, which came that day). A softlocked 18954-state level with 6561 fatal moves took about 36 s before them.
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
