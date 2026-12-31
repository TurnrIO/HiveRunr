"""Split action node: a list into batches, or a text into a list."""
from app.nodes._utils import StepError, _list_from, _render, _text_from

NODE_TYPE = "action.split"
LABEL = "Split"


def run(config, inp, context, logger, creds=None, **kwargs):
    operation = config.get("operation") or "batches"
    if operation == "batches":
        items = _list_from(config.get("field"), inp, context, creds)
        size = _render(str(config.get("size") or "10"), context, creds).strip()
        if not (size.isascii() and size.isdigit() and int(size)):
            raise StepError("Items in a batch must be a whole number above 0")
        size = int(size)
        result = [items[i:i + size] for i in range(0, len(items), size)]
    elif operation == "text":
        text = _text_from(config.get("text"), inp, context, creds)
        separator = (config.get("separator") or "\\n").replace("\\n", "\n").replace("\\t", "\t")
        result = [part.strip() for part in str(text).split(separator) if part.strip()]
    else:
        raise StepError(f"Unknown operation: {operation}")
    logger.info("Split: %d part(s)", len(result))
    return {"items": result, "count": len(result)}
