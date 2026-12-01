// Example questions for "Ask the graph". Any other question can be typed on the page; a column named
// `state` (a state id) or `states` (a list of them, in order) is shown on the graph.
export const QUESTIONS = Object.freeze([
  {
    text: 'How far can a stuck player still walk?',
    query: `MATCH (a:State {winnable: true})-[m:MOVE]->(b:State) WHERE b.winnable IS NULL
MATCH ANY SHORTEST (b)-[:MOVE]->*(t:State)
RETURN m.label AS fatal_move, count(t) AS situations,
       count(DISTINCT t.room) AS rooms, collect(t.id) AS state`,
  },
  {
    text: 'The shortest way into a trap',
    query: `MATCH p = ANY SHORTEST (:State {start: true})-[:MOVE]->*(t:State)
WHERE t.winnable IS NULL
RETURN [m IN relationships(p) | m.label] AS way, [n IN nodes(p) | n.id] AS states
ORDER BY size(way) LIMIT 1`,
  },
  {
    text: 'Where is the last chance to win?',
    query: `MATCH (a:State {winnable: true})-[m:MOVE]->(b:State) WHERE b.winnable IS NULL
RETURN DISTINCT a.room AS room, m.label AS wrong_move, a.id AS state`,
  },
  {
    text: 'What does each door need?',
    query: `MATCH (x:Exit)-[n:NEEDS]->(what)
RETURN x.id AS exit, what.name AS needs, coalesce(n.negated, false) AS must_be_absent
ORDER BY exit, needs`,
  },
]);
