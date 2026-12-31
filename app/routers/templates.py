"""Templates router — flows to start from. See app/core/flow_templates.py for the format."""
import json

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.core.db import create_graph, get_graph_by_name, log_audit, save_graph_version, sync_graph_schedules
from app.core.flow_templates import fill_in, get_template, link_flows, load_templates
from app.deps import _check_admin, _require_writer, _resolve_workspace
from app.seeds import example_flow_id

router = APIRouter()


class UseTemplate(BaseModel):
    name: str = ""
    answers: dict[str, str] = {}


def _find(slug: str) -> dict:
    template = get_template(slug)
    if not template:
        raise HTTPException(404, f"Template '{slug}' not found")
    return template


@router.get("/api/templates")
def list_templates(request: Request):
    """List the templates, without their steps."""
    _check_admin(request)
    return [{
        "id":          t["slug"],
        "slug":        t["slug"],
        "name":        t["name"],
        "description": t["description"],
        "category":    t["category"],
        "tags":        t["tags"],
        "setup":       t["setup"],
        "node_count":  sum(n["type"] != "note" for n in t["graph_data"]["nodes"]),
        "step_types":  [n["type"] for n in t["graph_data"]["nodes"] if n["type"] != "note"],
    } for t in load_templates()]


@router.post("/api/templates/{slug}/use")
def use_template(slug: str, request: Request, body: UseTemplate = UseTemplate()):
    """Create a flow from a template. It stays switched off while something is not filled in."""
    user = _require_writer(request)
    template = _find(slug)
    workspace_id = _resolve_workspace(request, user)
    graph_data, complete = fill_in(template, body.answers)
    graph_data = link_flows(graph_data, lambda other: example_flow_id(other, workspace_id))

    base = name = body.name.strip() or template["name"]
    n = 2
    while get_graph_by_name(name, workspace_id):
        name = f"{base} {n}"
        n += 1

    g = create_graph(name, template["description"], json.dumps(graph_data), workspace_id=workspace_id, enabled=complete)
    sync_graph_schedules(g["id"], graph_data["nodes"])
    save_graph_version(g["id"], name, json.dumps(graph_data), note=f"Created from template: {template['name']}")
    log_audit(user["username"], "graph.create", "graph", g["id"], {"name": name, "template": slug},
              request.client.host if request.client else None)
    return {"id": g["id"], "name": name, "slug": g["slug"], "enabled": complete}


@router.get("/api/templates/{slug}")
def read_template(slug: str, request: Request):
    """One template, including its steps."""
    _check_admin(request)
    return _find(slug)
