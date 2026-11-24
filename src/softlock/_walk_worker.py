"""Child process for `softlock solve`: the pooled walkthrough query, in a process that can be killed.

Usage: python -m softlock._walk_worker LEVEL K

Loads the level, expands it, builds its own store in memory (no files, nothing to lock or
corrupt if it is killed), runs walkthroughs(db, k) and prints exactly one JSON line on stdout:
{"walks": [[label, ...], ...]} with exit code 0, or {"error": "<short reason>"} with exit code 1.
"""

from __future__ import annotations

import json
import os
import sys

os.environ.setdefault("DO_NOT_TRACK", "1")
os.environ.setdefault("RELATE_TELEMETRY", "0")


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    try:
        from softlock.checks import walkthroughs
        from softlock.expand import DEFAULT_MAX_STATES, expand
        from softlock.model import load_level
        from softlock.store import build_store

        if len(args) != 2:
            raise ValueError("usage: python -m softlock._walk_worker LEVEL K")
        level = load_level(args[0])
        db = build_store(level, expand(level, DEFAULT_MAX_STATES), ":memory:", DEFAULT_MAX_STATES)
        try:
            walks = walkthroughs(db, int(args[1]))
        finally:
            db.close()
    except Exception as e:  # reported to the parent as data, never as a traceback
        print(json.dumps({"error": str(e) or type(e).__name__}), flush=True)
        return 1
    print(json.dumps({"walks": [list(w) for w in walks]}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
