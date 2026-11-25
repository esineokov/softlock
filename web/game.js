// Session logic and text formatting for the page. Pure functions over plain data: no DOM,
// no Relate. Every conclusion (winnable, traps, fatal moves) arrives already computed by
// Cypher; this file only keeps the current state id and history, and words the results the
// way softlock.report does in Python.

const plural = (n, word) => (n === 1 ? `${n} ${word}` : `${n} ${word}s`);

export const newGame = (startId) => ({ current: startId, history: [] });

export const applyMove = (game, move) => ({
  current: move.dst,
  history: [...game.history, { from: game.current, label: move.label }],
});

export function undo(game) {
  if (game.history.length === 0) return game;
  const last = game.history[game.history.length - 1];
  return { current: last.from, history: game.history.slice(0, -1) };
}

export const restart = (game) => newGame(game.history.length ? game.history[0].from : game.current);

export const moveCount = (game) => game.history.length;

export function statusLine(state, moves, game, checked) {
  const n = moveCount(game);
  if (state.goal) return { kind: 'won', text: `You reached the goal in ${plural(n, 'move')}.` };
  if (checked && state.winnable !== true) {
    return { kind: 'stuck', text: 'You are stuck: the goal cannot be reached from here.' };
  }
  if (moves.length === 0) return { kind: 'dead-end', text: 'No moves left.' };
  return { kind: 'playing', text: `Moves: ${n}` };
}

export function moveBadge(state, move, checked) {
  return checked && state.winnable === true && move.dst_winnable !== true ? 'leads into a trap' : null;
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
function curve(ax, ay, bx, by, bend) {
  const dx = bx - ax, dy = by - ay;
  const length = Math.hypot(dx, dy) || 1;
  const cx = (ax + bx) / 2 - (dy / length) * bend, cy = (ay + by) / 2 + (dx / length) * bend;
  const sx = cx - ax, sy = cy - ay, ex = bx - cx, ey = by - cy;
  const sn = Math.hypot(sx, sy) || 1, en = Math.hypot(ex, ey) || 1;
  const t1 = borderDist(sx / sn, sy / sn), t2 = borderDist(ex / en, ey / en);
  const p0 = [ax + (sx / sn) * t1, ay + (sy / sn) * t1];
  const tip = [bx - (ex / en) * t2, by - (ey / en) * t2];
  const ux = ex / en, uy = ey / en;
  const p1 = [tip[0] - ux * HEAD * 0.8, tip[1] - uy * HEAD * 0.8];
  return {
    p0, c: [cx, cy], p1,
    d: `M${num(p0[0])},${num(p0[1])} Q${num(cx)},${num(cy)} ${num(p1[0])},${num(p1[1])}`,
    head: arrowHead(tip[0], tip[1], ux, uy),
    label: { x: (ax + bx) / 4 + cx / 2, y: (ay + by) / 4 + cy / 2 },
  };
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

export function mapGeometry(layout, exits) {
  const names = Object.keys(layout);
  const rooms = names.map((name) => ({
    name, x: MARGIN + layout[name][0] * CW, y: MARGIN + layout[name][1] * RH, w: BW, h: BH,
  }));
  const byName = new Map(rooms.map((r) => [r.name, r]));
  const width = 2 * MARGIN + BW + Math.max(0, ...names.map((n) => layout[n][0])) * CW;
  const height = 2 * MARGIN + BH + Math.max(0, ...names.map((n) => layout[n][1])) * RH;
  const seen = new Map();
  const edges = exits.map((e) => {
    const key = `${e.src}\u0000${e.dst}`;
    const k = seen.get(key) || 0;
    seen.set(key, k + 1);
    const a = byName.get(e.src), b = byName.get(e.dst);
    if (e.src === e.dst) {
      const lp = loop(a.x + BW / 2, a.y, 10 + 4 * k);
      return { id: e.id, src: e.src, dst: e.dst, ...lp };
    }
    const ax = a.x + BW / 2, ay = a.y + BH / 2, bx = b.x + BW / 2, by = b.y + BH / 2;
    const others = rooms.filter((r) => r !== a && r !== b);
    // Prefer the usual bend; if it runs through an unrelated box, try wider bends on both sides.
    const base = 24 + 22 * k;
    const candidates = [base, ...[0, 40, 80, 130, 190].flatMap((extra) => [-(base + extra), base + extra + 12])];
    let best = null;
    for (const bend of candidates) {
      const cv = curve(ax, ay, bx, by, bend);
      const score = crossings(cv, others);
      if (best === null || score < best.score) best = { cv, score };
      if (score === 0) break;
    }
    return { id: e.id, src: e.src, dst: e.dst, d: best.cv.d, head: best.cv.head, label: best.cv.label };
  });
  return { width, height, rooms, edges };
}
