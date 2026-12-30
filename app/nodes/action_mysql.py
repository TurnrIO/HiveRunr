"""MySQL query node — dedicated MySQL/MariaDB action.

Uses pymysql.

Credential JSON fields:
  host      — DB hostname (default: localhost)
  port      — port (default: 3306)
  username  — login user (alias: user)
  password  — login password
  database  — schema/database name (alias: db)
  charset   — character set (default: utf8mb4)
  dsn       — full DSN string, e.g. "mysql://user:pass@host:3306/db"
              (overrides individual fields when present)

Output shape
------------
{
  "rows":     [ {col: val, …}, … ],   — all result rows as dicts
  "count":    N,                       — len(rows)
  "columns":  ["col1", "col2", …],    — column names (empty for non-SELECT)
  "row":      {col: val},             — first row shortcut (or {})
  "affected": N,                       — rowcount for INSERT/UPDATE/DELETE
  "last_insert_id": N,                — LAST_INSERT_ID() after INSERT
}
"""
from __future__ import annotations

import ipaddress
import json
import logging
import socket
from urllib.parse import unquote, urlsplit
from json import JSONDecodeError

from ._utils import _render, _resolve_cred_raw, StepError

logger = logging.getLogger(__name__)

NODE_TYPE = "action.mysql"
LABEL     = "MySQL Query"

_BLOCKED_NETWORKS = [
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("0.0.0.0/8"),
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
        raise ValueError(f"SSRF blocked: could not resolve hostname '{host}'")


# ── Connection helpers ────────────────────────────────────────────────────────

def _parse_dsn(dsn: str) -> dict:
    """The parts of mysql://user:pass@host:port/db"""
    parts = urlsplit(dsn)
    if not parts.scheme.lower().startswith("mysql") or not parts.hostname:
        raise StepError("The connection string must look like mysql://user:password@host:3306/database")
    return {
        "username": unquote(parts.username or ""),
        "password": unquote(parts.password or ""),
        "host":     parts.hostname,
        "port":     parts.port or 3306,
        "database": unquote(parts.path.lstrip("/")),
    }


def _build_connect_kwargs(cred: dict) -> dict:
    dsn = cred.get("dsn", "").strip()
    if dsn:
        parsed = _parse_dsn(dsn)
        cred = {**parsed, **{k: v for k, v in cred.items() if k != "dsn"}}

    host     = cred.get("host", "localhost")
    port     = int(cred.get("port") or 3306)
    username = cred.get("username") or cred.get("user", "root")
    password = cred.get("password", "")
    database = cred.get("database") or cred.get("db", "")
    charset  = cred.get("charset", "utf8mb4")

    kw: dict = {
        "host":    host,
        "port":    port,
        "user":    username,
        "password": password,
        "charset": charset,
        "connect_timeout": 15,
    }
    if database:
        kw["database"] = database
    return kw


def _connect(kw: dict):
    import pymysql
    import pymysql.cursors
    try:
        return pymysql.connect(**kw, cursorclass=pymysql.cursors.DictCursor)
    except pymysql.MySQLError as exc:
        raise StepError(f"MySQL refused the connection: {exc.args[-1]}") from exc


def _normalize_params(raw: str, context: dict, creds: dict):
    """The query parameters. A single value may be given without a list."""
    if not raw or not raw.strip():
        return []
    try:
        val = json.loads(_render(raw, context, creds))
    except JSONDecodeError as exc:
        raise StepError('Params is not valid JSON. Write a list, with text in quotes: ["{{input.name}}", 5]. '
                        f"({exc.msg}, column {exc.colno})") from None
    return val if isinstance(val, list) else [val]


# ── Node entry point ──────────────────────────────────────────────────────────

def run(config: dict, inp: dict, context: dict, logger, creds=None, **kwargs) -> dict:
    creds = creds or {}

    logger.info("[action.mysql] invoked")


    # Resolve credential
    cred_name = _render(config.get("credential", ""), context, creds)
    raw_cred  = _resolve_cred_raw(cred_name, creds)
    try:
        cred = json.loads(raw_cred) if raw_cred else {}
    except (JSONDecodeError, TypeError):
        cred = {}

    if not cred:
        raise ValueError(
            "action.mysql: no credential configured. "
            "Set 'credential' to a credential whose value is a JSON object "
            "with host/port/username/password/database fields (or a 'dsn' key)."
        )

    connect_kw = _build_connect_kwargs(cred)

    query = _render(config.get("query", ""), context, creds).strip()
    if not query:
        raise ValueError("action.mysql: 'query' is required")

    params    = _normalize_params(config.get("params", ""), context, creds)
    try: row_limit = int(_render(str(config.get("row_limit", "1000")), context, creds))
    except (ValueError, TypeError): row_limit = 1000

    logger.info(
        "[action.mysql] host=%s db=%s query=%s",
        connect_kw.get('host'), connect_kw.get('database'),
        query[:80] + ('…' if len(query) > 80 else ''),
    )

    # ── SSRF: resolve hostname before connecting ───────────────────────────
    _check_ssrf(connect_kw.get('host', 'localhost'), connect_kw.get('port', 3306))

    conn = _connect(connect_kw)
    try:
        with conn.cursor() as cur:
            if params:
                cur.execute(query, params)
            else:
                cur.execute(query)

            affected       = cur.rowcount if cur.rowcount is not None else 0
            last_insert_id = conn.insert_id() or 0

            columns: list = []
            rows: list    = []

            if cur.description:
                columns = [d[0] for d in cur.description]
                raw_rows = cur.fetchall() or []
                rows = [dict(r) for r in raw_rows]
                if row_limit and len(rows) > row_limit:
                    rows = rows[:row_limit]
                    logger.info("[action.mysql] result truncated to %s rows", row_limit)

        conn.commit()
        logger.info("[action.mysql] rows=%s affected=%s", len(rows), affected)

        return {
            "rows":           rows,
            "count":          len(rows),
            "columns":        columns,
            "row":            rows[0] if rows else {},
            "affected":       affected,
            "last_insert_id": last_insert_id,
        }

    except Exception as exc:   # closing the connection undoes what was not committed
        raise StepError(f"The query failed: {exc.args[-1] if exc.args else exc}") from exc
    finally:
        conn.close()
