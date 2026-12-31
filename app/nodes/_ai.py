"""Ask a language model one question. Used by the AI steps.

Claude   https://platform.claude.com/docs/en/api/messages, with Anthropic's own package
Gemini   https://aistudio.google.com/api-reference/interactions-api
Ollama   https://docs.ollama.com/api/chat, at the address in OLLAMA_URL
OpenAI   and services that work the same way
"""
import json
import os
import re

import anthropic
import httpx

from app.nodes._utils import StepError, _chosen_token, _render, _resolve_cred_raw, _text_from

SERVICES = {"claude": "Claude", "gemini": "Gemini", "openai": "OpenAI", "ollama": "Ollama"}
MODELS = {"claude": "claude-opus-5-6", "gemini": "gemini-flash-latest", "openai": "gpt-4o-mini"}
GEMINI = "https://generativelanguage.googleapis.com/v1beta"
LONGEST_ANSWER = 16000   # tokens, including what the model thinks
TIMEOUT = 600            # seconds

# These take an effort, and may decline a question that another model does answer
_WITH_EFFORT = re.compile(r"claude-((fable|mythos|opus|sonnet)-5|haiku-5-5)")
_WITH_FALLBACK = re.compile(r"claude-(fable-5-[12]|opus-5(-[56])?|sonnet-5-[56])")

CUT_OFF = "The answer was cut off at {} tokens. Allow a longer answer, or ask for less"


def key_for(service: str, config: dict, context: dict, creds: dict) -> str:
    """The API key a step uses. A model of your own needs none."""
    if service not in SERVICES:
        raise StepError(f"Unknown service: {service}")
    return "" if service == "ollama" else _chosen_token(config, "api_key", context, creds, SERVICES[service])


def base_url(config: dict, context: dict, creds: dict) -> str:
    """The address in an OpenAI / LLM API Key credential, for services that work the same way."""
    raw = _resolve_cred_raw(_render(config.get("credential") or "", context, creds).strip(), creds)
    try:
        return str(json.loads(raw or "{}").get("base_url") or "").strip()
    except (ValueError, AttributeError):   # only a key
        return ""


def text_of(setting, inp, context: dict, creds: dict) -> str:
    """The text a step reads. Fields and lists are written as JSON."""
    text = _text_from(setting, inp, context, creds)
    return text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, default=str)


def whole_number(text, name: str, default: int) -> int:
    text = str(text or "").strip()
    if not text:
        return default
    if not (text.isascii() and text.isdigit() and int(text)):
        raise StepError(f"{name} must be a whole number above 0")
    return int(text)


def ask(service: str, prompt: str, *, key: str = "", system: str = "", model: str = "", schema: dict = None,
        longest: int = LONGEST_ANSWER, effort: str = "", base: str = "", memory: int = 0) -> dict:
    """One question. Returns response, model and tokens; with a schema, response is the object that was read.

    Raises StepError when there is no usable answer.
    """
    if not prompt.strip():
        raise StepError("There is nothing to ask: the text is empty")
    model = model.strip() or MODELS.get(service, "")
    if not model:
        raise StepError("Model is empty: enter the name of a model you downloaded, such as llama3.2")
    if service == "claude":
        answer = _claude(key, model, system, prompt, schema, longest, effort)
    elif service == "gemini":
        answer = _gemini(key, model, system, prompt, schema, longest)
    elif service == "ollama":
        answer = _ollama(model, system, prompt, schema, longest, memory)
    else:
        answer = _openai(key, model, system, prompt, schema, base)
    if not answer["response"].strip():
        raise StepError(f"{SERVICES[service]} gave an empty answer")
    if schema:
        try:
            answer["response"] = json.loads(answer["response"])
        except ValueError:
            answer["response"] = None
        if not isinstance(answer["response"], dict):
            raise StepError(f"{SERVICES[service]} did not answer in the form that was asked. Try again, or use another model")
    return answer


def _claude(key, model, system, prompt, schema, longest, effort) -> dict:
    output = {}
    if effort and _WITH_EFFORT.match(model):
        output["effort"] = effort
    if schema:
        output["format"] = {"type": "json_schema", "schema": schema}
    options = {"system": system} if system.strip() else {}
    if output:
        options["output_config"] = output
    if _WITH_FALLBACK.fullmatch(model):   # let another model answer a question this one declines by mistake
        options |= {"fallbacks": "default", "betas": ["server-side-fallback-2026-07-01"]}
    try:
        with anthropic.Anthropic(api_key=key, timeout=TIMEOUT, max_retries=4) as client:
            with client.beta.messages.stream(model=model, max_tokens=longest, messages=[{"role": "user", "content": prompt}],
                                             **options) as stream:
                message = stream.get_final_message()
    except anthropic.AuthenticationError:
        raise StepError("Claude refused the API key") from None
    except anthropic.APIStatusError as exc:
        raise StepError(f"Claude refused it: {_said(exc.body) or f'HTTP {exc.status_code}'}") from None
    except (anthropic.AnthropicError, UnicodeEncodeError) as exc:   # the second: a key with a strange character in it
        raise StepError(f"Claude cannot be reached ({type(exc).__name__})") from None
    if message.stop_reason == "refusal":
        raise StepError("Claude declined to answer this")
    if message.stop_reason == "max_tokens":
        raise StepError(CUT_OFF.format(longest))
    if message.stop_reason not in ("end_turn", "stop_sequence"):
        raise StepError(f"Claude gave no usable answer ({message.stop_reason})")
    texts = [b.text for b in message.content if b.type == "text"]
    return {"response": (texts[-1] if schema and texts else "".join(texts)), "model": message.model,
            "tokens": message.usage.input_tokens + message.usage.output_tokens}


def _gemini(key, model, system, prompt, schema, longest) -> dict:
    body = {"model": model, "input": prompt, "store": False, "generation_config": {"max_output_tokens": longest}}
    if system.strip():
        body["system_instruction"] = system
    if schema:
        body["response_format"] = {"type": "text", "mime_type": "application/json", "schema": schema}
    data = _post("Gemini", f"{GEMINI}/interactions", body, {"x-goog-api-key": key, "Api-Revision": "2026-05-20"})
    status = data.get("status")
    if status == "incomplete":
        raise StepError(CUT_OFF.format(longest))
    if status != "completed":
        reason = next((e.get("message") for e in data.get("errors") or [] if e.get("message")), status)
        raise StepError(f"Gemini gave no usable answer: {reason}")
    texts = [c.get("text") or "" for step in data.get("steps") or [] if step.get("type") == "model_output"
             for c in step.get("content") or [] if c.get("type") == "text"]
    return {"response": "".join(texts), "model": data.get("model") or model,
            "tokens": (data.get("usage") or {}).get("total_tokens", 0)}


def _ollama(model, system, prompt, schema, longest, memory) -> dict:
    # Only whoever installed HiveRunr chooses the address: a step must not reach other servers on the network
    address = os.environ.get("OLLAMA_URL", "").strip().rstrip("/")
    if not address.startswith(("http://", "https://")):
        raise StepError("Ollama is not set up: OLLAMA_URL in .env must hold its address, such as http://host.docker.internal:11434")
    options = {"num_predict": longest, **({"num_ctx": memory} if memory else {})}
    body = {"model": model, "messages": _messages(system, prompt), "stream": False, "options": options,
            "truncate": False, "shift": False}   # otherwise it leaves out part of a long text without saying so
    if schema:
        body["format"] = schema
    data = _post("Ollama", f"{address}/api/chat", body)
    if data.get("done_reason") == "length":
        raise StepError(CUT_OFF.format(longest) + ", or give the model more memory for text")
    return {"response": (data.get("message") or {}).get("content") or "", "model": data.get("model") or model,
            "tokens": (data.get("prompt_eval_count") or 0) + (data.get("eval_count") or 0)}


def _openai(key, model, system, prompt, schema, base) -> dict:
    from app.nodes.action_llm_call import _check_ssrf
    base = (base or "https://api.openai.com/v1").rstrip("/")
    try:
        _check_ssrf(base)
    except ValueError as exc:
        raise StepError(str(exc)) from None
    body = {"model": model, "messages": _messages(system, prompt)}
    if schema:
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}}
    data = _post("The service", f"{base}/chat/completions", body, {"Authorization": f"Bearer {key}"})
    choice = (data.get("choices") or [{}])[0]
    message = choice.get("message") or {}
    if message.get("refusal") or choice.get("finish_reason") == "content_filter":
        raise StepError("The service declined to answer this")
    if choice.get("finish_reason") == "length":
        raise StepError("The answer was cut off, because it is too long for the model")
    return {"response": message.get("content") or "", "model": data.get("model") or model,
            "tokens": (data.get("usage") or {}).get("total_tokens", 0)}


def _messages(system: str, prompt: str) -> list:
    return [*([{"role": "system", "content": system}] if system.strip() else []), {"role": "user", "content": prompt}]


def _post(service: str, url: str, body: dict, headers: dict = None) -> dict:
    try:
        answer = httpx.post(url, json=body, headers=headers or {}, timeout=httpx.Timeout(TIMEOUT, connect=10))
    except (httpx.HTTPError, httpx.InvalidURL, UnicodeEncodeError) as exc:
        raise StepError(f"{service} cannot be reached ({type(exc).__name__})") from None
    try:
        data = answer.json()
    except ValueError:
        data = None
    if not answer.is_success:
        raise StepError(f"{service} refused it: {_said(data) or f'HTTP {answer.status_code}'}")
    if not isinstance(data, dict):
        raise StepError(f"{service} gave an answer that cannot be read")
    return data


def _said(body) -> str:
    """The message in an error. Each service has its own form."""
    body = body[0] if isinstance(body, list) and body else body
    error = body.get("error") if isinstance(body, dict) else None
    message = error.get("message") if isinstance(error, dict) else error
    return " ".join(str(message).split())[:300] if message else ""
