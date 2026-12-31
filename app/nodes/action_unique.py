"""Remove Duplicates action node."""
import json

from app.nodes._utils import _MISSING, StepError, _list_from, _lookup, _names

NODE_TYPE = "action.unique"
LABEL = "Remove Duplicates"


def run(config, inp, context, logger, creds=None, **kwargs):
    items = _list_from(config.get("field"), inp, context, creds)
    by = _names(config.get("by"))
    for name in by:
        if items and all(_lookup(item, name) is _MISSING for item in items):
            raise StepError(f'No item has a field "{name}"')

    def same(item):
        parts = [_lookup(item, name) for name in by] if by else [item]
        return json.dumps([None if p is _MISSING else p for p in parts], sort_keys=True, default=str)

    last = config.get("keep") == "last"
    found = {}
    for item in reversed(items) if last else items:
        found.setdefault(same(item), item)
    result = list(found.values())
    if last:
        result.reverse()
    logger.info("Remove Duplicates: kept %d of %d", len(result), len(items))
    return {"items": result, "count": len(result), "removed": len(items) - len(result)}
