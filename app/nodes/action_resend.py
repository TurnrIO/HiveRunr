"""Resend action node: send an email with resend.com."""
import base64
import binascii
import json
import re

from app.core import resend
from app.nodes._utils import StepError, _chosen_token, _json_setting, _render, _resolve_cred_raw

NODE_TYPE = "action.resend"
LABEL = "Resend"

MOST_RECIPIENTS = 50


def _addresses(text: str, name: str) -> list[str]:
    """Addresses separated by commas, or a list that was filled in."""
    if text.lstrip().startswith("["):
        parts = [str(a) for a in _json_setting(text, name, [])]
    else:
        parts = re.split(r',(?=(?:[^"]*"[^"]*")*[^"]*$)', text)   # a comma in "Doe, Jane" <…> does not count
    parts = [p.strip() for p in parts if p.strip()]
    for part in parts:
        if "@" not in part:
            raise StepError(f'{name} has something that is not an email address: "{part[:80]}"')
    if len(parts) > MOST_RECIPIENTS:
        raise StepError(f"{name} has {len(parts)} addresses; Resend allows {MOST_RECIPIENTS}. Use a Loop to send more")
    return parts


def _default_sender(config: dict, context: dict, creds: dict) -> str:
    """The sender in the credential, if it has one."""
    raw = _resolve_cred_raw(_render(config.get("credential") or "", context, creds).strip(), creds)
    try:
        return str(json.loads(raw or "{}").get("from") or "").strip()
    except (ValueError, AttributeError):   # only a key
        return ""


def _attachment(name: str, content: str, kind: str) -> dict:
    if not name:
        raise StepError("The attachment needs a file name, such as report.csv")
    if kind == "base64":
        content = re.sub(r"\s", "", content)
        try:
            base64.b64decode(content, validate=True)
        except binascii.Error:
            raise StepError("The attachment is not base64. Choose text if it is ordinary text") from None
    else:
        content = base64.b64encode(content.encode()).decode()
    return {"filename": name, "content": content}


def run(config, inp, context, logger, creds=None, **kwargs):
    """Send one email, with an attachment if there is one."""
    def setting(name):
        return _render(config.get(name) or "", context, creds).strip()

    api_key = _chosen_token(config, "api_key", context, creds, "Resend")
    sender = setting("from") or _default_sender(config, context, creds)
    if "@" not in sender:
        raise StepError("From needs an email address of a domain that is verified at Resend, "
                        "in the step or in the credential")
    message = {"from": sender, "to": _addresses(setting("to"), "To"), "subject": setting("subject")}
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
        if addresses := _addresses(setting(name), label):
            message[name] = addresses
    if setting("scheduled_at"):
        message["scheduled_at"] = setting("scheduled_at")
    attachment = _render(config.get("attachment") or "", context, creds)
    if attachment.strip():
        message["attachments"] = [_attachment(setting("filename"), attachment, setting("attachment_is"))]

    logger.info("Resend: sending to %d address(es)", len(message["to"]))
    try:
        email_id = resend.send(api_key, message)
    except resend.ResendError as exc:
        raise StepError(str(exc)) from None
    return {"sent": True, "id": email_id, "to": message["to"], "subject": message["subject"]}
