from importlib.metadata import version

from softlock.gen import generate
from softlock.bench import run_bench, summarize, map_reachable
from softlock.model import load_level


def test_generator_is_deterministic():
    a, b = generate(7), generate(7)
    assert a == b and a.name == "gen-0007" and 5 <= len(a.rooms) <= 9
    assert generate(8) != a


def test_map_check_ignores_requirements():
    assert map_reachable(load_level("levels-broken/one-key-two-doors.yaml")) is True


def test_bench_mix_and_accounting():
    rows = run_bench(count=50, first_seed=1)
    s = summarize(rows)
    verdicts = {r.verdict for r in rows}
    assert {"OK", "SOFTLOCK"} <= verdicts          # generator gives both good and bad levels
    assert s["levels"] == 50
    assert s["missed_by_winnable"] == sum(r.verdict == "SOFTLOCK" for r in rows)
    assert s["softlock_ok"] == sum(r.verdict == "OK" for r in rows)
    assert s["winnable_says_ok"] == s["softlock_ok"] + s["missed_by_winnable"]
    assert run_bench(count=5, first_seed=1) == rows[:5]


def test_bench_command_writes_results(tmp_path, capsys):
    from softlock.cli import main
    out = tmp_path / "r.md"
    assert main(["bench", "--count", "5", "--seed", "1", "--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert "softlock bench --count 5 --seed 1" in text and f"relate-db {version('relate-db')}" in text
    assert "synthetic" in text
    assert "5 levels" in capsys.readouterr().out


def test_summarize_hand_built_rows():
    from softlock.bench import BenchRow
    rows = [
        BenchRow(1, "OK", 10, True, True, 0),
        BenchRow(2, "SOFTLOCK", 10, True, True, 2),
        BenchRow(3, "UNBEATABLE", 10, True, False, 0),
        BenchRow(4, "UNBEATABLE", 10, False, False, 0),
        BenchRow(5, "INCOMPLETE", 5000, True, True, 0, False),
    ]
    s = summarize(rows)
    assert s == {
        "levels": 5, "incomplete": 1, "map_says_ok": 3, "winnable_says_ok": 2,
        "softlock_ok": 1, "missed_by_map": 2, "missed_by_winnable": 1, "cross_check_agree": 4,
    }
    assert s["winnable_says_ok"] == s["softlock_ok"] + s["missed_by_winnable"]


def test_cross_check_agrees_on_generated_levels():
    rows = run_bench(count=30, first_seed=1)
    assert summarize(rows)["cross_check_agree"] == 30


def test_bench_rejects_bad_arguments(capsys):
    import pytest
    from softlock.cli import main
    for argv in (["bench", "--count", "0"], ["bench", "--seed", "-1"]):
        with pytest.raises(SystemExit) as e:
            main(argv)
        assert e.value.code == 2
    capsys.readouterr()


def test_bench_write_failure_is_an_error(tmp_path, capsys):
    from softlock.cli import main
    blocker = tmp_path / "file"
    blocker.write_text("x")
    assert main(["bench", "--count", "1", "--out", str(blocker / "r.md")]) == 2
    assert capsys.readouterr().err.startswith("error: ")
