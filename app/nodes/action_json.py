"""JSON action node: read JSON text, or write it."""
import json

from app.nodes._utils import _MISSING, StepError, _fields_of, _lookup, _render, _text_from, _value

NODE_TYPE = "action.json"
LABEL = "JSON"


def run(config, inp, context, logger, creds=None, **kwargs):
    operation = config.get("operation") or "read"
    if operation == "write":
        data = _value(config.get("content"), context, creds) if (config.get("content") or "").strip() else inp
        text = json.dumps(data, ensure_ascii=False, default=str, indent=2 if config.get("layout") == "readable" else None)
        logger.info("JSON: wrote %d characters", len(text))
        return {"json": text}
    if operation != "read":
        raise StepError(f"Unknown operation: {operation}")

    data = _text_from(config.get("content"), inp, context, creds)
    if isinstance(data, str):   # what an HTTP Request got may have been read already
        try:
            data = json.loads(data)
        except json.JSONDecodeError as exc:
            raise StepError(f"This is not valid JSON (line {exc.lineno}, column {exc.colno}: {exc.msg})") from None
    if path := _render(config.get("path") or "", context, creds).strip():
        found = _lookup(data, path)
        if found is _MISSING:
            raise StepError(f'The JSON has no "{path}"{_fields_of(data)}')
        data = found
    logger.info("JSON: read")
    return {"data": data}
