// The dungeon as plain data: where the rooms stand, how the corridors run between them, where
// doors, items and levers are, and what a state row and its move rows look like on that map.
// Pure functions, no DOM and no Relate. Nothing here decides what is a trap or which move is
// possible: sceneState only copies `winnable`, `fatal`, the trap rooms and the offered moves
// into the picture. A door the hero stands at is drawn ready only when a move through it is
// offered; the requirement text is read for the sign beside the door and for a gate far away.

// ---- sizes (canvas pixels) ----
const ROOM_COLS = 5, ROOM_ROWS = 3; // a room covers 5 x 3 cells of the routing grid
const COL_W = 28, ROW_H = 38; // so a room is 140 x 114
const STUB = 16; // the strip next to a wall: corridors only leave or enter a room through it
const LANE = 28; // a corridor lane between rooms; a lane no corridor runs along takes no space
const LANES = 4, OUTER = 2; // lanes between two rooms; lanes around the whole map
const MIN_GAP = 12; // the least width of the lanes between two rooms
const ROOMY = { rowH: 50, gapX: 60 }; // taller rooms, wider gaps: for a map whose door signs do not fit
const PAD = 6;
const MAX_COLS = 6; // a longer map is folded
const DOOR_CLEAR = 30; // from a door to any corridor but its own
const SIGN = 20; // the round sign beside a door
export const WALL = 7, TOP_WALL = 15, CORRIDOR = 18;

const TURN = 5, CROSS = 14, OFF_CENTRE = 2, CROWDED = 3;
const DX = [1, 0, -1, 0], DY = [0, 1, 0, -1];

// ---- the requirement language (softlock.expr), for drawing doors only ----

const TOKEN = /\s*(?:(>=)|([()])|(\d+)|([A-Za-z_][A-Za-z0-9_]*))/y;
const KEYWORDS = new Set(['true', 'and', 'or', 'not']);

// {test({inv, flags}) -> bool, names: [name]} or null when the text is not an expression.
function parse(text) {
  if (typeof text !== 'string') return null;
  const tokens = [];
  TOKEN.lastIndex = 0;
  while (text.slice(TOKEN.lastIndex).trim() !== '') {
    const m = TOKEN.exec(text);
    if (!m) return null;
    tokens.push(m[1] ?? m[2] ?? (m[3] !== undefined ? Number(m[3]) : { name: m[4] }));
  }
  let pos = 0;
  const names = new Set();
  const word = (w) => tokens[pos]?.name === w;
  const fail = () => { throw new Error('bad expression'); };
  const atom = () => {
    const t = tokens[pos++];
    if (t === '(') {
      const inner = or();
      if (tokens[pos++] !== ')') fail();
      return inner;
    }
    if (!t?.name || (KEYWORDS.has(t.name) && t.name !== 'true')) fail();
    if (t.name === 'true') return () => true;
    names.add(t.name);
    if (tokens[pos] === '>=') {
      const n = tokens[pos + 1];
      if (typeof n !== 'number') fail();
      pos += 2;
      return (s) => s.inv.filter((i) => i === t.name).length >= n;
    }
    return (s) => s.inv.includes(t.name) || s.flags.includes(t.name);
  };
  const unary = () => {
    if (!word('not')) return atom();
    pos++;
    const inner = unary();
    return (s) => !inner(s);
  };
  const chain = (next, w, join) => () => {
    let left = next();
    while (word(w)) {
      pos++;
      const a = left, b = next();
      left = join(a, b);
    }
    return left;
  };
  const and = chain(unary, 'and', (a, b) => (s) => a(s) && b(s));
  const or = chain(and, 'or', (a, b) => (s) => a(s) || b(s));
  try {
    const test = or();
    if (pos !== tokens.length) return null;
    return { test, names: [...names] };
  } catch {
    return null;
  }
}

// Whether `requires` holds for a state row's inv and flags; null when it cannot be read.
export function meets(requires, state) {
  const p = parse(requires);
  return p ? p.test({ inv: state.inv ?? [], flags: state.flags ?? [] }) : null;
}

// ---- icons ----

const ICONS = [['key', /key/i], ['rope', /rope/i], ['gem', /gem|jewel|crystal|diamond/i], ['lantern', /lantern|lamp|torch/i]];
export const iconKind = (name) => ICONS.find(([, re]) => re.test(name))?.[0] ?? 'pouch';

function hash(text) {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  return h >>> 0;
}

// ---- corridors ----

// Which exits share one corridor: the two directions of a `both: true` passage, and a lone
// exit with the lone exit that leads back (a door and the way back through it). Every other
// exit, a second one between the same rooms included, gets a corridor of its own.
export function corridorGroups(exits) {
  const out = [];
  const waiting = new Map(); // passage -> groups with one direction still unpaired
  for (const e of exits) {
    const back = (g) => g.exits.length === 1 && g.exits[0].src === e.dst && g.exits[0].dst === e.src;
    let mate = null;
    if (e.src !== e.dst) {
      if (e.passage != null) {
        const list = waiting.get(e.passage) ?? [];
        mate = list.find(back) ?? null;
        if (!mate) waiting.set(e.passage, [...list, null]); // placeholder, replaced below
      } else {
        mate = out.find((g) => g.exits[0].passage == null && back(g)) ?? null;
      }
    }
    if (mate) {
      mate.exits.push(e);
      continue;
    }
    const group = { exits: [e] };
    if (e.passage != null && e.src !== e.dst) {
      const list = waiting.get(e.passage);
      list[list.length - 1] = group;
    }
    out.push(group);
  }
  return out;
}

// Where the rooms stand on the grid. The level file gives each room a column (its distance
// from the start) and a row; the columns are kept and the rows chosen again, column by
// column, so that joined rooms sit level with each other and the corridors come out short.
// Returns {room: [col, row]}.
export function arrange(layout, rooms, exits) {
  const pos = new Map(rooms.map((n) => [n, [...layout[n]]]));
  const columns = new Map();
  for (const n of rooms) columns.set(pos.get(n)[0], [...(columns.get(pos.get(n)[0]) ?? []), n]);
  for (const list of columns.values()) list.sort((a, b) => pos.get(a)[1] - pos.get(b)[1] || (a < b ? -1 : 1));
  const height = Math.max(...[...columns.values()].map((list) => list.length));
  const links = corridorGroups(exits.filter((e) => pos.has(e.src) && pos.has(e.dst) && e.src !== e.dst))
    .map((g) => [g.exits[0].src, g.exits[0].dst]);
  const cost = (name, row, taken) => {
    let sum = 0;
    for (const [a, b] of links) {
      if (a !== name && b !== name) continue;
      const other = a === name ? b : a;
      const [col, r] = taken.get(other) ?? pos.get(other);
      sum += col === pos.get(name)[0] ? Math.max(0, Math.abs(r - row) - 1) * 1.5 : Math.abs(r - row);
    }
    return sum;
  };
  const order = [...columns.keys()].sort((a, b) => a - b);
  for (let sweep = 0; sweep < 6; sweep++) {
    let moved = false;
    for (const col of sweep % 2 ? [...order].reverse() : order) {
      const list = columns.get(col);
      let best = null;
      // every way to give the rooms of this column distinct rows
      const place = (i, taken, used, sum) => {
        if (best && sum > best.sum + 1e-9) return;
        if (i === list.length) {
          const rows = list.map((n) => taken.get(n)[1]);
          const off = rows.reduce((n, r) => n + (r - (height - 1) / 2) ** 2, 0);
          if (!best || sum < best.sum - 1e-9 || off < best.off - 1e-9) best = { sum, off, rows };
          return;
        }
        for (let row = 0; row < height; row++) {
          if (used.has(row)) continue;
          taken.set(list[i], [col, row]);
          used.add(row);
          place(i + 1, taken, used, sum + cost(list[i], row, taken));
          used.delete(row);
          taken.delete(list[i]);
        }
      };
      place(0, new Map(), new Set(), 0);
      list.forEach((n, i) => {
        if (pos.get(n)[1] !== best.rows[i]) moved = true;
        pos.get(n)[1] = best.rows[i];
      });
    }
    if (!moved) break;
  }
  const rows = [...new Set([...pos.values()].map((p) => p[1]))].sort((a, b) => a - b); // no empty rows
  return Object.fromEntries(rooms.map((n) => [n, [pos.get(n)[0], rows.indexOf(pos.get(n)[1])]]));
}

// A map of more than MAX_COLS columns is folded like a snake: the rooms run left to right, the
// next strip of columns right to left under it, so a long corridor of rooms stays on the stage.
export function fold(layout) {
  const all = Object.values(layout);
  const cols = 1 + Math.max(0, ...all.map(([col]) => col));
  if (cols <= MAX_COLS) return layout;
  const rows = 1 + Math.max(0, ...all.map(([, row]) => row));
  const strip = Math.ceil(cols / Math.ceil(cols / MAX_COLS));
  return Object.fromEntries(Object.entries(layout).map(([name, [col, row]]) => {
    const n = Math.floor(col / strip), at = col % strip;
    return [name, [n % 2 ? strip - 1 - at : at, n * rows + row]];
  }));
}

class Heap {
  #a = [];
  get size() { return this.#a.length; }
  push(item) {
    const a = this.#a;
    a.push(item);
    for (let i = a.length - 1; i > 0;) {
      const p = (i - 1) >> 1;
      if (a[p][0] < a[i][0] || (a[p][0] === a[i][0] && a[p][1] < a[i][1])) break;
      [a[p], a[i]] = [a[i], a[p]];
      i = p;
    }
  }
  pop() {
    const a = this.#a, top = a[0], last = a.pop();
    if (a.length) {
      a[0] = last;
      for (let i = 0; ;) {
        let m = i;
        for (const c of [2 * i + 1, 2 * i + 2]) {
          if (c < a.length && (a[c][0] < a[m][0] || (a[c][0] === a[m][0] && a[c][1] < a[m][1]))) m = c;
        }
        if (m === i) break;
        [a[m], a[i]] = [a[i], a[m]];
        i = m;
      }
    }
    return top;
  }
}

// The tracks of one axis: lanes around the map, then per room a stub, the room's cells, a
// stub, and lanes up to the next room.
function tracks(count, cells) {
  const t = [];
  const lanes = (n, gap) => { for (let i = 0; i < n; i++) t.push({ kind: 'lane', gap }); };
  lanes(OUTER, -1);
  for (let c = 0; c < count; c++) {
    t.push({ kind: 'stub' });
    for (let i = 0; i < cells; i++) t.push({ kind: 'room' });
    t.push({ kind: 'stub' });
    lanes(c < count - 1 ? LANES : OUTER, c);
  }
  return t;
}
const firstCell = (index, cells) => OUTER + 1 + index * (cells + 2 + LANES);

// Where the corridors can leave a room: the stub cell outside each wall cell.
function ports(room) {
  const out = [];
  for (let i = 0; i < ROOM_ROWS; i++) {
    const cost = Math.abs(i - (ROOM_ROWS - 1) / 2) * OFF_CENTRE;
    out.push({ x: room.gx + ROOM_COLS, y: room.gy + i, dir: 0, cost }, { x: room.gx - 1, y: room.gy + i, dir: 2, cost });
  }
  for (let i = 0; i < ROOM_COLS; i++) {
    const cost = Math.abs(i - (ROOM_COLS - 1) / 2) * OFF_CENTRE;
    out.push({ x: room.gx + i, y: room.gy + ROOM_ROWS, dir: 1, cost }, { x: room.gx + i, y: room.gy - 1, dir: 3, cost });
  }
  return out;
}

// The cheapest corridor from room a to room b over the grid: straight where it can, few
// turns, never through a room or along another corridor; crossing one at a right angle costs.
// Returns the cells from a's port to b's port, or null.
function route(grid, a, b) {
  const { W, H, xs, ys, solid, axis } = grid;
  const key = (x, y, d) => (y * W + x) * 4 + d;
  const best = new Map();
  const from = new Map();
  const heap = new Heap();
  let seq = 0;
  const offer = (x, y, d, cost, prev) => {
    const k = key(x, y, d);
    if (best.has(k) && best.get(k) <= cost) return;
    best.set(k, cost);
    from.set(k, prev);
    heap.push([cost, seq++, x, y, d]);
  };
  const free = (p) => !solid[p.y * W + p.x] && axis[p.y * W + p.x] === 0;
  // a doorway right next to another one is cramped: it costs
  const crowded = (p) => (p.dir % 2 === 0
    ? (solid[(p.y - 1) * W + p.x] || solid[(p.y + 1) * W + p.x])
    : (solid[p.y * W + p.x - 1] || solid[p.y * W + p.x + 1])) ? CROWDED : 0;
  // a corridor from a room back to itself leaves through the top wall and returns through a side
  const loop = a === b;
  for (const p of ports(a)) if (free(p) && (!loop || p.dir === 3)) offer(p.x, p.y, p.dir, p.cost + crowded(p), -1);
  const ends = new Map(ports(b).filter((p) => free(p) && (!loop || p.dir % 2 === 0))
    .map((p) => [key(p.x, p.y, (p.dir + 2) % 4), p.cost + crowded(p)]));
  let done = null;
  while (heap.size) {
    const [cost, , x, y, d] = heap.pop();
    const k = key(x, y, d);
    if (best.get(k) !== cost) continue;
    if (done && cost >= done.cost) break;
    if (ends.has(k)) { // a port of b, entered towards the room
      const total = cost + ends.get(k);
      if (!done || total < done.cost) done = { cost: total, k };
    }
    const cell = y * W + x;
    const stub = xs[x].kind === 'stub' || ys[y].kind === 'stub';
    if (!stub && axis[cell] === 0) {
      offer(x, y, (d + 1) % 4, cost + TURN, k);
      offer(x, y, (d + 3) % 4, cost + TURN, k);
    }
    // no run along a wall: a stub is only crossed at a right angle
    if ((d % 2 === 0 ? ys[y] : xs[x]).kind === 'stub') continue;
    const nx = x + DX[d], ny = y + DY[d];
    if (nx < 0 || ny < 0 || nx >= W || ny >= H) continue;
    const next = ny * W + nx;
    if (solid[next]) continue;
    const moving = d % 2 === 0 ? 1 : 2; // 1 = along x, 2 = along y
    if (axis[next] === moving || axis[next] === 3) continue;
    offer(nx, ny, d, cost + 1 + (axis[next] ? CROSS : 0), k);
  }
  if (!done) return null;
  const cells = [];
  for (let k = done.k; k !== -1; k = from.get(k)) {
    const c = k >> 2;
    if (cells.length === 0 || cells[0] !== c) cells.unshift(c);
  }
  return cells.map((c) => [c % W, (c - (c % W)) / W]);
}

function claim(grid, cells) {
  const { W, solid, axis } = grid;
  cells.forEach(([x, y], i) => {
    const c = y * W + x;
    const prev = cells[i - 1], next = cells[i + 1];
    const turn = prev && next && prev[0] !== next[0] && prev[1] !== next[1];
    if (!prev || !next || turn || axis[c]) solid[c] = 1;
    const other = prev ?? next;
    axis[c] |= other[1] === y ? 1 : 2;
  });
}

// ---- polylines ----

const dist = (a, b) => Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]); // corridors are orthogonal
const lengthOf = (points) => points.slice(1).reduce((n, p, i) => n + Math.hypot(p[0] - points[i][0], p[1] - points[i][1]), 0);

// The point `at` pixels along a polyline, and the direction of travel there in degrees.
export function pointAt(points, at) {
  let left = Math.max(0, at);
  for (let i = 1; i < points.length; i++) {
    const [x0, y0] = points[i - 1], [x1, y1] = points[i];
    const len = Math.hypot(x1 - x0, y1 - y0);
    if (left <= len || i === points.length - 1) {
      const t = len === 0 ? 0 : Math.min(1, left / len);
      const angle = Math.round((Math.atan2(y1 - y0, x1 - x0) * 180) / Math.PI);
      return { x: x0 + (x1 - x0) * t, y: y0 + (y1 - y0) * t, angle: angle === -180 ? 180 : angle };
    }
    left -= len;
  }
  return { x: points[0][0], y: points[0][1], angle: 0 };
}

function tidy(points) {
  const out = [];
  for (const p of points) {
    const a = out[out.length - 2], b = out[out.length - 1];
    if (b && b[0] === p[0] && b[1] === p[1]) continue;
    if (a && ((a[0] === b[0] && b[0] === p[0]) || (a[1] === b[1] && b[1] === p[1]))) out.pop();
    out.push(p);
  }
  return out;
}

// The middle of the longest straight stretch, as a distance from the start.
function longestMiddle(points) {
  let best = 0, at = 0, walked = 0;
  for (let i = 1; i < points.length; i++) {
    const len = dist(points[i - 1], points[i]);
    if (len > best + 0.01) {
      best = len;
      at = walked + len / 2;
    }
    walked += len;
  }
  return at;
}

// ---- the scene ----

const TINTS = ['#f2c14e', '#7fd1e8', '#e88bd0', '#9be07a', '#ff9d5c', '#c9a7ff'];
const BASE_TINT = { key: '#f2c14e', rope: '#d9b77e', gem: '#6fe0f0', lantern: '#ffb454', pouch: '#c98f5e' };

// The scene at the usual size; when some door or its sign finds no clear place there (several
// corridors side by side between two rooms), once more with more room, if that helps.
export function buildScene(input) {
  const usual = build(input, { rowH: ROW_H, gapX: MIN_GAP });
  if (usual.crowded === 0) return usual.scene;
  const roomy = build(input, ROOMY);
  return roomy.crowded < usual.crowded ? roomy.scene : usual.scene;
}

function build({ layout: given, rooms, exits, items = [], goalRoom = null, startRoom = null, actions = [], inventory = [] }, { rowH, gapX }) {
  let crowded = 0; // doors that found no clear place
  const missing = rooms.filter((n) => !Object.hasOwn(given, n));
  if (missing.length) throw new Error(`the level file has no map position for room ${missing.join(', ')}`);
  const spots = new Set(rooms.map((n) => given[n].join(',')));
  if (spots.size < rooms.length) throw new Error('the level file puts two rooms on one map position');
  const layout = fold(arrange(given, rooms, exits));
  const cols = 1 + Math.max(0, ...rooms.map((n) => layout[n][0]));
  const rows = 1 + Math.max(0, ...rooms.map((n) => layout[n][1]));
  const xs = tracks(cols, ROOM_COLS), ys = tracks(rows, ROOM_ROWS);
  const W = xs.length, H = ys.length;
  const grid = { W, H, xs, ys, solid: new Uint8Array(W * H), axis: new Uint8Array(W * H) };

  const cellRooms = rooms.map((name) => ({ name, gx: firstCell(layout[name][0], ROOM_COLS), gy: firstCell(layout[name][1], ROOM_ROWS) }));
  const cellRoom = new Map(cellRooms.map((r) => [r.name, r]));
  for (const r of cellRooms) {
    for (let y = 0; y < ROOM_ROWS; y++) {
      for (let x = 0; x < ROOM_COLS; x++) {
        grid.solid[(r.gy + y) * W + r.gx + x] = 1;
      }
    }
  }

  // route the short corridors first: they get the straight lines
  const groups = corridorGroups(exits.filter((e) => cellRoom.has(e.src) && cellRoom.has(e.dst))).map((g, order) => {
    const a = cellRoom.get(g.exits[0].src), b = cellRoom.get(g.exits[0].dst);
    return { ...g, order, a, b, far: a === b ? 1e6 : Math.abs(a.gx - b.gx) + Math.abs(a.gy - b.gy) }; // loops last
  });
  for (const g of [...groups].sort((p, q) => p.far - q.far || p.order - q.order)) {
    g.cells = route(grid, g.a, g.b);
    if (g.cells) claim(grid, g.cells);
  }

  // a lane takes space only where a corridor runs along it
  const usedX = new Set(), usedY = new Set();
  for (const g of groups) {
    (g.cells ?? []).forEach(([x, y], i) => {
      const prev = g.cells[i - 1];
      if (prev) (prev[0] === x ? usedX : usedY).add(prev[0] === x ? x : y);
    });
  }
  const place = (ts, used, size, minGap) => {
    const w = ts.map((t, i) => (t.kind === 'room' ? size : t.kind === 'stub' ? STUB : used.has(i) ? LANE : 0));
    const gaps = new Map();
    ts.forEach((t, i) => {
      if (t.kind === 'lane' && t.gap >= 0 && t.gap < Math.max(...ts.filter((u) => u.kind === 'lane').map((u) => u.gap))) {
        gaps.set(t.gap, [...(gaps.get(t.gap) ?? []), i]);
      }
    });
    for (const idx of gaps.values()) {
      const short = minGap - idx.reduce((n, i) => n + w[i], 0);
      if (short > 0) {
        w[idx[0]] += short / 2;
        w[idx[idx.length - 1]] += short / 2;
      }
    }
    const start = [];
    let at = PAD;
    for (const width of w) {
      start.push(at);
      at += width;
    }
    return { start, w, size: at + PAD, mid: (i) => start[i] + w[i] / 2 };
  };
  const px = place(xs, usedX, COL_W, gapX), py = place(ys, usedY, rowH, MIN_GAP);

  const tintOf = (() => {
    const names = [...new Set([...items.map((i) => i.name), ...inventory])].sort();
    const tint = new Map();
    const seen = new Map();
    for (const name of names) {
      const kind = iconKind(name);
      const n = seen.get(kind) ?? 0;
      seen.set(kind, n + 1);
      tint.set(name, n === 0 ? BASE_TINT[kind] : TINTS[(TINTS.indexOf(BASE_TINT[kind]) + n + TINTS.length) % TINTS.length]);
    }
    return (name) => tint.get(name) ?? BASE_TINT[iconKind(name)];
  })();
  const itemNames = new Set([...items.map((i) => i.name), ...inventory]);

  const sceneRooms = cellRooms.map((r) => {
    const x = px.start[r.gx], y = py.start[r.gy], w = ROOM_COLS * COL_W, h = ROOM_ROWS * rowH;
    const inner = { x: x + WALL, y: y + TOP_WALL, w: w - 2 * WALL, h: h - TOP_WALL - WALL };
    const tiles = [];
    const tw = inner.w / 6, th = inner.h / 4;
    for (let j = 0; j < 4; j++) {
      for (let i = 0; i < 6; i++) {
        tiles.push({ x: inner.x + i * tw, y: inner.y + j * th, w: tw, h: th, shade: hash(`${r.name}/${i}/${j}`) % 4 });
      }
    }
    return {
      name: r.name, x, y, w, h, inner, tiles, goal: r.name === goalRoom, start: r.name === startRoom,
      hero: { x: x + w / 2, y: inner.y + inner.h / 2 + 20 }, plate: { x: inner.x + 4, y: inner.y + 4 },
      exit: { x: x + w - WALL - 24, y: inner.y + 26 },
    };
  });
  const sceneRoom = new Map(sceneRooms.map((r) => [r.name, r]));

  const wallPoint = (name, [x, y]) => {
    const r = sceneRoom.get(name), c = cellRoom.get(name);
    if (x < c.gx) return [r.x, py.mid(y)];
    if (x >= c.gx + ROOM_COLS) return [r.x + r.w, py.mid(y)];
    return [px.mid(x), y < c.gy ? r.y : r.y + r.h];
  };

  const sceneExits = {};
  const passages = groups.map((g, index) => {
    const a = g.a.name, b = g.b.name;
    let points, fallback = false;
    if (g.cells) {
      const first = g.cells[0], last = g.cells[g.cells.length - 1];
      points = tidy([wallPoint(a, first), ...g.cells.map(([x, y]) => [px.mid(x), py.mid(y)]), wallPoint(b, last)]);
    } else { // no room for a corridor (never seen): a straight line, so the level stays playable
      const ra = sceneRoom.get(a), rb = sceneRoom.get(b);
      points = [[ra.x + ra.w / 2, ra.y], [rb.x + rb.w / 2, rb.y + (a === b ? 0 : rb.h)]];
      fallback = true;
    }
    const length = lengthOf(points);
    const doors = [];
    for (const e of g.exits) {
      const forward = e.src === a && (e.dst === b) && (a !== b || e === g.exits[0]);
      sceneExits[e.id] = { id: e.id, src: e.src, dst: e.dst, requires: e.requires, door: e.door ?? null, passage: index, forward };
      const parsed = parse(e.requires);
      const spends = [...new Set(e.consumes ?? [])];
      // nothing needed, nothing spent, no door named: an open arch
      if (parsed && parsed.names.length === 0 && spends.length === 0 && e.door == null) continue;
      const same = e.door != null ? doors.find((d) => d.door === e.door) : null;
      if (same) { // one door both ways: it stands in the middle
        same.exits.push(e.id);
        same.middle = true;
        continue;
      }
      // The sign: an icon when the door needs one plain thing (`key`, `key >= 2`, or it only
      // spends one kind of item); any other requirement is shown as it is written.
      const text = String(e.requires);
      const plain = /^\s*([A-Za-z_][A-Za-z0-9_]*)\s*(?:>=\s*(\d+))?\s*$/.exec(text);
      let name = null, count = 1, label = null, needs = '';
      if (parsed && parsed.names.length === 0) {
        if (spends.length === 1) [name] = spends;
        else if (spends.length > 1) label = `spends ${spends.join(', ')}`;
      } else if (parsed && plain && parsed.names.length === 1) {
        name = plain[1];
        count = plain[2] === undefined ? 1 : Number(plain[2]);
      } else {
        label = text;
      }
      if (name) needs = count > 1 ? `${name} ×${count}` : name;
      else if (label) needs = label;
      const item = name !== null && itemNames.has(name);
      doors.push({
        id: e.id, exits: [e.id], door: e.door ?? null, kind: name !== null && !item ? 'gate' : 'door', text, needs, label, count,
        names: [...new Set([...(parsed ? parsed.names : []), ...spends])],
        icon: item ? iconKind(name) : null, tint: item ? tintOf(name) : null, forward, middle: false,
      });
    }
    const oneWay = g.exits.length === 1;
    const ledge = oneWay ? pointAt(points, Math.max(longestMiddle(points), Math.min(length, STUB + 14))) : null;
    const id = g.exits[0].passage ?? (oneWay ? g.exits[0].id : g.exits.map((e) => e.id).join(' / '));
    return { id, a, b, exits: g.exits.map((e) => e.id), oneWay, points, length, width: CORRIDOR, doors, ledge, fallback };
  });

  // Where each door stands on its corridor: by the room it is opened from (a door both ways:
  // in the middle), moved along until it is clear of every other corridor and door and its
  // sign, on one side or the other, covers nothing.
  const segments = passages.flatMap((p, i) => p.points.slice(1).map((q, k) => ({ i, a: p.points[k], b: q })));
  const away = (x, y, s) => Math.hypot(Math.max(Math.min(s.a[0], s.b[0]) - x, 0, x - Math.max(s.a[0], s.b[0])),
    Math.max(Math.min(s.a[1], s.b[1]) - y, 0, y - Math.max(s.a[1], s.b[1])));
  const overlap = (p, q) => Math.abs(p.x - q.x) < (p.w + q.w) / 2 && Math.abs(p.y - q.y) < (p.h + q.h) / 2;
  const band = (s, pad) => ({ x: (s.a[0] + s.b[0]) / 2, y: (s.a[1] + s.b[1]) / 2, w: Math.abs(s.a[0] - s.b[0]) + 2 * pad, h: Math.abs(s.a[1] - s.b[1]) + 2 * pad });
  const HALF = CORRIDOR / 2 + 4.5;
  const placed = [];
  passages.forEach((p, i) => {
    for (const d of p.doors) {
      const pts = d.forward || d.middle ? p.points : p.points.slice().reverse();
      const first = d.middle ? longestMiddle(pts) : Math.min(STUB / 2, p.length / 2);
      const tries = [first];
      for (let step = 5; step < p.length; step += 5) {
        if (first + step <= p.length - STUB / 2) tries.push(first + step);
        if (d.middle && first - step >= STUB / 2) tries.push(first - step);
      }
      const size = d.label ? { w: Math.min(d.label.length, 16) * 4.5 + 12, h: 14 } : { w: SIGN, h: SIGN };
      let best = null;
      for (const t of tries) {
        const at = pointAt(pts, t);
        const clear = Math.min(...segments.filter((s) => s.i !== i).map((s) => away(at.x, at.y, s)), Infinity);
        const upright = at.angle === 90 || at.angle === -90;
        const off = HALF + (upright ? size.w : size.h) / 2 + 1;
        const signs = (upright ? [1, -1] : [1, -1]).map((side) => ({ x: at.x + (upright ? side * off : 0), y: at.y + (upright ? 0 : side * off), ...size }));
        const free = (sign) => sign.x - sign.w / 2 >= 0 && sign.y - sign.h / 2 >= 0 && sign.x + sign.w / 2 <= px.size && sign.y + sign.h / 2 <= py.size
          && !segments.some((s) => overlap(sign, band(s, s.i === i ? HALF - 0.5 : HALF)))
          && !sceneRooms.some((r) => overlap(sign, { x: r.x + r.w / 2, y: r.y + r.h / 2, w: r.w - 4, h: r.h - 4 }))
          && !placed.some((o) => overlap(sign, { x: o.x, y: o.y, w: 28, h: 28 }) || overlap(sign, o.sign));
        const sign = signs.find(free) ?? null;
        const ok = clear >= DOOR_CLEAR && sign && !placed.some((o) => Math.hypot(o.x - at.x, o.y - at.y) < 28 || overlap(o.sign, { x: at.x, y: at.y, w: 28, h: 28 }));
        const score = (ok ? 1e6 : 0) + (sign ? 1e3 : 0) + Math.min(clear, DOOR_CLEAR);
        if (!best || score > best.score) best = { score, at, sign: sign ?? signs[0] };
        if (ok) break;
      }
      if (best.score < 1e6) crowded++;
      Object.assign(d, { x: best.at.x, y: best.at.y, angle: best.at.angle, sign: best.sign });
      delete d.forward;
      delete d.middle;
      placed.push(d);
    }
  });

  const count = new Map();
  const slot = (room) => {
    const n = count.get(room) ?? 0;
    count.set(room, n + 1);
    return n;
  };
  const sceneItems = items.filter((i) => sceneRoom.has(i.room)).map((i) => {
    const r = sceneRoom.get(i.room), n = slot(`item ${i.room}`);
    return {
      id: i.id, name: i.name, room: i.room, icon: iconKind(i.name), tint: tintOf(i.name),
      x: r.inner.x + 16 + (n % 3) * 26, y: r.inner.y + r.inner.h - 15 - Math.floor(n / 3) * 26,
    };
  });
  const sceneActions = actions.filter((a) => sceneRoom.has(a.room)).map((a) => {
    const r = sceneRoom.get(a.room), n = slot(`action ${a.room}`);
    const sets = [...(a.sets ?? [])], consumes = [...(a.consumes ?? [])];
    return {
      id: a.id, room: a.room, requires: a.requires, sets,
      kind: /lever/i.test(a.id) || (sets.length > 0 && consumes.length === 0) ? 'lever' : 'pedestal',
      x: r.inner.x + r.inner.w - 20 - (n % 2) * 38, y: r.inner.y + r.inner.h - 22 - Math.floor(n / 2) * 34,
    };
  });

  const scene = {
    width: px.size, height: py.size, rooms: sceneRooms, passages, exits: sceneExits, items: sceneItems, actions: sceneActions,
    inventory: [...inventory].map((name) => ({ name, icon: iconKind(name), tint: tintOf(name) })),
    tints: Object.fromEntries([...itemNames].sort().map((n) => [n, tintOf(n)])),
  };
  return { scene, crowded };
}

// What a state row and its move rows look like on the scene. `checked` gates everything that
// says "trap": before Check level the picture knows nothing about them.
export function sceneState(scene, { state, moves, itemsLeft, checked, trapRooms }) {
  const flags = [...(state.flags ?? [])], inv = [...(state.inv ?? [])];
  const stuck = checked === true && state.goal !== true && state.winnable !== true;
  const offered = new Set(moves.filter((m) => m.kind === 'go').map((m) => m.ref));

  // A door out of the hero's room is ready exactly when Relate offers the move through it. A
  // door elsewhere is drawn shut unless its `open:` flag is set; a gate elsewhere follows its flag.
  const doors = scene.passages.flatMap((p) => p.doors).map((d) => {
    const can = d.exits.some((id) => offered.has(id));
    if (d.kind === 'gate') {
      const here = d.exits.some((id) => scene.exits[id].src === state.room);
      return { exit: d.id, look: 'gate', raised: here ? can : meets(d.text, { inv, flags }) === true };
    }
    return { exit: d.id, look: d.door != null && flags.includes(`open:${d.door}`) ? 'open' : can ? 'unlockable' : 'locked' };
  });

  const left = new Set(itemsLeft.map((i) => i.id));
  const known = {
    go: (ref) => (Object.hasOwn(scene.exits, ref) ? `exit:${ref}` : null),
    take: (ref) => (scene.items.some((i) => i.id === ref) ? `item:${ref}` : null),
    do: (ref) => (scene.actions.some((a) => a.id === ref) ? `action:${ref}` : null),
  };
  const clickable = [];
  for (const move of moves) {
    const target = known[move.kind]?.(move.ref) ?? null;
    if (target && !clickable.some((c) => c.target === target)) clickable.push({ target, move });
  }

  const pockets = [];
  for (const name of inv) {
    const slot = pockets.find((p) => p.name === name);
    if (slot) slot.count++;
    else pockets.push({ name, count: 1 });
  }

  return {
    hero: { room: state.room, stuck, won: state.goal === true },
    doors,
    items: scene.items.map((i) => ({ id: i.id, visible: left.has(i.id) })),
    levers: scene.actions.filter((a) => a.kind === 'lever').map((a) => ({ id: a.id, on: a.sets.length > 0 && a.sets.every((f) => flags.includes(f)) })),
    clickable,
    pockets,
    flags,
    trapRooms: checked === true ? [...trapRooms] : [],
    fatalTargets: checked === true ? clickable.filter((c) => c.move.fatal === true).map((c) => c.target) : [],
  };
}
