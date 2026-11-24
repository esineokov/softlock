import pytest
from softlock.expr import parse
from softlock.model import load_level, parse_level, LevelError

BASE = {"start": "a", "goal": {"room": "b"}, "rooms": {"a": {"items": ["key"]}, "b": {}},
        "exits": [{"from": "a", "to": "b", "requires": "key", "consumes": "key"}]}

def test_load_demo_level():
    lv = load_level("levels-broken/one-key-two-doors.yaml")
    assert lv.name == "one-key-two-doors" and lv.start == "kitchen" and lv.goal.room == "garden"
    assert lv.rooms["kitchen"] == ("key",)
    assert [e.id for e in lv.exits] == ["kitchen->cellar", "cellar->kitchen", "kitchen->garden"]
    assert lv.exits[0].consumes == ("key",) and lv.exits[0].door == "kitchen->cellar"
    assert lv.exits[1].door is None

def test_both_expands_to_two_exits_sharing_a_door():
    d = dict(BASE, exits=[{"from": "a", "to": "b", "both": True, "requires": "key", "consumes": "key"}])
    lv = parse_level(d, "t")
    assert [e.id for e in lv.exits] == ["a->b", "b->a"]
    assert {e.door for e in lv.exits} == {"a<->b"}

def test_duplicate_pair_gets_suffix():
    d = dict(BASE, exits=[{"from": "a", "to": "b"}, {"from": "a", "to": "b"}])
    assert [e.id for e in parse_level(d, "t").exits] == ["a->b", "a->b#2"]

@pytest.mark.parametrize("patch, needle", [
    ({"start": "nowhere"}, "nowhere"),
    ({"exits": [{"from": "a", "to": "attic"}]}, "attic"),
    ({"exits": [{"from": "a", "to": "b", "requires": "crowbar"}]}, "crowbar"),
    ({"goal": {"room": "b", "requires": "a and"}}, "a and"),
])
def test_errors_name_the_culprit(patch, needle):
    with pytest.raises(LevelError) as e:
        parse_level(dict(BASE, **patch), "t")
    assert needle in str(e.value)

def test_missing_start():
    d = dict(BASE); del d["start"]
    with pytest.raises(LevelError, match="start"):
        parse_level(d, "t")

def test_crlf_and_broken_yaml(tmp_path):
    p = tmp_path / "lv.yaml"
    p.write_bytes(b"start: a\r\ngoal: {room: a}\r\nrooms:\r\n  a: {}\r\n")
    assert load_level(p).start == "a"
    p.write_text("start: [unclosed")
    with pytest.raises(LevelError):
        load_level(p)

def test_equal_input_gives_equal_levels():
    assert parse_level(BASE, "t") == parse_level(BASE, "t")
    assert parse("a and b") == parse("a and b") and parse("a") != parse("b")

def test_item_kinds_and_flags():
    d = dict(BASE, actions=[{"id": "pull", "room": "a", "requires": "key", "sets": "lever"}],
             exits=[{"from": "a", "to": "b", "requires": "lever"}])
    lv = parse_level(d, "t")
    assert lv.item_kinds == {"key"} and lv.flags == {"lever"}

def test_flag_and_item_name_clash():
    d = dict(BASE, actions=[{"id": "x", "room": "a", "sets": "key"}])
    with pytest.raises(LevelError, match="key"):
        parse_level(d, "t")

def test_consuming_a_flag_and_reserved_names_and_dup_actions():
    acts = [{"id": "x", "room": "a", "sets": "f"}]
    with pytest.raises(LevelError, match="cannot consume flag"):
        parse_level(dict(BASE, actions=acts, exits=[{"from": "a", "to": "b", "consumes": "f"}]), "t")
    with pytest.raises(LevelError, match="open:"):
        parse_level(dict(BASE, actions=[{"id": "x", "room": "a", "sets": "open:d"}]), "t")
    with pytest.raises(LevelError, match="duplicate action"):
        parse_level(dict(BASE, actions=acts + acts), "t")

def test_structural_errors(tmp_path):
    for bad in ([], dict(BASE, rooms=None), dict(BASE, goal=None)):
        with pytest.raises(LevelError):
            parse_level(bad, "t")
    p = tmp_path / "l.yaml"
    p.write_text("- a\n- b\n")
    with pytest.raises(LevelError):
        load_level(p)

@pytest.mark.parametrize("patch, needle", [
    ({"strat": "a"}, "strat"),
    ({"goal": {"room": "b", "requirs": "key"}}, "requirs"),
    ({"rooms": {"a": {"item": ["key"]}, "b": {}}}, "item"),
    ({"exits": [{"from": "a", "to": "b", "consume": "key"}]}, "exit a->b: unknown key 'consume'"),
    ({"exits": [{"from": "a", "to": "b", "id": "z"}]}, "'id'"),
    ({"actions": [{"id": "x", "room": "a", "set": "f"}]}, "action x: unknown key 'set'"),
    ({"exits": [{"from": "a", "to": "b", "both": "yes"}]}, "both"),
    ({"rooms": {"a": {}, "b c": {}}}, "b c"),
    ({"rooms": {"a": {"items": ["my key"]}, "b": {}}}, "my key"),
    ({"rooms": {"a": {"items": ["and"]}, "b": {}}}, "and"),
    ({"actions": [{"id": "do it", "room": "a"}]}, "do it"),
    ({"actions": [{"id": "x", "room": "a", "sets": "9f"}]}, "9f"),
    ({"exits": [{"from": "a", "to": "b", "consumes": "key", "door": "not"}]}, "not"),
])
def test_hardening(patch, needle):
    with pytest.raises(LevelError) as e:
        parse_level(dict(BASE, **patch), "t")
    assert needle in str(e.value)

def test_explicit_door_is_kept():
    d = dict(BASE, exits=[{"from": "a", "to": "b", "consumes": "key", "door": "gate"}])
    assert parse_level(d, "t").exits[0].door == "gate"

def test_missing_file_is_level_error(tmp_path):
    with pytest.raises(LevelError, match="nope.yaml"):
        load_level(tmp_path / "nope.yaml")


def test_door_without_consumes_is_an_error():
    with pytest.raises(LevelError, match="exit a->b: 'door' needs 'consumes'"):
        parse_level(dict(BASE, exits=[{"from": "a", "to": "b", "door": "gate"}]), "t")


def test_load_level_errors_start_with_the_path(tmp_path):
    p = tmp_path / "l.yaml"
    p.write_text("start: a\ngoal: {room: zz}\nrooms: {a: {}}\n")
    with pytest.raises(LevelError) as e:
        load_level(p)
    assert str(e.value) == f"{p}: goal: unknown room 'zz'"
    p.write_text("start: [a\n")
    with pytest.raises(LevelError) as e:
        load_level(p)
    assert str(e.value).startswith(f"{p}: cannot parse YAML") and str(e.value).count(str(p)) == 1
    p.write_text("- a\n")
    with pytest.raises(LevelError) as e:
        load_level(p)
    assert str(e.value) == f"{p}: top level must be a mapping"
