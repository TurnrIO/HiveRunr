"""What the steps that send email share."""
import base64
import binascii
import re

from app.nodes._utils import StepError, _json_setting


def addresses(text: str, name: str, most: int, service: str) -> list[str]:
    """Addresses separated by commas, or a list that was filled in."""
    if text.lstrip().startswith("["):
        parts = [str(a) for a in _json_setting(text, name, [])]
    else:
        parts = re.split(r',(?=(?:[^"]*"[^"]*")*[^"]*$)', text)   # a comma in "Doe, Jane" <…> does not count
    parts = [p.strip() for p in parts if p.strip()]
    for part in parts:
        if "@" not in part:
            raise StepError(f'{name} has something that is not an email address: "{part[:80]}"')
    if len(parts) > most:
        raise StepError(f"{name} has {len(parts)} addresses; {service} allows {most}. Use a Loop to send more")
    return parts


def attachment(name: str, content: str, kind: str) -> bytes:
    """The file to attach. It is ordinary text, unless kind says that it is base64."""
    if not name:
        raise StepError("The attachment needs a file name, such as report.csv")
    if kind != "base64":
        return content.encode()
    try:
        return base64.b64decode(re.sub(r"\s", "", content), validate=True)
    except binascii.Error:
        raise StepError("The attachment is not base64. Choose text if it is ordinary text") from None
