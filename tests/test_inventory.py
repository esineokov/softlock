"""Start inventory: `inventory: [item, ...]` at the top level of a level."""

import pytest

from softlock import suggest as suggest_module
from softlock.checks import analyze
from softlock.expand import expand
from softlock.model import LevelError, load_level, parse_level_text
from softlock.picture import render_html
from softlock.store import build_store, fingerprint
from softlock.suggest import suggest

# The key is carried from the start; the only way on is a one-way corridor to c.
CARRIED = """\
name: carried
start: a
goal: {room: b}
inventory: [key]
rooms: {a: {}, b: {}, c: {}}
exits:
  - {from: a, to: c}
  - {from: c, to: b, requires: key, consumes: key}
"""

# The same level with the key lying in the start room instead.
LYING = """\
name: lying
start: a
goal: {room: b}
rooms: {a: {items: [key]}, b: {}, c: {}}
exits:
  - {from: a, to: c}
  - {from: c, to: b, requires: key, consumes: key}
"""


def _level(text, name="t"):
    return parse_level_text(text, name)


def _write(tmp_path, text):
    p = tmp_path / "lv.yaml"
    p.write_text(text, encoding="utf-8")
    return p


def test_carried_key_has_no_take_move_and_no_softlock():
    # carried: (a, key) -> go a->c -> (c, key) -> open c->b -> (b) goal: 3 states, no choice.
    lv = _level(CARRIED)
    assert lv.inventory == ("key",) and lv.item_kinds == {"key"}
    g = expand(lv)
    assert len(g.states) == 3
    assert g.states[0].inv == (("key", 1),)
    assert [m.label for m in g.moves] == ["go a->c", "open c->b"]
    r = analyze(lv)
    assert (r.verdict, r.states, r.walkthrough) == ("OK", 3, ("go a->c", "open c->b"))


def test_key_lying_in_the_start_room_can_be_left_behind():
    # lying: the start (a, nothing) can take the key or walk to c without it. Taking gives
    # (a, key) -> (c, key) -> (b) goal; walking off gives (c, nothing), a trap: 5 states.
    r = analyze(_level(LYING))
    assert (r.verdict, r.states, len(r.traps)) == ("SOFTLOCK", 5, 1)
    assert [f.label for f in r.fatal_moves] == ["go a->c"]


def test_item_only_in_the_inventory_may_be_required():
    lv = _level("""\
start: a
goal: {room: b}
inventory: [lamp]
rooms: {a: {}, b: {}}
exits:
  - {from: a, to: b, requires: lamp}
""")
    assert lv.item_kinds == {"lamp"}
    r = analyze(lv)
    assert (r.verdict, r.states, r.dead_items) == ("OK", 2, ())


@pytest.mark.parametrize("inventory, verdict", [("[key, key]", "OK"), ("[key]", "UNBEATABLE")])
def test_repeated_inventory_items_count(inventory, verdict):
    lv = _level(f"""\
start: a
goal: {{room: b, requires: key >= 2}}
inventory: {inventory}
rooms: {{a: {{}}, b: {{}}}}
exits:
  - {{from: a, to: b}}
""")
    assert analyze(lv).verdict == verdict


def test_store_records_the_inventory_on_the_level_node():
    lv = _level(CARRIED.replace("[key]", "[key, key]"))
    db = build_store(lv, expand(lv))
    try:
        row = db.execute("MATCH (l:Level) RETURN l.inventory AS inv").single()
        assert row["inv"] == ["key", "key"]
        assert db.execute("MATCH (k:ItemKind) RETURN collect(k.name) AS v").single()["v"] == ["key"]
        assert db.execute("MATCH (i:Item) RETURN count(i) AS v").single()["v"] == 0
        assert db.execute("MATCH (s:State {start: true}) RETURN s.inv AS v").single()["v"] == ["key", "key"]
        assert db.execute("MATCH ()-[m:MOVE {kind: 'take'}]->() RETURN count(m) AS v").single()["v"] == 0
    finally:
        db.close()


def test_level_without_inventory_stores_an_empty_list():
    lv = load_level("levels/the-well.yaml")
    assert lv.inventory == ()
    db = build_store(lv, expand(lv))
    try:
        assert db.execute("MATCH (l:Level) RETURN l.inventory AS v").single()["v"] == []
    finally:
        db.close()


def test_fingerprint_covers_the_inventory():
    one = _level(CARRIED)
    two = _level(CARRIED.replace("[key]", "[key, key]"))
    assert fingerprint(build_store(one, expand(one))) != fingerprint(build_store(two, expand(two)))


def test_picture_shows_the_start_inventory():
    lv = _level(CARRIED.replace("[key]", "[key, key]"))
    page = render_html(build_store(lv, expand(lv)))
    assert "<p>Start inventory: key, key</p>" in page
    plain = load_level("levels/the-well.yaml")
    assert "Start inventory" not in render_html(build_store(plain, expand(plain)))


# one-key-two-doors with the key carried from the start instead of lying in the kitchen
CARRIED_TWO_DOORS = """\
name: carried-two-doors
start: kitchen
goal: {room: garden}
inventory: [key]
rooms: {kitchen: {}, cellar: {}, garden: {}}
exits:
  - {from: kitchen, to: cellar, requires: key, consumes: key}
  - {from: cellar, to: kitchen}
  - {from: kitchen, to: garden, requires: key, consumes: key}
"""


def test_suggest_adds_to_the_start_inventory():
    lv = _level(CARRIED_TWO_DOORS)
    assert analyze(lv).verdict == "SOFTLOCK"
    assert suggest(lv) == [
        "add one more 'key' to the start inventory",
        "make kitchen->cellar not consume 'key'",
    ]
    edits = dict(suggest_module._candidates(lv, analyze(lv).fatal_moves))
    assert edits["add one more 'key' to the start inventory"].inventory == ("key", "key")


def test_inventory_candidate_is_sorted_with_the_room_item_edits():
    lv = _level("""\
start: a
goal: {room: b}
inventory: [key]
rooms: {a: {items: [gem]}, b: {}, pit: {}}
exits:
  - {from: a, to: b, requires: key and gem}
  - {from: a, to: pit, requires: key and gem, consumes: [key, gem]}
""")
    report = analyze(lv)
    assert report.verdict == "SOFTLOCK"
    texts = [t for t, _ in suggest_module._candidates(lv, report.fatal_moves)]
    assert texts == [
        "add one more 'gem' to a",
        "add one more 'key' to the start inventory",
        "make a->pit not consume 'gem'",
        "make a->pit not consume 'key'",
    ]


@pytest.mark.parametrize("line, needle", [
    ("inventory: key", "inventory: expected a list of item names, got 'key'"),
    ("inventory: {key: 1}", "inventory: expected a list of item names"),
    ("inventory: [my key]", "inventory: invalid name 'my key'"),
    ("inventory: [lever]", "name 'lever' is used both as an item and as a flag"),
    ("inventroy: [key]", "unknown key 'inventroy'"),
])
def test_bad_inventory_names_the_file_and_the_problem(tmp_path, line, needle):
    text = f"""\
start: a
goal: {{room: b}}
{line}
rooms: {{a: {{}}, b: {{}}}}
exits:
  - {{from: a, to: b}}
actions:
  - {{id: pull, room: a, sets: lever}}
"""
    p = _write(tmp_path, text)
    with pytest.raises(LevelError) as e:
        load_level(p)
    assert str(e.value).startswith(f"{p}: ") and needle in str(e.value)


def test_check_cli_accepts_an_inventory_level(tmp_path, capsys):
    from softlock.cli import main
    assert main(["check", str(_write(tmp_path, CARRIED))]) == 0
    assert "carried: OK  (3 states, no softlocks)" in capsys.readouterr().out
