# Case study: Metroid: Other M, Sector 3

Back to the [README](../README.md).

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

![The page after Play it on other-m-sector-3](page-other-m-sector-3.png)
