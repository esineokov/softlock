from softlock.expand import expand
from softlock.model import load_level, parse_level


def test_one_key_two_doors_broken():
    g = expand(load_level("levels-broken/one-key-two-doors.yaml"))
    assert g.complete and g.start == 0 and len(g.states) == 5
    assert sorted(m.label for m in g.moves) == sorted([
        "take key in kitchen", "open kitchen->cellar", "open kitchen->garden",
        "go cellar->kitchen", "go kitchen->cellar"])
    assert len(g.goals) == 1 and g.states[next(iter(g.goals))].room == "garden"
    opened = next(m for m in g.moves if m.label == "open kitchen->cellar")
    assert opened.consumed == ("key",) and opened.kind == "go"
    assert g.states[opened.dst].inv == ()


def test_state_key_format():
    g = expand(load_level("levels-broken/one-key-two-doors.yaml"))
    keys = [s.key for s in g.states]
    assert keys[0] == "kitchen"
    assert "kitchen|key=1|kitchen/key#0" in keys
    assert "cellar|open:kitchen->cellar|kitchen/key#0" in keys


def test_two_way_cycle_terminates():
    lv = parse_level({"start": "a", "goal": {"room": "c"}, "rooms": {"a": {}, "b": {}, "c": {}},
                      "exits": [{"from": "a", "to": "b", "both": True}]}, "t")
    g = expand(lv)
    assert g.complete and len(g.states) == 2 and g.goals == frozenset()


def test_identical_items_are_not_duplicated():
    # the goal room is never reached, so every state is expanded (a goal state would be terminal)
    lv = parse_level({"start": "a", "goal": {"room": "b"},
                      "rooms": {"a": {"items": ["coin", "coin"]}, "b": {}}}, "t")
    g = expand(lv)
    assert [s.inv for s in g.states] == [(), (("coin", 1),), (("coin", 2),)]


def test_action_sets_flag_once():
    lv = parse_level({"start": "a", "goal": {"room": "a", "requires": "lever"}, "rooms": {"a": {}},
                      "actions": [{"id": "pull", "room": "a", "sets": ["lever"]}]}, "t")
    g = expand(lv)
    assert len(g.states) == 2 and [m.label for m in g.moves] == ["do pull"]


def test_cap_gives_incomplete():
    g = expand(load_level("levels-broken/one-key-two-doors.yaml"), max_states=3)
    assert g.complete is False and len(g.states) == 3
    assert all(m.dst < 3 for m in g.moves)


def test_deterministic():
    lv = load_level("levels-broken/one-key-two-doors.yaml")
    assert [s.key for s in expand(lv).states] == [s.key for s in expand(lv).states]


def test_consume_respects_quantities():
    lv = parse_level({"start": "a", "goal": {"room": "b"},
                      "rooms": {"a": {"items": ["key", "key"]}, "b": {}},
                      "exits": [{"from": "a", "to": "b", "consumes": ["key", "key"]}]}, "t")
    g = expand(lv)
    opens = [m for m in g.moves if m.label == "open a->b"]
    assert len(opens) == 1 and opens[0].consumed == ("key", "key")
    assert g.states[opens[0].src].inv == (("key", 2),)
    assert g.states[opens[0].dst].inv == ()


def test_open_door_is_free_and_sets_apply_each_time():
    lv = parse_level({"start": "a", "goal": {"room": "a", "requires": "seen"},
                      "rooms": {"a": {"items": ["key"]}, "b": {}},
                      "exits": [{"from": "a", "to": "b", "consumes": "key", "sets": "seen", "both": True}]}, "t")
    g = expand(lv)
    labels = {m.label for m in g.moves}
    # both directions share the door a<->b: opened once, then free to pass
    assert "open a->b" in labels and "go b->a" in labels and "open b->a" not in labels
    back = next(m for m in g.moves if m.label == "go b->a")
    assert back.consumed == () and "seen" in g.states[back.dst].flags
    assert "seen" in g.states[next(m for m in g.moves if m.label == "open a->b").dst].flags


def test_do_without_effect_makes_no_move():
    lv = parse_level({"start": "a", "goal": {"room": "a"}, "rooms": {"a": {}},
                      "actions": [{"id": "noop", "room": "a"}]}, "t")
    g = expand(lv)
    assert g.moves == [] and len(g.states) == 1 and g.goals == frozenset({0})


def test_goal_state_is_terminal():
    lv = parse_level({"start": "a", "goal": {"room": "g"}, "rooms": {"a": {}, "g": {}, "pit": {}},
                      "exits": [{"from": "a", "to": "g"}, {"from": "g", "to": "pit"}]}, "t")
    g = expand(lv)
    assert [s.room for s in g.states] == ["a", "g"] and g.goals == frozenset({1})
    assert [m.label for m in g.moves] == ["go a->g"]
