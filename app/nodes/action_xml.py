"""XML action node: read XML into fields and lists, or write it.

An attribute becomes a field with @ before its name, text beside attributes or
elements becomes #text, and an element that occurs more than once becomes a list.
"""
import re
from xml.parsers import expat
from xml.sax.saxutils import escape, quoteattr

from app.nodes._utils import StepError, _filled_json, _render, _text_from

NODE_TYPE = "action.xml"
LABEL = "XML"
DEEPEST = 200


def _read(text: str) -> dict:
    top = {}
    stack = [(top, [])]   # the fields and the text of every element that is open

    def add(fields, name, value):
        if name not in fields:
            fields[name] = value
        elif isinstance(fields[name], list):
            fields[name].append(value)
        else:
            fields[name] = [fields[name], value]

    def start(name, attributes):
        if len(stack) > DEEPEST:
            raise StepError("The XML is nested too deeply")
        stack.append(({f"@{k}": v for k, v in attributes.items()}, []))

    def end(name):
        fields, parts = stack.pop()
        words = "".join(parts).strip()
        if fields and words:
            fields["#text"] = words
        add(stack[-1][0], name, fields or words)

    def doctype(*_):   # can hold entities that grow without end, or that point to files
        raise StepError("XML with a DOCTYPE is not read, because it is not safe")

    parser = expat.ParserCreate()
    parser.buffer_text = True
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = lambda data: stack[-1][1].append(data)
    parser.StartDoctypeDeclHandler = doctype
    try:
        parser.Parse(text.strip(), True)
    except expat.ExpatError as exc:
        raise StepError(f"This is not valid XML: {exc}") from None
    return top


def _write(name: str, value, level: int = 0) -> str:
    if level > DEEPEST:
        raise StepError("The data is nested too deeply")
    if not re.fullmatch(r"[^\W\d][\w.:-]*", name):
        raise StepError(f'"{name}" cannot be the name of an XML element')
    if isinstance(value, list):
        return "\n".join(_write(name, item, level) for item in value)
    space = "  " * level
    fields = value if isinstance(value, dict) else {"#text": value}
    attributes = ""
    for key, v in fields.items():
        if key.startswith("@"):
            if not re.fullmatch(r"[^\W\d][\w.:-]*", key[1:]):
                raise StepError(f'"{key[1:]}" cannot be the name of an XML attribute')
            attributes += f" {key[1:]}={quoteattr(_plain(v))}"
    words = escape(_plain(fields.get("#text")))
    inside = [_write(str(k), v, level + 1) for k, v in fields.items() if not k.startswith("@") and k != "#text"]
    inside = [i for i in inside if i]   # an empty list
    if inside:
        return f"{space}<{name}{attributes}>{words}\n" + "\n".join(inside) + f"\n{space}</{name}>"
    return f"{space}<{name}{attributes}>{words}</{name}>" if words else f"{space}<{name}{attributes}/>"


def _plain(value) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    # Characters that XML cannot hold
    return "" if value is None else re.sub(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", str(value))


def run(config, inp, context, logger, creds=None, **kwargs):
    operation = config.get("operation") or "read"
    if operation == "read":
        data = _read(str(_text_from(config.get("content"), inp, context, creds)))
        logger.info("XML: read")
        return {"data": data}
    if operation != "write":
        raise StepError(f"Unknown operation: {operation}")
    data = _filled_json(config.get("content"), "Content", {}, context, creds) or inp
    root = _render(config.get("root") or "", context, creds).strip()
    if not root:
        if not (isinstance(data, dict) and len(data) == 1 and not isinstance(next(iter(data.values())), list)):
            raise StepError("Fill in Outer element: XML has one element around everything")
        root, data = next(iter(data.items()))
    elif isinstance(data, list):
        data = {"item": data}
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n' + _write(str(root), data)
    logger.info("XML: wrote %d characters", len(xml))
    return {"xml": xml}
