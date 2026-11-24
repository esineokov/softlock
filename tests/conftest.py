import os
from pathlib import Path

os.environ["DO_NOT_TRACK"] = "1"
os.environ["RELATE_TELEMETRY"] = "0"


def pytest_configure(config):
    # pyproject sets --basetemp=.tmp/pytest; pytest creates only the last folder, so in a fresh
    # clone (no .tmp yet) every test using tmp_path would fail at setup.
    basetemp = config.option.basetemp
    if basetemp:
        Path(basetemp).resolve().parent.mkdir(parents=True, exist_ok=True)
