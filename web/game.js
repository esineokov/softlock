// Session logic and text formatting for the page. Pure functions over plain data: no DOM,
// no Relate. Every conclusion (winnable, traps, fatal moves) arrives already computed by
// Cypher; this file only keeps the current state id and history, and words the results: a plain
// sentence first, then the same counts softlock.report prints in Python.
import { pretty, reasonText, stepText } from './words.js';

const plural = (n, word) => (n === 1 ? `${n} ${word}` : `${n} ${word}s`);

export const newGame = (startId) => ({ current: startId, history: [] });

export const applyMove = (game, move) => ({
  current: move.dst,
  history: [...game.history, { from: game.current, label: move.label, kind: move.kind, ref: move.ref }],
});

export function undo(game) {
  if (game.history.length === 0) return game;
  const last = game.history[game.history.length - 1];
  return { current: last.from, history: game.history.slice(0, -1) };
}

export const restart = (game) => newGame(game.history.length ? game.history[0].from : game.current);

export const moveCount = (game) => game.history.length;

// The items still lying in their rooms: those the player's own `take` moves have not picked
// up (a take move's ref is the Item id). Bookkeeping of the history, not a graph search.
export function itemsLeft(items, game) {
  const taken = new Set(game.history.filter((h) => h.kind === 'take').map((h) => h.ref));
  return items.filter((i) => !taken.has(i.id));
}

export function statusLine(state, moves, game, checked) {
  const n = moveCount(game);
  if (state.goal) return { kind: 'won', text: `You reached the goal in ${plural(n, 'move')}.` };
  if (checked && state.winnable !== true) {
    return { kind: 'stuck', text: 'You are stuck: the goal cannot be reached from here.' };
  }
  if (moves.length === 0) return { kind: 'dead-end', text: 'No moves left.' };
  return { kind: 'playing', text: `Moves: ${n}` };
}

// `fatal` is a column of Q_WEB_MOVES (the condition of Q_FATAL_MOVES); no state is marked
// before Check level, so the badge waits for it.
export function moveBadge(move, checked) {
  return checked && move.fatal === true ? 'leads into a trap' : null;
}

// The verdict twice: in plain words, and with the counts the command line prints.
export function verdictText(report) {
  const states = plural(report.states, 'state');
  if (report.verdict === 'OK') {
    return { headline: 'No trap in this level', detail: `OK (${states}, no softlocks)` };
  }
  if (report.verdict === 'UNBEATABLE') {
    return { headline: 'This level cannot be won', detail: `UNBEATABLE (${states}; the goal cannot be reached from the start)` };
  }
  const n = fatalGroups(report).length;
  const situations = new Set(report.fatalMoves.map((f) => f.src)).size;
  return {
    headline: `${plural(n, 'move')} ${n === 1 ? 'makes' : 'make'} this level unwinnable`,
    detail: `${report.verdict} (${states}, ${plural(report.traps.length, 'trap state')}, ${plural(n, 'fatal move')}${situations > n ? ` in ${situations} situations` : ''})`,
  };
}

// One entry per exit/item/action that is fatal: its shortest explained occurrence (any
// occurrence if none is explained; ties by smallest src) and the count of all occurrences.
export function fatalGroups(report) {
  const groups = new Map();
  for (const f of report.fatalMoves) {
    if (!groups.has(f.ref)) groups.set(f.ref, []);
    groups.get(f.ref).push(f);
  }
  const len = (f) => (f.path ? f.path.length : 0);
  const out = [];
  for (const occurrences of groups.values()) {
    const explained = occurrences.filter((f) => f.path != null);
    const pool = explained.length ? explained : occurrences;
    const move = pool.reduce((best, f) => (len(f) < len(best) || (len(f) === len(best) && f.src < best.src) ? f : best));
    out.push({ move, count: occurrences.length });
  }
  return out;
}

// A fatal move in words: the move, the steps to it (empty: from the start) and why it is fatal;
// `steps` and `why` are null when they were not computed.
export function fatalText(f) {
  return {
    move: stepText(f.label),
    steps: f.path == null ? null : f.path.map(stepText),
    why: f.reason == null ? null : reasonText(f.reason),
  };
}

export const fatalNote = (count) => (count > 1 ? `Fatal in ${count} different situations; the shortest way to one is shown.` : '');

export function walkthroughText(report) {
  if (report.verdict === 'UNBEATABLE' || report.walkthrough == null) {
    return { heading: 'There is no walkthrough: the goal cannot be reached.', steps: [] };
  }
  if (report.walkthrough.length === 0) return { heading: 'You start at the goal.', steps: [] };
  return { heading: `One way to win (${plural(report.walkthrough.length, 'move')})`, steps: [...report.walkthrough] };
}

// An item id is `room/name#n`.
function itemText(id) {
  const m = /^([A-Za-z_][A-Za-z0-9_]*)[/]([A-Za-z_][A-Za-z0-9_]*)#[0-9]+$/.exec(id);
  return m ? `the ${pretty(m[2])} in ${pretty(m[1])}` : `item ${id}`;
}

export function warningLines(report) {
  return [
    ...report.deadRooms.map((x) => `Warning: ${pretty(x)} is never reachable`),
    ...report.deadItems.map((x) => `Warning: ${itemText(x)} is never picked up`),
  ];
}
