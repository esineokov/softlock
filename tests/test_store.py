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
