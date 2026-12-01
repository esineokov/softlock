// Relate (WebAssembly) behind the page: loads an exported level graph and runs the named
// queries from queries.js. Every conclusion comes from Cypher; this file only loads data,
// calls queries and turns their rows into sentences, in the same order as Python's
// softlock.checks.run_checks. No DOM access, so it also runs under Node.
import { QUERIES } from './queries.js';
import { skeleton } from './questions.js';

const FORMAT = 1;
const BATCH = 2000;

// The size of relate_bg.wasm, for the progress line: a compressed response does not say it.
export const WASM_BYTES = 7184533;

// Q_FATAL_PATHS asks for two paths per move, so it is left out on a level larger than this.
export const PATHS_MAX_STATES = 500;

// Labels and relationship types cannot be query parameters, so the loader puts them into the
// statement text. They come from the exported graph; anything but a plain name is refused.
const NAME = /^[A-Za-z_][A-Za-z0-9_]*$/;

const INDEXES = [
  'CREATE INDEX state_id IF NOT EXISTS FOR (s:State) ON (s.id)',
  'CREATE INDEX room_name IF NOT EXISTS FOR (r:Room) ON (r.name)',
];
const tmpIndex = (label) => `CREATE INDEX tmp_${label} IF NOT EXISTS FOR (n:${label}) ON (n._i)`;
const dropTmpIndex = (label) => `DROP INDEX tmp_${label}`;
const createNodes = (labels) => `UNWIND $r AS e CREATE (n:${labels} {_i: e.i}) SET n += e.p`;
const createRels = (type, la, lb) =>
  `UNWIND $r AS e MATCH (a:${la} {_i: e.a}), (b:${lb} {_i: e.b}) CREATE (a)-[x:${type}]->(b) SET x += e.p`;
const DROP_TMP_PROPERTY = 'MATCH (n) WHERE n._i IS NOT NULL REMOVE n._i';

function plainName(name) {
  if (typeof name !== 'string' || !NAME.test(name)) throw new Error(`bad label or type in graph: ${JSON.stringify(name)}`);
  return name;
}

function execute(db, query, params) {
  const env = JSON.parse(db.execute(query, JSON.stringify(params ?? {})));
  if (env.error) throw new Error(env.error);
  return env.rows;
}

function groupBy(items, key) {
  const groups = new Map();
  for (const item of items) {
    const k = key(item);
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(item);
  }
  return groups;
}

function inBatches(db, query, rows) {
  for (let o = 0; o < rows.length; o += BATCH) execute(db, query, { r: rows.slice(o, o + BATCH) });
}

// Checks every label, relationship type and relationship end before anything is sent to
// Relate. Returns the first label of each node id and the relationships grouped by
// "type:startLabel:endLabel".
function plan(graph) {
  if (!Array.isArray(graph.nodes) || !Array.isArray(graph.rels)) throw new Error('graph has no nodes or rels list');
  const firstLabel = new Map();
  for (const n of graph.nodes) {
    if (!Array.isArray(n.l) || n.l.length === 0) throw new Error(`node ${n.i} has no label`);
    n.l.forEach(plainName);
    firstLabel.set(n.i, n.l[0]);
  }
  const rels = groupBy(graph.rels, (r) => {
    const la = firstLabel.get(r.a);
    const lb = firstLabel.get(r.b);
    plainName(r.t);
    if (la === undefined || lb === undefined) throw new Error(`relationship ${r.t} ${r.a}->${r.b} points to a missing node`);
    return `${r.t}:${la}:${lb}`;
  });
  return { firstLabel, rels };
}

function loadGraph(db, graph, { firstLabel, rels: relGroups }) {
  for (const q of INDEXES) execute(db, q);
  const tmpLabels = [...new Set(firstLabel.values())];
  for (const label of tmpLabels) execute(db, tmpIndex(label));
  for (const [labels, nodes] of groupBy(graph.nodes, (n) => n.l.join(':'))) {
    inBatches(db, createNodes(labels), nodes.map((n) => ({ i: n.i, p: n.p })));
  }
  for (const [key, rels] of relGroups) {
    const [type, la, lb] = key.split(':');
    inBatches(db, createRels(type, la, lb), rels.map((r) => ({ a: r.a, b: r.b, p: r.p })));
  }
  execute(db, DROP_TMP_PROPERTY);
  for (const label of tmpLabels) execute(db, dropTmpIndex(label));
}

class Engine {
  #RelateDb;
  #db = null;
  #marked = false;

  constructor(RelateDb) {
    this.#RelateDb = RelateDb;
    this.log = [];
  }

  // Replaces whatever was loaded before with a fresh in-memory database holding `graph`.
  load(graph) {
    if (!graph || graph.format !== FORMAT) {
      throw new Error(`unsupported graph format ${JSON.stringify(graph?.format)}; expected ${FORMAT}`);
    }
    const checked = plan(graph); // throws before a database is opened
    const db = new this.#RelateDb();
    try {
      loadGraph(db, graph, checked);
    } catch (e) {
      db.free();
      throw e;
    }
    this.#db?.free();
    this.#db = db;
    this.#marked = false;
    this.log = [];
  }

  rows(name, params = {}) {
    if (!Object.hasOwn(QUERIES, name)) throw new Error(`unknown query ${name}`);
    if (this.#db === null) throw new Error('no level loaded');
    const t0 = performance.now();
    const rows = execute(this.#db, QUERIES[name], params);
    this.log.push({ name, ms: performance.now() - t0, rows: rows.length });
    return rows;
  }

  // Marks every state from which the goal is reachable; returns the number of step rounds.
  markWinnable() {
    this.rows('MARK_WINNABLE_SEED');
    const states = this.rows('Q_STATE_COUNT')[0].n;
    const limit = states + 1;
    for (let round = 1; round <= limit; round++) {
      if (this.rows('MARK_WINNABLE_STEP')[0].c === 0) {
        this.#marked = true;
        return round;
      }
    }
    throw new Error(`MARK_WINNABLE_STEP did not finish after ${limit} rounds (${states} states)`);
  }

  #steps(name, params = {}) {
    const rows = this.rows(name, params);
    if (rows.length === 0) throw new Error(`${name} returned no path where one must exist; store is inconsistent`);
    return rows[0].steps;
  }

  #reason(src, dst, dstRoom, kind) {
    const parts = this.rows('Q_REASON', { src, dst })
      .map((r) => `${r.lost} is spent, but ${r.needed_by} still needs it`);
    for (const r of this.rows('Q_REASON_CHANGED', { src, dst })) {
      parts.push(r.what === 'flag'
        ? `flag '${r.name}' is now set, but ${r.needed_by} needs it unset`
        : `item '${r.name}' is now carried, but ${r.needed_by} needs it absent`);
    }
    if (parts.length > 0) return parts.join('; ');
    if (kind === 'go' && this.rows('Q_WAY_BACK', { src, dst }).length === 0) return `no way back from ${dstRoom}`;
    return 'after this move the goal can no longer be reached';
  }

  check() {
    if (!this.#marked) this.markWinnable();
    const lvl = this.rows('Q_LEVEL')[0];
    const states = this.rows('Q_STATE_COUNT')[0].n;
    if (lvl.complete !== true) throw new Error(`${lvl.name}: the state graph is incomplete`);

    const start = this.rows('Q_START')[0];
    const traps = this.rows('Q_TRAPS').map((r) => r.id);
    const deadRooms = this.rows('Q_DEAD_ROOMS').map((r) => r.name);
    const deadItems = this.rows('Q_DEAD_ITEMS').map((r) => r.id);
    const trapRooms = this.rows('Q_WEB_TRAP_ROOMS').map((r) => r.name);
    const report = { level: lvl.name, states, traps, fatalMoves: [], deadRooms, deadItems, walkthrough: null, trapRooms };

    if (start.winnable !== true) return { ...report, verdict: 'UNBEATABLE' };

    // Q_FATAL_MOVES orders by (src, label). Unlike Python there is no MAX_EXPLAINED cap:
    // the page only holds small levels, so every fatal move gets a path and a reason.
    report.fatalMoves = this.rows('Q_FATAL_MOVES').map((r) => ({
      src: r.src,
      dst: r.dst,
      label: r.label,
      ref: r.ref,
      consumed: r.consumed ?? [],
      path: r.src !== start.id ? this.#steps('Q_PATH_TO_STATE', { id: r.src }) : [],
      reason: this.#reason(r.src, r.dst, r.dst_room, r.kind),
    }));
    // The same answer once more from the definition itself, one statement over paths that uses no
    // marks: a path to the goal exists before the move and none after it. Both have to agree.
    if (states <= PATHS_MAX_STATES) {
      const key = (rows) => JSON.stringify(rows.map((r) => [r.src, r.dst, r.label]));
      if (key(this.rows('Q_FATAL_PATHS')) !== key(report.fatalMoves)) {
        throw new Error(`${lvl.name}: Q_FATAL_PATHS and Q_FATAL_MOVES disagree`);
      }
    }
    report.walkthrough = start.goal === true ? [] : this.#steps('Q_SHORTEST');
    return { ...report, verdict: traps.length > 0 ? 'SOFTLOCK' : 'OK' };
  }

  state(id) {
    return this.rows('Q_WEB_STATE', { id })[0] ?? null;
  }

  moves(id) {
    return this.rows('Q_WEB_MOVES', { id });
  }

  startId() {
    return this.rows('Q_START')[0].id;
  }

  // Every state and every move of the level, for the state graph.
  graph() {
    return { states: this.rows('Q_WEB_GRAPH_STATES'), moves: this.rows('Q_WEB_GRAPH_MOVES') };
  }

  // A question typed on the page, run as it is on the loaded graph. A statement that would change the
  // graph is refused. The page asks a copy (ask-worker.js), so what slips through changes only that.
  ask(text) {
    if (this.#db === null) throw new Error('no level loaded');
    const refuse = (why) => Object.assign(new Error(why), { ours: true });
    const query = text.trim();
    if (skeleton(query).trim() === '') throw refuse('Type a question first.');
    const change = /\b(CREATE|INSERT|MERGE|SET|DELETE|REMOVE|DROP|LOAD|FOREACH|ALTER)\b/i.exec(skeleton(query));
    if (change) throw refuse(`This box only asks: ${change[1].toUpperCase()} is not allowed.`);
    const t0 = performance.now();
    const rows = execute(this.#db, query);
    return { rows, ms: performance.now() - t0 };
  }

  // The labels of a shortest way from the start to a state.
  pathTo(id) {
    return id === this.startId() ? [] : this.#steps('Q_PATH_TO_STATE', { id });
  }
}

// `init` and `RelateDb` come from the vendored relate.js; `wasm` is the response with
// relate_bg.wasm (browser) or its bytes (Node).
export async function createEngine(init, RelateDb, wasm) {
  await init({ module_or_path: wasm });
  return new Engine(RelateDb);
}
