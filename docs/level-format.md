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
