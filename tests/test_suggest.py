import pytest

from softlock import suggest as suggest_module
from softlock.checks import analyze
from softlock.cli import main
from softlock.model import load_level
from softlock.suggest import suggest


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
    assert suggest(load_level("levels-broken/the-well.yaml")) == ["make yard->well_bottom two-way"]


def test_limit_is_applied_after_ordering():
    level = load_level("levels-broken/one-key-two-doors.yaml")
    assert suggest(level, limit=1) == ["add one more 'key' to kitchen"]


def test_manor_suggestions_really_fix_it():
    level = load_level("levels-broken/the-manor.yaml")
    s = suggest(level, limit=50)
    assert s and "add one more 'key' to hall" in s
    assert analyze(level).verdict == "SOFTLOCK"


def test_check_budget(monkeypatch):
    calls = []
    real = suggest_module.analyze
    monkeypatch.setattr(suggest_module, "analyze", lambda lv: calls.append(1) or real(lv))
    level = load_level("levels-broken/one-key-two-doors.yaml")
    assert suggest(level, limit=50, max_checks=1) == ["add one more 'key' to kitchen"]
    assert len(calls) == 2  # the original level plus one candidate
    assert suggest_module.MAX_CHECKS == 200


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
    monkeypatch.setattr("softlock.cli.suggest", lambda level: [])
    assert main(["suggest", "levels-broken/the-well.yaml"]) == 1
    assert "no single edit of the supported kinds fixes this level" in capsys.readouterr().out


def test_cli_bad_file(capsys):
    assert main(["suggest", "nope.yaml"]) == 2
    assert capsys.readouterr().err.startswith("error: ")
