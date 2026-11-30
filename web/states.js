// The state graph as plain data: where each situation stands in the picture and which lines
// join them. Pure functions, no DOM and no Relate. Everything here is geometry: a state's
// column is its distance from the start in moves, its row keeps the lines short, and the order
// in which a checked graph lights up is its distance to the goal. What is a trap and which move
// is fatal is never decided here: both are columns of the query rows.
import { flagText, inventoryText, pretty } from './words.js';

const SWEEPS = 8;
export const pairKey = (a, b) => `${a}>${b}`;

// Breadth first over `next`; returns Map id -> distance.
function distances(from, next) {
  const depth = new Map(from.map((id) => [id, 0]));
  const queue = [...from];
  for (let i = 0; i < queue.length; i++) {
    for (const id of next.get(queue[i]) ?? []) {
      if (depth.has(id)) continue;
      depth.set(id, depth.get(queue[i]) + 1);
      queue.push(id);
    }
  }
  return depth;
}

// `states` and `moves` are the rows of Q_WEB_GRAPH_STATES and Q_WEB_GRAPH_MOVES. Returns
// {columns: [[id]], at: Map id -> {col, row}, links: [{a, b, both, labels}], rounds: Map id -> n,
// tallest}. A link stands for every move between two states: `both` when there is a move each
// way. `rounds` is the distance to the nearest goal state; a state the goal cannot be reached
// from has no round.
export function layoutStates(states, moves) {
  const out = new Map(), into = new Map(), near = new Map();
  const add = (map, key, value) => {
    const list = map.get(key);
    if (list) list.push(value);
    else map.set(key, [value]);
  };
  const links = new Map();
  for (const m of moves) {
    add(out, m.src, m.dst);
    add(into, m.dst, m.src);
    if (m.src !== m.dst) {
      add(near, m.src, m.dst);
      add(near, m.dst, m.src);
    }
    const there = links.get(pairKey(m.src, m.dst));
    const back = links.get(pairKey(m.dst, m.src));
    if (there) there.labels.push(m.label);
    else if (back) {
      back.both = true;
      back.labels.push(m.label);
    } else {
      links.set(pairKey(m.src, m.dst), { a: m.src, b: m.dst, both: false, labels: [m.label] });
    }
  }
  const depth = distances(states.filter((s) => s.start).map((s) => s.id), out);
  const beyond = Math.max(-1, ...depth.values()) + 1; // never seen: every stored state is reachable
  const columns = [];
  for (const s of states) {
    const col = depth.get(s.id) ?? beyond;
    (columns[col] ??= []).push(s.id);
  }
  for (let c = 0; c < columns.length; c++) columns[c] ??= [];

  // Rows: each column is ordered by the mean height of its neighbours, forth and back a few
  // times; a column is centred, so heights are counted from the middle line.
  const height = new Map();
  const settle = (list) => list.forEach((id, i) => height.set(id, i - (list.length - 1) / 2));
  columns.forEach(settle);
  for (let sweep = 0; sweep < SWEEPS; sweep++) {
    const order = sweep % 2 ? [...columns].reverse() : columns;
    for (const list of order) {
      const pull = new Map(list.map((id) => {
        const around = near.get(id) ?? [];
        return [id, around.length ? around.reduce((sum, n) => sum + height.get(n), 0) / around.length : height.get(id)];
      }));
      list.sort((a, b) => pull.get(a) - pull.get(b) || a - b);
      settle(list);
    }
  }

  const at = new Map();
  columns.forEach((list, col) => list.forEach((id, i) => at.set(id, { col, row: i - (list.length - 1) / 2 })));
  return {
    columns, at, links: [...links.values()],
    rounds: distances(states.filter((s) => s.goal).map((s) => s.id), into),
    tallest: Math.max(1, ...columns.map((list) => list.length)),
  };
}

const PAD = 24, MAX_STEP_X = 190, MAX_STEP_Y = 46, MIN_STEP_Y = 5.4;
const FEW = 14; // a graph of so few states has room for words

// Pixel positions of a layout in a box `width` wide and about `height` high:
// {width, height, r, words, x(id), y(id)}. The box grows taller than asked when the rows need
// it; `words` says that there is room to write beside the states.
export function placeStates({ columns, at, tallest }, width, height) {
  const stepX = columns.length > 1 ? Math.min(MAX_STEP_X, (width - 2 * PAD) / (columns.length - 1)) : 0;
  const stepY = tallest > 1 ? Math.max(MIN_STEP_Y, Math.min(MAX_STEP_Y, (height - 2 * PAD) / (tallest - 1))) : 0;
  const words = at.size <= FEW && stepX >= 104 && (tallest === 1 || stepY >= 36);
  const h = Math.max(64, 2 * PAD + stepY * (tallest - 1) + (words ? 12 : 0));
  const w = 2 * PAD + stepX * (columns.length - 1);
  const left = PAD + Math.max(0, (width - w) / 2);
  const r = Math.max(2.4, Math.min(9, stepY ? stepY * 0.4 : 9, stepX ? stepX * 0.28 : 9));
  return {
    width, height: h, r, stepX, stepY, words,
    x: (id) => left + at.get(id).col * stepX,
    y: (id) => (h - (words ? 12 : 0)) / 2 + at.get(id).row * stepY,
  };
}

// What a state row is: before Check level nothing is known about traps.
export function stateKind(state, checked) {
  if (state.goal === true) return 'goal';
  if (!checked) return 'open';
  return state.winnable === true ? 'safe' : 'trap';
}

const KIND_TEXT = { goal: 'the goal', safe: 'the goal can still be reached', trap: 'trap: the goal can no longer be reached' };

// A situation in words: the room, what is carried, what has been set.
export function stateText(state, checked) {
  const parts = [`In ${pretty(state.room)}`];
  const inv = inventoryText(state.inv);
  if (inv) parts.push(`carrying ${inv}`);
  for (const f of state.flags ?? []) parts.push(flagText(f));
  const kind = KIND_TEXT[stateKind(state, checked)];
  return `${parts.join(', ')}${kind ? ` (${kind})` : ''}`;
}

// The short name written under a state when there is room: `kitchen, key`, and what tells it from
// the other states of that name: `kitchen, cellar open`.
export function stateLabel(state, states = []) {
  const name = (s) => [pretty(s.room), inventoryText(s.inv)].filter(Boolean).join(', ');
  const same = states.filter((s) => s.id !== state.id && name(s) === name(state));
  const own = (state.flags ?? []).filter((f) => same.some((s) => !(s.flags ?? []).includes(f)));
  return [name(state), ...own.map((f) => flagText(f).replace(/^door to /, ''))].join(', ');
}

// The moves of a game as pairs of states, for drawing the trail of the player.
export function trail(game) {
  const ids = [...game.history.map((h) => h.from), game.current];
  return ids.slice(1).map((id, i) => [ids[i], id]);
}

// The state an arrow key leads to from `id`: up and down within the column, left and right to
// the next column, along a line where there is one, else to the nearest height.
export function neighbour({ columns, at, links }, id, key) {
  const { col, row } = at.get(id);
  const list = columns[col];
  if (key === 'ArrowUp' || key === 'ArrowDown') return list[list.indexOf(id) + (key === 'ArrowUp' ? -1 : 1)] ?? id;
  const next = columns[col + (key === 'ArrowRight' ? 1 : -1)];
  if (!next?.length) return id;
  const joined = new Set(links.flatMap((l) => (l.a === id ? [l.b] : l.b === id ? [l.a] : [])));
  const pool = next.filter((n) => joined.has(n));
  return (pool.length ? pool : next).reduce((best, n) => (Math.abs(at.get(n).row - row) < Math.abs(at.get(best).row - row) ? n : best));
}
