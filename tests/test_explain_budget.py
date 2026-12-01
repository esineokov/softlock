"""Explanation budget: only the first MAX_EXPLAINED fatal moves get a path and a reason."""

from pathlib import Path

import softlock.checks as ch
from softlock.checks import analyze
from softlock.cli import main
from softlock.model import load_level, parse_level_text
from softlock.report import render

# Fatal moves in (src, label) order: (0, go a->pit), (1, go a->pit), (1, open a->cellar).
TWO_REFS = """\
name: two-refs
start: a
goal: {room: g}
rooms: {a: {items: [key]}, pit: {}, cellar: {}, g: {}}
exits:
  - {from: a, to: pit}
  - {from: a, to: cellar, requires: key, consumes: key}
  - {from: a, to: g, requires: key}
"""


def test_default_budget():
    assert ch.MAX_EXPLAINED == 200


def test_only_the_first_fatal_moves_are_explained(monkeypatch):
    monkeypatch.setattr(ch, "MAX_EXPLAINED", 1)
    r = analyze(parse_level_text(TWO_REFS, "t"))
    assert r.verdict == "SOFTLOCK" and r.explained == 1
    assert [(f.src, f.label) for f in r.fatal_moves] == [
        (0, "go a->pit"), (1, "go a->pit"), (1, "open a->cellar")]
    first, *rest = r.fatal_moves
    assert first.path == () and first.reason == "no way back from pit"
    assert all(f.path is None and f.reason is None for f in rest)
    assert rest[1].consumed == ("key",) and rest[1].ref == "a->cellar"  # still there for suggest

    text = render(r)
    assert text.splitlines()[0] == "two-refs: SOFTLOCK  (6 states, 3 trap states, 2 fatal moves)"
    assert "Fatal move: go a->pit  (fatal in 2 different situations; the shortest is shown)" in text
    assert "  how to get there: from the start\n  why: no way back from pit" in text
    assert ("Fatal move: open a->cellar\n  how to get there: (not computed)\n  why: (not computed)") in text
    assert text.splitlines()[-1] == (
        "Note: 1 of 3 fatal moves, counted in every situation, were explained (limit 1); "
        "the verdict and the list of fatal moves are complete.")


def test_group_shows_an_explained_member(monkeypatch):
    # the-manor (broken): 6 fatal moves, all `open hall->cellar`
    monkeypatch.setattr(ch, "MAX_EXPLAINED", 2)
    r = analyze(load_level("levels-broken/the-manor.yaml"))
    assert r.explained == 2 and len(r.fatal_moves) == 6
    text = render(r)
    assert "(fatal in 6 different situations; the shortest is shown)" in text
    assert "(not computed)" not in text
    assert "Note: 2 of 6 fatal moves, counted in every situation, were explained (limit 2)" in text


def test_demo_levels_are_fully_explained():
    for p in sorted(Path("levels-broken").glob("*.yaml")):
        if p.name == "expected.yaml":
            continue
        r = analyze(load_level(p))
        assert r.explained == len(r.fatal_moves) > 0
        assert all(f.path is not None and f.reason is not None for f in r.fatal_moves)
        assert "Note:" not in render(r)


def test_cli_explain_suggest_and_picture_with_unexplained_moves(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(ch, "MAX_EXPLAINED", 1)
    p = tmp_path / "two-refs.yaml"
    p.write_text(TWO_REFS, encoding="utf-8")
    assert main(["explain", str(p)]) == 1
    out = capsys.readouterr().out
    assert "Note: 1 of 3 fatal moves, counted in every situation, were explained" in out and "Trap states (3)" in out
    assert main(["suggest", str(p)]) == 1
    # two separate traps (pit, cellar): no single edit fixes both, but every candidate was tried
    assert capsys.readouterr().out == "no single edit of the supported kinds fixes this level\n"
    assert main(["picture", str(p), "-o", str(tmp_path / "p.html")]) == 0
