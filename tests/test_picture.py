import re

import pytest

from softlock.cli import main
from softlock.expand import expand
from softlock.model import load_level
from softlock.picture import render_html
from softlock.store import build_store


def _db(path, max_states=20000):
    level = load_level(path)
    return build_store(level, expand(level, max_states), ":memory:", max_states)


def test_picture_is_standalone(tmp_path):
    out = tmp_path / "p.html"
    assert main(["picture", "levels-broken/one-key-two-doors.yaml", "-o", str(out)]) == 0
    t = out.read_text(encoding="utf-8")
    assert t.count("<svg") == 2 and "http" not in t.replace("http://www.w3.org", "")
    assert t.count('class="state trap"') == 2 and t.count('class="move fatal"') == 1
    assert "open kitchen-&gt;cellar" in t


def test_no_script_no_external_resources():
    db = _db("levels-broken/one-key-two-doors.yaml")
    try:
        t = render_html(db)
    finally:
        db.close()
    low = t.lower()
    for bad in ("<script", "<link", "<img", "@import", "url(", "src=", "href=", "onload"):
        assert bad not in low
    assert "->" not in re.sub(r"<[^>]*>", "", t).replace("-&gt;", "")  # every arrow in text is escaped


def test_state_tooltips_and_legend():
    db = _db("levels-broken/one-key-two-doors.yaml")
    try:
        t = render_html(db)
    finally:
        db.close()
    assert "<title>state 1: room kitchen, carrying key</title>" in t
    assert "state 2: room cellar, carrying nothing, flags open:kitchen-&gt;cellar (trap" in t
    assert "Legend" in t and 'class="state goal"' in t and 'class="start-ring"' in t


def test_clean_level_has_no_traps_or_fatal_moves():
    db = _db("levels/the-well.yaml")
    try:
        t = render_html(db)
    finally:
        db.close()
    assert t.count("<svg") == 2 and 'class="state trap"' not in t and 'class="move fatal"' not in t
    assert 'class="state win"' in t


def test_start_is_goal(tmp_path):
    p = tmp_path / "x.yaml"
    p.write_text("name: x\nstart: a\ngoal: {room: a}\nrooms:\n  a: {}\nexits: []\n")
    out = tmp_path / "x.html"
    assert main(["picture", str(p), "-o", str(out)]) == 0
    t = out.read_text(encoding="utf-8")
    assert t.count('class="state goal"') == 1 and t.count('class="start-ring"') == 1
    assert 'class="move' not in t


def test_too_many_states_not_drawn():
    db = _db("levels/the-well.yaml")
    try:
        t = render_html(db, max_drawn_states=10)
    finally:
        db.close()
    assert "state graph too large to draw (25 states)" in t
    assert t.count("<svg") == 1 and 'class="state ' not in t


def test_incomplete_level_is_flagged_and_not_coloured():
    db = _db("levels/the-well.yaml", max_states=5)
    try:
        t = render_html(db)
    finally:
        db.close()
    assert "INCOMPLETE: state limit 5 reached; nothing is guaranteed" in t
    assert 'class="state trap"' not in t and 'class="state win"' not in t
    assert 'class="move fatal"' not in t


def test_picture_exit_zero_for_softlock_and_errors(tmp_path, capsys):
    out = tmp_path / "m.html"
    assert main(["picture", "levels-broken/the-manor.yaml", "-o", str(out)]) == 0
    assert out.read_text(encoding="utf-8").count('class="move fatal"') == 6
    capsys.readouterr()
    assert main(["picture", str(tmp_path / "nope.yaml"), "-o", str(out)]) == 2
    assert capsys.readouterr().err.startswith("error: ")
    bad_out = tmp_path / "no-such-dir" / "x.html"
    assert main(["picture", "levels-broken/the-well.yaml", "-o", str(bad_out)]) == 2
    assert "error: " in capsys.readouterr().err


def _header(tmp_path, pits):
    exits = "".join(f"  - {{from: a, to: pit{i}}}\n" for i in range(pits))
    rooms = "".join(f"  pit{i}: {{}}\n" for i in range(pits))
    p = tmp_path / "h.yaml"
    p.write_text(f"name: h\nstart: a\ngoal: {{room: b}}\nrooms:\n  a: {{}}\n  b: {{}}\n{rooms}"
                 f"exits:\n  - {{from: a, to: b}}\n{exits}")
    db = _db(p)
    try:
        t = render_html(db)
    finally:
        db.close()
    return re.search(r'<span class="verdict">[^<]*</span> \(([^)]*)\)', t).group(1)


def test_header_wording_singular_zero_plural(tmp_path):
    assert _header(tmp_path, 0) == "2 states, 0 trap states, 0 fatal moves"
    assert _header(tmp_path, 1) == "3 states, 1 trap state, 1 fatal move"
    assert _header(tmp_path, 2) == "4 states, 2 trap states, 2 fatal moves"
    p = tmp_path / "x.yaml"
    p.write_text("name: x\nstart: a\ngoal: {room: a}\nrooms:\n  a: {}\nexits: []\n")
    db = _db(p)
    try:
        assert "(1 state, 0 trap states, 0 fatal moves)" in render_html(db)
    finally:
        db.close()


def test_render_is_deterministic():
    texts = []
    for _ in range(2):
        db = _db("levels-broken/the-manor.yaml")
        try:
            texts.append(render_html(db))
        finally:
            db.close()
    assert texts[0] == texts[1]


def test_incomplete_keeps_room_map_and_legend():
    db = _db("levels/the-well.yaml", max_states=5)
    try:
        t = render_html(db)
    finally:
        db.close()
    assert 'aria-label="Room map"' in t and "Legend" in t and "not classified" in t


def test_self_loop_has_arrowhead(tmp_path):
    p = tmp_path / "l.yaml"
    p.write_text("name: l\nstart: a\ngoal: {room: b}\nrooms:\n  a: {}\n  b: {}\n"
                 "exits:\n  - {from: a, to: a}\n  - {from: a, to: b}\n")
    out = tmp_path / "l.html"
    assert main(["picture", str(p), "-o", str(out)]) == 0
    t = out.read_text(encoding="utf-8")
    paths = len(re.findall(r'<path class="(?:exit|move)', t))
    assert paths >= 4 and paths == len(re.findall(r'</path><polygon class="head', t))


def test_unbeatable_level_still_shows_the_goal_room(tmp_path):
    p = tmp_path / "u.yaml"
    p.write_text("name: u\nstart: a\ngoal: {room: c}\nrooms:\n  a: {}\n  c: {}\nexits: []\n")
    db = _db(p)
    try:
        t = render_html(db)
    finally:
        db.close()
    assert "UNBEATABLE" in t
    assert re.findall(r'<g class="room goal"><title>room (\w+):', t) == ["c"]
