"""Command line: `softlock build`, `check`, `solve`, `explain`, `picture`, `bisect`, `suggest` and `bench`."""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import date
from pathlib import Path

import relate
import yaml

from softlock import checks
from softlock.bench import render_results, run_bench, summarize
from softlock.checks import Q_STATE_COUNT, Q_TRAPS, Report, analyze, run_checks, walkthroughs
from softlock.expand import DEFAULT_MAX_STATES, expand
from softlock.history import HistoryError, bisect
from softlock.model import Level, LevelError, load_level
from softlock.picture import render_html
from softlock.report import exit_code, render, render_explain
from softlock.store import build_store, fingerprint, open_store
from softlock.suggest import find_fixes

EXPECT_FILE = "expected.yaml"


def collect_levels(path: str | os.PathLike) -> list[Path]:
    """A level file, or every `*.yaml` in a folder except `expected.yaml`, sorted."""
    p = Path(path)
    if p.is_file():
        return [p]
    if p.is_dir():
        found = sorted(x for x in p.glob("*.yaml") if x.is_file() and x.name != EXPECT_FILE)
        if not found:
            raise LevelError(f"{p}: no level files (*.yaml) found")
        return found
    raise LevelError(f"{p}: no such file or directory")


def _store_dir(stores: Path, level_path: Path, level: Level) -> Path:
    """`<stores>/<folder of the level file>/<level name>`."""
    name = level.name
    if name in ("", ".", "..") or Path(name).name != name or "/" in name or "\\" in name:
        raise LevelError(f"{level_path}: level name {name!r} cannot be used as a folder name")
    return stores / level_path.resolve().parent.name / name


def _load_all(path: str) -> list[tuple[Path, Level]]:
    levels = [(p, load_level(p)) for p in collect_levels(path)]
    seen: dict[str, Path] = {}
    for p, lv in levels:
        if lv.name in seen:
            raise LevelError(f"{p}: level name {lv.name!r} is already used by {seen[lv.name]}")
        seen[lv.name] = p
    return levels


def _build(level: Level, path: str | os.PathLike) -> relate.Connection:
    """The one way a store is built, so `build` and `--verify-store` always agree."""
    return build_store(level, expand(level, DEFAULT_MAX_STATES), path, DEFAULT_MAX_STATES)


def _error(message: object) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 2


def cmd_build(args: argparse.Namespace) -> int:
    try:
        levels = _load_all(args.path)
        targets = [(p, lv, _store_dir(Path(args.stores), p, lv)) for p, lv in levels]
    except LevelError as e:
        return _error(e)
    for p, lv, target in targets:
        try:
            db = _build(lv, target)
        except (ValueError, OSError) as e:
            return _error(e)
        try:
            states = db.execute(Q_STATE_COUNT).single()["n"]
        finally:
            db.close()
        print(f"built {lv.name}: {states} states -> {target}")
    return 0


def _store_problem(mem: relate.Connection, target: Path) -> str | None:
    """None if the committed store is fresh, else why it is not."""
    if not (target / "manifest.json").is_file():
        return "store is out of date"
    try:
        stored = open_store(target)
        try:
            same = fingerprint(stored) == fingerprint(mem)
        finally:
            stored.close()
    except (relate.Error, OSError) as e:
        return f"cannot read store ({e})"
    return None if same else "store is out of date"


def _check_one(p: Path, level: Level, args: argparse.Namespace) -> tuple[Report, str | None]:
    """Return the report and the stale-store problem (None if fresh or not asked)."""
    if not args.verify_store:
        return analyze(level, max_states=args.max_states), None
    mem = _build(level, ":memory:")
    try:
        problem = _store_problem(mem, _store_dir(Path(args.stores), p, level))
        if args.max_states == DEFAULT_MAX_STATES:
            report = run_checks(mem)
        else:
            report = analyze(level, max_states=args.max_states)
    finally:
        mem.close()
    return report, problem


def _load_expectations(path: str) -> dict[str, tuple[str, frozenset[str]]]:
    try:
        data = yaml.safe_load(Path(path).read_bytes().decode("utf-8"))
    except OSError as e:
        raise LevelError(f"{path}: cannot read file: {e.strerror or e}") from e
    except (yaml.YAMLError, UnicodeDecodeError) as e:
        raise LevelError(f"{path}: cannot parse YAML: {e}") from e
    if not isinstance(data, dict):
        raise LevelError(f"{path}: expected a mapping of level name to {{verdict, fatal_moves}}")
    out: dict[str, tuple[str, frozenset[str]]] = {}
    for name, spec in data.items():
        moves = spec.get("fatal_moves", []) if isinstance(spec, dict) else None
        if (
            not isinstance(spec, dict) or not isinstance(spec.get("verdict"), str)
            or not isinstance(moves, list) or not all(isinstance(m, str) for m in moves)
        ):
            raise LevelError(f"{path}: entry {name!r} must be {{verdict: <str>, fatal_moves: [<str>, ...]}}")
        out[str(name)] = (spec["verdict"], frozenset(moves))
    return out


def _describe(verdict: str, moves: frozenset[str]) -> str:
    return f"{verdict} with fatal moves [{', '.join(sorted(moves))}]"


def cmd_check(args: argparse.Namespace) -> int:
    try:
        paths = collect_levels(args.path)
        expected = _load_expectations(args.expect) if args.expect else None
    except LevelError as e:
        return _error(e)

    code, mismatch, blocks, notes = 0, False, [], []
    for p in paths:
        try:
            level = load_level(p)
            report, problem = _check_one(p, level, args)
        except LevelError as e:
            code = max(code, _error(e))
            continue
        blocks.append(render(report))
        code = max(code, exit_code(report)) if expected is None else code
        if problem:
            notes.append(f"STALE {report.level}: {problem}, run: softlock build {p}")
            code = 2
        if expected is not None:
            got = (report.verdict, frozenset(f.label for f in report.fatal_moves))
            want = expected.get(report.level)
            if want != got:
                mismatch = True
                want_text = _describe(*want) if want else f"an entry in {args.expect}"
                notes.append(f"MISMATCH {report.level}: expected {want_text}, got {_describe(*got)}")

    print("\n\n".join(blocks))
    if notes:
        print()
        print("\n".join(notes))
    if expected is not None:
        if mismatch:
            code = max(code, 1)
        elif code == 0:
            print()
            print(f"All {len(blocks)} levels match {args.expect}")
    return code


def _level_file(path: str) -> Path:
    """The path of one level file, or LevelError if it is a folder or missing."""
    p = Path(path)
    if p.is_dir():
        raise LevelError(f"{p}: not a level file")
    if not p.is_file():
        raise LevelError(f"{p}: no such file")
    return p


def _open_level(path: str) -> tuple[Level, relate.Connection]:
    """Load one level file and build its store in memory."""
    level = load_level(_level_file(path))
    return level, _build(level, ":memory:")


def cmd_solve(args: argparse.Namespace) -> int:
    try:
        _, db = _open_level(args.level)
    except (LevelError, ValueError, OSError) as e:
        return _error(e)
    try:
        report = run_checks(db)
        if report.verdict == "INCOMPLETE":
            print(render(report))
            return 2
        if report.verdict == "UNBEATABLE":
            print(f"{report.level}: no walkthrough exists")
            return 1
        found = walkthroughs(db, args.k)
        softlocked = report.verdict == "SOFTLOCK"
    finally:
        db.close()
    print(f"{report.level}: {len(found)} walkthrough{'' if len(found) == 1 else 's'}, shortest first")
    for i, w in enumerate(found, 1):
        print(f"{i}. " + (", ".join(w) if w else "(no moves: the start is already the goal)"))
    if found.alternatives_skipped:
        print(f"Note: this level has {found.states} states; "
              f"alternative walkthroughs are skipped above {checks.WALK_MAX_STATES} states.")
    if softlocked:
        print("Note: this level has a softlock; run 'softlock check' for the fatal move.")
    return 0


def cmd_explain(args: argparse.Namespace) -> int:
    try:
        _, db = _open_level(args.level)
    except (LevelError, ValueError, OSError) as e:
        return _error(e)
    try:
        report = run_checks(db)
        traps = db.execute(Q_TRAPS).fetchall() if report.verdict == "SOFTLOCK" else []
    finally:
        db.close()
    print(render_explain(report, traps))
    return exit_code(report)


def cmd_picture(args: argparse.Namespace) -> int:
    try:
        _, db = _open_level(args.level)
    except (LevelError, ValueError, OSError) as e:
        return _error(e)
    try:
        text = render_html(db)
    finally:
        db.close()
    out = Path(args.out)
    try:
        out.write_text(text, encoding="utf-8", newline="\n")
    except OSError as e:
        return _error(f"{out}: cannot write: {e.strerror or e}")
    print(f"wrote {out}")
    return 0


def cmd_bisect(args: argparse.Namespace) -> int:
    level = Path(args.level)
    try:
        result = bisect(str(level), str(level.resolve().parent))
    except (HistoryError, LevelError, ValueError, OSError) as e:
        return _error(e)
    found = result.found
    if found is None:
        if result.current_verdict == "OK":
            print("the current version is OK; nothing to find")
        else:
            print("no good-to-bad transition found "
                  f"(the first version is already {result.first_verdict})")
        return 0
    print(f"breaking commit: {found.sha[:7]} {found.subject} -> {found.verdict}")
    print()
    print(render(found.report) if found.report else found.detail)
    # ":/" makes the path relative to the repository root, whatever the current folder is
    spec = f":/{found.path}"
    print()
    print(f"Confirm with: git show {found.sha[:7]} -- " + (f'"{spec}"' if " " in spec else spec))
    return 1


def cmd_suggest(args: argparse.Namespace) -> int:
    try:
        level = load_level(_level_file(args.level))
        result = find_fixes(level, report=analyze(level))
    except (LevelError, ValueError, OSError) as e:
        return _error(e)
    if result.verdict == "OK":
        print("nothing to fix")
        return 0
    if result.verdict != "SOFTLOCK":
        print(f"nothing to suggest: the level is {result.verdict}")
        return 2 if result.verdict == "INCOMPLETE" else 1
    if not result.fixes:
        if result.exhausted:
            print(f"stopped after {result.checks} re-checks without finding a fix; untried edits remain")
        else:
            print("no single edit of the supported kinds fixes this level")
        return 1
    print("Single edits that remove every softlock:")
    for i, text in enumerate(result.fixes, 1):
        print(f"{i}. {text}")
    if result.exhausted:
        print(f"(stopped after {result.checks} re-checks; other fixes may exist)")
    return 1


def cmd_bench(args: argparse.Namespace) -> int:
    try:
        started = time.perf_counter()
        rows = run_bench(args.count, args.seed)
        seconds = time.perf_counter() - started
        text = render_results(rows, args.count, args.seed, args.out, seconds, date.today().isoformat())
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8", newline="\n")
    except OSError as e:
        return _error(f"{args.out}: cannot write: {e.strerror or e}")
    except Exception as e:  # a failed run must end as `error: ...`, not a traceback
        return _error(f"bench failed: {e}")
    s = summarize(rows)
    print(f"{s['levels']} levels in {seconds:.1f} s, {s['incomplete']} incomplete -> {args.out}")
    return 0


def _positive(value: str) -> int:
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return n


def _non_negative(value: str) -> int:
    n = int(value)
    if n < 0:
        raise argparse.ArgumentTypeError("must be a non-negative integer")
    return n


def _k_value(value: str) -> int:
    n = int(value)
    if not 1 <= n <= 20:
        raise argparse.ArgumentTypeError("must be an integer from 1 to 20")
    return n


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="softlock", description="Find softlocks in game levels.")
    sub = parser.add_subparsers(dest="command", required=True)

    b = sub.add_parser("build", help="write the Relate store of each level")
    b.add_argument("path", help="a level file or a folder of *.yaml levels")
    b.add_argument("--stores", default="stores", help="where stores go (default: stores)")
    b.set_defaults(func=cmd_build)

    c = sub.add_parser("check", help="check levels for softlocks")
    c.add_argument("path", help="a level file or a folder of *.yaml levels")
    c.add_argument("--max-states", type=_positive, default=DEFAULT_MAX_STATES,
                   help=f"state limit (default: {DEFAULT_MAX_STATES})")
    c.add_argument("--expect", metavar="FILE", help="YAML file with the expected verdicts")
    c.add_argument("--stores", default="stores", help="where stores are (default: stores)")
    c.add_argument("--verify-store", action="store_true",
                   help="fail if a level's store differs from a fresh build")
    c.set_defaults(func=cmd_check)

    sv = sub.add_parser("solve", help="print up to k different walkthroughs of a level")
    sv.add_argument("level", help="a level file")
    sv.add_argument("-k", type=_k_value, default=3, help="how many walkthroughs, 1 to 20 (default: 3)")
    sv.set_defaults(func=cmd_solve)

    ex = sub.add_parser("explain", help="explain each fatal move of a level and list its trap states")
    ex.add_argument("level", help="a level file")
    ex.set_defaults(func=cmd_explain)

    pc = sub.add_parser("picture", help="write a standalone HTML picture of the level and state graphs")
    pc.add_argument("level", help="a level file")
    pc.add_argument("-o", "--out", required=True, metavar="FILE.html", help="the HTML file to write")
    pc.set_defaults(func=cmd_picture)

    bs = sub.add_parser("bisect", help="find the commit that broke the current version of a level file")
    bs.add_argument("level", help="a level file tracked by git")
    bs.set_defaults(func=cmd_bisect)

    sg = sub.add_parser("suggest", help="list single edits after which the level has no softlock")
    sg.add_argument("level", help="a level file")
    sg.set_defaults(func=cmd_suggest)

    n = sub.add_parser("bench", help="compare naive checks with SoftLock on generated levels")
    n.add_argument("--count", type=_positive, default=200, help="number of levels (default: 200)")
    n.add_argument("--seed", type=_non_negative, default=1, help="first seed (default: 1)")
    n.add_argument("--out", default="bench/results.md", help="results file (default: bench/results.md)")
    n.set_defaults(func=cmd_bench)

    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # a commit subject or file name may not fit the console
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    try:
        return args.func(args)
    except relate.Error as e:  # a store problem ends as `error: ...`, exit 2, not a traceback
        return _error(e)
