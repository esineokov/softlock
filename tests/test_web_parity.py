"""The browser engine (web/engine.js on Relate WASM) must give the same answers as Python."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from softlock.checks import analyze
from softlock.model import load_level
from softlock.web import export_graph

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
REQUIRED = os.environ.get("SOFTLOCK_REQUIRE_NODE") == "1"
ALARM = ROOT / "tests" / "data" / "web" / "alarm.yaml"


def _browser_check(graph_path: Path) -> dict:
    if NODE is None:
        if REQUIRED:
            pytest.fail("node is required (SOFTLOCK_REQUIRE_NODE=1) but not on PATH")
        pytest.skip("node not installed")
    out = subprocess.run([NODE, "web/tests/check.mjs", str(graph_path)],
                         cwd=ROOT, capture_output=True, text=True, timeout=120, check=True)
    return json.loads(out.stdout)


def _assert_agrees(got: dict, r) -> None:
    assert got["verdict"] == r.verdict and got["states"] == r.states
    assert got["traps"] == list(r.traps)
    assert got["fatal"] == [{"label": f.label, "path": list(f.path), "reason": f.reason} for f in r.fatal_moves]
    assert got["deadRooms"] == list(r.dead_rooms) and got["deadItems"] == list(r.dead_items)
    if r.verdict == "OK":
        assert got["walkthrough"] == list(r.walkthrough)


@pytest.mark.parametrize("set_name,name", [(s, n) for s in ("levels", "levels-broken")
                                            for n in ("one-key-two-doors", "the-well", "the-manor",
                                                      "other-m-sector-3", "zork-1-egg", "zork-1-dam",
                                                      "zork-1-hades")])
def test_browser_engine_agrees_with_python(set_name, name):
    got = _browser_check(Path("web") / "data" / set_name / f"{name}.json")
    _assert_agrees(got, analyze(load_level(ROOT / set_name / f"{name}.yaml")))


def test_browser_engine_agrees_on_a_flag_reason(tmp_path):
    level = load_level(ALARM)
    graph = tmp_path / "alarm.json"
    graph.write_text(json.dumps(export_graph(level, "web")), encoding="utf-8")
    got = _browser_check(graph)
    r = analyze(level)
    assert r.verdict == "SOFTLOCK" and r.fatal_moves[0].reason.startswith("flag 'alarm' is now set")
    _assert_agrees(got, r)


def _parity_of(tmp_path, name: str):
    level = load_level(ROOT / "tests" / "data" / "web" / f"{name}.yaml")
    graph = tmp_path / f"{name}.json"
    graph.write_text(json.dumps(export_graph(level, "web")), encoding="utf-8")
    return _browser_check(graph), analyze(level)


def test_browser_engine_agrees_on_an_unbeatable_level_with_dead_content(tmp_path):
    got, r = _parity_of(tmp_path, "unbeatable")
    assert r.verdict == "UNBEATABLE" and r.dead_rooms and r.dead_items
    _assert_agrees(got, r)
    assert got["fatal"] == [] and got["walkthrough"] is None


def test_browser_engine_agrees_when_the_start_is_the_goal(tmp_path):
    got, r = _parity_of(tmp_path, "start-at-goal")
    assert r.verdict == "OK" and list(r.walkthrough) == []
    _assert_agrees(got, r)
    assert got["walkthrough"] == []


def test_browser_engine_agrees_when_there_is_a_way_back(tmp_path):
    got, r = _parity_of(tmp_path, "toll")
    reasons = {f.label: f.reason for f in r.fatal_moves}
    assert reasons["go gate->bridge"] == "after this move the goal can no longer be reached"
    _assert_agrees(got, r)


def _generated_cases():
    from softlock.web import pick_generated
    picked = [(lv, analyze(lv)) for lv in pick_generated()]
    first_softlock = next(lv for lv, r in picked if r.verdict == "SOFTLOCK")
    first_ok = next(lv for lv, r in picked if r.verdict == "OK")
    largest = max(picked, key=lambda p: p[1].states)[0]
    return [first_softlock, first_ok, largest]


@pytest.mark.parametrize("which", [0, 1, 2], ids=["first-softlock", "first-ok", "largest"])
def test_browser_engine_agrees_on_generated_levels(tmp_path, which):
    level = _generated_cases()[which]
    graph = tmp_path / f"{level.name}.json"
    graph.write_text(json.dumps(export_graph(level, "generated")), encoding="utf-8")
    _assert_agrees(_browser_check(graph), analyze(level))
