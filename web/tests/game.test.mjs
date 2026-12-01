import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  newGame, applyMove, undo, restart, moveCount, statusLine, moveBadge,
  verdictText, fatalGroups, fatalText, fatalNote, warningLines, walkthroughText, itemsLeft,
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

test('verdictText: plain words first, then the counts', () => {
  const f = rep().fatalMoves[0];
  assert.deepEqual(verdictText(rep()), { headline: '1 move makes this level unwinnable', detail: 'SOFTLOCK (5 states, 2 trap states, 1 fatal move)' });
  assert.deepEqual(verdictText(rep({ traps: [1], fatalMoves: [f, { ...f, src: 3 }] })),
    { headline: '1 move makes this level unwinnable', detail: 'SOFTLOCK (5 states, 1 trap state, 1 fatal move in 2 situations)' }, 'one move, fatal in two situations');
  assert.equal(verdictText(rep({ fatalMoves: [f, { ...f, ref: 'b' }, { ...f, ref: 'b', src: 3 }, { ...f, src: 3 }] })).detail,
    'SOFTLOCK (5 states, 2 trap states, 2 fatal moves)', 'two moves, both fatal in the same two situations');
  assert.equal(verdictText(rep({ fatalMoves: [f, { ...f, ref: 'b' }] })).headline, '2 moves make this level unwinnable');
  assert.deepEqual(verdictText(rep({ verdict: 'OK', states: 1 })), { headline: 'No trap in this level', detail: 'OK (1 state, no softlocks)' });
  assert.deepEqual(verdictText(rep({ verdict: 'UNBEATABLE' })),
    { headline: 'This level cannot be won', detail: 'UNBEATABLE (5 states; the goal cannot be reached from the start)' });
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
  const f = { label: 'open kitchen->cellar', path: ['take key in kitchen'], reason: 'key is spent, but kitchen->garden still needs it' };
  assert.deepEqual(fatalText(f), {
    move: 'Open the door from kitchen to cellar',
    steps: ['Take the key in kitchen'],
    why: 'key is spent, but the way from kitchen to garden still needs it',
  });
  assert.deepEqual(fatalText({ ...f, path: [] }).steps, []);
  assert.deepEqual(fatalText({ ...f, path: ['take key in kitchen', 'open kitchen->cellar'] }).steps,
    ['Take the key in kitchen', 'Open the door from kitchen to cellar']);
  assert.deepEqual(fatalText({ label: 'x y', path: null, reason: null }), { move: 'x y', steps: null, why: null });
  assert.deepEqual(warningLines(rep({ deadRooms: ['wine_cellar', 'r2'], deadItems: ['r3/key#0', 'odd'] })), [
    'Warning: wine cellar is never reachable',
    'Warning: r2 is never reachable',
    'Warning: the key in r3 is never picked up',
    'Warning: item odd is never picked up',
  ]);
});

test('fatalNote: only for more than one situation', () => {
  assert.equal(fatalNote(1), '');
  assert.equal(fatalNote(6), 'Fatal in 6 different situations; the shortest way to one is shown.');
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
