"""Example flows: the templates in app/templates/ marked "example": true."""
import json
import logging

from app.core.db import create_graph, get_default_workspace, get_graph_by_name, get_setting, set_setting
from app.core.flow_templates import get_template, link_flows, load_templates

log = logging.getLogger(__name__)


def example_templates() -> list[dict]:
    return [t for t in load_templates() if t.get("example")]


def example_flow_id(slug: str, workspace_id: int) -> int:
    """The flow of this example in the workspace, which is created when it is missing."""
    t = get_template(slug)
    flow = get_graph_by_name(t["name"], workspace_id)
    return (flow or _create(t, workspace_id))["id"]


def _create(t: dict, workspace_id: int) -> dict:
    graph_data = link_flows(t["graph_data"], lambda slug: example_flow_id(slug, workspace_id))
    return create_graph(t["name"], t["description"], json.dumps(graph_data), workspace_id=workspace_id, is_example=True)


def seed_example_graphs(workspace_id: int) -> int:
    """Create the example flows this workspace is missing. Returns how many were created."""
    seeded = 0
    for t in [t for t in example_templates() if not get_graph_by_name(t["name"], workspace_id)]:
        try:
            example_flow_id(t["slug"], workspace_id)   # may be there by now: another example calls it
            seeded += 1
        except (ValueError, TypeError, OSError, RuntimeError) as e:
            log.warning("Could not create example '%s': %s", t["name"], e)
    return seeded


def seed_new_install() -> None:
    """Create the example flows once, so that deleted ones stay deleted."""
    if get_setting("examples_seeded"):
        return
    workspace = get_default_workspace()
    if workspace:
        seed_example_graphs(workspace["id"])
        set_setting("examples_seeded", "1")
