"""Sending email with Resend, for HiveRunr's own emails and for the Resend step.

API: https://resend.com/docs/api-reference/emails/send-email
"""
import logging
import time
import uuid

import httpx

log = logging.getLogger(__name__)

API = "https://api.resend.com"
ATTEMPTS = 4
LONGEST_WAIT = 5   # seconds


class ResendError(RuntimeError):
    """What Resend answered, in words for the person who set it up."""

    def __init__(self, message: str, name: str = ""):
        super().__init__(message)
        self.name = name


def ask(api_key: str, method: str, path: str, **kw) -> dict:
    """One request. Raises ResendError when it is refused or cannot be made."""
    headers = {"Authorization": f"Bearer {api_key}", "User-Agent": "HiveRunr", **kw.pop("headers", {})}
    for attempt in range(1, ATTEMPTS + 1):
        try:
            answer = httpx.request(method, API + path, headers=headers, timeout=20, **kw)
        except (httpx.HTTPError, UnicodeEncodeError) as exc:   # the second: a key with a strange character in it
            raise ResendError(f"Resend cannot be reached ({type(exc).__name__})") from None
        try:
            body = answer.json()
        except ValueError:
            body = {}
        body = body if isinstance(body, dict) else {}
        if answer.is_success:
            return body
        name = str(body.get("name") or "")
        # Too fast, not too many: a loop easily passes the 10 requests a second Resend allows
        if name == "rate_limit_exceeded" and attempt < ATTEMPTS:
            time.sleep(_wait(answer.headers.get("retry-after")))
            continue
        raise ResendError(f"Resend refused it: {body.get('message') or f'HTTP {answer.status_code}'}", name)
    raise AssertionError("not reached")


def _wait(retry_after: str | None) -> float:
    try:
        return min(max(float(retry_after or 1), 0.2), LONGEST_WAIT)
    except ValueError:
        return 1


def send(api_key: str, message: dict) -> str:
    """Send one email and return its ID. The fields of message are those of the API."""
    # The same key for every attempt, so that a repeated request does not send it twice
    return str(ask(api_key, "POST", "/emails", json=message, headers={"Idempotency-Key": uuid.uuid4().hex}).get("id", ""))
