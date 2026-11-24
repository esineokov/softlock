# Questions an agent can answer from the graph

`examples/mcp.json` starts the Relate MCP server in read-only mode on the committed store of
`levels-broken/one-key-two-doors` (kitchen with one key, a cellar door and a garden door that
each spend it). The agent gets two tools, `get_schema` and `read_cypher`; it cannot write.

Each question below is answered by one plain Cypher query that the agent sends through
`read_cypher`. The rows shown are what the store returns. A test runs every query on the
committed store and compares the result with exactly these rows.

## Why is this a trap?

A trap is a reachable state from which the goal can no longer be reached. This lists, for each
trap state, the exits in its room that need an item it is not carrying and whose door is not
already open in that state.

```cypher
MATCH (s:State) WHERE s.winnable IS NULL
MATCH (:Room {name: s.room})-[:HAS_EXIT]->(x:Exit)-[:NEEDS]->(k:ItemKind)
WHERE NOT k.name IN s.inv
  AND NOT (x.door IS NOT NULL AND ('open:' + x.door) IN s.flags)
RETURN s.id AS trap_state, s.room AS room, s.inv AS carrying, x.id AS blocked_exit, k.name AS missing
ORDER BY trap_state, blocked_exit
```

```
trap_state=4  room=kitchen  carrying=[]  blocked_exit=kitchen->garden  missing=key
```

State 4 has the flag `open:kitchen->cellar` (that door was already opened), so only the garden
door still blocks it. The other trap, state 2 (in the cellar), has no blocked exit in its room: its
only exit leads back to the kitchen, that is, to state 4. So the query returns one row for the two
trap states, and the trap in the cellar is explained by its way out.

## Which move is fatal?

A fatal move leads from a state that can still win to a trap state.

```cypher
MATCH (a:State)-[m:MOVE]->(b:State)
WHERE a.winnable = true AND b.winnable IS NULL
RETURN a.id AS src, b.id AS dst, m.label AS label
ORDER BY src, label
```

```
src=1  dst=2  label=open kitchen->cellar
```

## What else needs the spent item?

For each fatal move, the items it spends and the exits or actions on a winning path that still
need them (doors already opened are skipped).

```cypher
MATCH (a:State)-[m:MOVE]->(b:State)
WHERE a.winnable = true AND b.winnable IS NULL
UNWIND m.consumed AS lost
MATCH (x)-[:NEEDS]->(:ItemKind {name: lost})
WHERE (x:Exit OR x:Action) AND x.id <> m.ref
  AND NOT (x:Exit AND x.door IS NOT NULL AND ('open:' + x.door) IN a.flags)
  AND EXISTS { MATCH (:State {winnable: true})-[w:MOVE {ref: x.id}]->(:State {winnable: true}) }
RETURN DISTINCT m.label AS fatal_move, lost AS spent_item, x.id AS also_needs_it
ORDER BY fatal_move, also_needs_it
```

```
fatal_move=open kitchen->cellar  spent_item=key  also_needs_it=kitchen->garden
```

## How many states are still winnable?

```cypher
MATCH (s:State)
RETURN count(s) AS states, sum(CASE WHEN s.winnable = true THEN 1 ELSE 0 END) AS winnable
```

```
states=5  winnable=3
```

The other 2 states are the two traps, states 2 and 4, discussed in the first question.
