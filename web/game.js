// Session logic and text formatting for the page. Pure functions over plain data: no DOM,
// no Relate. Every conclusion (winnable, traps, fatal moves) arrives already computed by
// Cypher; this file only keeps the current state id and history, and words the results the
// way softlock.report does in Python.

const plural = (n, word) => (n === 1 ? `${n} ${word}` : `${n} ${word}s`);

export const newGame = (startId) => ({ current: startId, history: [] });

export const applyMove = (game, move) => ({
  current: move.dst,
  history: [...game.history, { from: game.current, label: move.label, kind: move.kind, ref: move.ref }],
});

export function undo(game) {
  if (game.history.length === 0) return game;
  const last = game.history[game.history.length - 1];
  return { current: last.from, history: game.history.slice(0, -1) };
}

export const restart = (game) => newGame(game.history.length ? game.history[0].from : game.current);

export const moveCount = (game) => game.history.length;

// The items still lying in their rooms: those the player's own `take` moves have not picked
// up (a take move's ref is the Item id). Bookkeeping of the history, not a graph search.
export function itemsLeft(items, game) {
  const taken = new Set(game.history.filter((h) => h.kind === 'take').map((h) => h.ref));
  return items.filter((i) => !taken.has(i.id));
}

export function statusLine(state, moves, game, checked) {
  const n = moveCount(game);
  if (state.goal) return { kind: 'won', text: `You reached the goal in ${plural(n, 'move')}.` };
  if (checked && state.winnable !== true) {
    return { kind: 'stuck', text: 'You are stuck: the goal cannot be reached from here.' };
  }
  if (moves.length === 0) return { kind: 'dead-end', text: 'No moves left.' };
  return { kind: 'playing', text: `Moves: ${n}` };
}

// `fatal` is a column of Q_WEB_MOVES (the condition of Q_FATAL_MOVES); no state is marked
// before Check level, so the badge waits for it.
export function moveBadge(move, checked) {
  return checked && move.fatal === true ? 'leads into a trap' : null;
}

export function verdictLine(report) {
  if (report.verdict === 'OK') return 'OK — no reachable state is a dead end';
  if (report.verdict === 'UNBEATABLE') return 'UNBEATABLE — the goal cannot be reached at all';
  return `${report.verdict} — ${plural(report.traps.length, 'trap state')}, ${plural(report.fatalMoves.length, 'fatal move')}`;
}

// One entry per exit/item/action that is fatal: its shortest explained occurrence (any
// occurrence if none is explained; ties by smallest src) and the count of all occurrences.
export function fatalGroups(report) {
  const groups = new Map();
  for (const f of report.fatalMoves) {
    if (!groups.has(f.ref)) groups.set(f.ref, []);
    groups.get(f.ref).push(f);
  }
  const len = (f) => (f.path ? f.path.length : 0);
  const out = [];
  for (const occurrences of groups.values()) {
    const explained = occurrences.filter((f) => f.path != null);
    const pool = explained.length ? explained : occurrences;
    const move = pool.reduce((best, f) => (len(f) < len(best) || (len(f) === len(best) && f.src < best.src) ? f : best));
    out.push({ move, count: occurrences.length });
  }
  return out;
}

export function fatalText(f) {
  const how = f.path == null ? '(not computed)' : f.path.length ? f.path.join(', ') : 'from the start';
  return [`Fatal move: ${f.label}`, `  how to get there: ${how}`, `  why: ${f.reason == null ? '(not computed)' : f.reason}`];
}

// Same wording as softlock.report.render after a `Fatal move:` line.
export const fatalNote = (count) => (count > 1 ? `  (fatal in ${count} different situations; the shortest is shown)` : '');

export function walkthroughText(report) {
  if (report.verdict === 'UNBEATABLE' || report.walkthrough == null) {
    return { heading: 'There is no walkthrough: the goal cannot be reached.', steps: [] };
  }
  if (report.walkthrough.length === 0) return { heading: 'You start at the goal.', steps: [] };
  return { heading: `One way to win (${plural(report.walkthrough.length, 'move')})`, steps: [...report.walkthrough] };
}

export function warningLines(report) {
  return [
    ...report.deadRooms.map((x) => `Warning: room '${x}' is never reachable`),
    ...report.deadItems.map((x) => `Warning: item '${x}' is never picked up`),
  ];
}

// ---- room map geometry (same box sizes as softlock.picture._room_map) ----

const BW = 130, BH = 54, CW = 230, RH = 110, MARGIN = 30, HEAD = 8;
const num = (x) => (Math.round(x * 10) / 10).toFixed(1);
const FINITE_MAX = 1e9;

// Distance from a box centre to its border along unit direction (ux, uy).
const borderDist = (ux, uy) =>
  Math.min(Math.abs(ux) > 1e-9 ? BW / 2 / Math.abs(ux) : FINITE_MAX, Math.abs(uy) > 1e-9 ? BH / 2 / Math.abs(uy) : FINITE_MAX) + 2;

function arrowHead(bx, by, ux, uy) {
  const k = HEAD / 2.5;
  return `${num(bx)},${num(by)} ${num(bx - ux * HEAD - uy * k)},${num(by - uy * HEAD + ux * k)} ` +
    `${num(bx - ux * HEAD + uy * k)},${num(by - uy * HEAD - ux * k)}`;
}

// A quadratic curve between two box centres with a sideways bend, trimmed to the box borders.
// With `both`, the start gets an arrowhead too (`tail`).
function curve(ax, ay, bx, by, bend, both = false) {
  const dx = bx - ax, dy = by - ay;
  const length = Math.hypot(dx, dy) || 1;
  const cx = (ax + bx) / 2 - (dy / length) * bend, cy = (ay + by) / 2 + (dx / length) * bend;
  const sx = cx - ax, sy = cy - ay, ex = bx - cx, ey = by - cy;
  const sn = Math.hypot(sx, sy) || 1, en = Math.hypot(ex, ey) || 1;
  const t1 = borderDist(sx / sn, sy / sn), t2 = borderDist(ex / en, ey / en);
  const vx = sx / sn, vy = sy / sn;
  const start = [ax + vx * t1, ay + vy * t1];
  const p0 = both ? [start[0] + vx * HEAD * 0.8, start[1] + vy * HEAD * 0.8] : start;
  const tip = [bx - (ex / en) * t2, by - (ey / en) * t2];
  const ux = ex / en, uy = ey / en;
  const p1 = [tip[0] - ux * HEAD * 0.8, tip[1] - uy * HEAD * 0.8];
  return {
    p0, c: [cx, cy], p1,
    d: `M${num(p0[0])},${num(p0[1])} Q${num(cx)},${num(cy)} ${num(p1[0])},${num(p1[1])}`,
    head: arrowHead(tip[0], tip[1], ux, uy),
    tail: both ? arrowHead(start[0], start[1], -vx, -vy) : null,
    label: { x: (ax + bx) / 4 + cx / 2, y: (ay + by) / 4 + cy / 2 },
    // the label may slide along the curve between the box centres: at(t), t = 0.5 is `label`
    at: (t) => {
      const u = 1 - t;
      return { x: u * u * ax + 2 * u * t * cx + t * t * bx, y: u * u * ay + 2 * u * t * cy + t * t * by };
    },
  };
}

const samples = (cv) => Array.from({ length: 41 }, (_, i) => {
  const t = i / 40, u = 1 - t;
  return [u * u * cv.p0[0] + 2 * u * t * cv.c[0] + t * t * cv.p1[0], u * u * cv.p0[1] + 2 * u * t * cv.c[1] + t * t * cv.p1[1]];
});

// A label (about 40 x 16 px around its anchor) is clear when no other line and no room box is under it.
const LABEL_DX = 22, LABEL_DY = 9;
function labelClear(pt, others, rooms) {
  const near = ([x, y]) => Math.abs(x - pt.x) < LABEL_DX && Math.abs(y - (pt.y - 4)) < LABEL_DY;
  return !others.some((pts) => pts.some(near)) &&
    !rooms.some((b) => pt.x + LABEL_DX > b.x && pt.x - LABEL_DX < b.x + b.w && pt.y + 4 > b.y && pt.y - 13 < b.y + b.h);
}

// How many sampled points of the curve fall inside a box other than the two it connects.
function crossings(cv, boxes) {
  let hits = 0;
  for (let i = 0; i <= 40; i++) {
    const t = i / 40, u = 1 - t;
    const x = u * u * cv.p0[0] + 2 * u * t * cv.c[0] + t * t * cv.p1[0];
    const y = u * u * cv.p0[1] + 2 * u * t * cv.c[1] + t * t * cv.p1[1];
    if (boxes.some((b) => x > b.x - 4 && x < b.x + b.w + 4 && y > b.y - 4 && y < b.y + b.h + 4)) hits++;
  }
  return hits;
}

function loop(x, top, r) {
  const p = [x - r * 0.6, top - r * 0.8, x - r * 2, top - r * 3.2, x + r * 2, top - r * 3.2, x + r * 0.6, top - r * 0.8];
  let ux = p[6] - p[4], uy = p[7] - p[5];
  const n = Math.hypot(ux, uy) || 1;
  ux /= n; uy /= n;
  return {
    d: `M${num(p[0])},${num(p[1])} C${num(p[2])},${num(p[3])} ${num(p[4])},${num(p[5])} ${num(p[6])},${num(p[7])}`,
    head: arrowHead(p[6], p[7], ux, uy),
    label: { x, y: top - r * 2.7 },
  };
}

// Pairs the two directions of each `both: true` exit (same `passage`, opposite ends) into one
// line. Returns lines in the order of their first exit: {exits: [exit] or [there, back]}.
function lines(exits) {
  const out = [];
  const open = new Map(); // passage -> lines with one direction still unpaired
  for (const e of exits) {
    if (e.passage != null && e.src !== e.dst) {
      const waiting = open.get(e.passage) ?? [];
      const i = waiting.findIndex((l) => l.exits[0].src === e.dst && l.exits[0].dst === e.src);
      if (i >= 0) {
        waiting[i].exits.push(e);
        waiting.splice(i, 1);
        continue;
      }
      const line = { exits: [e] };
      waiting.push(line);
      open.set(e.passage, waiting);
      out.push(line);
      continue;
    }
    out.push({ exits: [e] });
  }
  return out;
}

export function mapGeometry(layout, exits) {
  const names = Object.keys(layout);
  const rooms = names.map((name) => ({
    name, x: MARGIN + layout[name][0] * CW, y: MARGIN + layout[name][1] * RH, w: BW, h: BH,
  }));
  const byName = new Map(rooms.map((r) => [r.name, r]));
  const width = 2 * MARGIN + BW + Math.max(0, ...names.map((n) => layout[n][0])) * CW;
  const height = 2 * MARGIN + BH + Math.max(0, ...names.map((n) => layout[n][1])) * RH;
  const seen = new Map();
  const bump = (key) => {
    const k = seen.get(key) || 0;
    seen.set(key, k + 1);
    return k;
  };
  const edges = lines(exits).map(({ exits: group }) => {
    const e = group[0];
    const both = group.length === 2;
    const base = { id: both ? e.passage : e.id, ids: group.map((x) => x.id), src: e.src, dst: e.dst, both };
    const k = bump(`${e.src}\u0000${e.dst}`);
    if (both) bump(`${e.dst}\u0000${e.src}`);
    const a = byName.get(e.src), b = byName.get(e.dst);
    if (e.src === e.dst) {
      const lp = loop(a.x + BW / 2, a.y, 10 + 4 * k);
      return { ...base, ...lp, tail: null };
    }
    const ax = a.x + BW / 2, ay = a.y + BH / 2, bx = b.x + BW / 2, by = b.y + BH / 2;
    const others = rooms.filter((r) => r !== a && r !== b);
    // Prefer the usual bend (for a passage both ways: a straight line); if it runs through an
    // unrelated box, try wider bends on both sides.
    const first = both ? 22 * k : 24 + 22 * k;
    const wider = both ? 24 : 12;
    const candidates = [first, ...[0, 40, 80, 130, 190].flatMap((extra) => [-(first + extra + (both ? 24 : 0)), first + extra + wider])];
    let best = null;
    for (const bend of candidates) {
      const cv = curve(ax, ay, bx, by, bend, both);
      const score = crossings(cv, others);
      if (best === null || score < best.score) best = { cv, score };
      if (score === 0) break;
    }
    return { ...base, d: best.cv.d, head: best.cv.head, tail: best.cv.tail, label: best.cv.label, cv: best.cv };
  });
  // Slide a label along its line when it would sit on another line or a room.
  const drawn = edges.map((e) => (e.cv ? samples(e.cv) : []));
  edges.forEach((e, i) => {
    if (!e.cv) return;
    const others = drawn.filter((_, j) => j !== i);
    if (labelClear(e.label, others, rooms)) return;
    for (const t of [0.4, 0.6, 0.33, 0.67, 0.27, 0.73]) {
      const pt = e.cv.at(t);
      if (labelClear(pt, others, rooms)) {
        e.label = pt;
        return;
      }
    }
  });
  for (const e of edges) delete e.cv;
  return { width, height, rooms, edges };
}
