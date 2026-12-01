# Tiled pilot with Sandstorm Quest

We checked one gate from the independently developed Sandstorm Quest. The game uses a key tile to open all
lock tiles with the matching name. We used the game's `tutorial3.json` Tiled export at commit `979801f`.
[Tiled export](https://github.com/sandstorm/sandstorm-quest/blob/979801feab701488e4009026379142b3684cb520/assets/tutorial3.json) · [Pickup code](https://github.com/sandstorm/sandstorm-quest/blob/979801feab701488e4009026379142b3684cb520/src/dynamicsHandling.js) · [MIT license](https://github.com/sandstorm/sandstorm-quest/blob/979801feab701488e4009026379142b3684cb520/LICENSE)

SoftLock reported `no rooms` on a byte-for-byte copy of the Tiled export with a `.tmj` extension. Sandstorm Quest encodes these rules in tile properties. SoftLock reads typed objects. We selected the approach and far side of the gate as two rooms, then added four objects for the start, goal, gate crossing and key pickup. The [example script](../examples/sandstorm_overlay.py) reads the matching key and gate tiles and checks that the gate meets the ceiling and floor.

| Key placement | SoftLock | Game runtime |
| --- | --- | --- |
| Original, on the approach side at tile (9,19) | `OK`, 3 states. Pick up the key and cross the gate. | The pickup removes the key and disables collision on all four gate tiles. |
| Deliberately moved to (14,19), across the gate | `UNBEATABLE`, 1 state, exit 1. The key is unreachable in the model. | At the original pickup position, all four tiles still collide and the key remains across the gate. |

The runtime probe loaded the game in headless Chrome with Phaser 3.15.1. It placed the player sprite at the test position before calling the game's pickup handler. The probe covered one gate and an introduced regression. Full traversal and an independent designer session are untested.

Each CLI check took under a second on one Windows machine, including CLI startup. That timing excludes interpreting the original tile properties, choosing the six objects and installing dependencies.

## Reproduce the SoftLock check

With SoftLock installed, run these commands from its repository root. The script writes two standalone object-only TMJ files.

```text
git clone https://github.com/sandstorm/sandstorm-quest.git sandstorm
git -C sandstorm checkout --detach 979801feab701488e4009026379142b3684cb520
python examples/sandstorm_overlay.py sandstorm/assets/tutorial3.json sandstorm-results
softlock check sandstorm-results/rusty-gate-stock.tmj
softlock check sandstorm-results/rusty-gate-moved.tmj
```
