"""Send iCloud Mail action node (SMTP)."""
import mimetypes
import smtplib
from email.errors import MessageError
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from app.core.smtp import open_smtp
from app.nodes import _icloud
from app.nodes._mail import addresses, attachment
from app.nodes._utils import StepError, _render

NODE_TYPE = "action.icloud_send"
LABEL = "Send iCloud Mail"
SERVER, PORT = "smtp.mail.me.com", 587
MOST_RECIPIENTS = 500
LARGEST = 20_000_000


def run(config, inp, context, logger, creds=None, **kwargs):
    """Send one email, with an attachment if there is one."""
    def setting(name):
        return _render(config.get(name) or "", context, creds).strip()

    account = _icloud.account(config, context, creds)
    lists = {label: addresses(setting(name), label, MOST_RECIPIENTS, "iCloud")
             for name, label in (("to", "To"), ("cc", "Cc"), ("bcc", "Bcc"), ("reply_to", "Reply-To"))}
    subject = " ".join(setting("subject").split())
    text, html = setting("text"), setting("html")
    if not lists["To"]:
        raise StepError("To is empty")
    if not subject:
        raise StepError("Subject is empty")
    if not (text or html):
        raise StepError("The email is empty: fill in Text or HTML")

    message = EmailMessage()
    recipients = []
    try:
        message["From"] = setting("from") or account["email"]
        message["Subject"] = subject
        for label, people in lists.items():
            if not people:
                continue
            header = message.policy.header_factory(label, ", ".join(people))
            wrong = next((a for a in header.addresses if not (a.username and a.domain)), None)
            if wrong or header.defects or len(header.addresses) != len(people):
                raise StepError(f"{label} has something that is not an email address")
            if label != "Reply-To":
                recipients += [a.addr_spec for a in header.addresses]
            if label != "Bcc":
                message[label] = header
        sender = message["From"].addresses
        if len(sender) != 1 or not sender[0].domain:
            raise StepError("From needs one email address: that of iCloud Mail, or an alias of it")
    except (ValueError, IndexError, MessageError):   # such as a line break in an address
        raise StepError("One of the addresses is not written as an email address") from None
    if len(recipients) > MOST_RECIPIENTS:
        raise StepError(f"There are {len(recipients)} addresses; iCloud allows {MOST_RECIPIENTS} for one email")
    message["Date"] = formatdate()
    message["Message-ID"] = make_msgid(domain=sender[0].domain)
    if text:
        message.set_content(text)
        if html:
            message.add_alternative(html, subtype="html")
    else:
        message.set_content(html, subtype="html")
    file = _render(config.get("attachment") or "", context, creds)
    if file.strip():
        name = " ".join(setting("filename").split())
        kind = (mimetypes.guess_type(name)[0] or "application/octet-stream").split("/")
        message.add_attachment(attachment(name, file, setting("attachment_is")), maintype=kind[0], subtype=kind[1], filename=name)
    if len(message.as_bytes()) > LARGEST:
        raise StepError("The email is larger than 20 MB, which iCloud does not accept")

    logger.info("iCloud Mail: sending to %d address(es)", len(recipients))
    try:
        with open_smtp(SERVER, PORT, account["email"], account["password"]) as server:
            refused = server.send_message(message, sender[0].addr_spec, recipients)
    except smtplib.SMTPAuthenticationError:
        raise StepError(_icloud.SIGN_IN.format(f" for {account['email']}") + ". The credential also needs your iCloud "
                        "Mail address, if that is not the address of your Apple Account") from None
    except smtplib.SMTPRecipientsRefused as exc:
        raise StepError(f"iCloud refused every address: {_reason(next(iter(exc.recipients.values())))}") from None
    except smtplib.SMTPResponseException as exc:
        raise StepError(f"iCloud refused the email: {_reason((exc.smtp_code, exc.smtp_error))}") from None
    except (smtplib.SMTPException, OSError) as exc:
        raise StepError(f"iCloud Mail cannot be reached: {exc}") from None
    if refused:
        raise StepError(f"The email was sent, but not to: {', '.join(refused)}")
    return {"sent": True, "to": lists["To"], "subject": subject, "message_id": message["Message-ID"]}


def _reason(answer: tuple) -> str:
    code, text = answer
    return f"{code} {text.decode(errors='replace') if isinstance(text, bytes) else text}"[:300]
