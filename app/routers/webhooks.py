"""Webhook trigger router + rate limiting."""
import hashlib
import hmac
import json
from json import JSONDecodeError
import logging
import psycopg2
import redis
import os

GRAPH_IMPORT_MAX_BYTES = 10 * 1024 * 1024  # 10 MB — matches graphs.py limit

log = logging.getLogger(__name__)

from fastapi import APIRouter, HTTPException, Request
from app.routers._rate_limit import limiter
from fastapi.responses import JSONResponse, PlainTextResponse, Response

from app.core.db import get_graph_by_token, get_ratelimit_policy
from app.core.dispatch import dispatch_graph, is_inline
from app.core.webhook_answer import has_answer_step, wait_for_answer

router = APIRouter()


def _check_webhook_rate(token: str) -> tuple[bool, int, int]:
    """Returns (allowed, limit, window). Reads config live from app_settings."""
    policy = get_ratelimit_policy()
    limit  = policy["limit"]
    window = policy["window"]
    if limit <= 0:
        return True, limit, window
    try:
        import redis as _redis
        r = _redis.from_url(os.environ.get("REDIS_URL", "redis://redis:6379/0"))
        key = f"wh_rate:{token}"
        pipe = r.pipeline()
        pipe.incr(key)
        pipe.expire(key, window)
        count, _ = pipe.execute()
        return count <= limit, limit, window
    except (redis.exceptions.RedisError, OSError, TimeoutError):  # Redis connection/network failures → fail closed
        log.warning(f"Redis unavailable for webhook rate limit check: {token} — fail closed, returning denied")
        return False, limit, window


def _webhook_steps(g: dict) -> list[dict]:
    """The data of a flow's Webhook Trigger steps. *g* is a row of graph_workflows.

    Raises ValueError for a flow that cannot be read: its secret is unknown then,
    so the call must be refused.
    """
    try:
        nodes = json.loads(g.get("graph_json") or "{}").get("nodes") or []
        steps = [n.get("data") or {} for n in nodes
                 if "trigger.webhook" in (n.get("type"), (n.get("data") or {}).get("type"))]
        return [{**s, "config": s.get("config") or {}} for s in steps]
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError(f"flow {g.get('id')} cannot be read: {exc}") from exc


def _webhook_config(g: dict) -> dict | None:
    """The settings of the first Webhook Trigger step that is on.

    {} for a flow without such a step, which its address starts as well;
    None when every one of them is disabled.
    """
    steps = _webhook_steps(g)
    enabled = [s["config"] for s in steps if not s.get("disabled")]
    if enabled:
        return enabled[0]
    return None if steps else {}


def _verify_hmac(secret: str, body: bytes, signature_header: str) -> bool:
    """Verify X-Hub-Signature-256 header (same convention as GitHub webhooks)."""
    if not signature_header:
        return False
    expected = "sha256=" + hmac.new(
        secret.encode(), body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header)


@router.post("/webhook/{token}")
@limiter.limit("60/minute")
async def webhook_trigger(token: str, request: Request):
    g = get_graph_by_token(token)
    if not g:
        raise HTTPException(404, "Unknown webhook token")
    if not g.get("enabled"):
        raise HTTPException(403, "Graph is disabled")

    # ── Workspace ownership guard ────────────────────────────────────────────
    # External callers (GitHub, Zapier, etc.) have no workspace context — they
    # only prove they hold the webhook token.  Internal API clients that DO have
    # a workspace identity (via X-Workspace-Id header) must match the graph's
    # workspace so a token for Graph-A in Workspace-1 cannot be used to trigger
    # a graph whose workspace is a different one.
    caller_ws = request.headers.get("X-Workspace-Id", "").strip()
    if caller_ws:
        try:
            caller_ws_int = int(caller_ws)
            graph_ws = g.get("workspace_id")
            if graph_ws is not None and caller_ws_int != graph_ws:
                raise HTTPException(
                    403,
                    f"Webhook token is not valid for workspace {caller_ws_int}",
                )
        except ValueError:
            raise HTTPException(400, "X-Workspace-Id must be an integer")

    allowed, limit, window = _check_webhook_rate(token)
    if not allowed:
        raise HTTPException(429, f"Rate limit exceeded — max {limit} calls per {window}s")

    try:
        cfg = _webhook_config(g)
    except ValueError as exc:
        log.error("Webhook call refused: %s", exc)
        raise HTTPException(500, "This flow cannot be read")
    if cfg is None:
        raise HTTPException(403, "The Webhook Trigger step of this flow is disabled")

    # ── CORS / allowed origins ─────────────────────────────────────────────
    allowed_origins_raw = (cfg.get("allowed_origins") or "").strip()
    origin = request.headers.get("origin", "")
    if allowed_origins_raw and origin:
        allowed_list = [o.strip() for o in allowed_origins_raw.splitlines() if o.strip()]
        if allowed_list and origin not in allowed_list and "*" not in allowed_list:
            raise HTTPException(403, f"Origin '{origin}' is not allowed")

    # ── Read raw body (needed for HMAC verification before parsing JSON) ───
    body = await request.body()

    # ── Size guard ─────────────────────────────────────────────────────────
    if len(body) > GRAPH_IMPORT_MAX_BYTES:
        raise HTTPException(413, f"Payload too large — maximum {GRAPH_IMPORT_MAX_BYTES // (1024*1024)} MB")

    # ── HMAC-SHA256 signature verification ────────────────────────────────
    secret = (cfg.get("secret") or "").strip()
    if secret:
        sig_header = request.headers.get("x-hub-signature-256", "")
        if not sig_header:
            raise HTTPException(401, "Missing X-Hub-Signature-256 header (HMAC secret configured)")
        if not _verify_hmac(secret, body, sig_header):
            raise HTTPException(401, "Invalid webhook signature")

    # ── Parse payload ──────────────────────────────────────────────────────
    try:
        payload = json.loads(body) if body else {}
    except JSONDecodeError:
        payload = {}

    workspace_id = g.get("workspace_id")

    task_id = dispatch_graph(
        g["id"],
        payload,
        workspace_id=workspace_id,
        priority=g.get("priority", 5),
    )

    # ── CORS response headers ──────────────────────────────────────────────
    headers = {}
    if allowed_origins_raw and origin:
        headers["Access-Control-Allow-Origin"] = origin
    elif not allowed_origins_raw:
        headers["Access-Control-Allow-Origin"] = "*"

    # The step reports through Redis, which is not there for an inline run
    nodes = json.loads(g.get("graph_json") or "{}").get("nodes") or []
    if has_answer_step(nodes) and not is_inline(task_id):
        answer = await wait_for_answer(task_id)
        if answer:
            return _answer(answer, task_id, headers)

    return JSONResponse(
        {"queued": True, "task_id": task_id, "graph": g["name"]},
        headers=headers,
    )


def _answer(answer: dict, task_id: str, headers: dict) -> Response:
    """What the Answer Webhook step says. Never HTML: this address shares its site with the admin pages."""
    if "status" not in answer:   # the run failed, or the answer was too large to keep
        return JSONResponse({"error": "The flow failed", "task_id": task_id}, 500, headers)
    headers = {**headers, "X-Content-Type-Options": "nosniff"}
    if answer["status"] in (204, 205):   # may not have a body
        return Response(status_code=answer["status"], headers=headers)
    kind = PlainTextResponse if answer["type"] == "text" else JSONResponse
    return kind(answer["body"], answer["status"], headers)


@router.options("/webhook/{token}")
async def webhook_preflight(token: str, request: Request):
    """Handle CORS preflight for webhook endpoints."""
    g = get_graph_by_token(token)
    try:
        cfg = (_webhook_config(g) if g else None) or {}
    except ValueError:
        cfg = {}   # the call itself is refused
    allowed_origins_raw = (cfg.get("allowed_origins") or "").strip()
    origin = request.headers.get("origin", "*")

    allow_origin = "*"
    if allowed_origins_raw:
        allowed = [o.strip() for o in allowed_origins_raw.splitlines() if o.strip()]
        allow_origin = origin if origin in allowed or "*" in allowed else "null"

    return JSONResponse(
        {},
        headers={
            "Access-Control-Allow-Origin":  allow_origin,
            "Access-Control-Allow-Methods": "POST, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type, X-Hub-Signature-256",
            "Access-Control-Max-Age":       "86400",
        },
    )
