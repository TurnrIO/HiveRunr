"""The version is written in several files; they must agree."""
import json
import re
from pathlib import Path

from app._version import __version__

ROOT = Path(__file__).parent.parent


def test_every_file_has_the_same_version():
    assert f'version = "{__version__}"' in (ROOT / "pyproject.toml").read_text()
    for name in ("package.json", "package-lock.json"):
        assert json.loads((ROOT / "frontend" / name).read_text())["version"] == __version__


def test_changelog_describes_the_version():
    released = re.findall(r"^## \[(\d+\.\d+\.\d+)\]", (ROOT / "CHANGELOG.md").read_text(), re.M)
    assert released[0] == __version__
