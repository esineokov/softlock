// The page: load a level graph into Relate (WebAssembly), show it as a dungeon and as the graph
// of all situations, and let a person play it. Every fact shown (rooms, exits, the current
// state, the moves, the graph) is a row of a named Cypher query run through the engine; this
// file only fetches files, calls queries, keeps the session and builds the panel. scene.js lays
// the dungeon out and dungeon.js draws and animates it; states.js and graph.js do the same for
// the state graph. Level data goes into the DOM as text only.
//
// The other modules are imported dynamically in start(): a failed static import (a missing
// or broken file) would stop this module before it runs, leaving no message on the page.
let ARROWS, QUERIES, WASM_BYTES, applyMove, buildScene, createDungeon, createEngine, createGraph, fatalGroups, fatalNote, fatalText, itemsLeft,
  QUESTIONS, inAskedOrder, queryParts, legendIcon, legendItems, levelTitle, moveBadge, moveText, newGame, pretty, previewRows, restart, sceneState, stateKind, statusLine,
  stepText, undo, verdictText, walkthroughText, warningLines;

async function modules(files) {
  try {
    return await Promise.all(files.map((f) => import(f)));
  } catch (e) {
    throw new Error(`cannot load the page's scripts (${files.join(', ')}): ${e.message}`);
  }
}

async function loadModules() {
  const [words, queries, engine, game, scene, dungeon, states, graph, preview, questions] = await modules(
    ['./words.js', './queries.js', './engine.js', './game.js', './scene.js', './dungeon.js', './states.js', './graph.js', './preview.js', './questions.js']);
  ({ levelTitle, moveText, pretty, stepText } = words);
  ({ QUERIES } = queries);
  ({ WASM_BYTES, createEngine } = engine);
  ({
    applyMove, fatalGroups, fatalNote, fatalText, itemsLeft, moveBadge, newGame, restart, statusLine,
    undo, verdictText, walkthroughText, warningLines,
  } = game);
  ({ buildScene, legendItems, sceneState } = scene);
  ({ createDungeon, legendIcon } = dungeon);
  ({ stateKind } = states);
  ({ ARROWS, createGraph } = graph);
  ({ previewRows } = preview);
  ({ QUESTIONS, inAskedOrder, queryParts } = questions);
}

const WASM = './vendor/relate-wasm/relate_bg.wasm';
const INDEX = './data/index.json';
const NONE = '—';
// "Play it" waits for each walk to end; the pause between two moves is short when the scene
// animates and longer when it does not (reduced motion), so the replay can be followed.
const REPLAY_BEAT_MS = 140, REPLAY_STILL_MS = 350;

const $ = (id) => document.getElementById(id);
const ui = {
  main: document.querySelector('main'),
  level: $('level'),
  random: $('random'),
  version: $('version'),
  about: $('about'),
  radios: [...document.querySelectorAll('#version input[name=version]')],
  map: $('map'),
  mapBox: document.querySelector('.map-box'),
  mapScroll: document.querySelector('.map-scroll'),
  legend: $('legend'),
  loading: $('loading'),
  loadingText: $('loading-text'),
  loadingBar: $('loading-bar'),
  banner: $('banner'),
  pockets: $('pockets'),
  flags: $('flags'),
  status: $('status'),
  where: $('where'),
  moves: $('moves'),
  undo: $('undo'),
  restart: $('restart'),
  check: $('check'),
  walkthrough: $('walkthrough'),
  verdict: $('verdict'),
  findings: $('findings'),
  walk: $('walk'),
  query: $('query'),
  queryCaption: $('query-caption'),
  queryText: $('query-text'),
  graph: $('graph'),
  graphWrap: document.querySelector('.graph-wrap'),
  graphCount: $('graph-count'),
  graphNote: $('graph-note'),
  graphLegend: $('graph-legend'),
  ask: $('ask'),
  askPick: $('ask-pick'),
  askText: $('ask-text'),
  askPaint: $('ask-paint'),
  askRun: $('ask-run'),
  askSay: $('ask-say'),
  askBox: document.querySelector('.ask-out'),
  askOut: $('ask-out'),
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
  scene: null, // buildScene() of the loaded level
  dungeon: null, // the drawn scene (dungeon.js)
  graph: null, // the drawn state graph (graph.js)
  rows: null, // engine.graph() of the loaded level: the rows the state graph shows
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

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ---- rendering ----

// The line under the scene: what the things on this map are.
function renderLegend() {
  if (!app.scene) {
    ui.legend.replaceChildren();
    return;
  }
  const marked = app.checked && (app.report.trapRooms.length > 0 || app.moves.some((m) => m.fatal === true));
  ui.legend.replaceChildren(...legendItems(app.scene, { checked: app.checked, marked }).map(({ icon, text }) => {
    const li = el('li');
    li.append(legendIcon(icon, app.scene), el('span', text));
    return li;
  }));
}

// A small picture of a mark of the state graph, for the legend under it.
const NS = 'http://www.w3.org/2000/svg';
function markIcon(...parts) {
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('class', 'ic');
  svg.setAttribute('viewBox', '-12 -12 24 24');
  svg.setAttribute('aria-hidden', 'true');
  for (const [tag, attrs] of parts) {
    const node = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    svg.append(node);
  }
  return svg;
}
const STAR = 'M0,-9 L2.4,-3.2 L8.6,-2.8 L3.8,1.2 L5.3,7.3 L0,4 L-5.3,7.3 L-3.8,1.2 L-8.6,-2.8 L-2.4,-3.2 Z';

function renderGraphInfo() {
  if (!app.rows) {
    ui.graphCount.textContent = '';
    ui.graphNote.textContent = '';
    ui.graphLegend.replaceChildren();
    return;
  }
  const { states, moves } = app.rows;
  const kinds = states.map((s) => stateKind(s, app.checked));
  const traps = kinds.filter((k) => k === 'trap').length;
  ui.graphCount.textContent = `${plural(states.length, 'situation')}, ${plural(moves.length, 'move')}${app.checked ? `, ${plural(traps, 'trap')}` : ''}`;
  const items = [];
  if (kinds.includes('open')) items.push([markIcon(['circle', { r: 6, fill: '#8890a6' }]), 'a situation']);
  items.push([markIcon(['path', { d: 'M-11,0 H11', stroke: '#8890a6', 'stroke-width': 2 }]), states.length <= ARROWS ? 'a move (no arrow: both ways)' : 'a move']);
  if (kinds.includes('safe')) items.push([markIcon(['circle', { r: 6, fill: '#3fae9a' }]), 'the goal can still be reached']);
  items.push([markIcon(['circle', { r: 9, fill: 'none', stroke: '#f1ead8', 'stroke-width': 1.6, 'stroke-dasharray': '3.4 2.2' }]), 'the start']);
  if (kinds.includes('goal')) items.push([markIcon(['path', { d: STAR, fill: '#ffd86b' }]), 'the goal']);
  if (traps) items.push([markIcon(['rect', { x: -5.5, y: -5.5, width: 11, height: 11, transform: 'rotate(45)', fill: '#ff5f52' }]), 'trap: the goal is out of reach']);
  if (app.checked && moves.some((m) => m.fatal === true)) {
    items.push([markIcon(['path', { d: 'M-11,0 H5', stroke: '#ff5f52', 'stroke-width': 4 }], ['polygon', { points: '11,0 3,-5 3,5', fill: '#ff5f52' }]), 'fatal move']);
  }
  items.push([markIcon(['circle', { r: 8, fill: 'rgba(143,176,255,0.22)', stroke: '#8fb0ff', 'stroke-width': 2.4 }]), 'you']);
  ui.graphLegend.replaceChildren(...items.map(([svg, text]) => {
    const li = el('li');
    li.append(svg, el('span', text));
    return li;
  }));
}

// Under the graph: the situation pointed at, else the player's own.
function renderGraphNote(text = null, id = null) {
  const here = app.state?.id ?? null;
  ui.graphNote.classList.toggle('looking', text !== null);
  if (text === null || id === here) {
    const mine = here === null ? '' : app.graph.describe(here);
    ui.graphNote.textContent = mine && `You are ${mine.charAt(0).toLowerCase()}${mine.slice(1)}.`;
  } else {
    ui.graphNote.textContent = `${text}. Click to go there.`;
  }
}

// The answer to a typed question: a table, and on the graph the paths and the states in it, and the
// states a column `state` or `states` names by their ids.
const ASK_ROWS = 50;
const LABEL = /^(?:go|open|take|do) \S/;
const isNode = (v) => v?.kind === 'node' && Array.isArray(v.labels);
const isState = (v) => isNode(v) && v.labels.includes('State');
const isMove = (v) => v?.kind === 'relationship';
// a path comes as its nodes and relationships in turn
const isPath = (v) => Array.isArray(v) && v.length > 1 && v.every((x, i) => (i % 2 ? isMove(x) : isNode(x)));

function cell(v) {
  if (v === null || v === undefined) return NONE;
  if (isPath(v)) return v.filter(isMove).map(cell).join(' \u2192 ');
  if (Array.isArray(v)) {
    if (v.length === 0) return NONE;
    return v.length > 1 && v.every(isState) ? plural(v.length, 'situation') : v.map(cell).join(v.every((x) => LABEL.test(x)) ? ' \u2192 ' : ', ');
  }
  if (isMove(v)) return cell(v.properties.label ?? v.type);
  if (isNode(v)) return pretty(String(v.properties.room ?? v.properties.name ?? v.properties.id ?? v.labels[0]));
  if (typeof v === 'object') return JSON.stringify(v);
  return LABEL.test(v) ? stepText(v) : String(v); // a move in the words of the page
}

// The colours behind the question field; a last empty line needs a character to take up its height.
function paintQuestion() {
  ui.askPaint.replaceChildren(...painted(ui.askText.value), '\n');
  ui.askPaint.scrollTop = ui.askText.scrollTop;
  ui.askPaint.scrollLeft = ui.askText.scrollLeft;
}

function setQuestion(query) {
  ui.askText.value = query;
  paintQuestion();
}

function clearAnswer() {
  ui.askSay.textContent = '';
  ui.askBox.hidden = true;
  ui.askOut.replaceChildren();
  app.graph?.answer([]);
}

function renderAnswer({ rows, ms }) {
  clearAnswer();
  ui.askSay.textContent = `${plural(rows.length, 'row')} in ${ms.toFixed(1)} ms${rows.length > ASK_ROWS ? `, the first ${ASK_ROWS} are shown` : ''}`;
  if (rows.length === 0) return;
  const columns = inAskedOrder(Object.keys(rows[0]), ui.askText.value);
  const line = (tag, values) => {
    const tr = el('tr');
    for (const v of values) tr.append(el(tag, v));
    return tr;
  };
  ui.askOut.append(line('th', columns), ...rows.slice(0, ASK_ROWS).map((r) => line('td', columns.map((c) => cell(r[c])))));
  ui.askBox.hidden = false;
  const ids = [], ways = [];
  const gather = (v) => {
    if (isPath(v)) ways.push(v.filter(isState).map((x) => x.properties.id));
    else if (isState(v)) ids.push(v.properties.id);
    else if (Array.isArray(v)) v.forEach(gather);
  };
  for (const row of rows) {
    Object.values(row).forEach(gather);
    for (const named of [row.state, row.states].flat()) if (Number.isInteger(named)) ids.push(named);
  }
  app.graph.answer(ids, ways);
}

// One question to the copy of the level in a worker (ask-worker.js): the answer, or an error. The
// worker is stopped when the question takes too long; the next question starts another one.
const newAsker = () => ({ worker: new Worker('./ask-worker.js', { type: 'module' }), graph: null });

// Opening the box starts the worker, so that the first answer does not wait for Relate.
function warmAsker() {
  if (app.asker || !app.source || !ui.ask.open) return;
  const asker = newAsker(), graph = app.source;
  app.asker = asker;
  asker.worker.onmessage = ({ data }) => { if (data.loaded) asker.graph = graph; };
  asker.worker.postMessage({ graph, query: null });
}

function askAside(query) {
  const seconds = Number(ui.ask.dataset.seconds);
  app.asker ??= newAsker();
  const { worker } = app.asker;
  return new Promise((resolve, reject) => {
    let timer = null;
    const drop = (why) => {
      clearTimeout(timer);
      worker.terminate();
      app.asker = null;
      reject(Object.assign(new Error(why), { ours: true }));
    };
    worker.onerror = (e) => drop(`The question could not be asked: ${e.message || 'the worker did not start'}`);
    worker.onmessage = ({ data }) => {
      if (data.loaded) return; // the warming up came to its end meanwhile
      clearTimeout(timer);
      if (data.broken) drop(data.broken);
      else if (data.ready) {
        timer = setTimeout(() => drop(`No answer in ${seconds} s, so the question was stopped. Listing paths without an end is slow: try MATCH ANY SHORTEST (a)-[:MOVE]->*(b).`), seconds * 1000);
      } else if (data.error) reject(Object.assign(new Error(data.error), { ours: data.ours }));
      else resolve(data);
    };
    timer = setTimeout(() => drop('Relate did not start for this question.'), 60000);
    worker.postMessage({ graph: app.asker.graph === app.source ? null : app.source, query });
    app.asker.graph = app.source;
  });
}

// Runs the question in the box. The marks come first: most questions are about traps.
async function ask() {
  const fresh = !app.checked;
  runCheck();
  if (fresh) {
    renderReport();
    await show(app.game);
  }
  const query = ui.askText.value;
  clearAnswer();
  ui.askSay.textContent = 'Asking…';
  try {
    const answer = await askAside(query);
    app.engine.log.push({ name: 'your question', text: query, ms: answer.ms, rows: answer.rows.length });
    renderLog();
    renderAnswer(answer);
  } catch (e) {
    clearAnswer();
    ui.askSay.textContent = e.ours ? e.message : `Relate says: ${e.message}`;
  }
}

// What the level is about, in the words of its file.
function renderAbout() {
  const entry = app.entry;
  ui.about.replaceChildren();
  if (!entry) return;
  ui.about.append(entry.generated ? 'Made by the benchmark generator. It may hold a trap or not.' : entry.about?.[app.version] ?? '');
  if (!entry.generated && typeof entry.source === 'string' && entry.source.startsWith('https://')) {
    const a = el('a', 'Source');
    a.href = entry.source;
    ui.about.append(' ', a);
  }
}

function renderMoves(container, moves, checked, onPick) {
  const view = ++app.view;
  let kept = null; // the move whose button has the visible keyboard focus
  // where a move would lead, on the map and in the graph
  const hint = (move) => {
    app.dungeon.hint(move);
    app.graph.hint(move ? move.dst : null);
  };
  container.replaceChildren();
  if (moves.length === 0) {
    container.append(el('p', app.state.goal ? 'Nothing more: you are out.' : 'Nothing: no move is possible here.', 'empty'));
    return;
  }
  for (const move of moves) {
    const b = el('button', undefined, 'move');
    b.type = 'button';
    b.disabled = app.busy;
    b.dataset.label = move.label;
    b.append(el('span', moveText(move.label), 'label'));
    const badge = moveBadge(move, checked);
    if (badge) b.append(el('span', `⚠ ${badge}`, 'badge'));
    b.addEventListener('click', (ev) => {
      // a stale button (from before the last redraw) or the second click of a double click
      if (view !== app.view || ev.detail > 1) return;
      onPick(move);
    });
    b.addEventListener('pointerenter', () => hint(move));
    b.addEventListener('pointerleave', () => hint(kept));
    b.addEventListener('focus', () => { if (b.matches(':focus-visible')) hint(kept = move); });
    b.addEventListener('blur', () => hint(kept = null));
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
    line.append(el('pre', entry.text ?? QUERIES[entry.name] ?? ''));
    const li = el('li');
    li.append(line);
    ui.logLines.append(li);
  }
  ui.logCount.textContent = String(log.length);
}

const play = (move) => act(() => show(applyMove(app.game, move), { move }), { toMoves: true });

// The panel: status, move buttons, query log.
function renderPlay() {
  const { state, moves, game } = app;
  const status = statusLine(state, moves, game, app.checked);
  ui.status.textContent = status.text;
  ui.status.dataset.kind = status.kind;
  ui.map.setAttribute('aria-label', `Dungeon map. You are in ${pretty(state.room)}.`);
  app.dungeon.hint(null);
  app.graph.hint(null);
  renderMoves(ui.moves, moves, app.checked, play);
  renderLegend();
  renderLog();
}

// The verdict, the fatal moves (each with "Play it") and the warnings of app.report, and the
// walkthrough once asked for. Empty when the loaded level has not been checked.
function renderReport() {
  const report = app.report;
  ui.verdict.replaceChildren();
  ui.findings.replaceChildren();
  ui.walk.replaceChildren();
  ui.query.hidden = true;
  if (!report) {
    delete ui.verdict.dataset.kind;
    return;
  }
  const { headline, detail } = verdictText(report);
  ui.verdict.append(el('p', headline, 'headline'), el('p', detail, 'detail'));
  ui.verdict.dataset.kind = report.verdict === 'OK' ? 'ok' : 'bad';
  for (const { move, count } of fatalGroups(report)) {
    const box = el('div', undefined, 'fatal');
    const { move: name, steps, why } = fatalText(move);
    box.append(el('p', name, 'fatal-head'));
    const facts = el('dl');
    const fact = (term, value) => {
      const dd = el('dd');
      dd.append(value);
      facts.append(el('dt', term), dd);
    };
    if (steps === null) fact('How to get there', '(not computed)');
    else if (steps.length === 0) fact('How to get there', 'It can be made from the start');
    else if (steps.length === 1) fact('How to get there', steps[0]);
    else {
      const list = el('ol');
      for (const step of steps) list.append(el('li', step));
      fact('How to get there', list);
    }
    fact('Why it is fatal', why ?? '(not computed)');
    box.append(facts);
    if (count > 1) box.append(el('p', fatalNote(count), 'fatal-note'));
    const play = el('button', 'Play it', 'play');
    play.type = 'button';
    play.setAttribute('aria-label', `Play it: replay the way into the trap, ${name}`);
    play.addEventListener('click', async () => {
      await act(() => replay(move), { toMoves: true });
      showStage(); // the focus may have scrolled the scene away
    });
    box.append(play);
    if (app.entry?.name === 'one-key-two-doors' && app.version === 'broken' && app.entry.fixed
        && move.label === 'open kitchen->cellar') {
      const fix = el('button', 'Apply fix and replay', 'fix-replay');
      fix.type = 'button';
      fix.addEventListener('click', async () => {
        await act(async () => {
          // The paired demo file adds one key to the kitchen. Recheck that graph before replaying.
          await loadLevel(app.entry, 'fixed');
          runCheck();
          renderReport();
          await replay(move, ['go cellar->kitchen', 'take key in kitchen', 'open kitchen->garden']);
        }, { toMoves: true });
        showStage();
      });
      box.append(el('p', 'Fix: Add one more key in the kitchen.', 'fatal-note'), fix);
    }
    ui.findings.append(box);
  }
  for (const line of warningLines(report)) ui.findings.append(el('p', line, 'warning'));
  if (app.walkShown) {
    const { heading, steps } = walkthroughText(report);
    ui.walk.append(el('h3', heading));
    if (steps.length) {
      const list = el('ol');
      for (const step of steps) list.append(el('li', stepText(step)));
      ui.walk.append(list);
    }
  }
  renderQuery();
}

const painted = (text) => queryParts(text).map(([part, kind]) => (kind ? el('span', part, `q-${kind}`) : part));

// The definition of a fatal move as the query that ran: its two conditions wear the colours of the
// graph. A level too large for it shows the query over the marks.
function renderQuery() {
  const run = app.engine.log.findLast((entry) => entry.name === 'Q_FATAL_PATHS') ?? app.engine.log.findLast((entry) => entry.name === 'Q_FATAL_MOVES');
  if (!run) return; // an unbeatable level has no winnable state to leave
  ui.queryCaption.textContent = `A path to the goal before the move, none after it. Asked in this tab: ${plural(run.rows, 'row')} in ${run.ms.toFixed(1)} ms`;
  const text = QUERIES[run.name].replace(/ANY SHORTEST /g, 'ANY SHORTEST\n    '); // broken into lines for this narrow column
  ui.queryText.replaceChildren(...painted(text));
  ui.query.hidden = false;
}

function clearPlay(message) {
  app.game = null;
  app.state = null;
  app.moves = [];
  app.scene = null;
  app.rows = null;
  app.dungeon?.load(null);
  app.graph?.load(null);
  ui.legend.replaceChildren();
  renderGraphInfo();
  ui.pockets.textContent = NONE;
  ui.flags.textContent = NONE;
  ui.status.textContent = message;
  ui.status.dataset.kind = 'error';
  ui.moves.replaceChildren();
  app.view++;
  renderLog();
}

// A generated level shows as one extra option of the level selector; it goes away as soon as a
// named level is loaded.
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
  o.textContent = levelTitle(app.entry);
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
    if (app.entry) r.checked = r.value === app.version;
  }
  const moved = ready && app.game.history.length > 0;
  ui.undo.disabled = !moved;
  ui.restart.disabled = !moved;
  for (const b of ui.moves.querySelectorAll('button')) b.disabled = !ready;
  ui.check.disabled = !ready || app.checked;
  ui.check.textContent = app.checked ? 'Checked' : 'Check level';
  ui.walkthrough.disabled = !ready || app.walkShown;
  for (const x of [ui.askPick, ui.askText, ui.askRun]) x.disabled = !ready;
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

const CONTROLS = 'button, select, input, textarea, summary';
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

// Shows `game`: asks Relate for its state and moves, commits it, and puts it on the scene.
// With `move` (the move that led here) the scene plays it; the promise ends when it is at rest.
async function show(game, { move = null } = {}) {
  const state = app.engine.state(game.current);
  if (!state) throw new Error(`state ${game.current} is not in the graph`);
  const moves = app.engine.moves(game.current);
  app.game = game;
  app.state = state;
  app.moves = moves;
  const view = sceneState(app.scene, {
    state, moves, itemsLeft: itemsLeft(app.items, game), checked: app.checked, trapRooms: app.report?.trapRooms ?? [],
  });
  const { text } = statusLine(state, moves, game, app.checked);
  const settle = () => {
    renderPlay();
    app.graph.update(game);
    renderGraphNote();
    ui.where.textContent = ui.graphNote.textContent; // for a screen reader: the status only counts moves
  };
  // The scene plays a move first; the words and the graph follow when the hero has arrived.
  if (!move) settle();
  await app.dungeon.update(view, { animate: true, move, status: text });
  if (move && app.game === game) settle();
}

// Runs Engine.check() once per loaded level; the states read after it carry `winnable`.
function runCheck() {
  if (app.report) return;
  app.report = app.engine.check();
  app.checked = true;
  app.rows = app.engine.graph();
  app.graph.mark(app.rows);
  renderGraphInfo();
}

// Brings the dungeon back into sight before something plays on it.
function showStage() {
  const box = ui.mapBox.getBoundingClientRect();
  const ends = box.bottom + 46; // with the words of a lost game, which are not there yet
  if (box.top >= 0 && box.top < window.innerHeight * 0.4 && ends <= window.innerHeight) return;
  const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  ui.mapBox.scrollIntoView({ block: 'start', behavior: still ? 'auto' : 'smooth' });
}

// "Play it": restarts and replays the way to a fatal move and the move itself, one move at a
// time, matching each label against the moves Relate offers from the state reached so far.
async function replay(f, followUp = []) {
  const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  showStage();
  await show(restart(app.game));
  for (const label of [...(f.path ?? []), f.label, ...followUp]) {
    await sleep(still ? REPLAY_STILL_MS : REPLAY_BEAT_MS);
    const move = app.moves.find((m) => m.label === label);
    if (!move) throw new Error(`cannot replay ${f.label}: there is no move '${label}' from here`);
    await show(applyMove(app.game, move), { move });
  }
}

// The game that leads to a state along a shortest path: the moves are matched by their labels,
// and where several moves share one (two keys in a room), by where they end.
function wayTo(id) {
  const steps = app.engine.pathTo(id);
  const follow = (game, i) => {
    if (i === steps.length) return game.current === id ? game : null;
    for (const move of app.engine.moves(game.current)) {
      const end = move.label === steps[i] ? follow(applyMove(game, move), i + 1) : null;
      if (end) return end;
    }
    return null;
  };
  const game = follow(restart(app.game), 0);
  if (!game) throw new Error(`cannot find the way to state ${id}`);
  return game;
}

// A click on a state of the graph takes the game there at once.
const goTo = (id) => {
  if (app.state && id !== app.state.id) act(() => show(wayTo(id)));
};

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
  app.source = graph;
  app.entry = entry;
  app.version = version;
  app.checked = false;
  app.report = null;
  app.walkShown = false;
  app.items = [];
  renderReport();
  renderAbout();
  clearAnswer();
  try {
    app.items = app.engine.rows('Q_WEB_ITEMS');
    const startId = app.engine.startId();
    const inventory = app.engine.rows('Q_PIC_INVENTORY')[0]?.inventory ?? [];
    app.scene = buildScene({
      layout: graph.layout,
      rooms: app.engine.rows('Q_PIC_ROOMS').map((r) => r.name),
      exits: app.engine.rows('Q_WEB_EXITS'),
      items: app.items,
      actions: app.engine.rows('Q_WEB_ACTIONS'),
      goalRoom: app.engine.rows('Q_PIC_GOAL')[0]?.room ?? null,
      startRoom: app.engine.state(startId)?.room ?? null,
      inventory,
    });
    app.dungeon.load(app.scene);
    app.rows = app.engine.graph();
    app.graph.load(app.rows);
    renderGraphInfo();
    await show(newGame(startId));
  } catch (e) {
    clearPlay('Not loaded.');
    throw e;
  }
}

function defaultVersion(entry) {
  return entry.broken ? 'broken' : 'fixed';
}

// ---- start ----

const MB = (n) => (n / 1e6).toFixed(1);

// relate_bg.wasm, counted as it arrives. Its size is in the response unless it is compressed.
async function fetchWasm(onProgress) {
  const res = await fetch(WASM);
  if (!res.ok) throw new Error(`cannot load ${WASM}: HTTP ${res.status}`);
  if (!res.body || typeof TransformStream !== 'function') return res;
  const said = res.headers.get('content-encoding') ? 0 : Number(res.headers.get('content-length'));
  const total = said || WASM_BYTES;
  let got = 0;
  const counted = res.body.pipeThrough(new TransformStream({
    transform(chunk, out) {
      got += chunk.byteLength;
      onProgress(Math.min(got, total), total);
      out.enqueue(chunk);
    },
  }));
  return new Response(counted, { headers: { 'content-type': 'application/wasm' } });
}

function showProgress(got, total) {
  const share = Math.round((100 * got) / total);
  ui.loadingText.textContent = share < 100
    ? `Loading Relate, the graph database this page runs on: ${MB(got)} of ${MB(total)} MB`
    : 'Starting Relate…';
  ui.loadingBar.style.width = `${share}%`;
  ui.loading.setAttribute('aria-valuenow', String(share));
}

async function startEngine() {
  const wasm = fetchWasm(showProgress);
  wasm.catch(() => {}); // reported below, once the scripts are there
  const [relate] = await modules(['./vendor/relate-wasm/relate.js']);
  try {
    return await createEngine(relate.default, relate.RelateDb, await wasm);
  } catch (e) {
    throw new Error(`cannot start Relate (WebAssembly): ${e.message}`);
  }
}

// The first level's map while Relate loads: nothing on it can be used yet.
async function preview(entry, version) {
  const graph = await fetchJson(`./${entry[version]}`);
  const rows = previewRows(graph);
  const scene = buildScene({ ...rows, layout: graph.layout, startRoom: rows.start.room });
  // what stands around the map is there too, so nothing moves when Relate is ready
  Object.assign(app, { entry, version, scene });
  renderAbout();
  renderLegend();
  app.dungeon.load(scene);
  await app.dungeon.update(sceneState(scene, { state: rows.start, moves: [], itemsLeft: rows.items, checked: false, trapRooms: [] }));
}

async function start() {
  app.busy = true;
  syncControls();
  ui.loading.hidden = false;
  try {
    await loadModules();
    const starting = startEngine();
    starting.catch(() => {}); // reported below: the index is read first
    const index = await fetchJson(INDEX);
    if (index?.format !== 1 || !Array.isArray(index.levels) || index.levels.length === 0) {
      throw new Error(`${INDEX} lists no levels in format 1`);
    }
    if (index.generated !== undefined && !Array.isArray(index.generated)) {
      throw new Error(`${INDEX} has a malformed list of generated levels`);
    }
    index.generated ??= [];
    app.dungeon = createDungeon(ui.map, { onMove: play, pockets: ui.pockets, flags: ui.flags, banner: ui.banner, scroll: ui.mapScroll });
    app.graph = createGraph(ui.graph, { onPick: goTo, onHover: renderGraphNote, box: ui.graphWrap });
    ui.level.replaceChildren(...index.levels.map((lv) => {
      const o = el('option', levelTitle(lv));
      o.value = lv.name;
      return o;
    }));
    ui.askPick.replaceChildren(...QUESTIONS.map((q, i) => {
      const o = el('option', q.text);
      o.value = String(i);
      return o;
    }), Object.assign(el('option', 'a question of your own'), { value: '', hidden: true, disabled: true }));
    setQuestion(QUESTIONS[0].query);
    const first = index.levels[0];
    // only a picture: if it fails, the level itself is loaded below all the same
    await preview(first, defaultVersion(first)).catch(() => app.dungeon.load(null));
    app.engine = await starting;
    app.index = index;
    ui.loading.hidden = true;
    await loadLevel(first, defaultVersion(first));
  } catch (e) {
    if (app.state === null) {
      app.entry = null;
      clearPlay('Not loaded.');
      renderAbout();
    }
    showError(`Error: ${e.message}`);
    throw e;
  } finally {
    ui.loading.hidden = true;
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
ui.check.addEventListener('click', () => act(async () => {
  runCheck();
  renderReport();
  await show(app.game); // re-read the state and moves: they now say what is a trap
}));
ui.walkthrough.addEventListener('click', () => act(async () => {
  const fresh = !app.checked;
  runCheck();
  app.walkShown = true;
  renderReport();
  if (fresh) await show(app.game);
}));
ui.askPick.addEventListener('change', () => {
  clearAnswer();
  setQuestion(QUESTIONS[Number(ui.askPick.value)].query);
});
ui.askText.addEventListener('input', () => {
  const i = QUESTIONS.findIndex((q) => q.query === ui.askText.value);
  ui.askPick.value = i < 0 ? '' : String(i);
  paintQuestion();
});
ui.askText.addEventListener('scroll', paintQuestion);
ui.askRun.addEventListener('click', () => act(ask));
ui.ask.addEventListener('toggle', warmAsker);
ui.askText.addEventListener('keydown', (ev) => {
  if (ev.key !== 'Enter' || !(ev.ctrlKey || ev.metaKey)) return;
  ev.preventDefault();
  act(ask);
});

// On a phone the map sticks to the top and covers what is scrolled under it: the stylesheet has to
// know how tall it is now, so that nothing focused ends up behind it.
new ResizeObserver(() => document.documentElement.style.setProperty('--map-box-h', `${ui.mapBox.offsetHeight}px`)).observe(ui.mapBox);

if (location.protocol !== 'file:') {
  window.softlockReady = start();
  window.softlockReady.catch(() => {}); // the error is on the page; the smoke test reads the rejection
}
