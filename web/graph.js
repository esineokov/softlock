// Draws the state graph (states.js) as inline SVG under the dungeon: one mark per situation the
// player can reach, columns by the number of moves from the start. Shape and colour say what a
// checked state is (circle: the goal can still be reached, diamond: trap, star: the goal), so it
// is never colour alone. The graph follows the game, and a click on a state takes the game there.
// Everything shown comes from query rows; level data reaches the DOM as text only.
import { layoutStates, neighbour, pairKey, placeStates, stateKind, stateLabel, stateText, trail } from './states.js';
import { moveText } from './words.js';

const NS = 'http://www.w3.org/2000/svg';
const HEIGHT = 190; // what the graph may take before its rows get too tight to tell apart
const WAVE_MS = 1300, STEP_MS = 130; // the green wave from the goal: in all, and per round at most
export const ARROWS = 60; // a graph of more states draws arrow heads on fatal moves only

function s(tag, attrs = {}, ...kids) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) node.setAttribute(k, String(v));
  node.append(...kids);
  return node;
}
const n1 = (x) => Math.round(x * 10) / 10;
const reduced = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;

function star(r) {
  let d = '';
  for (let i = 0; i < 10; i++) {
    const a = (Math.PI / 5) * i - Math.PI / 2, k = i % 2 ? r * 0.45 : r;
    d += `${i ? 'L' : 'M'}${n1(Math.cos(a) * k)},${n1(Math.sin(a) * k)}`;
  }
  return `${d}Z`;
}

// A line between two states: a soft S between columns, an arc within one column or back to an
// earlier one, a small loop from a state to itself. Returns its path and the arrow at its end.
function line(p, a, b) {
  const x1 = p.x(a), y1 = p.y(a), x2 = p.x(b), y2 = p.y(b);
  const r = p.r + 1.5;
  let c1, c2, from, to;
  if (a === b) {
    return { d: `M${n1(x1 - 3)},${n1(y1 - r)} C${n1(x1 - 12)},${n1(y1 - r - 16)} ${n1(x1 + 12)},${n1(y1 - r - 16)} ${n1(x1 + 3)},${n1(y1 - r)}`, head: null };
  }
  if (x2 > x1) {
    const bend = (x2 - x1) * 0.45;
    from = [x1 + r, y1];
    to = [x2 - r, y2];
    c1 = [x1 + r + bend, y1];
    c2 = [x2 - r - bend, y2];
  } else {
    // within a column or back: bow out to the right or under the row
    const bow = x1 === x2 ? Math.min(26, 8 + Math.abs(y2 - y1) * 0.22) : 0;
    const dip = x1 === x2 ? 0 : Math.min(26, 10 + (x1 - x2) * 0.1);
    from = x1 === x2 ? [x1 + r * 0.7, y1 + Math.sign(y2 - y1) * r * 0.7] : [x1 - r * 0.7, y1 + r * 0.7];
    to = x1 === x2 ? [x2 + r * 0.7, y2 - Math.sign(y2 - y1) * r * 0.7] : [x2 + r * 0.7, y2 + r * 0.7];
    c1 = [from[0] + (x1 === x2 ? bow : (x2 - x1) * 0.3), from[1] + dip];
    c2 = [to[0] + (x1 === x2 ? bow : (x1 - x2) * 0.3), to[1] + dip];
  }
  const angle = Math.atan2(to[1] - c2[1], to[0] - c2[0]) || 0;
  const size = Math.max(4, Math.min(8, p.r * 1.05));
  const wing = (turn) => `${n1(to[0] - Math.cos(angle + turn) * size)},${n1(to[1] - Math.sin(angle + turn) * size)}`;
  return {
    d: `M${n1(from[0])},${n1(from[1])} C${n1(c1[0])},${n1(c1[1])} ${n1(c2[0])},${n1(c2[1])} ${n1(to[0])},${n1(to[1])}`,
    head: `${n1(to[0])},${n1(to[1])} ${wing(0.45)} ${wing(-0.45)}`,
  };
}

export function createGraph(svg, { onPick, onHover, box } = {}) {
  let rows = null; // {states, moves}
  let layout = null;
  let place = null;
  let refs = null; // {marks: Map id -> g, links: [{link, g, path, head}], ...}
  let byId = new Map();
  let checked = false;
  let here = null;
  let focusId = null;
  let width = 0;
  let waving = 0; // the timer that ends the wave
  let seen = null; // waits for the graph to come into sight, to start the wave then
  let tapped = null; // the state a finger looked at last

  function load(next) {
    clearTimeout(waving);
    seen?.disconnect();
    tapped = null;
    svg.classList.remove('checked', 'wave');
    rows = next;
    checked = false;
    here = null;
    focusId = null;
    refs = null;
    svg.replaceChildren();
    if (!rows) {
      layout = null;
      svg.removeAttribute('viewBox');
      svg.setAttribute('aria-label', 'State graph');
      return;
    }
    byId = new Map(rows.states.map((r) => [r.id, r]));
    layout = layoutStates(rows.states, rows.moves);
    build();
    resize(true);
  }

  function build() {
    const links = s('g', { class: 'g-links' }), fatal = s('g', { class: 'g-fatal' }), marks = s('g', { class: 'g-marks' });
    refs = { marks: new Map(), links: [], byPair: new Map(), ring: null };
    const arrows = rows.states.length <= ARROWS;
    for (const link of layout.links) {
      const path = s('path', { class: 'g-line' });
      const head = s('polygon', { class: 'g-head' });
      const g = s('g', { class: `g-link${link.both ? ' both' : ' one'}${arrows && !link.both ? ' arrow' : ''}` }, path, head);
      links.append(g);
      const ref = { link, g, path, head };
      refs.links.push(ref);
      refs.byPair.set(pairKey(link.a, link.b), ref);
      if (link.both) refs.byPair.set(pairKey(link.b, link.a), ref);
    }
    for (const state of rows.states) {
      const g = s('g', { class: `g-state${state.start ? ' start' : ''}${state.goal ? ' goal' : ''}`, 'data-state': state.id, role: 'button', tabindex: '-1' },
        s('circle', { class: 'g-reach' }), s('circle', { class: 'g-ring' }), s('circle', { class: 'g-answer' }), s('circle', { class: 'g-dot' }), s('rect', { class: 'g-square' }), s('path', { class: 'g-star' }),
        s('text', { class: 'g-label', 'aria-hidden': 'true' }, stateLabel(state, rows.states)));
      g.addEventListener('click', (ev) => {
        // a finger on a tight graph only looks; a second tap on the same state goes there
        if (ev.pointerType === 'touch' && place.stepY > 0 && place.stepY < 18) {
          if (tapped !== state.id) {
            tapped = state.id;
            look(state.id);
            return;
          }
          tapped = null;
          onPick?.(state.id);
        } else if ((ev.detail ?? 0) <= 1) onPick?.(state.id);
      });
      g.addEventListener('pointerenter', () => look(state.id));
      g.addEventListener('pointerleave', () => look(null));
      g.addEventListener('focus', () => { focusId = state.id; look(state.id); });
      g.addEventListener('blur', () => look(null));
      g.addEventListener('keydown', (ev) => key(ev, state.id));
      marks.append(g);
      refs.marks.set(state.id, g);
    }
    refs.words = s('g', { class: 'g-words', 'aria-hidden': 'true' });
    refs.you = s('g', { class: 'g-you', 'aria-hidden': 'true' }, s('circle', { class: 'g-halo' }), s('circle', { class: 'g-here' }));
    refs.fatal = fatal;
    svg.append(links, fatal, refs.you, marks, refs.words);
    svg.setAttribute('aria-label', `State graph: ${rows.states.length} situations, ${rows.moves.length} moves. Arrow keys look around, Enter goes there.`);
    name();
  }

  // The accessible names, and what a state is once the level has been checked.
  function name() {
    for (const [id, g] of refs.marks) {
      const state = byId.get(id);
      const kind = stateKind(state, checked);
      for (const k of ['open', 'safe', 'trap']) g.classList.toggle(k, kind === k);
      g.setAttribute('aria-label', stateText(state, checked));
    }
  }

  // Puts everything in its place for the width there is.
  function resize(force = false) {
    if (!layout) return;
    const w = Math.max(240, Math.floor((box ?? svg).clientWidth) || 600);
    if (w === width && !force) return;
    width = w;
    place = placeStates(layout, w, HEIGHT);
    svg.setAttribute('viewBox', `0 0 ${w} ${n1(place.height)}`);
    svg.style.height = `${Math.ceil(place.height)}px`;
    for (const { link, path, head } of refs.links) {
      const { d, head: points } = line(place, link.a, link.b);
      path.setAttribute('d', d);
      if (points) head.setAttribute('points', points);
    }
    const r = place.r;
    svg.classList.toggle('words', place.words);
    svg.style.setProperty('--focus-r', `${n1(r + 8)}px`);
    for (const [id, g] of refs.marks) {
      g.setAttribute('transform', `translate(${n1(place.x(id))} ${n1(place.y(id))})`);
      const [reach, ring, told, dot, square, starred, label] = g.children;
      told.setAttribute('r', n1(r + 5));
      label.setAttribute('y', n1(r + 17));
      const half = place.words ? label.getComputedTextLength() / 2 + 3 : 0, x = place.x(id);
      label.setAttribute('x', n1(Math.max(half - x, Math.min(0, w - half - x)))); // a long name stays inside the picture
      reach.setAttribute('r', n1(Math.max(r + 1, Math.min(12, place.stepY / 2 || 12, place.stepX / 2 || 12))));
      ring.setAttribute('r', n1(r + 3.5));
      dot.setAttribute('r', n1(r));
      for (const [k, v] of [['x', -r * 0.9], ['y', -r * 0.9], ['width', r * 1.8], ['height', r * 1.8]]) square.setAttribute(k, n1(v));
      starred.setAttribute('d', star(Math.max(5, r * 1.55)));
    }
    refs.you.firstChild.setAttribute('r', n1(Math.max(10, r * 2.4)));
    refs.you.lastChild.setAttribute('r', n1(Math.max(5.5, r + 3)));
    moveYou();
    nameFatal();
  }

  // With room for words, a fatal move is named on its line.
  function nameFatal() {
    const named = [];
    for (const ref of refs.links) {
      if (!place.words || !ref.g.classList.contains('fatal')) continue;
      const { a, b, labels } = ref.link;
      const x = (place.x(a) + place.x(b)) / 2, y = Math.min(place.y(a), place.y(b)) - 9; // over the line, whichever way it bends
      named.push(s('text', { class: 'g-name', x: n1(x), y: n1(y) }, moveText(labels[0])));
    }
    refs.words.replaceChildren(...named);
  }

  function moveYou() {
    refs.you.classList.toggle('on', here !== null);
    if (here !== null) refs.you.setAttribute('transform', `translate(${n1(place.x(here))} ${n1(place.y(here))})`);
  }

  // Follows the game: where the player is, and the way they came.
  function update(game) {
    if (!layout) return;
    here = game.current;
    const walked = new Set(trail(game).map(([a, b]) => refs.byPair.get(pairKey(a, b))));
    for (const ref of refs.links) ref.g.classList.toggle('walked', walked.has(ref));
    const seen = new Set([here, ...game.history.map((h) => h.from)]);
    for (const [id, g] of refs.marks) {
      g.classList.toggle('seen', seen.has(id));
      if (id === here) g.setAttribute('aria-current', 'true');
      else g.removeAttribute('aria-current');
    }
    if (!refs.marks.has(focusId)) focusId = null;
    rove(focusId ?? here);
    moveYou();
  }

  // Shows the result of Check level: `next` are the same rows, now with `winnable` and `fatal`.
  // The colour spreads from the goal backwards, one round of moves after another, the way the
  // marking query works; what it never reaches is a trap.
  function mark(next, { animate = true } = {}) {
    rows = next;
    byId = new Map(rows.states.map((r) => [r.id, r]));
    checked = true;
    const move = animate && !reduced();
    const near = inSight(); // asked before anything changes: the question makes the browser apply the styles so far
    const rounds = Math.max(0, ...layout.rounds.values());
    const step = move && rounds ? Math.min(STEP_MS, WAVE_MS / rounds) : 0;
    const last = move ? rounds * step + 260 : 0;
    svg.style.setProperty('--after', `${Math.round(last)}ms`);
    for (const [id, g] of refs.marks) {
      const round = layout.rounds.get(id);
      g.style.setProperty('--wait', `${Math.round(round === undefined ? last : round * step)}ms`);
    }
    const trap = (id) => stateKind(byId.get(id), true) === 'trap';
    const fatal = new Set(rows.moves.filter((m) => m.fatal === true).map((m) => refs.byPair.get(pairKey(m.src, m.dst))));
    for (const ref of refs.links) {
      const bad = fatal.has(ref);
      ref.g.classList.toggle('fatal', bad);
      if (bad) {
        ref.path.setAttribute('pathLength', '1');
        refs.fatal.append(ref.g); // over the other lines
      }
      ref.g.classList.toggle('doomed', trap(ref.link.a) && trap(ref.link.b));
    }
    nameFatal();
    svg.classList.add('checked');
    svg.classList.remove('wave');
    clearTimeout(waving);
    seen?.disconnect();
    const wave = () => {
      svg.classList.add('wave');
      waving = setTimeout(() => svg.classList.remove('wave'), last + 900);
    };
    if (move && near) wave();
    else if (move) whenSeen(wave);
    name();
  }

  function inSight() {
    const b = svg.getBoundingClientRect();
    return Math.min(b.bottom, window.innerHeight) - Math.max(b.top, 0) >= b.height * 0.25;
  }

  // Runs `fn` when the graph is first scrolled to: on a small window it is below the fold.
  function whenSeen(fn) {
    if (typeof IntersectionObserver !== 'function') return;
    seen = new IntersectionObserver((list) => {
      if (!list.some((e) => e.isIntersecting)) return;
      seen.disconnect();
      fn();
    }, { threshold: 0.25 });
    seen.observe(svg);
  }

  // The states of an answer (Ask the graph), and the ways among them: lists of states in order.
  function answer(ids, ways = []) {
    if (!refs) return;
    const marked = new Set([...ids, ...ways.flat()]);
    for (const [id, g] of refs.marks) g.classList.toggle('answer', marked.has(id));
    const way = new Set(ways.flatMap((list) => list.slice(1).map((id, i) => refs.byPair.get(pairKey(list[i], id)))));
    for (const ref of refs.links) ref.g.classList.toggle('answer', way.has(ref));
  }

  // The state a move leads to, shown while its button is pointed at.
  function hint(id) {
    for (const [other, g] of refs?.marks ?? []) g.classList.toggle('hinted', other === id);
  }

  function look(id) {
    if (!refs || (id !== null && !byId.has(id))) return; // a focused state loses its focus while the graph is replaced
    for (const ref of refs.links) ref.g.classList.toggle('looked', id !== null && (ref.link.a === id || ref.link.b === id));
    onHover?.(id === null ? null : stateText(byId.get(id), checked), id);
  }

  function rove(id) {
    for (const [other, g] of refs.marks) g.setAttribute('tabindex', other === id ? '0' : '-1');
  }

  function key(ev, id) {
    if (ev.altKey || ev.ctrlKey || ev.metaKey) return; // a shortcut of the browser
    if (ev.key === 'Enter' || ev.key === ' ') {
      ev.preventDefault();
      if (!ev.repeat) onPick?.(id);
      return;
    }
    const to = ev.key === 'Home' ? layout.columns[0][0] : /^Arrow/.test(ev.key) ? neighbour(layout, id, ev.key) : null;
    if (to === null) return;
    ev.preventDefault();
    rove(to);
    refs.marks.get(to).focus();
  }

  if (box && typeof ResizeObserver === 'function') new ResizeObserver(() => resize()).observe(box);

  return {
    load, update, mark, hint, answer, resize,
    describe: (id) => (byId.has(id) ? stateText(byId.get(id), checked) : ''),
  };
}
