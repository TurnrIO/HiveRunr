"""The help in the step editor says what the steps really do."""
import inspect
import json
import re
from pathlib import Path

import pytest

from app.nodes import get_handler
from tests.test_canvas_fields import FIELDS, PARTS

FRONTEND = Path(__file__).parent.parent / "frontend/src/pages"
HELP = json.loads((FRONTEND / "canvas/stepHelp.json").read_text())
CREDENTIALS = set(re.findall(r'\{ label: "([^"]+)"', (FRONTEND / "admin/Credentials.jsx").read_text().split("USAGE_HINTS")[0]))
BODIES = dict(zip(PARTS[1::2], PARTS[2::2]))


def code(ntype):
    return inspect.getsource(inspect.getmodule(get_handler(ntype)))


def test_every_step_has_help():
    assert set(HELP) == {*FIELDS, "note"}
    assert len(CREDENTIALS) > 10


@pytest.mark.parametrize("ntype", FIELDS)
def test_help_matches_the_step(ntype):
    entry = HELP[ntype]
    operations = entry.get("operations", {})
    if operations:   # one text for each choice in the list, no more and no less
        choices = [re.findall(r'"([^"]+)"', c) for c in re.findall(r"options:\[([^\]]+)\]", BODIES[ntype])]
        assert list(operations) in choices
    else:            # a step that has operations explains them
        assert not re.search(r'k:"(operation|action|mode)"', BODIES[ntype])
    for part in (entry, *operations.values()):
        for name in part.get("output", ()):
            assert re.search(rf"""["']{name}["']""", code(ntype)), f"{name} is not in what the step passes on"


@pytest.mark.parametrize("ntype", FIELDS)
def test_help_names_the_right_credential(ntype):
    credential = HELP[ntype].get("credential")
    assert bool(credential) == any("credential" in f for f in FIELDS[ntype])
    if credential:
        assert credential["label"] in CREDENTIALS
        assert all(re.search(rf"""["']{k}["']""", code(ntype)) for k in credential.get("json", ()))


def test_help_names_credentials_that_exist():
    named = re.findall(r"\*\*([^*]+)\*\* credential", json.dumps(HELP))
    assert named and set(named) <= CREDENTIALS
