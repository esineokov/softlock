// The page: load a level graph into Relate (WebAssembly), draw the room map and let a person
// play it with the mouse. Every fact shown (rooms, exits, the current state, the moves) is a
// row of a named Cypher query run through the engine; this file only fetches files, calls
// queries, keeps the session and builds the DOM. Level data goes into the DOM as text only.
//
// The other modules are imported dynamically in start(): a failed static import (a missing
// or broken file) would stop this module before it runs, leaving no message on the page.
let QUERIES, applyMove, fatalGroups, fatalNote, fatalText, itemsLeft, mapGeometry, moveBadge, newGame, restart,
  statusLine, undo, verdictLine, walkthroughText, warningLines;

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
  ({
    applyMove, fatalGroups, fatalNote, fatalText, itemsLeft, mapGeometry, moveBadge, newGame, restart, statusLine,
    undo, verdictLine, walkthroughText, warningLines,
  } = game);
  return { init: relate.default, RelateDb: relate.RelateDb, createEngine: engine.createEngine };
}

const WASM = './vendor/relate-wasm/relate_bg.wasm';
const INDEX = './data/index.json';
const SVG_NS = 'http://www.w3.org/2000/svg';
const NONE = '—';
const MIN_MAP_SCALE = 0.75;
const REPLAY_STEP_MS = 350; // pause between the moves of "Play it", so the replay can be followed

const $ = (id) => document.getElementById(id);
const ui = {
  main: document.querySelector('main'),
  level: $('level'),
  random: $('random'),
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
  verdict: $('verdict'),
  findings: $('findings'),
  walk: $('walk'),
  log: $('log'),
  logCount: $('log-count'),
  logLines: $('log-lines'),
  error: $('error'),
};

const app = {
  engine: null,
  index: null,
  entry: null, // the index.json entry of the loaded level ({name, generated: true, file, states} for a random one)
  version: null, // 'broken' | 'fixed'; null for a generated level, which has one version
  game: null,
  state: null,
  moves: [],
  checked: false, // set by "Check level": the states carry `winnable` from then on
  report: null, // Engine.check() of the loaded level
  walkShown: false,
  items: [], // Q_WEB_ITEMS rows: the items lying in rooms at the start
  rooms: new Map(), // room name -> {g, title, goal, box} of the drawn map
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
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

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

// picture: {rooms: [name], exits: [{id, src, dst, requires, passage}], goals: [name], inventory: [name]}
function renderMap(target, layout, picture) {
  const missing = picture.rooms.filter((n) => !Object.hasOwn(layout, n));
  if (missing.length) throw new Error(`the level file has no map position for room ${missing.join(', ')}`);
  const geo = mapGeometry(layout, picture.exits);
  const goals = new Set(picture.goals);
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
    path.append(svg('title', {}, e.both ? `passage ${e.id}, both ways` : `exit ${e.id}`));
    edges.append(path, svg('polygon', { class: 'head', points: e.head }));
    if (e.tail) edges.append(svg('polygon', { class: 'head', points: e.tail }));
    // the two directions of a passage normally need the same; say it once
    const text = [...new Set(e.ids.map((id) => gate.get(id)).filter(Boolean))].join(' / ');
    if (text) labels.append(svg('text', { class: 'lbl', x: e.label.x.toFixed(1), y: e.label.y.toFixed(1) }, text));
  }
  const rooms = svg('g', { class: 'rooms' });
  app.rooms = new Map();
  for (const r of geo.rooms) {
    const isGoal = goals.has(r.name);
    const g = svg('g', { class: isGoal ? 'room goal' : 'room' });
    g.dataset.room = r.name;
    const title = svg('title');
    g.append(title);
    g.append(svg('rect', { x: r.x, y: r.y, width: r.w, height: r.h, rx: 6 }));
    g.append(svg('text', { class: 'name', x: r.x + r.w / 2, y: r.y + 22 }, isGoal ? `${r.name} ★` : r.name));
    rooms.append(g);
    app.rooms.set(r.name, { g, title, goal: isGoal, box: r });
  }
  target.append(edges, rooms, labels);

  const note = ['★ goal', 'thick border: where you are', 'arrow labels: what an exit needs',
    'two arrowheads: a passage both ways', 'grey text: items still lying there', 'red room: a trap (after Check level)'];
  if (picture.inventory.length) note.push(`start inventory: ${picture.inventory.join(', ')}`);
  ui.mapNote.textContent = note.join(' · ');
}

// Puts the session on the drawn map: where the player is, which items still lie where (the
// player's own take moves removed the rest) and, after a check, which rooms are traps.
function renderRooms(target, state) {
  const left = new Map();
  for (const item of itemsLeft(app.items, app.game)) {
    if (!left.has(item.room)) left.set(item.room, []);
    left.get(item.room).push(item.name);
  }
  const traps = new Set(app.report?.trapRooms ?? []);
  for (const [name, room] of app.rooms) {
    const list = left.get(name) ?? [];
    const isTrap = traps.has(name);
    room.g.classList.toggle('current', name === state.room);
    room.g.classList.toggle('trap', isTrap);
    room.title.textContent = `room ${name}${room.goal ? ' (goal)' : ''}: ` +
      `${list.length ? `items here: ${list.join(', ')}` : 'no items here'}${isTrap ? ' (trap)' : ''}`;
    let text = room.g.querySelector('text.items');
    if (list.length === 0) {
      text?.remove();
    } else {
      if (!text) {
        text = svg('text', { class: 'items', x: room.box.x + room.box.w / 2, y: room.box.y + 40 });
        room.g.append(text);
      }
      text.textContent = shortItems(list);
    }
  }
  target.setAttribute('aria-label', `Room map. You are in ${state.room}.`);
}

function renderMoves(container, moves, checked, onPick) {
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
    const badge = moveBadge(move, checked);
    if (badge) b.append(el('span', `⚠ ${badge}`, 'badge'));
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
  renderRooms(ui.map, state);
  renderMoves(ui.moves, moves, app.checked, (move) => act(() => show(applyMove(app.game, move)), { toMoves: true }));
  renderLog();
}

// The verdict, the fatal moves (each with "Play it") and the warnings of app.report, and the
// walkthrough once asked for. Empty when the loaded level has not been checked.
function renderReport() {
  const report = app.report;
  ui.verdict.replaceChildren();
  ui.findings.replaceChildren();
  ui.walk.replaceChildren();
  if (!report) {
    delete ui.verdict.dataset.kind;
    return;
  }
  ui.verdict.textContent = verdictLine(report);
  ui.verdict.dataset.kind = report.verdict === 'OK' ? 'ok' : 'bad';
  for (const { move, count } of fatalGroups(report)) {
    const box = el('div', undefined, 'fatal');
    const [head, ...rest] = fatalText(move);
    box.append(el('p', head + fatalNote(count), 'fatal-head'));
    for (const line of rest) box.append(el('p', line.trim(), 'fatal-line'));
    const play = el('button', 'Play it', 'play');
    play.type = 'button';
    play.setAttribute('aria-label', `Play it: replay the way into the trap through ${move.label}`);
    play.addEventListener('click', () => act(() => replay(move), { toMoves: true }));
    box.append(play);
    ui.findings.append(box);
  }
  for (const line of warningLines(report)) ui.findings.append(el('p', line, 'warning'));
  if (app.walkShown) {
    const { heading, steps } = walkthroughText(report);
    ui.walk.append(el('h3', heading));
    if (steps.length) {
      const list = el('ol');
      for (const step of steps) list.append(el('li', step));
      ui.walk.append(list);
    }
  }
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

// A generated level shows as one extra option of the level selector, `random: gen-0007`; it
// goes away as soon as a named level is loaded.
const randomValue = (entry) => `random:${entry.name}`;

function syncRandomOption() {
  const old = ui.level.querySelector('option[data-random]');
  if (!app.entry?.generated) {
    old?.remove();
    return;
  }
  const o = old ?? el('option');
  o.dataset.random = '1';
  o.value = randomValue(app.entry);
  o.textContent = `random: ${app.entry.name}`;
  if (!old) ui.level.append(o);
}

// Puts every control in line with the session: busy disables everything, and the level and
// version controls always show what is actually loaded.
function syncControls() {
  const ready = !app.busy && app.state !== null;
  const canPick = !app.busy && app.index !== null;
  ui.level.disabled = !canPick;
  ui.random.disabled = !canPick || app.index.generated.length === 0;
  syncRandomOption();
  if (app.entry) ui.level.value = app.entry.generated ? randomValue(app.entry) : app.entry.name;
  for (const r of ui.radios) {
    r.disabled = !canPick || !app.entry?.[r.value];
    r.checked = r.value === app.version;
  }
  const moved = ready && app.game.history.length > 0;
  ui.undo.disabled = !moved;
  ui.restart.disabled = !moved;
  for (const b of ui.moves.querySelectorAll('button')) b.disabled = !ready;
  ui.check.disabled = !ready || app.checked;
  ui.check.textContent = app.checked ? 'Checked' : 'Check level';
  ui.walkthrough.disabled = !ready || app.walkShown;
  for (const b of ui.findings.querySelectorAll('button')) b.disabled = !ready;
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

const CONTROLS = 'button, select, input, summary';
const usable = (node) => node?.isConnected && !node.disabled && node.getClientRects().length > 0;

// Where keyboard focus goes after an action. `toMoves`: the first move button (the status
// line when there is no move). Otherwise the control the action started from if it is still
// usable, else the next usable control after it (or the last one before it).
function focusTarget(from, toMoves) {
  if (toMoves || !from.isConnected) return ui.moves.querySelector('button:enabled') ?? ui.status;
  if (usable(from)) return from;
  const all = [...document.querySelectorAll(CONTROLS)];
  const i = all.indexOf(from);
  return all.slice(i + 1).find(usable) ?? all.slice(0, i).reverse().find(usable) ?? ui.status;
}

// Every action disables its own control while it runs, which drops keyboard focus to <body>
// (and a move button is replaced by the redraw). Put focus back, but only when it was lost
// that way: never when nothing had focus before, and never away from where the person put it.
function restoreFocus(from, toMoves) {
  if (!from || from === document.body || from === document.documentElement) return;
  const now = document.activeElement;
  if (now && now !== document.body && now !== from) return;
  focusTarget(from, toMoves).focus();
}

// Runs one user action at a time; every control is disabled until it has finished.
// `toMoves`: after the action, keyboard focus goes to the first move (see restoreFocus).
async function act(work, { toMoves = false } = {}) {
  if (app.busy) return;
  const from = document.activeElement;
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
    restoreFocus(from, toMoves);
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

// Runs Engine.check() once per loaded level; the states read after it carry `winnable`.
function runCheck() {
  if (app.report) return;
  app.report = app.engine.check();
  app.checked = true;
}

// "Play it": restarts and replays the way to a fatal move and the move itself, one move at a
// time, matching each label against the moves Relate offers from the state reached so far.
async function replay(f) {
  show(restart(app.game));
  for (const label of [...(f.path ?? []), f.label]) {
    await sleep(REPLAY_STEP_MS);
    const move = app.moves.find((m) => m.label === label);
    if (!move) throw new Error(`cannot replay ${f.label}: there is no move '${label}' from here`);
    show(applyMove(app.game, move));
  }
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
  await loadGraph(file, entry, version);
}

// A generated level: one graph, no versions.
async function loadGenerated(entry) {
  await loadGraph(entry.file, { ...entry, generated: true }, null);
}

// Another generated level than the one shown, chosen at random.
function pickRandom() {
  const shown = app.entry?.generated ? app.entry.name : null;
  const others = app.index.generated.filter((g) => g.name !== shown);
  if (others.length === 0) throw new Error('there is no other generated level to show');
  return others[Math.floor(Math.random() * others.length)];
}

async function loadGraph(file, entry, version) {
  const graph = await fetchJson(`./${file}`);
  if (!graph.layout || typeof graph.layout !== 'object') throw new Error(`${file} has no room layout`);
  app.engine.load(graph); // replaces the previous graph and restarts the query log
  app.entry = entry;
  app.version = version;
  app.checked = false;
  app.report = null;
  app.walkShown = false;
  app.items = [];
  renderReport();
  try {
    app.items = app.engine.rows('Q_WEB_ITEMS');
    const picture = {
      rooms: app.engine.rows('Q_PIC_ROOMS').map((r) => r.name),
      exits: app.engine.rows('Q_WEB_EXITS'),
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
    if (index.generated !== undefined && !Array.isArray(index.generated)) {
      throw new Error(`${INDEX} has a malformed list of generated levels`);
    }
    index.generated ??= [];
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
ui.random.addEventListener('click', () => act(() => loadGenerated(pickRandom())));
ui.version.addEventListener('change', (ev) => {
  if (ev.target.name === 'version' && app.entry) act(() => loadLevel(app.entry, ev.target.value));
});
ui.undo.addEventListener('click', () => act(() => show(undo(app.game)), { toMoves: true }));
ui.restart.addEventListener('click', () => act(() => show(restart(app.game)), { toMoves: true }));
ui.check.addEventListener('click', () => act(() => {
  runCheck();
  renderReport();
  show(app.game); // re-read the state and moves: they now say what is a trap
}));
ui.walkthrough.addEventListener('click', () => act(() => {
  const fresh = !app.checked;
  runCheck();
  app.walkShown = true;
  renderReport();
  if (fresh) show(app.game);
}));

if (location.protocol !== 'file:') {
  window.softlockReady = start();
  window.softlockReady.catch(() => {}); // the error is on the page; the smoke test reads the rejection
}
