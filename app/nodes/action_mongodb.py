"""MongoDB node — uses pymongo."""
import ipaddress
import json
import logging
import socket
from json import JSONDecodeError
from app.nodes._utils import StepError, _json_setting, _render, _resolve_cred_raw

logger = logging.getLogger(__name__)
NODE_TYPE = "action.mongodb"
LABEL     = "MongoDB"

# ── SSRF protection ────────────────────────────────────────────────────────────

_BLOCKED_NETWORKS = [
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("224.0.0.0/4"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("ff00::/8"),
]
_IMDS_IP = ipaddress.ip_address("169.254.169.254")


def _is_internal_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
        if ip == _IMDS_IP:
            return True
        return any(ip in net for net in _BLOCKED_NETWORKS)
    except ValueError:
        return True


def _check_ssrf(host: str, port: int) -> None:
    """Block connections to internal/reserved IPs via DNS resolution."""
    try:
        infos = socket.getaddrinfo(host, port)
        for (_, _, _, _, sockaddr) in infos:
            if _is_internal_ip(sockaddr[0]):
                raise ValueError(f"SSRF blocked: resolved to internal IP {sockaddr[0]}")
    except socket.gaierror:
        raise ValueError(f"MongoDB: could not resolve hostname: {host}")


def _get_client(uri):
    from pymongo import MongoClient
    from pymongo.errors import PyMongoError
    from pymongo.uri_parser import parse_uri
    try:
        hosts = parse_uri(uri)["nodelist"]   # also looks up the servers behind mongodb+srv://
    except (PyMongoError, ValueError) as exc:
        raise StepError(f"The connection URI does not work: {exc}") from exc
    # ── SSRF: check every host before connecting ───────────────────────────
    for host, port in hosts:
        _check_ssrf(host, port)
    return MongoClient(uri, serverSelectionTimeoutMS=10000)


def _parse_json(raw, label, empty=None):
    """A JSON setting. {"$oid": "..."} stands for an ID and {"$date": "..."} for a date."""
    from bson import json_util
    value = _json_setting(raw, label, {} if empty is None else empty)
    return json_util.loads(json.dumps(value, default=str))


def _filter_for_one(raw):
    """The filter for changing or deleting one document. Without it, that would be any document."""
    if not raw.strip():
        raise StepError("Filter is empty. Use {} if any document will do")
    return _parse_json(raw, "Filter")


def _connection_uri(config, context, creds):
    """The address typed in the step, or else the one in the credential."""
    uri = _render(config.get("uri") or "", context, creds).strip()
    cred_name = _render(config.get("credential") or "", context, creds).strip()
    if cred_name and not uri:
        raw = _resolve_cred_raw(cred_name, creds)
        if raw is None:
            raise StepError(f'There is no credential "{cred_name}" in this workspace')
        try:
            cred = json.loads(raw)
            uri = cred.get("uri") or cred.get("connection_string") or cred.get("url") or ""
        except (JSONDecodeError, AttributeError):
            uri = raw.strip()   # a generic secret: the URI itself
    if not uri:
        raise ValueError("MongoDB: connection uri is required (set via credential or uri field)")
    return uri


def run(config, inp, context, logger, creds=None, **kwargs):
    logger.info("MongoDB: node invoked")
    uri       = _connection_uri(config, context, creds)
    db_name   = _render(config.get("database", ""), context, creds)
    coll_name = _render(config.get("collection", ""), context, creds)
    op        = _render(config.get("operation") or "find", context, creds)

    logger.info("MongoDB: op=%s db=%s coll=%s", op, db_name, coll_name)
    try: limit_val = int(_render(config.get("limit") or "100", context, creds))
    except (ValueError, TypeError): limit_val = 100

    from pymongo.errors import PyMongoError
    client = _get_client(uri)
    try:
        db   = client[db_name]   if db_name   else client.get_default_database()
        coll = db[coll_name]

        # ── find ─────────────────────────────────────────────────────────────
        if op == "find":
            logger.info("MongoDB: find db=%s coll=%s limit=%s", db_name, coll_name, limit_val)
            filter_raw     = _render(config.get("filter", "{}"), context, creds)
            projection_raw = _render(config.get("projection", ""), context, creds)
            sort_raw       = _render(config.get("sort", ""), context, creds)
            flt  = _parse_json(filter_raw, "Filter")
            proj = _parse_json(projection_raw, "Projection") if projection_raw.strip() else None
            srt  = _parse_json(sort_raw, "Sort") if sort_raw.strip() else None
            cur  = coll.find(flt, proj)
            if srt:
                cur = cur.sort(list(srt.items()))
            cur = cur.limit(min(limit_val, 1000))
            docs = [_bson_to_dict(d) for d in cur]
            return {"documents": docs, "count": len(docs), "document": docs[0] if docs else None}

        # ── find-one ──────────────────────────────────────────────────────────
        elif op == "find_one":
            filter_raw = _render(config.get("filter", "{}"), context, creds)
            flt  = _parse_json(filter_raw, "Filter")
            logger.info("MongoDB: find_one db=%s coll=%s filter=%s", db_name, coll_name, filter_raw[:50])
            doc  = coll.find_one(flt)
            flat = _bson_to_dict(doc) if doc else None
            return {"document": flat, "found": flat is not None}

        # ── insert-one ────────────────────────────────────────────────────────
        elif op == "insert_one":
            doc_raw = _render(config.get("document", "{}"), context, creds)
            doc     = _parse_json(doc_raw, "Document")
            if not doc:
                raise StepError("Document is empty")
            logger.info("MongoDB: insert_one db=%s coll=%s", db_name, coll_name)
            result  = coll.insert_one(doc)
            return {"inserted_id": str(result.inserted_id), "ok": result.acknowledged}

        # ── update-one ────────────────────────────────────────────────────────
        elif op == "update_one":
            filter_raw = _render(config.get("filter") or "", context, creds)
            update_raw = _render(config.get("update", "{}"), context, creds)
            upsert     = str(config.get("upsert", "")).strip().lower() in ("true", "yes", "1")
            flt    = _filter_for_one(filter_raw)
            upd    = _parse_json(update_raw, "Update")
            logger.info("MongoDB: update_one db=%s coll=%s upsert=%s", db_name, coll_name, upsert)
            result = coll.update_one(flt, upd, upsert=upsert)
            return {
                "matched_count":  result.matched_count,
                "modified_count": result.modified_count,
                "upserted_id":    str(result.upserted_id) if result.upserted_id else None,
                "ok": result.acknowledged,
            }

        # ── delete-one ────────────────────────────────────────────────────────
        elif op == "delete_one":
            filter_raw = _render(config.get("filter") or "", context, creds)
            flt    = _filter_for_one(filter_raw)
            logger.info("MongoDB: delete_one db=%s coll=%s", db_name, coll_name)
            result = coll.delete_one(flt)
            return {"deleted_count": result.deleted_count, "ok": result.acknowledged}

        # ── aggregate ─────────────────────────────────────────────────────────
        elif op == "aggregate":
            pipeline_raw = _render(config.get("pipeline", "[]"), context, creds)
            logger.info("MongoDB: aggregate db=%s coll=%s", db_name, coll_name)
            pipeline = _parse_json(pipeline_raw, "Pipeline", [])
            docs = [_bson_to_dict(d) for d in coll.aggregate(pipeline)]
            return {"documents": docs, "count": len(docs), "document": docs[0] if docs else None}

        # ── count ─────────────────────────────────────────────────────────────
        elif op == "count":
            filter_raw = _render(config.get("filter", "{}"), context, creds)
            flt = _parse_json(filter_raw, "Filter")
            logger.info("MongoDB: count db=%s coll=%s", db_name, coll_name)
            n   = coll.count_documents(flt)
            return {"count": n}

        else:
            raise ValueError(f"MongoDB: unknown operation {op!r}")
    except PyMongoError as exc:
        raise StepError(f"MongoDB: {exc}") from exc
    finally:
        client.close()


def _bson_to_dict(value):
    """Convert ObjectId + other BSON types to plain values for JSON serialisation."""
    if isinstance(value, dict):
        return {k: _bson_to_dict(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_bson_to_dict(v) for v in value]
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)
