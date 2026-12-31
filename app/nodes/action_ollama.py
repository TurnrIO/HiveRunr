"""Ollama action node: send a prompt to a model on your own computer."""
from app.nodes import _ai
from app.nodes._utils import _render

NODE_TYPE = "action.ollama"
LABEL = "Ollama"


def run(config, inp, context, logger, creds=None, **kwargs):
    def setting(name):
        return _render(str(config.get(name) or ""), context, creds)

    answer = _ai.ask("ollama", setting("prompt"), system=setting("system"), model=setting("model"),
                     longest=_ai.whole_number(setting("max_tokens"), "Longest answer", _ai.LONGEST_ANSWER),
                     memory=_ai.whole_number(setting("num_ctx"), "Memory for text", 0))
    logger.info("Ollama: %s, %s tokens", answer["model"], answer["tokens"])
    return {"response": answer["response"], "model": answer["model"], "tokens": answer["tokens"]}
