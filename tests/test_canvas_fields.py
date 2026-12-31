"""Every setting the canvas offers for a step is one that the step reads."""
import inspect
import re
from pathlib import Path

import pytest

from app.nodes import get_handler

SOURCE = (Path(__file__).parent.parent / "frontend/src/pages/canvas/nodeDefs.js").read_text()
PARTS = re.split(r'^  "((?:trigger|action)\.\w+)"\s*:', SOURCE.split('\n  "note"')[0], flags=re.M)
FIELDS = {t: re.findall(r'\{\s*k:\s*"(\w+)"', body) for t, body in zip(PARTS[1::2], PARTS[2::2])}

# Read by the scheduler and the webhook endpoint
ELSEWHERE = {"trigger.cron": {"cron", "timezone", "description"},
             "trigger.webhook": {"description", "secret", "allowed_origins"}}


def test_the_canvas_has_steps():
    assert len(FIELDS) > 30


@pytest.mark.parametrize("ntype", FIELDS)
def test_step_reads_its_fields(ntype):
    code = inspect.getsource(inspect.getmodule(get_handler(ntype)))
    if "_chosen_token(" in code:   # reads the credential for the step
        code += '"credential"'
    if "_icloud.account(" in code:
        code += '"credential"'
    if "_ai.key_for(" in code:
        code += '"credential", "api_key"'
    unread = {k for k in FIELDS[ntype] if not re.search(rf"""["']{k}["']""", code)}
    assert unread == ELSEWHERE.get(ntype, set())
