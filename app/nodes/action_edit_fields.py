"""Edit Fields action node: choose, rename and add fields of an object, or of every item in a list."""
from app.nodes._utils import StepError, _filled_json, _input_field, _list_from, _names

NODE_TYPE = "action.edit_fields"
LABEL = "Edit Fields"


def run(config, inp, context, logger, creds=None, **kwargs):
    """In this order: keep, remove, rename, add. What is added may use the fields as they were."""
    field = (config.get("field") or "").strip()
    value = inp if not field else None if "{{" in field else _input_field(inp, field)
    single = isinstance(value, dict)
    items = [value] if single else _list_from(field, inp, context, creds)
    for number, item in enumerate(items, 1):
        if not isinstance(item, dict):
            raise StepError(f"Item {number} is not an object with fields")

    keep, remove = _names(config.get("keep")), _names(config.get("remove"))
    rename = _filled_json(config.get("rename"), "Rename", {}, context, creds)
    known = {k for item in items for k in item}
    for name in (*keep, *remove, *rename):
        if items and name not in known:
            raise StepError(f'There is no field "{name}"; there is: {", ".join(sorted(map(str, known))[:12])}')

    result = []
    for item in items:
        new = {str(rename.get(k, k)): v for k, v in item.items() if (not keep or k in keep) and k not in remove}
        new.update(_filled_json(config.get("add"), "Add or change", {}, {**context, "item": item}, creds))
        result.append(new)
    logger.info("Edit Fields: %d item(s)", len(result))
    return result[0] if single else {"items": result, "count": len(result)}
