// The first level's map while Relate is still loading: the same rows the page's queries return,
// read straight from the exported graph. Only for the first picture, which nobody can play yet;
// as soon as Relate runs, the page draws the level again from its query rows. A test compares
// these rows with the queries' rows for every shipped level.

const by = (key) => (a, b) => (a[key] < b[key] ? -1 : a[key] > b[key] ? 1 : 0);

export function previewRows(graph) {
  const node = new Map(graph.nodes.map((n) => [n.i, n]));
  const isA = (i, label) => node.get(i)?.l.includes(label) === true;
  const props = (i) => node.get(i).p;
  const all = (label) => graph.nodes.filter((n) => n.l.includes(label));
  const ends = (type, from) => graph.rels.filter((r) => r.t === type && r.a === from).map((r) => r.b);

  const exits = [];
  for (const r of graph.rels) {
    if (r.t !== 'HAS_EXIT' || !isA(r.a, 'Room') || !isA(r.b, 'Exit')) continue;
    const x = props(r.b);
    for (const to of ends('LEADS_TO', r.b)) {
      exits.push({
        id: x.id, src: props(r.a).name, dst: props(to).name, requires: x.requires, passage: x.passage ?? null, door: x.door ?? null,
        consumes: ends('CONSUMES', r.b).map((i) => props(i).name),
      });
    }
  }
  const items = [];
  for (const r of graph.rels) {
    if (r.t === 'LIES_IN' && isA(r.a, 'Item')) items.push({ id: props(r.a).id, name: props(r.a).name, room: props(r.b).name });
  }
  const actions = [];
  for (const r of graph.rels) {
    if (r.t !== 'IN_ROOM' || !isA(r.a, 'Action')) continue;
    const x = props(r.a);
    actions.push({
      id: x.id, room: props(r.b).name, requires: x.requires,
      sets: ends('SETS', r.a).map((i) => props(i).name), consumes: ends('CONSUMES', r.a).map((i) => props(i).name),
    });
  }
  const goal = graph.rels.find((r) => r.t === 'IN_ROOM' && isA(r.a, 'Goal'));
  const start = all('State').find((n) => n.p.start === true)?.p;
  return {
    rooms: all('Room').map((n) => n.p.name).sort(),
    exits: exits.sort(by('id')),
    items: items.sort((a, b) => by('room')(a, b) || by('id')(a, b)),
    actions: actions.sort(by('id')),
    goalRoom: goal ? props(goal.b).name : null,
    inventory: all('Level')[0]?.p.inventory ?? [],
    start: { room: start.room, inv: start.inv ?? [], flags: start.flags ?? [], goal: start.goal === true, winnable: null },
  };
}
