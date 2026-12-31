"""Markdown action node: turn Markdown into HTML, for example for an email."""
from markdown_it import MarkdownIt

from app.nodes._utils import _text_from

NODE_TYPE = "action.markdown"
LABEL = "Markdown"

# Shows HTML in the text as text, so that text from someone else cannot put a script in the result
_markdown = MarkdownIt("js-default", {"typographer": False, "linkify": False})


def run(config, inp, context, logger, creds=None, **kwargs):
    html = _markdown.render(str(_text_from(config.get("content"), inp, context, creds)))
    logger.info("Markdown: %d characters of HTML", len(html))
    return {"html": html}
