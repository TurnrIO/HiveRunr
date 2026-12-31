"""Read iCloud Mail action node (IMAP)."""
import base64
import imaplib
import re
import ssl
from datetime import datetime, timedelta, timezone

from app.nodes import _icloud
from app.nodes._utils import StepError, _render, whole_number
from app.nodes.trigger_email import read_message

NODE_TYPE = "action.icloud_mail"
LABEL = "Read iCloud Mail"
SERVER, PORT = "imap.mail.me.com", 993
MOST = 100


def open_mailbox(account: dict, timeout: int = 30) -> imaplib.IMAP4_SSL:
    """Connect and sign in. Use the result in a `with` block, which closes it."""
    for name in _icloud.mail_names(account["email"]):
        try:
            box = imaplib.IMAP4_SSL(SERVER, PORT, ssl_context=ssl.create_default_context(), timeout=timeout)
        except OSError as exc:
            raise StepError(f"iCloud Mail cannot be reached: {exc}") from None
        try:
            box.login(name, account["password"])
            return box
        except (imaplib.IMAP4.error, UnicodeError):
            box.shutdown()
        except OSError as exc:
            box.shutdown()
            raise StepError(f"iCloud Mail stopped answering: {exc}") from None
    raise StepError(_icloud.SIGN_IN.format(f" for {account['email']}") + ". The credential also needs your iCloud Mail "
                    "address, if that is not the address of your Apple Account")


def _folder(name: str) -> str:
    """A folder name the way IMAP writes it: other letters than a to z in a kind of base64 (RFC 3501)."""
    if re.search(r"[\x00-\x1f\x7f]", name):
        raise StepError("The name of the folder has a line break in it")
    name = re.sub(r"[^\x20-\x7e]+", lambda m: "&" + base64.b64encode(m[0].encode("utf-16-be")).decode().rstrip("=")
                  .replace("/", ",") + "-", name.replace("&", "&-"))
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _ask(box, *command):
    kind, data = box.uid(*command)
    if kind != "OK":
        raise StepError(f"iCloud Mail could not do this: {command[0].lower()}")
    return data


def _search(box, *criteria, text: str = "") -> set[int]:
    if text:   # sent apart from the command, so quotes in it do no harm
        box.literal = text.encode()
        criteria = (() if text.isascii() else ("CHARSET", "UTF-8")) + criteria
    data = _ask(box, "SEARCH", *criteria)
    return {int(n) for part in data if part for n in part.split()}


def run(config, inp, context, logger, creds=None, **kwargs):
    """The newest messages in a folder, newest first."""
    def setting(name):
        return _render(config.get(name) or "", context, creds).strip()

    account = _icloud.account(config, context, creds)
    folder = setting("folder") or "INBOX"
    most = whole_number(setting("max_messages"), "Most messages", 10)
    if most > MOST:
        raise StepError(f"Most messages may be {MOST} at most")
    mark_read = setting("mark_read") == "yes"
    base = ["ALL" if setting("which") == "all" else "UNSEEN"]
    if setting("days"):
        since = datetime.now(timezone.utc) - timedelta(days=min(whole_number(setting("days"), "Days", 1), 36500))
        base += ["SINCE", f"{since.day}-{'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[since.month - 1]}-{since.year}"]

    emails = []
    try:
        with open_mailbox(account) as box:
            if box.select(_folder(folder), readonly=not mark_read)[0] != "OK":
                raise StepError(f'iCloud Mail has no folder "{folder}". The folder for sent mail is "Sent Messages"')
            found = _search(box, *base)
            for field, key in (("from", "FROM"), ("subject", "SUBJECT")):
                if setting(field) and found:
                    found &= _search(box, key, text=setting(field))
            ids = sorted(found, reverse=True)[:most]
            for number in ids:
                raw = next((p[1] for p in _ask(box, "FETCH", str(number), "(BODY.PEEK[])") if isinstance(p, tuple)), None)
                if raw is not None:   # None when it was deleted a moment ago
                    emails.append(read_message(raw))
            if mark_read and ids:   # only at the end: after a failure they must be found again
                _ask(box, "STORE", ",".join(map(str, ids)), "+FLAGS", r"(\Seen)")
    except (imaplib.IMAP4.error, OSError) as exc:
        raise StepError(f"iCloud Mail stopped answering: {exc}") from None
    logger.info("iCloud Mail: %d message(s) read", len(emails))
    return {"emails": emails, "count": len(emails), "more": len(found) > len(ids), "email": emails[0] if emails else None}
