# Level format

Back to the [README](../README.md).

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

`title` (up to 60 characters), `about` (up to 200, one sentence for the player) and `source` (an
`https://` URL, up to 300) are optional one-line texts for people. The browser page shows them;
they change no state, no store and no check. Quote a text that holds `: ` or ` #`, as YAML asks:
`title: "Metroid: Other M, Sector 3"`.

`inventory` (optional) lists the items the player carries from the start; repeat a name for
more than one. They lie in no room and are never taken, so the player cannot leave them behind,
and `requires` and `consumes` may name an item that exists only there:

```yaml
inventory: [key, key]
exits: [{from: hall, to: vault, requires: key >= 2, consumes: key}]
```

## A level drawn in Tiled

A map of the [Tiled](https://www.mapeditor.org/) editor saved as JSON (`.tmj`) is a level file too: every command
that takes a `.yaml` level takes a `.tmj`, `softlock web` included, and a folder may hold both kinds. Nothing is converted; the
map stays the source. Tile layers and other objects are ignored, hidden layers are not. SoftLock reads objects by their class:

| Class | Draw | Custom properties |
|---|---|---|
| `room` | a named rectangle | |
| `exit` | a line that starts in one room and ends in another; two-way unless `one_way` | `requires`, `consumes`, `sets`, `door` (string), `one_way` (bool) |
| `item` | a named point, rectangle or tile in a room | `count` (int) |
| `action` | a named point in a room | `requires`, `consumes`, `sets` |
| `start`, `goal` | a point in a room | `goal`: `requires` |

A list is written with commas (`consumes`: `key, gem`). Spaces in names become `_`. The map itself may have the properties `title`, `about`,
`source` and `inventory`. An unknown property of these objects, or one of another type, is an error, so a typo does not open a
door. An object made from a template is refused (detach it), and a class given only to the tile of a tileset is an error if
the tileset is in the map; in an external tileset it is not seen, so give the object itself the class.
Rooms must not overlap where something stands, and rotated objects and other orientations are refused.

`levels-extra/one-key-two-doors.tmj` is the example of the README as a map; a test requires that it is the same level.
The reader follows the [JSON map format](https://doc.mapeditor.org/en/stable/reference/json-map-format/) of Tiled 1.12
(and 1.9, which wrote `class` for `type`). It was tested on maps written by hand after that page, not on maps of real projects.
