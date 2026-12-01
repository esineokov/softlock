# Case study: Zork I, from its own source code

Back to the [README](../README.md).

Zork I (Infocom, 1980) is one of the best-known text adventures, and it can be made unwinnable without
a word of warning. Its [source code](https://github.com/historicalsource/zork1/tree/97b7b3d68c075dd9af7da499c3e9690ada3471fd)
has been [public under the MIT license](https://opensource.microsoft.com/blog/2025/11/20/preserving-code-that-shaped-generations-zork-i-ii-and-iii-go-open-source/)
since November 2025. Three parts of it are levels here, and `softlock check levels-broken` finds in each of
them the one move players' guides warn about:

| Level | Fatal move found | Why, as printed | Where it is written elsewhere |
|---|---|---|---|
| `zork-1-egg`, 188 states | `kill_the_thief` before he has the egg | flag `thief_dead` is now set, but `give_the_egg_to_the_thief` needs it unset | Infocom's own [InvisiClues](https://dfabulich.github.io/infocom-hints-html/zork-i-the-great-underground-empire.html): only the thief can open the egg; Jason Dyer, [The Death of a Thief](https://bluerenga.blog/2018/07/18/zork-i-the-death-of-a-thief/): after that "you will not be able to win the game" |
| `zork-1-dam`, 684 states | `wait_while_the_water_rises` without both tools | flag `room_full_of_water` is now set, but `dam_lobby->maintenance_room` needs it unset | only in the code: [1actions.zil, line 1343](https://github.com/historicalsource/zork1/blob/97b7b3d68c075dd9af7da499c3e9690ada3471fd/1actions.zil#L1343) |
| `zork-1-hades`, 322 states | `light_the_candles_with_the_torch` | candles is spent, but `light_the_candles_with_a_match` still needs it | a [walkthrough](https://www.gameboomers.com/wtcheats/pcZz/Zork1.htm) that warns not to use the torch |

The egg is the one to look at. Inside it is a golden canary, one of the treasures needed for 350 points, and
only 350 points open the end of the game. The player can open the egg only by breaking it. The thief opens
it unharmed, so it has to be given to him, and then he has to be killed to get it back. Both steps are
ordinary; in the other order the game goes on as if nothing had happened.

```
$ softlock check levels-broken/zork-1-egg.yaml
zork-1-egg: SOFTLOCK  (188 states, 32 trap states, 2 fatal moves)

Fatal move: do kill_the_thief  (fatal in 2 different situations; the shortest is shown)
  how to get there: go west_of_house->north_of_house, go north_of_house->behind_house, go behind_house->kitchen, go kitchen->living_room, take sword in living_room, go living_room->cellar, go cellar->troll_room, do kill_the_troll, go troll_room->maze, go maze->cyclops_room, do scare_the_cyclops, go cyclops_room->treasure_room
  why: flag 'thief_dead' is now set, but give_the_egg_to_the_thief needs it unset
```

`levels/zork-1-egg.yaml` is the same level with one rule changed (the thief cannot be beaten before he has
the egg): `OK`, 156 states.

## How close the levels are to the game

- Every rule in the level files names the lines of the source it comes from. The rules were read and written
  down by hand; there is no importer for the game's language.
- The map is checked by a test. `tests/data/zork1-rooms.json` is the game's own room table (110 rooms, 315
  exits), read out of `1dungeon.zil` by `bench/zork_rooms.py`. `tests/test_zork.py` requires that every passage
  of a level is a passage of the game with the same direction, that it is conditional exactly when the game's is,
  and that every passage between two rooms of a level that is left out is listed with a reason.
- Two rooms stand for groups: `maze` (the fifteen maze rooms, its dead ends and the grating room) and `coal_mine` (from the mine entrance to the
  drafty room). The test checks that each group is connected.

## What is left out

- Most of the game. Each level has only the rooms and objects its question is about, so a trap that needs
  something outside the level is not found. The three traps above are not undone by anything outside: the
  thief stays dead, the room stays full of water, and there is no second pair of candles.
- Darkness, fights and chance (the thief also steals), timers (the candles burn down, the leak takes a dozen turns or so), the
  carrying limit, and ways to break the egg by force. These add ways to lose, not ways back.
- The levels say what the rules of the game allow. They were not compared with a running copy of the game.

Zork is a trademark of its owner, and the MIT license does not cover trademarks; this project is not affiliated
with Infocom, Activision or Microsoft. No text or picture of the game is used.
