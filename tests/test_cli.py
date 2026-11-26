import pathlib
import shutil

from softlock.cli import collect_levels, main


def test_check_fixed_levels_are_clean(capsys):
    assert main(["check", "levels"]) == 0
    assert capsys.readouterr().out.count(": OK") == 4


def test_check_broken_levels_fail(capsys):
    assert main(["check", "levels-broken"]) == 1
    assert "Fatal move: open kitchen->cellar" in capsys.readouterr().out


def test_expected_bad_levels_match():
    assert main(["check", "levels-broken", "--expect", "levels-broken/expected.yaml"]) == 0


def test_expectation_mismatch(tmp_path, capsys):
    exp = tmp_path / "expected.yaml"
    exp.write_text("one-key-two-doors: {verdict: OK, fatal_moves: []}\n")
    d = tmp_path / "lv"; d.mkdir()
    shutil.copy("levels-broken/one-key-two-doors.yaml", d)
    assert main(["check", str(d), "--expect", str(exp)]) == 1
    assert "MISMATCH one-key-two-doors" in capsys.readouterr().out


def test_expectation_missing_entry_is_mismatch(tmp_path, capsys):
    exp = tmp_path / "expected.yaml"
    exp.write_text("the-well: {verdict: SOFTLOCK, fatal_moves: [go yard->well_bottom]}\n")
    d = tmp_path / "lv"; d.mkdir()
    shutil.copy("levels-broken/one-key-two-doors.yaml", d)
    shutil.copy("levels-broken/the-well.yaml", d)
    assert main(["check", str(d), "--expect", str(exp)]) == 1
    out = capsys.readouterr().out
    assert "MISMATCH one-key-two-doors" in out and "MISMATCH the-well" not in out


def test_bad_yaml_is_exit_2_without_traceback(tmp_path, capsys):
    p = tmp_path / "bad.yaml"
    p.write_text("start: a\ngoal: {room: attic}\nrooms: {a: {}}\n")
    assert main(["check", str(p)]) == 2
    err = capsys.readouterr().err
    assert "attic" in err and "Traceback" not in err
    assert main(["check", str(tmp_path / "missing.yaml")]) == 2


def test_incomplete_is_exit_2():
    assert main(["check", "levels-broken/one-key-two-doors.yaml", "--max-states", "3"]) == 2


def test_collect_levels_skips_expected_and_sorts():
    names = [p.name for p in collect_levels("levels-broken")]
    assert names == sorted(names) and "expected.yaml" not in names and len(names) == 4


def test_build_and_verify_store_in_non_ascii_path(tmp_path, capsys):
    root = tmp_path / "Мои проекты" / "levels"; root.mkdir(parents=True)
    shutil.copy("levels/the-well.yaml", root)
    stores = tmp_path / "Мои проекты" / "stores"
    assert main(["build", str(root), "--stores", str(stores)]) == 0
    assert (stores / "levels" / "the-well" / "graph.json").exists()
    assert main(["check", str(root), "--stores", str(stores), "--verify-store"]) == 0
    (root / "the-well.yaml").write_text(pathlib.Path("levels-broken/the-well.yaml").read_text())
    assert main(["check", str(root), "--stores", str(stores), "--verify-store"]) == 2
    assert "STALE the-well" in capsys.readouterr().out


def test_verify_store_ignores_non_default_max_states(tmp_path, capsys):
    root = tmp_path / "levels"; root.mkdir()
    shutil.copy("levels/the-well.yaml", root)
    stores = tmp_path / "stores"
    assert main(["build", str(root), "--stores", str(stores)]) == 0
    assert main(["check", str(root), "--stores", str(stores), "--verify-store", "--max-states", "500"]) == 0
    assert "STALE" not in capsys.readouterr().out


def test_missing_store_is_stale(tmp_path, capsys):
    assert main(["check", "levels/the-well.yaml", "--stores", str(tmp_path), "--verify-store"]) == 2
    assert "STALE the-well" in capsys.readouterr().out


def test_build_refuses_foreign_directory(tmp_path, capsys):
    target = tmp_path / "stores" / "levels" / "the-well"; target.mkdir(parents=True)
    (target / "notes.txt").write_text("mine")
    assert main(["build", "levels/the-well.yaml", "--stores", str(tmp_path / "stores")]) == 2
    assert "error:" in capsys.readouterr().err and (target / "notes.txt").exists()


def test_committed_stores_are_fresh():
    assert main(["check", "levels", "--stores", "stores", "--verify-store"]) == 0


def test_verify_store_reports_unreadable_store(tmp_path, capsys):
    root = tmp_path / "levels"; root.mkdir()
    shutil.copy("levels/the-well.yaml", root)
    stores = tmp_path / "stores"
    assert main(["build", str(root), "--stores", str(stores)]) == 0
    (stores / "levels" / "the-well" / "graph.json").write_bytes(b"\x00 not json {")
    capsys.readouterr()
    assert main(["check", str(root), "--stores", str(stores), "--verify-store"]) == 2
    out = capsys.readouterr().out
    assert "STALE the-well: cannot read store (" in out
    assert "Traceback" not in out


def test_single_level_commands_reject_a_directory(tmp_path, capsys):
    for argv in (["solve", "levels"], ["explain", "levels"], ["suggest", "levels"],
                 ["picture", "levels", "-o", str(tmp_path / "p.html")]):
        assert main(argv) == 2, argv
        err = capsys.readouterr().err
        assert err.strip() == "error: levels: not a level file", argv
    assert not (tmp_path / "p.html").exists()


def test_relate_error_is_reported_without_traceback(monkeypatch, capsys):
    import relate

    def boom(*args, **kwargs):
        raise relate.Error("store is broken")

    monkeypatch.setattr("softlock.cli.analyze", boom)
    assert main(["check", "levels/the-well.yaml"]) == 2
    assert capsys.readouterr().err.strip() == "error: store is broken"
    monkeypatch.setattr("softlock.cli.build_store", boom)
    for argv in (["solve", "levels/the-well.yaml"], ["build", "levels/the-well.yaml", "--stores", "x"]):
        assert main(argv) == 2, argv
        assert capsys.readouterr().err.strip() == "error: store is broken", argv


# ---- softlock serve ----

def _serve_proc(directory, port="0"):
    import subprocess
    import sys
    code = "import sys; from softlock.cli import main; sys.exit(main(sys.argv[1:]))"
    return subprocess.Popen(
        [sys.executable, "-c", code, "serve", "--dir", str(directory), "--port", port],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
    )


def test_serve_missing_directory_is_exit_2(tmp_path, capsys):
    assert main(["serve", "--dir", str(tmp_path / "nope")]) == 2
    err = capsys.readouterr().err
    assert err.startswith("error:") and "Traceback" not in err


def test_serve_directory_without_index_is_exit_2(tmp_path, capsys):
    assert main(["serve", "--dir", str(tmp_path)]) == 2
    assert "index.html" in capsys.readouterr().err


def test_serve_answers_on_localhost_with_wasm_type(tmp_path):
    import re
    import urllib.request
    (tmp_path / "index.html").write_text("<!doctype html><title>t</title>")
    (tmp_path / "a.wasm").write_bytes(b"\x00asm\x01\x00\x00\x00")
    (tmp_path / "a.js").write_text("export {};")
    proc = _serve_proc(tmp_path)
    try:
        line = proc.stdout.readline()
        m = re.fullmatch(r"serving (.+) at http://127\.0\.0\.1:(\d+)/ \(Ctrl-C to stop\)\n", line)
        assert m, line
        base = f"http://127.0.0.1:{m.group(2)}/"
        with urllib.request.urlopen(base, timeout=10) as r:
            assert r.status == 200 and b"<title>t</title>" in r.read()
        with urllib.request.urlopen(base + "a.wasm", timeout=10) as r:
            assert r.headers.get_content_type() == "application/wasm"
        with urllib.request.urlopen(base + "a.js", timeout=10) as r:
            assert r.headers.get_content_type() == "text/javascript"
    finally:
        proc.kill()
        proc.communicate()


def test_serve_port_in_use_is_exit_2(tmp_path, capsys):
    import socket
    (tmp_path / "index.html").write_text("x")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        assert main(["serve", "--dir", str(tmp_path), "--port", str(port)]) == 2
    assert capsys.readouterr().err.strip() == f"error: port {port} is in use"


def _refused(error):
    def server(*args, **kwargs):
        raise error
    return server


def test_serve_port_not_permitted_is_exit_2(tmp_path, monkeypatch, capsys):
    import errno
    import os

    from softlock import cli
    (tmp_path / "index.html").write_text("x")
    errors = [OSError(errno.EACCES, "Permission denied")]
    if os.name == "nt":
        errors.append(OSError(None, "An attempt was made to access a socket in a way forbidden", None, 10013))
    for error in errors:
        monkeypatch.setattr(cli, "_SiteServer", _refused(error))
        assert main(["serve", "--dir", str(tmp_path), "--port", "80"]) == 2
        assert capsys.readouterr().err.strip() == "error: port 80 cannot be used (in use or not permitted)"
    monkeypatch.setattr(cli, "_SiteServer", _refused(OSError(errno.EADDRINUSE, "Address already in use")))
    assert main(["serve", "--dir", str(tmp_path), "--port", "80"]) == 2
    assert capsys.readouterr().err.strip() == "error: port 80 is in use"


def test_serve_ctrl_c_is_exit_0(tmp_path, monkeypatch, capsys):
    import http.server

    def interrupted(self, *args, **kwargs):
        raise KeyboardInterrupt

    (tmp_path / "index.html").write_text("x")
    monkeypatch.setattr(http.server.HTTPServer, "serve_forever", interrupted)
    assert main(["serve", "--dir", str(tmp_path), "--port", "0"]) == 0
    captured = capsys.readouterr()
    assert "Traceback" not in captured.err and "serving" in captured.out


def test_other_m_case_study_finds_nintendos_order(capsys):
    # Nintendo's support page: unlock the end door, then go back to the Ice Beam room.
    assert main(["check", "levels-broken/other-m-sector-3.yaml"]) == 1
    out = capsys.readouterr().out
    assert "1 fatal move" in out and "Fatal move: go next_room->ice_beam_room#2" in out
    assert "do defeat_enemies, go enemy_room->next_room" in out
    assert main(["check", "levels/other-m-sector-3.yaml"]) == 0
