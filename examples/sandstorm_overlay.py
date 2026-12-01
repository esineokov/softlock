"""Generate two asset-free SoftLock maps from Sandstorm Quest's tutorial3.json."""

import argparse
import json
from pathlib import Path


def layers_by_name(source):
    return {layer["name"]: layer for layer in source["layers"]}


def map_objects(gate_x, top, bottom, size, key):
    clear_height = (bottom - top + 1) * size
    west_center = (gate_x - 2) * size + size // 2
    east_center = (gate_x + 2) * size + size // 2
    floor_center = bottom * size + size // 2
    key_x, key_y = key
    objects = []

    def add(kind, x, y, name="", **props):
        obj = {
            "id": len(objects) + 1, "type": kind, "name": name,
            "x": x, "y": y, "width": 0, "height": 0,
        }
        objects.append(obj | props)

    def property_(name, value):
        return {"name": name, "type": "string", "value": value}

    add("room", (gate_x - 7) * size, top * size, "west_of_gate",
        width=7 * size, height=clear_height)
    add("room", (gate_x + 1) * size, top * size, "east_of_gate",
        width=3 * size, height=clear_height)
    add("start", west_center, floor_center, point=True)
    add("goal", east_center, floor_center, point=True)
    add("exit", west_center, floor_center,
        polyline=[{"x": 0, "y": 0}, {"x": east_center - west_center, "y": 0}],
        properties=[property_("requires", "rusty_gate_open")])
    add("action", (key_x + 0.5) * size, (key_y + 0.5) * size,
        "pick_up_rusty_key", point=True,
        properties=[property_("requires", "not rusty_gate_open"),
                    property_("sets", "rusty_gate_open")])
    return objects


def generate(source_file, output_dir):
    source = json.loads(source_file.read_text(encoding="utf-8"))
    layers = layers_by_name(source)
    dynamic = layers["Dynamic"]["data"]
    world = layers["World"]["data"]
    tileset, = source["tilesets"]
    properties = {
        tile["id"] + tileset["firstgid"]: {
            prop["name"]: prop["value"] for prop in tile.get("properties", [])
        }
        for tile in tileset["tiles"]
    }
    width, height, size = source["width"], source["height"], source["tilewidth"]

    def coordinate(index):
        return index % width, index // width

    def is_solid(x, y):
        return bool(properties.get(world[y * width + x], {}).get("collides"))

    key, = [
        coordinate(index) for index, gid in enumerate(dynamic)
        if properties.get(gid, {}).get("opens") == "rusty-lock"
    ]
    gate = [
        coordinate(index) for index, gid in enumerate(dynamic)
        if properties.get(gid, {}).get("name") == "rusty-lock"
        and properties[gid].get("collides")
    ]
    if not gate:
        raise ValueError("no colliding rusty gate tiles found")
    (gate_x, top), (_, bottom) = gate[0], gate[-1]
    if gate != [(gate_x, y) for y in range(top, bottom + 1)]:
        raise ValueError("the gate tiles should form one vertical column")
    if not is_solid(gate_x, top - 1) or not is_solid(gate_x, bottom + 1):
        raise ValueError("the gate should meet solid ceiling and floor")
    moved_key = (gate_x + 2, bottom)
    if is_solid(*moved_key) or dynamic[bottom * width + moved_key[0]]:
        raise ValueError("the replacement key should be in a clear tile")

    output_dir.mkdir(parents=True, exist_ok=True)
    for name, position in (("stock", key), ("moved", moved_key)):
        objects = map_objects(gate_x, top, bottom, size, position)
        result = {
            "type": "map", "orientation": "orthogonal", "version": "1.2",
            "width": width, "height": height,
            "tilewidth": size, "tileheight": size,
            "nextlayerid": 2, "nextobjectid": len(objects) + 1,
            "layers": [{"id": 1, "name": "SoftLock analysis overlay",
                        "type": "objectgroup", "objects": objects}],
        }
        path = output_dir / f"rusty-gate-{name}.tmj"
        path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(f"{path}: key {position}, gate column {gate_x}, rows {top}-{bottom}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="path to Sandstorm Quest assets/tutorial3.json")
    parser.add_argument("output", type=Path, help="directory for the two generated TMJ overlays")
    args = parser.parse_args()
    generate(args.source, args.output)
