# Benchmark: naive checks vs SoftLock

200 generated levels (seeds 1..200), 0 incomplete.
The levels are synthetic: random room maps with consumable keys, not real game levels.

| Check | Says "level is fine" | Of those, softlocked or unbeatable |
|---|---|---|
| Goal room reachable on the room map (conditions ignored) | 200 of 200 | 79 |
| A winning playthrough exists | 155 of 200 | 34 (softlocked) |
| SoftLock (no trap states) | 121 of 200 | 0 |

Main number: a winning playthrough exists in 155 levels, yet 34 of them hold a softlock that only SoftLock finds.

| Line | Count |
|---|---|
| levels | 200 |
| incomplete | 0 |
| map_says_ok | 200 |
| winnable_says_ok | 155 |
| softlock_ok | 121 |
| missed_by_map | 79 |
| missed_by_winnable | 34 |

- Reproduce: `softlock bench --count 200 --seed 1 --out bench/results.md`
- softlock 0.1.0, relate-db 1.2.0
- Date: 2026-11-24
- Run time: 3.6 s (wall clock)
- State cap per level: 5000
