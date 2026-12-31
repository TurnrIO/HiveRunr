"""Checks the settings from .env when the API, a worker or the scheduler starts.

A setting the app cannot run without stops the start, with every problem listed
at once. Any other mistake is a warning, in the log and on the System page, and
the default value is used. Messages never contain the value of a secret.
"""
import logging
import os
import sys
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

log = logging.getLogger(__name__)

# Whole numbers: name → (default, lowest allowed value)
NUMBERS = {
    "DB_POOL_MIN":              (2, 1),
    "DB_POOL_MAX":              (10, 1),
    "EXECUTOR_MAX_WORKERS":     (8, 1),
    "SMTP_PORT":                (587, 1),
    "SMTP_TIMEOUT":             (30, 1),
    "WEBHOOK_RATE_LIMIT":       (60, 0),
    "WEBHOOK_RATE_WINDOW":      (60, 1),
    "SCHEDULER_LOCK_TTL_MS":    (45000, 1000),
    "SCHEDULER_LOCK_REFRESH_S": (15, 1),
    "SCHEDULER_STANDBY_POLL_S": (10, 1),
}
# Only the word "true" turns these on
FLAGS = ("ENABLE_RUN_SCRIPT", "EXECUTOR_PARALLEL", "ALLOW_SIGNUP")
# Settings that only work together
PAIRS = (
    ("RESEND_API_KEY", "RESEND_FROM"),
    ("AGENTMAIL_API_KEY", "AGENTMAIL_FROM"),
    ("GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET"),
    ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"),
    ("NOTION_CLIENT_ID", "NOTION_CLIENT_SECRET"),
)
UNSAFE_API_KEYS = ("dev_api_key", "change-me-before-deployment")


def _get(name: str) -> str:
    return os.environ.get(name, "").strip()


def _number(name: str) -> int | None:
    """The number that was set, or None when it is missing or not usable."""
    try:
        value = int(_get(name))
    except ValueError:
        return None
    return value if value >= NUMBERS[name][1] else None


def env_int(name: str) -> int:
    """A setting from NUMBERS, or its default when it is missing or not usable."""
    value = _number(name)
    return NUMBERS[name][0] if value is None else value


def email_service() -> str | None:
    """What HiveRunr sends its own emails with: "resend", "agentmail", or None. Resend goes first when both are set."""
    if _get("RESEND_API_KEY") and _get("RESEND_FROM"):
        return "resend"
    if _get("AGENTMAIL_API_KEY") and _get("AGENTMAIL_FROM"):
        return "agentmail"
    return None


def signup_open() -> bool:
    """Whether people may make their own account. It starts with a link by email, so email must be set up."""
    return _get("ALLOW_SIGNUP").lower() == "true" and email_service() is not None


def _is_url(value: str, schemes: tuple) -> bool:
    try:
        url = urlparse(value)
        url.port  # noqa: B018 — raises ValueError when it is not a number
    except ValueError:
        return False
    return url.scheme in schemes and bool(url.netloc or url.scheme == "unix")


def find_errors(api: bool = False) -> list[str]:
    """Problems that stop the start. API_KEY is only needed by the API."""
    errors = []
    for name, schemes, example in (
        ("DATABASE_URL", ("postgresql",), "postgresql://user:password@db:5432/hiverunr"),
        ("REDIS_URL", ("redis", "rediss", "unix"), "redis://redis:6379/0"),
    ):
        if not _get(name):
            errors.append(f"{name} is not set. Example: {name}={example}")
        elif not _is_url(_get(name), schemes):
            errors.append(f"{name} is not a valid address. It must look like {example}")
    if api and (not _get("API_KEY") or _get("API_KEY") in UNSAFE_API_KEYS):
        errors.append(
            "API_KEY is not set, or still has its example value. Generate one with: "
            "python3 -c \"import secrets; print(secrets.token_urlsafe(32))\""
        )
    return errors


def find_warnings() -> list[str]:
    """Settings that are ignored or don't do what was probably meant."""
    warnings = []
    for name, (default, lowest) in NUMBERS.items():
        if _get(name) and _number(name) is None:
            warnings.append(f"{name} must be a whole number of at least {lowest}; using {default} instead")
    if env_int("SCHEDULER_LOCK_REFRESH_S") * 2000 > env_int("SCHEDULER_LOCK_TTL_MS"):
        warnings.append(
            "SCHEDULER_LOCK_REFRESH_S must be less than half of SCHEDULER_LOCK_TTL_MS, "
            "or schedulers can take over from each other while running"
        )
    for name in FLAGS:
        if _get(name).lower() not in ("", "true", "false"):
            warnings.append(f"{name} must be true or false; it is off now")
    for pair in PAIRS:
        missing = [name for name in pair if not _get(name)]
        if len(missing) == 1:
            present = pair[0] if missing[0] == pair[1] else pair[1]
            warnings.append(f"{present} is set, but {missing[0]} is not; both are needed")
    if _get("ALLOW_SIGNUP").lower() == "true" and not signup_open():
        warnings.append("ALLOW_SIGNUP is on, but nobody can sign up until email is set up "
                        "(Resend or AgentMail): the address of a new user is checked with a link")
    for name in ("RESEND_FROM", "AGENTMAIL_FROM", "OWNER_EMAIL"):
        if _get(name) and "@" not in _get(name):
            warnings.append(f"{name} is not an email address")
    if _get("APP_URL") and not _is_url(_get("APP_URL"), ("http", "https")):
        warnings.append("APP_URL must start with http:// or https://; links in emails will not work")
    if _get("OLLAMA_URL") and not _is_url(_get("OLLAMA_URL"), ("http", "https")):
        warnings.append("OLLAMA_URL must start with http:// or https://; Ollama steps will not work")
    if _get("APP_TIMEZONE"):
        try:
            ZoneInfo(_get("APP_TIMEZONE"))
        except (KeyError, ValueError, OSError):  # KeyError: unknown name
            warnings.append("APP_TIMEZONE is not a known time zone. Example: Europe/London")
    if _get("SECRETS_PROVIDER").lower() not in ("", "aws", "vault"):
        warnings.append("SECRETS_PROVIDER must be aws or vault; it is ignored now")
    return warnings


def exit_on_errors(api: bool = False) -> None:
    """Stop the process when a required setting is missing or unusable."""
    errors = find_errors(api)
    if errors:
        # Plain text, because logging may not be set up yet
        print("\nHiveRunr cannot start. Correct these settings in .env:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        print("Then run: docker compose up -d\n", file=sys.stderr, flush=True)
        sys.exit(1)


def log_warnings() -> None:
    for warning in find_warnings():
        log.warning("settings: %s", warning)
