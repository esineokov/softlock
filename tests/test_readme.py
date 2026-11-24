import pathlib
import re

from softlock import checks, store

ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_readme_template_and_real_queries():
    t = (ROOT / "README.md").read_text(encoding="utf-8")
    for h in ["## Use case", "## How it uses Relate", "## Setup and run", "## Where the data lives",
              "## Measured result", "## Limits", "## Prior work", "## AI and third-party disclosure"]:
        assert h in t
    norm = lambda s: re.sub(r"\s+", " ", s).strip()  # noqa: E731
    for q in (store.MARK_WINNABLE_SEED, store.MARK_WINNABLE_STEP, checks.Q_TRAPS, checks.Q_FATAL_MOVES, checks.Q_REASON,
              checks.Q_REASON_CHANGED):
        assert norm(q) in norm(t)
    assert "finds all softlocks" not in t.lower()
    assert not re.search(r"\bproves?\b", t, re.IGNORECASE)
