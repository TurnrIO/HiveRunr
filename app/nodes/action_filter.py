"""Filter / map action node."""
import logging
import re as _re
from app.nodes._utils import _input_field, _render, _safe_eval, StepError

logger = logging.getLogger(__name__)

NODE_TYPE = "action.filter"
LABEL = "Filter"


def run(config, inp, context, logger, creds=None, **kwargs):
    """Filter items in a list based on an expression."""
    field = config.get('field', '')
    expr = _render(config.get('expression', 'True'), context, creds)
    items = _input_field(inp, field)

    if not isinstance(items, list):
        items = [items]

    local_vars = {'item': None, 'context': context, 'input': inp, 're': _re}
    kept = []
    for number, item in enumerate(items, 1):
        try:
            if _safe_eval(expr, {**local_vars, 'item': item}):
                kept.append(item)
        except Exception as e:
            raise StepError(f"The filter does not work for item {number}: {type(e).__name__}: {e}") from e

    logger.info("Filter: completed — kept %s/%s items", len(kept), len(items))
    return {'items': kept, 'count': len(kept), 'total': len(items)}

