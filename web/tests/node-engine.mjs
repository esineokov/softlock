// The page's engine under Node, for tests: the vendored wasm is read from disk instead of fetched.
import { readFileSync } from 'node:fs';
import init, { RelateDb } from '../vendor/relate-wasm/relate.js';
import { createEngine } from '../engine.js';

const WASM = new URL('../vendor/relate-wasm/relate_bg.wasm', import.meta.url);
let wasmBytes = null;
const databases = new WeakMap(); // engine -> {db, executed}: the database it opened last

export async function nodeEngine() {
  wasmBytes ??= readFileSync(WASM);
  const opened = { db: null, executed: 0 };
  class TrackedDb extends RelateDb {
    constructor(...args) {
      super(...args);
      opened.db = this;
    }

    execute(...args) {
      opened.executed++;
      return super.execute(...args);
    }
  }
  const engine = await createEngine(init, TrackedDb, wasmBytes);
  databases.set(engine, opened);
  return engine;
}

// How many statements the engine has sent to any of its databases so far (tests only).
export const executed = (engine) => databases.get(engine).executed;

// A query that is not one of the named QUERIES, run on the engine's current database
// (tests only: lets a test look at the loaded graph the way the engine does not).
export function raw(engine, query, params = {}) {
  const db = databases.get(engine)?.db;
  if (!db) throw new Error('engine has no database yet');
  const env = JSON.parse(db.execute(query, JSON.stringify(params)));
  if (env.error) throw new Error(env.error);
  return env.rows;
}
