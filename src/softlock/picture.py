"""One standalone HTML file: the room map and the state graph as inline SVG.

All data comes from read-only Cypher queries against the store. The layout is only
geometry: a state's column is its distance from the start in moves (a plain BFS over the
fetched rows, since this is drawing, not a conclusion), its row is the order of its id.
"""

from __future__ import annotations

import html
import math
from collections import defaultdict, deque

import relate

from softlock.checks import Q_FATAL_MOVES, Q_LEVEL, Q_STATE_COUNT, Q_TRAPS, run_checks
from softlock.report import plural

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
RETURN x.id AS id, a.name AS src, b.name AS dst, x.requires AS requires, x.door AS door
ORDER BY id"""

_CSS = """\
body{font:14px/1.4 system-ui,sans-serif;margin:16px;color:#1b1b1b;background:#fff}
h1{font-size:20px;margin:0 0 4px}h2{font-size:16px;margin:24px 0 6px}
.verdict{font-weight:bold}.banner{background:#fff3cd;border:2px solid #b58100;padding:8px 12px;font-weight:bold;margin:12px 0}
.scroll{overflow:auto;border:1px solid #ccc;max-width:100%}
svg{display:block;background:#fff;font:12px system-ui,sans-serif}
.room rect{fill:#f2f2f2;stroke:#555;stroke-width:1.5}.room.start rect{stroke:#000;stroke-width:4}
.room.goal rect{fill:#ffe9a8}.room text.items{fill:#555;font-size:11px}
.exit{fill:none;stroke:#555;stroke-width:1.5}.head{fill:#555}
.lbl{fill:#222;font-size:11px;text-anchor:middle;paint-order:stroke;stroke:#fff;stroke-width:3px}
.state{stroke:#333;stroke-width:1.5}.state.win{fill:#7ccf8a}.state.trap{fill:#e0594f}
.state.goal{fill:#f2c200}.state.unknown{fill:#d8d8d8}
.start-ring{fill:none;stroke:#000;stroke-width:4}
.sid{font-size:10px;text-anchor:middle;pointer-events:none}
.move{fill:none;stroke:#999;stroke-width:1}.move.fatal{stroke:#d01c1c;stroke-width:3.5}
.head.fatal{fill:#d01c1c}
.flabel{fill:#a30000;font-weight:bold;font-size:11px;text-anchor:middle;paint-order:stroke;stroke:#fff;stroke-width:3px}
.legend{margin:8px 0}.legend span{display:inline-block;margin-right:16px}
.sw{display:inline-block;width:12px;height:12px;border:1.5px solid #333;border-radius:50%;vertical-align:-2px;margin-right:4px}
.sw.win{background:#7ccf8a}.sw.trap{background:#e0594f}.sw.goal{background:#f2c200}.sw.unknown{background:#d8d8d8}
.sw.start{border-width:4px;border-color:#000}
.sw.fatal{border:0;border-radius:0;height:4px;width:22px;background:#d01c1c;vertical-align:3px}
@media print{.scroll{overflow:visible;border:0}svg{max-width:100%;height:auto}}
"""


def _esc(x: object) -> str:
    return html.escape(str(x), quote=True)


def _num(x: float) -> str:
    return f"{x:.1f}"


def _edge(x1: float, y1: float, x2: float, y2: float, bend: float, trim1: float, trim2: float):
    """A quadratic curve between two points (bend 0: straight), trimmed to the shapes' borders.

    Returns (path d, arrowhead points, label position). The head is a polygon, so the file
    needs no SVG markers or url() references."""
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy) or 1.0
    cx, cy = (x1 + x2) / 2 - dy / length * bend, (y1 + y2) / 2 + dx / length * bend
    sx, sy = cx - x1, cy - y1
    ex, ey = x2 - cx, y2 - cy
    sn, en = math.hypot(sx, sy) or 1.0, math.hypot(ex, ey) or 1.0
    ax, ay = x1 + sx / sn * trim1, y1 + sy / sn * trim1
    bx, by = x2 - ex / en * trim2, y2 - ey / en * trim2
    ux, uy = ex / en, ey / en
    size = 8
    head = (
        f"{_num(bx)},{_num(by)} "
        f"{_num(bx - ux * size - uy * size / 2.5)},{_num(by - uy * size + ux * size / 2.5)} "
        f"{_num(bx - ux * size + uy * size / 2.5)},{_num(by - uy * size - ux * size / 2.5)}"
    )
    d = f"M{_num(ax)},{_num(ay)} Q{_num(cx)},{_num(cy)} {_num(bx - ux * size * 0.8)},{_num(by - uy * size * 0.8)}"
    label = ((x1 + x2) / 4 + cx / 2, (y1 + y2) / 4 + cy / 2)
    return d, head, label


def _loop(x: float, y: float, r: float):
    p = [x - r * 0.6, y - r * 0.8, x - r * 2, y - r * 3.2, x + r * 2, y - r * 3.2, x + r * 0.6, y - r * 0.8]
    d = f"M{_num(p[0])},{_num(p[1])} C{_num(p[2])},{_num(p[3])} {_num(p[4])},{_num(p[5])} {_num(p[6])},{_num(p[7])}"
    ex, ey = p[6], p[7]
    ux, uy = (p[6] - p[4]), (p[7] - p[5])
    n = math.hypot(ux, uy)
    ux, uy = ux / n, uy / n
    size = 8
    head = (
        f"{_num(ex)},{_num(ey)} "
        f"{_num(ex - ux * size - uy * size / 2.5)},{_num(ey - uy * size + ux * size / 2.5)} "
        f"{_num(ex - ux * size + uy * size / 2.5)},{_num(ey - uy * size - ux * size / 2.5)}"
    )
    return d, head, (x, y - r * 2.7)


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


def _room_map(db: relate.Connection, start_room: str, goal_rooms: set[str]) -> str:
    rooms = [(r["name"], sorted(r["items"])) for r in db.execute(Q_PIC_ROOMS).fetchall()]
    exits = db.execute(Q_PIC_EXITS).fetchall()
    cells = room_layout([n for n, _ in rooms], [(e["src"], e["dst"]) for e in exits], start_room)
    bw, bh, cw, rh = 130, 54, 230, 110
    pos = {n: (30 + c * cw, 30 + i * rh) for n, (c, i) in cells.items()}
    width = 60 + bw + max(c for c, _ in cells.values()) * cw
    height = 60 + bh + (max(i for _, i in cells.values())) * rh

    parts = [f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" '
             f'aria-label="Room map" xmlns="http://www.w3.org/2000/svg">']
    seen: dict[tuple[str, str], int] = defaultdict(int)
    labels = []
    for e in exits:
        a, b = e["src"], e["dst"]
        k = seen[(a, b)]
        seen[(a, b)] += 1
        text = "" if e["requires"] in ("", "true") else e["requires"]  # label only what gates the exit
        ax, ay = pos[a][0] + bw / 2, pos[a][1] + bh / 2
        if a == b:
            d, head, (lx, ly) = _loop(ax, pos[a][1], 10)
            parts.append(f'<path class="exit" d="{d}"><title>{_esc(e["id"])}</title></path>'
                         f'<polygon class="head" points="{head}"/>')
            if text:
                labels.append((lx, ly - 4 - 12 * k, text))
            continue
        bx, by = pos[b][0] + bw / 2, pos[b][1] + bh / 2
        # trim to the box border (the box is wider than tall: use the rectangle, not a circle)
        dx, dy = bx - ax, by - ay
        t = min(abs(bw / 2 / dx) if dx else math.inf, abs(bh / 2 / dy) if dy else math.inf)
        trim = math.hypot(dx, dy) * t + 2
        d, head, (lx, ly) = _edge(ax, ay, bx, by, 24 + 22 * k, trim, trim)
        parts.append(f'<path class="exit" d="{d}"><title>{_esc(e["id"])}</title></path>'
                     f'<polygon class="head" points="{head}"/>')
        if text:
            labels.append((lx, ly, text))
    for n, items in rooms:
        x, y = pos[n]
        cls = "room" + (" start" if n == start_room else "") + (" goal" if n in goal_rooms else "")
        tip = f"room {n}: " + (", ".join(items) if items else "no items")
        shown = ", ".join(items)
        if len(shown) > 20:
            shown = shown[:19] + "…"
        parts.append(
            f'<g class="{cls}"><title>{_esc(tip)}</title><rect x="{x}" y="{y}" width="{bw}" height="{bh}" rx="6"/>'
            f'<text x="{x + bw / 2}" y="{y + 22}" text-anchor="middle" font-weight="bold">{_esc(n)}</text>'
            f'<text class="items" x="{x + bw / 2}" y="{y + 40}" text-anchor="middle">{_esc(shown)}</text></g>'
        )
    for lx, ly, text in labels:
        parts.append(f'<text class="lbl" x="{_num(lx)}" y="{_num(ly)}">{_esc(text)}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _state_graph(db: relate.Connection, complete: bool) -> str:
    states = db.execute(Q_PIC_STATES).fetchall()
    moves = db.execute(Q_PIC_MOVES).fetchall()
    # An unfinished graph has no winnable marks: classifying it would claim traps that are not proven.
    traps = {r["id"] for r in db.execute(Q_TRAPS).fetchall()} if complete else set()
    fatal = {(r["src"], r["dst"], r["label"]) for r in db.execute(Q_FATAL_MOVES).fetchall()} if complete else set()

    start = next(s["id"] for s in states if s["start"])
    out_edges: dict[int, list[int]] = defaultdict(list)
    for m in moves:
        out_edges[m["src"]].append(m["dst"])
    depth = {start: 0}
    queue = deque([start])
    while queue:
        cur = queue.popleft()
        for nxt in out_edges[cur]:
            if nxt not in depth:
                depth[nxt] = depth[cur] + 1
                queue.append(nxt)
    columns: dict[int, list[int]] = defaultdict(list)
    for s in states:  # ordered by id
        columns[depth.get(s["id"], 0)].append(s["id"])
    r, cw, rh = 14, 150, 42
    pos = {sid: (40 + c * cw, 40 + i * rh) for c, ids in columns.items() for i, sid in enumerate(ids)}
    width = 80 + max(columns) * cw
    height = 80 + (max(len(v) for v in columns.values()) - 1) * rh

    parts = [f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" '
             f'aria-label="State graph" xmlns="http://www.w3.org/2000/svg">']
    plain, bold, labels = [], [], []
    pair_seen: dict[tuple[int, int], int] = defaultdict(int)
    for m in moves:
        a, b, label = m["src"], m["dst"], m["label"]
        is_fatal = (a, b, label) in fatal
        (x1, y1), (x2, y2) = pos[a], pos[b]
        k = pair_seen[(a, b)]
        pair_seen[(a, b)] += 1
        if a == b:
            d, head, (lx, ly) = _loop(x1, y1, r)
        else:
            forward = depth.get(a, 0) < depth.get(b, 0)
            bend = (0 if forward else 30) + 14 * k
            d, head, (lx, ly) = _edge(x1, y1, x2, y2, bend, r + 1, r + 2)
        cls = "move fatal" if is_fatal else "move"
        shape = f'<path class="{cls}" d="{d}"><title>{_esc(label)}</title></path>'
        shape += f'<polygon class="head{" fatal" if is_fatal else ""}" points="{head}"/>'
        (bold if is_fatal else plain).append(shape)
        if is_fatal:
            labels.append(f'<text class="flabel" x="{_num(lx)}" y="{_num(ly - 6)}">{_esc(label)}</text>')
    parts += plain + bold
    for s in states:
        x, y = pos[s["id"]]
        if s["goal"]:
            kind = "goal"
        elif not complete:
            kind = "unknown"
        elif s["id"] in traps:
            kind = "trap"
        else:
            kind = "win"
        inv = ", ".join(s["inv"]) if s["inv"] else "nothing"
        tip = f"state {s['id']}: room {s['room']}, carrying {inv}"
        if s["flags"]:
            tip += f", flags {', '.join(s['flags'])}"
        if kind == "trap":
            tip += " (trap: the goal can no longer be reached)"
        ring = f'<circle class="start-ring" cx="{x}" cy="{y}" r="{r + 3}"/>' if s["start"] else ""
        parts.append(f'<g><title>{_esc(tip)}</title><circle class="state {kind}" cx="{x}" cy="{y}" r="{r}"/>'
                     f'{ring}<text class="sid" x="{x}" y="{y + 3.5}">{s["id"]}</text></g>')
    parts += labels
    parts.append("</svg>")
    return "".join(parts)


def _legend(complete: bool) -> str:
    items = ['<span><i class="sw start"></i>start</span>', '<span><i class="sw goal"></i>goal</span>']
    if complete:
        items += ['<span><i class="sw win"></i>the goal is still reachable</span>',
                  '<span><i class="sw trap"></i>trap: the goal is no longer reachable</span>',
                  '<span><i class="sw fatal"></i>fatal move: from a safe state into a trap</span>']
    else:
        items += ['<span><i class="sw unknown"></i>state (not classified)</span>']
    return '<p class="legend"><b>Legend</b> &nbsp; ' + "".join(items) + "</p>"


def render_html(db: relate.Connection, max_drawn_states: int = MAX_DRAWN_STATES) -> str:
    """The whole page as a string (see the module docstring)."""
    level = db.execute(Q_LEVEL).single()
    complete = bool(level["complete"])
    n_states = db.execute(Q_STATE_COUNT).single()["n"]
    report = run_checks(db)
    starts = db.execute(Q_PIC_STATES).fetchall()
    start_room = next(s["room"] for s in starts if s["start"])
    goal_rooms = {r["room"] for r in db.execute(Q_PIC_GOAL).fetchall()}  # also when no state reaches it
    carried = db.execute(Q_PIC_INVENTORY).single()["inventory"] or []  # absent in stores built before it
    inventory = f"<p>Start inventory: {_esc(', '.join(carried))}</p>" if carried else ""

    counts = ""
    banner = ""
    if complete:
        counts = f", {plural(len(report.traps), 'trap state')}, {plural(len(report.fatal_moves), 'fatal move')}"
    else:
        banner = (f'<p class="banner">INCOMPLETE: state limit {_esc(level["max_states"])} reached; '
                  "nothing is guaranteed</p>")
    if n_states > max_drawn_states:
        graph = f"<p>state graph too large to draw ({n_states} states)</p>"
    else:
        graph = f'<div class="scroll">{_state_graph(db, complete)}</div>'
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        f"<title>SoftLock: {_esc(level['name'])}</title>"
        f"<style>{_CSS}</style></head><body>"
        f"<h1>{_esc(level['name'])}</h1>"
        f'<p><span class="verdict">{_esc(report.verdict)}</span> ({plural(n_states, 'state')}{counts})</p>'
        f"{inventory}{banner}"
        "<h2>Room map</h2>"
        f'<div class="scroll">{_room_map(db, start_room, goal_rooms)}</div>'
        "<h2>State graph</h2>"
        "<p>Columns: distance from the start in moves. Hover a state for its room, items and flags.</p>"
        f"{_legend(complete)}{graph}"
        "</body></html>\n"
    )
