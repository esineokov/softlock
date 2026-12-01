import html
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from softlock import checks, picture
from softlock.checks import run_checks
from softlock.cli import main
from softlock.expand import expand
from softlock.model import load_level
from softlock.picture import render_html
from softlock.report import fatal_groups
from softlock.store import build_store

LEVELS = [p.as_posix() for d in ("levels", "levels-broken") for p in sorted(Path(d).glob("*.yaml"))
          if p.stem != "expected" and not p.stem.startswith("zork-1")]  # `picture` is made for small levels
BROKEN = [p for p in LEVELS if p.startswith("levels-broken")]


def _db(path, max_states=20000):
    level = load_level(path)
    return build_store(level, expand(level, max_states), ":memory:", max_states)


def _page(path, max_states=20000, **kw):
    db = _db(path, max_states)
    try:
        return render_html(db, **kw)
    finally:
        db.close()


def _report(path):
    db = _db(path)
    try:
        return run_checks(db)
    finally:
        db.close()


def _text(markup):
    """The text of a piece of the page: tags removed, entities decoded."""
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", markup)).split())


def test_picture_is_standalone(tmp_path):
    out = tmp_path / "p.html"
    assert main(["picture", "levels-broken/one-key-two-doors.yaml", "-o", str(out)]) == 0
    t = out.read_text(encoding="utf-8")
    assert t.count('<svg class="pic"') == 2 and "http" not in t.lower()
    assert t.count('class="state trap"') == 2 and t.count('class="move fatal"') == 1
    assert "open kitchen-&gt;cellar" in t


def test_no_script_no_external_resources():
    t = _page("levels-broken/one-key-two-doors.yaml")
    low = t.lower()
    for bad in ("<script", "<link", "<img", "<image", "<iframe", "<object", "<embed", "<base", "@import", "url(",
                "src=", "srcset", "xlink:", "javascript:", "http-equiv", "onload", "onclick", "onerror"):
        assert bad not in low
    links = re.findall(r'href="([^"]*)"', low)  # every link stays inside the page
    assert links and len(links) == low.count("href") and all(re.fullmatch(r"#[\w-]+", x) for x in links)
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
    assert t.count('<svg class="pic"') == 2 and 'class="state trap"' not in t and 'class="move fatal"' not in t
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
    assert t.count('<svg class="pic"') == 1 and 'class="state ' not in t
    assert "<table" not in t  # no graph, so no table of the drawn states either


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


# --- links between the picture and the table ---


class _Ids(HTMLParser):
    """Ids and links of the page; checks that links, pictures and the table are nested properly."""

    def __init__(self):
        super().__init__()
        self.ids, self.links, self.open = [], [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.append(a["id"])
        if tag == "a":
            self.links.append(a["href"])
            assert "a" not in self.open  # a link inside a link would end the outer one
        if tag in ("a", "svg", "table"):
            self.open.append(tag)

    def handle_endtag(self, tag):
        if tag in ("a", "svg", "table"):
            assert self.open.pop() == tag


@pytest.mark.parametrize("path", LEVELS)
def test_every_link_has_a_target_and_every_state_a_row(path):
    t = _page(path)
    p = _Ids()
    p.feed(t)
    assert p.open == [] and len(p.ids) == len(set(p.ids))
    assert {x[1:] for x in p.links} <= set(p.ids)
    n = _report(path).states
    assert t.count('<a class="node"') == n and t.count("<tr id=") == n
    for i in range(n):
        assert f'<a class="node" id="g{i}" href="#s{i}">' in t
        assert f'<tr id="s{i}"><th scope="row"><a href="#g{i}">{i}</a></th>' in t


def test_the_table_is_always_open():
    # a closed <details> is not opened by a link to its inside in every browser
    t = _page("levels-broken/one-key-two-doors.yaml")
    assert "<details" not in t and 'id="states"' in t
    assert t.index('href="#states"') < t.index('href="#s0"')  # the way past the graph comes before it
    assert ":focus-visible" in picture._CSS and "tr:target" in picture._CSS


def test_the_state_graph_links_are_not_hidden_by_an_image_role():
    t = _page("levels-broken/one-key-two-doors.yaml")
    tag = re.search(r'<svg class="pic"[^>]*aria-label="State graph"[^>]*>', t).group(0)
    assert 'role="group"' in tag  # role="img" makes everything inside it presentational
    assert 'role="img"' in re.search(r'<svg class="pic"[^>]*aria-label="Room map"[^>]*>', t).group(0)


def _rows(t):
    return {int(i): [_text(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", body)]
            for i, body in re.findall(r'<tr id="s(\d+)">(.*?)</tr>', t)}


def test_table_rows_say_what_the_picture_says():
    t = _page("levels-broken/one-key-two-doors.yaml")
    assert _rows(t) == {
        0: ["0", "kitchen", "nothing", "none", "start, still winnable", "take key in kitchen → 1"],
        1: ["1", "kitchen", "key", "none", "still winnable",
            "fatal: open kitchen->cellar → 2 open kitchen->garden → 3"],
        2: ["2", "cellar", "nothing", "open:kitchen->cellar", "trap", "go cellar->kitchen → 4"],
        3: ["3", "garden", "nothing", "open:kitchen->garden", "goal", "none"],
        4: ["4", "kitchen", "nothing", "open:kitchen->cellar", "trap", "go kitchen->cellar → 2"],
    }


@pytest.mark.parametrize("path", LEVELS)
def test_table_marks_the_classes_and_fatal_moves_of_the_report(path):
    r = _report(path)
    t = _page(path)
    rows = _rows(t)
    assert {i for i, c in rows.items() if c[4] == "trap"} == set(r.traps)
    assert {i for i, c in rows.items() if c[4].startswith("start")} == {0}
    marked = {(int(i), _text(m)) for i, body in re.findall(r'<tr id="s(\d+)">(.*?)</tr>', t)
              for m in re.findall(r'<b class="fatal">(.*?)</b>', body)}
    assert marked == {(f.src, f"fatal: {f.label} → {f.dst}") for f in r.fatal_moves}
    db = _db(path)
    try:
        moves = db.execute(picture.Q_PIC_MOVES).fetchall()
    finally:
        db.close()
    assert sum(c[5].count("→") for c in rows.values()) == len(moves)


def test_unfinished_graph_is_not_classified_in_the_table():
    rows = _rows(_page("levels/the-well.yaml", max_states=5))
    assert len(rows) == 5 and {c[4] for c in rows.values()} == {"start, not classified", "not classified"}


# --- the class of a state is never shown by colour alone ---


@pytest.mark.parametrize("path", LEVELS)
def test_each_class_has_its_own_shape_and_the_legend_shows_it(path):
    t = _page(path)
    expected = {("circle", "win"), ("rect", "trap"), ("polygon", "goal")}
    assert set(re.findall(r'<(\w+) class="state (\w+)"', t)) <= expected
    legend = re.search(r'<ul class="legend">.*?</ul>', t).group(0)
    assert set(re.findall(r'<(\w+) class="sw (win|trap|goal)"', legend)) == expected
    assert t.count('<rect class="state trap"') == len(_report(path).traps)


def test_unknown_states_have_a_dashed_outline():
    t = _page("levels/the-well.yaml", max_states=5)
    assert '<circle class="state unknown"' in t and '<circle class="sw unknown"' in t
    assert re.search(r"\.unknown\{[^}]*stroke-dasharray", picture._CSS)


def test_start_and_goal_rooms_are_named_not_only_coloured():
    t = _page("levels-broken/one-key-two-doors.yaml")
    tags = re.findall(r'<g class="room( start)?( goal)?"><title>room (\w+):.*?</g>', t)
    assert tags == [("", "", "cellar"), ("", " goal", "garden"), (" start", "", "kitchen")]
    assert re.findall(r'<text class="tag"[^>]*>([^<]*)</text>', t) == ["goal", "start"]


# --- the pictures fit the window ---


def _pics(t):
    """(label, natural width, smallest width on screen) of each picture."""
    out = []
    for tag in re.findall(r'<svg class="pic"[^>]*>', t):
        w = int(re.search(r' width="(\d+)"', tag).group(1))
        assert float(re.search(r'viewBox="\S+ \S+ (\S+) \S+"', tag).group(1)) == w and f"--w:{w}px" in tag
        out.append((re.search(r'aria-label="([^"]*)"', tag).group(1), w,
                    int(re.search(r"--min:(\d+)px", tag).group(1))))
    return out


@pytest.mark.parametrize("path", LEVELS)
def test_pictures_fit_and_text_stays_readable(path):
    pics = _pics(_page(path))
    assert [p[0] for p in pics] == ["Room map", "State graph"]
    sizes = re.findall(r"\.(?:pic|sid|tag|lbl|items|flabel)\{[^}]*font-size:([\d.]+)px", picture._CSS)
    assert len(sizes) == 6 and min(map(float, sizes)) == picture.SMALLEST_TEXT
    for _, natural, least in pics:
        assert natural <= picture.PIC_WIDTH == 1240
        assert picture.SMALLEST_TEXT * least / natural >= 9  # on a narrower screen the box scrolls instead
    assert "width:100%;max-width:var(--w);min-width:var(--min);height:auto" in picture._CSS


def _state_centres(t):
    out = {}
    for i, body in re.findall(r'<a class="node" id="g(\d+)"[^>]*>(.*?)</a>', t):
        x, y = re.search(r'<circle class="hit" cx="([\d.-]+)" cy="([\d.-]+)"', body).groups()
        out[int(i)] = (float(x), float(y))
    return out


@pytest.mark.parametrize("path", LEVELS)
def test_states_do_not_overlap_and_stay_in_the_picture(path):
    t = _page(path)
    at = list(_state_centres(t).values())
    x0, y0, w, h = map(float, re.search(r'aria-label="State graph" viewBox="(\S+) (\S+) (\S+) (\S+)"', t).groups())
    for k, (x, y) in enumerate(at):
        assert x0 + 18 <= x <= x0 + w - 18 and y0 + 18 <= y <= y0 + h - 18
        assert all(abs(x - x2) >= 30 or abs(y - y2) >= 30 for x2, y2 in at[:k])


@pytest.mark.parametrize("path", BROKEN)
def test_each_fatal_move_is_labelled_once_in_a_free_place(path):
    t = _page(path)
    r = _report(path)
    labels = re.findall(r'<text class="flabel"><tspan x="([\d.-]+)" y="([\d.-]+)">([^<]*)</tspan></text>', t)
    assert sorted(html.unescape(x[2]) for x in labels) == sorted(f.label for f, _ in fatal_groups(r))
    placed = []
    for x, y, text in labels:
        half = len(html.unescape(text)) * 6.4 / 2  # bold 11 px text, a little more than measured
        left, top, right, bottom = float(x) - half, float(y) - 9, float(x) + half, float(y) + 3
        for sx, sy in _state_centres(t).values():
            assert right < sx - 13 or left > sx + 13 or bottom < sy - 13 or top > sy + 13
        assert all(right < a or left > c or bottom < b or top > d for a, b, c, d in placed)
        placed.append((left, top, right, bottom))
    # every fatal move, labelled or not, keeps its text in the tooltip
    tips = re.findall(r'<path class="move fatal"[^>]*><title>([^<]+)</title>', t)
    assert sorted(html.unescape(x) for x in tips) == sorted(f.label for f in r.fatal_moves)


@pytest.mark.parametrize("path", LEVELS)
def test_exit_labels_do_not_cover_rooms_or_each_other(path):
    t = _page(path)
    rooms = re.findall(r'<g class="room[^"]*"><title>[^<]*</title><rect x="(\S+)" y="(\S+)" '
                       r'width="(\S+)" height="(\S+)"', t)
    taken = [(x, y, x + w, y + h) for x, y, w, h in (map(float, m) for m in rooms)]
    assert len(taken) == len(load_level(path).rooms)
    found = []
    for body in re.findall(r'<text class="lbl">(.*?)</text>', t):
        lines = re.findall(r'<tspan x="([\d.-]+)" y="([\d.-]+)">([^<]*)</tspan>', body)
        found.append(html.unescape(" ".join(x[2] for x in lines)))
        half = max(len(html.unescape(x[2])) for x in lines) * 5.6 / 2
        x, top, bottom = float(lines[0][0]), float(lines[0][1]) - 8, float(lines[-1][1]) + 2
        assert all(x + half < a or x - half > c or bottom < b or top > d for a, b, c, d in taken), found[-1]
        taken.append((x - half, top, x + half, bottom))
    gates = [e.requires.source for e in load_level(path).exits]
    assert sorted(found) == sorted(g for g in gates if g not in ("", "true"))


@pytest.mark.parametrize("path", LEVELS)
def test_exits_start_at_their_room_and_do_not_run_through_others(path):
    t = _page(path)
    rooms = {n: tuple(map(float, r)) for n, *r in re.findall(
        r'<g class="room[^"]*"><title>room (\w+):[^<]*</title><rect x="(\S+)" y="(\S+)" width="(\S+)" height="(\S+)"',
        t)}
    paths = re.findall(r'<path class="exit" d="M(\S+),(\S+) Q(\S+),(\S+) (\S+),(\S+)"><title>([^<]*)</title>', t)
    assert len(paths) == len(load_level(path).exits)
    for *nums, exit_id in paths:
        x0, y0, cx, cy, x1, y1 = map(float, nums)
        src, dst = re.match(r"(\w+)->(\w+)", html.unescape(exit_id)).groups()
        for k in range(41):
            u = k / 40
            x = (1 - u) ** 2 * x0 + 2 * u * (1 - u) * cx + u * u * x1
            y = (1 - u) ** 2 * y0 + 2 * u * (1 - u) * cy + u * u * y1
            for n, (a, b, w, h) in rooms.items():
                assert n in (src, dst) or not (a < x < a + w and b < y < b + h), (exit_id, n)
        for n, x, y, off in ((src, x0, y0, 3), (dst, x1, y1, 12)):  # the line ends behind the arrowhead
            a, b, w, h = rooms[n]
            assert a - off <= x <= a + w + off and b - off <= y <= b + h + off


# --- layout helpers ---


def test_ordered_removes_a_simple_crossing():
    columns, links = [["a"], ["b", "c"], ["d", "e"]], [("a", "b"), ("a", "c"), ("b", "e"), ("c", "d")]
    assert picture._crossings(columns, links) == 1
    better = picture._ordered(columns, links)
    assert picture._crossings(better, links) == 0
    assert [sorted(c) for c in better] == columns  # only the order inside a column changes


@pytest.mark.parametrize("path", LEVELS)
def test_ordered_lowers_the_crossings_and_does_not_depend_on_the_order_of_the_links(path):
    db = _db(path)
    try:
        states, moves = db.execute(picture.Q_PIC_STATES).fetchall(), db.execute(picture.Q_PIC_MOVES).fetchall()
    finally:
        db.close()
    links = [(m["src"], m["dst"]) for m in moves]
    columns = picture._columns([s["id"] for s in states], links, 0)
    assert columns[0] == [0] and sorted(k for c in columns for k in c) == list(range(len(states)))
    ordered = picture._ordered(columns, links)
    assert [sorted(c) for c in ordered] == columns
    before, after = picture._crossings(columns, links), picture._crossings(ordered, links)
    assert after < before or after == before == 0
    assert ordered == picture._ordered(columns, links[::-1])


def test_heights_keep_the_order_and_the_gap():
    columns = [["a"], ["b", "c", "d"], ["e"]]
    y = picture._heights(columns, [("a", "d"), ("d", "e"), ("a", "b"), ("a", "c")], 30)
    assert y["c"] - y["b"] >= 30 and y["d"] - y["c"] >= 30
    assert min(y.values()) >= 0 and max(y.values()) <= 60
    assert y["e"] == y["d"]  # a lone state is level with its only neighbour


# --- the head of the page ---

NO_GOAL = "name: u\nstart: a\ngoal: {room: c}\nrooms:\n  a: {}\n  c: {}\nexits: []\n"
TWO_PITS = ("name: two\nstart: a\ngoal: {room: b}\nrooms:\n  a: {}\n  b: {}\n  p1: {}\n  p2: {}\n"
            "exits:\n  - {from: a, to: b}\n  - {from: a, to: p1}\n  - {from: a, to: p2}\n")


def _write(tmp_path, text):
    p = tmp_path / "lv.yaml"
    p.write_text(text, encoding="utf-8")
    return p


def _head(t):
    return re.search(r"<header>(.*?)</header>", t, re.DOTALL).group(1)


def test_head_says_in_plain_words_what_the_verdict_means(tmp_path):
    h = _head(_page("levels-broken/one-key-two-doors.yaml"))
    assert "<h1>one-key-two-doors</h1>" in h
    assert _text(h).endswith("SOFTLOCK (5 states, 2 trap states, 1 fatal move) 1 move makes this level unwinnable.")
    assert _text(_head(_page("levels-broken/the-manor.yaml"))).endswith(
        "1 move makes this level unwinnable (in 6 different situations).")
    assert _text(_head(_page("levels/the-well.yaml"))).endswith("No reachable state is a dead end.")
    assert _text(_head(_page(_write(tmp_path, NO_GOAL)))).endswith("The goal cannot be reached at all.")
    h = _text(_head(_page("levels/the-well.yaml", max_states=5)))
    assert h.endswith("INCOMPLETE: state limit 5 reached; nothing is guaranteed")
    assert "dead end" not in h and "unwinnable" not in h and "cannot" not in h


def test_head_counts_two_different_fatal_moves(tmp_path):
    t = _page(_write(tmp_path, TWO_PITS))
    assert _text(_head(t)).endswith("2 moves make this level unwinnable.")
    assert "<h2>Fatal moves</h2>" in t and t.count('<li class="fatal-move">') == 2


def test_each_verdict_has_an_icon_with_its_own_shape(tmp_path):
    icons = [re.search(r'<svg class="icon".*?</svg>', t).group(0) for t in (
        _page("levels/the-well.yaml"), _page("levels-broken/the-well.yaml"), _page(_write(tmp_path, NO_GOAL)),
        _page("levels/the-well.yaml", max_states=5))]
    assert [re.search(r"<(circle|rect)", i).group(1) for i in icons] == ["circle", "rect", "rect", "circle"]
    assert len(set(icons)) == 3  # SOFTLOCK and UNBEATABLE share the trap shape


@pytest.mark.parametrize("path", LEVELS)
def test_fatal_moves_are_explained_as_in_the_report(path):
    cards = [_text(c) for c in re.findall(r'<li class="fatal-move">(.*?)</li>', _page(path), re.DOTALL)]
    groups = fatal_groups(_report(path))
    assert len(cards) == len(groups)
    for card, (f, n) in zip(cards, groups):
        assert card.startswith(f.label)
        assert f"how to get there {', '.join(f.path) if f.path else 'from the start'} why" in card
        assert card.endswith(f"why {f.reason}")
        assert (f"fatal in {n} different situations; the shortest is shown" in card) == (n > 1)


def test_unexplained_fatal_moves_say_so(monkeypatch, tmp_path):
    monkeypatch.setattr(checks, "MAX_EXPLAINED", 1)
    t = _text(_page(_write(tmp_path, TWO_PITS)))
    assert "how to get there (not computed) why (not computed)" in t
    assert "1 of 2 fatal moves, counted in every situation, were explained" in t


def test_ok_level_shows_the_walkthrough_and_warnings(tmp_path):
    walk = _report("levels/the-well.yaml").walkthrough
    assert f"Shortest walkthrough ({len(walk)} moves): {', '.join(walk)}" in _text(_page("levels/the-well.yaml"))
    t = _text(_page(_write(tmp_path, "name: x\nstart: a\ngoal: {room: a}\nrooms:\n  a: {}\n  z: {items: [gem]}\n"
                                     "exits: []\n")))
    assert "Shortest walkthrough (0 moves): none, the start is already the goal" in t
    assert "Warning: room 'z' is never reachable" in t and "is never picked up" in t


# --- themes ---


def _themes():
    blocks = {
        "light": re.match(r":root\{([^}]*)\}", picture._CSS),
        "dark": re.search(r"@media screen and \(prefers-color-scheme:dark\)\{\s*:root\{([^}]*)\}", picture._CSS),
    }
    return {k: dict(re.findall(r"--([\w-]+):(#[0-9a-f]{6})", m.group(1))) for k, m in blocks.items()}


def _contrast(a, b):
    def lum(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_theme_contrast(theme):
    c = _themes()[theme]
    for bg in ("bg", "panel"):
        for shape in ("safe", "doom", "gold", "edge", "text", "focus"):
            assert _contrast(c[shape], c[bg]) >= 3, (shape, bg)
        for text in ("text", "muted", "doom-text", "safe-text", "link"):
            assert _contrast(c[text], c[bg]) >= 4.5, (text, bg)
    for fill in ("safe", "doom", "gold"):
        assert _contrast(c[f"on-{fill}"], c[fill]) >= 4.5, fill
    for bg in ("room", "goal-room", "mark", "card"):
        for text in ("text", "muted"):
            assert _contrast(c[text], c[bg]) >= 4.5, (text, bg)
    for text in ("doom-text", "safe-text", "link"):
        assert _contrast(c[text], c["mark"]) >= 4.5, text
    assert _contrast(c["doom-text"], c["card"]) >= 4.5
    assert _contrast(c["kicker"], c["bg"]) >= 4.5


def test_both_themes_and_the_meta_tags():
    themes = _themes()
    assert set(themes["light"]) == set(themes["dark"])
    dark = themes["dark"]
    assert (dark["bg"], dark["panel"], dark["line"], dark["edge"]) == ("#12141b", "#1c202b", "#363c4c", "#7c849b")
    assert (dark["safe"], dark["doom"], dark["gold"], dark["focus"]) == ("#3fae9a", "#ff5f52", "#ffd86b", "#8fb0ff")
    t = _page("levels-broken/one-key-two-doors.yaml")
    assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in t
    assert '<meta name="color-scheme" content="light dark">' in t
    # a colour written anywhere else would not follow the theme
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", re.sub(r":root\{[^}]*\}", "", picture._CSS))
    assert not re.search(r'(?:fill|stroke|style)="[^"]*#', t)


# --- level data is escaped ---


def test_level_data_is_escaped(tmp_path):
    t = _page(_write(tmp_path, "name: '<script>alert(1)</script> & \"q\"'\nstart: a\ngoal: {room: b}\n"
                               "rooms: {a: {}, b: {}, pit: {}}\n"
                               "exits:\n  - {from: a, to: b}\n  - {from: a, to: pit}\n"))
    safe = "&lt;script&gt;alert(1)&lt;/script&gt; &amp; &quot;q&quot;"
    assert "<script" not in t and f"<h1>{safe}</h1>" in t and f"<title>SoftLock: {safe}</title>" in t


def test_an_exit_that_only_spends_an_item_does_not_look_free(tmp_path):
    t = _page(_write(tmp_path, "name: toll\nstart: a\ngoal: {room: c}\n"
                               "rooms: {a: {items: [key, key]}, b: {}, c: {}}\n"
                               "exits:\n  - {from: a, to: b, consumes: key}\n"
                               "  - {from: b, to: c, requires: key, consumes: key}\n"))
    labels = re.findall(r'<text class="lbl"[^>]*>(.*?)</text>', t)
    assert sorted(re.sub(r"<[^>]*>", "", x) for x in labels) == ["key", "spends key"]
