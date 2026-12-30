"""HTTP redirects, and the steps for MySQL, MongoDB, S3 and PDF."""
import base64
import io
import json
from unittest import mock

import httpx
import pytest

from app.nodes import action_http_request as http
from app.nodes import action_mongodb, action_mysql, action_pdf, action_postgres, action_s3
from app.nodes._utils import StepError, _open_url

LOG = mock.Mock()


def fetch(monkeypatch, redirects, config, creds=None):
    """Run HTTP Request against made-up redirects {address: (status, next address)}; returns what was sent."""
    sent = []

    def answer(request):
        sent.append(request)
        status, to = redirects.get(str(request.url), (200, None))
        return httpx.Response(status, headers={"location": to} if to else {}, json={})

    real = httpx.Client
    monkeypatch.setattr(http, "_check_url_ssrf", lambda url: None)
    monkeypatch.setattr(http.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(answer), **kw))
    http.run(config, {}, {}, LOG, creds or {})
    return sent


CONFIG = {"url": "https://api.example.com/a", "credential": "c", "headers_json": '{"X-Api-Key": "k", "Accept": "text/csv"}'}
CREDS = {"c": '{"token": "t"}'}


@pytest.mark.parametrize("target, kept", [
    ("https://api.example.com/b", True),
    ("/b", True),
    ("https://other.example.com/b", False),
    ("https://api.example.com:8443/b", False),
    ("http://api.example.com/b", False),
])
def test_tokens_stay_on_the_site(monkeypatch, target, kept):
    first, second = fetch(monkeypatch, {"https://api.example.com/a": (302, target)}, CONFIG, CREDS)
    assert (first.headers["authorization"], first.headers["x-api-key"]) == ("Bearer t", "k")
    assert ("authorization" in second.headers, "x-api-key" in second.headers) == (kept, kept)
    assert second.headers["accept"] == "text/csv"


def test_tokens_do_not_come_back_after_a_detour(monkeypatch):
    sent = fetch(monkeypatch, {"https://api.example.com/a": (302, "https://other.example.com/"),
                               "https://other.example.com/": (302, "https://api.example.com/b")}, CONFIG, CREDS)
    assert "authorization" not in sent[2].headers


@pytest.mark.parametrize("status, method, body", [(302, "GET", b""), (303, "GET", b""), (307, "POST", b'{"a":1}')])
def test_method_after_a_redirect(monkeypatch, status, method, body):
    sent = fetch(monkeypatch, {"https://api.example.com/a": (status, "/b")},
                 {"url": "https://api.example.com/a", "method": "POST", "body_json": '{"a": 1}'})
    assert (sent[1].method, sent[1].content.replace(b" ", b"")) == (method, body)


def test_endless_redirect(monkeypatch):
    with pytest.raises(StepError, match="keeps redirecting"):
        fetch(monkeypatch, {"https://api.example.com/a": (302, "/a")}, {"url": "https://api.example.com/a"})


@pytest.mark.parametrize("secret, header, value", [
    ("plain", "authorization", "Bearer plain"),
    ('{"key": "k"}', "authorization", "Bearer k"),
    ('{"key": "k", "header": "X-Key"}', "x-key", "k"),
    ('{"username": "u", "password": "p"}', "authorization", "Basic dTpw"),
])
def test_http_credentials(monkeypatch, secret, header, value):
    config = {"url": "https://api.example.com/a", "credential": "c"}
    assert fetch(monkeypatch, {}, config, {"c": secret})[0].headers[header] == value
    with pytest.raises(StepError, match="no credential"):
        fetch(monkeypatch, {}, config, {"other": secret})


def test_other_steps_keep_tokens_on_the_site():
    import urllib.request
    handler = next(h for h in _open_url.__self__.handlers if type(h).__name__ == "_SameSiteRedirects")
    request = urllib.request.Request("https://api.example.com/a", headers={"Authorization": "x"})
    assert handler.redirect_request(request, None, 302, "", {}, "https://api.example.com/b")
    with pytest.raises(StepError, match="another site"):
        handler.redirect_request(request, None, 302, "", {}, "https://other.example.com/b")


# ── databases ─────────────────────────────────────────────────────────────────

def test_mysql_connection_string():
    kw = action_mysql._build_connect_kwargs({"dsn": "mysql://me:p%40ss@db.example.com/app"})
    assert (kw["user"], kw["password"], kw["host"], kw["port"], kw["database"]) == ("me", "p@ss", "db.example.com", 3306, "app")
    assert action_postgres._build_dsn({"dsn": "mysql://me:p%40ss@db.example.com/app"}) == (None, "mysql", kw)
    with pytest.raises(StepError, match="must look like"):
        action_mysql._build_connect_kwargs({"dsn": "db.example.com"})


def test_every_host_of_a_connection_is_checked():
    assert action_postgres._hosts("postgresql://u:p@a,b/x?hostaddr=10.0.0.1", {}) == ["a", "b", "10.0.0.1"]
    with pytest.raises(StepError) as error:
        action_postgres._hosts("postgresql://u:hunter2@[bad", {})
    assert "hunter2" not in str(error.value)
    with pytest.raises(ValueError, match="internal"):
        action_mongodb._get_client("mongodb://u:p@93.184.216.34,127.0.0.1/x")


def test_mongodb_wants_a_filter_for_one_document(monkeypatch):
    client = mock.MagicMock()
    monkeypatch.setattr(action_mongodb, "_get_client", lambda uri: client)
    config = {"credential": "c", "database": "d", "collection": "x", "update": '{"$set": {"a": 1}}', "upsert": "false"}
    creds = {"c": "mongodb://db.example.com"}
    for operation in ("update_one", "delete_one"):
        with pytest.raises(StepError, match="Filter is empty"):
            action_mongodb.run({**config, "operation": operation, "filter": ""}, {}, {}, LOG, creds)
    action_mongodb.run({**config, "operation": "update_one", "filter": '{"_id": {"$oid": "65a1b2c3d4e5f60718293a4b"}}'}, {}, {}, LOG, creds)
    call = client["d"]["x"].update_one.call_args
    assert type(call.args[0]["_id"]).__name__ == "ObjectId" and call.kwargs["upsert"] is False


# ── S3 ────────────────────────────────────────────────────────────────────────

def test_s3_reads_the_saved_credential():
    client = action_s3._make_client({"access_key_id": "id", "secret_access_key": "key", "region": "eu-west-1"})
    assert client.meta.region_name == "eu-west-1"
    with pytest.raises(StepError, match="access key"):
        action_s3._make_client({"region": "eu-west-1"})
    with pytest.raises(StepError, match="endpoint"):
        action_s3._make_client({"access_key_id": "i", "secret_access_key": "k", "endpoint_url": "http://127.0.0.1:9000"})


def test_s3_stores_a_pdf_as_it_is(monkeypatch):
    client = mock.Mock()
    client.put_object.return_value = {}
    monkeypatch.setattr(action_s3, "_make_client", lambda cred, timeout: client)
    config = {"credential": "c", "operation": "put", "bucket": "b", "key": "k", "content_encoding": "base64"}
    creds = {"c": json.dumps({"access_key_id": "i"})}
    action_s3.run({**config, "content": base64.b64encode(b"%PDF\xff").decode()}, {}, {}, LOG, creds)
    assert client.put_object.call_args.kwargs["Body"] == b"%PDF\xff"
    with pytest.raises(StepError, match="not base64"):
        action_s3.run({**config, "content": "%PDF"}, {}, {}, LOG, creds)


# ── PDF ───────────────────────────────────────────────────────────────────────

def pages(html, **config):
    pytest.importorskip("xhtml2pdf", reason="left out of requirements.txt for now")
    from pypdf import PdfReader
    out = action_pdf.run({"html": html, **config}, {}, {"name": "Zoë"}, LOG)
    return PdfReader(io.BytesIO(base64.b64decode(out["pdf_bytes"]))).pages


@pytest.mark.parametrize("html", ["<h1>For Zoë</h1>", "<html><head></head><body><h1>For Zoë</h1></body></html>"])
def test_pdf(html):
    page = pages(html, page_size="letter", orientation="landscape")[0]
    assert "For Zoë" in page.extract_text()
    assert (round(page.mediabox.width), round(page.mediabox.height)) == (792, 612)


def test_pdf_says_why_it_cannot_run(monkeypatch):
    monkeypatch.setitem(__import__("sys").modules, "xhtml2pdf", None)
    with pytest.raises(StepError, match="not available yet"):
        action_pdf.run({"html": "x"}, {}, {}, LOG)


def test_pdf_cannot_load_files_of_the_server(tmp_path):
    Image = pytest.importorskip("PIL.Image", reason="comes with xhtml2pdf")
    picture = tmp_path / "a.png"
    Image.new("RGB", (9, 9), "red").save(picture)
    data = "data:image/png;base64," + base64.b64encode(picture.read_bytes()).decode()
    assert len(pages(f'<img src="{data}">')[0].images) == 1
    for source in (picture, f"file://{picture}"):
        assert len(pages(f'<p>x</p><img src="{source}">')[0].images) == 0
