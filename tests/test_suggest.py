from softlock import suggest as suggest_module
from softlock.checks import analyze
from softlock.cli import main
from softlock.model import load_level, parse_level_text
from softlock.suggest import Suggestions, find_fixes, suggest


def test_suggestions_fix_the_level():
    s = suggest(load_level("levels-broken/one-key-two-doors.yaml"))
    assert "add one more 'key' to kitchen" in s
    assert "make yard->well_bottom two-way" in suggest(load_level("levels-broken/the-well.yaml"))
    assert suggest(load_level("levels/the-well.yaml")) == []


def test_exact_suggestions_and_order():
    assert suggest(load_level("levels-broken/one-key-two-doors.yaml")) == [
        "add one more 'key' to kitchen",
        "make kitchen->cellar not consume 'key'",
    ]
    assert suggest(load_level("levels-broken/the-well.yaml")) == [
        "make yard->well_bottom two-way", "make yard->well_bottom require 'rope'"]


def test_a_guard_is_found_for_zork_and_it_is_the_rule_of_the_fixed_level():
    assert suggest(load_level("levels-broken/zork-1-egg.yaml")) == ["make kill_the_thief require 'thief_has_egg'"]
    rule = next(a for a in load_level("levels/zork-1-egg.yaml").actions if a.id == "kill_the_thief")
    assert "thief_has_egg" in rule.requires.names()


def test_an_edit_that_only_makes_the_move_impossible_is_no_fix():
    level = parse_level_text(
        "start: a\ngoal: {room: b}\nrooms: {a: {}, b: {}, pit: {items: [bone]}}\n"
        "exits: [{from: a, to: b}, {from: a, to: pit}]\n", "pit")
    assert analyze(level).verdict == "SOFTLOCK"
    assert suggest(level) == ["make a->pit two-way"]  # asking for the bone would close the pit for good


def test_one_side_of_a_two_way_rule_gets_no_guard():
    level = parse_level_text(
        "start: a\ngoal: {room: b}\nrooms: {a: {items: [rope]}, b: {}, pit: {}}\n"
        "exits: [{from: a, to: b, requires: not muddy}, {from: a, to: pit, both: true, sets: muddy}]\n", "mud")
    assert analyze(level).verdict == "SOFTLOCK"
    assert not any("require" in s for s in suggest(level))


def test_limit_is_applied_after_ordering():
    level = load_level("levels-broken/one-key-two-doors.yaml")
    assert suggest(level, limit=1) == ["add one more 'key' to kitchen"]


def test_every_suggested_edit_really_fixes_the_level():
    for name in ("one-key-two-doors", "the-well", "the-manor"):
        level = load_level(f"levels-broken/{name}.yaml")
        report = analyze(level)
        assert report.verdict == "SOFTLOCK"
        edits = dict(suggest_module._candidates(level, report.fatal_moves))
        fixes = suggest(level, limit=50)
        assert fixes
        for text in fixes:
            assert analyze(edits[text]).verdict == "OK", text


def _counting(monkeypatch):
    calls = []
    real = suggest_module.analyze
    monkeypatch.setattr(suggest_module, "analyze", lambda lv: calls.append(1) or real(lv))
    return calls


def test_budget_is_exact_without_a_report(monkeypatch):
    calls = _counting(monkeypatch)
    level = load_level("levels-broken/one-key-two-doors.yaml")
    r = find_fixes(level, limit=50, max_checks=1)
    assert len(calls) == 1 and r.checks == 1
    assert r.fixes == () and r.exhausted and r.verdict == "SOFTLOCK"


def test_budget_with_a_report_counts_only_candidates(monkeypatch):
    level = load_level("levels-broken/one-key-two-doors.yaml")
    report = analyze(level)
    calls = _counting(monkeypatch)
    r = find_fixes(level, limit=50, max_checks=1, report=report)
    assert len(calls) == 1 and r.checks == 1
    assert r.fixes == ("add one more 'key' to kitchen",) and r.exhausted


def test_not_exhausted_when_everything_was_tried_or_limit_reached():
    level = load_level("levels-broken/one-key-two-doors.yaml")
    assert not find_fixes(level, limit=50).exhausted
    assert not find_fixes(level, limit=1).exhausted
    assert find_fixes(level).checks == 3
    assert find_fixes(load_level("levels/the-well.yaml")) == Suggestions((), 1, False, "OK")


def test_the_full_check_is_asked_only_about_edits_that_may_help(monkeypatch):
    level = load_level("levels-broken/zork-1-dam.yaml")
    report = analyze(level)
    calls = _counting(monkeypatch)
    r = find_fixes(level, report=report)
    assert r.checks > 5 and len(calls) == len(r.fixes) == 1  # the others were sieved out without a store


def test_default_cap():
    assert suggest_module.MAX_CHECKS == 200


def _level(text):
    return parse_level_text(text, "t")


TWO_WAY = """
start: a
goal: {room: b}
rooms: {a: {}, b: {}}
exits:
  - {from: a, to: b, both: true}
"""


def test_already_two_way_is_not_a_candidate():
    level = _level(TWO_WAY)
    assert suggest_module._needs_reverse(level, level.exits[0]) is False


def test_gated_reverse_still_needs_a_free_one():
    level = _level("""
start: a
goal: {room: b}
rooms: {a: {}, b: {items: [rope]}}
exits:
  - {from: a, to: b}
  - {from: b, to: a, requires: rope}
""")
    assert suggest_module._needs_reverse(level, level.exits[0]) is True
    edited = suggest_module._two_way(level, level.exits[0])
    assert [e.id for e in edited.exits] == ["a->b", "b->a", "b->a#2"]
    assert edited.exits[2].door is None


def test_consuming_exit_made_two_way_shares_a_door():
    level = _level("""
start: a
goal: {room: b}
rooms: {a: {items: [key]}, b: {}}
exits:
  - {from: a, to: b, requires: key, consumes: key}
""")
    edited = suggest_module._two_way(level, level.exits[0])
    both = _level("""
start: a
goal: {room: b}
rooms: {a: {items: [key]}, b: {}}
exits:
  - {from: a, to: b, requires: key, consumes: key, both: true}
""")
    assert [(e.id, e.door) for e in edited.exits] == [(e.id, e.door) for e in both.exits]
    assert edited.exits[0].door == edited.exits[1].door == "a<->b"


def test_cli_budget_exhausted_is_not_reported_as_no_fix(capsys, monkeypatch):
    monkeypatch.setattr(
        "softlock.cli.find_fixes",
        lambda level, report=None: find_fixes(level, max_checks=0, report=report),
    )
    assert main(["suggest", "levels-broken/the-manor.yaml"]) == 1
    out = capsys.readouterr().out
    assert "stopped after 0 re-checks without finding a fix; untried edits remain" in out
    assert "no single edit" not in out


def test_cli_partial_list_mentions_the_budget(capsys, monkeypatch):
    monkeypatch.setattr(
        "softlock.cli.find_fixes",
        lambda level, report=None: Suggestions(("make a->b two-way",), 7, True, "SOFTLOCK"),
    )
    assert main(["suggest", "levels-broken/the-well.yaml"]) == 1
    out = capsys.readouterr().out
    assert "1. make a->b two-way" in out
    assert "(stopped after 7 re-checks; other fixes may exist)" in out


def test_non_softlock_levels_give_nothing():
    assert suggest(load_level("levels/one-key-two-doors.yaml")) == []


def test_cli_softlock(capsys):
    assert main(["suggest", "levels-broken/the-well.yaml"]) == 1
    out = capsys.readouterr().out
    assert "Single edits that remove every softlock:" in out
    assert "1. make yard->well_bottom two-way" in out


def test_cli_ok(capsys):
    assert main(["suggest", "levels/the-well.yaml"]) == 0
    assert "nothing to fix" in capsys.readouterr().out


def test_cli_unbeatable(tmp_path, capsys):
    p = tmp_path / "u.yaml"
    p.write_text("start: a\ngoal: {room: b}\nrooms: {a: {}, b: {}}\n", encoding="utf-8")
    assert main(["suggest", str(p)]) == 1
    assert "nothing to suggest: the level is UNBEATABLE" in capsys.readouterr().out


def test_cli_incomplete(capsys, monkeypatch):
    monkeypatch.setattr("softlock.cli.analyze", lambda lv: analyze(lv, max_states=1))
    assert main(["suggest", "levels-broken/the-well.yaml"]) == 2
    assert "nothing to suggest: the level is INCOMPLETE" in capsys.readouterr().out


def test_cli_no_fix_found(capsys, monkeypatch):
    monkeypatch.setattr(
        "softlock.cli.find_fixes", lambda level, report=None: Suggestions((), 3, False, "SOFTLOCK")
    )
    assert main(["suggest", "levels-broken/the-well.yaml"]) == 1
    assert "no single edit of the supported kinds fixes this level" in capsys.readouterr().out


def test_cli_bad_file(capsys):
    assert main(["suggest", "nope.yaml"]) == 2
    assert capsys.readouterr().err.startswith("error: ")
