import sys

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


def _well_shortest():
    from softlock.checks import analyze
    return analyze(load_level("levels/the-well.yaml")).walkthrough  # Q_SHORTEST, as `check` prints


class _Spy:
    """Wrap subprocess.Popen in the CLI to see the worker processes it started."""

    def __init__(self, monkeypatch, command=None):
        import subprocess

        import softlock.cli as cli
        self.procs = []
        self.cmds = []
        real = subprocess.Popen

        def popen(cmd, *a, **k):
            self.cmds.append(list(cmd))
            p = real(command or cmd, *a, **k)
            self.procs.append(p)
            return p
        monkeypatch.setattr(cli.subprocess, "Popen", popen)


def test_walk_timeout_default():
    import softlock.cli as cli
    assert cli.WALK_TIMEOUT_S == 10


def test_solve_the_manor_shows_three_walkthroughs(monkeypatch, capsys):
    spy = _Spy(monkeypatch)
    assert main(["solve", "levels/the-manor.yaml", "--timeout", "600"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "the-manor: 3 walkthroughs, shortest first"
    assert [x[:3] for x in out[1:]] == ["1. ", "2. ", "3. "]
    assert len(spy.procs) == 1 and spy.procs[0].poll() == 0
    assert spy.cmds[0][:4] == [sys.executable, "-P", "-m", "softlock._walk_worker"]


@pytest.mark.parametrize("level", ["levels/the-well.yaml", "levels/the-manor.yaml"])
@pytest.mark.parametrize("k", [1, 3])
def test_solve_walkthrough_1_is_the_one_check_prints(level, k, capsys):
    from softlock.checks import analyze
    shortest = analyze(load_level(level)).walkthrough
    assert main(["solve", level, "-k", str(k), "--timeout", "600"]) == 0
    lines = [x.split(". ", 1)[1] for x in capsys.readouterr().out.splitlines() if x[:1].isdigit()]
    assert lines[0] == ", ".join(shortest)
    assert len(lines) == k and len(set(lines)) == len(lines)
    assert [x.count(", ") for x in lines] == sorted(x.count(", ") for x in lines)


def test_solve_popen_failure_falls_back(monkeypatch, capsys):
    import softlock.cli as cli

    def broken(*a, **k):
        raise OSError("no such interpreter")
    monkeypatch.setattr(cli.subprocess, "Popen", broken)
    assert main(["solve", "levels/the-well.yaml"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "the-well: 1 walkthrough, shortest first",
        "1. " + ", ".join(_well_shortest()),
        "Note: alternative walkthroughs could not be computed (cannot start the worker: no such interpreter).",
    ]


def test_ctrl_c_exits_130_without_traceback(monkeypatch, capsys):
    import softlock.cli as cli

    def interrupted(*a, **k):
        raise KeyboardInterrupt
    monkeypatch.setattr(cli, "run_checks", interrupted)
    assert main(["solve", "levels/the-well.yaml"]) == 130
    captured = capsys.readouterr()
    assert captured.err == "interrupted\n" and "Traceback" not in captured.out


def test_two_stacks_example_level():
    from softlock.checks import analyze
    r = analyze(load_level("levels-extra/two-stacks.yaml"))
    assert (r.verdict, r.states, r.walkthrough) == ("OK", 200, ("go a->g",))


def test_solve_k1_runs_no_worker(monkeypatch, capsys):
    spy = _Spy(monkeypatch)
    assert main(["solve", "levels/the-well.yaml", "-k", "1"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "the-well: 1 walkthrough, shortest first", "1. " + ", ".join(_well_shortest())]
    assert spy.procs == []


def test_solve_timeout_kills_the_worker_and_shows_the_shortest(monkeypatch, capsys):
    import sys
    spy = _Spy(monkeypatch, [sys.executable, "-c", "import time; time.sleep(60)"])
    assert main(["solve", "levels/the-well.yaml", "--timeout", "1"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "the-well: 1 walkthrough, shortest first",
        "1. " + ", ".join(_well_shortest()),
        "Note: alternative walkthroughs took longer than 1 s and were skipped; showing the shortest one.",
    ]
    assert len(spy.procs) == 1 and spy.procs[0].poll() is not None  # killed and reaped


@pytest.mark.parametrize("code, reason", [
    ("import sys; sys.exit(3)", "the worker exited with code 3 and no result"),
    ("print('not json')", "the worker returned no readable result"),
    ("import json; print(json.dumps({'error': 'boom'})); raise SystemExit(1)", "boom"),
])
def test_solve_worker_failure_falls_back(monkeypatch, capsys, code, reason):
    import sys
    spy = _Spy(monkeypatch, [sys.executable, "-c", code])
    assert main(["solve", "levels/the-well.yaml"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "the-well: 1 walkthrough, shortest first",
        "1. " + ", ".join(_well_shortest()),
        f"Note: alternative walkthroughs could not be computed ({reason}).",
    ]
    assert spy.procs[0].poll() is not None


def test_worker_reports_errors_as_json(tmp_path, capfd):
    import json

    from softlock import _walk_worker
    assert _walk_worker.main([str(tmp_path / "missing.yaml"), "3"]) == 1
    out, err = capfd.readouterr()
    assert "missing.yaml" in json.loads(out)["error"] and err == ""
    assert _walk_worker.main(["levels/the-well.yaml", "3"]) == 0
    assert json.loads(capfd.readouterr().out) == {"walks": [list(w) for w in WELL_3]}


@pytest.mark.parametrize("t", ["0", "601", "x"])
def test_solve_timeout_out_of_range(t, capsys):
    with pytest.raises(SystemExit) as e:
        main(["solve", "levels/the-well.yaml", "--timeout", t])
    assert e.value.code == 2


def test_walkthroughs_rejects_bad_k():
    lv = load_level("levels/the-well.yaml")
    db = build_store(lv, expand(lv))
    for k in (0, 21, "3", True):
        with pytest.raises(ValueError):
            walkthroughs(db, k=k)


def test_solve_and_explain_cli(capsys):
    assert main(["solve", "levels/one-key-two-doors.yaml", "--timeout", "600"]) == 0
    assert "1. take key in kitchen, open kitchen->garden" in capsys.readouterr().out
    assert main(["explain", "levels-broken/one-key-two-doors.yaml"]) == 1
    out = capsys.readouterr().out
    assert "open kitchen->cellar" in out and "cellar" in out


def test_solve_k_limits_count(capsys):
    assert main(["solve", "levels/the-well.yaml", "-k", "2", "--timeout", "600"]) == 0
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
    assert main(["solve", "levels-broken/the-well.yaml", "--timeout", "600"]) == 0
    out = capsys.readouterr().out
    assert "1. " in out
    assert "Note: this level has a softlock; run 'softlock check' for the fatal move." in out


def test_solve_clean_level_has_no_note(capsys):
    assert main(["solve", "levels/the-well.yaml", "--timeout", "600"]) == 0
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
