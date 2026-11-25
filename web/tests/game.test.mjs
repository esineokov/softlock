import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  newGame, applyMove, undo, restart, moveCount, statusLine, moveBadge,
  verdictLine, fatalGroups, fatalText, warningLines, mapGeometry,
} from '../game.js';

const mv = (dst, label = 'go') => ({ dst, kind: 'exit', label, ref: label, dst_winnable: true });
const st = (over = {}) => ({ id: 0, room: 'a', inv: [], flags: [], goal: false, winnable: true, ...over });

test('newGame, applyMove, undo, restart, moveCount', () => {
  const g0 = newGame(0);
  assert.deepEqual(g0, { current: 0, history: [] });
  const g1 = applyMove(g0, mv(3, 'open door'));
  assert.deepEqual(g1, { current: 3, history: [{ from: 0, label: 'open door' }] });
  assert.deepEqual(g0, { current: 0, history: [] }, 'argument not mutated');
  const g2 = applyMove(g1, mv(5, 'take key'));
  assert.equal(moveCount(g2), 2);
  assert.deepEqual(undo(g2), g1);
  assert.deepEqual(g1.history, [{ from: 0, label: 'open door' }]);
  assert.deepEqual(restart(g2), g0);
  assert.equal(moveCount(g0), 0);
});

test('undo on empty history is a no-op', () => {
  assert.deepEqual(undo(newGame(0)), newGame(0));
});

test('statusLine: won, with plurals', () => {
  const goal = st({ goal: true });
  const g = (n) => ({ current: 1, history: Array.from({ length: n }, () => ({ from: 0, label: 'x' })) });
  assert.deepEqual(statusLine(goal, [], g(2), false), { kind: 'won', text: 'You reached the goal in 2 moves.' });
  assert.equal(statusLine(goal, [], g(1), false).text, 'You reached the goal in 1 move.');
  assert.equal(statusLine(goal, [mv(1)], newGame(0), true).text, 'You reached the goal in 0 moves.');
});

test('statusLine: stuck, dead end, playing', () => {
  const g = { current: 1, history: [{ from: 0, label: 'x' }] };
  assert.deepEqual(statusLine(st({ winnable: null }), [mv(2)], g, true),
    { kind: 'stuck', text: 'You are stuck: the goal cannot be reached from here.' });
  assert.deepEqual(statusLine(st({ winnable: null }), [mv(2)], g, false), { kind: 'playing', text: 'Moves: 1' });
  assert.deepEqual(statusLine(st(), [], g, false), { kind: 'dead-end', text: 'No moves left.' });
  assert.deepEqual(statusLine(st(), [mv(2)], g, true), { kind: 'playing', text: 'Moves: 1' });
});

test('statusLine returns to Moves: N after undo from a checked stuck state', () => {
  const g1 = applyMove(newGame(0), mv(1));
  const g2 = applyMove(g1, mv(2));
  assert.equal(statusLine(st({ winnable: null }), [mv(3)], g2, true).kind, 'stuck');
  assert.deepEqual(statusLine(st(), [mv(2)], undo(g2), true), { kind: 'playing', text: 'Moves: 1' });
});

test('moveBadge', () => {
  const bad = { ...mv(1), dst_winnable: null };
  assert.equal(moveBadge(st(), bad, true), 'leads into a trap');
  assert.equal(moveBadge(st(), bad, false), null);
  assert.equal(moveBadge(st(), mv(1), true), null);
  assert.equal(moveBadge(st({ winnable: null }), bad, true), null);
});

const rep = (over = {}) => ({
  level: 'x', verdict: 'SOFTLOCK', states: 5, traps: [1, 2],
  fatalMoves: [{ src: 0, dst: 1, label: 'a', ref: 'a', consumed: [], path: [], reason: 'r' }],
  deadRooms: [], deadItems: [], walkthrough: null, trapRooms: [], ...over,
});

test('verdictLine', () => {
  assert.equal(verdictLine(rep()), 'SOFTLOCK — 2 trap states, 1 fatal move');
  assert.equal(verdictLine(rep({ traps: [1], fatalMoves: [rep().fatalMoves[0], rep().fatalMoves[0]] })),
    'SOFTLOCK — 1 trap state, 2 fatal moves');
  assert.equal(verdictLine(rep({ verdict: 'OK' })), 'OK — no reachable state is a dead end');
  assert.equal(verdictLine(rep({ verdict: 'UNBEATABLE' })), 'UNBEATABLE — the goal cannot be reached at all');
});

test('fatalGroups: one per ref, shortest path, ties by smallest src, with count', () => {
  const f = (src, ref, path) => ({ src, dst: 9, label: 'L' + ref, ref, consumed: [], path, reason: 'r' });
  const r = rep({ fatalMoves: [f(5, 'a', ['x', 'y']), f(7, 'a', ['x']), f(3, 'a', ['x']), f(1, 'b', ['p', 'q'])] });
  const groups = fatalGroups(r);
  assert.equal(groups.length, 2);
  assert.equal(groups[0].count, 3);
  assert.equal(groups[0].move.src, 3);
  assert.equal(groups[1].count, 1);
  assert.equal(groups[1].move.ref, 'b');
});

test('fatalText and warningLines', () => {
  const f = { label: 'open kitchen->cellar', path: ['take key in kitchen'], reason: 'key is spent' };
  assert.deepEqual(fatalText(f), [
    'Fatal move: open kitchen->cellar',
    '  how to get there: take key in kitchen',
    '  why: key is spent',
  ]);
  assert.equal(fatalText({ ...f, path: ['a', 'b'] })[1], '  how to get there: a, b');
  assert.equal(fatalText({ ...f, path: [] })[1], '  how to get there: from the start');
  assert.deepEqual(warningLines(rep({ deadRooms: ['r1', 'r2'], deadItems: ['k'] })), [
    "Warning: room 'r1' is never reachable",
    "Warning: room 'r2' is never reachable",
    "Warning: item 'k' is never picked up",
  ]);
});

test('mapGeometry for a three-room layout', () => {
  const layout = { kitchen: [0, 0], cellar: [1, 0], garden: [1, 1] };
  const exits = [
    { id: 'k->c', src: 'kitchen', dst: 'cellar', requires: 'true' },
    { id: 'k->g', src: 'kitchen', dst: 'garden', requires: 'key' },
    { id: 'c->k', src: 'cellar', dst: 'kitchen', requires: 'true' },
  ];
  const g = mapGeometry(layout, exits);
  assert.equal(g.rooms.length, 3);
  assert.equal(new Set(g.rooms.map((r) => `${r.x},${r.y}`)).size, 3);
  assert.equal(g.edges.length, 3);
  for (const e of g.edges) {
    assert.ok(e.d.length > 0 && e.head.length > 0);
    assert.ok(Number.isFinite(e.label.x) && Number.isFinite(e.label.y));
  }
  const kitchen = g.rooms.find((r) => r.name === 'kitchen');
  assert.deepEqual([kitchen.x, kitchen.y, kitchen.w, kitchen.h], [30, 30, 130, 54]);
  assert.equal(g.width, 60 + 130 + 230);
  assert.equal(g.height, 60 + 54 + 110);
});

test('mapGeometry: self-loop and parallel exits', () => {
  const g = mapGeometry({ a: [0, 0], b: [1, 0] }, [
    { id: 'a->a', src: 'a', dst: 'a' },
    { id: 'a->b#1', src: 'a', dst: 'b' },
    { id: 'a->b#2', src: 'a', dst: 'b' },
  ]);
  assert.match(g.edges[0].d, /C/);
  assert.notEqual(g.edges[1].d, g.edges[2].d);
  assert.notDeepEqual(g.edges[1].label, g.edges[2].label);
});

// Demo levels: build exits from the exported graph files; no edge may pass through an unrelated box.
const read = (set, n) => JSON.parse(readFileSync(new URL(`../data/${set}/${n}.json`, import.meta.url), 'utf8'));
function exitsOf(graph) {
  const byI = new Map(graph.nodes.map((n) => [n.i, n]));
  const out = [];
  for (const n of graph.nodes) {
    if (!n.l.includes('Exit')) continue;
    const src = graph.rels.find((r) => r.t === 'HAS_EXIT' && r.b === n.i);
    const dst = graph.rels.find((r) => r.t === 'LEADS_TO' && r.a === n.i);
    out.push({ id: n.p.id, src: byI.get(src.a).p.name, dst: byI.get(dst.b).p.name, requires: n.p.requires, door: n.p.door });
  }
  return out;
}
function sampleQuad(d) {
  const m = d.match(/^M([-\d.]+),([-\d.]+) Q([-\d.]+),([-\d.]+) ([-\d.]+),([-\d.]+)$/);
  if (!m) return null;
  const [x0, y0, cx, cy, x1, y1] = m.slice(1).map(Number);
  const pts = [];
  for (let i = 0; i <= 40; i++) {
    const t = i / 40, u = 1 - t;
    pts.push([u * u * x0 + 2 * u * t * cx + t * t * x1, u * u * y0 + 2 * u * t * cy + t * t * y1]);
  }
  return pts;
}
for (const name of ['one-key-two-doors', 'the-manor', 'the-well']) {
  test(`mapGeometry ${name}: no edge through an unrelated box`, () => {
    const graph = read('levels-broken', name);
    const exits = exitsOf(graph);
    assert.ok(exits.length > 0);
    const g = mapGeometry(graph.layout, exits);
    assert.equal(g.edges.length, exits.length);
    g.edges.forEach((e, i) => {
      if (exits[i].src === exits[i].dst) return;
      const pts = sampleQuad(e.d);
      assert.ok(pts, `edge ${e.id} is a single quadratic`);
      for (const r of g.rooms) {
        if (r.name === exits[i].src || r.name === exits[i].dst) continue;
        const hit = pts.some(([x, y]) => x > r.x && x < r.x + r.w && y > r.y && y < r.y + r.h);
        assert.ok(!hit, `edge ${e.id} crosses room ${r.name}`);
      }
    });
    const ds = g.edges.map((e) => e.d);
    assert.equal(new Set(ds).size, ds.length, 'no two edges coincide');
  });
}
