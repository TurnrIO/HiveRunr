"""Google Sheets API action node."""
import ipaddress
import logging
import socket
import urllib.parse
import httpx
import json
from json import JSONDecodeError
from types import SimpleNamespace
from app.nodes._utils import StepError, _json_setting, _render, _resolve_cred_raw

logger = logging.getLogger(__name__)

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
    parsed = urllib.parse.urlparse(url)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise ValueError(
            f"Google Sheets: only http/https URLs are allowed. "
            f"Got scheme '{scheme}' in URL: {url[:100]}"
        )
    host = parsed.hostname
    if not host:
        raise ValueError(f"Google Sheets: could not determine hostname from URL: {url[:100]}")
    try:
        addr_info = socket.getaddrinfo(host, None)
    except socket.gaierror:
        raise ValueError(f"Google Sheets: could not resolve hostname '{host}' in URL: {url[:100]}")
    for (family, _, _, _, sockaddr) in addr_info:
        ip_str = sockaddr[0]
        if _blocked_ip(ip_str):
            raise ValueError(
                f"Google Sheets: URL resolves to blocked address {ip_str}. "
                f"URL: {url[:100]}"
            )


def _send(url, method="GET", body=None, headers=None, timeout=None, **kwargs):
    """How the Google library sends its sign-in request."""
    _check_url_ssrf(url)
    try:
        r = httpx.request(method, url, content=body, headers=headers, timeout=timeout or 30)
    except (httpx.HTTPError, OSError) as exc:
        raise StepError(f"Google could not be reached: {exc}") from exc
    return SimpleNamespace(status=r.status_code, headers=r.headers, data=r.content)


NODE_TYPE = "action.google_sheets"
LABEL = "Google Sheets"


def run(config, inp, context, logger, creds=None, **kwargs):
    """Interact with Google Sheets API via service account."""
    logger.info("[action.google_sheets] Starting Google Sheets run")
    from google.oauth2 import service_account as _sa
    from google.auth.exceptions import GoogleAuthError

    cred_name = _render(config.get('credential', ''), context, creds)
    service_account_json = _render(config.get('service_account_json') or '', context, creds).strip()

    if not service_account_json and cred_name:
        raw = _resolve_cred_raw(cred_name, creds)
        if raw is None:
            raise StepError(f'There is no credential "{cred_name}" in this workspace')
        try:
            service_account_json = json.loads(raw).get('json', raw)
        except (JSONDecodeError, AttributeError):
            service_account_json = raw

    if not service_account_json:
        raise ValueError("Google Sheets: no service account credential configured")

    spreadsheet_id = _render(config.get('spreadsheet_id', ''), context, creds)
    action = config.get('action') or 'read_range'
    sheet_range = _render(config.get('range') or 'Sheet1!A1:Z100', context, creds)

    logger.info("Google Sheets: op=%s spreadsheet=%s", action, spreadsheet_id)

    if not spreadsheet_id:
        raise ValueError("Google Sheets: spreadsheet_id required")

    # Get access token via service account JWT
    try:
        creds_dict = json.loads(service_account_json)
    except JSONDecodeError as exc:
        raise ValueError(f"Google Sheets: auth failed — invalid JSON in credential: {exc}") from exc

    try:
        account = _sa.Credentials.from_service_account_info(
            creds_dict,
            scopes=['https://www.googleapis.com/auth/spreadsheets']
        )
        account.refresh(_send)
    except (ValueError, AttributeError) as exc:
        raise StepError(f"This is not a valid Google service account: {exc}") from exc
    except GoogleAuthError as exc:
        raise StepError(f"Google does not accept the service account: {exc.args[0] if exc.args else exc}") from exc
    access_token = account.token

    headers = {'Authorization': f'Bearer {access_token}', 'Content-Type': 'application/json'}
    sheets_base = f'https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}'
    try:
        _check_url_ssrf(sheets_base)
    except ValueError as exc:
        logger.warning("Google Sheets: SSRF check failed — %s", exc)
        return {"__error": f"Google Sheets SSRF check failed: {exc}"}

    def call(method, suffix='', **kw):
        address = f"{sheets_base}/values/{urllib.parse.quote(sheet_range, safe='')}{suffix}"
        try:
            r = httpx.request(method, address, headers=headers, timeout=30, **kw)
        except (httpx.HTTPError, OSError) as exc:
            raise StepError(f"Google Sheets could not be reached: {exc}") from exc
        if r.status_code >= 400:
            try:
                detail = r.json()['error']['message']
            except (JSONDecodeError, KeyError, TypeError):
                detail = r.text
            raise StepError(f"Google Sheets answered {r.status_code}: {detail[:300]}")
        return r.json()

    def rows_to_write():
        rows = _json_setting(_render(config.get('rows_json') or config.get('values_json'), context, creds), "Rows JSON", [])
        if not rows:
            raise StepError("Rows JSON is empty")
        if not all(isinstance(row, list) for row in rows):
            raise StepError('Rows JSON must be a list of rows: [["Alice", 30], ["Bob", 25]]')
        return {'values': rows, 'majorDimension': 'ROWS'}

    if action == 'read_range':
        data = call('GET')
        rows = data.get('values', [])
        header = _render(str(config.get('header_row') or 'true'), context, creds).strip().lower()
        if header in ('false', 'no', '0', 'off'):
            return {'rows': rows, 'count': len(rows), 'range': data.get('range')}
        names = rows[0] if rows else []
        # Google leaves out empty cells at the end of a row
        records = [dict(zip(names, row + [''] * (len(names) - len(row)))) for row in rows[1:]]
        logger.info("Google Sheets: read_range complete records=%d range=%s", len(records), data.get('range'))
        return {'rows': rows, 'records': records, 'count': len(records), 'range': data.get('range')}

    if action == 'write_range':
        return call('PUT', json=rows_to_write(), params={'valueInputOption': 'USER_ENTERED'})

    if action == 'append_rows':
        return call('POST', ':append', json=rows_to_write(),
                    params={'valueInputOption': 'USER_ENTERED', 'insertDataOption': 'INSERT_ROWS'})

    if action == 'clear_range':
        return call('POST', ':clear')

    raise ValueError(f"Google Sheets: unknown action '{action}'")
