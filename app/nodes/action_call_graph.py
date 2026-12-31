"""Call Sub-flow action node."""
import json
import logging
from app.nodes._utils import StepError, _json_setting, _render

logger = logging.getLogger(__name__)

NODE_TYPE = "action.call_graph"
LABEL = "Call Sub-flow"


def sub_flow_id(config: dict) -> str:
    """The flow a step calls, as written in its settings. Older flows may use target_graph_id."""
    return str(config.get('graph_id') or config.get('target_graph_id') or '').strip()


def _output(sub: dict, graph_data: dict) -> dict:
    """The output of every step under its ID, and the fields of the last step on top."""
    output = {k: v for k, v in sub['context'].items() if not k.startswith('__')}
    sources = {e.get('source') for e in graph_data.get('edges', [])}
    sources |= {n['id'] for n in graph_data.get('nodes', []) if n.get('type') == 'note'}   # not a step
    last = [v for k, v in sub['results'].items()
            if k not in sources and not (isinstance(v, dict) and v.get('__skipped'))]
    if len(last) == 1:
        output.update(last[0] if isinstance(last[0], dict) else {'result': last[0]})
    return output


def run(config, inp, context, logger, creds=None, **kwargs):
    """Run another flow of the same workspace and wait for it."""
    from app.core.db import get_graph, get_graph_by_slug
    from app.core.executor import run_graph

    target = str(_render(sub_flow_id(config), context, creds)).strip()
    if not target:
        raise StepError("Flow ID is empty")
    payload = _json_setting(_render(config.get('payload'), context, creds), "Payload", {})
    if isinstance(inp, dict):
        payload = {**inp, **payload}

    workspace_id = kwargs.get('workspace_id')
    if target.isascii() and target.isdecimal() and len(target) < 10:
        g = get_graph(int(target))
    else:
        g = get_graph_by_slug(target, workspace_id=workspace_id)
    # The sub-flow gets the credentials of its workspace: never leave the one of the calling flow
    if not g or g.get('workspace_id') != workspace_id:
        raise StepError(f'There is no flow with the ID "{target}" in this workspace')
    if not g.get('enabled', True):
        raise StepError(f'The flow "{g["name"]}" is switched off')

    logger.info("Call Sub-flow: running %s", g['name'])
    graph_data = json.loads(g.get('graph_json') or '{}')
    try:
        sub = run_graph(graph_data, initial_payload=payload, logger=logger,
                        _depth=kwargs.get('_depth', 0) + 1, workspace_id=workspace_id,
                        task_id=context.get('__task_id'))
    except Exception as exc:
        raise StepError(f'The flow "{g["name"]}" failed: {exc}') from exc
    return _output(sub, graph_data)
