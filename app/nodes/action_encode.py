"""Hash / Encode action node."""
import base64
import binascii
import hashlib
import hmac
import uuid
from urllib.parse import quote, unquote

from app.nodes._utils import StepError, _render, _text_from

NODE_TYPE = "action.encode"
LABEL = "Hash / Encode"

HASHES = {"sha256": hashlib.sha256, "sha512": hashlib.sha512, "sha1": hashlib.sha1, "md5": hashlib.md5}


def _from_base64(text: str) -> str:
    text = "".join(text.split()).replace("-", "+").replace("_", "/")   # also the kind used in web addresses
    try:
        return base64.b64decode(text + "=" * (-len(text) % 4), validate=True).decode()
    except UnicodeDecodeError:
        raise StepError("This base64 holds a file, not text") from None
    except (binascii.Error, ValueError):
        raise StepError("This is not base64") from None


def run(config, inp, context, logger, creds=None, **kwargs):
    operation = config.get("operation") or "sha256"
    logger.info("Hash / Encode: %s", operation)
    if operation == "uuid":
        return {"result": str(uuid.uuid4())}
    text = str(_text_from(config.get("content"), inp, context, creds))
    if operation in HASHES:
        return {"result": HASHES[operation](text.encode()).hexdigest()}
    if operation == "hmac-sha256":
        secret = _render(config.get("secret") or "", context, creds)
        if not secret:
            raise StepError("Secret is empty")
        return {"result": hmac.new(secret.encode(), text.encode(), hashlib.sha256).hexdigest()}
    if operation == "base64-encode":
        return {"result": base64.b64encode(text.encode()).decode()}
    if operation == "base64-decode":
        return {"result": _from_base64(text)}
    if operation == "url-encode":
        return {"result": quote(text, safe="")}
    if operation == "url-decode":
        return {"result": unquote(text)}
    raise StepError(f"Unknown operation: {operation}")
