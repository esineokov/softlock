# Benchmark: winning-playthrough check vs SoftLock

200 generated levels (seeds 1..200), 0 incomplete.
The levels are synthetic: random room maps with consumable keys, not real game levels.

## Main comparison

| Check | Says "level is fine" | Of those, softlocked |
|---|---|---|
| A winning playthrough exists | 155 of 200 | 34 |

155 levels have a winning playthrough, yet 34 of them hold a softlock that the winning-playthrough check does not report.
SoftLock finds a trap state in each of those 34 levels, and calls 121 levels fine.

## Cross-check

SoftLock's Cypher verdict and trap count equal an independent pure-Python search (reverse BFS over the same expanded state graph) on 200 of 200 levels.

## Trivial baseline (not evidence)

A check that only asks whether the goal room is reachable on the room map, ignoring all conditions, says "fine" for 200 of 200 levels, and 79 of those are softlocked or unbeatable. This passes every level by construction of the generator: the map is always a connected tree walkable both ways, so the goal room is always reachable. It says nothing about how good a map check is.

## Raw counts

| Line | Count |
|---|---|
| levels | 200 |
| incomplete | 0 |
| map_says_ok | 200 |
| winnable_says_ok | 155 |
| softlock_ok | 121 |
| missed_by_map | 79 |
| missed_by_winnable | 34 |
| cross_check_agree | 200 |

- Reproduce: `softlock bench --count 200 --seed 1 --out bench/results.md`
- softlock 0.1.0, relate-db 1.2.0
- Date: 2026-11-24
- Run time: 3.7 s (wall clock, measurement only, without writing this file)
- State cap per level: 5000
