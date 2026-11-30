import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { WASM_BYTES } from '../engine.js';
import { previewRows } from '../preview.js';
import { layoutStates, neighbour, placeStates, stateKind, stateLabel, stateText, trail } from '../states.js';
import { nodeEngine } from './node-engine.mjs';

const DATA = new URL('../data/', import.meta.url);
const files = ['levels', 'levels-broken', 'generated'].flatMap((set) => readdirSync(new URL(`${set}/`, DATA)).map((f) => `${set}/${f}`));
const graphOf = (file) => JSON.parse(readFileSync(new URL(file, DATA), 'utf8'));
const s = (id, over = {}) => ({ id, room: `r${id}`, inv: [], flags: [], start: id === 0, goal: false, winnable: null, ...over });
const m = (src, dst, label = `${src}-${dst}`) => ({ src, dst, kind: 'go', label, ref: label, fatal: false });

test('a state stands in the column of its distance from the start', () => {
  const states = [s(0), s(1), s(2), s(3, { goal: true })];
  const g = layoutStates(states, [m(0, 1), m(1, 0), m(0, 2), m(1, 3), m(2, 3)]);
  assert.deepEqual(g.columns.map((c) => [...c].sort()), [[0], [1, 2], [3]]);
  assert.equal(g.tallest, 2);
  assert.deepEqual([...g.rounds], [[3, 0], [1, 1], [2, 1], [0, 2]]);
  assert.equal(g.at.get(1).row + g.at.get(2).row, 0, 'a column is centred on the middle line');
});

test('moves there and back are one link; a move one way and a loop stay themselves', () => {
  const g = layoutStates([s(0), s(1)], [m(0, 1, 'there'), m(1, 0, 'back'), m(0, 1, 'there too'), m(1, 1, 'loop')]);
  assert.deepEqual(g.links, [
    { a: 0, b: 1, both: true, labels: ['there', 'back', 'there too'] },
    { a: 1, b: 1, both: false, labels: ['loop'] },
  ]);
});

test('a state no move leads to goes after the last column; one state alone is a graph too', () => {
  assert.deepEqual(layoutStates([s(0), s(1), s(7)], [m(0, 1)]).columns, [[0], [1], [7]]);
  const one = layoutStates([s(0, { goal: true })], []);
  assert.deepEqual(one.columns, [[0]]);
  const p = placeStates(one, 600, 180);
  assert.ok(p.x(0) > 0 && p.y(0) > 0 && p.y(0) < p.height);
});

test('rows keep the lines short: two chains do not cross', () => {
  // 0 -> 1, 2; 1 -> 4 and 2 -> 3 as two separate chains, listed crosswise
  const g = layoutStates([s(0), s(1), s(2), s(3), s(4)], [m(0, 1), m(0, 2), m(1, 4), m(2, 3)]);
  const up = (id) => g.at.get(id).row;
  assert.equal(up(1) < up(2), up(4) < up(3));
});

test('placeStates: inside the box, one x per column, no two states on one spot', () => {
  const states = Array.from({ length: 9 }, (_, i) => s(i));
  const g = layoutStates(states, states.slice(1).map((x) => m(0, x.id)));
  for (const [w, h] of [[300, 120], [1000, 190], [1000, 10]]) {
    const p = placeStates(g, w, h);
    const spots = new Set(states.map((x) => `${p.x(x.id)},${p.y(x.id)}`));
    assert.equal(spots.size, 9);
    for (const x of states) {
      assert.ok(p.x(x.id) - p.r >= 0 && p.x(x.id) + p.r <= w && p.y(x.id) - p.r >= 0 && p.y(x.id) + p.r <= p.height);
    }
    assert.ok(p.stepY === 0 || p.stepY > 2 * p.r, 'states of one column do not touch');
  }
});

test('stateKind and stateText say nothing about traps before the check', () => {
  const st = s(1, { room: 'ice_beam_room', inv: ['key', 'key'], flags: ['open:a->b', 'gate_unlocked'] });
  assert.equal(stateKind(st, false), 'open');
  assert.equal(stateKind(st, true), 'trap');
  assert.equal(stateKind({ ...st, winnable: true }, true), 'safe');
  assert.equal(stateKind({ ...st, goal: true }, false), 'goal');
  assert.equal(stateText(st, false), 'In ice beam room, carrying key ×2, door to b open, gate unlocked');
  assert.equal(stateText(st, true), 'In ice beam room, carrying key ×2, door to b open, gate unlocked (trap: the goal can no longer be reached)');
  assert.equal(stateText(s(1, { room: 'hall', winnable: true }), true), 'In hall (the goal can still be reached)');
  assert.equal(stateText(s(1, { room: 'hall', goal: true }), false), 'In hall (the goal)');
});

test('stateLabel: room and pockets, and what tells states of one name apart', () => {
  const a = s(0, { room: 'kitchen' }), b = s(1, { room: 'kitchen', inv: ['key'] });
  const c = s(2, { room: 'kitchen', flags: ['open:kitchen->cellar'] }), d = s(3, { room: 'cellar', flags: ['open:kitchen->cellar'] });
  const all = [a, b, c, d];
  assert.deepEqual(all.map((x) => stateLabel(x, all)), ['kitchen', 'kitchen, key', 'kitchen, cellar open', 'cellar']);
});

test('trail and neighbour', () => {
  assert.deepEqual(trail({ current: 5, history: [] }), []);
  assert.deepEqual(trail({ current: 5, history: [{ from: 0 }, { from: 2 }] }), [[0, 2], [2, 5]]);
  const g = layoutStates([s(0), s(1), s(2), s(3)], [m(0, 1), m(0, 2), m(2, 3)]);
  const [top, low] = g.columns[1];
  assert.equal(neighbour(g, top, 'ArrowDown'), low);
  assert.equal(neighbour(g, low, 'ArrowDown'), low, 'the end of a column is the end');
  assert.equal(neighbour(g, 2, 'ArrowRight'), 3);
  assert.equal(neighbour(g, 1, 'ArrowRight'), 3, 'no line: the nearest state of the next column');
  assert.equal(neighbour(g, 3, 'ArrowLeft'), 2, 'along the line');
  assert.equal(neighbour(g, 0, 'ArrowLeft'), 0);
});

test('every shipped level: the layout agrees with the rows Relate returns', async () => {
  const engine = await nodeEngine();
  for (const file of files) {
    engine.load(graphOf(file));
    const before = engine.rows('Q_WEB_GRAPH_STATES');
    assert.ok(before.every((x) => x.winnable == null) && engine.rows('Q_WEB_GRAPH_MOVES').every((x) => x.fatal === false), `${file}: nothing known before the check`);
    const report = engine.check();
    const states = engine.rows('Q_WEB_GRAPH_STATES');
    const moves = engine.rows('Q_WEB_GRAPH_MOVES');
    const g = layoutStates(states, moves);
    assert.equal(g.at.size, report.states, file);
    assert.equal(g.columns.flat().length, report.states, file);
    // the order the picture lights up in covers exactly the states Cypher marked
    for (const x of states) assert.equal(g.rounds.has(x.id), x.winnable === true, `${file}: state ${x.id}`);
    const traps = states.filter((x) => stateKind(x, true) === 'trap').map((x) => x.id);
    assert.deepEqual(traps, report.traps, file);
    assert.deepEqual(moves.filter((x) => x.fatal).map((x) => [x.src, x.dst, x.label]),
      report.fatalMoves.map((x) => [x.src, x.dst, x.label]), file);
    // a fatal move has no way back, so it is always a link of its own
    for (const f of report.fatalMoves) {
      assert.ok(g.links.some((l) => l.a === f.src && l.b === f.dst && !l.both), `${file}: ${f.label}`);
    }
    assert.deepEqual(layoutStates(states, moves), g, `${file}: the same picture every time`);
  }
});

test('every shipped level: the preview shows the rows the queries return', async () => {
  const engine = await nodeEngine();
  const sorted = (rows) => rows.map((r) => ({ ...r, ...(r.sets ? { sets: [...r.sets].sort() } : {}), ...(r.consumes ? { consumes: [...r.consumes].sort() } : {}) }));
  for (const file of files) {
    const graph = graphOf(file);
    const p = previewRows(graph);
    engine.load(graph);
    assert.deepEqual(p.rooms, engine.rows('Q_PIC_ROOMS').map((r) => r.name), file);
    assert.deepEqual(sorted(p.exits), sorted(engine.rows('Q_WEB_EXITS')), file);
    assert.deepEqual(p.items, engine.rows('Q_WEB_ITEMS'), file);
    assert.deepEqual(sorted(p.actions), sorted(engine.rows('Q_WEB_ACTIONS')), file);
    assert.equal(p.goalRoom, engine.rows('Q_PIC_GOAL')[0]?.room ?? null, file);
    assert.deepEqual(p.inventory, engine.rows('Q_PIC_INVENTORY')[0]?.inventory ?? [], file);
    const st = engine.state(engine.startId());
    assert.deepEqual([p.start.room, p.start.inv, p.start.flags, p.start.goal], [st.room, st.inv, st.flags, st.goal === true], file);
  }
});

test('WASM_BYTES is the size of the vendored file', () => {
  assert.equal(WASM_BYTES, statSync(new URL('../vendor/relate-wasm/relate_bg.wasm', import.meta.url)).size);
});
