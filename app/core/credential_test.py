"""Find out whether a saved credential works, for the Test button.

Where possible this runs the step that uses the credential with a harmless
instruction, so a credential that passes also works in a flow. Nothing is sent
or changed.
"""
import json
import logging
import re
import smtplib

import anthropic
import httpx
from botocore.exceptions import ClientError

from app.nodes import (action_http_request, action_icloud_mail, action_llm_call, action_mongodb, action_postgres, action_s3,
                       action_send_email, action_sftp, action_ssh, trigger_email)
from app.nodes import _ai, _icloud
from app.nodes._utils import StepError, _token_from, hide_address
from app.core import resend
from app.core.smtp import open_smtp

log = logging.getLogger(__name__)


class CannotTest(Exception):
    """Using the credential is the only way to find out."""


def _run(step, secret: str, **config):
    out = step.run({"credential": "tested", **config}, {}, {}, log, {"tested": secret})
    if out.get("__error"):
        raise StepError(out["__error"])


def _ssh(secret, fields):
    _run(action_ssh, secret, command="exit")


def _sftp(secret, fields):
    _run(action_sftp, secret, operation="stat", remote_path="/", timeout="15")


def _sql(secret, fields):
    _run(action_postgres, secret, query="SELECT 1")


def _imap(secret, fields):
    _run(trigger_email, secret, search_criteria="SINCE 01-Jan-2100")


def _smtp(secret, fields):
    host, port = fields.get("host"), int(fields.get("port") or 587)
    if not host:
        raise StepError("The credential has no host")
    action_send_email._check_ssrf(host)
    user, password = fields.get("user", ""), fields.get("pass", "")
    with open_smtp(host, port, user, password, timeout=15):
        pass
    if not (user and password):
        return "Connected, without signing in: the credential has no user name or password"


def _mongodb(secret, fields):
    client = action_mongodb._get_client(action_mongodb._connection_uri({"credential": "tested"}, {}, {"tested": secret}))
    try:
        client.admin.command("ping")
    finally:
        client.close()


def _aws(secret, fields):
    storage = action_s3._make_client(fields, timeout=10)
    if not fields.get("endpoint_url"):
        import boto3
        from botocore.config import Config
        keys = storage._get_credentials()
        client = boto3.client("sts", aws_access_key_id=keys.access_key, aws_secret_access_key=keys.secret_key,
                              region_name=storage.meta.region_name, config=Config(connect_timeout=10, read_timeout=10))
        return f"Signed in to AWS account {client.get_caller_identity()['Account']}"
    try:
        storage.list_buckets()
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") != "AccessDenied":
            raise
        raise CannotTest("The server answers, but this key may not list buckets. Try it in an S3 step") from None


def _ask(service: str, method: str, url: str, **kw) -> httpx.Response:
    answer = httpx.request(method, url, timeout=15, **kw)
    if answer.status_code in (400, 401, 403, 404):
        raise StepError(f"{service} refused it (HTTP {answer.status_code})")
    answer.raise_for_status()
    return answer


def _bearer(secret: str) -> dict:
    return {"Authorization": f"Bearer {_token_from(secret)}"}


def _telegram(secret, fields):
    bot = _ask("Telegram", "GET", f"https://api.telegram.org/bot{_token_from(secret)}/getMe").json()["result"]
    return f"Signed in as @{bot.get('username')}"


def _openai(secret, fields):
    base = (fields.get("base_url") or "https://api.openai.com/v1").rstrip("/")
    action_llm_call._check_ssrf(base)
    _ask("The service", "GET", f"{base}/models", headers=_bearer(secret))


def _claude(secret, fields):
    try:
        with anthropic.Anthropic(api_key=_token_from(secret), timeout=15, max_retries=0) as client:
            client.models.list(limit=1)
    except anthropic.AuthenticationError:
        raise StepError("Claude refused the API key") from None


def _gemini(secret, fields):
    _ask("Gemini", "GET", f"{_ai.GEMINI}/models?pageSize=1", headers={"x-goog-api-key": _token_from(secret)})


def _icloud_account(secret, fields):
    account = _icloud.account({"credential": "tested"}, {}, {"tested": secret})
    with _icloud.Calendars(**account, timeout=15) as icloud:
        names = [c["name"] for c in icloud.all()]
    try:
        with action_icloud_mail.open_mailbox(account, timeout=15):
            pass
    except StepError as exc:
        return f"The calendars work, but mail does not. {exc}"
    return f"Mail and calendars work. Calendars: {', '.join(names[:8]) or 'none'}"


def _github(secret, fields):
    return f"Signed in as {_ask('GitHub', 'GET', 'https://api.github.com/user', headers=_bearer(secret)).json()['login']}"


def _notion(secret, fields):
    _ask("Notion", "GET", "https://api.notion.com/v1/users/me", headers={**_bearer(secret), "Notion-Version": "2022-06-28"})


def _google(secret, fields):
    try:
        _ask("Google", "POST", "https://oauth2.googleapis.com/tokeninfo", data={"access_token": _token_from(secret)})
    except StepError:
        raise StepError("The sign-in at Google has expired. Connect it again") from None


def _resend(secret, fields):
    try:
        domains = resend.ask(_token_from(secret), "GET", "/domains").get("data") or []
    except resend.ResendError as exc:
        if exc.name == "restricted_api_key" and "only send" in str(exc):
            return "The key works. It may only send, so your domain could not be checked"
        raise
    verified = [d["name"] for d in domains if d.get("status") == "verified"]
    if not verified:
        return "The key works, but no domain is verified at Resend yet: until then you can only send to yourself"
    return f"The key works. Verified: {', '.join(verified[:5])}"


def _webhook(secret, fields):
    url = fields.get("webhook_url") or fields.get("url") or ("" if fields else secret.strip())
    if not url:
        raise StepError("The credential has no webhook URL")
    action_http_request._check_url_ssrf(url)
    site = httpx.URL(url)
    if site.scheme == "https" and site.host in ("discord.com", "discordapp.com"):
        return f"Discord knows this webhook: {_ask('Discord', 'GET', url).json().get('name')}"
    if site.scheme == "https" and site.host == "hooks.slack.com":
        # Slack refuses an empty message in another way than an unknown address
        answer = httpx.post(url, json={}, timeout=15)
        if answer.status_code == 400 and answer.text in ("no_text", "invalid_payload"):
            return "Slack knows this webhook"
        raise StepError(f"Slack refused it ({answer.text[:60] or answer.status_code})")
    raise CannotTest("The only way to test this webhook is to send something. Try it in a step")


TESTS = {
    "ssh": _ssh, "sftp": _sftp, "postgres": _sql, "mysql": _sql, "mongodb": _mongodb, "imap": _imap, "smtp": _smtp,
    "aws": _aws, "telegram": _telegram, "openai_api": _openai, "anthropic": _claude, "gemini": _gemini, "slack": _webhook, "webhook": _webhook,
    "github_oauth": _github, "google_oauth": _google, "notion_oauth": _notion, "resend": _resend, "icloud": _icloud_account,
}


def _kind(type_: str, secret: str, fields: dict) -> str:
    """What to test. A generic secret can be recognised by what it holds."""
    if type_ in TESTS:
        return type_
    if type_ == "generic":
        address = str(fields.get("uri") or fields.get("connection_string") or ("" if fields else secret)).strip()
        if address.startswith(("mongodb://", "mongodb+srv://")):
            return "mongodb"
        if fields.get("dsn") or (fields.get("host") and fields.get("database")):
            return "postgres"
        if (fields.get("access_key_id") or fields.get("access_key")) and (fields.get("secret_access_key") or fields.get("secret_key")):
            return "aws"
    raise CannotTest("This credential does not say which service it is for. Try it in a step")


def _explain(exc: Exception) -> str:
    """The reason in one line, without addresses that hold a token."""
    if isinstance(exc, ClientError):
        error = exc.response.get("Error", {})
        return f"Refused: {error.get('Message') or error.get('Code')}"
    if isinstance(exc, smtplib.SMTPResponseException):
        text = exc.smtp_error.decode(errors="replace") if isinstance(exc.smtp_error, bytes) else exc.smtp_error
        return f"The mail server refused it: {exc.smtp_code} {text}"
    text = hide_address(exc)
    if "could not resolve" in text or "Name or service not known" in text or "name resolution" in text:
        return "The host name cannot be found"
    if re.search("SSRF|blocked IP|internal IP", text):
        return "The address is on a private network, which steps may not use"
    return text or type(exc).__name__


def check_credential(type_: str, secret: str) -> dict:
    """Returns {ok, message}. ok is None when the credential cannot be tested on its own."""
    try:
        fields = json.loads(secret)
    except ValueError:
        fields = {}
    fields = fields if isinstance(fields, dict) else {}
    try:
        return {"ok": True, "message": TESTS[_kind(type_ or "generic", secret, fields)](secret, fields) or "It works"}
    except CannotTest as exc:
        return {"ok": None, "message": str(exc)}
    except Exception as exc:   # whatever went wrong is the result of the test
        message = " ".join(_explain(exc).split())[:300]
        log.info("credential test failed: %s", type(exc).__name__)
        return {"ok": False, "message": message}
