"""Reads a level out of a Tiled map (https://www.mapeditor.org/) saved as JSON (`.tmj`).

Only objects are read, by their class: `room` (a rectangle), `exit` (a line drawn from one room into another),
`item`, `action`, `start` and `goal` (placed inside a room). Tile layers and objects of any other class
are ignored. The result is the same data a YAML level file holds; `softlock.model` checks it as usual.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

PROPERTIES = {
    "room": set(), "item": {"count"}, "exit": {"requires", "consumes", "sets", "door", "one_way"},
    "action": {"requires", "consumes", "sets"}, "start": set(), "goal": {"requires"},
}
LISTS = ("consumes", "sets")
# Where the point an object is placed by lies in its box, by the `objectalignment` of its tileset.
ALIGNMENTS = {"unspecified": (0.0, 1.0), "topleft": (0.0, 0.0), "top": (0.5, 0.0), "topright": (1.0, 0.0), "left": (0.0, 0.5),
              "center": (0.5, 0.5), "right": (1.0, 0.5), "bottomleft": (0.0, 1.0), "bottom": (0.5, 1.0), "bottomright": (1.0, 1.0)}
FLIPS = 0xF0000000  # the high bits of a gid say how the tile is turned


class TiledError(ValueError):
    """The map cannot be read as a level."""


@dataclass(frozen=True)
class _Object:
    kind: str
    name: str
    where: str
    x: float
    y: float
    width: float
    height: float
    line: tuple[tuple[float, float], ...]
    properties: dict[str, Any] = field(default_factory=dict)

    @property
    def centre(self) -> tuple[float, float]:
        return self.x + self.width / 2, self.y + self.height / 2


def _properties(raw: Any) -> dict[str, Any]:
    return {p["name"]: p.get("value") for p in raw or [] if isinstance(p, dict) and "name" in p}


def _tile(tilesets: list[dict], gid: int) -> tuple[dict, dict]:
    """The tileset of a tile object and the tile itself, as far as the map holds them (an external tileset is only a name)."""
    gid &= ~FLIPS
    own = max((t for t in tilesets if t.get("firstgid", 1) <= gid), key=lambda t: t.get("firstgid", 1), default={})
    tile = next((t for t in own.get("tiles", []) if t.get("id") == gid - own.get("firstgid", 1)), {})
    return own, tile


def _objects(layers: list[dict], tilesets: list[dict], dx: float = 0.0, dy: float = 0.0) -> Iterator[_Object]:
    for layer in layers:
        x0, y0 = dx + float(layer.get("offsetx", 0)), dy + float(layer.get("offsety", 0))
        if layer.get("type") == "group":
            yield from _objects(layer.get("layers", []), tilesets, x0, y0)
        if layer.get("type") != "objectgroup":
            continue
        for o in layer.get("objects", []):
            if "template" in o:  # what the template says is in another file, its class and properties included
                raise TiledError(f"object {o.get('id', '?')}: made from the template {o['template']!r}; detach it, templates are not read")
            kind = str(o.get("type") or o.get("class") or "")  # Tiled 1.9 wrote `class`
            tileset, tile = _tile(tilesets, o["gid"]) if "gid" in o else ({}, {})
            if not kind and str(tile.get("type") or tile.get("class") or "") in PROPERTIES:
                raise TiledError(f"object {o.get('id', '?')}: its class is only on the tile; give the object the class as well")
            if kind not in PROPERTIES:
                continue
            name = str(o.get("name", "")).strip().replace(" ", "_")
            where = f"{kind} {name!r} (object {o.get('id', '?')})"
            if o.get("rotation"):
                raise TiledError(f"{where}: rotated objects are not supported")
            x, y = x0 + float(o.get("x", 0)), y0 + float(o.get("y", 0))
            width, height = float(o.get("width", 0)), float(o.get("height", 0))
            line = tuple((x + float(p["x"]), y + float(p["y"])) for p in o.get("polyline", []))
            if "gid" in o:  # a tile object is placed by a point of its box, the lower left corner unless the tileset says otherwise
                align = str(tileset.get("objectalignment", "unspecified"))
                if align not in ALIGNMENTS:
                    raise TiledError(f"{where}: unknown objectalignment {align!r}")
                x, y = x - ALIGNMENTS[align][0] * width, y - ALIGNMENTS[align][1] * height
            found = _properties(o.get("properties"))
            unknown = sorted(set(found) - PROPERTIES[kind])
            if unknown:
                known = ", ".join(sorted(PROPERTIES[kind])) or "none"
                raise TiledError(f"{where}: unknown property {unknown[0]!r} (known: {known})")
            for key, value in found.items():
                want = bool if key == "one_way" else int if key == "count" else str
                if not isinstance(value, want) or (want is int and isinstance(value, bool)):
                    raise TiledError(f"{where}: {key} must be a property of type {want.__name__ if want is not str else 'string'}, got {value!r}")
            yield _Object(kind, name, where, x, y, width, height, line, found)


def _spec(o: _Object) -> dict[str, Any]:
    """The properties of an object as the keys of a YAML rule; a list is written `a, b` in Tiled."""
    spec = {k: v for k, v in o.properties.items() if k not in ("count", "one_way") and v not in ("", None)}
    for key in LISTS:
        if key in spec:
            spec[key] = [part.strip() for part in str(spec[key]).split(",") if part.strip()]
    return spec


def level_data(text: str) -> dict[str, Any]:
    """The level a map holds, as the mapping `softlock.model.parse_level` takes."""
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as e:
        raise TiledError(f"cannot parse JSON: {e}") from e
    if not isinstance(doc, dict) or doc.get("type") != "map" or not isinstance(doc.get("layers"), list):
        raise TiledError("not a Tiled map: save the map as JSON (.tmj)")
    if doc.get("orientation", "orthogonal") != "orthogonal":
        raise TiledError(f"only orthogonal maps are supported, this one is {doc['orientation']}")
    objects = list(_objects(doc["layers"], [t for t in doc.get("tilesets", []) if isinstance(t, dict)]))
    rooms = [o for o in objects if o.kind == "room"]
    if not rooms:
        raise TiledError("no rooms: draw rectangles with the class `room` on an object layer")
    for o in rooms:
        if not o.name or o.width <= 0 or o.height <= 0:
            raise TiledError(f"{o.where}: a room is a named rectangle")
    if len({o.name for o in rooms}) < len(rooms):
        twice = next(o for i, o in enumerate(rooms) if o.name in {r.name for r in rooms[:i]})
        raise TiledError(f"{twice.where}: two rooms have this name")

    def room_at(point: tuple[float, float], where: str) -> str:
        x, y = point
        inside = [r.name for r in rooms if r.x <= x <= r.x + r.width and r.y <= y <= r.y + r.height]
        if len(inside) != 1:
            place = f"({x:g}, {y:g})"
            raise TiledError(f"{where}: {place} is in no room" if not inside else f"{where}: {place} is in {' and '.join(inside)}")
        return inside[0]

    data: dict[str, Any] = {"rooms": {r.name: {} for r in rooms}, "exits": [], "actions": []}
    for o in objects:
        if o.kind == "exit":
            if len(o.line) < 2:
                raise TiledError(f"{o.where}: an exit is a line from one room into another")
            src, dst = room_at(o.line[0], o.where), room_at(o.line[-1], o.where)
            if src == dst:
                raise TiledError(f"{o.where}: the line starts and ends in {src}")
            data["exits"].append({"from": src, "to": dst, "both": not o.properties.get("one_way", False), **_spec(o)})
        elif o.kind == "item":
            count = o.properties.get("count", 1)
            if count < 1:
                raise TiledError(f"{o.where}: count must be a whole number from 1, got {count!r}")
            data["rooms"][room_at(o.centre, o.where)].setdefault("items", []).extend([o.name] * count)
        elif o.kind == "action":
            data["actions"].append({"id": o.name, "room": room_at(o.centre, o.where), **_spec(o)})
        elif o.kind in ("start", "goal"):
            if o.kind in data:
                raise TiledError(f"{o.where}: there is more than one {o.kind}")
            room = room_at(o.centre, o.where)
            data[o.kind] = room if o.kind == "start" else {"room": room, **_spec(o)}
    texts = _properties(doc.get("properties"))
    for key in ("title", "about", "source"):
        if texts.get(key):
            data[key] = texts[key]
    if texts.get("inventory"):
        data["inventory"] = [part.strip() for part in str(texts["inventory"]).split(",") if part.strip()]
    return data
