"""The steps for working with data."""
import hashlib
import hmac
import json
import types

import pytest

from app.nodes import get_handler
from app.nodes._utils import StepError

PEOPLE = [{"name": "Bo", "city": "Oslo", "price": "9"}, {"name": "ann", "city": "Rome", "price": "10"},
          {"name": "Cy", "city": "Oslo", "price": "2.5"}]
LOGGER = types.SimpleNamespace(info=lambda *a: None)


def do(step, inp=None, context=None, **config):
    context = {**(context or {}), "__input__": inp}   # as the executor does
    return get_handler(f"action.{step}")(config, inp, context, LOGGER, creds={"key": "hunter2"})


def names(result):
    return [p["name"] for p in result["items"]]


# ── lists ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("config, order", [
    ({"by": "price"}, ["Cy", "Bo", "ann"]),   # 2.5, 9, 10: numbers written as text
    ({"by": "price", "order": "descending"}, ["ann", "Bo", "Cy"]),
    ({"by": "name"}, ["ann", "Bo", "Cy"]),
    ({"by": "city", "order": "descending"}, ["ann", "Bo", "Cy"]),   # equal ones stay in order
    ({"by": "price", "limit": "1"}, ["Cy"]),
])
def test_sort(config, order):
    assert names(do("sort", {"items": PEOPLE}, field="items", **config)) == order


def test_sort_puts_empty_values_last():
    items = [{"n": None}, {"n": 2}, {}, {"n": 1}]
    assert do("sort", items, by="n")["items"] == [{"n": 1}, {"n": 2}, {"n": None}, {}]
    assert do("sort", items, by="n", order="descending")["items"][0] == {"n": 2}
    assert do("sort", ["10", 9, "x"])["items"] == ["10", 9, "x"]   # not all numbers: as text
    assert do("sort", [])["items"] == []


def test_a_list_can_come_from_any_step():
    out = do("sort", {}, {"csv": {"rows": PEOPLE}}, field="{{csv.rows}}", by="name")
    assert names(out) == ["ann", "Bo", "Cy"]


def test_unique():
    assert names(do("unique", PEOPLE, by="city")) == ["Bo", "ann"]
    out = do("unique", PEOPLE, by="city", keep="last")
    assert names(out) == ["ann", "Cy"] and out["removed"] == 1
    assert do("unique", [1, "1", 1, {"a": 1, "b": 2}, {"b": 2, "a": 1}])["items"] == [1, "1", {"a": 1, "b": 2}]


def test_split():
    assert do("split", [1, 2, 3], size="2") == {"items": [[1, 2], [3]], "count": 2}
    assert do("split", {"body": "a, b,,c"}, operation="text", separator=",")["items"] == ["a", "b", "c"]
    assert do("split", "a\nb\n", operation="text")["items"] == ["a", "b"]


def test_group():
    oslo, rome = do("group", PEOPLE, by="city", totals="price")["items"]
    assert (oslo["key"], oslo["count"], oslo["totals"], len(oslo["items"])) == ("Oslo", 2, {"price": 11.5}, 2)
    assert rome["totals"] == {"price": 10}


def test_edit_fields():
    person = {"name": 'Bo "B"', "mail": "b@x.example", "password": "p", "n": 3}
    out = do("edit_fields", person, remove="password", rename='{"mail": "email"}',
             add='{"hello": "Hi {{item.name}}", "n2": "{{item.n}}", "from": "{{input.mail}}"}')
    assert out == {"name": 'Bo "B"', "email": "b@x.example", "n": 3, "hello": 'Hi Bo "B"', "n2": 3, "from": "b@x.example"}
    assert person["mail"] and "hello" not in person   # what the step before passed on stays as it was
    assert do("edit_fields", {"items": PEOPLE}, field="items", keep="name", add='{"at": "{{item.city}}"}')["items"][1] == {
        "name": "ann", "at": "Rome"}


@pytest.mark.parametrize("step, inp, config, says", [
    ("sort", {"rows": [1], "n": 1}, {}, "Set List to: rows"),
    ("sort", {"rows": [1]}, {"field": "items"}, 'no field "items"'),
    ("sort", PEOPLE, {"by": "age"}, 'No item has a field "age"'),
    ("sort", PEOPLE, {"limit": "x"}, "whole number"),
    ("unique", PEOPLE, {"by": "age"}, 'No item has a field "age"'),
    ("split", [1], {"size": "0"}, "above 0"),
    ("group", PEOPLE, {}, "Group by is empty"),
    ("group", PEOPLE, {"by": "city", "totals": "name"}, "'Bo' is not a number"),
    ("edit_fields", PEOPLE, {"keep": "age"}, 'no field "age"; there is: city, name, price'),
    ("edit_fields", [1], {}, "Item 1 is not an object"),
    ("edit_fields", {"a": 1}, {"add": '{"b": "{{item.c}}"}'}, "cannot be filled in"),
    ("edit_fields", {"a": 1}, {"add": "{b}"}, "not valid JSON"),
    ("json", {"body": "{a}"}, {}, "not valid JSON .line 1"),
    ("json", {"body": "{}"}, {"path": "a.b"}, 'has no "a.b"'),
    ("json", {}, {}, "nothing to read"),
    ("xml", {"body": "<a><b></a>"}, {}, "not valid XML"),
    ("xml", {"body": '<!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]><a>&x;</a>'}, {}, "DOCTYPE"),
    ("xml", {"body": "<a>" * 500}, {}, "too deeply"),
    ("xml", {"a": 1, "b": 2}, {"operation": "write"}, "Fill in Outer element"),
    ("xml", {"a b": 1}, {"operation": "write"}, "cannot be the name"),
    ("html", {"body": "<p>"}, {"operation": "table"}, "no table"),
    ("html", {"body": "<p>"}, {"operation": "elements"}, "Selector is empty"),
    ("html", {"body": "<p>"}, {"selector": "p["}, "Selector is not valid"),
    ("encode", {"body": "?"}, {"operation": "base64-decode"}, "not base64"),
    ("encode", {"body": "/w=="}, {"operation": "base64-decode"}, "a file, not text"),
    ("encode", {"body": "x"}, {"operation": "hmac-sha256"}, "Secret is empty"),
    ("webhook_response", {}, {"status": "302"}, "Status must be"),
    ("webhook_response", {}, {"body": "hello"}, "not valid JSON"),
])
def test_a_mistake_is_explained(step, inp, config, says):
    with pytest.raises(StepError, match=says):
        do(step, inp, **config)


# ── texts ─────────────────────────────────────────────────────────────────────

def test_json():
    assert do("json", {"body": '{"a": [{"b": "é"}]}'}, path="a[0].b") == {"data": "é"}
    assert do("json", {}, {"h": {"body": {"a": 1}}}, content="{{h.body}}") == {"data": {"a": 1}}   # already read
    assert do("json", {"a": "é"}, operation="write") == {"json": '{"a": "é"}'}
    assert do("json", {"r": [1]}, operation="write", content="{{input.r}}", layout="readable")["json"] == "[\n  1\n]"


def test_xml():
    text = '<?xml version="1.0" encoding="ISO-8859-1"?><o id="7"><i>é &amp; b</i><i/><t c="EUR">5</t></o>'
    data = do("xml", {"body": text})["data"]
    assert data == {"o": {"@id": "7", "i": ["é & b", ""], "t": {"@c": "EUR", "#text": "5"}}}
    written = do("xml", data, operation="write")["xml"]
    assert '<t c="EUR">5</t>' in written and do("xml", {"body": written})["data"] == data
    out = do("xml", [{"a": '<"&', "ok": True}, {"a": None}], operation="write", root="list")["xml"]
    assert do("xml", {"body": out})["data"] == {"list": {"item": [{"a": '<"&', "ok": "true"}, {"a": ""}]}}


PAGE = """<title>T</title><style>p{}</style><script>evil()</script><!-- no --><h1>Hello   <b>big</b>
world</h1><p class="x y">One<br>two <a href="/a">link</a></p><a>bare</a>
<table><tr><th>Name</th><th></th><th>Name</th></tr><tr><td>Bo <i>B</i></td><td>1</td><td><table><tr><td>in</td></tr></table></td></tr></table>"""


def test_html():
    assert do("html", {"body": PAGE})["text"].splitlines()[:5] == ["T", "Hello big world", "One", "two link", "bare"]
    assert "evil" not in do("html", {"body": PAGE})["text"]
    assert do("html", {"body": PAGE}, operation="elements", selector="a") == {"items": ["link", "bare"], "count": 2, "first": "link"}
    assert do("html", {"body": PAGE}, operation="elements", selector="a", attribute="href")["items"] == ["/a"]
    assert do("html", {"body": PAGE}, operation="elements", selector="p", attribute="class")["first"] == "x y"
    assert do("html", {"body": PAGE}, operation="elements", selector="h6")["first"] is None
    assert do("html", {"body": PAGE}, operation="table") == {
        "rows": [{"Name": "Bo B", "column 2": "1", "Name 3": "in"}], "count": 1, "headers": ["Name", "column 2", "Name 3"]}
    assert do("html", {"body": "<b>" * 5000 + "deep"})["text"] == "deep"


def test_markdown_does_not_let_html_through():
    html = do("markdown", {}, content="# Hi\n\n**a** <script>x</script> [l](javascript:x)\n\n|a|\n|-|\n|1|")["html"]
    assert "<h1>Hi</h1>" in html and "<strong>a</strong>" in html and "<td>1</td>" in html
    assert "<script" not in html and "href=\"javascript" not in html


@pytest.mark.parametrize("operation, text, result", [
    ("sha256", "abc", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"),
    ("md5", "abc", "900150983cd24fb0d6963f7d28e17f72"),
    ("hmac-sha256", "abc", hmac.new(b"hunter2", b"abc", hashlib.sha256).hexdigest()),
    ("base64-encode", "é?", "w6k/"),
    ("base64-decode", "w6k_", "é?"),
    ("url-encode", "a b/é", "a%20b%2F%C3%A9"),
    ("url-decode", "a%20b%2F%C3%A9", "a b/é"),
])
def test_encode(operation, text, result):
    assert do("encode", {}, operation=operation, content=text, secret="{{creds.key}}") == {"result": result}


def test_unique_id():
    assert do("encode", {}, operation="uuid") != do("encode", {}, operation="uuid")


# ── the answer to a webhook ───────────────────────────────────────────────────

def test_answer_keeps_quotes_and_numbers():
    inp = {"name": 'Bo "B"', "n": 3}
    assert do("webhook_response", inp, body='{"hi": "{{input.name}}", "n": "{{input.n}}"}', status="201") == {
        "status": 201, "type": "json", "body": {"hi": 'Bo "B"', "n": 3}}
    assert do("webhook_response", inp)["body"] == inp
    assert do("webhook_response", inp, body="{{input}}")["body"] == inp
    assert do("webhook_response", inp, body="Hi {{input.n}}", type="text")["body"] == "Hi 3"
    json.dumps(do("webhook_response", inp))
