"""Group action node: put the items that have the same value together, and add up numbers in each group."""
import json

from app.nodes._utils import _MISSING, StepError, _list_from, _lookup, _names, _number, _render

NODE_TYPE = "action.group"
LABEL = "Group"


def _sum(items: list, name: str):
    values = [v for v in (_lookup(item, name) for item in items) if v is not _MISSING and v is not None and v != ""]
    numbers = [_number(v) for v in values]
    if None in numbers:
        raise StepError(f'"{name}" cannot be added up: {str(values[numbers.index(None)])[:40]!r} is not a number')
    total = sum(numbers)
    return int(total) if total == int(total) else float(total)


def run(config, inp, context, logger, creds=None, **kwargs):
    items = _list_from(config.get("field"), inp, context, creds)
    by = _render(config.get("by") or "", context, creds).strip()
    if not by:
        raise StepError("Group by is empty: which field must be the same?")
    totals = _names(config.get("totals"))
    for name in (by, *totals):
        if items and all(_lookup(item, name) is _MISSING for item in items):
            raise StepError(f'No item has a field "{name}"')

    groups = {}
    for item in items:
        value = _lookup(item, by)
        value = None if value is _MISSING else value
        groups.setdefault(json.dumps(value, sort_keys=True, default=str), (value, []))[1].append(item)
    result = [{"key": value, "count": len(members), "totals": {name: _sum(members, name) for name in totals},
               "items": members} for value, members in groups.values()]
    logger.info("Group: %d item(s) in %d group(s)", len(items), len(result))
    return {"items": result, "count": len(result)}
