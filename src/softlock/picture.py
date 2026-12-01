"""One standalone HTML file: the verdict, the room map and the state graph as inline SVG, and a table of states.

All data comes from read-only Cypher queries against the store, and every conclusion from
`run_checks`. The layout is only geometry: a state's column is its distance from the start in
moves (a plain BFS over the fetched rows, since this is drawing, not a conclusion), and the
order inside a column is chosen so that fewer lines cross.
"""

from __future__ import annotations

import html
import math
import re
import textwrap
from bisect import bisect_right, insort
from collections import defaultdict, deque
from collections.abc import Callable, Hashable, Iterable
from typing import NamedTuple

import relate

from softlock import checks
from softlock.checks import Q_LEVEL, Q_STATE_COUNT, Report, run_checks
from softlock.report import fatal_groups, plural, warning_lines

MAX_DRAWN_STATES = 400

Q_PIC_STATES = """\
MATCH (s:State)
RETURN s.id AS id, s.room AS room, s.inv AS inv, s.flags AS flags, s.start AS start, s.goal AS goal
ORDER BY id"""

Q_PIC_MOVES = """\
MATCH (a:State)-[m:MOVE]->(b:State)
RETURN a.id AS src, b.id AS dst, m.label AS label ORDER BY src, dst, label"""

Q_PIC_ROOMS = """\
MATCH (r:Room)
OPTIONAL MATCH (i:Item)-[:LIES_IN]->(r)
RETURN r.name AS name, collect(i.name) AS items ORDER BY name"""

Q_PIC_GOAL = "MATCH (:Goal)-[:IN_ROOM]->(r:Room) RETURN r.name AS room"

Q_PIC_INVENTORY = "MATCH (l:Level) RETURN l.inventory AS inventory"

Q_PIC_EXITS = """\
MATCH (a:Room)-[:HAS_EXIT]->(x:Exit)-[:LEADS_TO]->(b:Room)
OPTIONAL MATCH (x)-[:CONSUMES]->(k:ItemKind)
RETURN x.id AS id, a.name AS src, b.name AS dst, x.requires AS requires, x.door AS door,
       collect(k.name) AS consumes
ORDER BY id"""

PIC_WIDTH = 1240  # natural width of a full picture: fits the window of a small laptop
SMALLEST_TEXT = 11  # px at natural width, see _CSS
LEAST_TEXT = 9  # px on screen: a picture never shrinks below this, its box scrolls instead
R = 13  # radius of a state
HIT = 17  # radius of its click target and of the focus ring
ROOM_H = 54

# Colours are only in the two :root blocks, so both themes stay complete. The dark block is for
# screens only: on paper the light one is used.
_CSS = """\
:root{--bg:#ffffff;--panel:#ffffff;--line:#cfcbc0;--edge:#7c8190;--text:#1b1d24;--muted:#555b69;--kicker:#8a5a00;
--link:#1d4ed8;--focus:#1d4ed8;--safe:#1f7a6b;--doom:#c0271c;--gold:#b98500;--safe-text:#186557;--doom-text:#a3170e;
--on-safe:#ffffff;--on-doom:#ffffff;--on-gold:#1b1d24;--room:#f3f1ea;--goal-room:#fff3cd;--mark:#fff1c2;--card:#fdf1ef}
@media screen and (prefers-color-scheme:dark){
:root{--bg:#12141b;--panel:#1c202b;--line:#363c4c;--edge:#7c849b;--text:#f1ead8;--muted:#aab0c0;--kicker:#ffc861;
--link:#8fb0ff;--focus:#8fb0ff;--safe:#3fae9a;--doom:#ff5f52;--gold:#ffd86b;--safe-text:#6ed3bf;--doom-text:#ff8a80;
--on-safe:#12141b;--on-doom:#12141b;--on-gold:#12141b;--room:#12141b;--goal-room:#33301f;--mark:#3b3420;--card:#2a1c21}
}
*{box-sizing:border-box}
body{font:15px/1.5 system-ui,sans-serif;margin:0;color:var(--text);background:var(--bg)}
main{max-width:1284px;margin:0 auto;padding:20px 16px 48px}
h1{font-size:30px;line-height:1.15;margin:0;overflow-wrap:anywhere}h2{font-size:18px;margin:28px 0 8px}p{margin:8px 0}
a{color:var(--link)}:focus-visible{outline:3px solid var(--focus);outline-offset:2px}
code{font:600 1em ui-monospace,Consolas,monospace;overflow-wrap:anywhere}
.kicker{margin:0 0 2px;font-size:13px;font-weight:600;color:var(--kicker)}
.result{display:flex;align-items:center;gap:10px;margin:12px 0 4px}.icon{flex:none;width:32px;height:32px}
.verdict{font-weight:700}.meaning{font-size:20px;line-height:1.3;margin:0}.muted{color:var(--muted)}
.banner{background:var(--mark);border:2px solid var(--gold);padding:8px 12px;font-weight:700}
.fatal-list{list-style:none;margin:0;padding:0;display:grid;gap:10px}
.fatal-move{background:var(--card);border-left:5px solid var(--doom);padding:10px 14px}
.fatal-move .what{margin:0 0 6px;color:var(--doom-text);font-size:17px}
.fatal-move .times{color:var(--muted);font-size:14px}
.step{display:inline-block;overflow-wrap:anywhere}
dl{display:grid;grid-template-columns:max-content 1fr;gap:2px 14px;margin:0}dt{color:var(--muted)}dd{margin:0}.fatal-list>li{min-width:0}dd,p{overflow-wrap:anywhere}
@media (max-width:600px){dl{display:block}dd{margin:0 0 6px}}
.pics{display:flex;flex-wrap:wrap;gap:0 24px}.pics section{flex:1 1 calc(var(--w) + 2px);min-width:0;max-width:100%}
.scroll{overflow:auto;border:1px solid var(--line);background:var(--panel);max-width:100%}
.pic{display:block;width:100%;max-width:var(--w);min-width:var(--min);height:auto;font-family:system-ui,sans-serif;font-size:12px}
.pic text{fill:var(--text);text-anchor:middle}
.room rect{fill:var(--room);stroke:var(--edge);stroke-width:1.5}.room.goal rect{fill:var(--goal-room);stroke:var(--gold);stroke-width:2.5}
.room.start rect:first-of-type{stroke:var(--text);stroke-width:4}.name{font-weight:700}
.pic .tag{font-size:11px;font-weight:700;text-anchor:start}.pic .items{font-size:11px;fill:var(--muted)}
.exit{fill:none;stroke:var(--edge);stroke-width:1.5}.head{fill:var(--edge)}
.lbl,.flabel{paint-order:stroke;stroke:var(--panel);stroke-width:4px;stroke-linejoin:round}
.lbl{font-size:11px}.pic .flabel{font-size:11px;font-weight:700;fill:var(--doom-text)}
.leader{stroke:var(--muted);stroke-width:1;stroke-dasharray:2 3}
.win{fill:var(--safe)}.trap{fill:var(--doom)}.state.goal,.sw.goal{fill:var(--gold)}
.unknown{fill:var(--panel);stroke:var(--text);stroke-width:1.5;stroke-dasharray:3 2}
.start-ring,.ring{fill:none;stroke:var(--text);stroke-width:3}
.pic .sid{font-size:11px;fill:var(--on-safe)}.pic .trap~.sid{fill:var(--on-doom)}.pic .goal~.sid{fill:var(--on-gold)}
.pic .unknown~.sid{fill:var(--text)}
.hit{fill:transparent;stroke:none}.node:hover .hit{stroke:var(--text);stroke-width:2}
.node{scroll-margin:40vh 0}.node:focus-visible{outline:none}.node:focus-visible .hit,.node:target .hit{stroke:var(--focus);stroke-width:4}
.move{fill:none;stroke:var(--edge);stroke-width:1}.move.fatal{stroke:var(--doom);stroke-width:4}.head.fatal{fill:var(--doom)}
.legend{list-style:none;display:flex;flex-wrap:wrap;gap:4px 18px;margin:8px 0;padding:0}.legend li{display:flex;align-items:center;gap:6px}
.key{flex:none;width:26px;height:26px}
.mark{fill:none;stroke:var(--on-safe);stroke-width:4;stroke-linecap:round;stroke-linejoin:round}.trap~.mark{stroke:var(--on-doom)}
.icon text{font:700 20px system-ui,sans-serif;text-anchor:middle;fill:var(--text)}
.table{max-height:75vh}table{border-collapse:collapse;width:100%;min-width:680px;font-size:14px}
th,td{text-align:left;vertical-align:top;padding:5px 10px;border-bottom:1px solid var(--line)}
thead th{position:sticky;top:0;background:var(--panel);border-bottom:2px solid var(--edge)}
tbody tr{scroll-margin:34px 0 12px}tr:target{background:var(--mark);outline:2px solid var(--focus);outline-offset:-2px}
tbody th a{display:inline-block;min-width:24px;min-height:24px}
td.trap-text,b.fatal{color:var(--doom-text)}td.win-text{color:var(--safe-text)}td:last-child{min-width:260px}
@media (max-width:600px){
table{min-width:0}table,tbody,tr,td{display:block}thead{display:none}tbody tr{scroll-margin:0;padding:6px 10px;border-bottom:1px solid var(--line)}
tbody th{display:inline-block;padding:0;border:0}tbody th::before{content:"State "}td{padding:0;border:0}td:last-child{min-width:0}
td:nth-child(2)::before{content:"Room: "}td:nth-child(3)::before{content:"Carrying: "}td:nth-child(4)::before{content:"Flags: "}
td:nth-child(5)::before{content:"Class: "}td:nth-child(6)::before{content:"Moves out:";display:block}td::before{color:var(--muted)}
}
@media print{.scroll{overflow:visible;border:0}.table{max-height:none}.pic{min-width:0}thead th{position:static}}
"""


def _esc(x: object) -> str:
    return html.escape(str(x), quote=True)


def _num(x: float) -> str:
    # the tiny shift settles ties (12.25) the same way on every platform's math library
    return f"{x + 1e-6:.1f}"


# --- geometry ---

Point = tuple[float, float]
Box = tuple[float, float, float, float]  # left, top, right, bottom
Inside = Callable[[float, float], bool]


class _Line(NamedTuple):
    """A drawn arrow. The head is a polygon, so the file needs no SVG markers or url() references."""

    d: str
    head: str
    mid: Point
    side: Point  # unit vector off the middle of the line, to the side it bows to
    points: list[Point]  # along the line, to keep labels and other shapes off it


def _around(x: float, y: float, w: float, h: float) -> Box:
    return x - w / 2, y - h / 2, x + w / 2, y + h / 2


def _overlap(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _control(p: Point, q: Point, bend: float) -> Point:
    """Control point of the curve from p to q that bows to one side by half of `bend`."""
    dx, dy = q[0] - p[0], q[1] - p[1]
    n = math.hypot(dx, dy) or 1.0
    return (p[0] + q[0]) / 2 - dy / n * bend, (p[1] + q[1]) / 2 + dx / n * bend


def _blend(p: Point, c: Point, q: Point, u: float, v: float) -> Point:
    """A point of the curve for u == v, else the control point of its part from u to v."""
    a, b, d = (1 - u) * (1 - v), (1 - u) * v + u * (1 - v), u * v
    return a * p[0] + b * c[0] + d * q[0], a * p[1] + b * c[1] + d * q[1]


def _head(x: float, y: float, dx: float, dy: float, size: float) -> tuple[str, Point]:
    """An arrowhead with its tip at (x, y), pointing along (dx, dy), and where its line ends."""
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    bx, by, sx, sy = x - ux * size, y - uy * size, uy * size / 2.5, ux * size / 2.5
    points = f"{_num(x)},{_num(y)} {_num(bx - sx)},{_num(by + sy)} {_num(bx + sx)},{_num(by - sy)}"
    return points, (x - ux * size * 0.8, y - uy * size * 0.8)


def _arrow(p: Point, q: Point, bend: float, in_p: Inside, in_q: Inside, size: float = 8) -> _Line:
    """A curve between the centres of two shapes, cut where it leaves the first and enters the second."""
    c = _control(p, q, bend)

    def border(inside: Inside, lo: float, hi: float) -> float:
        for _ in range(24):
            mid = (lo + hi) / 2
            if inside(*_blend(p, c, q, mid, mid)):
                lo = mid
            else:
                hi = mid
        return hi

    t0, t1 = border(in_p, 0.0, 0.5), border(in_q, 1.0, 0.5)
    start, ctrl, tip = (_blend(p, c, q, u, v) for u, v in ((t0, t0), (t0, t1), (t1, t1)))
    head, end = _head(*tip, tip[0] - ctrl[0], tip[1] - ctrl[1], size)
    d = f"M{_num(start[0])},{_num(start[1])} Q{_num(ctrl[0])},{_num(ctrl[1])} {_num(end[0])},{_num(end[1])}"
    points = [_blend(p, c, q, t, t) for t in (t0 + (t1 - t0) * k / 16 for k in range(17))]
    n = math.hypot(q[0] - p[0], q[1] - p[1]) or 1.0
    side = (p[1] - q[1]) / n, (q[0] - p[0]) / n
    if bend < 0 or (bend == 0 and side[1] > 0):  # a straight line has its label above it
        side = -side[0], -side[1]
    return _Line(d, head, points[8], side, points)


def _loop(x: float, y: float, r: float) -> _Line:
    """An arrow from a shape to itself; (x, y) is the middle of its top border."""
    a, b = (x - r, y), (x + r, y)
    c1, c2 = (x - r * 2, y - r * 2.6), (x + r * 2, y - r * 2.6)
    head, end = _head(*b, b[0] - c2[0], b[1] - c2[1], 8)
    d = "M{},{} C{},{} {},{} {},{}".format(*(_num(v) for pt in (a, c1, c2, end) for v in pt))
    return _Line(d, head, (x, y - r * 2), (0, -1), [(x - r * 1.2, y - r), (x, y - r * 2), (x + r * 1.2, y - r)])


def _free_bend(p: Point, q: Point, bends: Iterable[float], obstacles: list[Box]) -> float:
    """The first bend whose curve stays off the obstacles; the first one of all if none does."""
    bends = list(bends)
    for bend in bends:
        c = _control(p, q, bend)
        points = [_blend(p, c, q, k / 40, k / 40) for k in range(41)]
        if not any(x0 < x < x1 and y0 < y < y1 for x, y in points for x0, y0, x1, y1 in obstacles):
            return bend
    return bends[0]


# where a label may go, nearest first; up before down, left before right
_OFFSETS = sorted(((dx, dy) for dx in range(-160, 161, 8) for dy in range(-160, 161, 6)),
                  key=lambda o: (o[0] ** 2 + o[1] ** 2, o[1], o[0]))
_NEAR, _FAR = 80, 160


def _label(cls: str, text: str, line: _Line, wrap: int, char: float, taken: list[Box], points: list[Point],
           width: float) -> tuple[str, str]:
    """(leader, label) as SVG, in the free place nearest to the middle of the line; adds its box to `taken`.

    A place close by is better if the label is also off the `points` of the lines, and better
    still if its leader is.
    `char` is the assumed width of a character (there are no font metrics here). A label that ends
    up away from its line gets a leader, a thin dashed line to it. Both are "" if no place is free."""
    lines = textwrap.wrap(text, wrap, break_long_words=False, break_on_hyphens=False) or [text]
    w, h = max(map(len, lines)) * char + 6, 13 * len(lines) + 2
    left, right = (2, width - 2) if w <= width - 4 else (-math.inf, math.inf)
    anchor, side = line.mid, line.side
    off = abs(side[0]) * w / 2 + abs(side[1]) * h / 2 + 2  # beside the line, on the side it bows to
    ax, ay = anchor[0] + side[0] * off, anchor[1] + side[1] * off
    lines_near = [(x, y) for x, y in points if abs(x - ax) < _NEAR + w / 2 and abs(y - ay) < _NEAR + h / 2]
    reach = _around(ax, ay, 2 * _FAR + w + 1, 2 * _FAR + h + 1)
    in_reach = [t for t in taken if _overlap(reach, t)]
    best: tuple[int, Box, Point] | None = None
    for dx, dy in _OFFSETS:
        box = _around(round(ax + dx, 1), round(ay + dy, 1), w, h)
        if best is not None and math.hypot(dx, dy) > _NEAR:
            break
        if box[0] < left or box[2] > right or any(_overlap(box, t) for t in in_reach):
            continue
        near = min(max(anchor[0], box[0]), box[2]), min(max(anchor[1], box[1]), box[3])
        far = math.dist(near, anchor)
        lead = [(anchor[0] + (near[0] - anchor[0]) * t / far, anchor[1] + (near[1] - anchor[1]) * t / far)
                for t in range(10, int(far), 4)]
        covered = any(box[0] < px < box[2] and box[1] < py < box[3] for px, py in lines_near)
        crossed = not covered and any(math.dist(a, pt) < 4.5 for pt in lines_near for a in lead)
        rank = 2 if covered else 1 if crossed else 0
        if best is None or rank < best[0]:
            best = rank, box, near
        if rank == 0:
            break
    if best is None:
        return "", ""
    _, box, near = best
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    taken.append(box)
    leader = ""
    if math.dist(near, anchor) > 14:
        leader = (f'<line class="leader" x1="{_num(anchor[0])}" y1="{_num(anchor[1])}" '
                  f'x2="{_num(near[0])}" y2="{_num(near[1])}"/>')
    top = y - h / 2 + 11
    spans = "".join(f'<tspan x="{_num(x)}" y="{_num(top + 13 * k)}">{_esc(s)}</tspan>' for k, s in enumerate(lines))
    return leader, f'<text class="{cls}">{spans}</text>'


def _svg(label: str, role: str, boxes: Iterable[Box], body: str) -> tuple[str, int]:
    """The picture around everything in `boxes`, and its natural width."""
    boxes = list(boxes)
    x0, y0 = math.floor(min(b[0] for b in boxes)), math.floor(min(b[1] for b in boxes))
    w = math.ceil(max(b[2] for b in boxes)) - x0
    h = math.ceil(max(b[3] for b in boxes)) - y0
    least = math.ceil(w * LEAST_TEXT / SMALLEST_TEXT)
    return (f'<svg class="pic" role="{role}" aria-label="{label}" viewBox="{x0} {y0} {w} {h}" width="{w}" height="{h}" '
            f'style="--w:{w}px;--min:{least}px">{body}</svg>'), w


# --- order and place in the columns ---


def _columns(keys: list, links: Iterable[tuple], start: Hashable) -> list[list]:
    """The keys by distance from `start` (BFS), each column in the given order."""
    out: dict[Hashable, list] = defaultdict(list)
    for a, b in links:
        out[a].append(b)
    depth = {start: 0}
    queue = deque([start])
    while queue:
        cur = queue.popleft()
        for nxt in out[cur]:
            if nxt not in depth:
                depth[nxt] = depth[cur] + 1
                queue.append(nxt)
    columns: list[list] = [[] for _ in range(max(depth.values()) + 1)]
    for k in keys:
        columns[depth.get(k, 0)].append(k)
    return columns


def _neighbours(columns: list[list], links: Iterable[tuple]) -> dict[Hashable, tuple[list, list]]:
    """Key -> (its neighbours one column before, one column after); directions do not matter here."""
    col = {k: c for c, keys in enumerate(columns) for k in keys}
    near: dict[Hashable, tuple[list, list]] = {k: ([], []) for k in col}
    for a, b in sorted({(a, b) if col[a] < col[b] else (b, a) for a, b in links}):
        if col[b] - col[a] == 1:
            near[a][1].append(b)
            near[b][0].append(a)
    return near


def _crossings(columns: list[list], links: Iterable[tuple]) -> int:
    """How many pairs of links between neighbouring columns cross in this order."""
    near = _neighbours(columns, links)
    total = 0
    for a, b in zip(columns, columns[1:]):
        row = {k: i for i, k in enumerate(b)}
        seen: list[int] = []
        for k in a:
            ends = sorted(row[n] for n in near[k][1])
            total += sum(len(seen) - bisect_right(seen, e) for e in ends)
            for e in ends:
                insort(seen, e)
    return total


def _ordered(columns: list[list], links: Iterable[tuple]) -> list[list]:
    """The columns reordered inside so that fewer links cross.

    A few barycentre sweeps in both directions: each key moves to the mean place of its neighbours
    in the column before (then after). Ties keep their order, and the best order seen is returned."""
    links = list(links)
    near = _neighbours(columns, links)
    cur = [list(c) for c in columns]
    best, fewest = cur, _crossings(cur, links)
    for sweep in range(8):
        side = sweep % 2  # 0: against the column before, 1: against the column after
        cur = [list(c) for c in cur]
        for c in range(1, len(cur)) if side == 0 else range(len(cur) - 2, -1, -1):
            ref, own = cur[c - 1 if side == 0 else c + 1], cur[c]
            at = {k: (i + 0.5) / len(ref) for i, k in enumerate(ref)}
            want = {k: (i + 0.5) / len(own) for i, k in enumerate(own)}
            for k in own:
                if near[k][side]:
                    want[k] = round(sum(at[n] for n in near[k][side]) / len(near[k][side]), 9)
            cur[c] = sorted(own, key=want.get)
        n = _crossings(cur, links)
        if n < fewest:
            best, fewest = cur, n
    return best


def _rising(values: list[float]) -> list[float]:
    """The closest sequence that never decreases (pool adjacent violators)."""
    blocks: list[tuple[float, int]] = []
    for v in values:
        n = 1
        while blocks and blocks[-1][0] > v:
            v2, n2 = blocks.pop()
            v, n = (v * n + v2 * n2) / (n + n2), n + n2
        blocks.append((v, n))
    return [v for v, n in blocks for _ in range(n)]


def _heights(columns: list[list], links: Iterable[tuple], gap: float) -> dict[Hashable, float]:
    """Key -> y: level with its neighbours where the order and the gap allow it, never taller
    than the tallest column."""
    near = _neighbours(columns, links)
    tall = (max(map(len, columns)) - 1) * gap
    y = {k: (tall - (len(keys) - 1) * gap) / 2 + i * gap for keys in columns for i, k in enumerate(keys)}
    for sweep in range(8):
        for keys in columns if sweep % 2 == 0 else reversed(columns):
            free = tall - (len(keys) - 1) * gap
            want = []
            for i, k in enumerate(keys):
                around = [y[n] for side in near[k] for n in side] or [y[k]]
                want.append(sum(around) / len(around) - i * gap)
            for i, (k, v) in enumerate(zip(keys, _rising(want))):
                y[k] = min(max(v, 0.0), free) + i * gap
    return y


def room_layout(rooms: list[str], exits: list[tuple[str, str]], start: str) -> dict[str, tuple[int, int]]:
    """Room -> (column, row). The column is the distance from `start` in exits (a plain BFS,
    since this is drawing, not a conclusion); rooms nothing leads to go in the column after the
    deepest one. The row is the order of `rooms` within its column."""
    adj: dict[str, list[str]] = defaultdict(list)
    for src, dst in exits:
        adj[src].append(dst)
    depth = {start: 0}
    queue = deque([start])
    while queue:
        cur = queue.popleft()
        for nxt in adj[cur]:
            if nxt not in depth:
                depth[nxt] = depth[cur] + 1
                queue.append(nxt)
    unreachable = max(depth.values()) + 1
    fill: dict[int, int] = defaultdict(int)
    pos: dict[str, tuple[int, int]] = {}
    for n in rooms:
        c = depth.get(n, unreachable)
        pos[n] = (c, fill[c])
        fill[c] += 1
    return pos


# --- the room map ---


def _short(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _needs(requires: str, consumes: list[str]) -> str:
    """What gates an exit: its requirement, and the items it spends that the requirement does not name."""
    spends = sorted(k for k in consumes if k not in re.findall(r"\w+", requires))
    gates = [] if requires in ("", "true") else [requires]
    return ", ".join(gates + (["spends " + ", ".join(spends)] if spends else []))


def _room_map(db: relate.Connection, start_room: str, goal_rooms: set[str]) -> tuple[str, int]:
    rooms = [(r["name"], sorted(r["items"])) for r in db.execute(Q_PIC_ROOMS).fetchall()]
    exits = db.execute(Q_PIC_EXITS).fetchall()
    links = [(e["src"], e["dst"]) for e in exits]
    cells = room_layout([n for n, _ in rooms], links, start_room)
    columns: list[list[str]] = [[] for _ in range(max(c for c, _ in cells.values()) + 1)]
    for n, _ in rooms:
        columns[cells[n][0]].append(n)
    columns = _ordered(columns, links)
    ys = _heights(columns, links, 96)

    pad, n_cols = 24, len(columns)
    bw = min(170, max(110, round(max(len(n) for n, _ in rooms) * 6.9 + 12)))
    gap = min(100, max(44, (PIC_WIDTH - 2 * pad - n_cols * bw) // max(n_cols - 1, 1)))
    width = 2 * pad + n_cols * bw + (n_cols - 1) * gap
    pos = {n: (pad + bw / 2 + c * (bw + gap), pad + ROOM_H / 2 + ys[n]) for c, keys in enumerate(columns) for n in keys}
    boxes = {n: _around(x, y, bw, ROOM_H) for n, (x, y) in pos.items()}
    taken = [(x0 - 3, y0 - (18 if n == start_room or n in goal_rooms else 4), x1 + 3, y1 + 4)
             for n, (x0, y0, x1, y1) in boxes.items()]

    def rect(n: str, margin: float) -> Inside:
        x0, y0, x1, y1 = boxes[n]
        return lambda x, y: x0 - margin < x < x1 + margin and y0 - margin < y < y1 + margin

    drawn: list[tuple[str, str, _Line]] = []
    seen: dict[tuple[str, str], int] = defaultdict(int)
    for e in exits:
        a, b = e["src"], e["dst"]
        k = seen[(a, b)]
        seen[(a, b)] += 1
        if a == b:
            line = _loop(pos[a][0] + 30 + 26 * k, boxes[a][1], 10)  # right of the "start" or "goal" tag
        else:
            others = [(x0 - 5, y0 - 5, x1 + 5, y1 + 5) for n, (x0, y0, x1, y1) in boxes.items() if n not in (a, b)]
            first = 20 + 22 * k
            # the other side is for the way back: use it only with a wider bow
            wider = [s * (first + d) for d in (36, 72, 120, 180, 260) for s in (1, -1)]
            bend = _free_bend(pos[a], pos[b], [first, *wider], others)
            line = _arrow(pos[a], pos[b], bend, rect(a, 1), rect(b, 3))
        drawn.append((e["id"], _needs(e["requires"], e["consumes"]), line))

    # what gates an exit goes beside its line, off the rooms and the other labels; where no place is
    # free, only its tooltip says it
    points = [pt for _, _, line in drawn for pt in line.points]
    labels = [_label("lbl", text, line, 26, 6.0, taken, points, width) if text else ("", "") for _, text, line in drawn]
    tips = [i if label or not text else f"{i}: needs {text}" for (i, text, _), (_, label) in zip(drawn, labels)]
    parts = [f'<path class="exit" d="{line.d}"><title>{_esc(tip)}</title></path>'
             f'<polygon class="head" points="{line.head}"/>' for tip, (_, _, line) in zip(tips, drawn)]
    for n, items in rooms:
        x, y = pos[n]
        x0, y0, _, _ = boxes[n]
        is_start, is_goal = n == start_room, n in goal_rooms
        tip = f"room {n}: " + (", ".join(items) if items else "no items")
        tag = ", ".join(t for t, on in (("start", is_start), ("goal", is_goal)) if on)
        name, lying = _short(n, int((bw - 8) / 6.9)), _short(", ".join(items), int((bw - 8) / 5.8))
        # the goal room has a second border, so it is not known by its colour alone
        inner = (f'<rect x="{_num(x0 + 5)}" y="{_num(y0 + 5)}" width="{bw - 10}" height="{ROOM_H - 10}" rx="3"/>'
                 if is_goal else "")
        parts.append(
            f'<g class="room{" start" if is_start else ""}{" goal" if is_goal else ""}"><title>{_esc(tip)}</title>'
            f'<rect x="{_num(x0)}" y="{_num(y0)}" width="{bw}" height="{ROOM_H}" rx="6"/>{inner}'
            + (f'<text class="tag" x="{_num(x0 + 2)}" y="{_num(y0 - 7)}">{tag}</text>' if tag else "")
            + f'<text class="name" x="{_num(x)}" y="{_num(y + (-4 if items else 4))}">{_esc(name)}</text>'
            f'<text class="items" x="{_num(x)}" y="{_num(y + 13)}">{_esc(lying)}</text></g>'
        )
    parts += [leader for leader, _ in labels] + [label for _, label in labels]
    around = [(x0 - pad, y0 - pad, x1 + pad, y1 + pad) for x0, y0, x1, y1 in boxes.values()]
    around += [_around(x, y, 12, 12) for x, y in points]
    around += [(x0, y0 - 8, x1, y1 + 8) for x0, y0, x1, y1 in taken]
    return _svg("Room map", "img", around, "".join(parts))


# --- the state graph and the table of states ---


_CLASS_WORDS = {"win": "still winnable", "trap": "trap", "goal": "goal", "unknown": "not classified"}


def _kind(state: dict, complete: bool, traps: set[int]) -> str:
    if state["goal"]:
        return "goal"
    # An unfinished graph has no winnable marks: classifying it would claim traps that are not known.
    if not complete:
        return "unknown"
    return "trap" if state["id"] in traps else "win"


def _shape(cls: str, kind: str, x: float, y: float) -> str:
    """The class of a state is a shape as well as a colour: trap square, goal star, the rest circles."""
    if kind == "trap":
        return f'<rect class="{cls} trap" x="{_num(x - 12)}" y="{_num(y - 12)}" width="24" height="24" rx="2"/>'
    if kind == "goal":
        tips = ((19 if k % 2 == 0 else 11.5, math.pi * (k / 5 - 0.5)) for k in range(10))
        points = " ".join(f"{_num(x + r * math.cos(a))},{_num(y + r * math.sin(a))}" for r, a in tips)
        return f'<polygon class="{cls} goal" points="{points}"/>'
    return f'<circle class="{cls} {kind}" cx="{_num(x)}" cy="{_num(y)}" r="{R}"/>'


def _state_graph(states: list[dict], moves: list[dict], kinds: dict[int, str], report: Report) -> tuple[str, int]:
    start = next(s["id"] for s in states if s["start"])
    links = [(m["src"], m["dst"]) for m in moves]
    columns = _ordered(_columns([s["id"] for s in states], links, start), links)
    rows = max(map(len, columns))
    gap = 46 if rows <= 6 else 34
    ys = _heights(columns, links, gap)
    pad = 30
    pitch = min(150, max(56, (PIC_WIDTH - 2 * pad) // max(len(columns) - 1, 1)))
    width = 2 * pad + (len(columns) - 1) * pitch
    col = {sid: c for c, ids in enumerate(columns) for sid in ids}
    pos = {sid: (pad + c * pitch, pad + ys[sid]) for sid, c in col.items()}
    fatal = {(f.src, f.dst, f.label) for f in report.fatal_moves}
    named = {(f.src, f.dst, f.label) for f, _ in fatal_groups(report)}

    def inside(sid: int, margin: float) -> Inside:
        x0, y0 = pos[sid]
        if kinds[sid] == "trap":
            return lambda x, y: abs(x - x0) < 12 + margin and abs(y - y0) < 12 + margin
        r = (16 if kinds[sid] == "goal" else R) + margin + (7 if sid == start else 0)
        return lambda x, y: math.hypot(x - x0, y - y0) < r

    two_way = set(links)
    plain, bold, points, to_label = [], [], [], []
    seen: dict[tuple[int, int], int] = defaultdict(int)
    for m in moves:
        a, b, label = m["src"], m["dst"], m["label"]
        is_fatal = (a, b, label) in fatal
        k = seen[(a, b)]
        seen[(a, b)] += 1
        if a == b:
            line = _loop(pos[a][0], pos[a][1] - R, 8 + 3 * k)
        else:
            if col[a] == col[b]:  # not straight through the states between them
                near = [sid for sid, c in col.items() if abs(c - col[a]) <= 1 and sid not in (a, b)]
                bends = (s * (44 + 14 * k + d) for d in (0, 18, 36, 54, 72) for s in (1, -1))
                bend = _free_bend(pos[a], pos[b], bends, [_around(*pos[sid], 2 * R, 2 * R) for sid in near])
            else:
                bend = (16 if (b, a) in two_way else 0) + 14 * k
            line = _arrow(pos[a], pos[b], bend, inside(a, 1), inside(b, 2), 11 if is_fatal else 7)
        points += line.points
        cls = " fatal" if is_fatal else ""
        (bold if is_fatal else plain).append(
            f'<path class="move{cls}" d="{line.d}"><title>{_esc(label)}</title></path>'
            f'<polygon class="head{cls}" points="{line.head}"/>')
        if is_fatal:
            to_label.append(((a, b, label), line))

    nodes = []
    taken = []
    for s in states:
        sid, kind = s["id"], kinds[s["id"]]
        x, y = pos[sid]
        tip = f"state {sid}: room {s['room']}, carrying {', '.join(s['inv']) if s['inv'] else 'nothing'}"
        if s["flags"]:
            tip += f", flags {', '.join(s['flags'])}"
        if kind == "trap":
            tip += " (trap: the goal can no longer be reached)"
        ring = f'<circle class="start-ring" cx="{_num(x)}" cy="{_num(y)}" r="{R + 8}"/>' if s["start"] else ""
        nodes.append(
            f'<a class="node" id="g{sid}" href="#s{sid}"><title>{_esc(tip)}</title>{_shape("state", kind, x, y)}{ring}'
            f'<circle class="hit" cx="{_num(x)}" cy="{_num(y)}" r="{HIT}"/>'
            f'<text class="sid" x="{_num(x)}" y="{_num(y + 4)}">{sid}</text></a>')
        size = 2 * (R + 10 if s["start"] else 20 if kind == "goal" else R + 2)
        taken.append(_around(x, y, size, size))
    around = [*taken, (0, 0, width, 0), *(_around(x, y, 8, 8) for x, y in points)]
    # One label for each different fatal move, off the states and the red lines. The other
    # occurrences are the thick red lines only, with the text in their tooltips.
    taken += [_around(x, y, 5, 5) for _, line in to_label for x, y in line.points]
    labels = [_label("flabel", key[2], line, 40, 6.8, taken, points, width) for key, line in to_label if key in named]
    body = "".join([*plain, *bold, *(leader for leader, _ in labels), *nodes, *(label for _, label in labels)])
    x0, y0, x1, y1 = (f(b[i] for b in [*around, *taken]) for i, f in enumerate((min, min, max, max)))
    # a group, not an image: an image would hide the links inside it from assistive technology
    return _svg("State graph", "group", [(min(x0, 0), y0 - 8, max(x1, width), y1 + 8)], body)


def _state_table(states: list[dict], moves: list[dict], kinds: dict[int, str], report: Report) -> str:
    """The graph as text. It is always visible, in a box that scrolls, and not inside <details>:
    without JavaScript a link to a row does not open a closed <details> in every browser."""
    fatal = {(f.src, f.dst, f.label) for f in report.fatal_moves}
    out: dict[int, list[str]] = defaultdict(list)
    for m in moves:
        move = f'{_esc(m["label"])} → <a href="#s{m["dst"]}">{m["dst"]}</a>'
        if (m["src"], m["dst"], m["label"]) in fatal:
            move = f'<b class="fatal">fatal: {move}</b>'
        out[m["src"]].append(move)
    rows = []
    for s in states:
        sid, kind = s["id"], kinds[s["id"]]
        rows.append(
            f'<tr id="s{sid}"><th scope="row"><a href="#g{sid}">{sid}</a></th><td>{_esc(s["room"])}</td>'
            f'<td>{_esc(", ".join(s["inv"]) if s["inv"] else "nothing")}</td>'
            f'<td>{_esc(", ".join(s["flags"]) if s["flags"] else "none")}</td>'
            f'<td class="{kind}-text">{"start, " if s["start"] else ""}{_CLASS_WORDS[kind]}</td>'
            f'<td>{"<br>".join(out[sid]) or "none"}</td></tr>')
    head = "".join(f'<th scope="col">{h}</th>' for h in ("State", "Room", "Carrying", "Flags", "Class", "Moves out"))
    return ('<h2 id="states">States</h2>'
            "<p>The graph above as text. A state's number leads back to it in the graph; "
            "a number after an arrow is the state that move leads to.</p>"
            '<div class="scroll table" tabindex="0" role="region" aria-label="Table of states">'
            f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>")


def _legend(complete: bool) -> str:
    def key(shape: str) -> str:
        return f'<svg class="key" viewBox="0 0 40 40" aria-hidden="true">{shape}</svg>'

    ring = f'<circle class="ring" cx="20" cy="20" r="{R + 4}"/>'
    arrow = ('<path class="sw move fatal" d="M2,20 H26"/><polygon class="head fatal" points="38,20 24,14 24,26"/>')
    items = [f"{key(ring)}start", f"{key(_shape('sw', 'goal', 20, 20))}goal"]
    if complete:
        items += [f"{key(_shape('sw', 'win', 20, 20))}the goal is still reachable",
                  f"{key(_shape('sw', 'trap', 20, 20))}trap: the goal is no longer reachable",
                  f"{key(arrow)}fatal move: from a safe state into a trap"]
    else:
        items += [f"{key(_shape('sw', 'unknown', 20, 20))}state (not classified)"]
    return '<ul class="legend"><li><b>Legend</b></li>' + "".join(f"<li>{i}</li>" for i in items) + "</ul>"


# --- the head of the page ---


def _icon(verdict: str) -> str:
    """The shapes of the state graph again: a circle is safe, a square is a trap, dashed is unknown."""
    if verdict == "OK":
        shape = '<circle class="win" cx="16" cy="16" r="15"/><path class="mark" d="M9,16.5 l5,5 l9,-10"/>'
    elif verdict == "INCOMPLETE":
        shape = '<circle class="unknown" cx="16" cy="16" r="14"/><text x="16" y="23">?</text>'
    else:
        shape = ('<rect class="trap" x="1" y="1" width="30" height="30" rx="3"/>'
                 '<path class="mark" d="M10,10 l12,12 m0,-12 l-12,12"/>')
    return f'<svg class="icon" viewBox="0 0 32 32" aria-hidden="true">{shape}</svg>'


def _meaning(r: Report) -> str:
    """What the verdict means, in one plain sentence."""
    if r.verdict == "OK":
        return "No reachable state is a dead end."
    if r.verdict == "UNBEATABLE":
        return "The goal cannot be reached at all."
    n, total = len(fatal_groups(r)), len(r.fatal_moves)
    times = f" (in {total} different situations)" if total > n else ""
    return f"{plural(n, 'move')} {'makes' if n == 1 else 'make'} this level unwinnable{times}."


def _steps(steps: tuple[str, ...]) -> str:
    """Moves in a row; each stays in one piece, since "enemy_room-" and ">next_room" on two lines are hard to read."""
    last = len(steps) - 1
    return " ".join(f'<span class="step">{_esc(x)}{"," if k < last else ""}</span>' for k, x in enumerate(steps))


def _findings(r: Report) -> str:
    """What `softlock.report` prints under the verdict: fatal moves, walkthrough, warnings."""
    groups = fatal_groups(r)
    out = ""
    if groups:
        cards = []
        for f, n in groups:
            times = f"(fatal in {n} different situations; the shortest is shown)" if n > 1 else ""
            path = "(not computed)" if f.path is None else _steps(f.path) or "from the start"
            reason = "(not computed)" if f.reason is None else f.reason
            cards.append(f'<li class="fatal-move"><p class="what"><code>{_esc(f.label)}</code> <span class="times">{times}</span></p>'
                         f"<dl><dt>how to get there</dt><dd>{path}</dd><dt>why</dt><dd>{_esc(reason)}</dd></dl></li>")
        out += f'<h2>Fatal move{"" if len(groups) == 1 else "s"}</h2><ul class="fatal-list">{"".join(cards)}</ul>'
    if r.walkthrough is not None:
        walk = _steps(r.walkthrough) or "none, the start is already the goal"
        out += f"<p>Shortest walkthrough ({plural(len(r.walkthrough), 'move')}): {walk}</p>"
    out += "".join(f'<p class="muted">{_esc(w)}</p>' for w in warning_lines(r))
    if r.verdict == "SOFTLOCK" and r.explained < len(r.fatal_moves):
        out += (f'<p class="muted">Note: {r.explained} of {len(r.fatal_moves)} fatal moves, counted in every situation, were explained '
                f"(limit {checks.MAX_EXPLAINED}); the verdict and the list of fatal moves are complete.</p>")
    return out


def render_html(db: relate.Connection, max_drawn_states: int = MAX_DRAWN_STATES) -> str:
    """The whole page as a string (see the module docstring)."""
    level = db.execute(Q_LEVEL).single()
    complete = bool(level["complete"])
    n_states = db.execute(Q_STATE_COUNT).single()["n"]
    report = run_checks(db)
    states = db.execute(Q_PIC_STATES).fetchall()
    start_room = next(s["room"] for s in states if s["start"])
    goal_rooms = {r["room"] for r in db.execute(Q_PIC_GOAL).fetchall()}  # also when no state reaches it
    carried = db.execute(Q_PIC_INVENTORY).single()["inventory"] or []  # absent in stores built before it
    inventory = f"<p>Start inventory: {_esc(', '.join(carried))}</p>" if carried else ""

    counts = ""
    if complete:
        counts = f", {plural(len(report.traps), 'trap state')}, {plural(len(report.fatal_moves), 'fatal move')}"
        meaning = f'<p class="meaning">{_meaning(report)}</p>'
    else:
        meaning = (f'<p class="banner">INCOMPLETE: state limit {_esc(level["max_states"])} reached; '
                   "nothing is guaranteed</p>")
    room_map, room_width = _room_map(db, start_room, goal_rooms)
    table = ""
    if n_states > max_drawn_states:
        graph_width = 400
        graph = f"<p>state graph too large to draw ({n_states} states)</p>"
    else:
        moves = db.execute(Q_PIC_MOVES).fetchall()
        kinds = {s["id"]: _kind(s, complete, set(report.traps)) for s in states}
        svg, graph_width = _state_graph(states, moves, kinds, report)
        graph = ("<p>Each column is one more move away from the start. Hover over a state for its room, items "
                 'and flags, or select it to go to its row in the <a href="#states">table of states</a>.</p>'
                 f"{_legend(complete)}"
                 f'<div class="scroll" tabindex="0" role="region" aria-label="State graph, scrollable">{svg}</div>')
        table = _state_table(states, moves, kinds, report)
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="color-scheme" content="light dark">'
        f"<title>SoftLock: {_esc(level['name'])}</title>"
        f"<style>{_CSS}</style></head><body><main>"
        f'<header><p class="kicker">SoftLock level report</p><h1>{_esc(level["name"])}</h1>'
        f'<p class="result">{_icon(report.verdict)}<span><span class="verdict">{_esc(report.verdict)}</span> '
        f"({plural(n_states, 'state')}{counts})</span></p>{meaning}</header>"
        f"{inventory}{_findings(report)}"
        '<div class="pics">'
        f'<section style="--w:{room_width}px"><h2>Room map</h2>'
        "<p>An arrow is an exit; its text is what the exit needs. "
        "The text under a room's name is the items lying there.</p>"
        f'<div class="scroll" tabindex="0" role="region" aria-label="Room map, scrollable">{room_map}</div></section>'
        f'<section style="--w:{graph_width}px"><h2>State graph</h2>{graph}</section></div>'
        f"{table}"
        "</main></body></html>\n"
    )
