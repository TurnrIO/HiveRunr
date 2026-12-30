"""Unit tests for the _render template engine (app/nodes/_utils.py)."""
import json
import pytest

from app.nodes._utils import StepError, _json_setting, _render


class TestRender:
    def test_plain_string_unchanged(self):
        assert _render("hello world", {}) == "hello world"

    def test_empty_string(self):
        assert _render("", {}) == ""

    def test_non_string_passthrough(self):
        assert _render(42, {}) == 42
        assert _render(None, {}) is None
        assert _render(["a"], {}) == ["a"]

    def test_node_ref_simple(self):
        ctx = {"node1": {"field": "banana"}}
        assert _render("{{node1.field}}", ctx) == "banana"

    def test_node_ref_whole_node(self):
        ctx = {"node1": "scalar-value"}
        assert _render("{{node1}}", ctx) == "scalar-value"

    def test_multiple_refs_in_string(self):
        ctx = {"n1": {"v": "hello"}, "n2": {"v": "world"}}
        assert _render("{{n1.v}} {{n2.v}}", ctx) == "hello world"

    def test_numeric_value_converted_to_string(self):
        ctx = {"n1": {"count": 99}}
        assert _render("Count: {{n1.count}}", ctx) == "Count: 99"


class TestRenderCreds:
    def test_cred_simple(self):
        creds = {"my-token": "secret123"}
        assert _render("{{creds.my-token}}", {}, creds) == "secret123"

    def test_cred_json_field(self):
        creds = {"smtp": json.dumps({"host": "smtp.example.com", "port": 587})}
        assert _render("{{creds.smtp.host}}", {}, creds) == "smtp.example.com"


@pytest.mark.parametrize("path, expected", [
    ("n.body.user.name", "Ann"),
    ("n.items[1].title", "b"),
    ("n.items.0.title", "a"),
    ("n.a.b", "dotted key"),
])
def test_deeper_paths(path, expected):
    ctx = {"n": {"body": {"user": {"name": "Ann"}}, "items": [{"title": "a"}, {"title": "b"}], "a.b": "dotted key"}}
    assert _render("{{" + path + "}}", ctx) == expected


CTX = {"n": {"a": 1, "none": None, "__node": "x"}, "text": "flat", "broken": {"__error": "no"}, "__input__": {"id": 7}}
CREDS = {"smtp": '{"host": "h", "password": "sekret"}', "plain": "sekret"}


@pytest.mark.parametrize("key, reason", [
    ("ghost.field", 'no step with the ID "ghost" has run'),
    ("n.b", '"n" has no "b"; it has: a, none$'),
    ("n.list[5].title", '"n" has no "list'),
    ("text.b", '"text" has no "b"$'),
    ("broken.body", '"broken" failed, so it has no "body"'),
    ("input.name", '"input" has no "name"; it has: id'),
    ("item.name", "only exists in the steps of a loop"),
    ("creds.other", 'there is no credential "other"'),
    ("creds.smtp.user", 'the credential "smtp" has no field "user"'),
    ("creds.plain.user", 'the credential "plain" has no field "user"'),
])
def test_placeholder_that_cannot_be_filled_in(key, reason):
    text = "Hi {{" + key + "}}!"
    with pytest.raises(StepError, match=reason) as e:
        _render(text, CTX, CREDS)
    assert "{{" + key + "}}" in str(e.value) and "sekret" not in str(e.value)
    assert _render(text, CTX, CREDS, strict=False) == text
    assert _render("Hi {{" + key + " | you}}!", CTX, CREDS) == "Hi you!"
    assert _render("Hi {{" + key + "|}}!", CTX, CREDS) == "Hi !"


@pytest.mark.parametrize("text, expected", [
    ("{{input.id}} {{upstream.id}}", "7 7"),
    ("{{n.a | 5}}", "1"),
    ("{{n.none | -}}", "-"),
    (r"Dear \{{name}}", "Dear {{name}}"),
    ("{{'a': 1}} {{ 1 + 2 }}", "{{'a': 1}} {{ 1 + 2 }}"),
])
def test_other_placeholders(text, expected):
    assert _render(text, CTX, CREDS) == expected


def test_json_setting():
    assert _json_setting(" ", "Headers", {}) == {}
    assert _json_setting('{"a": 1}', "Headers", {}) == {"a": 1}
    for text, reason in (('{"token": "sekret" x}', "Headers is not valid JSON"), ("[1]", "must be an object")):
        with pytest.raises(StepError, match=reason) as e:
            _json_setting(text, "Headers", {})
        assert "sekret" not in str(e.value)
