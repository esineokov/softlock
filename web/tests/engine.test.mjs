import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { QUERIES } from '../queries.js';
import { inAskedOrder, queryParts, QUESTIONS, skeleton } from '../questions.js';
import { executed, nodeEngine, raw } from './node-engine.mjs';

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

test('check asks for the fatal moves twice, by marks and by paths, and refuses two different answers', async () => {
  const engine = await nodeEngine();
  engine.load(BROKEN);
  const r = engine.check();
  const asked = engine.log.filter((e) => e.name === 'Q_FATAL_MOVES' || e.name === 'Q_FATAL_PATHS');
  assert.deepEqual(asked.map((e) => [e.name, e.rows]), [['Q_FATAL_MOVES', 1], ['Q_FATAL_PATHS', 1]]);
  assert.deepEqual(engine.rows('Q_FATAL_PATHS').map((x) => [x.src, x.dst, x.label]), r.fatalMoves.map((x) => [x.src, x.dst, x.label]));
  raw(engine, 'MATCH (s:State) WHERE s.winnable IS NULL SET s.winnable = true'); // marks that are wrong
  assert.throws(() => engine.check(), /Q_FATAL_PATHS and Q_FATAL_MOVES disagree/);
});

test('ask runs a question as it is and refuses to change the graph', async () => {
  const engine = await nodeEngine();
  assert.throws(() => engine.ask('RETURN 1'), /no level loaded/);
  engine.load(BROKEN);
  assert.deepEqual(engine.ask('MATCH (s:State) RETURN count(s) AS n').rows, [{ n: 5 }]);
  for (const none of ['   ', '// SET', '/* why? */']) assert.throws(() => engine.ask(none), /Type a question first/);
  for (const bad of ['MATCH (s:State) SET s.goal = true', 'CREATE (:X)', 'match (n) detach delete n', 'MERGE (a:X)', 'MATCH (n) REMOVE n.id', 'DROP INDEX state_id']) {
    assert.throws(() => engine.ask(bad), (e) => /This box only asks/.test(e.message) && e.ours === true, bad);
  }
  assert.deepEqual(engine.ask("MATCH (s:State) WHERE s.room = 'SET' RETURN count(s) AS n").rows, [{ n: 0 }], 'a word in quotes is only a word');
  assert.throws(() => engine.ask('MATCH (s:State'), (e) => e.ours === undefined, 'an error of Relate is passed on');
  // a word in a comment is only a word, and an apostrophe in a comment hides nothing
  assert.deepEqual(engine.ask('MATCH (s:State) // which states set the flag?\nRETURN count(s) AS n').rows, [{ n: 5 }]);
  for (const bad of ["MATCH (s:State) // don't\nSET s.goal = true // don't\nRETURN count(s) AS n", "MATCH (s:State) /* ' */ SET s.goal = true /* ' */",
    'INSERT (:State {id: 99})', "MATCH (s:State) WHERE s.room = 'it\\'s' SET s.goal = true"]) {
    assert.throws(() => engine.ask(bad), /This box only asks/, bad);
  }
  assert.deepEqual(engine.ask('MATCH (s:State {id: 0}) CALL (s) { MATCH (s)-[:MOVE]->(x) RETURN count(x) AS n } RETURN s.id AS id, n').rows, [{ id: 0, n: 1 }]);
  assert.equal(engine.rows('Q_STATE_COUNT')[0].n, 5);
});

test('the example questions run on every named level; the first three answer on the broken ones', async () => {
  for (const set of ['levels', 'levels-broken']) {
    for (const name of ['one-key-two-doors', 'other-m-sector-3', 'the-well', 'the-manor', 'zork-1-egg', 'zork-1-hades']) {
      const engine = await nodeEngine();
      engine.load(graph(set, name));
      engine.check();
      for (const [i, q] of QUESTIONS.entries()) {
        const { rows } = engine.ask(q.query);
        assert.ok(i === 3 || (rows.length > 0) === (set === 'levels-broken'), `${set}/${name}: ${q.text}`);
      }
    }
  }
  const engine = await nodeEngine();
  engine.load(graph('levels-broken', 'other-m-sector-3'));
  engine.check();
  const [far] = engine.ask(QUESTIONS[2].query).rows;
  assert.deepEqual([far.rooms, far.situations.length, far.situations.every((x) => x.kind === 'node' && x.labels.includes('State'))], [6, 15, true]);
  const zork = await nodeEngine();
  zork.load(graph('levels-broken', 'zork-1-egg'));
  const traps = zork.check().traps.length;
  const [walk] = zork.ask(QUESTIONS[2].query).rows;
  assert.deepEqual([walk.rooms, walk.situations.length, traps], [16, 32, 32], 'stuck, and every room of the level is open');
  const [way] = engine.ask(QUESTIONS[1].query).rows;
  assert.deepEqual(way.p.map((x) => x.kind), Array.from({ length: 13 }, (_, i) => (i % 2 ? 'relationship' : 'node')), 'a path: 7 states and 6 moves in turn');
});

test('the columns of an answer stand in the order of RETURN', () => {
  assert.deepEqual(inAskedOrder(['rooms', 'fatal_move', 'situations'], QUESTIONS[2].query), ['fatal_move', 'rooms', 'situations']);
  assert.deepEqual(inAskedOrder(['fatal_move', 'p'], 'MATCH p = (a)-->(b) RETURN p, a.x AS fatal_move'), ['p', 'fatal_move']);
  assert.deepEqual(inAskedOrder(['b', 'count(*)'], 'MATCH (b) RETURN count(*), b'), ['count(*)', 'b']);
  assert.deepEqual(inAskedOrder(['s', 's.id', 's.room'], 'MATCH (s:State) RETURN s.id, s.room, s'), ['s.id', 's.room', 's']);
  assert.deepEqual(inAskedOrder(['len', 'n', 'p', 'r'], 'MATCH p = (a)-->(b) RETURN nodes(p) AS n, relationships(p) AS r, length(p) AS len, p ORDER BY len'), ['n', 'r', 'len', 'p']);
  assert.deepEqual(inAskedOrder(['items', 'room'], 'MATCH (r:Room) RETURN r.name AS room, COLLECT { MATCH (i:Item)-[:LIES_IN]->(r) RETURN i.name } AS items'), ['room', 'items']);
  assert.deepEqual(inAskedOrder(['a', 'b'], "RETURN 'x, RETURN y' AS b, [1, 2] AS a // RETURN c"), ['b', 'a']);
  assert.deepEqual(inAskedOrder(['x', 'a'], 'MATCH (n)'), ['x', 'a']);
  assert.equal(skeleton("a 'b//c' // d"), "a '    '     ");
  assert.deepEqual(inAskedOrder(['exit', 'must_be_absent', 'needs'], QUESTIONS[3].query), ['exit', 'needs', 'must_be_absent']);
  assert.deepEqual(inAskedOrder(['a.id', 'b.id'], 'MATCH (a)-->(b) return b.id, a.id order by a.id'), ['b.id', 'a.id']);
});

test('the questions about traps are asked by paths, in the words of the definition', () => {
  const definition = QUERIES.Q_FATAL_PATHS.split('\nRETURN')[0];
  for (const i of [0, 1, 2]) assert.ok(QUESTIONS[i].query.startsWith(`${definition}\n`), QUESTIONS[i].text);
  for (const q of QUESTIONS) assert.ok(!q.query.includes('winnable'), q.text);
  assert.deepEqual(queryParts(QUESTIONS[0].query).map(([, kind]) => kind).filter(Boolean), ['safe', 'doom']);
  assert.equal(queryParts(QUESTIONS[0].query).map(([part]) => part).join(''), QUESTIONS[0].query);
  assert.deepEqual(queryParts('MATCH (s) RETURN s'), [['MATCH (s) RETURN s', null]]);
  assert.deepEqual(queryParts(QUESTIONS[1].query).filter(([, kind]) => kind).map(([part, kind]) => [part.split(' ')[0], kind]), [['EXISTS', 'safe'], ['NOT', 'doom'], ['MATCH', 'more']]);
  assert.equal(queryParts(QUESTIONS[1].query).map(([part]) => part).join(''), QUESTIONS[1].query);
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

const copy = (g) => JSON.parse(JSON.stringify(g));

test('the loader refuses a label or a relationship type that is not a plain name before any query runs', async () => {
  const engine = await nodeEngine();
  const label = copy(BROKEN);
  label.nodes[0].l = ['A) DETACH DELETE n //'];
  const type = copy(BROKEN);
  type.rels[0].t = 'MOVE]->(b) DETACH DELETE b //';
  const before = executed(engine);
  assert.throws(() => engine.load(label), /bad label or type in graph: "A\) DETACH DELETE n \/\/"/);
  assert.throws(() => engine.load(type), /bad label or type in graph: "MOVE\]->/);
  assert.equal(executed(engine), before, 'no statement was sent');
});

test('the loader refuses a relationship to a missing node', async () => {
  const engine = await nodeEngine();
  const g = copy(BROKEN);
  g.rels[0].b = 999999;
  assert.throws(() => engine.load(g), /points to a missing node/);
});

test('after a failed load the previously loaded level still answers', async () => {
  const engine = await nodeEngine();
  engine.load(BROKEN);
  const bad = copy(FIXED);
  bad.rels[bad.rels.length - 1].a = 999999;
  assert.throws(() => engine.load(bad), /missing node/);
  const label = copy(FIXED);
  label.nodes[3].l = ['State', 'x y'];
  assert.throws(() => engine.load(label), /bad label/);
  assert.equal(engine.rows('Q_STATE_COUNT')[0].n, 5);
  assert.equal(engine.check().verdict, 'SOFTLOCK');
});
