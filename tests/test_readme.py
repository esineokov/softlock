import pathlib
import re

from softlock import checks, store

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
