"""The emails HiveRunr sends itself: alerts, invites, sign-up links, approvals and password resets.

They go through Resend or AgentMail, whichever is set up in .env; Resend goes
first when both are (see email_service() in app/core/settings.py):
    RESEND_API_KEY, RESEND_FROM        — the domain of the sender must be verified at Resend
    AGENTMAIL_API_KEY, AGENTMAIL_FROM  — the sender is an inbox at AgentMail
    APP_URL                            — base URL for links in emails
    OWNER_EMAIL                        — gets the alerts, and can reset the owner's password

AgentMail wants the FULL address of the sender as the inbox in its URL, not just
the part before the @, and /send at the end; anything else gives 404 or 401.
"""
import logging
import os
import re

import httpx

from app.core import resend
from app.core.settings import email_service

log = logging.getLogger(__name__)

AGENTMAIL_BASE = "https://api.agentmail.to/v0"


def _is_configured() -> bool:
    return email_service() is not None


def _with_agentmail(message: dict) -> None:
    inbox = os.environ["AGENTMAIL_FROM"].strip()
    answer = httpx.post(
        f"{AGENTMAIL_BASE}/inboxes/{inbox}/messages/send",
        headers={"Authorization": f"Bearer {os.environ['AGENTMAIL_API_KEY'].strip()}"},
        json=message,
        timeout=15,
    )
    if answer.status_code >= 400:
        raise RuntimeError(f"AgentMail returned {answer.status_code} — {answer.text[:300]}")


def _with_resend(message: dict) -> None:
    resend.send(os.environ["RESEND_API_KEY"].strip(), {"from": os.environ["RESEND_FROM"].strip(), **message})


def send_email(to: "str | list[str]", subject: str, html: str, text: str = "") -> bool:
    """Send an email. True if the service accepted it, False on any error (never raises).

    text is made from the HTML when it is empty.
    """
    service = email_service()
    if not service:
        log.warning("email: neither Resend nor AgentMail is set up — skipping")
        return False
    if isinstance(to, str):
        to = [t.strip() for t in to.split(",") if t.strip()]
    if not to:
        log.warning("email: no recipients — skipping")
        return False
    message = {"to": to, "subject": subject, "html": html, "text": text or re.sub(r"<[^>]+>", "", html).strip()}
    try:
        (_with_resend if service == "resend" else _with_agentmail)(message)
    except (httpx.HTTPError, OSError, RuntimeError) as exc:
        log.error("email: send failed — %s", exc)
        return False
    log.info("email: sent to %s (subject=%r)", to, subject)
    return True


# ── Pre-built email templates ─────────────────────────────────────────────────

def _app_url() -> str:
    return os.environ.get("APP_URL", "http://localhost").rstrip("/")


def send_run_alert(
    to: "str | list[str]",
    flow_name: str,
    status: str,
    task_id: str,
    error: str = "",
    graph_id: int = None,
) -> bool:
    """Send a flow run success/failure alert email."""
    colour  = "#22c55e" if status == "succeeded" else "#ef4444"
    icon    = "✅" if status == "succeeded" else "❌"
    label   = "succeeded" if status == "succeeded" else "failed"
    app_url = _app_url()
    runs_url = f"{app_url}/#logs"

    error_block = ""
    if error:
        error_block = f"""
        <div style="background:#1e1e2e;border-left:3px solid #ef4444;padding:12px 16px;
                    margin:16px 0;border-radius:4px;font-family:monospace;font-size:13px;
                    color:#fca5a5;white-space:pre-wrap;">{error[:1000]}</div>"""

    html = f"""
    <div style="background:#0d0f1a;min-height:100vh;padding:40px 20px;
                font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;">
      <div style="max-width:520px;margin:0 auto;background:#13151f;
                  border:1px solid #1e2130;border-radius:16px;overflow:hidden;">
        <div style="background:linear-gradient(135deg,#7c3aed,#6d28d9);padding:24px 32px;">
          <div style="color:#fff;font-size:20px;font-weight:700;letter-spacing:-.3px;">
            ⚡ HiveRunr
          </div>
        </div>
        <div style="padding:32px;">
          <div style="font-size:28px;margin-bottom:8px;">{icon}</div>
          <h2 style="color:#e2e8f0;font-size:18px;font-weight:600;margin:0 0 4px;">
            Flow {label}
          </h2>
          <p style="color:#64748b;font-size:14px;margin:0 0 24px;">
            <strong style="color:{colour};">{flow_name}</strong>
          </p>

          <table style="width:100%;border-collapse:collapse;font-size:13px;">
            <tr>
              <td style="color:#64748b;padding:6px 0;width:100px;">Status</td>
              <td style="color:{colour};font-weight:600;padding:6px 0;">{label.upper()}</td>
            </tr>
            <tr>
              <td style="color:#64748b;padding:6px 0;">Flow</td>
              <td style="color:#e2e8f0;padding:6px 0;">{flow_name}</td>
            </tr>
            <tr>
              <td style="color:#64748b;padding:6px 0;">Task ID</td>
              <td style="color:#94a3b8;font-family:monospace;font-size:12px;padding:6px 0;">
                {task_id}
              </td>
            </tr>
          </table>

          {error_block}

          <a href="{runs_url}"
             style="display:inline-block;margin-top:20px;padding:10px 20px;
                    background:linear-gradient(135deg,#7c3aed,#6d28d9);
                    color:#fff;text-decoration:none;border-radius:8px;
                    font-size:13px;font-weight:600;">
            View Runs →
          </a>
        </div>
        <div style="padding:16px 32px;border-top:1px solid #1e2130;
                    color:#374151;font-size:11px;">
          HiveRunr alert · <a href="{app_url}" style="color:#7c3aed;">Open dashboard</a>
        </div>
      </div>
    </div>"""

    subject = f"[HiveRunr] {icon} {flow_name} {label}"
    return send_email(to, subject, html)


def send_password_reset(to: str, reset_url: str, username: str) -> bool:
    """Send a password reset link to the owner."""
    app_url = _app_url()
    html = f"""
    <div style="background:#0d0f1a;min-height:100vh;padding:40px 20px;
                font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;">
      <div style="max-width:480px;margin:0 auto;background:#13151f;
                  border:1px solid #1e2130;border-radius:16px;overflow:hidden;">
        <div style="background:linear-gradient(135deg,#7c3aed,#6d28d9);padding:24px 32px;">
          <div style="color:#fff;font-size:20px;font-weight:700;">⚡ HiveRunr</div>
        </div>
        <div style="padding:32px;">
          <h2 style="color:#e2e8f0;font-size:18px;font-weight:600;margin:0 0 8px;">
            Reset your password
          </h2>
          <p style="color:#64748b;font-size:14px;margin:0 0 24px;">
            Hi <strong style="color:#e2e8f0;">{username}</strong>, click the button below
            to set a new password. This link expires in 1 hour.
          </p>
          <a href="{reset_url}"
             style="display:inline-block;padding:12px 28px;
                    background:linear-gradient(135deg,#7c3aed,#6d28d9);
                    color:#fff;text-decoration:none;border-radius:8px;
                    font-size:14px;font-weight:600;">
            Reset password →
          </a>
          <p style="color:#374151;font-size:12px;margin:24px 0 0;">
            If you didn't request this, you can safely ignore this email.
            The link will expire automatically.
          </p>
        </div>
        <div style="padding:16px 32px;border-top:1px solid #1e2130;
                    color:#374151;font-size:11px;">
          HiveRunr · <a href="{app_url}" style="color:#7c3aed;">Open dashboard</a>
        </div>
      </div>
    </div>"""

    return send_email(to, "Reset your HiveRunr password", html)


def send_flow_invite(
    to: str,
    invite_url: str,
    flow_name: str,
    role: str,
    invited_by: str,
) -> bool:
    """Send a flow access invite email."""
    app_url = _app_url()
    role_label = {"viewer": "Viewer", "runner": "Runner", "editor": "Editor"}.get(role, role)
    html = f"""
    <div style="background:#0d0f1a;min-height:100vh;padding:40px 20px;
                font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;">
      <div style="max-width:480px;margin:0 auto;background:#13151f;
                  border:1px solid #1e2130;border-radius:16px;overflow:hidden;">
        <div style="background:linear-gradient(135deg,#7c3aed,#6d28d9);padding:24px 32px;">
          <div style="color:#fff;font-size:20px;font-weight:700;">⚡ HiveRunr</div>
        </div>
        <div style="padding:32px;">
          <h2 style="color:#e2e8f0;font-size:18px;font-weight:600;margin:0 0 8px;">
            You've been invited to a flow
          </h2>
          <p style="color:#64748b;font-size:14px;margin:0 0 24px;">
            <strong style="color:#e2e8f0;">{invited_by}</strong> has granted you
            <strong style="color:#a78bfa;">{role_label}</strong> access to the flow
            <strong style="color:#e2e8f0;">{flow_name}</strong>.
          </p>
          <a href="{invite_url}"
             style="display:inline-block;padding:12px 28px;
                    background:linear-gradient(135deg,#7c3aed,#6d28d9);
                    color:#fff;text-decoration:none;border-radius:8px;
                    font-size:14px;font-weight:600;">
            Accept invitation →
          </a>
          <p style="color:#374151;font-size:12px;margin:24px 0 0;">
            This link expires in 7 days. If you didn't expect this invite, you can safely
            ignore this email.
          </p>
        </div>
        <div style="padding:16px 32px;border-top:1px solid #1e2130;
                    color:#374151;font-size:11px;">
          HiveRunr · <a href="{app_url}" style="color:#7c3aed;">Open dashboard</a>
        </div>
      </div>
    </div>"""

    return send_email(to, f"[HiveRunr] You've been invited to '{flow_name}'", html)


def send_signup_link(to: str, link: str) -> bool:
    """Send the link with which someone makes their own account."""
    html = f"""
    <div style="background:#0d0f1a;padding:40px 20px;
                font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;">
      <div style="max-width:480px;margin:0 auto;background:#13151f;padding:32px;
                  border:1px solid #1e2130;border-radius:16px;">
        <h2 style="color:#e2e8f0;font-size:18px;margin:0 0 8px;">Create your HiveRunr account</h2>
        <p style="color:#94a3b8;font-size:14px;margin:0 0 24px;">
          Choose a username and password to finish. This link works once, for 24 hours.
        </p>
        <a href="{link}"
           style="display:inline-block;padding:12px 28px;background:#7c3aed;color:#fff;
                  text-decoration:none;border-radius:8px;font-size:14px;font-weight:600;">Create account</a>
        <p style="color:#94a3b8;font-size:12px;margin:24px 0 0;">
          If you did not ask for this, ignore this email: no account is made without the link.
        </p>
      </div>
    </div>"""
    text = (f"Create your HiveRunr account: {link}\n\nThis link works once, for 24 hours. "
            "If you did not ask for this, ignore this email.")
    return send_email(to, "Create your HiveRunr account", html, text)
