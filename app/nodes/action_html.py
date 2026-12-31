"""HTML action node: take text, elements or a table out of a web page."""
import re

from bs4 import BeautifulSoup
from soupsieve import SelectorSyntaxError

from app.nodes._utils import StepError, _render, _text_from

NODE_TYPE = "action.html"
LABEL = "HTML"

BLOCKS = ["address", "article", "blockquote", "dd", "div", "dt", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6",
          "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section", "table", "title", "tr", "ul"]


def _text(element) -> str:
    """The text as a browser shows it: one line per block, single spaces."""
    lines = "".join(_pieces(element)).split("\n")
    lines = [re.sub(r"\s+", " ", line).strip() for line in lines]
    return "\n".join(line for line in lines if line)


def _pieces(element):
    ends = []   # what must still be closed, without recursion: pages can be nested deeply
    ends.append(iter(element.children))
    while ends:
        child = next(ends[-1], None)
        if child is None:
            ends.pop()
            yield "\n" if ends and ends[-1] is NEW_LINE else ""
            if ends and ends[-1] is NEW_LINE:
                ends.pop()
        elif child.name is None:
            if type(child).__name__ in ("NavigableString", "CData"):   # not a comment, script or style
                yield re.sub(r"\s+", " ", child)
        elif child.name == "br":
            yield "\n"
        else:
            if child.name in BLOCKS:
                yield "\n"
                ends.append(NEW_LINE)
            elif child.name in ("td", "th"):
                yield " "
            ends.append(iter(child.children))


NEW_LINE = object()


def _table(table) -> tuple[list, list]:
    rows = [[_text(cell) for cell in row.find_all(["td", "th"], recursive=False)] for row in table.find_all("tr")
            if row.find_parent("table") is table]
    rows = [r for r in rows if r]
    if not rows:
        return [], []
    headers = []
    for number, name in enumerate(rows[0], 1):
        name = name or f"column {number}"
        headers.append(name if name not in headers else f"{name} {number}")
    return headers, [dict(zip(headers, row)) for row in rows[1:]]


def run(config, inp, context, logger, creds=None, **kwargs):
    operation = config.get("operation") or "text"
    soup = BeautifulSoup(str(_text_from(config.get("content"), inp, context, creds)), "html.parser")
    selector = _render(config.get("selector") or "", context, creds).strip()
    try:
        found = soup.select(selector) if selector else None
    except (SelectorSyntaxError, NotImplementedError) as exc:
        raise StepError(f"Selector is not valid: {str(exc).splitlines()[0]}") from None

    if operation == "text":
        text = "\n".join(_text(e) for e in found) if selector else _text(soup)
        logger.info("HTML: %d characters of text", len(text))
        return {"text": text}
    if operation == "elements":
        if not selector:
            raise StepError("Selector is empty: which elements do you need?")
        attribute = _render(config.get("attribute") or "", context, creds).strip().lower()
        if attribute:
            found = [e.get(attribute) for e in found if e.has_attr(attribute)]
            items = [" ".join(v) if isinstance(v, list) else v for v in found]   # class is a list
        else:
            items = [_text(e) for e in found]
        logger.info("HTML: %d element(s)", len(items))
        return {"items": items, "count": len(items), "first": items[0] if items else None}
    if operation == "table":
        table = next((e for e in found if e.name == "table"), None) if selector else soup.table
        if table is None:
            raise StepError("There is no table" + (f' at "{selector}"' if selector else " on this page"))
        headers, rows = _table(table)
        logger.info("HTML: %d row(s)", len(rows))
        return {"rows": rows, "count": len(rows), "headers": headers}
    raise StepError(f"Unknown operation: {operation}")
