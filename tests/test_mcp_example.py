import json
import pathlib
import re

from softlock.store import open_store

ROOT = pathlib.Path(__file__).resolve().parent.parent
STORE = "stores/levels-broken/one-key-two-doors"


def _cypher_blocks() -> list[str]:
    text = (ROOT / "docs" / "agent-questions.md").read_text(encoding="utf-8")
    return re.findall(r"```cypher\n(.*?)```", text, re.DOTALL)


def test_mcp_config_is_read_only_and_points_at_committed_store():
    cfg = json.loads((ROOT / "examples" / "mcp.json").read_text(encoding="utf-8"))
    server = cfg["mcpServers"]["softlock-level"]
    assert server["command"] == "relate"
    assert server["args"] == ["serve", "--mcp", "stdio", "--database", STORE, "--read-only"]
    assert (ROOT / STORE / "manifest.json").is_file()


EXPECTED_ROWS = [
    [{"trap_state": 4, "room": "kitchen", "carrying": [], "blocked_exit": "kitchen->garden",
      "missing": "key"}],
    [{"src": 1, "dst": 2, "label": "open kitchen->cellar"}],
    [{"fatal_move": "open kitchen->cellar", "spent_item": "key", "also_needs_it": "kitchen->garden"}],
    [{"states": 5, "winnable": 3}],
]


def test_each_documented_question_returns_the_documented_rows():
    blocks = _cypher_blocks()
    assert len(blocks) == len(EXPECTED_ROWS)
    db = open_store(ROOT / STORE)
    try:
        for q, expected in zip(blocks, EXPECTED_ROWS):
            assert [dict(r) for r in db.execute(q).fetchall()] == expected, q
    finally:
        db.close()
