import json
import shutil

import pytest

from softlock.expand import expand
from softlock.model import load_level
from softlock.store import build_store, fingerprint, open_store

LV = "levels-broken/one-key-two-doors.yaml"


def build(path=":memory:"):
    lv = load_level(LV)
    return build_store(lv, expand(lv), path)


def one(db, q, **p):
    return db.execute(q, p).single()["v"]


def test_counts_and_winnable():
    db = build()
    assert one(db, "MATCH (s:State) RETURN count(s) AS v") == 5
    assert one(db, "MATCH ()-[m:MOVE]->() RETURN count(m) AS v") == 5
    assert one(db, "MATCH (s:State {start: true}) RETURN s.id AS v") == 0
    assert one(db, "MATCH (s:State) WHERE s.winnable = true RETURN count(s) AS v") == 3
    assert one(db, "MATCH (r:Room) RETURN count(r) AS v") == 3
    assert one(db, "MATCH (:Exit {id: 'kitchen->garden'})-[:CONSUMES]->(k:ItemKind) RETURN k.name AS v") == "key"
    assert one(db, "MATCH (l:Level) RETURN l.complete AS v") is True


def test_json_codec_and_reopen(tmp_path):
    p = tmp_path / "Мой уровень" / "store"
    build(p).close()
    assert json.loads((p / "manifest.json").read_text())["codec"] == "json"
    assert (p / "graph.json").stat().st_size > 0
    db = open_store(p)
    assert one(db, "MATCH (s:State) RETURN count(s) AS v") == 5


def test_rebuild_replaces_and_fingerprint_is_stable(tmp_path):
    p = tmp_path / "s"
    a = build(p)
    fa = fingerprint(a)
    a.close()
    b = build(p)
    fb = fingerprint(b)
    assert fa == fb and one(b, "MATCH (s:State) RETURN count(s) AS v") == 5


def test_incomplete_graph_has_no_winnable_marks():
    lv = load_level(LV)
    db = build_store(lv, expand(lv, max_states=3))
    assert one(db, "MATCH (s:State) WHERE s.winnable = true RETURN count(s) AS v") == 0
    assert one(db, "MATCH (l:Level) RETURN l.complete AS v") is False


def test_refuses_to_delete_foreign_directory(tmp_path):
    p = tmp_path / "mine"
    p.mkdir()
    (p / "thesis.txt").write_text("precious")
    with pytest.raises(ValueError, match="mine"):
        build(p)
    assert (p / "thesis.txt").read_text() == "precious"


def test_empty_directory_is_accepted(tmp_path):
    p = tmp_path / "empty"
    p.mkdir()
    db = build(p)
    assert one(db, "MATCH (s:State) RETURN count(s) AS v") == 5


def test_committed_store_copy_without_writer_files_opens(tmp_path):
    src = tmp_path / "src"
    build(src).close()
    dst = tmp_path / "dst"
    shutil.copytree(
        src, dst,
        ignore=shutil.ignore_patterns(".cypherlite.writer"),
    )
    db = open_store(dst)
    assert one(db, "MATCH (s:State) RETURN count(s) AS v") == 5
    assert one(db, "MATCH (s:State) WHERE s.winnable = true RETURN count(s) AS v") == 3


def test_schema_details():
    db = build()
    assert one(db, "MATCH (s:State {id: 0}) RETURN s.inv AS v") == []
    assert one(db, "MATCH (i:Item)-[:LIES_IN]->(:Room {name: 'kitchen'}) RETURN i.id AS v") == "kitchen/key#0"
    assert one(db, "MATCH (:Item)-[:IS_A]->(k:ItemKind) RETURN k.name AS v") == "key"
    assert one(db, "MATCH (:Exit {id: 'kitchen->cellar'})-[n:NEEDS]->() RETURN count(n) AS v") == 1


def test_graph_json_is_complete_before_close(tmp_path):
    p = tmp_path / "s"
    db = build(p)
    try:
        total = one(db, "MATCH (n) RETURN count(n) AS v")
        data = json.loads((p / "graph.json").read_text(encoding="utf-8"))
        assert len(data["nodes"]) == total > 5
    finally:
        db.close()


def test_max_states_is_stored():
    lv = load_level(LV)
    db = build_store(lv, expand(lv), max_states=1234)
    assert one(db, "MATCH (l:Level) RETURN l.max_states AS v") == 1234


def test_incomplete_graph_stores_cap():
    lv = load_level(LV)
    g = expand(lv, max_states=3)
    db = build_store(lv, g)
    assert one(db, "MATCH (l:Level) RETURN l.max_states AS v") == 3


def test_fingerprint_equal_for_same_content_built_separately():
    assert fingerprint(build()) == fingerprint(build())


def test_fingerprint_differs_when_graph_differs():
    lv = load_level(LV)
    fixed = load_level("levels/one-key-two-doors.yaml")
    a = fingerprint(build_store(lv, expand(lv)))
    b = fingerprint(build_store(fixed, expand(fixed)))
    assert a != b


def test_failed_build_leaves_no_store(tmp_path, monkeypatch):
    import softlock.store as st

    def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(st, "_write_states", boom)
    p = tmp_path / "s"
    with pytest.raises(RuntimeError, match="boom"):
        build(p)
    assert not p.exists()


def test_failed_build_with_failing_close_keeps_original_error(tmp_path, monkeypatch):
    import relate

    import softlock.store as st

    real = relate.connect

    class Bad:
        def __init__(self, db):
            self._db = db

        def __getattr__(self, n):
            return getattr(self._db, n)

        def close(self):
            self._db.close()
            raise OSError("close failed")

    monkeypatch.setattr(st.relate, "connect", lambda *a, **k: Bad(real(*a, **k)))
    monkeypatch.setattr(st, "_write_states", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(RuntimeError, match="boom"):
        build(tmp_path / "s")
    assert not (tmp_path / "s").exists()

def _lattice(copies: list[int]):
    """One room holding `copies[i]` items of kind i, one free exit to the goal room.

    States: every combination of item counts in room a, and the same in the goal room,
    so 2 * prod(c + 1). Many paths lead to each state, which a single variable-length
    match has to enumerate."""
    from softlock.model import parse_level
    items = [f"i{k}" for k, c in enumerate(copies) for _ in range(c)]
    return parse_level({"name": "lattice", "start": "a", "goal": {"room": "g"},
                        "rooms": {"a": {"items": items}, "g": {}},
                        "exits": [{"from": "a", "to": "g"}]}, "lattice")


def test_marking_works_at_the_default_state_cap():
    # The old single-query MARK_WINNABLE failed here with "tried to build a single value
    # of 256 MB" (and already at 4,802 states of this shape).
    from softlock.checks import analyze
    from softlock.expand import DEFAULT_MAX_STATES
    report = analyze(_lattice([9, 9, 9, 9]))
    assert report.states == DEFAULT_MAX_STATES == 20000
    assert report.verdict == "OK" and report.traps == ()


def test_marking_matches_reverse_search_on_demo_levels():
    from pathlib import Path

    from collections import deque
    for p in sorted(Path("levels").glob("*.yaml")) + sorted(Path("levels-broken").glob("*.yaml")):
        if p.name == "expected.yaml":
            continue
        lv = load_level(p)
        g = expand(lv)
        back: dict[int, list[int]] = {}
        for m in g.moves:
            back.setdefault(m.dst, []).append(m.src)
        can_win, todo = set(g.goals), deque(g.goals)
        while todo:
            for prev in back.get(todo.popleft(), ()):
                if prev not in can_win:
                    can_win.add(prev)
                    todo.append(prev)
        db = build_store(lv, g)
        try:
            marked = {r["id"] for r in db.execute(
                "MATCH (s:State) WHERE s.winnable = true RETURN s.id AS id").fetchall()}
        finally:
            db.close()
        assert marked == can_win, p


def test_write_batches_are_bounded_by_size(monkeypatch):
    import softlock.store as st
    monkeypatch.setattr(st, "BATCH_BYTES", 100)
    rows = [{"key": "x" * 40}] * 7  # 51 bytes of JSON each: two rows exceed 100
    assert [len(c) for c in st._batches(rows)] == [1] * 7
    monkeypatch.setattr(st, "BATCH_BYTES", 10**6)
    monkeypatch.setattr(st, "BATCH", 3)
    assert [len(c) for c in st._batches(rows)] == [3, 3, 1]
    assert list(st._batches([])) == []
    # the limit counts UTF-8 bytes: 30 Cyrillic letters are 30 characters but 60 bytes
    monkeypatch.setattr(st, "BATCH_BYTES", 100)
    wide = [{"k": "я" * 30}] * 2  # 69 bytes of JSON each (39 characters)
    assert [len(c) for c in st._batches(wide)] == [1, 1]


def test_marking_loop_has_a_hard_limit(monkeypatch):
    import softlock.store as st
    monkeypatch.setattr(st, "MARK_WINNABLE_STEP", "RETURN 1 AS c")  # never reports 0
    with pytest.raises(RuntimeError, match=r"MARK_WINNABLE_STEP did not finish after 6 rounds \(5 states\)"):
        build()


def test_needs_edges_mark_names_under_not():
    from softlock.expand import expand
    from softlock.model import parse_level
    from softlock.store import build_store
    lv = parse_level({"start": "a", "goal": {"room": "g", "requires": "not alarm"},
                      "rooms": {"a": {"items": ["key"]}, "g": {}},
                      "exits": [{"from": "a", "to": "g", "requires": "key and not alarm",
                                 "consumes": "key"}],
                      "actions": [{"id": "ring", "room": "a", "requires": "not key", "sets": "alarm"}]},
                     "t")
    db = build_store(lv, expand(lv))
    try:
        rows = db.execute(
            "MATCH (x)-[d:NEEDS]->(n) "
            "RETURN coalesce(x.id, 'goal') AS x, n.name AS n, d.negated AS neg ORDER BY x, n").fetchall()
    finally:
        db.close()
    assert [(r["x"], r["n"], r["neg"]) for r in rows] == [
        ("a->g", "alarm", True), ("a->g", "key", False),
        ("goal", "alarm", True), ("ring", "key", True)]
