"""`softlock query`: one Cypher question to the graph of a level, answered as text."""

from __future__ import annotations

from typing import Any

import relate

from softlock.checks import Q_FATAL_PATHS

FATAL = Q_FATAL_PATHS.split("\nRETURN")[0]

# Printed when no question is given; a test runs each of them.
EXAMPLES: tuple[tuple[str, str], ...] = (
    ("Which move is fatal?", f"{FATAL}\nRETURN DISTINCT m.label AS fatal_move"),
    ("How does the player get there?",
     f"{FATAL}\nMATCH p = ANY SHORTEST (:State {{start: true}})-[:MOVE]->*(a)\nRETURN m.label AS fatal_move, p AS way_to_it"),
    ("Where can a stuck player still walk?",
     f"{FATAL}\nMATCH ANY SHORTEST (b)-[:MOVE]->*(t:State)\nRETURN m.label AS fatal_move, count(DISTINCT t.room) AS rooms"),
    ("What do stuck players still carry, and what asks for it?",
     "MATCH (t:State)-[:HOLDS]->(k:ItemKind)<-[n:NEEDS]-(x)\n"
     "WHERE (x:Exit OR x:Action) AND t.winnable IS NULL AND n.negated = false\n"
     "  AND NOT EXISTS { MATCH (t)-[:OPENED]->(x) }\n"
     "  AND (x:Exit OR EXISTS { MATCH (x)-[:SETS]->(f:Flag) WHERE NOT EXISTS { MATCH (t)-[:HAS]->(f) } })\n"
     "WITH k.name AS item, x.id AS asker, t ORDER BY asker\n"
     "RETURN item, collect(DISTINCT asker) AS asked_for_by, count(DISTINCT t) AS trap_states ORDER BY item"),
)


def text(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, relate.Path):
        steps = [text(r) for r in value.relationships]
        return " -> ".join(steps) if steps else text(value.nodes[0])
    if isinstance(value, relate.Relationship):
        return str(value.properties.get("label", value.type))
    if isinstance(value, relate.Node):
        p = value.properties
        if "State" in value.labels:
            return f"state {p['id']} ({p['room']})"
        return f"{'/'.join(value.labels)} {p.get('name', p.get('id', value.id))}"
    if isinstance(value, (list, tuple)):
        return ", ".join(map(text, value)) if value else "-"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def answer(db: relate.Connection, cypher: str) -> str:
    """The rows, one `column: value` line per column, then how many there were."""
    rows = db.execute(cypher).fetchall()
    blocks = ["\n".join(f"{name}: {text(row[name])}" for name in row.keys()) for row in rows]
    count = f"{len(rows)} row{'' if len(rows) == 1 else 's'}"
    return "\n\n".join([*blocks, count]) if any("\n" in b for b in blocks) else "\n".join([*blocks, count])
