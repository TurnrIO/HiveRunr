"""Sort action node: put a list in order, and keep only the first items if asked."""
import json

from app.nodes._utils import _MISSING, StepError, _list_from, _lookup, _number, _render

NODE_TYPE = "action.sort"
LABEL = "Sort"


def run(config, inp, context, logger, creds=None, **kwargs):
    items = _list_from(config.get("field"), inp, context, creds)
    by = _render(config.get("by") or "", context, creds).strip()
    values = [_lookup(item, by) if by else item for item in items]
    if by and items and all(v is _MISSING for v in values):
        raise StepError(f'No item has a field "{by}"')

    empty = [v is _MISSING or v is None or v == "" for v in values]
    filled = [i for i in range(len(items)) if not empty[i]]
    numbers = {i: _number(values[i]) for i in filled}
    if all(n is not None for n in numbers.values()):
        key = numbers.get
    else:
        def key(i):
            v = values[i]
            return (v if isinstance(v, str) else json.dumps(v, sort_keys=True, default=str)).casefold()
    order = sorted(filled, key=key, reverse=config.get("order") == "descending")
    result = [items[i] for i in order] + [items[i] for i in range(len(items)) if empty[i]]

    if limit := _render(str(config.get("limit") or ""), context, creds).strip():
        if not (limit.isascii() and limit.isdigit()):
            raise StepError("Keep only the first must be a whole number")
        result = result[:int(limit)]
    logger.info("Sort: %d item(s)", len(result))
    return {"items": result, "count": len(result), "total": len(items)}
