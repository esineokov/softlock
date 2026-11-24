"""Find the commit that introduced a softlock into a level file (`softlock bisect`).

Only read-only git commands are used (`rev-parse`, `log`, `show`), always as an argument list
without a shell, with every path after `--`. The working tree is never touched, so an
uncommitted edit of the level is not looked at.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from softlock.checks import Report, analyze
from softlock.model import LevelError, parse_level_text


class HistoryError(ValueError):
    """Raised when the history of a level cannot be read."""


@dataclass(frozen=True)
class Finding:
    sha: str
    subject: str
    verdict: str
    report: Report | None  # None when the version does not parse
    detail: str  # why it does not parse (empty otherwise)


@dataclass(frozen=True)
class Bisect:
    versions: int
    first_verdict: str
    found: Finding | None


def _git(repo: str, *args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            ["git", "-C", repo, "-c", "core.quotepath=off", *args],
            capture_output=True, shell=False, check=False,
        )
    except FileNotFoundError as e:
        raise HistoryError("git is not installed or not on PATH") from e
    except OSError as e:
        raise HistoryError(f"cannot run git: {e.strerror or e}") from e


def _text(raw: bytes) -> str:
    return raw.decode("utf-8", errors="replace").strip()


def _toplevel(repo: str) -> str:
    if not Path(repo).is_dir():
        raise HistoryError(f"{repo}: no such directory")
    done = _git(repo, "rev-parse", "--show-toplevel")
    if done.returncode != 0:
        raise HistoryError(f"{repo}: not a git repository")
    return _text(done.stdout)


def _versions(top: str, rel: str) -> list[tuple[str, str, str]]:
    """`(sha, subject, path at that commit)`, oldest first, following renames."""
    done = _git(top, "log", "--follow", "--diff-filter=d", "--name-only",
                "--format=%x00%H%x09%s", "--", rel)
    if done.returncode != 0:
        raise HistoryError(f"cannot read the history of {rel}: {_text(done.stderr)}")
    out = []
    for chunk in done.stdout.decode("utf-8", errors="replace").split("\0")[1:]:
        head, _, names = chunk.partition("\n")
        sha, _, subject = head.partition("\t")
        path = next((n for n in names.splitlines() if n.strip()), rel)
        out.append((sha, subject, path))
    if not out:
        raise HistoryError(f"{rel}: no history (the file is not tracked, or was never committed)")
    return out[::-1]


def _check(top: str, sha: str, subject: str, path: str, name: str) -> Finding:
    shown = _git(top, "show", f"{sha}:{path}")
    if shown.returncode != 0:
        raise HistoryError(f"cannot read {path} at {sha[:7]}: {_text(shown.stderr)}")
    try:
        level = parse_level_text(shown.stdout.decode("utf-8"), name)
    except UnicodeDecodeError as e:
        return Finding(sha, subject, "INVALID", None, f"cannot decode as UTF-8: {e}")
    except LevelError as e:
        return Finding(sha, subject, "INVALID", None, str(e))
    report = analyze(level)
    return Finding(sha, subject, report.verdict, report, "")


def bisect(level_path: str, repo: str = ".") -> Bisect:
    """Scan the commits of the file oldest to newest and stop at the first OK -> not OK step."""
    top = _toplevel(repo)
    real_top = Path(os.path.realpath(top))
    target = Path(os.path.realpath(level_path))
    try:
        rel = target.relative_to(real_top).as_posix()
    except ValueError:
        raise HistoryError(f"{level_path}: outside the repository {top}") from None
    commits = _versions(top, rel)
    previous = None
    first_verdict = ""
    for n, (sha, subject, path) in enumerate(commits, 1):
        found = _check(top, sha, subject, path, target.stem)
        if previous is None:
            first_verdict = found.verdict
        elif previous == "OK" and found.verdict != "OK":
            return Bisect(n, first_verdict, found)
        previous = found.verdict
    return Bisect(len(commits), first_verdict, None)


def first_bad_commit(level_path: str, repo: str = ".") -> tuple[str, str, str] | None:
    """`(sha, subject, verdict)` of the earliest commit that is not OK after an OK version."""
    found = bisect(level_path, repo).found
    return None if found is None else (found.sha, found.subject, found.verdict)
