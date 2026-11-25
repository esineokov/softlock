// The page: load a level graph into Relate (WebAssembly), draw the room map and let a person
// play it with the mouse. Every fact shown (rooms, exits, the current state, the moves) is a
// row of a named Cypher query run through the engine; this file only fetches files, calls
// queries, keeps the session and builds the DOM. Level data goes into the DOM as text only.
//
// The other modules are imported dynamically in start(): a failed static import (a missing
// or broken file) would stop this module before it runs, leaving no message on the page.
let QUERIES, applyMove, mapGeometry, moveBadge, newGame, restart, statusLine, undo;

async function loadModules() {
  const files = ['./vendor/relate-wasm/relate.js', './engine.js', './queries.js', './game.js'];
  let mods;
  try {
    mods = await Promise.all(files.map((f) => import(f)));
  } catch (e) {
    throw new Error(`cannot load the page's scripts (${files.join(', ')}): ${e.message}`);
  }
  const [relate, engine, queries, game] = mods;
  ({ QUERIES } = queries);
  ({ applyMove, mapGeometry, moveBadge, newGame, restart, statusLine, undo } = game);
  return { init: relate.default, RelateDb: relate.RelateDb, createEngine: engine.createEngine };
}

const WASM = './vendor/relate-wasm/relate_bg.wasm';
const INDEX = './data/index.json';
const SVG_NS = 'http://www.w3.org/2000/svg';
const NONE = '—';
const MIN_MAP_SCALE = 0.75;

const $ = (id) => document.getElementById(id);
const ui = {
  main: document.querySelector('main'),
  level: $('level'),
  version: $('version'),
  radios: [...document.querySelectorAll('#version input[name=version]')],
  map: $('map'),
  mapNote: $('map-note'),
  pockets: $('pockets'),
  flags: $('flags'),
  status: $('status'),
  moves: $('moves'),
  undo: $('undo'),
  restart: $('restart'),
  check: $('check'),
  walkthrough: $('walkthrough'),
  log: $('log'),
  logCount: $('log-count'),
  logLines: $('log-lines'),
  error: $('error'),
};

const app = {
  engine: null,
  index: null,
  entry: null, // the index.json entry of the loaded level
  version: null, // 'broken' | 'fixed'
  game: null,
  state: null,
  moves: [],
  checked: false, // Task 5 sets this after "Check level"
  busy: false,
  view: 0, // bumped on every redraw of the move buttons; older buttons are ignored
  logRef: null, // the engine.log array the log list was drawn from
  logShown: 0,
};

// ---- small DOM helpers (text only, never markup) ----

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function svg(tag, attrs = {}, text) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
  if (text !== undefined) node.textContent = text;
  return node;
}

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

// ---- formatting of plain data ----

function pocketsText(inv) {
  if (!inv || inv.length === 0) return NONE;
  const counts = new Map();
  for (const item of inv) counts.set(item, (counts.get(item) ?? 0) + 1);
  return [...counts].map(([item, n]) => (n > 1 ? `${item} ×${n}` : item)).join(', ');
}

function flagsText(flags) {
  if (!flags || flags.length === 0) return NONE;
  return flags.map((f) => (f.startsWith('open:') ? `door ${f.slice(5)} open` : f)).join(', ');
}

const gateText = (requires) => (requires == null || requires === '' || requires === 'true' ? '' : String(requires));

function shortItems(items) {
  const shown = [...items].sort().join(', ');
  return shown.length > 20 ? `${shown.slice(0, 19)}…` : shown;
}

// ---- rendering ----

// picture: {rooms: [{name, items}], exits: [{id, src, dst, requires}], goals: [name], inventory: [name]}
function renderMap(target, layout, picture) {
  const missing = picture.rooms.map((r) => r.name).filter((n) => !Object.hasOwn(layout, n));
  if (missing.length) throw new Error(`the level file has no map position for room ${missing.join(', ')}`);
  const geo = mapGeometry(layout, picture.exits);
  const goals = new Set(picture.goals);
  const items = new Map(picture.rooms.map((r) => [r.name, r.items ?? []]));
  const gate = new Map(picture.exits.map((e) => [e.id, gateText(e.requires)]));

  target.replaceChildren();
  target.setAttribute('width', geo.width);
  target.setAttribute('height', geo.height);
  target.setAttribute('viewBox', `0 0 ${geo.width} ${geo.height}`);
  // Shrinks to fit its box down to MIN_MAP_SCALE, never grows; below that the box scrolls.
  target.style.maxWidth = `${geo.width}px`;
  target.style.minWidth = `${Math.round(geo.width * MIN_MAP_SCALE)}px`;

  const edges = svg('g', { class: 'exits' });
  const labels = svg('g', { class: 'labels' });
  for (const e of geo.edges) {
    const path = svg('path', { class: 'exit', d: e.d });
    path.append(svg('title', {}, `exit ${e.id}`));
    edges.append(path, svg('polygon', { class: 'head', points: e.head }));
    const text = gate.get(e.id);
    if (text) labels.append(svg('text', { class: 'lbl', x: e.label.x.toFixed(1), y: e.label.y.toFixed(1) }, text));
  }
  const rooms = svg('g', { class: 'rooms' });
  for (const r of geo.rooms) {
    const isGoal = goals.has(r.name);
    const g = svg('g', { class: isGoal ? 'room goal' : 'room' });
    g.dataset.room = r.name;
    const list = items.get(r.name) ?? [];
    g.append(svg('title', {}, `room ${r.name}${isGoal ? ' (goal)' : ''}: ${list.length ? `items at the start: ${list.join(', ')}` : 'no items at the start'}`));
    g.append(svg('rect', { x: r.x, y: r.y, width: r.w, height: r.h, rx: 6 }));
    g.append(svg('text', { class: 'name', x: r.x + r.w / 2, y: r.y + 22 }, isGoal ? `${r.name} ★` : r.name));
    if (list.length) g.append(svg('text', { class: 'items', x: r.x + r.w / 2, y: r.y + 40 }, shortItems(list)));
    rooms.append(g);
  }
  target.append(edges, rooms, labels);

  const note = ['★ goal', 'thick border: where you are', 'arrow labels: what an exit needs', 'grey text: items at the start'];
  if (picture.inventory.length) note.push(`start inventory: ${picture.inventory.join(', ')}`);
  ui.mapNote.textContent = note.join(' · ');
}

function markCurrentRoom(target, room) {
  for (const g of target.querySelectorAll('g.room')) g.classList.toggle('current', g.dataset.room === room);
  target.setAttribute('aria-label', `Room map. You are in ${room}.`);
}

function renderMoves(container, moves, state, checked, onPick) {
  const view = ++app.view;
  container.replaceChildren();
  if (moves.length === 0) {
    container.append(el('p', 'Nothing: no move is possible here.', 'empty'));
    return;
  }
  for (const move of moves) {
    const b = el('button', undefined, 'move');
    b.type = 'button';
    b.disabled = app.busy;
    b.append(el('span', move.label, 'label'));
    const badge = moveBadge(state, move, checked);
    if (badge) b.append(el('span', badge, 'badge'));
    b.addEventListener('click', (ev) => {
      // a stale button (from before the last redraw) or the second click of a double click
      if (view !== app.view || ev.detail > 1) return;
      onPick(move);
    });
    container.append(b);
  }
}

function renderLog() {
  const log = app.engine?.log ?? [];
  if (log !== app.logRef) {
    ui.logLines.replaceChildren();
    app.logRef = log;
    app.logShown = 0;
  }
  for (; app.logShown < log.length; app.logShown++) {
    const entry = log[app.logShown];
    const line = el('details');
    line.append(el('summary', `${entry.name} · ${entry.ms.toFixed(1)} ms · ${plural(entry.rows, 'row')}`));
    line.append(el('pre', QUERIES[entry.name] ?? ''));
    const li = el('li');
    li.append(line);
    ui.logLines.append(li);
  }
  ui.logCount.textContent = String(log.length);
}

function renderPlay() {
  const { state, moves, game } = app;
  ui.pockets.textContent = pocketsText(state.inv);
  ui.flags.textContent = flagsText(state.flags);
  const status = statusLine(state, moves, game, app.checked);
  ui.status.textContent = status.text;
  ui.status.dataset.kind = status.kind;
  markCurrentRoom(ui.map, state.room);
  renderMoves(ui.moves, moves, state, app.checked, (move) => act(() => show(applyMove(app.game, move))));
  renderLog();
}

function clearPlay(message) {
  app.game = null;
  app.state = null;
  app.moves = [];
  ui.pockets.textContent = NONE;
  ui.flags.textContent = NONE;
  ui.status.textContent = message;
  ui.status.dataset.kind = 'error';
  ui.moves.replaceChildren();
  app.view++;
  renderLog();
}

// Puts every control in line with the session: busy disables everything, and the level and
// version controls always show what is actually loaded.
function syncControls() {
  const ready = !app.busy && app.state !== null;
  const canPick = !app.busy && app.index !== null;
  ui.level.disabled = !canPick;
  if (app.entry) ui.level.value = app.entry.name;
  for (const r of ui.radios) {
    r.disabled = !canPick || !app.entry?.[r.value];
    r.checked = r.value === app.version;
  }
  const moved = ready && app.game.history.length > 0;
  ui.undo.disabled = !moved;
  ui.restart.disabled = !moved;
  for (const b of ui.moves.querySelectorAll('button')) b.disabled = !ready;
  ui.check.disabled = true; // Task 5
  ui.walkthrough.disabled = true; // Task 5
  ui.main.setAttribute('aria-busy', String(app.busy));
}

function showError(message) {
  ui.error.textContent = message;
  ui.error.hidden = false;
}

function clearError() {
  ui.error.textContent = '';
  ui.error.hidden = true;
}

// ---- actions ----

// Runs one user action at a time; every control is disabled until it has finished.
async function act(work) {
  if (app.busy) return;
  app.busy = true;
  syncControls();
  try {
    await work();
    clearError();
  } catch (e) {
    showError(`Error: ${e.message}`);
  } finally {
    app.busy = false;
    syncControls();
  }
}

// Shows `game`: asks Relate for its state and moves, then commits it.
function show(game) {
  const state = app.engine.state(game.current);
  if (!state) throw new Error(`state ${game.current} is not in the graph`);
  const moves = app.engine.moves(game.current);
  app.game = game;
  app.state = state;
  app.moves = moves;
  renderPlay();
}

async function fetchJson(url) {
  let res;
  try {
    res = await fetch(url);
  } catch (e) {
    throw new Error(`cannot load ${url} (${e.message})`);
  }
  if (!res.ok) throw new Error(`cannot load ${url}: HTTP ${res.status}`);
  try {
    return await res.json();
  } catch {
    throw new Error(`${url} is not valid JSON`);
  }
}

async function loadLevel(entry, version) {
  const file = entry[version];
  if (!file) throw new Error(`level ${entry.name} has no ${version} version`);
  const graph = await fetchJson(`./${file}`);
  if (!graph.layout || typeof graph.layout !== 'object') throw new Error(`${file} has no room layout`);
  app.engine.load(graph); // replaces the previous graph and restarts the query log
  app.entry = entry;
  app.version = version;
  app.checked = false;
  try {
    const picture = {
      rooms: app.engine.rows('Q_PIC_ROOMS'),
      exits: app.engine.rows('Q_PIC_EXITS'),
      goals: app.engine.rows('Q_PIC_GOAL').map((r) => r.room),
      inventory: app.engine.rows('Q_PIC_INVENTORY')[0]?.inventory ?? [],
    };
    renderMap(ui.map, graph.layout, picture);
    show(newGame(app.engine.startId()));
  } catch (e) {
    clearPlay('Not loaded.');
    throw e;
  }
}

function defaultVersion(entry) {
  return entry.broken ? 'broken' : 'fixed';
}

async function start() {
  app.busy = true;
  syncControls();
  try {
    const { init, RelateDb, createEngine } = await loadModules();
    let engine;
    try {
      engine = await createEngine(init, RelateDb, WASM);
    } catch (e) {
      throw new Error(`cannot start Relate (WebAssembly): ${e.message}`);
    }
    const index = await fetchJson(INDEX);
    if (index?.format !== 1 || !Array.isArray(index.levels) || index.levels.length === 0) {
      throw new Error(`${INDEX} lists no levels in format 1`);
    }
    app.engine = engine;
    app.index = index;
    ui.level.replaceChildren(...index.levels.map((lv) => {
      const o = el('option', lv.name);
      o.value = lv.name;
      return o;
    }));
    const first = index.levels[0];
    await loadLevel(first, defaultVersion(first));
  } catch (e) {
    if (app.state === null) clearPlay('Not loaded.');
    showError(`Error: ${e.message}`);
    throw e;
  } finally {
    app.busy = false;
    syncControls();
  }
}

ui.level.addEventListener('change', () => {
  const entry = app.index?.levels.find((lv) => lv.name === ui.level.value);
  if (entry) act(() => loadLevel(entry, defaultVersion(entry)));
});
ui.version.addEventListener('change', (ev) => {
  if (ev.target.name === 'version' && app.entry) act(() => loadLevel(app.entry, ev.target.value));
});
ui.undo.addEventListener('click', () => act(() => show(undo(app.game))));
ui.restart.addEventListener('click', () => act(() => show(restart(app.game))));

if (location.protocol !== 'file:') {
  window.softlockReady = start();
  window.softlockReady.catch(() => {}); // the error is on the page; the smoke test reads the rejection
}
