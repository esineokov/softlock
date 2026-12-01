import copy
import json
from dataclasses import replace
from pathlib import Path

import pytest

from softlock.checks import analyze
from softlock.cli import collect_levels, main
from softlock.expand import expand
from softlock.model import LevelError, load_level, parse_level_text

ROOT = Path(__file__).resolve().parent.parent
MAP = ROOT / "levels-extra" / "one-key-two-doors.tmj"
DOC = json.loads(MAP.read_text(encoding="utf-8"))


def _load(doc):
    return parse_level_text(json.dumps(doc), "m", "m.tmj")


def _edit(**changes):
    """The example with one object changed: `_edit(o6={"name": "coin"})` is object 6 with another name."""
    doc = copy.deepcopy(DOC)
    for o in doc["layers"][0]["objects"]:
        o.update(changes.get(f"o{o['id']}", {}))
    doc["tilesets"] = changes.get("tilesets", [])
    return doc


def _same_level(a, b):
    return replace(a, name="x", title=None, about=None, source=None) == replace(b, name="x", title=None, about=None, source=None)


def test_the_example_map_is_the_example_level():
    drawn, written = load_level(MAP), load_level(ROOT / "levels-broken" / "one-key-two-doors.yaml")
    assert _same_level(drawn, written)
    assert expand(drawn) == expand(written)
    assert drawn.name == "one-key-two-doors" and drawn.title == "One key, two doors (Tiled)"
    assert analyze(drawn).fatal_moves[0].label == "open kitchen->cellar"


def test_check_reads_a_map(capsys):
    assert main(["check", str(MAP)]) == 1
    assert "Fatal move: open kitchen->cellar" in capsys.readouterr().out


def test_a_folder_may_hold_both_kinds_of_files(tmp_path):
    (tmp_path / "b.yaml").write_text("start: a\ngoal: {room: a}\nrooms: {a: {}}\n", encoding="utf-8")
    (tmp_path / "a.tmj").write_bytes(MAP.read_bytes())
    (tmp_path / "expected.yaml").write_text("{}", encoding="utf-8")
    (tmp_path / "picture.tmx").write_text("", encoding="utf-8")
    (tmp_path / "C.YAML").write_text("start: a\ngoal: {room: a}\nrooms: {a: {}}\n", encoding="utf-8")
    assert sorted(p.name for p in collect_levels(tmp_path)) == ["C.YAML", "a.tmj", "b.yaml"]


def test_layers_may_be_nested_and_shifted():
    doc = copy.deepcopy(DOC)
    layer = doc["layers"][0]
    rooms = [o for o in layer["objects"] if o["type"] == "room"]
    rest = [o for o in layer["objects"] if o["type"] != "room"]
    for o in rest:
        o["x"] -= 1000
        o["y"] -= 30
    doc["layers"] = [{"type": "tilelayer", "name": "floor", "data": []},
                     {"type": "group", "offsetx": 400, "layers": [{"type": "objectgroup", "offsetx": 600, "offsety": 30, "objects": rest}]},
                     {"type": "objectgroup", "objects": rooms}]
    assert _same_level(_load(doc), load_level(MAP))


def test_tiled_1_9_wrote_class_and_a_tile_object_stands_on_its_bottom_edge():
    doc = copy.deepcopy(DOC)
    for o in doc["layers"][0]["objects"]:
        o["class"] = o.pop("type")
    assert _same_level(_load(doc), load_level(MAP))
    # the key as a 32 x 32 tile whose lower left corner is (176, 192): its centre is inside the kitchen, the corner is on the wall
    assert _same_level(_load(_edit(o6={"gid": 1, "x": 176, "y": 192, "width": 32, "height": 32})), load_level(MAP))


@pytest.mark.parametrize("align,x,y", [("unspecified", 176, 128), ("topleft", 176, 96), ("bottomright", 208, 128), ("center", 192, 112), ("top", 192, 96)])
def test_a_tile_object_is_where_its_tileset_says(align, x, y):
    # a small room around the spot where the tile is drawn, (176..208, 96..128): any other reading of the alignment is outside it
    doc = _edit(o1={"x": 186, "y": 106, "width": 12, "height": 12}, o6={"gid": 0x80000001, "x": x, "y": y, "width": 32, "height": 32},
                o4={"x": 190, "y": 110}, o7={"x": 190, "y": 110, "polyline": [{"x": 0, "y": 0}, {"x": 200, "y": 0}]},
                o8={"x": 400, "y": 110, "polyline": [{"x": 0, "y": 0}, {"x": -208, "y": 0}]},
                o9={"x": 190, "y": 110, "polyline": [{"x": 0, "y": 0}, {"x": 200, "y": 240}]},
                tilesets=[{"firstgid": 1, "objectalignment": align}])
    assert _same_level(_load(doc), load_level(MAP))


def test_other_objects_and_properties_of_a_map():
    doc = _edit(o6={"properties": [{"name": "count", "type": "int", "value": 2}]})
    doc["layers"][0]["objects"] += [{"id": 20, "type": "enemy", "name": "rat", "x": 0, "y": 0, "properties": [{"name": "hp", "value": 3}]},
                                    {"id": 21, "type": "action", "name": "pull lever", "x": 60, "y": 60,
                                     "properties": [{"name": "sets", "value": "light, gate"}, {"name": "consumes", "value": ""}]}]
    doc["properties"] = [{"name": "inventory", "value": "coin, coin"}]
    level = _load(doc)
    assert level.rooms["kitchen"] == ("key", "key") and level.inventory == ("coin", "coin")
    assert [(a.id, a.room, a.sets, a.consumes) for a in level.actions] == [("pull_lever", "kitchen", ("light", "gate"), ())]
    both = _load(_edit(o8={"properties": []}))
    assert [(e.src, e.dst) for e in both.exits] == [("kitchen", "cellar"), ("cellar", "kitchen"), ("kitchen", "cellar"), ("kitchen", "garden")]


@pytest.mark.parametrize("doc,message", [
    (_edit(o6={"x": 300, "y": 300}), "item 'key' \\(object 6\\): \\(300, 300\\) is in no room"),
    (_edit(o2={"x": 40}), "is in kitchen and cellar"),
    (_edit(o2={"name": "kitchen"}), "two rooms have this name"),
    (_edit(o1={"name": ""}), "a room is a named rectangle"),
    (_edit(o1={"rotation": 45}), "rotated objects are not supported"),
    (_edit(o7={"polyline": []}), "an exit is a line from one room into another"),
    (_edit(o7={"polyline": [{"x": 0, "y": 0}, {"x": 4, "y": 4}]}), "starts and ends in kitchen"),
    (_edit(o7={"properties": [{"name": "require", "value": "key"}]}), "unknown property 'require' \\(known: consumes, door, one_way, requires, sets\\)"),
    (_edit(o6={"properties": [{"name": "count", "value": 0}]}), "count must be a whole number"),
    (_edit(o6={"properties": [{"name": "count", "value": "2"}]}), "count must be a property of type int, got '2'"),
    (_edit(o6={"properties": [{"name": "count", "value": True}]}), "count must be a property of type int"),
    (_edit(o7={"properties": [{"name": "one_way", "value": "true"}]}), "one_way must be a property of type bool, got 'true'"),
    (_edit(o7={"properties": [{"name": "one_way", "value": 1}]}), "one_way must be a property of type bool, got 1"),
    (_edit(o7={"properties": [{"name": "sets", "value": True}]}), "sets must be a property of type string, got True"),
    (_edit(o7={"template": "drop.tj"}), "object 7: made from the template 'drop.tj'; detach it"),
    (_edit(o6={"gid": 8, "type": "", "width": 32, "height": 32}, tilesets=[{"firstgid": 1, "tiles": []}, {"firstgid": 5, "tiles": [{"id": 3, "type": "item"}]}]),
     "object 6: its class is only on the tile"),
    (_edit(o6={"gid": 1, "width": 32, "height": 32}, tilesets=[{"firstgid": 1, "objectalignment": "odd"}]), "unknown objectalignment 'odd'"),
    (_edit(o4={"type": "goal"}), "more than one goal"),
    (_edit(o4={"type": ""}), "missing 'start'"),
    (_edit(o7={"properties": [{"name": "requires", "value": "kee"}]}), "unknown name 'kee'"),
    ({**DOC, "orientation": "isometric"}, "only orthogonal maps"),
    ({**DOC, "layers": []}, "no rooms"),
    ({"type": "tileset"}, "not a Tiled map"),
])
def test_mistakes_are_named(doc, message):
    with pytest.raises(LevelError, match=message):
        _load(doc)


def test_a_broken_file_is_an_error_not_a_traceback(tmp_path, capsys):
    bad = tmp_path / "bad.tmj"
    bad.write_text("{", encoding="utf-8")
    assert main(["check", str(bad)]) == 2
    err = capsys.readouterr().err
    assert "bad.tmj: cannot parse JSON" in err and "Traceback" not in err
