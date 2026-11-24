import pathlib

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent

GATE = [
    "softlock check levels --stores stores --verify-store",
    "softlock check levels-broken --expect levels-broken/expected.yaml",
    "pytest -q",
]


def _workflow() -> dict:
    return yaml.safe_load((ROOT / ".github/workflows/softlock.yml").read_text(encoding="utf-8"))


def test_workflow_runs_the_gate():
    wf = _workflow()
    # PyYAML parses the bare `on:` key as boolean True.
    triggers = wf.get(True, wf.get("on"))
    assert {"push", "pull_request"} <= set(triggers)
    assert wf["permissions"] == {"contents": "read"}
    assert wf["env"]["DO_NOT_TRACK"] == "1"
    assert wf["env"]["RELATE_TELEMETRY"] == "0"

    (job,) = wf["jobs"].values()
    assert job["runs-on"] == "ubuntu-latest"
    assert job["timeout-minutes"] == 15
    steps = job["steps"]
    setup = next(s for s in steps if s.get("uses", "").startswith("actions/setup-python@"))
    assert setup["with"]["python-version"] == "3.12"

    runs = [s.get("run") for s in steps]
    assert "pip install -e . pytest" in runs
    positions = [runs.index(cmd) for cmd in GATE]
    assert positions == sorted(positions) and positions[0] > runs.index("pip install -e . pytest")
    for i in positions:  # gate steps must not be neutralised
        assert "continue-on-error" not in steps[i] and "if" not in steps[i]


def test_gitattributes_keeps_stores_exact_and_diffable():
    lines = [
        " ".join(line.split())
        for line in (ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert "stores/** -text" in lines
    assert "stores/**/graph.json diff=json" in lines
