// Example questions for "Ask the graph", and what the page has to know about the text of a question.
// Any other question can be typed. A path or a state in the answer is shown on the graph; so are the
// numbers of a column named `state` or `states`, read as state ids.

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
MATCH p = ANY SHORTEST (:State {start: true})-[:MOVE]->*(a)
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

// The same text with comments and the inside of quotes blanked out, so that a word found in it is a word
// of the question itself.
export function skeleton(text) {
  return text.replace(/\/\/[^\n]*|\/\*[^]*?\*\/|'(?:\\[^]|[^'\\])*'|"(?:\\[^]|[^"\\])*"|`[^`]*`/g,
    (m) => (m[0] === '/' ? ' '.repeat(m.length) : m[0] + ' '.repeat(m.length - 2) + m[0]));
}

// The names of the columns a question asks for, in its own order: the items of its last RETURN outside
// brackets, each by its alias or by its text.
function returned(text) {
  const bare = skeleton(text);
  const depth = [];
  let d = 0;
  for (const ch of bare) {
    if ('([{'.includes(ch)) d++;
    depth.push(d);
    if (')]}'.includes(ch)) d--;
  }
  const outside = (re, from = 0) => [...bare.matchAll(re)].filter((m) => m.index >= from && depth[m.index] === 0);
  const last = outside(/\bRETURN(?:\s+DISTINCT)?\b/gi).at(-1);
  if (!last) return [];
  const from = last.index + last[0].length;
  const to = outside(/\b(?:ORDER\s+BY|SKIP|OFFSET|LIMIT|UNION)\b|;/gi, from)[0]?.index ?? text.length;
  const cuts = [from - 1, ...outside(/,/g, from).map((m) => m.index).filter((i) => i < to), to];
  return cuts.slice(1).map((end, i) => {
    const item = text.slice(cuts[i] + 1, end).trim();
    const alias = /\sAS\s+(`[^`]+`|\w+)$/i.exec(item)?.[1] ?? item;
    return alias.replaceAll('`', '').replace(/\s+/g, '');
  });
}

// Relate returns a row as an object with sorted names: put the columns back in the order of RETURN.
export function inAskedOrder(columns, query) {
  const names = returned(query);
  const at = (name) => {
    const i = names.indexOf(name.replace(/\s+/g, ''));
    return i < 0 ? names.length : i;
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
