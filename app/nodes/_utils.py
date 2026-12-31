"""Shared utilities for node modules."""
import ast
import re
import string
import json
import urllib.request
from urllib.parse import urljoin, urlsplit
from decimal import Decimal
from json import JSONDecodeError

SAFE_BUILTINS = {'len': len, 'str': str, 'int': int, 'float': float,
                   'bool': bool, 'list': list, 'dict': dict, 'tuple': tuple,
                   'range': range, 'abs': abs, 'min': min, 'max': max, 'round': round,
                   'sum': sum, 'any': any, 'all': all, 'sorted': sorted,
                   'isinstance': isinstance, 'issubclass': issubclass}


# What an expression may call on a module
MODULE_FUNCTIONS = {
    'json': ('dumps', 'loads'),
    're': ('search', 'match', 'fullmatch', 'findall', 'sub', 'split'),
}
RE_FLAGS = ('I', 'IGNORECASE', 'M', 'MULTILINE', 'S', 'DOTALL')


def _is_plain_format(node) -> bool:
    """Whether node is a literal text whose {fields} are only names or numbers."""
    if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
        return False
    try:
        return all('{' not in spec and (not field or field.replace('_', '').isalnum())
                   for _, field, spec, _ in string.Formatter().parse(node.value) if field is not None)
    except ValueError:
        return False


def _safe_eval(expr: str, local_vars: dict) -> bool:
    """Evaluate a Python expression safely using AST validation.

    The expression is parsed into an AST tree which is walked to ensure it
    contains no forbidden nodes (Attribute, Call, Subscript on dangerous
    globals, or Name nodes referring to dangerous builtins).  If validation
    passes the expression is compiled and evaluated with SAFE_BUILTINS
    plus the supplied local_vars.

    Returns the expression result.  Raises ValueError on invalid / unsafe
    expressions; returns the local_var value for other eval errors.
    """
    try:
        tree = ast.parse(expr, mode='eval')
    except SyntaxError:
        raise ValueError(f"Invalid expression syntax: {expr!r}")

    # Nodes that are always allowed (Call is in here but validated specially in _check)
    ALLOWED_AST_NODES = {
        ast.Expression, ast.Module,
        # Literals
        ast.Constant, ast.List, ast.Dict, ast.Set, ast.Tuple,
        # Operators
        ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare,
        ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow,
        ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE,
        ast.Is, ast.IsNot, ast.In, ast.NotIn,
        ast.And, ast.Or, ast.Not,
        ast.Invert, ast.UAdd, ast.USub,
        # Sequences / slicing
        ast.Index, ast.Slice, ast.ExtSlice,
        # Variables / attributes / subscripts — checked below
        ast.Name, ast.Attribute, ast.Subscript,
        # Other
        ast.IfExp,  # ternary  x if cond else y
        ast.Starred,
        # Comprehensions and f-strings
        ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.comprehension,
        ast.JoinedStr, ast.FormattedValue,
        ast.keyword,
        # Contexts (yielded by ast.walk())
        ast.Load, ast.Store, ast.Del,
        # Calls — validated more precisely in _check below
        ast.Call,
    }

    # Modules may only be used to call these functions, e.g. json.dumps(x): passed
    # around as a value, a module would give access to other modules.
    modules = {m: f for m, f in MODULE_FUNCTIONS.items() if m == 'json' or m in local_vars}
    module_uses = set()

    def _module_attribute(node, names):
        return (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                and node.value.id in modules and node.attr in names(node.value.id))

    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _module_attribute(node.func, lambda m: modules[m]):
            if any(k.arg not in ('indent', 'ensure_ascii', 'sort_keys', 'flags', 'count', 'maxsplit') for k in node.keywords):
                raise ValueError(f"{node.func.value.id}.{node.func.attr}() has an option that is not allowed")
            module_uses |= {node.func, node.func.value}
            for arg in ast.walk(ast.Tuple([*node.args, *(k.value for k in node.keywords)])):
                if _module_attribute(arg, lambda m: RE_FLAGS if m == 're' else ()):
                    module_uses |= {arg, arg.value}

    # Builtin names that are NOT allowed (too powerful)
    FORBIDDEN_BUILTINS = {
        'eval', 'exec', 'compile', 'open', 'file', 'type', 'object',
        'memoryview', 'classmethod', 'staticmethod', 'property',
        'vars', 'globals', 'locals', 'dir', 'help', 'copyright',
        'exit', 'quit', 'breakpoint', 'reload', '__import__',
        # IMP-F16: also block dynamic attribute access / reflection
        'getattr', 'setattr', 'delattr', 'hasattr',
    }

    def _check(node, allowed: bool = False):
        """Walk AST node. Return True if safe, False to skip branch."""
        node_type = type(node)
        if node_type not in ALLOWED_AST_NODES:
            raise ValueError(f"Unsafe or unsupported expression element: {node_type.__name__}")
        if node in module_uses:
            return True
        if node_type is ast.Name:
            if node.id in modules:
                raise ValueError(f"'{node.id}' can only be used to call: "
                                 + ", ".join(f"{node.id}.{f}()" for f in modules[node.id]))
            if node.id in FORBIDDEN_BUILTINS:
                raise ValueError(f"Forbidden builtin: {node.id}")
        if node_type is ast.Attribute:
            # Python internals, wherever they appear: a comprehension can call what it finds in a list
            if node.attr.startswith(('_', 'gi_', 'cr_', 'ag_', 'tb_', 'f_', 'co_', 'func_')):
                raise ValueError(f"Forbidden attribute/method: {node.attr}")
            # format() can read attributes by itself, unseen by these checks
            if node.attr in ('format', 'format_map') and not _is_plain_format(node.value):
                raise ValueError("format() only works on a text with plain fields such as {} or {name}; "
                                 "use an f-string instead: f\"{input['name']}\"")
            # Disallow attribute access on the 'json' module or other suspicious globals
            if isinstance(node.value, ast.Name) and node.value.id in ('json', 'os', 'sys', 'subprocess', 'builtins'):
                raise ValueError(f"Attribute access on '{node.value.id}' is not allowed")
        if node_type is ast.Call:
            # Block direct calls to dangerous builtins by name (e.g. eval(source))
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_BUILTINS:
                raise ValueError(f"Forbidden builtin call: {node.func.id}")
            # Allow method calls on known-safe local variable types (dict, list, str, int, etc.)
            # e.g. input.get('x'), item.upper(), mylist.append(v) — safe as long as the
            # local variable itself is not a dangerous object.
            if isinstance(node.func, ast.Attribute):
                base = node.func.value
                # Allow if base is a known-safe type name (str, int, list, dict, etc.)
                # e.g. str(obj), int(s), len(lst) — these are type constructors
                if isinstance(base, ast.Name) and base.id in SAFE_BUILTINS:
                    pass  # allowed: str(obj), int(s), len(x), isinstance(...)
                # Allow if base is a subscript on a safe type (e.g. locals_dict['key'].method())
                # This is already covered by the attribute access check above on node.func
                else:
                    # For any other method call, check the attribute name isn't dangerous
                    attr = node.func.attr
                    if attr in (
                        '__class__', '__bases__', '__base__', '__mro__', '__subclasses__',
                        '__init__', '__globals__', '__code__', '__closure__', '__func__',
                        '__getattribute__', '__getattr__', '__setattr__', '__delattr__',
                    ):
                        raise ValueError(f"Forbidden attribute/method: {attr}")
            # Block dynamic function calls (e.g. (lambda: os.system)())
            if isinstance(node.func, (ast.BinOp, ast.Subscript, ast.BoolOp)):
                raise ValueError("Dynamic function calls are not allowed")
        if node_type is ast.Subscript:
            # Disallow subscript on dangerous builtins like builtins.open
            if isinstance(node.value, ast.Name) and node.value.id in ('builtins',):
                raise ValueError(f"Subscript on '{node.value.id}' is not allowed")
        return True

    for child in ast.walk(tree):
        _check(child)

    try:
        code = compile(tree, '<expr>', 'eval')
        return eval(code, {"__builtins__": SAFE_BUILTINS, "json": json, **local_vars})
    except (TypeError, NameError, KeyError, IndexError, AttributeError, ValueError):
        # Re-raise our own ValueErrors from the check above
        raise
    except (ArithmeticError, OSError, RuntimeError) as e:
        raise ValueError(f"Expression evaluation error: {e}")


class StepError(RuntimeError):
    """A failure whose message is already written for the person who made the flow."""


# {{…}}, or \\{{…}} for text that must stay as it is
_TMPL = re.compile(r'(\\)?\{\{([^}]+)\}\}')
# What refers to a step or credential: a name, perhaps with a path. Other text between {{ }} is left alone.
_REFERENCE = re.compile(r'[\w-]+([.\[].*)?', re.S)


def _resolve_cred_raw(cred_name: str, creds: dict):
    """Return the raw credential string for *cred_name*.

    Handles two calling conventions:
    - ``cred_name`` is a plain name ("my-smtp")  → looked up in *creds*
    - ``cred_name`` was produced by rendering ``{{creds.my-smtp}}`` and is
      therefore already the raw JSON/secret string → returned as-is.

    This prevents a silent fallback to env-var defaults when users
    type ``{{creds.name}}`` in the "Credential (name)" node field instead
    of the bare name ``name``.
    """
    if not cred_name or not creds:
        return None
    raw = creds.get(cred_name)
    if raw is None and cred_name.lstrip().startswith('{'):
        # Already resolved by _render — use the JSON value directly
        raw = cred_name
    return raw


def _token_from(raw: str) -> str:
    """The token in a credential: one of its fields, or the credential itself if it is plain text."""
    try:
        fields = json.loads(raw)
    except JSONDecodeError:
        return raw.strip()
    if not isinstance(fields, dict):
        return raw.strip()
    token = next((fields[k] for k in ("access_token", "token", "api_key", "key", "secret") if fields.get(k)), "")
    return str(token).strip()


def _chosen_token(config: dict, field: str, context: dict, creds: dict, service: str) -> str:
    """The token typed in the step, or else the one in the credential the step names."""
    token = _render(config.get(field) or "", context, creds).strip()
    name  = _render(config.get("credential") or "", context, creds).strip()
    if token:
        return token
    if not name:
        raise StepError(f"{service} needs a credential or a token")
    raw = _resolve_cred_raw(name, creds)
    if raw is None:
        raise StepError(f'There is no credential "{name}" in this workspace')
    token = _token_from(raw)
    if not token:
        raise StepError(f'The credential "{name}" holds no token')
    return token


class _SameSiteRedirects(urllib.request.HTTPRedirectHandler):
    """urllib sends the token along with a redirect, so only follow one to the same site."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl)[:2] != urlsplit(req.full_url)[:2]:
            raise StepError(f"{urlsplit(req.full_url).hostname} sent the request on to another site")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_open_url = urllib.request.build_opener(_SameSiteRedirects).open


def _next_address(response, url: str) -> str | None:
    """Where a redirect leads, or None. An answer such as 201 Created also has a Location, but is no redirect.

    The token goes along, so it must be the same site.
    """
    location = response.headers.get("location")
    if not location or not 300 <= response.status_code < 400:
        return None
    target = urljoin(url, location)
    if urlsplit(target)[:2] != urlsplit(url)[:2]:
        raise StepError(f"{urlsplit(url).hostname} sent the request on to another site")
    return target


_MISSING = object()


def _lookup(value, path: str):
    """Follow a path such as "body.items[0].title". Returns _MISSING when it leads nowhere."""
    if isinstance(value, dict) and path in value:   # a key that itself contains a dot
        return value[path]
    for part in path.replace("[", ".").replace("]", "").strip(".").split("."):
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        else:
            return _MISSING
    return value


def _fields_of(value) -> str:
    names = [str(k) for k in value if not str(k).startswith('__')] if isinstance(value, dict) else []
    return f"; it has: {', '.join(names[:12])}{', …' if len(names) > 12 else ''}" if names else ""


def _find(key: str, ctx: dict, creds: dict):
    """The value a placeholder refers to. Raises LookupError with the reason if there is none."""
    name, _, path = key.partition('.')
    if name == 'creds' and path and 'creds' not in ctx:
        cred_name, _, field = path.strip().partition('.')
        raw = creds.get(cred_name)
        if raw is None:
            raise LookupError(f'there is no credential "{cred_name}" in this workspace')
        if not field:
            return raw
        try:
            value = json.loads(raw).get(field)
        except (JSONDecodeError, AttributeError):
            value = None
        if value is None:
            raise LookupError(f'the credential "{cred_name}" has no field "{field}"')
        return value

    name, bracket, rest = key.partition('[') if '[' in name else (name, '', path)
    path = bracket + rest
    if name in ctx:
        value = ctx[name]
    elif name in ('input', 'upstream') and '__input__' in ctx:
        value = ctx['__input__']
    elif name == 'item':
        raise LookupError('"item" only exists in the steps of a loop')
    else:
        raise LookupError(f'no step with the ID "{name}" has run before this one')
    if not path:
        return value
    found = _lookup(value, path)
    if found is _MISSING:
        if isinstance(value, dict) and value.get('__error'):
            raise LookupError(f'"{name}" failed, so it has no "{path}"')
        raise LookupError(f'"{name}" has no "{path}"{_fields_of(value)}')
    return found


def _render(text: str, ctx: dict, creds: dict = None, predecessor_ids=None, strict: bool = True) -> str:
    """
    Fill in the placeholders in text:
    - {{node_id}}, {{node_id.field}} — output of a previous step, also deeper:
      {{node_id.body.user.name}}, {{node_id.items[0].title}} or {{node_id.items.0.title}}
    - {{input.field}} — what this step receives; {{upstream.field}} is the same
    - {{creds.name}} or {{creds.name.field}} — a credential
    - {{node_id.field | text}} — text is used when there is no such value; it may be empty
    - \\{{text}} — stays as {{text}}

    Raises StepError when a placeholder cannot be filled in. With strict=False
    it is left as it is.

    predecessor_ids: when given, only these steps may be referred to.
    """
    if not isinstance(text, str):
        return text

    def replace(m):
        key, has_default, default = m.group(2).partition('|')
        key = key.strip()
        if m.group(1):
            return m.group(0)[1:]
        if not _REFERENCE.fullmatch(key):
            return m.group(0)
        try:
            name = re.split(r'[.\[]', key, maxsplit=1)[0]
            if predecessor_ids is not None and name != 'creds' and name not in predecessor_ids:
                raise LookupError(f'"{name}" is not connected to this step')
            value = _find(key, ctx, creds or {})
            if value is None and has_default:
                return default.strip()
            return str(value)
        except LookupError as exc:
            if has_default:
                return default.strip()
            if not strict:
                return m.group(0)
            raise StepError(f"{{{{{key}}}}} cannot be filled in: {exc.args[0]}") from None

    return _TMPL.sub(replace, text)


def _json_setting(text, name: str, empty):
    """Read a setting that must hold JSON of the same type as empty, which is returned for a blank one."""
    if not isinstance(text, str):
        return empty if text is None else text
    if not text.strip():
        return empty
    try:
        value = json.loads(text)
    except JSONDecodeError as exc:
        try:
            value = ast.literal_eval(text.strip())   # a filled-in list is written the way Python does
        except (ValueError, SyntaxError, RecursionError, MemoryError):
            value = None
        if isinstance(value, type(empty)):
            return value
        hint = " A filled-in value with quotes or line breaks can cause this." if "Expecting" in exc.msg or "control" in exc.msg else ""
        raise StepError(f"{name} is not valid JSON (line {exc.lineno}, column {exc.colno}: {exc.msg}).{hint}") from None
    if not isinstance(value, type(empty)):
        kind = "a list: [...]" if isinstance(empty, list) else "an object: {...}"
        raise StepError(f"{name} must be {kind}")
    return value


def _input_field(inp, field: str):
    """The part of the input that a step's field setting names; all of it when the setting is blank."""
    if not field or not isinstance(inp, dict):
        return inp
    value = _lookup(inp, field)
    if value is _MISSING:
        raise StepError(f'The input has no field "{field}"{_fields_of(inp)}')
    return value


def _value(text, ctx: dict, creds: dict = None):
    """Like _render(), but text that is one placeholder and nothing else gives the value itself, such as a list."""
    whole = _TMPL.fullmatch(text.strip()) if isinstance(text, str) else None
    if whole and not whole.group(1) and _REFERENCE.fullmatch(whole.group(2).strip()):
        try:
            return _find(whole.group(2).strip(), ctx, creds or {})
        except LookupError:
            pass   # it has a default, or _render says what is wrong
    return _render(text, ctx, creds)


def _filled_json(text, name: str, empty, ctx: dict, creds: dict = None):
    """Read a JSON setting and fill in the placeholders in it.

    They are filled in after reading, so a value with quotes cannot break the
    JSON, and "{{step.count}}" stays a number.
    """
    def fill(part):
        if isinstance(part, dict):
            return {_render(k, ctx, creds): fill(v) for k, v in part.items()}
        if isinstance(part, list):
            return [fill(v) for v in part]
        return _value(part, ctx, creds)

    try:
        read = json.loads(text)
    except (TypeError, ValueError):
        return _json_setting(_value(text, ctx, creds), name, empty)
    return fill(_json_setting(read, name, empty) if isinstance(read, type(empty)) else _json_setting(text, name, empty))


def _list_from(setting, inp, ctx: dict, creds: dict = None) -> list:
    """The list a step works on: a field of its input, a placeholder, or the input itself when the setting is blank."""
    setting = (setting or "").strip()
    value = _value(setting, ctx, creds) if "{{" in setting else _input_field(inp, setting)
    if isinstance(value, str) and value.lstrip().startswith("["):
        value = _json_setting(value, "The list", [])
    if isinstance(value, list):
        return value
    lists = [k for k, v in value.items() if isinstance(v, list)] if isinstance(value, dict) else []
    hint = f". Set List to: {' or '.join(lists)}" if lists else ""
    raise StepError(f'{f"{chr(34)}{setting}{chr(34)}" if setting else "The input"} is not a list{hint}')


def _text_from(setting, inp, ctx: dict, creds: dict = None):
    """What a step reads: its setting, or else the input, or the body or content in that."""
    if (setting or "").strip():
        return _value(setting, ctx, creds)
    if isinstance(inp, dict):
        inp = next((inp[k] for k in ("body", "content") if inp.get(k)), None)
    if not inp:
        raise StepError("There is nothing to read: fill in Content")
    return inp


def _names(text) -> list[str]:
    """Field names separated by commas."""
    return [n.strip() for n in (text or "").split(",") if n.strip()]


def _number(value) -> Decimal | None:
    """A number, also when it is written as text, as in a CSV file. None for anything else."""
    if isinstance(value, bool):
        return Decimal(int(value))
    if re.fullmatch(r"-?\d{1,50}(\.\d{1,50})?([eE][+-]?\d{1,3})?", str(value).strip(), re.A):
        return Decimal(str(value).strip())
    return None


def whole_number(text, name: str, default: int) -> int:
    text = str(text or "").strip()
    if not text:
        return default
    if not (text.isascii() and text.isdigit() and int(text)):
        raise StepError(f"{name} must be a whole number above 0")
    return int(text)


def hide_address(text) -> str:
    """Shorten web addresses to the site's name.

    For services whose address holds the secret itself (webhooks, bot tokens):
    error messages are stored with the run and sent in alerts.
    """
    return re.sub(r"(https?://[^/\s'\"]+)/[^\s'\"]*", r"\1/…", str(text))
