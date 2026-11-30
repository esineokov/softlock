from dataclasses import replace
from pathlib import Path

import pytest
from softlock.checks import analyze
from softlock.expand import expand
from softlock.expr import parse
from softlock.model import load_level, parse_level, parse_level_text, LevelError
from softlock.store import build_store, fingerprint
from softlock.suggest import find_fixes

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


# ---- the optional texts: title, about, source ----

TEXTS = {"title": "The well", "about": "A well and a rope.", "source": "https://example.com/a?b=1#c"}
DEMO = ("one-key-two-doors", "other-m-sector-3", "the-manor", "the-well")
NINTENDO = "https://en-americas-support.nintendo.com/app/answers/detail/a_id/2921"


def test_texts_are_optional():
    lv = parse_level(BASE, "t")
    assert (lv.title, lv.about, lv.source) == (None, None, None)
    lv = parse_level(dict(BASE, **TEXTS), "t")
    assert {"title": lv.title, "about": lv.about, "source": lv.source} == TEXTS
    assert lv.name == "t"  # the title is no name
    empty = parse_level(dict(BASE, title=None, about=None, source=None), "t")  # `title:` with no value
    assert (empty.title, empty.about, empty.source) == (None, None, None)


@pytest.mark.parametrize("key, most, text", [
    ("title", 60, "x" * 60), ("about", 200, "x" * 200), ("source", 300, "https://" + "x" * 292),
])
def test_texts_have_a_length_limit(key, most, text):
    assert len(text) == most
    assert getattr(parse_level(dict(BASE, **{key: text}), "t"), key) == text
    with pytest.raises(LevelError) as e:
        parse_level(dict(BASE, **{key: text + "x"}), "t")
    assert str(e.value).startswith(f"{key}: ") and str(most) in str(e.value)


@pytest.mark.parametrize("key, value", [
    *((k, v) for k in ("title", "about") for v in (
        "", "   ", 5, True, 1.5, ["a"], {"a": 1}, "two\nlines", "two\rlines", "end\n", "a\tb", "a\u2028b", "a\x00b")),
    *(("source", v) for v in (
        "", 5, True, ["https://a.b"], "http://a.b", "HTTPS://a.b", "ftp://a.b", "javascript:alert(1)", "a.b", "https://",
        " https://a.b", "https://a.b ", "https://a b", "https://a\tb", "https://a.b\n", 'https://a.b/"', "https://a.b/'",
        "https://a\u00a0b", "https://a.b/\x00")),
])
def test_bad_texts_are_errors_that_name_the_key(key, value):
    with pytest.raises(LevelError) as e:
        parse_level(dict(BASE, **{key: value}), "t")
    assert str(e.value).startswith(f"{key}: expected ") and repr(value) in str(e.value)


def test_text_errors_start_with_the_path(tmp_path):
    p = tmp_path / "l.yaml"
    p.write_text("title: yes\nstart: a\ngoal: {room: a}\nrooms: {a: {}}\n")
    with pytest.raises(LevelError) as e:
        load_level(p)
    assert str(e.value) == f"{p}: title: expected one line of 1 to 60 printable characters, got True"


def test_texts_only_at_the_top_level():
    for patch in ({"goal": {"room": "b", "title": "x"}}, {"rooms": {"a": {"about": "x"}, "b": {}}},
                  {"exits": [{"from": "a", "to": "b", "source": "https://a.b"}]}):
        with pytest.raises(LevelError, match="unknown key"):
            parse_level(dict(BASE, **patch), "t")


@pytest.mark.parametrize("path", [f"{s}/{n}.yaml" for s in ("levels", "levels-broken") for n in DEMO])
def test_texts_change_nothing_but_the_description(path):
    level = load_level(path)
    plain = replace(level, title=None, about=None, source=None)
    assert level != plain
    graph = expand(level)
    assert graph == expand(plain)
    prints = []
    for lv in (level, plain):
        db = build_store(lv, graph)
        try:
            prints.append(fingerprint(db))
        finally:
            db.close()
    assert prints[0] == prints[1]
    assert analyze(level) == analyze(plain)
    assert find_fixes(level) == find_fixes(plain)
    # what `softlock bisect` does with an old version of the file
    assert parse_level_text(Path(path).read_text(encoding="utf-8"), level.name) == level


def test_demo_levels_have_texts():
    titles = {}
    for name in DEMO:
        fixed, broken = load_level(f"levels/{name}.yaml"), load_level(f"levels-broken/{name}.yaml")
        assert fixed.title == broken.title and fixed.source == broken.source
        assert fixed.about and broken.about and fixed.about != broken.about
        for lv in (fixed, broken):  # the page shows it before Check level: the trap is not given away
            text = f"{lv.title} {lv.about}".lower()
            assert not any(w in text for w in ("softlock", "trap", "fatal", "stuck", "prove", "winnable", "verdict"))
        titles[name] = fixed.title
    assert titles == {"one-key-two-doors": "One key, two doors", "other-m-sector-3": "Metroid: Other M, Sector 3",
                      "the-well": "The well", "the-manor": "The manor"}
    case = load_level("levels-broken/other-m-sector-3.yaml")
    assert case.source == NINTENDO and NINTENDO in Path("README.md").read_text(encoding="utf-8")
    assert "Nintendo's support page" in case.about and "not from game data" in case.about
    assert [load_level(f"levels/{n}.yaml").source for n in DEMO if n != "other-m-sector-3"] == [None] * 3


def test_demo_texts_count_what_the_level_has():
    number = {1: "a single key", 2: "two keys", 3: "three keys"}
    for folder in ("levels", "levels-broken"):
        manor = load_level(f"{folder}/the-manor.yaml")
        keys = sum(items.count("key") for items in manor.rooms.values())
        doors = {e.door for e in manor.exits if e.door}
        assert len(manor.rooms) == 10 and "Ten rooms" in manor.about
        assert len(doors) == 3 and "three locked doors" in manor.about and number[keys] in manor.about
        small = load_level(f"{folder}/one-key-two-doors.yaml")
        keys = sum(items.count("key") for items in small.rooms.values())
        assert len({e.door for e in small.exits if e.door}) == 2 and "Two locked doors" in small.about
        assert number[keys] in small.about
