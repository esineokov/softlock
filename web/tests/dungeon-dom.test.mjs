// What dungeon.js puts on the page, with a small stand-in for the DOM: the names it shows, the
// size it sets, the signs' lines, hint(), the legend's icons and where the map box is scrolled.
// How it looks is for the browser (smoke.mjs).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildScene, legendItems, sceneState, textWidth } from '../scene.js';
import { createDungeon, legendIcon } from '../dungeon.js';

class FakeNode {
  constructor(tag) {
    this.tagName = tag;
    this.attrs = new Map();
    this.kids = [];
    this.parent = null;
    this.listeners = {};
    this.props = new Map();
    const { props, attrs } = this;
    this.style = new Proxy({}, {
      get: (_, k) => (k === 'setProperty' ? (name, v) => props.set(name, v) : props.get(k) ?? ''),
      set: (_, k, v) => { props.set(k, v); return true; },
    });
    this.dataset = new Proxy({}, {
      get: (_, k) => attrs.get(`data-${k}`),
      set: (_, k, v) => { attrs.set(`data-${k}`, String(v)); return true; },
      deleteProperty: (_, k) => { attrs.delete(`data-${k}`); return true; },
    });
    const list = () => (attrs.get('class') ?? '').split(' ').filter(Boolean);
    this.classList = {
      contains: (c) => list().includes(c),
      add: (c) => { if (!list().includes(c)) attrs.set('class', [...list(), c].join(' ')); },
      remove: (c) => attrs.set('class', list().filter((x) => x !== c).join(' ')),
      toggle: (c, on) => (on ? this.classList.add(c) : this.classList.remove(c)),
    };
  }

  set className(v) { this.attrs.set('class', v); }

  set textContent(v) { this.replaceChildren(String(v)); }

  get textContent() { return this.kids.map((k) => (typeof k === 'string' ? k : k.textContent)).join(''); }

  setAttribute(k, v) { this.attrs.set(k, String(v)); }

  getAttribute(k) { return this.attrs.get(k) ?? null; }

  removeAttribute(k) { this.attrs.delete(k); }

  append(...kids) {
    for (const k of kids) {
      if (typeof k !== 'string') k.parent = this;
      this.kids.push(k);
    }
  }

  prepend(...kids) { this.kids.unshift(...kids); }

  replaceChildren(...kids) { this.kids = []; this.append(...kids); }

  addEventListener(type, fn) { this.listeners[type] = fn; }

  all() { return this.kids.filter((k) => typeof k !== 'string').flatMap((k) => [k, ...k.all()]); }

  // `.class`, `[attr]` or `[attr=value]`, or several of them together
  querySelectorAll(selector) {
    const parts = [...selector.matchAll(/\.([\w-]+)|\[([\w-]+)(?:="([^"]*)")?\]/g)];
    return this.all().filter((n) => parts.every(([, c, a, v]) => (c ? n.classList.contains(c) : n.attrs.has(a) && (v === undefined || n.attrs.get(a) === v))));
  }

  querySelector(selector) { return this.querySelectorAll(selector)[0] ?? null; }

  getComputedTextLength() { return textWidth(this.textContent, this.tagName === 'text' ? FakeNode.font : 0); }

  getBoundingClientRect() { return this.rect ?? { left: 0, top: 0, width: 0, height: 0 }; }

  scrollTo(to) { this.scrolledTo = to; }
}
FakeNode.font = 11;
globalThis.document = { createElementNS: (_, tag) => new FakeNode(tag), createElement: (tag) => new FakeNode(tag) };
globalThis.window = { matchMedia: () => ({ matches: true }) };

const MARKUP = '<img src=x onerror=alert(1)>';
const input = {
  layout: { start_room: [0, 0], past_red_door: [1, 0] }, rooms: ['start_room', 'past_red_door'], goalRoom: 'past_red_door', startRoom: 'start_room',
  inventory: [], items: [{ id: 'start_room/old_coin#0', name: 'old_coin', room: 'start_room' }],
  actions: [{ id: 'pull_lever', room: 'start_room', requires: 'true', sets: ['gate_up'], consumes: [] },
    { id: 'sing_song', room: 'start_room', requires: 'true', sets: [], consumes: [] }],
  exits: [
    { id: 'past_red_door->start_room', src: 'past_red_door', dst: 'start_room', requires: MARKUP, passage: null, door: null },
    { id: 'start_room->past_red_door', src: 'start_room', dst: 'past_red_door', requires: 'not end_door_unlocked or old_coin', passage: null, door: null },
  ],
};
const MOVES = [
  { dst: 1, kind: 'go', label: 'go start_room->past_red_door', ref: 'start_room->past_red_door', fatal: false },
  { dst: 2, kind: 'take', label: 'take old_coin in start_room', ref: 'start_room/old_coin#0', fatal: false },
  { dst: 3, kind: 'do', label: 'do pull_lever', ref: 'pull_lever', fatal: false },
];
const STATE = { id: 0, room: 'start_room', inv: ['magic_rope'], flags: ['gate_up', 'open:start_room->past_red_door'], goal: false, winnable: true };

function drawn(over = {}) {
  const svg = new FakeNode('svg'), pockets = new FakeNode('dd'), flags = new FakeNode('dd');
  const picked = [];
  const dungeon = createDungeon(svg, { onMove: (m) => picked.push(m), pockets, flags, ...over });
  const scene = buildScene(input);
  dungeon.load(scene);
  const show = (moves = MOVES) => dungeon.update(sceneState(scene, { state: STATE, moves, itemsLeft: input.items, checked: false, trapRooms: [] }));
  return { svg, pockets, flags, dungeon, scene, show, picked };
}
const classed = (svg, c) => svg.querySelectorAll(`.${c}`);

test('load: the stylesheet gets the scene height; the height limit is not set here', () => {
  const { svg, scene } = drawn();
  assert.equal(svg.props.get('--scene-h'), `${Math.round(scene.height)}px`);
  assert.equal(svg.props.get('--scene-min-h'), `${Math.round(scene.height * 0.84)}px`);
  assert.equal(svg.props.get('aspectRatio'), `${scene.width} / ${scene.height}`);
  assert.equal(svg.props.get('minWidth'), `${Math.round(scene.width * 0.84)}px`);
  assert.equal(svg.props.has('maxHeight'), false);
});

test('names on the map are words; data attributes keep the ids', async () => {
  const { svg, pockets, flags, show } = drawn();
  await show();
  assert.deepEqual(classed(svg, 'plate').map((n) => n.textContent), ['start room', 'past red door ★']);
  assert.deepEqual(classed(svg, 'tag').map((n) => n.textContent), ['old coin', 'sing song']);
  assert.deepEqual(classed(svg, 'room').map((n) => n.attrs.get('data-room')), ['start_room', 'past_red_door']);
  const title = (n) => n.kids.find((k) => k.tagName === 'title').textContent;
  assert.deepEqual(classed(svg, 'room').map(title), ['room start room: items here: old coin', 'room past red door (goal): no items here']);
  assert.equal(title(svg.querySelector('[data-item="start_room/old_coin#0"]')), 'old coin in start room');
  assert.equal(title(svg.querySelector('[data-action="pull_lever"]')), 'pull lever in start room');
  assert.deepEqual(classed(svg, 'door').map(title).sort(), [
    `door on the way from past red door to start room: needs ${MARKUP}`, 'door on the way from start room to past red door: needs not end door unlocked or old coin']);
  assert.equal(svg.querySelector('.hit[role="button"]').attrs.get('aria-label'), 'Go to past red door');
  assert.equal(svg.querySelector('[data-item="start_room/old_coin#0"]').attrs.get('aria-label'), 'Take the old coin');
  assert.equal(svg.querySelector('[data-action="pull_lever"]').attrs.get('aria-label'), 'Pull lever');
  assert.equal(pockets.querySelector('.slot').attrs.get('data-item'), 'magic_rope');
  assert.equal(pockets.querySelector('.slot-name').textContent, 'magic rope');
  assert.deepEqual(flags.querySelectorAll('.flag-name').map((n) => n.textContent), ['gate up', 'door to past red door open']);
});

test('a sign in words draws the scene\'s lines, at 9.5 px or larger; a line that measures too wide is squeezed', () => {
  const { svg, scene } = drawn();
  const doors = scene.passages.flatMap((p) => p.doors);
  for (const d of doors) {
    const sign = svg.querySelector(`[data-door="${d.id}"]`).querySelector('.d-sign');
    const texts = sign.kids.filter((k) => k.tagName === 'text');
    assert.deepEqual(texts.map((n) => n.textContent), d.lines);
    for (const n of texts) {
      assert.ok(parseFloat(n.style.fontSize) >= 9.5);
      assert.equal(n.attrs.has('textLength'), false);
      assert.ok(Math.abs(Number(n.attrs.get('y'))) < d.sign.h / 2, 'the line is on the sign');
    }
    assert.equal(Number(sign.kids.find((k) => k.tagName === 'rect').attrs.get('height')), d.sign.h);
  }
  FakeNode.font = 20; // a much wider font than the scene reckoned with
  try {
    const wide = drawn();
    const text = wide.svg.querySelector('.d-sign').kids.find((k) => k.tagName === 'text');
    assert.ok(Number(text.attrs.get('textLength')) < textWidth(text.textContent, 20));
    assert.equal(wide.svg.querySelectorAll('[data-fit]').length, 0);
  } finally {
    FakeNode.font = 11;
  }
});

test('hint: points out what a move would use, one thing at a time', async () => {
  const { svg, dungeon, show } = drawn();
  const hinted = () => svg.querySelectorAll('.hinted');
  dungeon.hint(MOVES[0]);
  assert.deepEqual(hinted().map((n) => n.classList.contains('passage')), [true], 'before the first update too');
  await show();
  assert.equal(hinted().length, 0, 'a new state clears it');
  dungeon.hint(MOVES[0]);
  assert.deepEqual(hinted().map((n) => n.attrs.get('data-passage')), ['past_red_door->start_room / start_room->past_red_door']);
  dungeon.hint(MOVES[1]);
  assert.deepEqual(hinted().map((n) => n.attrs.get('data-item')), ['start_room/old_coin#0']);
  dungeon.hint(MOVES[2]);
  assert.deepEqual(hinted().map((n) => n.attrs.get('data-action')), ['pull_lever']);
  for (const move of [{ kind: 'go', ref: 'nowhere', label: 'go nowhere' }, { kind: 'go', ref: 'toString', label: '' }, { kind: 'take', ref: 'x', label: '' },
    { kind: 'do', ref: undefined, label: '' }, { kind: 'dance', ref: 'pull_lever', label: '' }, null, undefined]) {
    dungeon.hint(MOVES[2]);
    dungeon.hint(move);
    assert.equal(hinted().length, 0, JSON.stringify(move));
  }
  dungeon.hint(MOVES[2]);
  dungeon.load(null);
  dungeon.hint(MOVES[2]);
  dungeon.hint(null);
  assert.equal(hinted().length, 0);
});

test('legendIcon: a small drawing for every kind of legendItems, without the map\'s definitions', () => {
  const kinds = ['goal', 'walk', 'item', 'lever', 'pedestal', 'foe', 'door', 'drop', 'trap'];
  const scene = buildScene(input);
  for (const { icon } of legendItems(scene, { checked: true, marked: true })) assert.ok(kinds.includes(icon), icon);
  const pictures = new Set();
  for (const kind of kinds) {
    const svg = legendIcon(kind);
    assert.deepEqual([svg.tagName, svg.attrs.get('class'), svg.attrs.get('viewBox'), svg.attrs.get('aria-hidden')], ['svg', 'ic', '-12 -12 24 24', 'true']);
    const shapes = svg.all();
    assert.ok(shapes.length > 0, kind);
    for (const n of shapes) {
      assert.notEqual(n.tagName, 'use', kind);
      assert.equal(n.attrs.has('class'), false, `${kind}: nothing that the rules of #map would have to paint`);
      for (const v of n.attrs.values()) assert.ok(!v.includes('url(') && !v.includes('#dg-'), `${kind}: ${v}`);
    }
    pictures.add(JSON.stringify(shapes.map((n) => [n.tagName, ...n.attrs])));
  }
  assert.equal(pictures.size, kinds.length, 'no two look the same');
  assert.deepEqual(legendIcon('toString').kids, []);
});

test('reveal: the room comes to the middle of the box, also when the scene is drawn smaller than the svg', async () => {
  const scroll = new FakeNode('div');
  Object.assign(scroll, { clientWidth: 300, clientHeight: 150, scrollWidth: 800, scrollHeight: 400, clientLeft: 1, clientTop: 1, scrollLeft: 40, scrollTop: 10 });
  scroll.rect = { left: 100, top: 50, width: 302, height: 152 };
  const { svg, scene, show } = drawn({ scroll });
  const k = 1.5; // the svg is 60 px wider and 20 px taller than the scene it shows
  svg.rect = { left: 101 - 40 + 8, top: 51 - 10 + 4, width: scene.width * k + 60, height: scene.height * k };
  await show();
  const r = scene.rooms.find((x) => x.name === 'start_room');
  assert.equal(scroll.scrolledTo.left, Math.max(0, 8 + 30 + (r.x + r.w / 2) * k - 150));
  assert.equal(scroll.scrolledTo.top, Math.max(0, 4 + (r.y + r.h / 2) * k - 75));
  assert.ok(scroll.scrolledTo.top > 0);
});
