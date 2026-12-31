"""Resend action node: send an email with resend.com."""
import base64
import json

from app.core import resend
from app.nodes._mail import addresses, attachment
from app.nodes._utils import StepError, _chosen_token, _render, _resolve_cred_raw

NODE_TYPE = "action.resend"
LABEL = "Resend"

MOST_RECIPIENTS = 50


def _default_sender(config: dict, context: dict, creds: dict) -> str:
    """The sender in the credential, if it has one."""
    raw = _resolve_cred_raw(_render(config.get("credential") or "", context, creds).strip(), creds)
    try:
        return str(json.loads(raw or "{}").get("from") or "").strip()
    except (ValueError, AttributeError):   # only a key
        return ""


def run(config, inp, context, logger, creds=None, **kwargs):
    """Send one email, with an attachment if there is one."""
    def setting(name):
        return _render(config.get(name) or "", context, creds).strip()

    api_key = _chosen_token(config, "api_key", context, creds, "Resend")
    sender = setting("from") or _default_sender(config, context, creds)
    if "@" not in sender:
        raise StepError("From needs an email address of a domain that is verified at Resend, "
                        "in the step or in the credential")
    message = {"from": sender, "to": addresses(setting("to"), "To", MOST_RECIPIENTS, "Resend"), "subject": setting("subject")}
    if not message["to"]:
        raise StepError("To is empty")
    if not message["subject"]:
        raise StepError("Subject is empty")
    for name in ("html", "text"):
        if setting(name):
            message[name] = setting(name)
    if not (message.keys() & {"html", "text"}):
        raise StepError("The email is empty: fill in HTML or Text")
    for name, label in (("cc", "Cc"), ("bcc", "Bcc"), ("reply_to", "Reply to")):
        if people := addresses(setting(name), label, MOST_RECIPIENTS, "Resend"):
            message[name] = people
    if setting("scheduled_at"):
        message["scheduled_at"] = setting("scheduled_at")
    file = _render(config.get("attachment") or "", context, creds)
    if file.strip():
        content = attachment(setting("filename"), file, setting("attachment_is"))
        message["attachments"] = [{"filename": setting("filename"), "content": base64.b64encode(content).decode()}]

    logger.info("Resend: sending to %d address(es)", len(message["to"]))
    try:
        email_id = resend.send(api_key, message)
    except resend.ResendError as exc:
        raise StepError(str(exc)) from None
    return {"sent": True, "id": email_id, "to": message["to"], "subject": message["subject"]}
