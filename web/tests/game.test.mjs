import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  newGame, applyMove, undo, restart, moveCount, statusLine, moveBadge,
  verdictLine, fatalGroups, fatalText, fatalNote, warningLines, walkthroughText, itemsLeft, mapGeometry,
} from '../game.js';

const mv = (dst, label = 'go') => ({ dst, kind: 'exit', label, ref: label, fatal: false });
const st = (over = {}) => ({ id: 0, room: 'a', inv: [], flags: [], goal: false, winnable: true, ...over });

test('newGame, applyMove, undo, restart, moveCount', () => {
  const g0 = newGame(0);
  assert.deepEqual(g0, { current: 0, history: [] });
  const g1 = applyMove(g0, mv(3, 'open door'));
  assert.deepEqual(g1, { current: 3, history: [{ from: 0, label: 'open door', kind: 'exit', ref: 'open door' }] });
  assert.deepEqual(g0, { current: 0, history: [] }, 'argument not mutated');
  const g2 = applyMove(g1, mv(5, 'take key'));
  assert.equal(moveCount(g2), 2);
  assert.deepEqual(undo(g2), g1);
  assert.deepEqual(g1.history, [{ from: 0, label: 'open door', kind: 'exit', ref: 'open door' }]);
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

test('moveBadge reads the fatal column of Q_WEB_MOVES, only after Check level', () => {
  const bad = { ...mv(1), fatal: true };
  assert.equal(moveBadge(bad, true), 'leads into a trap');
  assert.equal(moveBadge(bad, false), null);
  assert.equal(moveBadge(mv(1), true), null);
  assert.equal(moveBadge({ ...mv(1), fatal: null }, true), null);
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

test('fatalNote: the CLI wording, only for more than one situation', () => {
  assert.equal(fatalNote(1), '');
  assert.equal(fatalNote(6), '  (fatal in 6 different situations; the shortest is shown)');
});

test('walkthroughText', () => {
  assert.deepEqual(walkthroughText(rep({ walkthrough: ['a', 'b'] })), { heading: 'One way to win (2 moves)', steps: ['a', 'b'] });
  assert.equal(walkthroughText(rep({ verdict: 'OK', walkthrough: ['a'] })).heading, 'One way to win (1 move)');
  assert.deepEqual(walkthroughText(rep({ walkthrough: [] })), { heading: 'You start at the goal.', steps: [] });
  assert.deepEqual(walkthroughText(rep({ verdict: 'UNBEATABLE', walkthrough: null })),
    { heading: 'There is no walkthrough: the goal cannot be reached.', steps: [] });
});

test('itemsLeft: taken items leave their room; undo and restart put them back', () => {
  const items = [
    { id: 'hall/key#0', name: 'key', room: 'hall' },
    { id: 'hall/key#1', name: 'key', room: 'hall' },
    { id: 'pantry/key#0', name: 'key', room: 'pantry' },
  ];
  const take = (ref, dst) => ({ dst, kind: 'take', label: 'take key in hall', ref, fatal: false });
  const g0 = newGame(0);
  const g1 = applyMove(g0, take('hall/key#0', 1));
  const g2 = applyMove(g1, mv(2, 'go hall->kitchen'));
  assert.deepEqual(itemsLeft(items, g0), items);
  assert.deepEqual(itemsLeft(items, g2).map((i) => i.id), ['hall/key#1', 'pantry/key#0']);
  assert.deepEqual(itemsLeft(items, undo(undo(g2))), items);
  assert.deepEqual(itemsLeft(items, restart(g2)), items);
  assert.equal(items.length, 3, 'argument not mutated');
});

test('mapGeometry: the two directions of a passage are one line with two heads', () => {
  const g = mapGeometry({ a: [0, 0], b: [1, 0], c: [1, 1] }, [
    { id: 'a->b', src: 'a', dst: 'b', requires: 'true', passage: 'a<->b' },
    { id: 'a->c', src: 'a', dst: 'c', requires: 'key', passage: null },
    { id: 'b->a', src: 'b', dst: 'a', requires: 'true', passage: 'a<->b' },
  ]);
  assert.equal(g.edges.length, 2);
  const [ab, ac] = g.edges;
  assert.deepEqual(ab.ids, ['a->b', 'b->a']);
  assert.equal(ab.id, 'a<->b');
  assert.ok(ab.both && ab.head.length > 0 && ab.tail.length > 0 && ab.head !== ab.tail);
  assert.deepEqual(ac.ids, ['a->c']);
  assert.equal(ac.both, false);
  assert.equal(ac.tail, null);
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
    out.push({ id: n.p.id, src: byI.get(src.a).p.name, dst: byI.get(dst.b).p.name, requires: n.p.requires, door: n.p.door,
      passage: n.p.passage ?? null });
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
    const g = mapGeometry(graph.layout, exits.map(({ passage, ...e }) => e)); // one line per exit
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

test('mapGeometry the-manor: five passages merged, no merged line through an unrelated box', () => {
  const graph = read('levels-broken', 'the-manor');
  const exits = exitsOf(graph).sort((a, b) => (a.id < b.id ? -1 : 1));
  assert.equal(exits.length, 18);
  const g = mapGeometry(graph.layout, exits);
  assert.equal(g.edges.length, 13);
  const merged = g.edges.filter((e) => e.both);
  assert.equal(merged.length, 5);
  assert.ok(merged.some((e) => e.id === 'hall<->kitchen' && e.ids.length === 2));
  for (const e of merged) {
    const pts = sampleQuad(e.d);
    assert.ok(pts, `edge ${e.id} is a single quadratic`);
    for (const r of g.rooms) {
      if (r.name === e.src || r.name === e.dst) continue;
      assert.ok(!pts.some(([x, y]) => x > r.x && x < r.x + r.w && y > r.y && y < r.y + r.h), `edge ${e.id} crosses room ${r.name}`);
    }
  }
  assert.equal(new Set(g.edges.map((e) => e.d)).size, g.edges.length, 'no two edges coincide');
  // the key label of library->gallery does not sit on the kitchen<->pantry line
  const lg = g.edges.find((e) => e.id === 'library->gallery');
  const kp = sampleQuad(g.edges.find((e) => e.id === 'kitchen<->pantry').d);
  assert.ok(!kp.some(([x, y]) => Math.abs(x - lg.label.x) < 20 && Math.abs(y - (lg.label.y - 4)) < 8), 'label clear of the passage');
});
