import json
from pathlib import Path

import pytest

from softlock.ask import EXAMPLES, answer
from softlock.checks import analyze
from softlock.cli import main
from softlock.expand import expand
from softlock.model import load_level, parse_level_text
from softlock.store import build_store, open_store

ROOT = Path(__file__).resolve().parent.parent
BROKEN = "levels-broken/one-key-two-doors.yaml"
STORE = "stores/levels-broken/one-key-two-doors"


def _db(path):
    level = load_level(ROOT / path)
    return build_store(level, expand(level))


def test_a_level_file_and_its_store_give_the_same_answer(capsys):
    q = "MATCH (s:State) WHERE s.winnable IS NULL RETURN s, s.id AS id ORDER BY id"
    outs = []
    for target in (BROKEN, STORE):
        assert main(["query", str(ROOT / target), q]) == 0
        outs.append(capsys.readouterr())
    assert outs[0].out == outs[1].out == "s: state 2 (cellar)\nid: 2\n\ns: state 4 (kitchen)\nid: 4\n\n2 rows\n"
    assert "fresh graph of one-key-two-doors in memory (5 states)" in outs[0].err and "(read-only)" in outs[1].err


def test_a_store_is_opened_read_only(capsys):
    before = {p.name: p.read_bytes() for p in (ROOT / STORE).rglob("*") if p.is_file()}
    assert main(["query", str(ROOT / STORE), "CREATE (:Ghost)"]) == 2
    assert capsys.readouterr().err.splitlines()[-1].startswith("error: ")
    assert before == {p.name: p.read_bytes() for p in (ROOT / STORE).rglob("*") if p.is_file()}


def test_an_incomplete_graph_says_so(tmp_path, capsys, monkeypatch):
    level = load_level(ROOT / BROKEN)
    build_store(level, expand(level, 3), tmp_path / "cut", 3).close()
    assert main(["query", str(tmp_path / "cut"), "MATCH (s:State) RETURN count(s) AS n"]) == 2
    got = capsys.readouterr()
    assert got.out == "n: 3\n1 row\n" and "INCOMPLETE" in got.err


@pytest.mark.parametrize("path", sorted(p.as_posix() for p in (ROOT / "levels-broken").glob("*.yaml") if p.stem != "expected"))
def test_every_way_of_the_example_leads_to_its_move(path):
    level = load_level(path)
    db = build_store(level, expand(level))
    try:
        rows = db.execute(EXAMPLES[1][1].replace("RETURN m.label AS fatal_move", "RETURN a.id AS src, m.label AS fatal_move")).fetchall()
    finally:
        db.close()
    report = analyze(level)
    assert {(r["src"], r["fatal_move"]) for r in rows} == {(f.src, f.label) for f in report.fatal_moves}
    for r in rows:
        assert r["way_to_it"].nodes[-1].properties["id"] == r["src"]


def test_an_item_that_closes_an_exit_or_opened_it_is_not_asked_for(capsys):
    level = parse_level_text("start: a\ngoal: {room: g, requires: lamp}\nrooms: {a: {items: [idol, lamp]}, g: {}}\nexits: [{from: a, to: g, requires: not idol}]\n", "idol")
    db = build_store(level, expand(level))
    try:
        assert answer(db, EXAMPLES[3][1]) == "0 rows"
    finally:
        db.close()
    manor = _db("levels-broken/the-manor.yaml")
    try:
        assert answer(manor, EXAMPLES[3][1]).splitlines()[:2] == ["item: key", "asked_for_by: hall->study, library->gallery"]
    finally:
        manor.close()


def test_values_are_written_in_words(capsys):
    assert main(["query", str(ROOT / BROKEN), "MATCH p = ANY SHORTEST (:State {start: true})-[:MOVE]->*(t:State {id: 2}) "
                 "MATCH (t)-[r:IN]->(room) RETURN p AS way, room, r, [1, 'a', null] AS list, [] AS none, true AS yes, 1.5 AS half"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "way: take key in kitchen -> open kitchen->cellar", "room: Room cellar", "r: IN", "list: 1, a, -", "none: -", "yes: true", "half: 1.5", "", "1 row"]
    db = _db(BROKEN)
    try:
        assert answer(db, "MATCH p = ANY SHORTEST (s:State {id: 0})-[:MOVE]->*(s) RETURN p") == "p: state 0 (kitchen)\n1 row"
        assert answer(db, "MATCH (s:Nothing) RETURN s") == "0 rows"
    finally:
        db.close()


def test_mistakes_end_with_an_error(capsys, tmp_path):
    assert main(["query", str(ROOT / BROKEN), "MATCH (s:State"]) == 2
    assert main(["query", str(tmp_path / "no.yaml"), "RETURN 1 AS one"]) == 2
    err = capsys.readouterr().err
    assert sum(line.startswith("error: ") for line in err.splitlines()) == 2 and "Traceback" not in err


def test_without_a_question_the_examples_are_printed_and_all_run(capsys):
    assert main(["query", BROKEN]) == 0
    out = capsys.readouterr().out
    db = _db("levels-broken/zork-1-egg.yaml")
    try:
        for title, cypher in EXAMPLES:
            assert title in out and cypher in out
            assert not answer(db, cypher).endswith("0 rows"), title
        assert answer(db, EXAMPLES[0][1]) == "fatal_move: do kill_the_thief\n1 row"
        assert "rooms: 16" in answer(db, EXAMPLES[2][1])
    finally:
        db.close()


@pytest.mark.parametrize("path", ["levels-broken/the-manor.yaml", "levels-broken/zork-1-egg.yaml", "levels/one-key-two-doors.yaml",
                                  "levels-broken/other-m-sector-3.yaml"])
def test_the_links_of_a_situation_say_what_its_properties_say(path):
    level = load_level(ROOT / path)
    graph = expand(level)
    db = build_store(level, graph)
    try:
        rows = {r["id"]: r for r in db.execute(
            "MATCH (s:State) "
            "OPTIONAL MATCH (s)-[h:HOLDS]->(k:ItemKind) WITH s, collect([k.name, h.count]) AS holds "
            "OPTIONAL MATCH (s)-[:HAS]->(f:Flag) WITH s, holds, collect(f.name) AS has "
            "OPTIONAL MATCH (s)-[:OPENED]->(x:Exit) "
            "RETURN s.id AS id, s.inv AS inv, s.flags AS flags, holds, has, collect(x.id) AS opened").fetchall()}
    finally:
        db.close()
    assert len(rows) == len(graph.states)
    doors = {e.id: f"open:{e.door}" for e in level.exits if e.door}
    for r in rows.values():
        held = {name: count for name, count in r["holds"] if name is not None}
        assert held == {name: r["inv"].count(name) for name in set(r["inv"])}
        assert sorted(r["has"]) == [f for f in r["flags"] if f in level.flags]
        assert sorted(r["opened"]) == sorted(i for i, flag in doors.items() if flag in r["flags"])


def test_two_copies_of_an_item_are_one_link_with_a_count():
    level = parse_level_text("start: a\ngoal: {room: a, requires: key >= 2}\nrooms: {a: {items: [key, key]}}\n", "two")
    db = build_store(level, expand(level))
    try:
        rows = db.execute("MATCH (s:State)-[h:HOLDS]->(k) RETURN s.inv AS inv, h.count AS n ORDER BY n").fetchall()
    finally:
        db.close()
    assert {(tuple(r["inv"]), r["n"]) for r in rows} == {(("key",), 1), (("key", "key"), 2)}
    assert analyze(level).verdict == "OK"


def test_the_committed_stores_have_the_links():
    db = open_store(ROOT / STORE)
    try:
        kinds = {r["t"]: r["n"] for r in db.execute("MATCH (:State)-[r]->() RETURN type(r) AS t, count(r) AS n").fetchall()}
    finally:
        db.close()
    assert json.dumps(kinds, sort_keys=True) == json.dumps({"HOLDS": 1, "IN": 5, "MOVE": 5, "OPENED": 3}, sort_keys=True)
