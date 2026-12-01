import pathlib
import re
import shutil

import yaml

from softlock import checks, store
from softlock.expand import expand
from softlock.model import load_level

ROOT = pathlib.Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
PAGES = [README, *sorted((ROOT / "docs").glob("*.md"))]
QUERIES = (store.MARK_WINNABLE_SEED, store.MARK_WINNABLE_STEP, checks.Q_TRAPS, checks.Q_FATAL_MOVES,
           checks.Q_FATAL_PATHS, checks.Q_REASON, checks.Q_REASON_CHANGED, checks.Q_WAY_BACK)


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


def test_the_patch_note_count_is_the_count_of_its_table():
    notes = _text(ROOT / "docs" / "patch-notes.md")
    rows = [r.strip("| ").split(" | ") for r in notes.splitlines() if r.startswith("| ") and "](http" in r]
    count = {v: sum(r[3].split(" ")[0] == v for r in rows) for v in ("yes", "unclear", "no")}
    assert sum(count.values()) == len(rows) and f"Here are {len(rows)} fixes" in notes
    assert f"| **{len(rows)}** | **{count['yes']}** | **{count['unclear']}** | **{count['no']}** |" in notes
    readme = " ".join(_text(README).split())
    assert (f"Of {len(rows)} softlock fixes found in the public patch notes of five metroidvanias, {count['yes']} name a gate, an item, an order of steps "
            f"or a place with no way out (a script may still be behind it), {count['unclear']} do not say enough, and {count['no']} name another cause") in readme


def test_files_of_the_feature_list_exist():
    listed = _text(README).split("Relate features used, and where to see them:")[1].split("## Setup")[0]
    paths = re.findall(r"`([\w./-]+[./][\w./-]*)`", listed)
    assert len(paths) >= 6
    for path in paths:
        assert (ROOT / path).exists(), path


def test_workflows_and_the_action_are_yaml_and_name_files_that_exist():
    flows = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted((ROOT / ".github" / "workflows").glob("*.yml"))]
    assert len(flows) == 2 and all(flow["jobs"] for flow in flows)
    steps = [s for flow in flows for job in flow["jobs"].values() for s in job["steps"]]
    assert all(isinstance(s.get("run", s.get("uses")), str) for s in steps)
    action = yaml.safe_load((ROOT / "action.yml").read_text(encoding="utf-8"))
    assert action["runs"]["using"] == "composite" and set(action["inputs"]) == {"levels", "expect"}
    used = next(s for s in steps if s.get("uses") == "./")["with"]
    assert set(used) <= set(action["inputs"]) and all((ROOT / path).exists() for path in used.values())
