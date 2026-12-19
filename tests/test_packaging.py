from pathlib import Path

try:
    import tomllib
except ImportError:  # pragma: no cover - Python 3.10 compatibility
    import tomli as tomllib

import refinekey


def test_gui_entry_point_and_version_are_consistent():
    pyproject = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]

    assert project["name"] == "refinekey"
    assert project["gui-scripts"] == {"refinekey": "refinekey.cli:main"}
    assert "scripts" not in project
    assert refinekey.__version__ == project["version"]
