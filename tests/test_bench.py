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
    assert "softlock bench --count 5 --seed 1" in text and "relate-db 1.2.0" in text
    assert "synthetic" in text
    assert "5 levels" in capsys.readouterr().out
