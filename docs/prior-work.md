# Prior work

Back to the [README](../README.md).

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
