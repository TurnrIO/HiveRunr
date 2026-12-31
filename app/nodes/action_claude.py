"""Claude action node: send a prompt to a model of Anthropic."""
from app.nodes import _ai
from app.nodes._utils import _render

NODE_TYPE = "action.claude"
LABEL = "Claude"


def run(config, inp, context, logger, creds=None, **kwargs):
    def setting(name):
        return _render(str(config.get(name) or ""), context, creds)

    effort = config.get("effort") or "automatic"
    answer = _ai.ask("claude", setting("prompt"), key=_ai.key_for("claude", config, context, creds),
                     system=setting("system"), model=setting("model"),
                     longest=_ai.whole_number(setting("max_tokens"), "Longest answer", _ai.LONGEST_ANSWER),
                     effort="" if effort == "automatic" else effort)
    logger.info("Claude: %s, %s tokens", answer["model"], answer["tokens"])
    return {"response": answer["response"], "model": answer["model"], "tokens": answer["tokens"]}
