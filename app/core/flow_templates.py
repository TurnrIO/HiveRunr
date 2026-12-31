"""The flow templates in app/templates/.

Each JSON file holds name, description, category, tags and graph_data, plus:
  example  true for the flows every new install starts with; they need no setup
  setup    what the user has to fill in: [{key, kind, label, ...}]
           kind "credential"  key is the credential name used in the steps, types the kinds that fit
           kind "text"        key is a placeholder such as YOUR_URL
A Call Sub-flow step may name another template, as "template:<slug>", see link_flows().
"""
import json
import logging
import pathlib

log = logging.getLogger(__name__)

TEMPLATES_DIR = pathlib.Path(__file__).parent.parent / "templates"


def load_templates() -> list[dict]:
    templates = []
    for path in sorted(TEMPLATES_DIR.glob("*.json")):
        try:
            data = json.loads(path.read_text())
            templates.append({"category": "General", "description": "", "tags": [], "setup": [], **data, "slug": path.stem})
        except (ValueError, OSError) as exc:
            log.warning("Failed to load template %s: %s", path, exc)
    return templates


def get_template(slug: str) -> dict | None:
    return next((t for t in load_templates() if t["slug"] == slug), None)


def link_flows(graph_data: dict, flow_id) -> dict:
    """Replace "template:<slug>" in Call Sub-flow steps by flow_id(slug), the ID of the flow made from it."""
    graph_data = json.loads(json.dumps(graph_data))
    for node in graph_data["nodes"]:
        config = (node.get("data") or {}).get("config") or {}
        kind, _, slug = str(config.get("graph_id") or "").partition(":")
        if node["type"] == "action.call_graph" and kind == "template":
            config["graph_id"] = str(flow_id(slug))
    return graph_data


def fill_in(template: dict, answers: dict) -> tuple[dict, bool]:
    """Put the user's answers into the flow. Returns (graph_data, whether nothing is missing)."""
    given = {s["key"]: str(answers.get(s["key"]) or "").strip() for s in template["setup"]}

    def replace(value):
        if isinstance(value, dict):
            return {k: replace(v) for k, v in value.items()}
        if isinstance(value, list):
            return [replace(v) for v in value]
        if isinstance(value, str):
            for key, answer in given.items():
                if answer:
                    value = value.replace(key, answer)
        return value

    return replace(template["graph_data"]), all(given.values())
