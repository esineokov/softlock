"""Find the commit that broke the current version of a level file (`softlock bisect`).

Only read-only git commands are used (`rev-parse`, `log`, `show`), always as an argument list
without a shell, with every path after `--` and read as a literal file name, not a pattern. The working tree is never touched, so an
uncommitted edit of the level is not looked at.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from softlock.checks import Report, analyze
from softlock.model import MAP_SUFFIX, LevelError, parse_level_text


class HistoryError(ValueError):
    """Raised when the history of a level cannot be read."""


@dataclass(frozen=True)
class Finding:
    sha: str
    subject: str
    verdict: str
    path: str  # the file's path in the repository at that commit
    report: Report | None  # None when the version does not parse
    detail: str  # why it does not parse (empty otherwise)


@dataclass(frozen=True)
class Bisect:
    current_verdict: str  # the verdict of the newest committed version
    first_verdict: str  # the oldest version's verdict; "" when the scan stopped before it
    found: Finding | None


def _git(repo: str, *args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            ["git", "--literal-pathspecs", "-C", repo, "-c", "core.quotePath=false",
             "-c", "log.showSignature=false", "-c", "color.ui=false", *args],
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
        why = _text(done.stderr) or "not a git repository"
        raise HistoryError(f"{repo}: {why}")
    return _text(done.stdout)


def _versions(top: str, rel: str) -> list[tuple[str, str, str]]:
    """`(sha, subject, path at that commit)`, oldest first, following renames."""
    # --first-parent: "previous version" is the first-parent predecessor, also across merges.
    # -z: names come NUL-terminated, never C-quoted.
    done = _git(top, "log", "--follow", "--first-parent", "--diff-filter=d", "--name-only", "-z",
                "--format=%x01%H%x09%s%x02", "--", rel)
    if done.returncode != 0:
        raise HistoryError(f"cannot read the history of {rel}: {_text(done.stderr)}")
    out = []
    for chunk in done.stdout.decode("utf-8", errors="replace").split("\x01")[1:]:
        head, _, rest = chunk.partition("\x02")
        sha, _, subject = head.partition("\t")
        path = rest.removeprefix("\0\n").split("\0")[0] or rel
        out.append((sha, subject, path))
    if not out:
        raise HistoryError(f"{rel}: no history (the file is not tracked, or was never committed)")
    return out[::-1]


def _check(top: str, sha: str, subject: str, path: str, name: str) -> Finding:
    shown = _git(top, "show", f"{sha}:{path}")
    if shown.returncode != 0:
        raise HistoryError(f"cannot read {path} at {sha[:7]}: {_text(shown.stderr)}")
    try:
        level = parse_level_text(shown.stdout.decode("utf-8"), name, path if path.lower().endswith(MAP_SUFFIX) else None)
    except UnicodeDecodeError as e:
        return Finding(sha, subject, "INVALID", path, None, f"cannot decode as UTF-8: {e}")
    except LevelError as e:
        return Finding(sha, subject, "INVALID", path, None, str(e))
    report = analyze(level)
    return Finding(sha, subject, report.verdict, path, report, "")


def bisect(level_path: str, repo: str = ".") -> Bisect:
    """Name the commit that broke the current version: the most recent OK -> not OK step.

    Scans the commits of the file (first-parent line) from the newest back to the nearest OK
    version; the commit right after that version is the one found. Nothing is found if the
    newest version is OK, or if no version is OK."""
    top = _toplevel(repo)
    real_top = Path(os.path.realpath(top))
    level = Path(level_path)
    target = Path(os.path.realpath(level.parent)) / level.name  # the file itself may be a link
    try:
        rel = target.relative_to(real_top).as_posix()
    except ValueError:
        raise HistoryError(f"{level_path}: outside the repository {top}") from None
    commits = _versions(top, rel)
    newer: Finding | None = None
    current = ""
    for sha, subject, path in reversed(commits):
        found = _check(top, sha, subject, path, target.stem)
        if newer is None:
            current = found.verdict
            if current == "OK":
                return Bisect(current, "", None)
        elif found.verdict == "OK":
            return Bisect(current, "", newer)
        newer = found
    return Bisect(current, newer.verdict, None)


def first_bad_commit(level_path: str, repo: str = ".") -> tuple[str, str, str] | None:
    """`(sha, subject, verdict)` of the commit that broke the current version, or None."""
    found = bisect(level_path, repo).found
    return None if found is None else (found.sha, found.subject, found.verdict)
