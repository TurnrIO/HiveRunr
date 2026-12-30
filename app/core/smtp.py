"""Shared SMTP send helper.

Auto-selects the connection mode based on port:
  465        → SMTP_SSL  (implicit TLS)
  587        → SMTP + STARTTLS (explicit TLS — agentmail.to, Outlook, Gmail, etc.)
  25 / other → plain SMTP (LAN relay / MTA)

The default timeout is 30 s, which is enough for slower providers like
agentmail.to.  Override with the SMTP_TIMEOUT env var.

Usage:
    from app.core.smtp import send_message
    send_message(host, port, user, pwd, from_addr, to_addr, msg.as_string())
"""
import logging
import ssl
import smtplib

from app.core.settings import env_int

logger = logging.getLogger(__name__)
_DEFAULT_TIMEOUT = env_int('SMTP_TIMEOUT')


def open_smtp(host: str, port: int, user: str, pwd: str, timeout: int = _DEFAULT_TIMEOUT) -> smtplib.SMTP:
    """Connect and sign in. Use the result in a `with` block, which closes it."""
    ctx = ssl.create_default_context()
    if port == 465:
        s = smtplib.SMTP_SSL(host, port, timeout=timeout, context=ctx)
    else:
        s = smtplib.SMTP(host, port, timeout=timeout)
    try:
        if port == 587:
            s.starttls(context=ctx)
        if user and pwd:
            s.login(user, pwd)
    except BaseException:
        s.close()
        raise
    return s


def send_message(
    host: str,
    port: int,
    user: str,
    pwd: str,
    from_addr: str,
    to_addr: str,
    msg_str: str,
    timeout: int = _DEFAULT_TIMEOUT,
) -> None:
    """Send a pre-built RFC-2822 message string via SMTP.

    Raises smtplib.SMTPException (or subclass) on failure — callers are
    responsible for catching and logging.
    """
    with open_smtp(host, port, user, pwd, timeout) as s:
        s.sendmail(from_addr, to_addr, msg_str)
