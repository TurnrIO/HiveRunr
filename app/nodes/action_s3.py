"""S3-compatible object storage action node.

Supports AWS S3 and any S3-compatible service (MinIO, Backblaze B2,
Cloudflare R2, DigitalOcean Spaces, etc.) via the boto3 library.

Credential JSON fields (store as a credential in the vault):
  access_key   — AWS access key ID / service key
  secret_key   — AWS secret access key / service secret
  region       — AWS region (default: us-east-1)
  endpoint_url — custom endpoint for S3-compatible services
                 e.g. "https://play.min.io" or "https://<id>.r2.cloudflarestorage.com"

Operations
----------
  get          — download object; returns body (string/base64) + metadata
  put          — upload content to key; returns etag + version_id
  list         — list objects under prefix; returns objects[]
  delete       — delete object
  presigned_url — generate a pre-signed GET URL (expires_in seconds)
  head         — fetch metadata without downloading the body
  copy         — copy object to a new key within the same bucket

Output shape
------------
  get:    { body, content_type, size, last_modified, metadata, key, bucket }
  put:    { ok, key, bucket, etag, version_id }
  list:   { objects: [{key,size,last_modified,etag}], count, bucket, prefix, truncated }
  delete: { ok, key, bucket }
  presigned_url: { url, expires_in, key, bucket }
  head:   { exists, content_type, size, last_modified, metadata, key, bucket }
  copy:   { ok, source_key, dest_key, bucket, etag }
"""
import base64
import json
from json import JSONDecodeError
import logging
logger = logging.getLogger(__name__)
from botocore.exceptions import BotoCoreError, ClientError
from app.nodes.action_http_request import _check_url_ssrf
from ._utils import StepError, _render, _resolve_cred_raw, _json_setting

NODE_TYPE = "action.s3"
LABEL     = "S3 Storage"


# ── boto3 client factory ──────────────────────────────────────────────────────

def _make_client(cred: dict, timeout: int = 30):
    import boto3
    from botocore.config import Config as BotoConfig

    access_key   = cred.get("access_key_id") or cred.get("access_key") or cred.get("aws_access_key_id")
    secret_key   = cred.get("secret_access_key") or cred.get("secret_key") or cred.get("aws_secret_access_key")
    region       = cred.get("region") or "us-east-1"
    endpoint_url = (cred.get("endpoint_url") or "").strip() or None
    if not access_key or not secret_key:   # boto3 would look for keys of the server itself
        raise StepError("The credential needs an access key ID and a secret access key")

    kwargs = {
        "aws_access_key_id":     access_key,
        "aws_secret_access_key": secret_key,
        "region_name":           region,
        "config": BotoConfig(
            retries={"max_attempts": 3, "mode": "standard"},
            connect_timeout=timeout,
            read_timeout=timeout,
            signature_version="s3v4",
            # The newer default checksums are unknown to some S3-compatible services
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    }
    if endpoint_url:
        try:
            _check_url_ssrf(endpoint_url)
        except ValueError as exc:
            raise StepError("The endpoint is not a public http(s) address, so the step may not use it") from exc
        kwargs["endpoint_url"] = endpoint_url

    return boto3.client("s3", **kwargs)


# ── Operation handlers ────────────────────────────────────────────────────────

def _op_get(s3, bucket: str, key: str, config: dict, context: dict, creds: dict) -> dict:
    resp = s3.get_object(Bucket=bucket, Key=key)
    raw  = resp["Body"].read()

    content_type = resp.get("ContentType", "")
    # Try to decode as UTF-8; fall back to base64 for binary objects
    try:
        body = raw.decode("utf-8")
        encoding = "utf-8"
    except UnicodeDecodeError:
        body = base64.b64encode(raw).decode("ascii")
        encoding = "base64"

    return {
        "body":          body,
        "encoding":      encoding,
        "content_type":  content_type,
        "size":          resp.get("ContentLength", len(raw)),
        "last_modified": str(resp.get("LastModified", "")),
        "metadata":      resp.get("Metadata", {}),
        "version_id":    resp.get("VersionId", ""),
        "key":           key,
        "bucket":        bucket,
    }


def _op_put(s3, bucket: str, key: str, config: dict, context: dict, creds: dict) -> dict:
    content      = _render(config.get("content", ""),      context, creds)
    content_type = _render(config.get("content_type", ""), context, creds).strip() \
                   or "application/octet-stream"
    metadata_raw = _render(config.get("metadata_json", "{}"), context, creds).strip()
    metadata = _json_setting(metadata_raw, "Metadata", {})

    body = content.encode("utf-8")
    if str(config.get("content_encoding") or "text").lower() == "base64":
        try:
            body = base64.b64decode(content, validate=True)
        except ValueError as exc:
            raise StepError("Content is not base64") from exc

    extra = {"ContentType": content_type}
    if metadata:
        extra["Metadata"] = {str(k): str(v) for k, v in metadata.items()}

    resp = s3.put_object(Bucket=bucket, Key=key, Body=body, **extra)
    return {
        "ok":         True,
        "key":        key,
        "bucket":     bucket,
        "etag":       resp.get("ETag", "").strip('"'),
        "version_id": resp.get("VersionId", ""),
    }


def _op_list(s3, bucket: str, key: str, config: dict, context: dict, creds: dict) -> dict:
    prefix     = _render(config.get("prefix") or key, context, creds)
    try: max_keys = int(_render(str(config.get("max_keys", "1000")), context, creds))
    except (ValueError, TypeError): max_keys = 1000
    delimiter  = _render(config.get("delimiter", ""),  context, creds)

    kwargs: dict = {"Bucket": bucket, "MaxKeys": max_keys}
    if prefix:
        kwargs["Prefix"] = prefix
    if delimiter:
        kwargs["Delimiter"] = delimiter

    resp    = s3.list_objects_v2(**kwargs)
    objects = [
        {
            "key":           o["Key"],
            "size":          o.get("Size", 0),
            "last_modified": str(o.get("LastModified", "")),
            "etag":          o.get("ETag", "").strip('"'),
            "storage_class": o.get("StorageClass", ""),
        }
        for o in resp.get("Contents", [])
    ]
    return {
        "objects":   objects,
        "count":     len(objects),
        "bucket":    bucket,
        "prefix":    prefix,
        "truncated": resp.get("IsTruncated", False),
    }


def _op_delete(s3, bucket: str, key: str, config: dict, context: dict, creds: dict) -> dict:
    s3.delete_object(Bucket=bucket, Key=key)
    return {"ok": True, "key": key, "bucket": bucket}


def _op_presigned_url(s3, bucket: str, key: str, config: dict, context: dict, creds: dict) -> dict:
    try: expires_in = int(_render(str(config.get("expires_in", "3600")), context, creds))
    except (ValueError, TypeError): expires_in = 3600
    url = s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": bucket, "Key": key},
        ExpiresIn=expires_in,
    )
    return {"url": url, "expires_in": expires_in, "key": key, "bucket": bucket}


def _op_head(s3, bucket: str, key: str, config: dict, context: dict, creds: dict) -> dict:
    try:
        resp = s3.head_object(Bucket=bucket, Key=key)
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") in ("404", "NoSuchKey"):
            return {"exists": False, "key": key, "bucket": bucket}
        raise
    return {
        "exists":        True,
        "content_type":  resp.get("ContentType", ""),
        "size":          resp.get("ContentLength", 0),
        "last_modified": str(resp.get("LastModified", "")),
        "metadata":      resp.get("Metadata", {}),
        "version_id":    resp.get("VersionId", ""),
        "key":           key,
        "bucket":        bucket,
    }


def _op_copy(s3, bucket: str, key: str, config: dict, context: dict, creds: dict) -> dict:
    source_key  = _render(config.get("source_key") or key,  context, creds).strip()
    dest_key    = _render(config.get("dest_key",   ""),   context, creds).strip()
    dest_bucket = _render(config.get("dest_bucket") or bucket, context, creds).strip() or bucket

    if not source_key:
        raise ValueError("action.s3 copy: 'source_key' is required")
    if not dest_key:
        raise ValueError("action.s3 copy: 'dest_key' is required")

    copy_source = {"Bucket": bucket, "Key": source_key}
    resp = s3.copy_object(Bucket=dest_bucket, CopySource=copy_source, Key=dest_key)
    etag = (resp.get("CopyObjectResult") or {}).get("ETag", "").strip('"')
    return {
        "ok":         True,
        "source_key": source_key,
        "dest_key":   dest_key,
        "bucket":     dest_bucket,
        "etag":       etag,
    }


_OPERATIONS = {
    "get":           _op_get,
    "put":           _op_put,
    "list":          _op_list,
    "delete":        _op_delete,
    "presigned_url": _op_presigned_url,
    "head":          _op_head,
    "copy":          _op_copy,
}


# ── Node entry point ──────────────────────────────────────────────────────────

def run(config: dict, inp: dict, context: dict, logger, creds=None, **kwargs) -> dict:
    creds = creds or {}

    logger.info("[action.s3] op=%s", config.get("operation", "get"))

    # Resolve credential
    cred_name = _render(config.get("credential", ""), context, creds)
    raw_cred  = _resolve_cred_raw(cred_name, creds)
    try:
        cred = json.loads(raw_cred) if raw_cred else {}
    except (JSONDecodeError, TypeError):
        cred = {}

    if not cred:
        raise ValueError(
            "action.s3: no credential configured. "
            "Set 'credential' to a credential name whose value is a JSON object "
            "with access_key, secret_key, and optionally region / endpoint_url."
        )

    operation = _render(config.get("operation") or "get", context, creds).strip().lower()
    bucket    = _render(config.get("bucket",    ""),    context, creds).strip()
    key       = _render(config.get("key",       ""),    context, creds).strip()

    if not bucket:
        raise ValueError("action.s3: 'bucket' is required")
    if operation not in ("list", "copy") and not key:
        raise ValueError(f"action.s3: 'key' is required for operation '{operation}'")
    if operation not in _OPERATIONS:
        raise ValueError(
            f"action.s3: unknown operation '{operation}'. "
            f"Valid: {', '.join(_OPERATIONS)}"
        )

    logger.info("[action.s3] op=%s bucket=%s key=%s", operation, bucket, key or '(prefix)')

    # Per-operation timeout (default 30s)
    try:
        timeout = int(_render(str(config.get("timeout", "30")), context, creds))
    except (ValueError, TypeError):
        timeout = 30

    s3 = _make_client(cred, timeout=timeout)
    try:
        result = _OPERATIONS[operation](s3, bucket, key, config, context, creds)
    except ClientError as exc:
        error = exc.response.get("Error", {})
        raise StepError(f"S3 answered {error.get('Code')}: {error.get('Message')} (bucket {bucket}, key {key or '-'})") from exc
    except (BotoCoreError, OSError) as exc:
        raise StepError(f"S3 failed: {exc}") from exc
    logger.info("[action.s3] op=%s bucket=%s key=%s completed result_keys=%s", operation, bucket, key or '(prefix)', list(result.keys()))
    return result
