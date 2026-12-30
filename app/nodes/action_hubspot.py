"""HubSpot CRM REST API v3 node."""
import ipaddress
import json
import logging
import socket
from urllib import parse as urllib_parse

import httpx
from json import JSONDecodeError
from app.nodes._utils import _json_setting, _render, _resolve_cred_raw, StepError

logger = logging.getLogger(__name__)
NODE_TYPE = "action.hubspot"
LABEL     = "HubSpot"

_BASE = "https://api.hubapi.com"

# ── SSRF protection ────────────────────────────────────────────────────────────

_BLOCKED_NETWORKS = [
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("224.0.0.0/4"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("ff00::/8"),
]
_IMDS_IP = ipaddress.ip_address("169.254.169.254")


def _blocked_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
        if ip == _IMDS_IP:
            return True
        for net in _BLOCKED_NETWORKS:
            if ip in net:
                return True
    except ValueError:
        pass
    return False


def _check_url_ssrf(url: str) -> None:
    parsed = urllib_parse.urlparse(url)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise ValueError(
            f"HubSpot: only http/https URLs are allowed. "
            f"Got scheme '{scheme}' in URL: {url[:100]}"
        )
    host = parsed.hostname
    if not host:
        raise ValueError(f"HubSpot: could not determine hostname from URL: {url[:100]}")
    try:
        addr_info = socket.getaddrinfo(host, None)
    except socket.gaierror:
        raise ValueError(f"HubSpot: could not resolve hostname '{host}' in URL: {url[:100]}")
    for (family, _, _, _, sockaddr) in addr_info:
        ip_str = sockaddr[0]
        if _blocked_ip(ip_str):
            raise ValueError(
                f"HubSpot: URL resolves to blocked address {ip_str}. "
                f"URL: {url[:100]}"
            )


# ── HTTP helper ────────────────────────────────────────────────────────────────

def _req(method, path, token, body=None):
    url  = _BASE + path
    try:
        _check_url_ssrf(url)
    except ValueError as e:
        raise RuntimeError(f"HubSpot SSRF check failed: {e}")

    data = json.dumps(body).encode() if body is not None else None
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type":  "application/json",
        "Accept":        "application/json",
    }
    max_redirects = 10
    while max_redirects > 0:
        try:
            r = httpx.request(method, url, headers=headers, content=data,
                              timeout=httpx.Timeout(15.0), follow_redirects=False)
        except (httpx.HTTPError, OSError) as e:
            logger.warning("HubSpot: connection error — %s", e)
            raise StepError(f"HubSpot could not be reached: {e}") from e

        if r.status_code >= 400:
            try:
                detail = r.json().get("message") or r.text
            except (JSONDecodeError, AttributeError):
                detail = r.text
            raise StepError(f"HubSpot answered {r.status_code}: {detail[:300]}")

        location = r.headers.get("location") or r.headers.get("Location")
        if not location:
            return r.json() if r.content else {}
        max_redirects -= 1
        if max_redirects == 0:
            raise ValueError("HubSpot: too many redirects")
        url = location
        # SSRF check on the redirect target URL (before making the request)
        try:
            _check_url_ssrf(url)
        except ValueError as e:
            raise RuntimeError(f"HubSpot redirect SSRF check failed: {e}")
        logger.info("HubSpot: following redirect to %s", url)
    raise ValueError("HubSpot: redirect loop exceeded")


def _flatten(obj):
    """Return {id, ...properties} for a HubSpot object dict."""
    if not obj:
        return {}
    out = {"id": obj.get("id"), "created_at": obj.get("createdAt"), "updated_at": obj.get("updatedAt")}
    out.update(obj.get("properties", {}))
    return out


def _token(config, context, creds) -> str:
    """The access token: the one typed in the step, or else the one in the chosen credential."""
    token = _render(config.get("access_token") or "", context, creds).strip()
    name  = _render(config.get("credential") or "", context, creds).strip()
    if token:
        return token
    if not name:   # older flows relied on a credential with one of these names
        name = next((n for n in ("access_token", "token") if n in (creds or {})), "")
    if not name:
        raise StepError("HubSpot needs a credential or an access token")
    raw = _resolve_cred_raw(name, creds)
    if raw is None:
        raise StepError(f'There is no credential "{name}" in this workspace')
    try:
        fields = json.loads(raw)
    except JSONDecodeError:
        return raw.strip()   # a generic secret: the token itself
    if not isinstance(fields, dict):
        return raw.strip()
    token = next((fields[k] for k in ("access_token", "token", "api_key", "key", "secret") if fields.get(k)), "")
    if not token:
        raise StepError(f'The credential "{name}" holds no access token')
    return str(token).strip()


def _setting(config, context, creds, name: str, *old_names) -> str:
    """A setting that may not be empty."""
    value = next((config[k] for k in (name, *old_names) if config.get(k)), "")
    value = str(_render(value, context, creds)).strip()
    if not value:
        raise StepError(f"{name.replace('_', ' ').capitalize().replace(' id', ' ID')} is empty")
    return value


def run(config, inp, context, logger, creds=None, **kwargs):
    token = _token(config, context, creds)

    op          = _render(config.get("operation") or "get_contact", context, creds)
    object_type = _render(config.get("object_type") or "contacts", context, creds)
    logger.info("HubSpot: op=%s object_type=%s", op, object_type)

    # ── get contact / company / deal ──────────────────────────────────────
    if op in ("get_contact", "get_object"):
        obj_id   = _setting(config, context, creds, "object_id")
        props    = _render(config.get("properties", ""), context, creds)
        qs       = f"?properties={props}" if props else ""
        result   = _req("GET", f"/crm/v3/objects/{object_type}/{obj_id}{qs}", token)
        flat     = _flatten(result)
        logger.info("HubSpot: %s retrieved id=%s", op, flat.get("id"))
        return {"object": flat, "id": flat.get("id"), "properties": result.get("properties", {}), "raw": result}

    # ── create contact / company / deal ───────────────────────────────────
    elif op in ("create_contact", "create_object"):
        logger.info("HubSpot: creating %s", object_type)
        props = _json_setting(_render(config.get("properties"), context, creds), "Properties", {})
        result = _req("POST", f"/crm/v3/objects/{object_type}", token, {"properties": props})
        flat   = _flatten(result)
        logger.info("HubSpot: %s created id=%s", op, flat.get("id"))
        return {"object": flat, "id": flat.get("id"), "properties": result.get("properties", {}), "raw": result}

    # ── update contact / company / deal ───────────────────────────────────
    elif op in ("update_contact", "update_object"):
        obj_id    = _setting(config, context, creds, "object_id")
        logger.info("HubSpot: updating %s id=%s", object_type, obj_id)
        props = _json_setting(_render(config.get("properties"), context, creds), "Properties", {})
        result = _req("PATCH", f"/crm/v3/objects/{object_type}/{obj_id}", token, {"properties": props})
        flat   = _flatten(result)
        logger.info("HubSpot: %s updated id=%s", op, flat.get("id"))
        return {"object": flat, "id": flat.get("id"), "properties": result.get("properties", {}), "raw": result}

    # ── search contacts / companies / deals ───────────────────────────────
    elif op == "search":
        logger.info("HubSpot: search %s", object_type)
        filters_raw  = _render(config.get("filters", "[]"), context, creds)
        props_str    = _render(config.get("properties", ""), context, creds)
        try: limit = int(_render(config.get("limit", "20"), context, creds))
        except (ValueError, TypeError): limit = 20
        after_cursor = _render(config.get("after", ""), context, creds)
        filters = _json_setting(filters_raw, "Filters", [])
        body = {"filterGroups": [{"filters": filters}], "limit": min(limit, 200)}
        if props_str:
            body["properties"] = [p.strip() for p in props_str.split(",") if p.strip()]
        if after_cursor:
            body["after"] = after_cursor
        result  = _req("POST", f"/crm/v3/objects/{object_type}/search", token, body)
        results = [_flatten(r) for r in result.get("results", [])]
        paging  = result.get("paging", {})
        logger.info("HubSpot: search returned %d results has_more=%s", len(results), bool(paging.get("next")))
        return {
            "results":  results,
            "count":    len(results),
            "total":    result.get("total", len(results)),
            "after":    paging.get("next", {}).get("after"),
            "has_more": bool(paging.get("next")),
            "raw":      result,
        }

    # ── get deal ──────────────────────────────────────────────────────────
    elif op == "get_deal":
        deal_id = _setting(config, context, creds, "deal_id")
        result  = _req("GET", f"/crm/v3/objects/deals/{deal_id}?properties=dealname,amount,dealstage,closedate,pipeline", token)
        flat    = _flatten(result)
        logger.info("HubSpot: get_deal retrieved id=%s", flat.get("id"))
        return {"object": flat, "id": flat.get("id"), "properties": result.get("properties", {}), "raw": result}

    # ── create deal ───────────────────────────────────────────────────────
    elif op == "create_deal":
        logger.info("HubSpot: creating deal")
        props = _json_setting(_render(config.get("properties"), context, creds), "Properties", {})
        result = _req("POST", "/crm/v3/objects/deals", token, {"properties": props})
        flat   = _flatten(result)
        logger.info("HubSpot: create_deal created id=%s", flat.get("id"))
        return {"object": flat, "id": flat.get("id"), "properties": result.get("properties", {}), "raw": result}

    # ── associate ─────────────────────────────────────────────────────────
    elif op == "associate":
        from_type = _setting(config, context, creds, "from_type", "from_object_type")
        from_id   = _setting(config, context, creds, "from_id", "from_object_id")
        to_type   = _setting(config, context, creds, "to_type", "to_object_type")
        to_id     = _setting(config, context, creds, "to_id", "to_object_id")
        _req("PUT", f"/crm/v4/objects/{from_type}/{from_id}/associations/default/{to_type}/{to_id}", token)
        logger.info("HubSpot: associate %s/%s -> %s/%s", from_type, from_id, to_type, to_id)
        return {"ok": True}

    else:
        raise ValueError(f"HubSpot: unknown operation '{op}'")

