"""The AI steps, against stand-ins for the services."""
import json
import types

import anthropic
import httpx
import pytest

from app.core import credential_test
from app.nodes import _ai, action_llm_call, get_handler
from app.nodes._utils import StepError

CREDS = {"c": '{"key": "hunter2"}', "groq": '{"secret": "hunter2", "base_url": "https://api.groq.example/v1"}'}
LOGGER = types.SimpleNamespace(info=lambda *a: None)
SERVICES = ["claude", "gemini", "openai", "ollama"]


def events(text, stop, model):
    """An answer of Claude as it is streamed."""
    start = {"id": "m", "type": "message", "role": "assistant", "model": model, "content": [], "stop_reason": None,
             "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 1}}
    parts = [("message_start", {"message": start}),
             ("content_block_start", {"index": 0, "content_block": {"type": "text", "text": ""}}),
             ("content_block_delta", {"index": 0, "delta": {"type": "text_delta", "text": text}}),
             ("content_block_stop", {"index": 0}),
             ("message_delta", {"delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 5}}),
             ("message_stop", {})]
    return "".join(f"event: {name}\ndata: {json.dumps({'type': name, **data})}\n\n" for name, data in parts)


@pytest.fixture
def web(monkeypatch):
    """Every service at once. What it says is in .says; .status or .stop make it fail; .calls holds the requests."""
    import httpx2
    w = types.SimpleNamespace(calls=[], says="Hello", status=200, stop=None, error="It is broken")
    monkeypatch.setenv("OLLAMA_URL", "http://ollama.example:11434/")
    monkeypatch.setattr(action_llm_call, "_check_ssrf", lambda url: None)

    def add(url, headers, body):
        w.calls.append(types.SimpleNamespace(url=url, headers={k.lower(): v for k, v in headers.items()}, json=body))
        return w.says if isinstance(w.says, str) else json.dumps(w.says)

    def claude(request):
        body = json.loads(request.content) if request.content else None
        text = add(str(request.url), dict(request.headers), body)
        if w.status != 200:
            return httpx2.Response(w.status, json={"type": "error", "error": {"type": "x", "message": w.error}})
        if body is None:
            return httpx2.Response(200, json={"data": [], "has_more": False, "first_id": None, "last_id": None})
        return httpx2.Response(200, headers={"content-type": "text/event-stream"},
                               text=events(text, w.stop or "end_turn", body["model"]))

    real = anthropic.Anthropic
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: real(
        **{**kw, "max_retries": 0}, http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(claude))))

    def post(url, json=None, headers=None, timeout=None):
        text = add(url, headers, json)
        if "googleapis" in url:
            bad = [{"error": {"code": w.status, "message": w.error}}]
            good = {"status": w.stop or "completed", "model": json["model"], "usage": {"total_tokens": 15},
                    "steps": [{"type": "thought"}, {"type": "model_output", "content": [{"type": "text", "text": text}]}]}
        elif "ollama" in url:
            bad = {"error": w.error}
            good = {"model": json["model"], "message": {"content": text}, "done_reason": w.stop or "stop",
                    "prompt_eval_count": 10, "eval_count": 5}
        else:
            bad = {"error": {"message": w.error}}
            good = {"model": json["model"], "usage": {"total_tokens": 15},
                    "choices": [{"finish_reason": w.stop or "stop", "message": {"content": text}}]}
        return httpx.Response(w.status, json=good if w.status == 200 else bad)

    monkeypatch.setattr(httpx, "post", post)
    return w


def do(step, inp=None, **config):
    if config.get("service") == "ollama":
        config = {"model": "llama3.2", **config}
    elif step != "ollama":
        config = {"credential": "c", **config}
    return get_handler(f"action.{step}")(config, inp, {"__input__": inp}, LOGGER, creds=CREDS)


# ── one prompt ────────────────────────────────────────────────────────────────

def test_claude(web):
    out = do("claude", {"n": 3}, prompt="Say {{input.n}}", system="Be brief", effort="high", max_tokens="99")
    assert out == {"response": "Hello", "model": "claude-opus-5-6", "tokens": 15}
    (call,) = web.calls
    assert "hunter2" in call.headers["authorization"] and "server-side-fallback-2026-07-01" in call.headers["anthropic-beta"]
    call.json.pop("stream")
    assert call.json == {"model": "claude-opus-5-6", "max_tokens": 99, "system": "Be brief", "fallbacks": "default",
                         "messages": [{"role": "user", "content": "Say 3"}], "output_config": {"effort": "high"}}


@pytest.mark.parametrize("model, sent", [
    ("claude-haiku-5-5", {"output_config"}), ("claude-haiku-4-5", set()), ("claude-opus-4-8", set()),
    ("claude-sonnet-5", {"output_config"}), ("claude-sonnet-5-6", {"output_config", "fallbacks"})])
def test_claude_only_gets_what_the_model_knows(web, model, sent):
    do("claude", prompt="Hi", model=model, effort="low")
    assert set(web.calls[0].json) & {"output_config", "fallbacks", "thinking", "temperature"} == sent


def test_gemini(web):
    assert do("gemini", prompt="Hi", system="Be brief")["response"] == "Hello"
    (call,) = web.calls
    assert call.headers["x-goog-api-key"] == "hunter2" and "hunter2" not in call.url
    assert call.json == {"model": "gemini-flash-latest", "input": "Hi", "store": False, "system_instruction": "Be brief",
                         "generation_config": {"max_output_tokens": _ai.LONGEST_ANSWER}}


def test_ollama(web, monkeypatch):
    out = do("ollama", model="llama3.2", prompt="Hi", num_ctx="9000")
    assert out == {"response": "Hello", "model": "llama3.2", "tokens": 15}
    (call,) = web.calls
    assert call.url == "http://ollama.example:11434/api/chat"
    assert call.json["truncate"] is False and call.json["shift"] is False and call.json["options"]["num_ctx"] == 9000
    with pytest.raises(StepError, match="Model is empty"):
        do("ollama", prompt="Hi")
    monkeypatch.delenv("OLLAMA_URL")
    with pytest.raises(StepError, match="OLLAMA_URL"):
        do("ollama", model="llama3.2", prompt="Hi")


@pytest.mark.parametrize("step, stop, says", [
    ("claude", "refusal", "declined"), ("claude", "max_tokens", "cut off at 16000"),
    ("claude", "schema_enforcement_failed", "no usable answer"),
    ("gemini", "incomplete", "cut off"), ("gemini", "failed", "no usable answer: failed"),
    ("ollama", "length", "cut off"),
])
def test_half_an_answer_is_a_failure(web, step, stop, says):
    web.stop = stop
    with pytest.raises(StepError, match=says):
        do(step, prompt="Hi", model="m")


@pytest.mark.parametrize("service", SERVICES)
def test_service_says_what_is_wrong(web, service):
    web.status = 400
    with pytest.raises(StepError, match="refused it: It is broken") as failed:
        do("extract", "x", service=service, fields="a")
    assert "hunter2" not in str(failed.value)


def test_mistakes(web):
    for config, says in (({"prompt": " "}, "nothing to ask"), ({"prompt": "x", "credential": "gone"}, "no credential"),
                         ({"prompt": "x", "credential": ""}, "needs a credential"),
                         ({"prompt": "x", "max_tokens": "many"}, "whole number")):
        with pytest.raises(StepError, match=says):
            do("claude", **config)
    web.says = " "
    with pytest.raises(StepError, match="empty answer"):
        do("claude", prompt="x")
    assert len(web.calls) == 1


# ── classify and extract ──────────────────────────────────────────────────────

def schema_of(service, body):
    return {"claude": lambda: body["output_config"]["format"]["schema"], "gemini": lambda: body["response_format"]["schema"],
            "openai": lambda: body["response_format"]["json_schema"]["schema"], "ollama": lambda: body["format"]}[service]()


@pytest.mark.parametrize("service", SERVICES)
def test_classify(web, service):
    web.says = {"category": "complaint"}
    out = do("classify", {"body": "It broke"}, service=service, categories="complaint: unhappy {or} angry\nother\n")
    assert (out["category"], out["categories"], out["tokens"]) == ("complaint", ["complaint"], 15)
    (call,) = web.calls
    assert schema_of(service, call.json)["properties"]["category"]["enum"] == ["complaint", "other"]
    assert "- complaint: unhappy {or} angry" in json.dumps(call.json) and "<text>" in json.dumps(call.json)


def test_classify_several(web):
    web.says = {"categories": ["b", "a", "b"]}
    out = do("classify", "x", categories="a\nb\nc", choose="several")
    assert out["category"] == "b" and out["categories"] == ["b", "a"]
    web.says = {"categories": []}
    assert do("classify", "x", categories="a\nb", choose="several")["category"] is None


FIELDS = "name: the company\namount (number): the total\ndue (date)\npaid (yes/no)\nitems (list): what was bought"
FOUND = {"name": "Acme", "amount": 9.5, "due": "2027-01-31", "paid": False, "items": ["a", "b"], "not_in_the_text": []}


@pytest.mark.parametrize("service", SERVICES)
def test_extract(web, service):
    web.says = FOUND
    out = do("extract", {"body": "An invoice"}, service=service, fields=FIELDS)
    assert out["data"] == {k: v for k, v in FOUND.items() if k != "not_in_the_text"} and out["missing"] == []
    schema = schema_of(service, web.calls[0].json)
    assert schema["required"] == list(FOUND) and schema["additionalProperties"] is False


def test_extract_missing(web):
    web.says = {**FOUND, "amount": 0, "due": "", "not_in_the_text": ["due", "amount"]}
    out = do("extract", {"body": "x"}, fields=FIELDS)
    assert out["data"]["amount"] is None and out["data"]["due"] is None and out["missing"] == ["amount", "due"]
    with pytest.raises(StepError, match="Not in the text: amount, due"):
        do("extract", {"body": "x"}, fields=FIELDS, when_missing="fail")


@pytest.mark.parametrize("step, config, answer, says", [
    ("classify", {"categories": "a"}, {}, "at least two"),
    ("classify", {"categories": "a\nb"}, {"category": "z"}, "not in the list"),
    ("classify", {"categories": "a\nb"}, {}, "not in the list"),
    ("classify", {"categories": "a\nb"}, "Sure! a", "form that was asked"),
    ("classify", {"categories": "a\nb"}, "[1]", "form that was asked"),
    ("classify", {"categories": "a\nb", "service": "x"}, {}, "Unknown service"),
    ("extract", {"fields": ""}, {}, "Fields is empty"),
    ("extract", {"fields": "the total: x"}, {}, "is not clear"),
    ("extract", {"fields": "a (money)"}, {}, "not a kind of field"),
    ("extract", {"fields": "a (date)"}, {"a": "soon", "not_in_the_text": []}, 'no usable date for "a"'),
    ("extract", {"fields": "a (number)"}, {"a": True, "not_in_the_text": []}, 'no usable number for "a"'),
    ("extract", {"fields": "a"}, {}, 'no usable text for "a"'),
])
def test_a_mistake_is_explained(web, step, config, answer, says):
    web.says = answer
    with pytest.raises(StepError, match=says):
        do(step, "x", **config)


def test_other_services_that_work_like_openai(web):
    web.says = {"category": "a"}
    do("classify", "x", service="openai", credential="groq", model="llama", categories="a\nb")
    assert web.calls[0].url == "https://api.groq.example/v1/chat/completions"


# ── the Test button ───────────────────────────────────────────────────────────

def test_claude_credential(web):
    assert credential_test.check_credential("anthropic", CREDS["c"])["ok"] is True
    assert "/v1/models" in web.calls[0].url
    web.status = 401
    result = credential_test.check_credential("anthropic", CREDS["c"])
    assert result["ok"] is False and "refused the API key" in result["message"]
