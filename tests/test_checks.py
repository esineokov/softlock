from softlock.model import load_level, parse_level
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
