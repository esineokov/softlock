import pytest

from softlock.checks import walkthroughs
from softlock.cli import main
from softlock.expand import expand
from softlock.model import load_level
from softlock.store import build_store


def test_k_walkthroughs():
    lv = load_level("levels/the-well.yaml")
    ws = walkthroughs(build_store(lv, expand(lv)), k=3)
    assert 1 <= len(ws) <= 3 and len(set(ws)) == len(ws)
    assert [len(w) for w in ws] == sorted(len(w) for w in ws)
    assert ws[0][-1] == "go yard->gate"


WELL_3 = [
    ("go yard->well_bottom", "take gem in well_bottom", "take rope in well_bottom",
     "go well_bottom->yard", "go yard->gate"),
    ("go yard->well_bottom", "take rope in well_bottom", "take gem in well_bottom",
     "go well_bottom->yard", "go yard->gate"),
    ("go yard->shed", "take rope in shed", "go shed->yard", "go yard->well_bottom",
     "take gem in well_bottom", "go well_bottom->yard", "go yard->gate"),
]


def test_exact_walkthroughs_and_stable():
    lv = load_level("levels/the-well.yaml")
    db = build_store(lv, expand(lv))
    assert walkthroughs(db, k=3) == WELL_3
    assert walkthroughs(db, k=3) == WELL_3
    assert walkthroughs(db, k=1) == WELL_3[:1]


def test_no_walkthrough_repeats_a_state():
    lv = load_level("levels/the-well.yaml")
    db = build_store(lv, expand(lv))
    ws = walkthroughs(db, k=20)
    assert len(ws) > 3
    for w in ws:
        sid = db.execute("MATCH (s:State {start: true}) RETURN s.id AS id").single()["id"]
        seen = [sid]
        for label in w:
            sid = db.execute("MATCH (:State {id: $a})-[m:MOVE {label: $l}]->(b:State) RETURN b.id AS id",
                             {"a": sid, "l": label}).single()["id"]
            seen.append(sid)
        assert len(set(seen)) == len(seen), w
    # the old detour (step into the shed and straight back) is gone
    assert not any("go yard->shed" in w and "take rope in shed" not in w for w in ws)


def test_walkthroughs_above_the_threshold_give_only_the_shortest(monkeypatch):
    import softlock.checks as ch
    lv = load_level("levels/the-well.yaml")  # 25 states
    db = build_store(lv, expand(lv))
    below = walkthroughs(db, k=3)
    assert below == WELL_3 and not below.alternatives_skipped and below.states == 25
    monkeypatch.setattr(ch, "WALK_MAX_STATES", 24)
    monkeypatch.setattr(ch, "Q_WALKTHROUGHS", "this is not run")  # the pooled query must not run
    above = walkthroughs(db, k=3)
    # the one walkthrough is Q_SHORTEST's, the same that `check` prints
    assert above == [ch.run_checks(db).walkthrough] and above.alternatives_skipped and above.states == 25
    assert above[0] in WELL_3[:2]


def test_solve_above_the_threshold_prints_one_walkthrough_and_a_note(monkeypatch, capsys):
    import softlock.checks as ch
    from softlock.checks import analyze
    shortest = analyze(load_level("levels/the-well.yaml")).walkthrough
    monkeypatch.setattr(ch, "WALK_MAX_STATES", 24)
    assert main(["solve", "levels/the-well.yaml"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out == [
        "the-well: 1 walkthrough, shortest first",
        "1. " + ", ".join(shortest),
        "Note: this level has 25 states; alternative walkthroughs are skipped above 24 states.",
    ]


def test_walk_threshold_default():
    import softlock.checks as ch
    assert ch.WALK_MAX_STATES == 100


def test_walkthroughs_rejects_bad_k():
    lv = load_level("levels/the-well.yaml")
    db = build_store(lv, expand(lv))
    for k in (0, 21, "3", True):
        with pytest.raises(ValueError):
            walkthroughs(db, k=k)


def test_solve_and_explain_cli(capsys):
    assert main(["solve", "levels/one-key-two-doors.yaml"]) == 0
    assert "1. take key in kitchen, open kitchen->garden" in capsys.readouterr().out
    assert main(["explain", "levels-broken/one-key-two-doors.yaml"]) == 1
    out = capsys.readouterr().out
    assert "open kitchen->cellar" in out and "cellar" in out


def test_solve_k_limits_count(capsys):
    assert main(["solve", "levels/the-well.yaml", "-k", "2"]) == 0
    lines = [x for x in capsys.readouterr().out.splitlines() if x[:1].isdigit()]
    assert len(lines) == 2


@pytest.mark.parametrize("k", ["0", "21", "x"])
def test_solve_k_out_of_range(k, capsys):
    with pytest.raises(SystemExit) as e:
        main(["solve", "levels/the-well.yaml", "-k", k])
    assert e.value.code == 2


UNBEATABLE = """\
name: locked-out
start: a
goal: {room: b}
rooms:
  a: {}
  b: {}
  c: {items: [key]}
exits:
  - {from: a, to: b, requires: key}
"""

GOAL_AT_START = """\
name: already-there
start: a
goal: {room: a}
rooms:
  a: {}
"""

BIG = """\
name: big
start: a
goal: {room: b}
rooms:
  a: {items: [x, y, z]}
  b: {}
exits:
  - {from: a, to: b, both: true}
"""


def _write(tmp_path, text):
    p = tmp_path / "lv.yaml"
    p.write_text(text)
    return str(p)


def test_solve_unbeatable(tmp_path, capsys):
    assert main(["solve", _write(tmp_path, UNBEATABLE)]) == 1
    assert "no walkthrough exists" in capsys.readouterr().out


def test_explain_unbeatable(tmp_path, capsys):
    assert main(["explain", _write(tmp_path, UNBEATABLE)]) == 1
    out = capsys.readouterr().out
    assert "UNBEATABLE" in out and "Fatal move" not in out


def test_solve_start_is_goal(tmp_path, capsys):
    assert main(["solve", _write(tmp_path, GOAL_AT_START)]) == 0
    assert "1. (no moves: the start is already the goal)" in capsys.readouterr().out


def test_incomplete_solve_and_explain(tmp_path, capsys, monkeypatch):
    import softlock.cli as cli
    monkeypatch.setattr(cli, "DEFAULT_MAX_STATES", 3)
    path = _write(tmp_path, BIG)
    for cmd in ("solve", "explain"):
        assert main([cmd, path]) == 2
        out = capsys.readouterr().out
        assert "INCOMPLETE" in out and "1." not in out and "trap" not in out.lower()


def test_explain_clean_level(capsys):
    assert main(["explain", "levels/the-well.yaml"]) == 0
    assert "nothing to explain" in capsys.readouterr().out


def test_explain_lists_trap_states(capsys):
    assert main(["explain", "levels-broken/the-well.yaml"]) == 1
    out = capsys.readouterr().out
    assert "Fatal move: go yard->well_bottom" in out
    assert "how to get there: from the start" in out
    assert "Trap states" in out and "well_bottom" in out


def test_bad_level_file(capsys):
    assert main(["solve", "levels/nope.yaml"]) == 2
    assert "error:" in capsys.readouterr().err


def test_solve_softlock_level_notes_softlock(capsys):
    assert main(["solve", "levels-broken/the-well.yaml"]) == 0
    out = capsys.readouterr().out
    assert "1. " in out
    assert "Note: this level has a softlock; run 'softlock check' for the fatal move." in out


def test_solve_clean_level_has_no_note(capsys):
    assert main(["solve", "levels/the-well.yaml"]) == 0
    assert "Note:" not in capsys.readouterr().out


DEAD_ROOM = """name: has-dead-room
start: a
goal: {room: b}
rooms:
  a: {}
  b: {}
  c: {}
exits:
  - {from: a, to: b}
"""


def test_explain_clean_level_prints_warnings(tmp_path, capsys):
    assert main(["explain", _write(tmp_path, DEAD_ROOM)]) == 0
    out = capsys.readouterr().out
    assert "nothing to explain" in out
    assert "Warning: room 'c' is never reachable" in out
