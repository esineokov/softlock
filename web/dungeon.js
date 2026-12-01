// Draws a scene (scene.js) as a top-down dungeon in inline SVG and animates the moves: the
// hero walks the corridors, doors swing, items hop into the pockets. Everything shown comes
// from the scene and the view sceneState() made of the query rows; this file decides nothing.
// All shapes are drawn here from scratch; level data reaches the DOM as text and attributes.
import { CORRIDOR, MARK, SIGN_FONT, SIGN_LINE, TAG_FONT, TOP_WALL, WALL, pointAt } from './scene.js';
import { exitText, flagText, moveText, pretty } from './words.js';

const NS = 'http://www.w3.org/2000/svg';
const NONE = '—';
// Name plates are 12 px on the canvas: at MIN_SCALE they are still 10 px on screen.
const MIN_SCALE = 0.84, SPILL = 4000;
const FLOOR = ['#77705c', '#6a6454', '#59574c', '#857b65'];
const GARDEN_FLOOR = ['#5b6350', '#4c584a', '#414d41', '#667258'];
const OUTLINE = '#15110a';

function s(tag, attrs = {}, ...kids) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) node.setAttribute(k, String(v));
  node.append(...kids);
  return node;
}
const h = (tag, className, text) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
};
const n1 = (x) => Math.round(x * 10) / 10;
const pathOf = (points) => points.map(([x, y], i) => `${i ? 'L' : 'M'}${n1(x)},${n1(y)}`).join(' ');
const at = (x, y, angle = 0) => `translate(${n1(x)} ${n1(y)})${angle ? ` rotate(${angle})` : ''}`;
const reduced = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const ease = (t) => (t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2);
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

// ---- the drawings (symbols, 24 x 24 around 0,0; `currentColor` is the item's tint) ----

const both = (make) => [make({ stroke: OUTLINE, 'stroke-width': 5 }), make({ stroke: 'currentColor', 'stroke-width': 2.6 })];
const SYMBOLS = {
  key: () => [s('g', { transform: 'rotate(-35)', fill: 'none', 'stroke-linecap': 'round' },
    ...both((a) => s('path', { d: 'M-1,0 L9,0 M5.5,0 L5.5,4 M9,0 L9,3.4', ...a })),
    ...both((a) => s('circle', { cx: -5, cy: 0, r: 4.2, ...a })))],
  rope: () => [s('g', { fill: 'none', 'stroke-linecap': 'round' },
    ...both((a) => s('path', { d: 'M8,3 Q11,7 7,10', ...a })),
    ...[[8.6, 6.4], [5.4, 3.9], [2.2, 1.5]].flatMap(([rx, ry]) => both((a) => s('ellipse', { cx: 0, cy: 0, rx, ry, ...a }))))],
  gem: () => [
    s('polygon', { points: '0,-9 8.5,-3 5,8.5 -5,8.5 -8.5,-3', fill: 'currentColor', stroke: OUTLINE, 'stroke-width': 1.4, 'stroke-linejoin': 'round' }),
    s('polygon', { points: '0,-9 8.5,-3 0,-0.5 -8.5,-3', fill: '#fff', opacity: 0.5 }),
    s('polygon', { points: '0,-0.5 5,8.5 -5,8.5', fill: '#000', opacity: 0.18 }),
    s('path', { d: 'M-8.5,-3 L0,-0.5 L8.5,-3 M0,-0.5 L0,8.5', fill: 'none', stroke: OUTLINE, 'stroke-width': 0.7, opacity: 0.6 })],
  lantern: () => [
    s('path', { d: 'M-4,-6 A4,4.5 0 0 1 4,-6', fill: 'none', stroke: OUTLINE, 'stroke-width': 1.8 }),
    s('rect', { x: -4.5, y: -4, width: 9, height: 11, rx: 1.5, fill: 'currentColor', stroke: OUTLINE, 'stroke-width': 1.4 }),
    s('rect', { x: -1.5, y: -2.5, width: 3, height: 8, rx: 1.2, fill: '#fff6c9' }),
    s('rect', { x: -5.5, y: -6.5, width: 11, height: 3, rx: 1, fill: '#3b3327', stroke: OUTLINE, 'stroke-width': 1 }),
    s('rect', { x: -5.5, y: 6.5, width: 11, height: 3, rx: 1, fill: '#3b3327', stroke: OUTLINE, 'stroke-width': 1 })],
  sword: () => [s('g', { transform: 'rotate(40)', 'stroke-linejoin': 'round' },
    s('path', { d: 'M-2,3 L-2,-9 L0,-12 L2,-9 L2,3 Z', fill: 'currentColor', stroke: OUTLINE, 'stroke-width': 1.3 }),
    s('rect', { x: -6, y: 2.5, width: 12, height: 2.8, rx: 1, fill: '#d9a441', stroke: OUTLINE, 'stroke-width': 1.1 }),
    s('rect', { x: -1.5, y: 5, width: 3, height: 5.5, rx: 1, fill: '#6b4a2c', stroke: OUTLINE, 'stroke-width': 1.1 }))],
  egg: () => [
    s('path', { d: 'M0,-10 C6,-9 8,0 7,4.5 C5.5,10 -5.5,10 -7,4.5 C-8,0 -6,-9 0,-10 Z', fill: 'currentColor', stroke: OUTLINE, 'stroke-width': 1.4 }),
    s('path', { d: 'M-6.8,0 Q0,3.2 6.8,0 M-5.2,-5 Q0,-2.4 5.2,-5', fill: 'none', stroke: '#b5852f', 'stroke-width': 1.3 }),
    ...[[0, 1.6, '#e2574c'], [-4, 0.7, '#5fb7d8'], [4, 0.7, '#6fdc8c'], [0, -3.7, '#b48be0']].map(([cx, cy, fill]) => s('circle', { cx, cy, r: 1.5, fill, stroke: OUTLINE, 'stroke-width': 0.6 }))],
  candles: () => [[-4, 0], [4, 2.5]].map(([x, y]) => s('g', { transform: `translate(${x} ${y})` },
    s('rect', { x: -2.2, y: -4, width: 4.4, height: 11, rx: 1, fill: 'currentColor', stroke: OUTLINE, 'stroke-width': 1.1 }),
    s('path', { d: 'M0,-4.4 C-2.4,-7 -0.6,-8.6 0,-11 C0.8,-8.6 2.4,-7 0,-4.4 Z', fill: '#ffb454', stroke: OUTLINE, 'stroke-width': 0.8 }))),
  bell: () => [
    s('path', { d: 'M-8,5.5 C-5.5,3 -6,-7 0,-8.5 C6,-7 5.5,3 8,5.5 Z', fill: 'currentColor', stroke: OUTLINE, 'stroke-width': 1.4, 'stroke-linejoin': 'round' }),
    s('circle', { cx: 0, cy: 7.4, r: 2, fill: '#7a5a1c', stroke: OUTLINE, 'stroke-width': 1 }), s('circle', { cx: 0, cy: -9.4, r: 1.5, fill: 'currentColor', stroke: OUTLINE, 'stroke-width': 1 })],
  match: () => [
    s('rect', { x: -7, y: -3, width: 14, height: 11, rx: 1, fill: 'currentColor', stroke: OUTLINE, 'stroke-width': 1.3 }), s('rect', { x: -7, y: 4, width: 14, height: 2.4, fill: '#4a2a20' }),
    ...[-4, 0, 4].map((x) => s('g', {}, s('rect', { x: x - 0.8, y: -8, width: 1.6, height: 5.4, fill: '#f0e2c0' }), s('circle', { cx: x, cy: -8.6, r: 1.6, fill: '#d8433a' })))],
  book: () => [
    s('rect', { x: -7, y: -9, width: 14, height: 18, rx: 1.6, fill: 'currentColor', stroke: OUTLINE, 'stroke-width': 1.4 }), s('rect', { x: -7, y: -9, width: 3.2, height: 18, rx: 1.4, fill: '#2d3350' }),
    s('path', { d: 'M1.6,-4.5 V3.5 M-1.6,-1.6 H4.8', fill: 'none', stroke: '#f3e6c8', 'stroke-width': 1.6, 'stroke-linecap': 'round' })],
  tool: () => [s('g', { transform: 'rotate(42)' },
    s('path', { d: 'M-2,10 L-2,-3 A5.4,5.4 0 0 1 -4.4,-10 L-2,-7 L2,-7 L4.4,-10 A5.4,5.4 0 0 1 2,-3 L2,10 Z', fill: 'currentColor', stroke: OUTLINE, 'stroke-width': 1.3, 'stroke-linejoin': 'round' }))],
  chest: () => [
    s('path', { d: 'M-9,-1 L-9,-4 Q0,-12 9,-4 L9,-1 Z', fill: 'currentColor', stroke: OUTLINE, 'stroke-width': 1.4, 'stroke-linejoin': 'round' }),
    s('rect', { x: -9, y: -1, width: 18, height: 9.5, rx: 1, fill: 'currentColor', stroke: OUTLINE, 'stroke-width': 1.4 }),
    s('rect', { x: -2, y: -3, width: 4, height: 5, rx: 0.8, fill: '#ffd86b', stroke: OUTLINE, 'stroke-width': 1 })],
  coal: () => [[-4, 3, 5], [4, 3.4, 4.6], [0, -3, 5]].map(([x, y, r]) => s('polygon', { points: [0, 1, 2, 3, 4, 5].map((k) => `${(x + r * Math.cos(k * 1.05 + r)).toFixed(1)},${(y + r * Math.sin(k * 1.05 + r)).toFixed(1)}`).join(' '),
    fill: 'currentColor', stroke: OUTLINE, 'stroke-width': 1.3, 'stroke-linejoin': 'round' })),
  pouch: () => [
    s('path', { d: 'M-6,-3 Q-10,8 0,9.5 Q10,8 6,-3 Q0,-1 -6,-3 Z', fill: 'currentColor', stroke: OUTLINE, 'stroke-width': 1.4, 'stroke-linejoin': 'round' }),
    s('path', { d: 'M-4.2,-3 L-6,-8.5 Q0,-6.5 6,-8.5 L4.2,-3 Z', fill: 'currentColor', stroke: OUTLINE, 'stroke-width': 1.4, 'stroke-linejoin': 'round' }),
    s('path', { d: 'M-5,-3.2 Q0,-1.4 5,-3.2', fill: 'none', stroke: '#f3e6c8', 'stroke-width': 1.5, 'stroke-linecap': 'round' }),
    s('path', { d: 'M-3,2 Q-4,6 -1,7', fill: 'none', stroke: '#fff', 'stroke-width': 1.2, opacity: 0.35, 'stroke-linecap': 'round' })],
  warn: () => [
    s('polygon', { points: '0,-10 10.5,8 -10.5,8', fill: '#ffd23f', stroke: OUTLINE, 'stroke-width': 2, 'stroke-linejoin': 'round' }),
    s('rect', { x: -1.4, y: -4.5, width: 2.8, height: 7, rx: 1, fill: OUTLINE }),
    s('circle', { cx: 0, cy: 5, r: 1.6, fill: OUTLINE })],
  rune: () => [
    s('polygon', { points: '0,-9 8,0 0,9 -8,0', fill: '#20242e', stroke: 'currentColor', 'stroke-width': 1.8, 'stroke-linejoin': 'round' }),
    s('path', { d: 'M0,-4.5 L0,4.5 M0,-1 L3,-3.5 M0,1.5 L-3,4', fill: 'none', stroke: 'currentColor', 'stroke-width': 1.6, 'stroke-linecap': 'round' })],
  dooropen: () => [
    s('rect', { x: -7, y: -9, width: 14, height: 18, rx: 1, fill: '#20242e', stroke: 'currentColor', 'stroke-width': 1.8 }),
    s('polygon', { points: '-7,-9 0,-6.5 0,9 -7,9', fill: 'currentColor' }),
    s('circle', { cx: -2, cy: 1.5, r: 1.1, fill: '#20242e' })],
  question: () => [
    s('circle', { cx: 0, cy: 0, r: 8, fill: '#20242e', stroke: 'currentColor', 'stroke-width': 1.8 }),
    s('path', { d: 'M-2.6,-2.6 Q-2.6,-5.4 0,-5.4 Q2.8,-5.4 2.8,-2.8 Q2.8,-1 0,0.4 L0,1.8', fill: 'none', stroke: 'currentColor', 'stroke-width': 1.7, 'stroke-linecap': 'round' }),
    s('circle', { cx: 0, cy: 4.6, r: 1.2, fill: 'currentColor' })],
};

function defs() {
  const grad = (id, stops, attrs = {}) => s('radialGradient', { id, ...attrs },
    ...stops.map(([offset, color, opacity]) => s('stop', { offset, 'stop-color': color, 'stop-opacity': opacity })));
  const rock = s('pattern', { id: 'dg-rock', width: 96, height: 96, patternUnits: 'userSpaceOnUse' },
    s('rect', { width: 96, height: 96, fill: '#1b1b16' }),
    s('path', { d: 'M0 24h96 M0 72h96 M24 0v96 M72 0v96', fill: 'none', stroke: '#84765a', 'stroke-opacity': 0.13, 'stroke-width': 0.6 }),
    ...[[24, 24], [72, 72]].map(([x, y]) => s('path', {
      d: 'M-3 0H3 M0-3V3', transform: at(x, y), fill: 'none', stroke: '#9e8960', 'stroke-opacity': 0.26, 'stroke-width': 0.7,
    })));
  return s('defs', {},
    rock,
    grad('dg-glow', [[0, '#ffdc94', 0.7], [0.48, '#ffb045', 0.28], [1, '#ffb045', 0]]),
    grad('dg-stone-light', [[0, '#ffe6ad', 0.16], [1, '#000', 0.14]], { cx: '44%', cy: '32%', r: '75%' }),
    s('linearGradient', { id: 'dg-cloak', x2: 1, y2: 1 },
      s('stop', { offset: 0, 'stop-color': '#87c1c6' }),
      s('stop', { offset: 0.52, 'stop-color': '#417985' }),
      s('stop', { offset: 1, 'stop-color': '#24424d' })),
    grad('dg-doom', [[0, '#ff4d3d', 0.55], [0.5, '#d22b1e', 0.25], [1, '#d22b1e', 0]]),
    grad('dg-sun', [[0, '#fff7c2', 0.95], [0.4, '#ffe27a', 0.5], [1, '#ffe27a', 0]]),
    grad('dg-mist', [[0, '#ff3b2f', 0.5], [0.7, '#c51d14', 0.34], [1, '#8d0f0a', 0.42]]),
    s('linearGradient', { id: 'dg-shade', x1: 0, y1: 0, x2: 0, y2: 1 },
      s('stop', { offset: 0, 'stop-color': '#000', 'stop-opacity': 0.42 }), s('stop', { offset: 1, 'stop-color': '#000', 'stop-opacity': 0 })),
    ...Object.entries(SYMBOLS).map(([name, make]) => s('symbol', { id: `dg-${name}`, viewBox: '-12 -12 24 24', overflow: 'visible' }, ...make())));
}

// An icon as its own small <svg>, for the pockets and flags bar (the symbols live in #map).
function icon(name, tint) {
  const svg = s('svg', { class: 'ic', viewBox: '-12 -12 24 24', 'aria-hidden': 'true', focusable: 'false' },
    s('use', { href: `#dg-${name}`, x: -12, y: -12, width: 24, height: 24 }));
  if (tint) svg.style.color = tint;
  return svg;
}

// The icons of the legend (scene.js, legendItems), drawn like the things on the map. They carry
// their own shapes and colours: the legend stands outside #map.
const line = (d, stroke, width, more = {}) => s('path', { d, fill: 'none', stroke, 'stroke-width': width, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', ...more });
const box = (x, y, width, height, fill, more = {}) => s('rect', { x, y, width, height, fill, ...more });
const tinted = (color, transform, ...kids) => {
  const g = s('g', { transform }, ...kids);
  g.style.color = color;
  return g;
};
const EDGE = { stroke: OUTLINE, 'stroke-width': 1, 'stroke-linejoin': 'round' };
const LEGEND = {
  goal: () => [
    ...[[11, '#b9b3a0'], [8, '#cfc9b4'], [5, '#e4dec6']].map(([w, fill], i) => box(-w, 7 - i * 4, w * 2, 4, fill, { rx: 1, stroke: '#5c5748', 'stroke-width': 0.8 })),
    s('path', { d: starPath(0, -5.2, 6.4), fill: '#ffd86b', stroke: OUTLINE, 'stroke-width': 1 })],
  walk: () => [
    box(-12, -9, 8, 18, '#5f6579', { rx: 1 }), box(-6, -8.5, 18, 17, '#2b2e3a'), box(-5, -6, 17, 12, '#7f7968'),
    line('M1.5,-6 V6 M7,-6 V6', '#47443b', 1.2), box(-11, -6, 8, 12, '#ffd98a'), box(-11.5, -8.5, 8.5, 2.5, '#24262f'), box(-11.5, 6, 8.5, 2.5, '#24262f')],
  item: (scene) => [tinted(scene?.items[0]?.tint ?? '#f2c14e', null, ...SYMBOLS[scene?.items[0]?.icon ?? 'key']())],
  lever: () => [
    s('g', { transform: 'translate(0 6)' }, box(-11, -1, 22, 8, '#4c5163', { rx: 2.5, ...EDGE }), box(-6.5, 0.8, 13, 2.6, '#121319', { rx: 1.3 }),
      s('g', { transform: 'rotate(-32 0 2)' }, line('M0,2 L0,-12', '#cfd4de', 2.8), s('circle', { cx: 0, cy: -13, r: 3.6, fill: '#e2574c', ...EDGE })))],
  pedestal: () => [
    s('g', { transform: 'translate(0 1.5)' }, s('polygon', { points: '-10,6 -12,0 -8,-7 8,-7 12,0 10,6', fill: '#4c5163', ...EDGE }),
      s('polygon', { points: '-8,-3 -6,-9 6,-9 8,-3 5,1 -5,1', fill: '#727990', ...EDGE }), s('circle', { cx: 0, cy: -4.5, r: 2.4, fill: '#7fd1e8' }))],
  foe: () => [s('g', { transform: 'translate(0 4) scale(0.72)' }, ...foe())],
  door: (scene) => {
    const doors = scene?.passages.flatMap((p) => p.doors) ?? [];
    const { icon: name, tint } = doors.find((d) => d.icon) ?? (doors.length ? { icon: 'rune', tint: '#c9d2e6' } : { icon: 'key', tint: '#f2c14e' });
    return [s('circle', { r: 10.5, fill: '#191c25', stroke: tint, 'stroke-width': 1.6 }), tinted(tint, 'scale(0.68)', ...SYMBOLS[name]())];
  },
  drop: () => [
    box(-12, -9, 24, 18, '#5d594e'), box(6, -9, 6, 18, '#0b0c10', { opacity: 0.55 }), box(4, -9, 2.6, 18, '#c3bca4'),
    line('M-10,-5 L-5,0 L-10,5 M-3.5,-5 L1.5,0 L-3.5,5', '#ffd98a', 2.3)],
  trap: () => SYMBOLS.warn(),
};
// With the scene, an item and a door sign look like the first of theirs.
export const legendIcon = (kind, scene = null) => s('svg', { class: 'ic', viewBox: '-12 -12 24 24', 'aria-hidden': 'true', focusable: 'false' },
  ...(Object.hasOwn(LEGEND, kind) ? LEGEND[kind](scene) : []));

// ---- pieces of the scene ----

function drawRoom(r) {
  const g = s('g', { class: `room${r.goal ? ' goal' : ''}${r.start ? ' start' : ''}`, 'data-room': r.name });
  const title = s('title');
  const { inner } = r;
  const floor = r.goal ? GARDEN_FLOOR : FLOOR;
  g.append(title,
    s('rect', { class: 'r-drop', x: r.x - 2, y: r.y + 3, width: r.w + 4, height: r.h + 4, rx: 4 }),
    s('rect', { class: 'r-wall', x: r.x, y: r.y, width: r.w, height: r.h, rx: 3 }),
    s('rect', { class: 'r-face', x: r.x, y: r.y, width: r.w, height: TOP_WALL, rx: 3 }),
    s('rect', { class: 'r-lit', x: r.x + 1, y: r.y, width: r.w - 2, height: 3.5, rx: 1.5 }));
  // bricks of the wall face: one joint line and staggered uprights
  let bricks = `M${r.x + 2},${r.y + 9.5} H${r.x + r.w - 2}`;
  for (let x = r.x + 14, i = 0; x < r.x + r.w - 6; x += 14, i++) bricks += ` M${x},${r.y + (i % 2 ? 4 : 9.5)} v${i % 2 ? 5.5 : 5}`;
  g.append(s('path', { class: 'r-bricks', d: bricks }));
  g.append(s('rect', { x: inner.x, y: inner.y, width: inner.w, height: inner.h, fill: floor[2] }));
  for (const t of r.tiles) {
    g.append(s('rect', { class: 'r-tile', x: n1(t.x + 0.6), y: n1(t.y + 0.6), width: n1(t.w - 1.2), height: n1(t.h - 1.2), rx: 1.5, fill: floor[t.shade] }));
  }
  // wear: a crack across some of the lighter tiles
  r.tiles.forEach((t, i) => {
    if (t.shade !== 3 || i % 3 !== 0) return;
    const x = t.x + t.w * 0.25, y = t.y + t.h * 0.3;
    g.append(s('path', { class: 'r-crack', d: `M${n1(x)},${n1(y)} l${n1(t.w * 0.2)},${n1(t.h * 0.22)} l${n1(t.w * 0.05)},${n1(t.h * 0.28)} m${n1(-t.w * 0.05)},${n1(-t.h * 0.28)} l${n1(t.w * 0.3)},${n1(t.h * 0.05)}` }));
  });
  g.append(s('rect', { x: inner.x, y: inner.y, width: inner.w, height: inner.h, fill: 'url(#dg-stone-light)' }),
    s('rect', { x: inner.x, y: inner.y, width: inner.w, height: 12, fill: 'url(#dg-shade)' }));
  // two torches on the far wall, and their light on the floor
  [r.x + 30, r.x + r.w - 30].forEach((x, i) => {
    g.append(s('ellipse', { class: 'torch-light', cx: x, cy: inner.y + 6, rx: 42, ry: 32, fill: 'url(#dg-glow)' }),
      s('rect', { class: 'torch-arm', x: x - 1.6, y: r.y + 6.5, width: 3.2, height: 6.5, rx: 1 }),
      s('g', { class: `torch-flame${i ? ' b' : ''}`, transform: at(x, r.y + 6.5) },
        s('path', { d: 'M0,-6.5 Q4,-1.5 0,2 Q-4,-1.5 0,-6.5 Z' }), s('path', { class: 'core', d: 'M0,-3.2 Q1.8,-0.6 0,1.2 Q-1.8,-0.6 0,-3.2 Z' })));
  });
  g.append(s('rect', { class: 'r-edge', x: inner.x, y: inner.y, width: inner.w, height: inner.h }));
  if (r.start) {
    g.append(s('g', { class: 'start-mark', transform: at(r.hero.x, r.hero.y) },
      s('ellipse', { rx: 19, ry: 8.5 }), s('ellipse', { rx: 13, ry: 5.5 }),
      s('path', { d: 'M-19,0 h-5 M19,0 h5 M0,-8.5 v-3.5 M0,8.5 v3.5' })));
  }
  if (r.goal) {
    // the way out: lit steps leading up through the wall, and a star over them
    const e = s('g', { class: 'way-out', transform: at(r.exit.x, r.exit.y) });
    e.append(s('circle', { class: 'sun', r: 30, fill: 'url(#dg-sun)' }));
    [[20, '#b9b3a0'], [15, '#cfc9b4'], [10, '#e4dec6'], [5, '#fbf5d8']].forEach(([w, fill], i) => {
      e.append(s('rect', { x: -w, y: 10 - i * 6, width: w * 2, height: 6, rx: 1, fill, stroke: '#5c5748', 'stroke-width': 0.8 }));
    });
    e.append(s('path', { class: 'star', d: starPath(0, -19, 7.5) }));
    g.append(e);
  }
  return { g, title };
}

function starPath(cx, cy, r) {
  let d = '';
  for (let i = 0; i < 10; i++) {
    const a = (Math.PI / 5) * i - Math.PI / 2, k = i % 2 ? r * 0.45 : r;
    d += `${i ? 'L' : 'M'}${n1(cx + Math.cos(a) * k)},${n1(cy + Math.sin(a) * k)} `;
  }
  return `${d}Z`;
}

// Squeezes a text into `width`; without `known`, only once it is on the page and measures wider.
const squeeze = (text, width) => {
  text.setAttribute('textLength', n1(width));
  text.setAttribute('lengthAdjust', 'spacingAndGlyphs');
};
function words(attrs, text, width, { known = false, size = null } = {}) {
  const node = s('text', attrs, text);
  if (size) node.style.fontSize = `${size}px`;
  if (known) squeeze(node, width);
  else node.dataset.fit = n1(width);
  return node;
}
function fitTexts(root) {
  for (const node of root.querySelectorAll('[data-fit]')) {
    if ((node.getComputedTextLength?.() ?? 0) > Number(node.dataset.fit)) squeeze(node, Number(node.dataset.fit));
    delete node.dataset.fit;
  }
}

function drawPlate(r) {
  const { x, y, w, h: height, text, squeeze: known } = r.plate;
  return s('g', { class: `plate${r.goal ? ' goal' : ''}`, transform: at(x, y) },
    s('rect', { width: w, height, rx: 3.5 }), words({ x: 7, y: 12.6 }, text, w - 14, { known }));
}

// The name of a thing that has no drawing of its own.
const drawTag = (tag, y) => words({ class: 'tag', x: n1(tag.dx), y }, tag.text, tag.w - 2, { known: tag.squeeze, size: TAG_FONT });

// The stones in a doorway: the corridor floor carried through the wall. `inward` is the
// direction into the room, in degrees.
function drawOpening(x, y, inward) {
  const depth = inward === 90 ? TOP_WALL : WALL;
  const half = CORRIDOR / 2;
  return s('g', { class: 'opening', transform: at(x, y, inward) },
    s('rect', { class: 'o-floor', x: -1, y: -half, width: depth + 2, height: CORRIDOR }),
    s('rect', { class: 'o-post', x: -1, y: -half - 3, width: depth + 1.5, height: 3 }),
    s('rect', { class: 'o-post', x: -1, y: half, width: depth + 1.5, height: 3 }),
    s('rect', { class: 'o-glow', x: -1, y: -half, width: depth + 2, height: CORRIDOR }));
}

function drawDoor(d) {
  const half = CORRIDOR / 2 + 4;
  const g = s('g', { class: `door ${d.kind}`, 'data-door': d.id });
  const body = s('g', { transform: at(d.x, d.y, d.angle) });
  if (d.kind === 'gate') {
    body.append(s('rect', { class: 'g-beam', x: -3.5, y: -half, width: 7, height: half * 2, rx: 1.5 }));
    const bars = s('g', { class: 'g-bars' });
    for (let y = -half + 4; y <= half - 4; y += (half * 2 - 8) / 4) {
      bars.append(s('circle', { cx: 0, cy: n1(y), r: 2.7 }), s('circle', { class: 'g-shine', cx: -0.8, cy: n1(y - 0.8), r: 0.9 }));
    }
    body.append(bars);
  } else {
    body.append(s('rect', { class: 'd-sill', x: -2, y: -half, width: 4, height: half * 2 }));
    const leaf = s('g', { class: 'd-leaf' },
      s('rect', { class: 'd-wood', x: -5, y: -half, width: 10, height: half * 2, rx: 1.8 }),
      s('path', { class: 'd-plank', d: `M-5,${n1(-half / 3)} h10 M-5,${n1(half / 3)} h10` }),
      s('rect', { class: 'd-band', x: -5, y: -half + 2.2, width: 10, height: 2.6 }),
      s('rect', { class: 'd-band', x: -5, y: half - 4.8, width: 10, height: 2.6 }),
      s('circle', { class: 'd-ring', cx: 0, cy: 0, r: 8 }),
      s('circle', { class: 'd-lock', cx: 0, cy: 0, r: 5 }),
      s('path', { class: 'd-hole', d: 'M0,-1.6 a1.5,1.5 0 1 1 -0.01,0 M-0.9,0.4 L0.9,0.4 L1.3,2.9 L-1.3,2.9 Z' }));
    if (d.tint) leaf.style.color = d.tint;
    body.append(leaf);
  }
  // What it needs, on a small sign beside the doorway (the scene chose a free spot for it):
  // an icon for one plain thing, otherwise the requirement in words, in the lines the scene made.
  const sign = s('g', { class: `d-sign${d.lines ? ' words' : ''}`, transform: at(d.sign.x, d.sign.y) });
  if (d.lines) {
    const { w, h: height } = d.sign;
    sign.append(s('rect', { x: n1(-w / 2), y: n1(-height / 2), width: n1(w), height: n1(height), rx: 4 }));
    d.lines.forEach((text, i) => {
      sign.append(words({ x: 0, y: n1((i - (d.lines.length - 1) / 2) * SIGN_LINE + SIGN_FONT * 0.36) }, text, w - 8, { size: SIGN_FONT }));
    });
    sign.style.pointerEvents = 'all'; // the pointer over it shows the door's title: the whole requirement
  } else {
    sign.append(s('circle', { r: 9.5 }),
      s('use', { href: `#dg-${d.icon ?? (d.kind === 'gate' ? 'rune' : 'question')}`, x: -7.5, y: -7.5, width: 15, height: 15 }));
    if (d.count > 1) {
      const count = s('text', { class: 'd-count', x: 5, y: 10 }, `×${d.count}`);
      count.style.fontSize = `${SIGN_FONT}px`;
      sign.append(count);
    }
  }
  if (d.tint) sign.style.color = d.tint;
  const title = s('title', {}, `${d.kind} on ${d.exits.map(exitText).join(' and ')}${d.needs ? `: needs ${pretty(d.needs)}` : ''}`);
  g.append(title, body, sign);
  return g;
}

function drawLedge(l) {
  const half = CORRIDOR / 2;
  return s('g', { class: 'ledge', transform: at(l.x, l.y, l.angle) },
    s('rect', { class: 'l-fall', x: 0, y: -half, width: 9, height: CORRIDOR }),
    s('rect', { class: 'l-lip', x: -2.2, y: -half, width: 2.6, height: CORRIDOR }),
    s('path', { class: 'l-chev', d: 'M-17,-5 L-12,0 L-17,5 M-10.5,-5 L-5.5,0 L-10.5,5' }));
}

function drawItem(it) {
  const g = s('g', { class: 'item', 'data-item': it.id, 'data-room': it.room, transform: at(it.x, it.y - (it.tag ? 5 : 0)) });
  g.style.color = it.tint;
  g.append(s('title', {}, `${pretty(it.name)} in ${pretty(it.room)}`),
    s('circle', { class: 'halo', r: 15 }),
    s('ellipse', { class: 'shadow', cx: 0, cy: 9, rx: 8, ry: 2.6 }),
    s('g', { class: 'bob' }, s('use', { href: `#dg-${it.icon}`, x: -11, y: -11, width: 22, height: 22 })));
  if (it.tag) g.append(drawTag(it.tag, 19));
  return g;
}

// Someone in the way: a dark hooded figure with red eyes. Origin: between the feet.
const foe = () => [
  s('path', { d: 'M-9,5 Q-11,-8 -5.5,-14 L5.5,-14 Q11,-8 9,5 Q0,8.5 -9,5 Z', fill: '#463a57', stroke: OUTLINE, 'stroke-width': 1.3 }),
  s('path', { d: 'M-2.5,-11 Q-4,-4 -3,5 M4,-10 Q5,-4 4.5,4', fill: 'none', stroke: '#2c2438', 'stroke-width': 1.2 }),
  s('circle', { cx: 0, cy: -16.5, r: 7.6, fill: '#5a4a70', stroke: OUTLINE, 'stroke-width': 1.3 }),
  s('ellipse', { cx: -1.2, cy: -15.8, rx: 4.9, ry: 5.1, fill: '#15111c' }),
  s('circle', { cx: -3.2, cy: -16.4, r: 1.2, fill: '#ff6a5c' }), s('circle', { cx: 0.6, cy: -16.4, r: 1.2, fill: '#ff6a5c' })];

function drawAction(a) {
  const g = s('g', { class: `action ${a.kind}`, 'data-action': a.id, 'data-room': a.room, transform: at(a.x, a.y) });
  g.append(s('title', {}, `${pretty(a.id)} in ${pretty(a.room)}`), s('circle', { class: 'halo', r: 17, cy: -4 }), s('ellipse', { class: 'shadow', cx: 0, cy: 6, rx: 12, ry: 3.4 }));
  if (a.kind === 'lever') {
    g.append(s('rect', { class: 'lv-base', x: -11, y: -1, width: 22, height: 8, rx: 2.5 }),
      s('rect', { class: 'lv-slot', x: -6.5, y: 0.8, width: 13, height: 2.6, rx: 1.3 }),
      s('g', { class: 'lv-arm' }, s('path', { d: 'M0,2 L0,-15' }), s('circle', { cx: 0, cy: -16, r: 3.6 })));
  } else if (a.kind === 'foe') {
    g.append(s('g', { class: 'foe-body' }, ...foe()));
  } else {
    g.append(s('polygon', { class: 'pd-base', points: '-10,6 -12,0 -8,-7 8,-7 12,0 10,6' }),
      s('polygon', { class: 'pd-top', points: '-8,-3 -6,-9 6,-9 8,-3 5,1 -5,1' }),
      s('circle', { class: 'pd-rune', cx: 0, cy: -4.5, r: 2.4 }),
      drawTag(a.tag, 16));
  }
  return g;
}

// A small hooded traveller with a lantern. Origin: between the feet.
function drawHero() {
  const g = s('g', { class: 'hero', 'aria-hidden': 'true' });
  const turn = s('g', { class: 'h-turn' });
  const body = s('g', { class: 'h-body' },
    s('ellipse', { class: 'h-foot a', cx: -4.5, cy: -1.5, rx: 3.6, ry: 2.4 }),
    s('ellipse', { class: 'h-foot b', cx: 4.5, cy: -1.5, rx: 3.6, ry: 2.4 }),
    s('path', { class: 'h-cloak', d: 'M-10.5,-4 Q-12.5,-17 -7,-24 L7,-24 Q12.5,-17 10.5,-4 Q0,0.5 -10.5,-4 Z' }),
    s('path', { class: 'h-fold', d: 'M-3,-21 Q-5,-12 -4,-3.5 M4.5,-20 Q6,-12 4.5,-3.5' }),
    s('path', { class: 'h-cloak-trim', d: 'M-9.6,-6.8 Q0,-3 9.7,-6.8 M-8,-22 Q0,-17 8,-22' }),
    s('circle', { class: 'h-clasp', cx: 2, cy: -19.2, r: 1.6 }),
    s('path', { class: 'h-arm', d: 'M7,-19 Q13,-18 14.5,-13.5' }),
    s('g', { class: 'h-lamp', transform: 'translate(14.5 -8)' },
      s('circle', { class: 'h-flame-glow', r: 9 }),
      s('path', { d: 'M-2.6,-3.6 A2.8,3 0 0 1 2.6,-3.6', fill: 'none', stroke: OUTLINE, 'stroke-width': 1.2 }),
      s('rect', { class: 'h-lamp-box', x: -3.2, y: -3.6, width: 6.4, height: 8, rx: 1.2 }),
      s('rect', { class: 'h-flame', x: -1.3, y: -2.2, width: 2.6, height: 5.2, rx: 1.2 })),
    s('circle', { class: 'h-hood', cx: 0, cy: -27.5, r: 9.5 }),
    s('path', { class: 'h-peak', d: 'M-6,-34.5 Q0,-41 3.5,-36.5 Q-1,-37 -6,-34.5 Z' }),
    s('ellipse', { class: 'h-face', cx: 2, cy: -26.5, rx: 6, ry: 6.3 }),
    s('g', { class: 'h-eyes' }, s('circle', { cx: 0.2, cy: -27, r: 1.25 }), s('circle', { cx: 4.6, cy: -27, r: 1.25 })),
    s('path', { class: 'h-shut', d: 'M-1,-27.8 L1.4,-26 M1.4,-27.8 L-1,-26 M3.4,-27.8 L5.8,-26 M5.8,-27.8 L3.4,-26' }));
  turn.append(body);
  g.append(s('g', { transform: 'scale(1.18)' }, s('ellipse', { class: 'h-shadow', cx: 0, cy: 0.5, rx: 12, ry: 4.2 }), s('g', { class: 'h-hop' }, turn)));
  return g;
}

// ---- the dungeon ----

export function createDungeon(svg, { onMove, pockets = null, flags = null, banner = null, scroll = null } = {}) {
  let scene = null;
  let view = null;
  let refs = null; // the drawn elements, by what they show
  let targets = new Map(); // target -> move, for what can be clicked now
  let heroAt = null; // {x, y}
  let hinted = null; // the drawn element hint() points out
  let run = 0; // bumped by load/destroy: a running animation of an older scene stops quietly
  let finishNow = null; // ends the running tween at once
  const flyers = new Set();

  const fire = (target, ev) => {
    const move = targets.get(target);
    if (!move || (ev.detail ?? 0) > 1) return;
    onMove?.(move);
  };
  // Makes `node` act as the button for `target` whenever that target can be clicked.
  const wire = (node, target, { keys = true } = {}) => {
    node.addEventListener('click', (ev) => fire(target, ev));
    if (!keys) return;
    node.addEventListener('keydown', (ev) => {
      if (ev.key !== 'Enter' && ev.key !== ' ') return;
      ev.preventDefault();
      if (!ev.repeat) fire(target, ev);
    });
  };

  function load(next) {
    run++;
    finishNow?.();
    for (const f of flyers) f.remove();
    flyers.clear();
    scene = next;
    view = null;
    targets = new Map();
    heroAt = null;
    hinted = null;
    svg.replaceChildren();
    hideBanner();
    if (!scene) {
      refs = null;
      return;
    }
    // As wide as its box and as tall as the stylesheet allows, the scene centred in it (the rock
    // spills over the sides); it shrinks down to MIN_SCALE, and below that the box scrolls.
    svg.setAttribute('viewBox', `0 0 ${scene.width} ${scene.height}`);
    svg.style.aspectRatio = `${scene.width} / ${scene.height}`;
    svg.style.minWidth = `${Math.round(scene.width * MIN_SCALE)}px`;
    svg.style.setProperty('--scene-min-h', `${Math.round(scene.height * MIN_SCALE)}px`);
    svg.style.setProperty('--scene-h', `${Math.round(scene.height)}px`);

    refs = { rooms: new Map(), passages: [], doors: new Map(), items: new Map(), actions: new Map(), mists: new Map(), shades: new Map(), roomHits: new Map(), marks: new Map() };
    const layer = (name) => s('g', { class: name });
    const L = Object.fromEntries(['passages', 'rooms', 'openings', 'mists', 'details', 'shades', 'hits', 'things', 'plates', 'heroes', 'signs', 'fx'].map((n) => [n, layer(n)]));
    const room = new Map(scene.rooms.map((r) => [r.name, r]));

    scene.passages.forEach((p, i) => {
      const d = pathOf(p.points);
      const g = s('g', { class: `passage${p.oneWay ? ' one-way' : ''}`, 'data-passage': p.id },
        s('path', { class: 'p-wall', d }), s('path', { class: 'p-floor', d }), s('path', { class: 'p-joints', d }));
      L.passages.append(g);
      const first = pointAt(p.points, 0), last = pointAt(p.points, p.length);
      const ends = [drawOpening(first.x, first.y, (first.angle + 180) % 360 === 270 ? -90 : (first.angle + 180) % 360), drawOpening(last.x, last.y, last.angle)];
      L.openings.append(...ends);
      if (p.ledge) L.details.append(drawLedge(p.ledge));
      for (const door of p.doors) {
        const node = drawDoor(door);
        refs.doors.set(door.id, { node, door, passage: i });
        L.details.append(node);
      }
      const hit = s('path', { class: 'hit', d, 'data-passage': p.id });
      wire(hit, `passage:${i}`);
      const hot = (on) => () => { if (targets.has(`passage:${i}`)) g.classList.toggle('hot', on); };
      hit.addEventListener('pointerenter', hot(true));
      hit.addEventListener('pointerleave', hot(false));
      hit.addEventListener('focus', hot(true));
      hit.addEventListener('blur', hot(false));
      L.hits.append(hit);
      refs.passages.push({ g, hit, ends, p });
    });

    for (const r of scene.rooms) {
      const { g, title } = drawRoom(r);
      L.rooms.append(g);
      refs.rooms.set(r.name, { g, title, r });
      const mist = s('g', { class: 'mist', 'data-room': r.name },
        s('rect', { x: r.inner.x, y: r.inner.y, width: r.inner.w, height: r.inner.h, fill: 'url(#dg-mist)' }),
        s('ellipse', { class: 'puff a', cx: r.inner.x + r.inner.w * 0.3, cy: r.inner.y + r.inner.h * 0.62, rx: 30, ry: 12 }),
        s('ellipse', { class: 'puff b', cx: r.inner.x + r.inner.w * 0.68, cy: r.inner.y + r.inner.h * 0.4, rx: 34, ry: 13 }));
      L.mists.append(mist);
      refs.mists.set(r.name, mist);
      const shade = s('rect', { class: 'shade', x: r.x, y: r.y, width: r.w, height: r.h, rx: 3 });
      L.shades.append(shade);
      refs.shades.set(r.name, shade);
      const hit = s('rect', { class: 'room-hit', x: r.x, y: r.y, width: r.w, height: r.h, 'data-room': r.name, 'aria-hidden': 'true' });
      wire(hit, `room:${r.name}`, { keys: false });
      L.hits.prepend(hit);
      refs.roomHits.set(r.name, hit);
      const mark = s('use', { class: 'trap-mark', href: '#dg-warn', x: r.mark.x, y: r.mark.y, width: MARK, height: MARK });
      L.plates.append(drawPlate(r), mark);
      refs.marks.set(r.name, mark);
    }

    for (const it of scene.items) {
      const node = drawItem(it);
      wire(node, `item:${it.id}`);
      L.things.append(node);
      refs.items.set(it.id, { node, it });
    }
    for (const a of scene.actions) {
      const node = drawAction(a);
      wire(node, `action:${a.id}`);
      L.things.append(node);
      refs.actions.set(a.id, { node, a });
    }

    refs.glow = s('circle', { class: 'hero-glow', r: 78, fill: 'url(#dg-glow)' });
    refs.hero = drawHero();
    L.heroes.append(refs.glow, refs.hero);
    refs.signs = L.signs;
    refs.fx = L.fx;
    refs.room = room;
    svg.append(defs(),
      s('rect', { class: 'rock', x: -SPILL, y: -SPILL, width: scene.width + 2 * SPILL, height: scene.height + 2 * SPILL, fill: 'url(#dg-rock)' }),
      L.passages, L.rooms, L.openings, L.mists, L.details, L.shades, L.hits, L.things, L.plates, L.heroes, L.signs, L.fx);
    fitTexts(svg);
  }

  // ---- the hero ----

  function placeHero(x, y, { facing } = {}) {
    heroAt = { x, y };
    refs.hero.setAttribute('transform', at(x, y));
    refs.glow.setAttribute('transform', at(x, y - 14));
    if (facing) refs.hero.classList.toggle('left', facing < 0);
  }

  function standIn(roomName) {
    const r = refs.room.get(roomName);
    if (!r) return;
    placeHero(r.hero.x, r.hero.y);
    refs.hero.setAttribute('data-room', roomName);
    refs.hero.classList.remove('walking');
  }

  // The way through a passage from one room's floor to the other's: out through the doorway,
  // along the corridor, in through the far doorway.
  function walkPath(exit) {
    const p = scene.passages[exit.passage];
    const pts = exit.forward ? p.points : p.points.slice().reverse();
    const src = refs.room.get(exit.src), dst = refs.room.get(exit.dst);
    const into = (pt, toward) => {
      const a = pointAt([pt, toward], 0).angle;
      const depth = (a === 90 ? TOP_WALL : WALL) + 9;
      return [pt[0] + Math.cos((a * Math.PI) / 180) * depth, pt[1] + Math.sin((a * Math.PI) / 180) * depth];
    };
    const first = pts[0], last = pts[pts.length - 1];
    const inA = into(first, [first[0] * 2 - pts[1][0], first[1] * 2 - pts[1][1]]);
    const inB = into(last, [last[0] * 2 - pts[pts.length - 2][0], last[1] * 2 - pts[pts.length - 2][1]]);
    return { p, points: [[heroAt?.x ?? src.hero.x, heroAt?.y ?? src.hero.y], inA, ...pts, inB, [dst.hero.x, dst.hero.y]] };
  }

  // Runs `step(t)` for t from 0 to 1 over `ms`; ends early when the scene is replaced, and
  // on a timer when the tab draws no frames.
  function tween(ms, step) {
    const mine = run;
    return new Promise((resolve) => {
      const t0 = performance.now();
      let frame = 0;
      let over = false;
      const end = (last) => {
        if (over) return;
        over = true;
        cancelAnimationFrame(frame);
        clearTimeout(timer);
        finishNow = null;
        if (last && mine === run) step(1);
        resolve();
      };
      const timer = setTimeout(() => end(true), ms + 250);
      finishNow = () => end(false);
      const tick = (now) => {
        if (over) return;
        const t = Math.min(1, (now - t0) / ms);
        if (t >= 1) return end(true);
        step(t);
        frame = requestAnimationFrame(tick);
      };
      frame = requestAnimationFrame(tick);
    });
  }

  async function walk(exit) {
    const mine = run;
    const { p, points } = walkPath(exit);
    const total = points.slice(1).reduce((n, q, i) => n + Math.hypot(q[0] - points[i][0], q[1] - points[i][1]), 0);
    // where the drop of a one-way passage is, as a share of the way
    let drop = null;
    if (p.oneWay && p.ledge) {
      let walked = 0;
      for (let i = 1; i < points.length && drop === null; i++) {
        const a = points[i - 1], b = points[i];
        const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
        const on = Math.abs((b[0] - a[0]) * (p.ledge.y - a[1]) - (b[1] - a[1]) * (p.ledge.x - a[0])) < 0.5
          && Math.min(a[0], b[0]) - 0.5 <= p.ledge.x && p.ledge.x <= Math.max(a[0], b[0]) + 0.5
          && Math.min(a[1], b[1]) - 0.5 <= p.ledge.y && p.ledge.y <= Math.max(a[1], b[1]) + 0.5;
        if (on) drop = (walked + Math.hypot(p.ledge.x - a[0], p.ledge.y - a[1])) / total;
        walked += len;
      }
    }
    refs.hero.classList.add('walking');
    reveal(exit.dst);
    const body = refs.hero.querySelector('.h-hop');
    await tween(Math.round(Math.min(900, Math.max(450, total * 1.7))), (t) => {
      const e = ease(t);
      const pt = pointAt(points, e * total);
      let hop = 0;
      if (drop !== null && e > drop && e < drop + 0.14) hop = Math.sin(((e - drop) / 0.14) * Math.PI);
      placeHero(pt.x, pt.y, { facing: pt.angle === 180 ? -1 : pt.angle === 0 ? 1 : 0 });
      body.setAttribute('transform', hop ? `translate(0 ${n1(-9 * hop)}) scale(${n1(1 - 0.12 * hop)})` : '');
    });
    if (mine !== run) return;
    body.removeAttribute('transform');
    if (drop !== null) puff(heroAt.x, heroAt.y);
  }

  // Scrolls the map box so that a room is in sight (when the map is larger than its box).
  function reveal(roomName) {
    const r = refs?.room.get(roomName);
    if (!scroll || !r) return;
    if (scroll.scrollWidth <= scroll.clientWidth + 1 && scroll.scrollHeight <= scroll.clientHeight + 1) return;
    // the scene is drawn centred in the svg box, at the scale that fits both ways; the svg may
    // itself stand anywhere in what the box scrolls over
    const box = svg.getBoundingClientRect(), frame = scroll.getBoundingClientRect();
    const k = Math.min(box.width / scene.width, box.height / scene.height);
    const x = box.left - frame.left - scroll.clientLeft + scroll.scrollLeft + (box.width - scene.width * k) / 2 + (r.x + r.w / 2) * k;
    const y = box.top - frame.top - scroll.clientTop + scroll.scrollTop + (box.height - scene.height * k) / 2 + (r.y + r.h / 2) * k;
    const left = Math.max(0, x - scroll.clientWidth / 2), top = Math.max(0, y - scroll.clientHeight / 2);
    scroll.scrollTo({ left, top, behavior: reduced() ? 'auto' : 'smooth' });
  }

  // ---- small effects ----

  function effect(node, ms) {
    refs.fx.append(node);
    setTimeout(() => node.remove(), ms);
  }
  const puff = (x, y) => effect(s('ellipse', { class: 'fx-puff', cx: n1(x), cy: n1(y), rx: 12, ry: 4.5 }), 600);
  function burst(x, y) {
    const g = s('g', { class: 'fx-burst', transform: at(x, y - 14) }, s('circle', { r: 16 }));
    for (let i = 0; i < 10; i++) g.append(s('path', { d: 'M0,-20 L0,-34', transform: `rotate(${i * 36})` }));
    effect(g, 1100);
  }

  const screenOf = (x, y) => {
    const m = svg.getScreenCTM();
    return m ? new DOMPoint(x, y).matrixTransform(m) : null;
  };
  const centreOf = (node) => {
    const b = node?.getBoundingClientRect();
    return b && b.width ? { x: b.left + b.width / 2, y: b.top + b.height / 2 } : null;
  };

  // An icon flying over the page from one screen point to another (item to pocket, key to door).
  async function fly(name, tint, from, to, ms) {
    if (!from || !to) return;
    const f = icon(name, tint);
    f.classList.add('flyer');
    f.style.left = `${from.x - 14}px`;
    f.style.top = `${from.y - 14}px`;
    document.body.append(f);
    flyers.add(f);
    const dx = to.x - from.x, dy = to.y - from.y;
    const lift = Math.min(60, 20 + Math.hypot(dx, dy) * 0.15);
    try {
      await Promise.race([wait(ms + 250), f.animate([
        { transform: 'translate(0, 0) scale(1.1)', offset: 0 },
        { transform: `translate(${dx / 2}px, ${dy / 2 - lift}px) scale(1.45)`, offset: 0.5 },
        { transform: `translate(${dx}px, ${dy}px) scale(0.9)`, offset: 1 },
      ], { duration: ms, easing: 'ease-in-out' }).finished]);
    } catch { /* cancelled: the icon is removed below */ }
    f.remove();
    flyers.delete(f);
  }

  // ---- the bar under the scene ----

  function drawPockets(list) {
    if (!pockets) return;
    if (list.length === 0) return pockets.replaceChildren(NONE);
    pockets.replaceChildren(...list.map((p) => {
      const slot = h('span', 'slot');
      slot.dataset.item = p.name;
      const known = scene.items.find((i) => i.name === p.name) ?? scene.inventory.find((i) => i.name === p.name);
      slot.append(icon(known?.icon ?? 'pouch', known?.tint ?? scene.tints[p.name]), h('span', 'slot-name', pretty(p.name)));
      if (p.count > 1) slot.append(h('span', 'slot-count', ` ×${p.count}`));
      return slot;
    }));
  }

  function drawFlags(list) {
    if (!flags) return;
    if (list.length === 0) return flags.replaceChildren(NONE);
    flags.replaceChildren(...list.map((f) => {
      const badge = h('span', 'flag');
      badge.append(icon(f.startsWith('open:') ? 'dooropen' : 'rune'), h('span', 'flag-name', flagText(f)));
      return badge;
    }));
  }
  const slotOf = (names) => (pockets ? [...pockets.querySelectorAll('.slot')].find((x) => names.includes(x.dataset.item)) ?? null : null);

  function hideBanner() {
    if (!banner) return;
    banner.classList.remove('show');
    banner.hidden = true;
  }
  function showBanner(kind, text, animate) {
    if (!banner) return;
    const fresh = banner.hidden || banner.dataset.kind !== kind;
    banner.textContent = text;
    banner.dataset.kind = kind;
    banner.hidden = false;
    banner.classList.toggle('slide', animate && fresh);
    void banner.offsetWidth; // restart the slide when it is shown again
    banner.classList.add('show');
  }

  // Points out the passage, item or action that `move` would use; null points out nothing.
  function hint(move) {
    hinted?.classList.remove('hinted');
    hinted = null;
    if (!scene || !move) return;
    if (move.kind === 'go' && Object.hasOwn(scene.exits, move.ref)) hinted = refs.passages[scene.exits[move.ref].passage].g;
    else if (move.kind === 'take') hinted = refs.items.get(move.ref)?.node ?? null;
    else if (move.kind === 'do') hinted = refs.actions.get(move.ref)?.node ?? null;
    hinted?.classList.add('hinted');
  }

  // ---- putting a view on the scene ----

  const setButton = (node, label) => {
    if (label) {
      node.setAttribute('tabindex', '0');
      node.setAttribute('role', 'button');
      node.setAttribute('aria-label', label);
    } else {
      node.removeAttribute('tabindex');
      node.removeAttribute('role');
      node.removeAttribute('aria-label');
    }
  };

  function setDoor(look) {
    const ref = refs.doors.get(look.exit);
    if (!ref) return;
    const c = ref.node.classList;
    c.toggle('open', look.look === 'open' || look.raised === true);
    c.toggle('ready', look.look === 'unlockable');
    ref.node.dataset.look = look.look === 'gate' ? (look.raised ? 'raised' : 'gate') : look.look;
  }

  // Everything but the hero's place: doors, items, levers, what can be clicked, traps.
  function apply(v, { status, animate }) {
    for (const d of v.doors) setDoor(d);
    for (const i of v.items) refs.items.get(i.id)?.node.classList.toggle('gone', !i.visible);
    for (const l of v.levers) refs.actions.get(l.id)?.node.classList.toggle('on', l.on);
    drawPockets(v.pockets);
    drawFlags(v.flags);

    targets = new Map();
    const perRoom = new Map(); // destination room -> go moves that lead there
    for (const c of v.clickable) {
      if (c.move.kind === 'go') {
        const exit = scene.exits[c.move.ref];
        if (!targets.has(`passage:${exit.passage}`)) targets.set(`passage:${exit.passage}`, c.move);
        if (exit.dst !== v.hero.room) perRoom.set(exit.dst, [...(perRoom.get(exit.dst) ?? []), c.move]);
      } else {
        targets.set(c.target, c.move);
      }
    }
    for (const [name, list] of perRoom) if (list.length === 1) targets.set(`room:${name}`, list[0]);
    const fatal = new Set(v.fatalTargets);
    const signs = [];
    const fatalPassages = new Set(v.clickable.filter((c) => fatal.has(c.target) && c.move.kind === 'go').map((c) => scene.exits[c.move.ref].passage));

    refs.passages.forEach(({ g, hit, ends, p }, i) => {
      const move = targets.get(`passage:${i}`);
      g.classList.toggle('can', Boolean(move));
      if (!move) g.classList.remove('hot');
      hit.classList.toggle('can', Boolean(move));
      setButton(hit, move && moveText(move.label));
      const forward = move ? scene.exits[move.ref].forward : null;
      ends[0].classList.toggle('lit', forward === true);
      ends[1].classList.toggle('lit', forward === false);
      if (move && fatalPassages.has(i)) {
        const pts = forward ? p.points : p.points.slice().reverse();
        const spot = pointAt(pts, Math.min(p.length / 2, 34));
        signs.push([spot.x, spot.y - 2]);
      }
    });
    for (const [id, { node, it }] of refs.items) {
      const move = targets.get(`item:${id}`);
      node.classList.toggle('can', Boolean(move));
      setButton(node, move && moveText(move.label));
      if (move && fatal.has(`item:${id}`)) signs.push([it.x + 9, it.y - 18]);
    }
    for (const [id, { node, a }] of refs.actions) {
      const move = targets.get(`action:${id}`);
      node.classList.toggle('can', Boolean(move));
      setButton(node, move && moveText(move.label));
      if (move && fatal.has(`action:${id}`)) signs.push([a.x + 10, a.y - 26]);
    }
    refs.signs.replaceChildren(...signs.map(([x, y]) => s('g', { class: 'fatal-sign', transform: at(x, y) },
      s('title', {}, 'leads into a trap'), s('use', { href: '#dg-warn', x: -10, y: -10, width: 20, height: 20 }))));

    const traps = new Set(v.trapRooms);
    const lying = new Map();
    for (const i of v.items) {
      if (!i.visible) continue;
      const { it } = refs.items.get(i.id);
      lying.set(it.room, [...(lying.get(it.room) ?? []), pretty(it.name)]);
    }
    for (const [name, { g, title, r }] of refs.rooms) {
      const here = name === v.hero.room, trap = traps.has(name);
      g.classList.toggle('current', here);
      g.classList.toggle('trap', trap);
      g.classList.toggle('doom', here && v.hero.stuck);
      refs.mists.get(name).classList.toggle('on', trap);
      refs.marks.get(name).classList.toggle('on', trap);
      refs.shades.get(name).classList.toggle('lit', here);
      refs.roomHits.get(name).classList.toggle('can', targets.has(`room:${name}`));
      const list = lying.get(name) ?? [];
      title.textContent = `room ${pretty(name)}${r.goal ? ' (goal)' : ''}: ${list.length ? `items here: ${list.join(', ')}` : 'no items here'}${trap ? ' (trap)' : ''}`;
    }
    svg.classList.toggle('stuck', v.hero.stuck);
    svg.classList.toggle('won', v.hero.won);
    refs.hero.classList.toggle('stuck', v.hero.stuck);
    refs.hero.classList.toggle('won', v.hero.won);
    refs.glow.setAttribute('fill', v.hero.stuck ? 'url(#dg-doom)' : 'url(#dg-glow)');
    if ((v.hero.stuck || v.hero.won) && status) showBanner(v.hero.stuck ? 'stuck' : 'won', status, animate);
    else hideBanner();
  }

  // Shows `next`. With `animate` and the `move` that led to it, plays the move first: the
  // key flies to the door, the door opens, the hero walks; an item hops into the pockets.
  // Resolves when the scene is at rest.
  async function update(next, { animate = false, move = null, status = '' } = {}) {
    if (!scene) return;
    const mine = run;
    const before = view;
    const moving = animate && move && before && !reduced();
    view = next;
    hint(null); // the moves change: what was pointed out is of the state before
    if (moving) {
      targets = new Map(); // nothing can be clicked while the move plays
      hideBanner();
      if (move.kind === 'go' && Object.hasOwn(scene.exits, move.ref)) {
        const exit = scene.exits[move.ref];
        const door = [...refs.doors.values()].find((d) => d.door.exits.includes(exit.id));
        const was = door ? before.doors.find((d) => d.exit === door.door.id) : null;
        if (door && was && was.look !== 'open' && was.raised !== true) {
          // what the door takes leaves the pockets and flies to it
          const held = (v, name) => v.pockets.find((p) => p.name === name)?.count ?? 0;
          const spent = door.door.names.filter((name) => held(before, name) > held(next, name));
          const from = centreOf(slotOf(spent));
          drawPockets(next.pockets);
          if (from && door.door.icon) await fly(door.door.icon, door.door.tint, from, screenOf(door.door.x, door.door.y), 340);
          if (mine !== run) return;
          door.node.classList.add('open');
          await wait(240);
          if (mine !== run) return;
        }
        await walk(exit);
      } else if (move.kind === 'take' && refs.items.has(move.ref)) {
        const { node, it } = refs.items.get(move.ref);
        const from = screenOf(it.x, it.y);
        node.classList.add('gone');
        drawPockets(next.pockets);
        const slot = slotOf([it.name]);
        if (slot) slot.classList.add('incoming');
        await fly(it.icon, it.tint, from, centreOf(slot), 420);
        slot?.classList.remove('incoming');
      } else if (move.kind === 'do' && refs.actions.has(move.ref)) {
        const { node } = refs.actions.get(move.ref);
        const on = next.levers.find((l) => l.id === move.ref)?.on;
        if (on !== undefined) node.classList.toggle('on', on);
        node.classList.add('used');
        await wait(320);
        node.classList.remove('used');
      }
    }
    if (mine !== run) return;
    standIn(next.hero.room);
    apply(next, { status, animate: animate && !reduced() });
    if (!moving) reveal(next.hero.room);
    if (animate && !reduced()) {
      if (next.hero.won && !(before?.hero.won)) burst(heroAt.x, heroAt.y);
      if (next.hero.stuck && !(before?.hero.stuck)) {
        svg.classList.remove('shake');
        void svg.getBoundingClientRect();
        svg.classList.add('shake');
      }
    }
  }

  function destroy() {
    load(null);
  }

  return { load, update, destroy, hint };
}
