"""Every output shown after `$ softlock ...` in the documents is what the command prints today."""

import re
import shlex
from pathlib import Path

import pytest

from softlock.cli import main

ROOT = Path(__file__).resolve().parent.parent
PAGES = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
# the other commands print paths, times or an address, or keep running
RUN = ("check", "solve", "explain", "suggest", "query")


def _shown() -> list[tuple[str, str, str]]:
    out = []
    for page in PAGES:
        for block in re.findall(r"^```\n(\$ softlock .*?)^```", page.read_text(encoding="utf-8"), re.DOTALL | re.MULTILINE):
            for part in re.split(r"^(?=\$ )", block, flags=re.MULTILINE):
                command, _, output = part.partition("\n")
                if command.startswith("$ softlock ") and command.split()[2] in RUN:
                    out.append((page.name, command[len("$ softlock "):], output.strip("\n")))
    return out


SHOWN = _shown()


def test_the_documents_show_outputs():
    assert len(SHOWN) >= 10 and {command.split()[0] for _, command, _ in SHOWN} == set(RUN)


@pytest.mark.parametrize("page,command,output", SHOWN, ids=[f"{p}:{c[:60]}" for p, c, _ in SHOWN])
def test_a_shown_output_is_the_real_one(page, command, output, capsys, monkeypatch):
    monkeypatch.chdir(ROOT)
    main(shlex.split(command))
    assert capsys.readouterr().out.strip("\n") == output
