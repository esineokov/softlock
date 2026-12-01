import pathlib
import re

from softlock import checks, store
from softlock.expand import expand
from softlock.model import load_level

ROOT = pathlib.Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
PAGES = [README, *sorted((ROOT / "docs").glob("*.md"))]
QUERIES = (store.MARK_WINNABLE_SEED, store.MARK_WINNABLE_STEP, checks.Q_TRAPS, checks.Q_FATAL_MOVES,
           checks.Q_REASON, checks.Q_REASON_CHANGED)


def _text(page: pathlib.Path) -> str:
    return page.read_text(encoding="utf-8")


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _anchors(page: pathlib.Path) -> set[str]:
    without_code = re.sub(r"^```.*?^```", "", _text(page), flags=re.DOTALL | re.MULTILINE)
    heads = re.findall(r"^#+ (.+)$", without_code, flags=re.MULTILINE)
    return {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in heads}


def test_readme_template_and_length():
    t = _text(README)
    for h in ["## Use case", "## How it uses Relate", "## Setup and run", "## Where the data lives",
              "## Measured result", "## Limits", "## Prior work", "## AI and third-party disclosure"]:
        assert h in t
    assert len(t.splitlines()) <= 250


def test_documented_queries_are_the_real_ones():
    reference = _norm(_text(ROOT / "docs" / "relate.md"))
    for q in QUERIES:
        assert _norm(q) in reference
    shown = re.findall(r"```cypher\n(.*?)```", _text(README), re.DOTALL)
    assert shown
    for block in shown:
        assert _norm(block) in {_norm(q) for q in QUERIES}


def test_no_overclaiming_in_readme_or_docs():
    for page in PAGES:
        t = _text(page)
        assert "finds all softlocks" not in t.lower(), page
        assert not re.search(r"\bproves?\b", t, re.IGNORECASE), page


def test_relative_links_and_anchors_resolve():
    for page in PAGES:
        for target in re.findall(r"\]\(([^)\s]+)\)", _text(page)):
            if re.match(r"https?:", target):
                continue
            path, _, anchor = target.partition("#")
            dest = (page.parent / path).resolve() if path else page
            assert dest.exists(), f"{page.name}: {target}"
            if anchor:
                assert anchor in _anchors(dest), f"{page.name}: {target}"


# One level that uses every node label and every kind of relationship a store can hold.
EVERYTHING = """
name: everything
start: a
goal: {room: b, requires: gem and lit}
rooms:
  a: {items: [key, gem, oil]}
  b: {}
exits:
  - {from: a, to: b, requires: key and lit, consumes: key, sets: seen}
actions:
  - {id: lamp, room: a, requires: oil and not seen, consumes: oil, sets: lit}
"""


def test_the_model_picture_shows_the_labels_and_relationships_of_a_store(tmp_path):
    svg = _text(ROOT / "docs" / "model.svg")
    drawn = set()
    for spec in re.findall(r'data-edge="([^"]+)"', svg):
        starts, rel, ends = spec.split()
        drawn |= {(a, rel, b) for a in starts.split("|") for b in ends.split("|")}
    (tmp_path / "everything.yaml").write_text(EVERYTHING, encoding="utf-8")
    level = load_level(tmp_path / "everything.yaml")
    db = store.build_store(level, expand(level))
    try:
        stored = {(r["a"], r["t"], r["b"]) for r in db.execute(
            "MATCH (x)-[r]->(y) RETURN DISTINCT labels(x)[0] AS a, type(r) AS t, labels(y)[0] AS b").fetchall()}
        labels = {r["l"] for r in db.execute("MATCH (n) RETURN DISTINCT labels(n)[0] AS l").fetchall()}
    finally:
        db.close()
    assert drawn == stored
    assert set(re.findall(r'data-node="([^"]+)"', svg)) == labels


def test_files_of_the_feature_list_exist():
    listed = _text(README).split("Relate features used, and where to see them:")[1].split("## Setup")[0]
    paths = re.findall(r"`([\w./-]+[./][\w./-]*)`", listed)
    assert len(paths) >= 6
    for path in paths:
        assert (ROOT / path).exists(), path
