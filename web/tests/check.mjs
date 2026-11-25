// node web/tests/check.mjs <graph.json>
// Loads an exported level graph into the page's engine, runs check() and prints one line of
// JSON for the Python parity test. Timings go to stderr.
import { readFileSync } from 'node:fs';
import { nodeEngine } from './node-engine.mjs';

const file = process.argv[2];
if (!file) {
  process.stderr.write('usage: node web/tests/check.mjs <graph.json>\n');
  process.exit(2);
}

const graph = JSON.parse(readFileSync(file, 'utf8'));
const engine = await nodeEngine();
const t0 = performance.now();
engine.load(graph);
const t1 = performance.now();
const r = engine.check();
const t2 = performance.now();

process.stdout.write(JSON.stringify({
  verdict: r.verdict,
  states: r.states,
  traps: r.traps,
  fatal: r.fatalMoves.map(({ label, path, reason }) => ({ label, path, reason })),
  deadRooms: r.deadRooms,
  deadItems: r.deadItems,
  walkthrough: r.walkthrough,
}) + '\n');
process.stderr.write(`${graph.set}/${graph.level}: ${graph.states} states, load ${(t1 - t0).toFixed(1)} ms, `
  + `check ${(t2 - t1).toFixed(1)} ms (${engine.log.length} queries)\n`);
