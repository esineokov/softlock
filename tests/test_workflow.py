import pathlib

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_workflow_runs_the_gate():
    wf = yaml.safe_load((ROOT / ".github/workflows/softlock.yml").read_text(encoding="utf-8"))
    steps = " ".join(s.get("run", "") for j in wf["jobs"].values() for s in j["steps"])
    assert "softlock check levels --stores stores --verify-store" in steps
    assert "softlock check levels-broken --expect levels-broken/expected.yaml" in steps
    assert "pytest" in steps
    assert wf["env"]["DO_NOT_TRACK"] == "1"
    assert "diff=json" in (ROOT / ".gitattributes").read_text(encoding="utf-8")
