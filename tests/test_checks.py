from pathlib import Path

from softlock.model import load_level, parse_level, parse_level_text
from softlock.checks import analyze
from softlock.report import render, exit_code

def test_one_key_broken():
    r = analyze(load_level("levels-broken/one-key-two-doors.yaml"))
    assert r.verdict == "SOFTLOCK" and r.states == 5 and len(r.traps) == 2
    assert [f.label for f in r.fatal_moves] == ["open kitchen->cellar"]
    f = r.fatal_moves[0]
    assert f.path == ("take key in kitchen",) and f.consumed == ("key",)
    assert f.reason == "key is spent, but kitchen->garden still needs it"
    assert exit_code(r) == 1
    out = render(r)
    assert out.splitlines()[0] == "one-key-two-doors: SOFTLOCK  (5 states, 2 trap states, 1 fatal move)"
    assert "why: key is spent, but kitchen->garden still needs it" in out

def test_one_key_fixed():
    r = analyze(load_level("levels/one-key-two-doors.yaml"))
    assert r.verdict == "OK" and r.traps == () and exit_code(r) == 0
    assert r.walkthrough == ("take key in kitchen", "open kitchen->garden")
    assert "no softlocks" in render(r)

def test_well():
    r = analyze(load_level("levels-broken/the-well.yaml"))
    assert r.verdict == "SOFTLOCK"
    assert {f.label for f in r.fatal_moves} == {"go yard->well_bottom"}
    assert r.fatal_moves[0].reason == "no way back from well_bottom"
    assert analyze(load_level("levels/the-well.yaml")).verdict == "OK"

def test_unbeatable_and_dead_content():
    lv = parse_level({"start": "a", "goal": {"room": "c"},
                      "rooms": {"a": {}, "b": {"items": ["coin"]}, "c": {}}, "exits": []}, "t")
    r = analyze(lv)
    assert r.verdict == "UNBEATABLE" and exit_code(r) == 1
    assert r.dead_rooms == ("b", "c") and r.dead_items == ("b/coin#0",)

def test_start_is_goal():
    r = analyze(parse_level({"start": "a", "goal": {"room": "a"}, "rooms": {"a": {}}}, "t"))
    assert r.verdict == "OK" and r.walkthrough == ()

def test_trap_inside_a_cycle_is_found():
    lv = parse_level({"start": "a", "goal": {"room": "win"},
                      "rooms": {"a": {}, "pit1": {}, "pit2": {}, "win": {}},
                      "exits": [{"from": "a", "to": "win"}, {"from": "a", "to": "pit1"},
                                {"from": "pit1", "to": "pit2", "both": True}]}, "t")
    r = analyze(lv)
    assert r.verdict == "SOFTLOCK" and len(r.traps) == 2
    assert [f.label for f in r.fatal_moves] == ["go a->pit1"]

def test_incomplete_claims_nothing():
    r = analyze(load_level("levels-broken/one-key-two-doors.yaml"), max_states=3)
    assert r.verdict == "INCOMPLETE" and r.traps == () and r.fatal_moves == () and exit_code(r) == 2
    assert "no softlocks" not in render(r) and "INCOMPLETE" in render(r)


def test_incomplete_message_names_limit():
    r = analyze(load_level("levels-broken/one-key-two-doors.yaml"), max_states=3)
    assert render(r).splitlines()[0] == (
        "one-key-two-doors: INCOMPLETE  (state limit 3 reached; nothing is guaranteed)")


def test_run_checks_on_read_only_store(tmp_path):
    from softlock.checks import run_checks
    from softlock.expand import expand
    from softlock.store import build_store, open_store
    lv = load_level("levels-broken/one-key-two-doors.yaml")
    build_store(lv, expand(lv), tmp_path / "s").close()
    db = open_store(tmp_path / "s")
    try:
        assert run_checks(db) == analyze(lv)
    finally:
        db.close()


def _lv(data):
    return parse_level(data, "t")


def test_reason_ignores_needers_that_cannot_help_win():
    lv = _lv({"start": "a", "goal": {"room": "g"},
              "rooms": {"a": {"items": ["key"]}, "w": {}, "p": {}, "z": {}, "g": {}},
              "exits": [{"from": "a", "to": "w", "both": True},
                        {"from": "a", "to": "g"},
                        {"from": "a", "to": "p", "requires": "key", "consumes": "key"},
                        {"from": "w", "to": "z", "requires": "key"}]})
    r = analyze(lv)
    by = {f.label: f for f in r.fatal_moves}
    assert by["open a->p"].reason == "no way back from p"


def test_reason_not_repeated_for_two_items_of_one_kind():
    lv = _lv({"start": "a", "goal": {"room": "g"},
              "rooms": {"a": {"items": ["key", "key"]}, "p": {}, "g": {}},
              "exits": [{"from": "a", "to": "g", "requires": "key", "consumes": "key"},
                        {"from": "a", "to": "p", "requires": "key", "consumes": ["key", "key"]}]})
    r = analyze(lv)
    f = [f for f in r.fatal_moves if f.label == "open a->p"][0]
    assert f.consumed == ("key", "key")
    assert f.reason == "key is spent, but a->g still needs it"


def test_reason_joins_several_needers():
    lv = _lv({"start": "a", "goal": {"room": "g"},
              "rooms": {"a": {"items": ["key"]}, "h": {}, "p": {}, "g": {}},
              "exits": [{"from": "a", "to": "g", "requires": "key"},
                        {"from": "a", "to": "h", "requires": "key"},
                        {"from": "h", "to": "g"},
                        {"from": "a", "to": "p", "requires": "key", "consumes": "key"}]})
    f = [f for f in analyze(lv).fatal_moves if f.label == "open a->p"][0]
    assert f.reason == ("key is spent, but a->g still needs it; "
                        "key is spent, but a->h still needs it")


def test_render_lines_pinned():
    lv = _lv({"start": "a", "goal": {"room": "c"},
              "rooms": {"a": {}, "b": {"items": ["coin"]}, "c": {}}, "exits": []})
    out = render(analyze(lv)).splitlines()
    assert out[0] == "t: UNBEATABLE  (1 state; the goal cannot be reached from the start)"
    assert "Warning: room 'b' is never reachable" in out
    assert "Warning: item 'b/coin#0' is never picked up" in out
    ok = render(analyze(load_level("levels/one-key-two-doors.yaml"))).splitlines()
    assert ok[0] == "one-key-two-doors: OK  (10 states, no softlocks)"
    assert "Shortest walkthrough (2 moves): take key in kitchen, open kitchen->garden" in ok


def test_incomplete_limit_comes_from_level_max_states():
    r = analyze(load_level("levels-broken/one-key-two-doors.yaml"), max_states=4)
    assert r.max_states == 4 and "state limit 4 reached" in render(r)


def _manor():
    return analyze(load_level("levels-broken/the-manor.yaml"))


def test_reason_skips_exits_whose_door_is_already_open():
    cellar = [f for f in _manor().fatal_moves if f.label == "open hall->cellar"]
    assert len(cellar) == 6
    opened = [f for f in cellar if "open hall->study" in f.path]
    assert opened
    assert {f.reason for f in opened} == {"key is spent, but library->gallery still needs it"}
    first = [f for f in cellar if f.path == ("take key in hall",)]
    assert [f.reason for f in first] == [
        "key is spent, but hall->study still needs it; "
        "key is spent, but library->gallery still needs it"]


def test_render_groups_fatal_moves_by_ref():
    r = _manor()
    assert len(r.fatal_moves) > 1
    out = render(r)
    lines = out.splitlines()
    assert lines[0].endswith(f"1 fatal move in {len(r.fatal_moves)} situations)")
    i = lines.index("Fatal move: open hall->cellar  (fatal in 6 different situations; the shortest is shown)")
    assert lines[i + 1] == "  how to get there: take key in hall"
    assert lines[i + 2] == ("  why: key is spent, but hall->study still needs it; "
                            "key is spent, but library->gallery still needs it")
    refs = {f.ref for f in r.fatal_moves}
    assert out.count("Fatal move:") == len(refs)


def test_reaching_the_goal_ends_the_level():
    lv = _lv({"start": "a", "goal": {"room": "g"}, "rooms": {"a": {}, "g": {}, "pit": {}},
              "exits": [{"from": "a", "to": "g"}, {"from": "g", "to": "pit"}]})
    r = analyze(lv)
    assert r.verdict == "OK" and r.traps == () and r.fatal_moves == ()
    assert r.states == 2 and r.walkthrough == ("go a->g",)
    assert r.dead_rooms == ("pit",)


def test_start_is_goal_with_one_way_exit_is_ok():
    lv = _lv({"start": "a", "goal": {"room": "a"}, "rooms": {"a": {}, "pit": {}},
              "exits": [{"from": "a", "to": "pit"}]})
    r = analyze(lv)
    assert r.verdict == "OK" and r.states == 1 and r.walkthrough == ()


def _reasons(r, label):
    return [f.reason for f in r.fatal_moves if f.label == label]


def test_reason_flag_set_by_action_closes_an_exit():
    lv = _lv({"start": "hall", "goal": {"room": "exit"}, "rooms": {"hall": {}, "exit": {}},
              "exits": [{"from": "hall", "to": "exit", "requires": "not alarm"}],
              "actions": [{"id": "trip_alarm", "room": "hall", "sets": "alarm"}]})
    assert _reasons(analyze(lv), "do trip_alarm") == [
        "flag 'alarm' is now set, but hall->exit needs it unset"]


def test_reason_flag_set_by_two_way_exit():
    lv = _lv({"start": "a", "goal": {"room": "g"}, "rooms": {"a": {}, "b": {}, "g": {}},
              "exits": [{"from": "a", "to": "b", "both": True, "sets": "seen"},
                        {"from": "a", "to": "g", "requires": "not seen"}]})
    assert _reasons(analyze(lv), "go a->b") == ["flag 'seen' is now set, but a->g needs it unset"]


def test_reason_item_pickup_closes_an_exit():
    lv = _lv({"start": "a", "goal": {"room": "g"}, "rooms": {"a": {"items": ["cursed"]}, "g": {}},
              "exits": [{"from": "a", "to": "g", "requires": "not cursed"}]})
    assert _reasons(analyze(lv), "take cursed in a") == [
        "item 'cursed' is now carried, but a->g needs it absent"]


def test_reason_goal_needs_the_spent_item():
    lv = _lv({"start": "a", "goal": {"room": "g", "requires": "key"},
              "rooms": {"a": {"items": ["key"]}, "b": {}, "g": {}},
              "exits": [{"from": "a", "to": "b", "both": True, "consumes": "key"},
                        {"from": "a", "to": "g", "both": True}]})
    assert _reasons(analyze(lv), "open a->b") == ["key is spent, but the goal still needs it"]


def test_reason_names_the_goal_for_a_flag():
    lv = _lv({"start": "a", "goal": {"room": "g", "requires": "not used"},
              "rooms": {"a": {}, "g": {}},
              "exits": [{"from": "a", "to": "g"}],
              "actions": [{"id": "pull", "room": "a", "sets": "used"}]})
    assert _reasons(analyze(lv), "do pull") == ["flag 'used' is now set, but the goal needs it unset"]


def test_reason_fallback_text_depends_on_the_kind_of_move():
    # `wave` sets a flag that nothing needs, so neither reason query finds anything for it
    from softlock.checks import _reason
    from softlock.expand import expand
    from softlock.store import build_store
    lv = _lv({"start": "a", "goal": {"room": "g"}, "rooms": {"a": {}, "g": {}},
              "exits": [{"from": "a", "to": "g"}],
              "actions": [{"id": "wave", "room": "a", "sets": "waved"}]})
    g = expand(lv)
    m = next(m for m in g.moves if m.label == "do wave")
    db = build_store(lv, g)
    try:
        assert _reason(db, m.src, m.dst, "a", "do") == "after this move the goal can no longer be reached"
        assert _reason(db, m.src, m.dst, "a", "take") == "after this move the goal can no longer be reached"
        assert _reason(db, m.src, m.dst, "a", "go") == "after this move the goal can no longer be reached"  # it is still in a
    finally:
        db.close()


def test_reason_does_not_blame_the_other_side_of_the_same_door():
    from softlock.checks import Q_REASON
    from softlock.expand import expand
    from softlock.store import build_store
    lv = _lv({"start": "hall", "goal": {"room": "tower"},
              "rooms": {"hall": {"items": ["key"]}, "cellar": {}, "attic": {"items": ["key"]},
                        "tower": {}},
              "exits": [{"from": "hall", "to": "cellar", "both": True, "consumes": "key",
                         "sets": "visited"},
                        {"from": "hall", "to": "attic", "both": True, "requires": "not visited"},
                        {"from": "hall", "to": "tower", "consumes": "key"}]})
    db = build_store(lv, expand(lv))
    try:
        from softlock.checks import run_checks
        r = run_checks(db)
        f = [f for f in r.fatal_moves if f.label == "open hall->cellar"][0]
        rows = [dict(x) for x in db.execute(Q_REASON, {"src": f.src, "dst": f.dst}).fetchall()]
    finally:
        db.close()
    assert rows == [{"lost": "key", "needed_by": "hall->tower"}]
    # hall->attic and attic->hall are one two-way passage: named once, by its first exit id
    assert f.reason == ("key is spent, but hall->tower still needs it; "
                        "flag 'visited' is now set, but attic->hall needs it unset")


def test_reason_skips_an_action_whose_flags_are_already_set():
    lv = _lv({"start": "hall", "goal": {"room": "tower"},
              "rooms": {"hall": {"items": ["key", "key"]}, "tower": {}, "pit": {}},
              "exits": [{"from": "hall", "to": "tower", "requires": "wound", "consumes": "key"},
                        {"from": "hall", "to": "pit", "consumes": "key"},
                        {"from": "pit", "to": "hall"}],
              "actions": [{"id": "wind_clock", "room": "hall", "consumes": "key", "sets": "wound"}]})
    pit = [f for f in analyze(lv).fatal_moves if f.label == "open hall->pit"]
    wound = [f for f in pit if "do wind_clock" in f.path]
    assert wound and {f.reason for f in wound} == {"key is spent, but hall->tower still needs it"}
    unwound = [f for f in pit if "do wind_clock" not in f.path]
    assert unwound and {f.reason for f in unwound} == {
        "key is spent, but hall->tower still needs it; key is spent, but wind_clock still needs it"}


def test_setting_a_positively_required_flag_is_not_a_reason():
    lv = _lv({"start": "hall", "goal": {"room": "g"}, "rooms": {"hall": {}, "pit": {}, "g": {}},
              "exits": [{"from": "hall", "to": "pit", "sets": "alarm"},
                        {"from": "hall", "to": "g", "requires": "alarm"}],
              "actions": [{"id": "ring", "room": "hall", "sets": "alarm"}]})
    pit = [f for f in analyze(lv).fatal_moves if f.label == "go hall->pit" and f.path == ()]
    assert [f.reason for f in pit] == ["no way back from pit"]


def _two_keys_and_a_pit():
    return _lv({"start": "a", "goal": {"room": "g", "requires": "key"},
                "rooms": {"a": {"items": ["key", "key"]}, "pit": {}, "g": {}},
                "exits": [{"from": "a", "to": "pit", "consumes": "key"},
                          {"from": "a", "to": "g", "both": True}]})


def test_goal_is_not_blamed_while_a_copy_of_the_item_is_still_carried():
    pit = [f for f in analyze(_two_keys_and_a_pit()).fatal_moves if f.label == "open a->pit"]
    two = [f for f in pit if f.path == ("take key in a", "take key in a")]
    assert [f.reason for f in two] == ["no way back from pit"]


def test_goal_is_blamed_when_the_last_copy_is_spent():
    pit = [f for f in analyze(_two_keys_and_a_pit()).fatal_moves if f.label == "open a->pit"]
    one = [f for f in pit if f.path == ("take key in a",)]
    assert [f.reason for f in one] == ["key is spent, but the goal still needs it"]


def _fatal_moves_three_ways(level):
    """(src, dst, label) of every fatal move: from the marks, from the paths, from the paths alone."""
    from softlock.checks import Q_FATAL_MOVES, Q_FATAL_PATHS
    from softlock.expand import expand
    from softlock.store import build_store
    graph = expand(level)
    assert graph.complete
    db = build_store(level, graph)

    def rows(q):
        return [(r["src"], r["dst"], r["label"]) for r in db.execute(q).fetchall()]

    try:
        marks, paths = rows(Q_FATAL_MOVES), rows(Q_FATAL_PATHS)
        db.execute("MATCH (s:State) REMOVE s.winnable")
        assert rows(Q_FATAL_MOVES) == []
        return marks, paths, rows(Q_FATAL_PATHS)
    finally:
        db.close()


def test_fatal_paths_equal_the_marks_on_every_shipped_level():
    files = [p for d in ("levels", "levels-broken") for p in sorted(Path(d).glob("*.yaml"))
             if p.name != "expected.yaml"]
    assert len(files) >= 8
    for p in files:
        marks, paths, unmarked = _fatal_moves_three_ways(load_level(p))
        assert marks == paths == unmarked, p
        assert bool(marks) == (p.parent.name == "levels-broken"), p


def test_fatal_paths_equal_the_marks_on_generated_levels():
    from softlock.gen import generate
    found = 0
    for seed in range(1, 41):
        marks, paths, unmarked = _fatal_moves_three_ways(generate(seed))
        assert marks == paths == unmarked, seed
        found += len(marks)
    assert found > 0


def test_fatal_paths_of_an_unbeatable_level_and_of_a_start_at_the_goal():
    stuck = _lv({"start": "a", "goal": {"room": "c"}, "rooms": {"a": {}, "b": {}, "c": {}},
                 "exits": [{"from": "a", "to": "b", "both": True}]})
    assert analyze(stuck).verdict == "UNBEATABLE"
    done = _lv({"start": "a", "goal": {"room": "a"}, "rooms": {"a": {}, "pit": {}},
                "exits": [{"from": "a", "to": "pit"}]})
    for level in (stuck, done):
        assert _fatal_moves_three_ways(level) == ([], [], [])


def _only_reason(exits, inventory="[]"):
    report = analyze(parse_level_text(
        f"start: a\ngoal: {{room: g}}\nrooms: {{a: {{}}, b: {{}}, g: {{}}}}\ninventory: {inventory}\nexits: [{exits}]\n", "back"))
    (move,) = report.fatal_moves
    return move.label, move.reason


LOST = "after this move the goal can no longer be reached"


def test_a_way_back_is_not_called_no_way_back():
    # it costs the key; it costs a coin that nothing else needs; it is free, but sets a flag; there is none
    assert _only_reason("{from: a, to: b}, {from: b, to: a, requires: key, consumes: key}, {from: a, to: g, requires: key}", "[key]") == ("go a->b", LOST)
    assert _only_reason("{from: a, to: b}, {from: b, to: a, requires: coin, consumes: coin, sets: wet}, {from: a, to: g, requires: not wet}", "[coin]") == ("go a->b", LOST)
    assert _only_reason("{from: a, to: b}, {from: b, to: a, sets: wet}, {from: a, to: g, requires: not wet}") == ("go a->b", LOST)
    assert _only_reason("{from: a, to: b}, {from: a, to: g}") == ("go a->b", "no way back from b")


def test_an_exit_that_needs_the_item_gone_does_not_still_need_it():
    report = analyze(parse_level_text(
        "start: a\ngoal: {room: g}\nrooms: {a: {}, b: {}, c: {}, g: {}}\ninventory: [key, lamp]\n"
        "exits: [{from: a, to: b, requires: key, consumes: key, sets: wet}, {from: b, to: a}, {from: a, to: c, requires: not key or lamp}, {from: c, to: g, requires: not wet}]\n", "dry"))
    assert [f.reason for f in report.fatal_moves] == ["flag 'wet' is now set, but c->g needs it unset"]
