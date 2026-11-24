import shutil
import subprocess

import pytest

from softlock.cli import main
from softlock.history import HistoryError, first_bad_commit

GOOD = "levels/one-key-two-doors.yaml"
BAD = "levels-broken/one-key-two-doors.yaml"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


@pytest.fixture(autouse=True)
def stay_in_tmp(tmp_path, monkeypatch):
    # tmp_path lies inside the softlock repository: stop git from discovering it from there
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))


def git(repo, *args):
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True)
    return done.stdout.strip()


def new_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "Test")
    git(repo, "config", "user.email", "test@example.com")
    git(repo, "config", "commit.gpgsign", "false")
    return repo


def commit(repo, rel, source, subject, inline=False):
    """Commit `source` (a level file to copy, or the text itself with inline=True) as `rel`."""
    target = repo / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    text = source if inline else open(source, encoding="utf-8").read()
    target.write_text(text, encoding="utf-8", newline="\n")
    git(repo, "add", "--", rel)
    git(repo, "commit", "-q", "-m", subject)
    return git(repo, "rev-parse", "HEAD")


def test_finds_the_commit_that_broke_the_level(tmp_path):
    repo = new_repo(tmp_path)
    commit(repo, "lv.yaml", GOOD, "first version")
    bad = commit(repo, "lv.yaml", BAD, "move the key")
    commit(repo, "lv.yaml", GOOD, "fix it again")
    assert first_bad_commit(str(repo / "lv.yaml"), str(repo)) == (bad, "move the key", "SOFTLOCK")


def test_none_when_every_version_is_ok(tmp_path):
    repo = new_repo(tmp_path)
    commit(repo, "lv.yaml", GOOD, "only version")
    assert first_bad_commit(str(repo / "lv.yaml"), str(repo)) is None


def test_level_in_a_subdirectory_and_relative_repo(tmp_path):
    repo = new_repo(tmp_path)
    commit(repo, "game/levels/lv.yaml", GOOD, "a")
    bad = commit(repo, "game/levels/lv.yaml", BAD, "b")
    assert first_bad_commit(str(repo / "game" / "levels" / "lv.yaml"), str(repo / "game"))[0] == bad


def test_broken_file_counts_as_invalid(tmp_path):
    repo = new_repo(tmp_path)
    commit(repo, "lv.yaml", GOOD, "ok")
    bad = commit(repo, "lv.yaml", "name: [unclosed\nrooms: {", "garbage", inline=True)
    assert first_bad_commit(str(repo / "lv.yaml"), str(repo)) == (bad, "garbage", "INVALID")


def test_first_version_already_bad_has_no_transition(tmp_path):
    repo = new_repo(tmp_path)
    commit(repo, "lv.yaml", BAD, "born broken")
    assert first_bad_commit(str(repo / "lv.yaml"), str(repo)) is None


def test_later_transition_found_after_a_bad_first_version(tmp_path):
    repo = new_repo(tmp_path)
    commit(repo, "lv.yaml", BAD, "born broken")
    commit(repo, "lv.yaml", GOOD, "fixed")
    bad = commit(repo, "lv.yaml", BAD, "broken again")
    assert first_bad_commit(str(repo / "lv.yaml"), str(repo)) == (bad, "broken again", "SOFTLOCK")


def test_rename_is_followed(tmp_path):
    repo = new_repo(tmp_path)
    commit(repo, "old.yaml", GOOD, "add")
    git(repo, "mv", "old.yaml", "new.yaml")
    git(repo, "commit", "-q", "-m", "rename")
    bad = commit(repo, "new.yaml", BAD, "break")
    assert first_bad_commit(str(repo / "new.yaml"), str(repo)) == (bad, "break", "SOFTLOCK")


def test_working_tree_changes_are_ignored(tmp_path):
    repo = new_repo(tmp_path)
    commit(repo, "lv.yaml", GOOD, "ok")
    (repo / "lv.yaml").write_text(open(BAD, encoding="utf-8").read(), encoding="utf-8")
    assert first_bad_commit(str(repo / "lv.yaml"), str(repo)) is None


def test_errors(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "lv.yaml").write_text("x", encoding="utf-8")
    with pytest.raises(HistoryError, match="not a git repository"):
        first_bad_commit(str(plain / "lv.yaml"), str(plain))
    repo = new_repo(tmp_path)
    commit(repo, "lv.yaml", GOOD, "ok")
    (repo / "untracked.yaml").write_text("x", encoding="utf-8")
    with pytest.raises(HistoryError, match="no history"):
        first_bad_commit(str(repo / "untracked.yaml"), str(repo))
    with pytest.raises(HistoryError, match="outside"):
        first_bad_commit(str(plain / "lv.yaml"), str(repo))


def test_cli_reports_first_bad_commit(tmp_path, capsys):
    repo = new_repo(tmp_path)
    commit(repo, "lv.yaml", GOOD, "first")
    bad = commit(repo, "lv.yaml", BAD, "move the key")
    assert main(["bisect", str(repo / "lv.yaml")]) == 1
    out = capsys.readouterr().out
    assert out.startswith(f"first bad commit: {bad[:7]} move the key -> SOFTLOCK\n")
    assert "one-key-two-doors: SOFTLOCK" in out


def test_cli_messages_and_exit_codes(tmp_path, capsys):
    repo = new_repo(tmp_path)
    commit(repo, "ok.yaml", GOOD, "ok")
    assert main(["bisect", str(repo / "ok.yaml")]) == 0
    assert capsys.readouterr().out.strip() == "no softlock was ever introduced"
    other = new_repo(tmp_path / "other")
    commit(other, "bad.yaml", BAD, "bad")
    assert main(["bisect", str(other / "bad.yaml")]) == 0
    assert capsys.readouterr().out.strip() == (
        "no good-to-bad transition found (the first version is already SOFTLOCK)")
    assert main(["bisect", str(tmp_path / "nothing.yaml")]) == 2
    err = capsys.readouterr().err
    assert err.startswith("error: ") and "Traceback" not in err


def test_cli_git_missing(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    assert main(["bisect", str(tmp_path / "lv.yaml")]) == 2
    assert "git is not installed" in capsys.readouterr().err
