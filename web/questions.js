// Example questions for "Ask the graph". Any other question can be typed on the page. A path or a state
// in the answer is shown on the graph; so is a column named `state` (a state id) or `states` (a list of them).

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
    text: 'How does the player get there?',
    query: `${FATAL}
MATCH p = ANY SHORTEST (:State {start: true})-[:MOVE]->*(b)
RETURN m.label AS fatal_move, p`,
  },
  {
    text: 'Where can a stuck player still walk?',
    query: `${FATAL}
MATCH ANY SHORTEST (b)-[:MOVE]->*(t:State)
RETURN m.label AS fatal_move, count(DISTINCT t.room) AS rooms, collect(DISTINCT t) AS situations`,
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
  const at = (name) => {
    const word = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const found = new RegExp(`\\bAS\\s+${word}(?!\\w)`, 'i').exec(asked) ?? new RegExp(`(?<![\\w.])${word}(?!\\w)`).exec(asked);
    return found ? found.index : asked.length;
  };
  return [...columns].sort((a, b) => at(a) - at(b));
}

// A query in parts, [text, kind]: 'safe' for "there is a path to the goal", 'doom' for "there is none",
// 'more' for a pattern added to the definition of a fatal move.
export function queryParts(text) {
  const added = text.startsWith(`${FATAL}\n`) ? text.slice(FATAL.length) : '';
  return [...conditions(added === '' ? text : FATAL),
    ...added.split(/^(MATCH .*)$/m).filter((part) => part !== '').map((part) => [part, part.startsWith('MATCH ') ? 'more' : null])];
}

function conditions(text) {
  return text.split(/((?:NOT )?EXISTS \{[^]*?\}\) \}|a[.]winnable = true|b[.]winnable IS NULL)/).filter((part) => part !== '')
    .map((part) => [part, /^NOT EXISTS|IS NULL$/.test(part) ? 'doom' : /^EXISTS|= true$/.test(part) ? 'safe' : null]);
}
