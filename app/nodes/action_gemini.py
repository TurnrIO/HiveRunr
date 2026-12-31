"""Gemini action node: send a prompt to a model of Google."""
from app.nodes import _ai
from app.nodes._utils import _render

NODE_TYPE = "action.gemini"
LABEL = "Gemini"


def run(config, inp, context, logger, creds=None, **kwargs):
    def setting(name):
        return _render(str(config.get(name) or ""), context, creds)

    answer = _ai.ask("gemini", setting("prompt"), key=_ai.key_for("gemini", config, context, creds),
                     system=setting("system"), model=setting("model"),
                     longest=_ai.whole_number(setting("max_tokens"), "Longest answer", _ai.LONGEST_ANSWER))
    logger.info("Gemini: %s, %s tokens", answer["model"], answer["tokens"])
    return {"response": answer["response"], "model": answer["model"], "tokens": answer["tokens"]}
