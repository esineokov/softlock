"""Reads the room table of Zork I out of its published source and prints it as JSON.

    python bench/zork_rooms.py path/to/1dungeon.zil > tests/data/zork1-rooms.json

The file is `1dungeon.zil` of https://github.com/historicalsource/zork1 (MIT, Copyright (c) 2025
Microsoft; the licence is kept in tests/data/zork1-LICENSE.txt). Only names, exits, conditions and line
numbers are taken, no text of the game. `tests/test_zork.py` compares the Zork levels with this table.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

COMMIT = "97b7b3d68c075dd9af7da499c3e9690ada3471fd"
TOKEN = re.compile(r';?"(?:\\.|[^"\\])*"|;?[<(]|[>)]|;?[^\s<>()";]+')


def _tokens(text: str) -> list[tuple[str, int]]:
    return [(m[0], text.count("\n", 0, m.start()) + 1) for m in TOKEN.finditer(text)]


def _skip(tokens: list[tuple[str, int]], i: int) -> int:
    """The index after the form that starts at `i`."""
    if tokens[i][0].lstrip(";") not in ("<", "("):
        return i + 1
    depth = 0
    while True:
        t = tokens[i][0].lstrip(";")
        depth += (t in ("<", "(")) - (t in (">", ")"))
        i += 1
        if depth == 0:
            return i


def rooms(text: str) -> dict[str, dict]:
    tokens = _tokens(text)
    out: dict[str, dict] = {}
    for i, (t, line) in enumerate(tokens):
        if t != "<" or tokens[i + 1][0] != "ROOM":
            continue
        end, name = _skip(tokens, i), tokens[i + 2][0]
        room: dict = {"line": line, "name": "", "exits": []}
        j = i + 3
        while j < end - 1:
            k = _skip(tokens, j)
            if tokens[j][0] == "(":  # a leading `;` is a comment and is not a property
                words = [w for w, _ in tokens[j + 1 : k - 1] if not w.startswith(";")]
                if words[0] == "DESC":
                    room["name"] = words[1].strip('"')
                elif len(words) > 2 and words[1] == "TO":
                    condition = words[words.index("IF") + 1 :] if "IF" in words else []
                    if "ELSE" in condition:
                        condition = condition[: condition.index("ELSE")]
                    room["exits"].append([words[0], words[2], " ".join(condition)])
                elif len(words) > 2 and words[1] == "PER":
                    room["exits"].append([words[0], None, f"PER {words[2]}"])
            j = k
        out[name] = room
    return out


def main() -> None:
    table = rooms(Path(sys.argv[1]).read_text(encoding="latin-1"))
    lines = [f' {json.dumps(name)}: {json.dumps(room)}' for name, room in table.items()]
    head = json.dumps({"source": f"https://github.com/historicalsource/zork1/blob/{COMMIT}/1dungeon.zil",
                       "license": "MIT, Copyright (c) 2025 Microsoft; see zork1-LICENSE.txt"})
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    print(f'{{"from": {head},\n"rooms": {{\n' + ",\n".join(lines) + "\n}}")


if __name__ == "__main__":
    main()
