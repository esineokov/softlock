"""bench/sql_compare.py: Cypher and SQL must answer the same questions the same way. No timings here."""

import importlib.util
import sys
from pathlib import Path

import pytest

from softlock.checks import Q_FATAL_PATHS
from softlock.gen import generate
from softlock.model import load_level

ROOT = Path(__file__).resolve().parent.parent
UNBEATABLE = ROOT / "tests" / "data" / "web" / "unbeatable.yaml"


def _load_script():
    spec = importlib.util.spec_from_file_location("sql_compare", ROOT / "bench" / "sql_compare.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["sql_compare"] = module  # its dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


compare = _load_script()
BROKEN = [p.stem for p in compare.default_levels()]


@pytest.fixture
def case(request):
    c = compare.load_case(request.param if not isinstance(request.param, Path) else load_level(request.param))
    yield c
    c.close()


def _broken(name: str) -> Path:
    return ROOT / "levels-broken" / f"{name}.yaml"


def test_the_default_levels_are_the_four_broken_ones():
    assert BROKEN == ["one-key-two-doors", "other-m-sector-3", "the-manor", "the-well"]


@pytest.mark.parametrize("case", [_broken(n) for n in BROKEN], ids=BROKEN, indirect=True)
def test_every_question_has_the_same_answer(case):
    assert case.fatal and case.fatal == case.ask_relate(Q_FATAL_PATHS)
    assert len(compare.QUESTIONS) == 7
    for q in (*compare.QUESTIONS, compare.WAYS_QUEUE_ORDER):
        assert q.agrees(case), q.title


@pytest.mark.parametrize("case", [UNBEATABLE, *map(generate, range(1, 11))], indirect=True,
                         ids=["unbeatable", *(f"gen-{i}" for i in range(1, 11))])
def test_the_answers_also_agree_on_other_levels(case):
    for q in (*compare.QUESTIONS, compare.WAYS_QUEUE_ORDER):
        assert q.agrees(case), q.title


def test_no_question_is_empty_on_all_levels():
    found = dict.fromkeys((q.title for q in compare.QUESTIONS), 0)
    for path in [_broken(n) for n in BROKEN] + [UNBEATABLE]:
        c = compare.load_case(load_level(path))
        for q in compare.QUESTIONS:
            found[q.title] += len(q.cypher_answer(c))
        c.close()
    assert all(found.values()), found


@pytest.mark.parametrize("case", [_broken("the-manor")], indirect=True)
def test_a_missing_move_in_one_database_is_noticed(case):
    case.sqlite.execute("DELETE FROM moves WHERE label = 'open hall->cellar'")
    by_title = {q.title: q for q in compare.QUESTIONS}
    assert not by_title["fatal moves"].agrees(case)
    assert not by_title["every way into a trap, at most 6 moves"].agrees(case)
    assert not by_title["wrong turns off a shortest win"].agrees(case)
    assert not by_title["why: spent item still needed"].agrees(case)


def test_the_documented_sizes_are_the_real_ones():
    page = (ROOT / "docs" / "why-a-graph.md").read_text(encoding="utf-8")
    for q in compare.QUESTIONS:
        (cl, cc), (sl, sc) = compare.size(q.cypher), compare.size(q.sql)
        assert f"| {q.title} | {cl}, {cc} | {sl}, {sc} |" in page
    assert f"queue order ({compare.size(compare.WAYS_QUEUE_ORDER.sql)[0]} lines)" in page


def test_the_script_prints_one_table(capsys, monkeypatch):
    monkeypatch.setattr(compare, "REPEATS", 1)
    assert compare.main([str(_broken("one-key-two-doors"))]) == 0
    out = capsys.readouterr().out
    rows = [x for x in out.splitlines() if x.startswith("| ")]
    assert len(rows) == 1 + len(compare.QUESTIONS) and "NO" not in out
    assert rows[1].startswith("| fatal moves | 4, 251 | 5, 210 | 1 | yes |")
