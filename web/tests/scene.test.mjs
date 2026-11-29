import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { buildScene, corridorGroups, iconKind, meets, pointAt, sceneState } from '../scene.js';
import { applyMove, itemsLeft, newGame } from '../game.js';
import { nodeEngine } from './node-engine.mjs';

const read = (path) => JSON.parse(readFileSync(new URL(`../data/${path}.json`, import.meta.url), 'utf8'));

// The scene's input, read from an exported graph file the way the page's queries return it.
function inputOf(graph) {
  const byI = new Map(graph.nodes.map((n) => [n.i, n]));
  const has = (n, label) => n.l.includes(label);
  const rel = (t, key, i) => graph.rels.filter((r) => r.t === t && r[key] === i);
  const exits = [], items = [], actions = [];
  for (const n of graph.nodes) {
    if (has(n, 'Exit')) {
      exits.push({
        id: n.p.id, src: byI.get(rel('HAS_EXIT', 'b', n.i)[0].a).p.name, dst: byI.get(rel('LEADS_TO', 'a', n.i)[0].b).p.name,
        requires: n.p.requires, passage: n.p.passage ?? null, door: n.p.door ?? null,
        consumes: rel('CONSUMES', 'a', n.i).map((r) => byI.get(r.b).p.name),
      });
    } else if (has(n, 'Item')) {
      items.push({ id: n.p.id, name: n.p.name, room: byI.get(rel('LIES_IN', 'a', n.i)[0].b).p.name });
    } else if (has(n, 'Action')) {
      actions.push({
        id: n.p.id, room: byI.get(rel('IN_ROOM', 'a', n.i)[0].b).p.name, requires: n.p.requires,
        sets: rel('SETS', 'a', n.i).map((r) => byI.get(r.b).p.name), consumes: rel('CONSUMES', 'a', n.i).map((r) => byI.get(r.b).p.name),
      });
    }
  }
  const byId = (a, b) => (a.id < b.id ? -1 : 1);
  return {
    layout: graph.layout,
    rooms: graph.nodes.filter((n) => has(n, 'Room')).map((n) => n.p.name).sort(),
    exits: exits.sort(byId), items: items.sort(byId), actions: actions.sort(byId),
    goalRoom: graph.nodes.find((n) => has(n, 'Goal')).p.room,
    startRoom: graph.nodes.find((n) => has(n, 'State') && n.p.start).p.room,
    inventory: graph.nodes.find((n) => has(n, 'Level')).p.inventory,
  };
}

const inside = (r, [x, y], pad = 0) => x > r.x + pad && x < r.x + r.w - pad && y > r.y + pad && y < r.y + r.h - pad;

// Every promise the scene makes about its geometry, for one level.
function checkGeometry(scene, input) {
  assert.equal(scene.rooms.length, input.rooms.length);
  for (const r of scene.rooms) {
    assert.ok(r.x >= 0 && r.y >= 0 && r.x + r.w <= scene.width && r.y + r.h <= scene.height, `room ${r.name} inside the canvas`);
    for (const o of scene.rooms) {
      if (o === r) continue;
      assert.ok(r.x + r.w <= o.x || o.x + o.w <= r.x || r.y + r.h <= o.y || o.y + o.h <= r.y, `rooms ${r.name} and ${o.name} overlap`);
    }
    assert.ok(inside(r, [r.hero.x, r.hero.y], 8), `the hero stands inside ${r.name}`);
    assert.ok(r.tiles.length > 0 && r.tiles.every((t) => inside(r, [t.x + t.w / 2, t.y + t.h / 2])), `tiles of ${r.name}`);
  }
  const room = new Map(scene.rooms.map((r) => [r.name, r]));
  for (const e of input.exits) {
    const x = scene.exits[e.id];
    assert.ok(x, `exit ${e.id} has a passage`);
    const p = scene.passages[x.passage];
    assert.ok(p.exits.includes(e.id));
    assert.deepEqual([p.a, p.b].sort(), [e.src, e.dst].sort(), `passage of ${e.id} joins its rooms`);
    assert.equal(x.forward, p.a === e.src && (p.b === e.dst));
  }
  for (const p of scene.passages) {
    assert.ok(!p.fallback, `passage ${p.id} was routed`);
    assert.ok(p.points.length >= 2 && p.length > 0);
    // orthogonal, inside the canvas, and never through a room (its own two only at the wall)
    for (let i = 1; i < p.points.length; i++) {
      const [x0, y0] = p.points[i - 1], [x1, y1] = p.points[i];
      assert.ok(x0 === x1 || y0 === y1, `passage ${p.id} is orthogonal`);
      for (let k = 0; k <= 20; k++) {
        const pt = [x0 + ((x1 - x0) * k) / 20, y0 + ((y1 - y0) * k) / 20];
        assert.ok(pt[0] > 0 && pt[0] < scene.width && pt[1] > 0 && pt[1] < scene.height, `passage ${p.id} inside the canvas`);
        for (const r of scene.rooms) assert.ok(!inside(r, pt, 0.5), `passage ${p.id} runs through room ${r.name}`);
      }
    }
    const first = p.points[0], last = p.points[p.points.length - 1];
    const onWall = (r, [x, y]) => x >= r.x && x <= r.x + r.w && y >= r.y && y <= r.y + r.h;
    assert.ok(onWall(room.get(p.a), first) && onWall(room.get(p.b), last), `passage ${p.id} ends on its rooms' walls`);
    for (const d of p.doors) {
      for (const r of scene.rooms) assert.ok(!onWall(r, [d.x, d.y]), `door ${d.id} is outside room ${r.name}`);
      const onPath = p.points.some((a, i) => {
        if (i === 0) return false;
        const b = p.points[i - 1];
        return d.x >= Math.min(a[0], b[0]) - 0.01 && d.x <= Math.max(a[0], b[0]) + 0.01
          && d.y >= Math.min(a[1], b[1]) - 0.01 && d.y <= Math.max(a[1], b[1]) + 0.01;
      });
      assert.ok(onPath, `door ${d.id} lies on its passage`);
    }
    assert.equal(p.ledge !== null, p.oneWay, `only a one-way passage has a ledge (${p.id})`);
  }
  // no two passages share a stretch of corridor (crossing at a right angle is allowed)
  const segs = scene.passages.flatMap((p) => p.points.slice(1).map((b, i) => ({ id: p.id, a: p.points[i], b })));
  for (const s of segs) {
    for (const t of segs) {
      if (s.id >= t.id) continue;
      const sv = s.a[0] === s.b[0], tv = t.a[0] === t.b[0];
      if (sv !== tv) continue;
      const [k, lo, hi] = sv ? [0, 1, 1] : [1, 0, 0];
      if (Math.abs(s.a[k] - t.a[k]) > 20) continue;
      const overlap = Math.min(Math.max(s.a[lo], s.b[hi]), Math.max(t.a[lo], t.b[hi])) - Math.max(Math.min(s.a[lo], s.b[hi]), Math.min(t.a[lo], t.b[hi]));
      assert.ok(overlap <= 0, `passages ${s.id} and ${t.id} overlap`);
    }
  }
  // a door keeps 30 px from every other corridor; its sign covers no other door, sign or corridor
  const doors = scene.passages.flatMap((p, i) => p.doors.map((d) => ({ d, i })));
  const gap = ([x, y], s) => Math.hypot(Math.max(Math.min(s.a[0], s.b[0]) - x, 0, x - Math.max(s.a[0], s.b[0])),
    Math.max(Math.min(s.a[1], s.b[1]) - y, 0, y - Math.max(s.a[1], s.b[1])));
  const hits = (p, q) => Math.abs(p.x - q.x) < (p.w + q.w) / 2 && Math.abs(p.y - q.y) < (p.h + q.h) / 2;
  const half = scene.passages[0].width / 2 + 4.5; // a corridor with its walls
  for (const { d, i } of doors) {
    assert.ok(d.sign.x - d.sign.w / 2 >= 0 && d.sign.x + d.sign.w / 2 <= scene.width && d.sign.y - d.sign.h / 2 >= 0
      && d.sign.y + d.sign.h / 2 <= scene.height, `the sign of ${d.id} is inside the canvas`);
    scene.passages.forEach((p, k) => {
      for (let j = 1; j < p.points.length; j++) {
        const s = { a: p.points[j - 1], b: p.points[j] };
        if (k !== i) assert.ok(gap([d.x, d.y], s) >= 30, `door ${d.id} is ${gap([d.x, d.y], s)} px from corridor ${p.id}`);
        const band = { x: (s.a[0] + s.b[0]) / 2, y: (s.a[1] + s.b[1]) / 2, w: Math.abs(s.a[0] - s.b[0]) + 2 * half, h: Math.abs(s.a[1] - s.b[1]) + 2 * half };
        if (k !== i) assert.ok(!hits(d.sign, band), `the sign of ${d.id} lies on corridor ${p.id}`);
      }
    });
    for (const o of doors) {
      if (o.d === d) continue;
      assert.ok(!hits(d.sign, { x: o.d.x, y: o.d.y, w: 28, h: 28 }), `the sign of ${d.id} lies on door ${o.d.id}`);
      assert.ok(!hits(d.sign, o.d.sign), `the signs of ${d.id} and ${o.d.id} overlap`);
    }
  }
  for (const it of scene.items) assert.ok(inside(room.get(it.room), [it.x, it.y], 6), `item ${it.id} lies inside ${it.room}`);
  for (const a of scene.actions) assert.ok(inside(room.get(a.room), [a.x, a.y], 6), `action ${a.id} stands inside ${a.room}`);
}

for (const name of ['one-key-two-doors', 'other-m-sector-3', 'the-manor', 'the-well']) {
  test(`buildScene ${name}: rooms, passages and doors`, () => {
    for (const set of ['levels-broken', 'levels']) {
      const input = inputOf(read(`${set}/${name}`));
      checkGeometry(buildScene(input), input);
    }
  });
}

const generated = readdirSync(new URL('../data/generated/', import.meta.url)).filter((f) => f.endsWith('.json')).sort()
  .map((f) => f.replace(/\.json$/, ''));

test('buildScene: every generated level, the largest has 9 rooms', () => {
  let most = 0;
  for (const name of generated) {
    const input = inputOf(read(`generated/${name}`));
    most = Math.max(most, input.rooms.length);
    checkGeometry(buildScene(input), input);
  }
  assert.equal(most, 9);
});

test('buildScene: a level of seven columns is folded and fits the stage without scrolling', () => {
  for (const set of ['levels-broken', 'levels']) {
    const scene = buildScene(inputOf(read(`${set}/other-m-sector-3`)));
    assert.ok(scene.width * 0.84 <= 900, `width ${scene.width}`); // MIN_SCALE; the stage is 922 px wide on a 1280 px page
    assert.ok(scene.height > scene.width / 4, `${scene.width} x ${scene.height}`);
  }
});

test('buildScene is deterministic and does not change its input', () => {
  const input = inputOf(read('levels-broken/the-manor'));
  const copy = structuredClone(input);
  const a = buildScene(input), b = buildScene(input);
  assert.deepEqual(a, b);
  assert.deepEqual(input, copy);
});

test('buildScene the-manor: ten corridors for eighteen exits, one-way drops, doors and the lever', () => {
  const input = inputOf(read('levels-broken/the-manor'));
  const scene = buildScene(input);
  assert.equal(scene.passages.length, 10);
  const of = (id) => scene.passages[scene.exits[id].passage];
  assert.equal(of('hall->kitchen'), of('kitchen->hall'), 'a merged two-way passage has one corridor');
  assert.equal(of('hall->kitchen').oneWay, false);
  assert.equal(of('hall->cellar'), of('cellar->hall'), 'a door and the way back through it are one corridor');
  assert.equal(of('attic->kitchen').oneWay, true);
  assert.equal(of('balcony->garden').oneWay, true);
  assert.deepEqual(scene.passages.filter((p) => p.oneWay).map((p) => p.id).sort(), ['attic->kitchen', 'balcony->garden']);
  const doors = scene.passages.flatMap((p) => p.doors);
  assert.deepEqual(doors.map((d) => [d.id, d.kind]).sort(), [
    ['balcony->garden', 'gate'], ['hall->cellar', 'door'], ['hall->study', 'door'], ['library->gallery', 'door']]);
  assert.equal(doors.find((d) => d.id === 'hall->study').needs, 'key');
  assert.equal(doors.find((d) => d.id === 'hall->study').icon, 'key');
  assert.deepEqual(scene.actions.map((a) => [a.id, a.room, a.kind]), [['pull_lever', 'study', 'lever']]);
  assert.equal(scene.rooms.find((r) => r.goal).name, 'garden');
  assert.equal(scene.rooms.find((r) => r.start).name, 'hall');
  // a door stands at the end of the room it is opened from
  const study = doors.find((d) => d.id === 'hall->study');
  const hall = scene.rooms.find((r) => r.name === 'hall'), st = scene.rooms.find((r) => r.name === 'study');
  const gap = (r, d) => Math.max(r.x - d.x, d.x - (r.x + r.w), r.y - d.y, d.y - (r.y + r.h));
  assert.ok(gap(hall, study) < gap(st, study), 'the study door is at the hall end');
});

test('corridorGroups: a passage both ways is one group; parallel exits stay apart', () => {
  const e = (id, src, dst, passage = null) => ({ id, src, dst, requires: 'true', passage, door: null });
  const groups = corridorGroups([
    e('a->b', 'a', 'b', 'a<->b'), e('a->b#2', 'a', 'b'), e('a->c', 'a', 'c'), e('b->a', 'b', 'a', 'a<->b'),
    e('c->a', 'c', 'a'), e('c->a#2', 'c', 'a'),
  ]);
  assert.deepEqual(groups.map((g) => g.exits.map((x) => x.id)), [['a->b', 'b->a'], ['a->b#2'], ['a->c', 'c->a'], ['c->a#2']]);
});

test('buildScene: parallel exits, a shared door and a self-loop', () => {
  const input = {
    layout: { a: [0, 0], b: [1, 0], c: [1, 1] }, rooms: ['a', 'b', 'c'], goalRoom: 'c', startRoom: 'a', inventory: ['red_key'],
    items: [{ id: 'a/blue_key#0', name: 'blue_key', room: 'a' }, { id: 'a/widget#0', name: 'widget', room: 'a' }],
    actions: [{ id: 'sing', room: 'b', requires: 'true', sets: [], consumes: [] },
      { id: 'press', room: 'b', requires: 'widget', sets: ['lit'], consumes: [] },
      { id: 'burn', room: 'b', requires: 'widget', sets: ['lit'], consumes: ['widget'] }],
    exits: [
      { id: 'a->a', src: 'a', dst: 'a', requires: 'true', passage: null, door: null },
      { id: 'a->b', src: 'a', dst: 'b', requires: 'red_key', passage: 'a<->b', door: 'a<->b' },
      { id: 'a->b#2', src: 'a', dst: 'b', requires: 'true', passage: null, door: null },
      { id: 'a->c', src: 'a', dst: 'c', requires: 'lit and not blue_key', passage: null, door: null },
      { id: 'b->a', src: 'b', dst: 'a', requires: 'red_key', passage: 'a<->b', door: 'a<->b' },
      { id: 'b->c', src: 'b', dst: 'c', requires: '<img src=x onerror=alert(1)>', passage: null, door: null },
    ],
  };
  const scene = buildScene(input);
  checkGeometry(scene, input);
  assert.equal(scene.passages.length, 5);
  const shared = scene.passages[scene.exits['a->b'].passage];
  assert.equal(shared.doors.length, 1, 'both directions of one door draw one door');
  assert.deepEqual(shared.doors[0].exits, ['a->b', 'b->a']);
  assert.notEqual(scene.exits['a->b#2'].passage, scene.exits['a->b'].passage);
  const doors = Object.fromEntries(scene.passages.flatMap((p) => p.doors).map((d) => [d.id, d]));
  assert.equal(doors['a->c'].kind, 'door', 'a requirement naming an item is a door');
  assert.equal(doors['b->c'].kind, 'door', 'an unreadable requirement is still a door');
  assert.equal(doors['b->c'].text, '<img src=x onerror=alert(1)>');
  // two kinds of key get two tints; an unknown item gets the generic icon
  const [blue, widget] = scene.items;
  assert.equal(blue.icon, 'key');
  assert.equal(widget.icon, 'pouch');
  assert.notEqual(doors['a->b'].tint, blue.tint);
  assert.deepEqual(scene.actions.map((a) => [a.id, a.kind]), [['sing', 'pedestal'], ['press', 'lever'], ['burn', 'pedestal']]);
});

test('iconKind: known item names, anything else is a pouch', () => {
  assert.deepEqual(['key', 'brass_key', 'rope', 'gem', 'lantern', 'widget'].map(iconKind), ['key', 'key', 'rope', 'gem', 'lantern', 'pouch']);
});

test('meets: the requirement language, for drawing only', () => {
  const has = (inv, flags = []) => ({ inv, flags });
  assert.equal(meets('true', has([])), true);
  assert.equal(meets('key', has([])), false);
  assert.equal(meets('key', has(['key'])), true);
  assert.equal(meets('gate_unlocked', has([], ['gate_unlocked'])), true);
  assert.equal(meets('key >= 2', has(['key'])), false);
  assert.equal(meets('key >= 2', has(['key', 'key'])), true);
  assert.equal(meets('a and (b or not c)', has(['a', 'c'])), false);
  assert.equal(meets('a and (b or not c)', has(['a'])), true);
  assert.equal(meets('<img>', has([])), null);
  assert.equal(meets('a b', has(['a', 'b'])), null);
});

test('pointAt walks a polyline by distance', () => {
  const pts = [[0, 0], [10, 0], [10, 20]];
  assert.deepEqual(pointAt(pts, 0), { x: 0, y: 0, angle: 0 });
  assert.deepEqual(pointAt(pts, 5), { x: 5, y: 0, angle: 0 });
  assert.deepEqual(pointAt(pts, 20), { x: 10, y: 10, angle: 90 });
  assert.deepEqual(pointAt(pts, 99), { x: 10, y: 20, angle: 90 });
});

// sceneState over the rows the page's own queries return, through Relate (WebAssembly).
async function session(path) {
  const engine = await nodeEngine();
  const graph = read(path);
  engine.load(graph);
  const items = engine.rows('Q_WEB_ITEMS');
  const scene = buildScene({
    layout: graph.layout, rooms: engine.rows('Q_PIC_ROOMS').map((r) => r.name), exits: engine.rows('Q_WEB_EXITS'), items,
    goalRoom: engine.rows('Q_PIC_GOAL')[0].room, actions: engine.rows('Q_WEB_ACTIONS'),
    inventory: engine.rows('Q_PIC_INVENTORY')[0].inventory, startRoom: engine.state(engine.startId()).room,
  });
  const s = { engine, scene, items, game: newGame(engine.startId()), checked: false, trapRooms: [] };
  s.view = () => sceneState(scene, {
    state: engine.state(s.game.current), moves: engine.moves(s.game.current), itemsLeft: itemsLeft(items, s.game),
    checked: s.checked, trapRooms: s.trapRooms,
  });
  s.play = (label) => {
    const move = engine.moves(s.game.current).find((m) => m.label === label);
    assert.ok(move, `move ${label}`);
    s.game = applyMove(s.game, move);
  };
  s.check = () => {
    s.trapRooms = engine.check().trapRooms;
    s.checked = true;
  };
  return s;
}
const looks = (view) => Object.fromEntries(view.doors.map((d) => [d.exit, d.look]));

test('sceneState one-key-two-doors: doors, the key and what can be clicked', async () => {
  const s = await session('levels-broken/one-key-two-doors');
  let v = s.view();
  assert.deepEqual(v.hero, { room: 'kitchen', stuck: false, won: false });
  assert.deepEqual(looks(v), { 'kitchen->cellar': 'locked', 'kitchen->garden': 'locked' });
  assert.deepEqual(v.items, [{ id: 'kitchen/key#0', visible: true }]);
  assert.deepEqual(v.clickable.map((c) => [c.target, c.move.label]), [['item:kitchen/key#0', 'take key in kitchen']]);
  assert.deepEqual(v.pockets, []);
  assert.deepEqual(v.trapRooms, []);
  assert.deepEqual(v.fatalTargets, []);

  s.play('take key in kitchen');
  v = s.view();
  assert.deepEqual(looks(v), { 'kitchen->cellar': 'unlockable', 'kitchen->garden': 'unlockable' });
  assert.deepEqual(v.items, [{ id: 'kitchen/key#0', visible: false }]);
  assert.deepEqual(v.pockets, [{ name: 'key', count: 1 }]);
  assert.deepEqual(v.clickable.map((c) => c.target), ['exit:kitchen->cellar', 'exit:kitchen->garden']);
  assert.deepEqual(v.fatalTargets, [], 'nothing is marked fatal before the check');

  s.play('open kitchen->cellar');
  v = s.view();
  assert.deepEqual(looks(v), { 'kitchen->cellar': 'open', 'kitchen->garden': 'locked' });
  assert.deepEqual(v.hero, { room: 'cellar', stuck: false, won: false }, 'not stuck before the check');
  assert.deepEqual(v.flags, ['open:kitchen->cellar']);
  assert.deepEqual(v.clickable.map((c) => c.target), ['exit:cellar->kitchen']);

  s.check();
  v = s.view();
  assert.deepEqual(v.hero, { room: 'cellar', stuck: true, won: false });
  assert.deepEqual(v.trapRooms, ['cellar']);
  // being stuck changes the hero and nothing else: no door or corridor is judged by the page
  assert.deepEqual(v.doors, [{ exit: 'kitchen->cellar', look: 'open' }, { exit: 'kitchen->garden', look: 'locked' }]);
  assert.deepEqual(Object.keys(v).sort(), ['clickable', 'doors', 'fatalTargets', 'flags', 'hero', 'items', 'levers', 'pockets', 'trapRooms']);
});

test('sceneState: fatalTargets are the targets of the moves with fatal = true, after the check', async () => {
  const s = await session('levels-broken/one-key-two-doors');
  s.play('take key in kitchen');
  s.check();
  const v = s.view();
  const moves = s.engine.moves(s.game.current);
  assert.deepEqual(moves.filter((m) => m.fatal === true).map((m) => m.label), ['open kitchen->cellar']);
  assert.deepEqual(v.fatalTargets, ['exit:kitchen->cellar']);
  assert.deepEqual(v.hero, { room: 'kitchen', stuck: false, won: false });
  s.play('open kitchen->garden');
  assert.deepEqual(s.view().hero, { room: 'garden', stuck: false, won: true });
});

test('sceneState the-manor: the lever raises the gate; the trap rooms come from the check', async () => {
  const s = await session('levels/the-manor');
  let v = s.view();
  assert.deepEqual(v.doors.find((d) => d.exit === 'balcony->garden'), { exit: 'balcony->garden', look: 'gate', raised: false });
  assert.deepEqual(v.levers, [{ id: 'pull_lever', on: false }]);
  for (const label of ['take key in hall', 'open hall->study']) s.play(label);
  v = s.view();
  assert.deepEqual(v.clickable.map((c) => c.target).sort(), ['action:pull_lever', 'exit:study->hall']);
  s.play('do pull_lever');
  v = s.view();
  assert.equal(v.doors.find((d) => d.exit === 'balcony->garden').raised, true);
  assert.deepEqual(v.levers, [{ id: 'pull_lever', on: true }]);
  assert.deepEqual(v.flags.sort(), ['gate_unlocked', 'open:hall->study']);
  s.check();
  assert.deepEqual(s.view().trapRooms, s.trapRooms);
});

test('sceneState: a move the scene does not know is not clickable, and nothing else breaks', () => {
  const scene = buildScene({
    layout: { a: [0, 0], b: [1, 0] }, rooms: ['a', 'b'], goalRoom: 'b', startRoom: 'a', items: [], actions: [],
    exits: [{ id: 'a->b', src: 'a', dst: 'b', requires: '<b>', passage: null, door: null }],
  });
  const state = { id: 0, room: 'a', inv: ['widget', 'widget'], flags: ['odd flag'], goal: false, winnable: null };
  const moves = [{ dst: 1, kind: 'go', label: 'go a->b', ref: 'a->b', fatal: false }, { dst: 2, kind: 'do', label: 'do x', ref: 'x', fatal: true }];
  const v = sceneState(scene, { state, moves, itemsLeft: [], checked: true, trapRooms: ['a'] });
  assert.deepEqual(v.clickable.map((c) => c.target), ['exit:a->b']);
  assert.deepEqual(v.doors, [{ exit: 'a->b', look: 'unlockable' }], 'an unreadable requirement follows the offered moves');
  assert.deepEqual(v.pockets, [{ name: 'widget', count: 2 }]);
  assert.deepEqual(v.flags, ['odd flag']);
  assert.deepEqual(v.fatalTargets, []);
  const before = sceneState(scene, { state, moves, itemsLeft: [], checked: false, trapRooms: ['a'] });
  assert.deepEqual([before.hero.stuck, before.trapRooms, before.fatalTargets], [false, [], []]);
});

// Requirement shapes the shipped levels do not use.
const exit = (id, src, dst, over = {}) => ({ id, src, dst, requires: 'true', passage: null, door: null, consumes: [], ...over });
const tiny = (exits, items = []) => buildScene({ layout: { a: [0, 0], b: [1, 0], c: [1, 1] }, rooms: ['a', 'b', 'c'], goalRoom: 'c', startRoom: 'a',
  items, actions: [], inventory: ['key', 'lantern'], exits });
const at = (room, inv = [], flags = []) => ({ id: 0, room, inv, flags, goal: false, winnable: true });
const go = (ref) => ({ dst: 1, kind: 'go', label: `go ${ref}`, ref, fatal: false });
const doorOf = (scene, id) => scene.passages.flatMap((p) => p.doors).find((d) => d.id === id);

test('buildScene: an exit that only spends an item still has a door', () => {
  const scene = tiny([exit('a->b', 'a', 'b', { door: 'a->b', consumes: ['key'] }), exit('a->c', 'a', 'c', { door: 'vault' }), exit('b->c', 'b', 'c')]);
  const d = doorOf(scene, 'a->b');
  assert.ok(d, 'a door for consumes without requires');
  assert.deepEqual([d.kind, d.icon, d.needs, d.label], ['door', 'key', 'key', null]);
  assert.ok(doorOf(scene, 'a->c'), 'a door for a door name alone');
  assert.deepEqual([doorOf(scene, 'a->c').icon, doorOf(scene, 'a->c').label, doorOf(scene, 'a->c').needs], [null, null, '']);
  assert.equal(doorOf(scene, 'b->c'), undefined, 'nothing needed, nothing spent: an open arch');
});

test('sceneState: a door is unlockable only when Relate offers the move through it', () => {
  const scene = tiny([exit('a->b', 'a', 'b', { requires: 'key', door: 'a->b', consumes: ['key'] }), exit('b->c', 'b', 'c', { requires: 'lantern' })]);
  const look = (state, moves) => Object.fromEntries(sceneState(scene, { state, moves, itemsLeft: [], checked: false, trapRooms: [] }).doors.map((d) => [d.exit, d.look]));
  // the key is held, but the level wants more than the requirement text says: no move, no "unlockable"
  assert.deepEqual(look(at('a', ['key', 'lantern']), []), { 'a->b': 'locked', 'b->c': 'locked' });
  assert.deepEqual(look(at('a', ['key']), [go('a->b')]), { 'a->b': 'unlockable', 'b->c': 'locked' });
  // a door somewhere else stays neutral whatever is in the pockets
  assert.deepEqual(look(at('c', ['key', 'lantern']), []), { 'a->b': 'locked', 'b->c': 'locked' });
  assert.deepEqual(look(at('b', [], ['open:a->b']), [go('b->c')]), { 'a->b': 'open', 'b->c': 'unlockable' });
});

test('sceneState: a gate out of the hero\'s room follows the moves; elsewhere it follows its flag', () => {
  const scene = tiny([exit('a->b', 'a', 'b', { requires: 'power' })]);
  const gate = (state, moves) => sceneState(scene, { state, moves, itemsLeft: [], checked: false, trapRooms: [] }).doors[0];
  assert.deepEqual(gate(at('a', [], ['power']), []), { exit: 'a->b', look: 'gate', raised: false });
  assert.deepEqual(gate(at('a', [], ['power']), [go('a->b')]), { exit: 'a->b', look: 'gate', raised: true });
  assert.deepEqual(gate(at('c', [], ['power']), []), { exit: 'a->b', look: 'gate', raised: true });
  assert.deepEqual(gate(at('c'), []), { exit: 'a->b', look: 'gate', raised: false });
});

test('buildScene: the sign shows an icon only for a plain requirement, else the requirement as written', () => {
  const scene = tiny([
    exit('a->b', 'a', 'b', { requires: 'key >= 2' }), exit('a->c', 'a', 'c', { requires: 'not lantern' }),
    exit('b->c', 'b', 'c', { requires: 'key or lantern' }), exit('c->a', 'c', 'a', { requires: 'lantern' }),
    exit('c->b', 'c', 'b', { requires: 'power' }),
  ]);
  const show = (id) => { const d = doorOf(scene, id); return [d.kind, d.icon, d.count, d.label, d.needs]; };
  assert.deepEqual(show('a->b'), ['door', 'key', 2, null, 'key ×2']);
  assert.deepEqual(show('a->c'), ['door', null, 1, 'not lantern', 'not lantern']);
  assert.deepEqual(show('b->c'), ['door', null, 1, 'key or lantern', 'key or lantern']);
  assert.deepEqual(show('c->a'), ['door', 'lantern', 1, null, 'lantern']);
  assert.deepEqual(show('c->b'), ['gate', null, 1, null, 'power']);
});
