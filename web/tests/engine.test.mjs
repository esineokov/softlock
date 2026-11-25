import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { nodeEngine, raw } from './node-engine.mjs';

const graph = (set, name) =>
  JSON.parse(readFileSync(new URL(`../data/${set}/${name}.json`, import.meta.url), 'utf8'));
const BROKEN = graph('levels-broken', 'one-key-two-doors');
const FIXED = graph('levels', 'one-key-two-doors');

test('load re-creates the graph and drops the temporary _i property', async () => {
  const engine = await nodeEngine();
  engine.load(BROKEN);
  assert.equal(engine.rows('Q_STATE_COUNT')[0].n, 5);
  assert.equal(raw(engine, 'MATCH (n) WHERE n._i IS NOT NULL RETURN count(n) AS c')[0].c, 0);
});

test('check finds the softlock and explains the fatal move', async () => {
  const engine = await nodeEngine();
  engine.load(BROKEN);
  assert.equal(engine.rows('Q_TRAPS').length, 5, 'nothing is marked winnable before check()');
  const r = engine.check();
  assert.equal(r.level, 'one-key-two-doors');
  assert.equal(r.verdict, 'SOFTLOCK');
  assert.equal(r.traps.length, 2);
  assert.equal(r.fatalMoves.length, 1);
  assert.equal(r.fatalMoves[0].label, 'open kitchen->cellar');
  assert.equal(r.fatalMoves[0].reason, 'key is spent, but kitchen->garden still needs it');
  assert.deepEqual(r.fatalMoves[0].path, ['take key in kitchen']);
  assert.deepEqual(r.trapRooms, ['cellar']);
  assert.deepEqual(r.walkthrough, ['take key in kitchen', 'open kitchen->garden']);
});

test('moves from the start state', async () => {
  const engine = await nodeEngine();
  engine.load(BROKEN);
  const moves = engine.moves(engine.startId());
  assert.equal(moves.length, 1);
  assert.equal(moves[0].label, 'take key in kitchen');
  assert.equal(engine.state(engine.startId()).room, 'kitchen');
});

test('the fatal column of the moves is false until check() marks the states', async () => {
  const engine = await nodeEngine();
  engine.load(BROKEN);
  const afterTake = engine.moves(engine.startId())[0].dst;
  assert.ok(engine.moves(afterTake).every((m) => m.fatal === false));
  engine.check();
  const fatal = engine.moves(afterTake).filter((m) => m.fatal === true).map((m) => m.label);
  assert.deepEqual(fatal, ['open kitchen->cellar']);
});

test('a second load starts from a fresh database and a fresh log', async () => {
  const engine = await nodeEngine();
  engine.load(BROKEN);
  engine.check();
  engine.load(FIXED);
  const r = engine.check();
  assert.equal(r.verdict, 'OK');
  assert.equal(r.states, 10);
  assert.ok(engine.log.length > 0);
  assert.ok(engine.log.every((e) => typeof e.name === 'string' && typeof e.ms === 'number'
    && typeof e.rows === 'number'));
  assert.equal(engine.log.filter((e) => e.name === 'Q_LEVEL').length, 1);
  assert.equal(engine.log.filter((e) => e.name === 'MARK_WINNABLE_SEED').length, 1);
});

test('unknown query names and unknown formats are refused', async () => {
  const engine = await nodeEngine();
  engine.load(BROKEN);
  assert.throws(() => engine.rows('NOPE'), /NOPE/);
  assert.throws(() => engine.load({ format: 2 }), /format/);
});
