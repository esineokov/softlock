from pathlib import Path

import pytest

from softlock.expand import expand
from softlock.model import load_level
from softlock.picture import render_html
from softlock.store import build_store

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("name", ["one-key-two-doors", "the-manor", "the-well"])
def test_picture_unchanged(name):
    level = load_level(ROOT / "levels-broken" / f"{name}.yaml")
    db = build_store(level, expand(level, 20000), ":memory:", 20000)
    try:
        text = render_html(db)
    finally:
        db.close()
    golden = (ROOT / "tests" / "data" / "picture" / f"{name}.html").read_text(encoding="utf-8")
    assert text == golden
