// Example questions for "Ask the graph". Any other question can be typed on the page; a column named
// `state` (a state id) or `states` (a list of them, in order) is shown on the graph.

// What a fatal move is: the first lines of Q_FATAL_PATHS. Every question about traps starts from them.
const FATAL = `MATCH (a:State)-[m:MOVE]->(b:State)
WHERE EXISTS { MATCH ANY SHORTEST (a)-[:MOVE]->*(:State {goal: true}) }
  AND NOT EXISTS { MATCH ANY SHORTEST (b)-[:MOVE]->*(:State {goal: true}) }`;

export const QUESTIONS = Object.freeze([
  {
    text: 'Which move is fatal?',
    query: `${FATAL}
RETURN m.label AS fatal_move`,
  },
  {
    text: 'Where can a stuck player still walk?',
    query: `${FATAL}
MATCH ANY SHORTEST (b)-[:MOVE]->*(t:State)
RETURN m.label AS fatal_move, count(t) AS situations, count(DISTINCT t.room) AS rooms, collect(t.id) AS state`,
  },
  {
    text: 'The shortest way into a trap',
    query: `MATCH p = ANY SHORTEST (:State {start: true})-[:MOVE]->*(t:State)
WHERE NOT EXISTS { MATCH ANY SHORTEST (t)-[:MOVE]->*(:State {goal: true}) }
RETURN [m IN relationships(p) | m.label] AS way, [n IN nodes(p) | n.id] AS states
ORDER BY size(way) LIMIT 1`,
  },
  {
    text: 'What does each door need?',
    query: `MATCH (x:Exit)-[n:NEEDS]->(what)
RETURN x.id AS exit, what.name AS needs, coalesce(n.negated, false) AS must_be_absent
ORDER BY exit, needs`,
  },
]);

// Relate returns a row as an object with sorted names: put the columns back in the order of RETURN.
export function inAskedOrder(columns, query) {
  const asked = query.slice(query.toUpperCase().lastIndexOf('RETURN'));
  const at = (name) => Math.max(asked.lastIndexOf(` AS ${name}`), asked.indexOf(name));
  return [...columns].sort((a, b) => at(a) - at(b));
}

// A query in parts, [text, kind]: 'safe' for "there is a path to the goal", 'doom' for "there is none".
export function queryParts(text) {
  return text.split(/((?:NOT )?EXISTS \{[^]*?\}\) \}|a[.]winnable = true|b[.]winnable IS NULL)/).filter((part) => part !== '')
    .map((part) => [part, /^NOT EXISTS|IS NULL$/.test(part) ? 'doom' : /^EXISTS|= true$/.test(part) ? 'safe' : null]);
}
