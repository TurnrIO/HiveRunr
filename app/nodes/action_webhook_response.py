"""Answer Webhook action node: what the service that called the flow's webhook gets back.

The step only passes on its answer. The webhook endpoint waits for it, see
app/core/webhook_answer.py. In a run that was started otherwise it does nothing.
"""
from app.nodes._utils import StepError, _filled_json, _render, _value

NODE_TYPE = "action.webhook_response"
LABEL = "Answer Webhook"


def run(config, inp, context, logger, creds=None, **kwargs):
    status = _render(str(config.get("status") or "200"), context, creds).strip()
    if not (status.isascii() and status.isdigit() and (200 <= int(status) < 300 or 400 <= int(status) < 600)):
        raise StepError("Status must be a number from 200 to 299, or from 400 to 599")
    kind = config.get("type") or "json"
    text = config.get("body") or ""
    if kind == "text":
        body = _render(text, context, creds)
    elif not text.strip():
        body = inp
    elif isinstance(_value(text, context, creds), (dict, list)):
        body = _value(text, context, creds)
    else:
        body = _filled_json(text, "Answer", [] if text.lstrip().startswith("[") else {}, context, creds)
    logger.info("Answer Webhook: status %s", status)
    return {"status": int(status), "type": kind, "body": body}
