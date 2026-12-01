"""Command line: `softlock build`, `check`, `solve`, `explain`, `picture`, `bisect`, `suggest`, `web`, `serve` and `bench`."""

from __future__ import annotations

import argparse
import errno
import functools
import http.server
import json
import os
import socket
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

import relate
import yaml

from softlock.ask import EXAMPLES, answer
from softlock.bench import render_results, run_bench, summarize
from softlock.checks import Q_LEVEL, Q_STATE_COUNT, Q_TRAPS, Report, analyze, run_checks, shortest_walkthrough
from softlock.expand import DEFAULT_MAX_STATES, expand
from softlock.history import HistoryError, bisect
from softlock.model import MAP_SUFFIX, Level, LevelError, load_level
from softlock.picture import render_html
from softlock.report import exit_code, render, render_explain
from softlock.store import build_store, fingerprint, open_store
from softlock.suggest import find_fixes
from softlock.web import orphan_files, remove_orphans, render_site, stale_files, write_files

EXPECT_FILE = "expected.yaml"

# `solve` waits this long (seconds, `--timeout`) for the pooled walkthrough query, which runs
# in a child process because Relate has no query timeout.
WALK_TIMEOUT_S = 10


def collect_levels(path: str | os.PathLike) -> list[Path]:
    """A level file, or every `*.yaml` and `*.tmj` in a folder except `expected.yaml`, sorted."""
    p = Path(path)
    if p.is_file():
        return [p]
    if p.is_dir():
        found = sorted(x for x in p.iterdir() if x.suffix.lower() in (".yaml", MAP_SUFFIX) and x.is_file() and x.name != EXPECT_FILE)
        if not found:
            raise LevelError(f"{p}: no level files (*.yaml, *.tmj) found")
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


def _alternative_walkthroughs(
    level: Path, k: int, timeout: int
) -> tuple[list[tuple[str, ...]] | None, str | None]:
    """Run walkthroughs(db, k) in a child process (softlock._walk_worker) for at most `timeout`
    seconds. Returns (walks, None) on success, else (None, the note to print). The child uses
    an in-memory store only, so killing it leaves nothing behind; it is always reaped."""
    env = dict(os.environ, DO_NOT_TRACK="1", RELATE_TELEMETRY="0")
    try:
        # -P: the current folder is not put on the child's import path
        proc = subprocess.Popen(
            [sys.executable, "-P", "-m", "softlock._walk_worker", str(level), str(k)],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=env, text=True, encoding="utf-8", errors="replace",
        )
    except OSError as e:
        return None, f"Note: alternative walkthroughs could not be computed (cannot start the worker: {e})."
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()  # reap the child: no zombie, pipes closed
        return None, (f"Note: alternative walkthroughs took longer than {timeout} s and were skipped; "
                      "showing the shortest one.")
    except BaseException:
        proc.kill()
        proc.communicate()
        raise
    try:
        result = json.loads(out.strip().splitlines()[-1]) if out.strip() else None
    except ValueError:
        result = None
    if isinstance(result, dict) and proc.returncode == 0 and isinstance(result.get("walks"), list):
        return [tuple(w) for w in result["walks"]], None
    if isinstance(result, dict) and isinstance(result.get("error"), str):
        reason = result["error"].splitlines()[0][:200]
    elif proc.returncode != 0 and not out.strip():
        reason = f"the worker exited with code {proc.returncode} and no result"
    else:
        reason = "the worker returned no readable result"
    return None, f"Note: alternative walkthroughs could not be computed ({reason})."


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
        found = shortest_walkthrough(db)  # fast, so there is always an answer
        softlocked = report.verdict == "SOFTLOCK"
    finally:
        db.close()
    note = None
    if args.k > 1 and found != [()]:
        more, note = _alternative_walkthroughs(Path(args.level), args.k, args.timeout)
        if more:
            # walkthrough 1 stays the Q_SHORTEST walk that `check` prints; every pooled walk is
            # at least as long, so the list is still shortest first
            found = found + [w for w in more if w != found[0]][:args.k - 1]
    print(f"{report.level}: {len(found)} walkthrough{'' if len(found) == 1 else 's'}, shortest first")
    for i, w in enumerate(found, 1):
        print(f"{i}. " + (", ".join(w) if w else "(no moves: the start is already the goal)"))
    if note:
        print(note)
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


def cmd_web(args: argparse.Namespace) -> int:
    levels, broken, out = Path(args.levels), Path(args.broken), Path(args.out)
    try:
        files = render_site(levels, broken)
        if args.check:
            stale = stale_files(files, out)
            orphans = orphan_files(files, out)
            if not stale and not orphans:
                print("web: up to date")
                return 0
            for p in stale:
                print(f"STALE {p}")
            for p in orphans:
                print(f"ORPHAN {p}")
            print("run: softlock web")
            return 1
        written = write_files(files, out)
        removed, kept = remove_orphans(files, out)
    except (LevelError, ValueError) as e:
        return _error(e)
    except OSError as e:
        return _error(f"{e.filename or out}: {e.strerror or e}")
    print(f"wrote {len(written)} files to {out}")
    if removed:
        print(f"removed {len(removed)} orphan file{'' if len(removed) == 1 else 's'} from {out / 'data'}")
    for p in kept:
        print(f"ORPHAN {p} (not written by softlock web; not removed)")
    return 0


class _SiteHandler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".wasm": "application/wasm",
        ".js": "text/javascript",
        ".mjs": "text/javascript",
        ".json": "application/json",
    }

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-cache")  # a rebuilt page is picked up on reload
        super().end_headers()


class _SiteServer(http.server.ThreadingHTTPServer):
    # On Windows SO_REUSEADDR lets a second server bind a port that is already taken;
    # ask for the port exclusively there instead, so "port in use" is reported.
    allow_reuse_address = os.name != "nt"
    daemon_threads = True

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def cmd_serve(args: argparse.Namespace) -> int:
    site = Path(args.dir)
    if not site.is_dir():
        return _error(f"{site}: no such directory")
    if not (site / "index.html").is_file():
        return _error(f"{site}: no index.html in this directory")
    handler = functools.partial(_SiteHandler, directory=str(site.resolve()))
    try:
        server = _SiteServer(("127.0.0.1", args.port), handler)
    except OSError as e:
        winerror = getattr(e, "winerror", None)
        if e.errno == errno.EADDRINUSE or winerror == 10048:
            return _error(f"port {args.port} is in use")
        # EACCES / WSAEACCES: taken exclusively by another program, reserved, or not allowed
        if e.errno == errno.EACCES or winerror == 10013:
            return _error(f"port {args.port} cannot be used (in use or not permitted)")
        return _error(f"cannot listen on port {args.port}: {e.strerror or e}")
    port = server.server_address[1]
    print(f"serving {site} at http://127.0.0.1:{port}/ (Ctrl-C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def cmd_query(args: argparse.Namespace) -> int:
    if args.cypher is None:
        print("Questions to try (softlock query LEVEL \"<Cypher>\"):")
        for title, cypher in EXAMPLES:
            print(f"\n{title}\n\n{cypher}")
        return 0
    path = Path(args.level)
    try:
        if (path / "manifest.json").is_file():
            db = open_store(path)
            complete = db.execute(Q_LEVEL).single()["complete"]
            print(f"asking the store {path} (read-only)", file=sys.stderr)
        else:
            level = load_level(path)
            graph = expand(level)
            db = build_store(level, graph)
            complete = graph.complete
            print(f"asking a fresh graph of {level.name} in memory ({len(graph.states)} states)", file=sys.stderr)
        if not complete:
            print("INCOMPLETE: the state limit was reached; nothing in the answer is guaranteed", file=sys.stderr)
    except LevelError as e:
        return _error(e)
    try:
        print(answer(db, args.cypher))
    finally:
        db.close()
    return 0 if complete else 2


def _port(value: str) -> int:
    n = int(value)
    if not 0 <= n <= 65535:
        raise argparse.ArgumentTypeError("must be an integer from 0 to 65535")
    return n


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


def _timeout_value(value: str) -> int:
    n = int(value)
    if not 1 <= n <= 600:
        raise argparse.ArgumentTypeError("must be an integer from 1 to 600")
    return n


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="softlock", description="Find softlocks in game levels.")
    sub = parser.add_subparsers(dest="command", required=True)

    b = sub.add_parser("build", help="write the Relate store of each level")
    b.add_argument("path", help="a level file or a folder of levels (*.yaml, Tiled *.tmj)")
    b.add_argument("--stores", default="stores", help="where stores go (default: stores)")
    b.set_defaults(func=cmd_build)

    c = sub.add_parser("check", help="check levels for softlocks")
    c.add_argument("path", help="a level file or a folder of levels (*.yaml, Tiled *.tmj)")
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
    sv.add_argument("--timeout", type=_timeout_value, default=WALK_TIMEOUT_S, metavar="SECONDS",
                    help=f"time limit for alternative walkthroughs, 1 to 600 (default: {WALK_TIMEOUT_S})")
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

    q = sub.add_parser("query", help="ask the graph of a level a question in Cypher")
    q.add_argument("level", help="a level file, or the folder of a store (opened read-only)")
    q.add_argument("cypher", nargs="?", help="the question; without it, examples are printed")
    q.set_defaults(func=cmd_query)

    w = sub.add_parser("web", help="write the data and queries for the browser page")
    w.add_argument("--levels", default="levels", help="folder of fixed levels (default: levels)")
    w.add_argument("--broken", default="levels-broken", help="folder of broken levels (default: levels-broken)")
    w.add_argument("--out", default="web", help="where the site data goes (default: web)")
    w.add_argument("--check", action="store_true", help="write nothing; fail if the files on disk are stale")
    w.set_defaults(func=cmd_web)

    se = sub.add_parser("serve", help="serve the browser page on 127.0.0.1")
    se.add_argument("--dir", default="web", help="the folder to serve (default: web)")
    se.add_argument("--port", type=_port, default=8000, help="port, 0 for any free one (default: 8000)")
    se.set_defaults(func=cmd_serve)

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
    except KeyboardInterrupt:  # Ctrl-C: a worker child was already killed and reaped
        print("interrupted", file=sys.stderr)
        return 130
