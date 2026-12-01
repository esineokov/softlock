import pathlib
import re
import shutil

from softlock import checks, store

ROOT = pathlib.Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
PAGES = [README, *sorted((ROOT / "docs").glob("*.md"))]
QUERIES = (store.MARK_WINNABLE_SEED, store.MARK_WINNABLE_STEP, checks.Q_TRAPS, checks.Q_FATAL_MOVES,
           checks.Q_FATAL_PATHS, checks.Q_REASON, checks.Q_REASON_CHANGED)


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


def test_the_questions_of_why_a_graph_run_on_the_committed_store(tmp_path):
    page = _text(ROOT / "docs" / "why-a-graph.md")
    definition, ways, wander = re.findall(r"```cypher\n(.*?)```", page, re.DOTALL)
    assert _norm(definition) == _norm(checks.Q_FATAL_PATHS)
    shutil.copytree(ROOT / "stores" / "levels-broken" / "the-manor", tmp_path / "manor")  # never open the committed one
    db = store.open_store(tmp_path / "manor")
    try:
        fatal, ways, wander = ([dict(r) for r in db.execute(q).fetchall()] for q in (definition, ways, wander))
        rooms = db.execute("MATCH (r:Room) RETURN count(r) AS n").single()["n"]
    finally:
        db.close()
    assert len(ways) == 35 and "(35 rows)" in page
    assert ways[0] == {"trap": 7, "room": "cellar", "way": ["take key in hall", "open hall->cellar"]}
    assert "trap 7, cellar, `take key in hall`, `open hall->cellar`" in page
    assert len(wander) == len(fatal) == 6 and "(6 rows)" in page
    assert wander[0] == {"src": 1, "fatal_move": "open hall->cellar", "situations": 30, "rooms": 9} and rooms == 10
    assert "after `open hall->cellar` in state 1 there are 30 situations in 9 of the 10 rooms" in page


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
