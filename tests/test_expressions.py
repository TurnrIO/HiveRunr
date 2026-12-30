"""What the expressions in Transform, Condition, Filter and Switch steps may do."""
import re

import pytest

from app.nodes._utils import _safe_eval

DATA = {"input": {"items": [{"n": 1, "t": "a"}, {"n": 2, "t": "b"}], "name": "Ann"}, "context": {}}


@pytest.mark.parametrize("expression, expected", [
    ("[i['n'] * 2 for i in input['items'] if i['n'] > 1]", [4]),
    ("', '.join(i['t'] for i in input['items'])", "a, b"),
    ("{i['t']: i['n'] for i in input['items']}", {"a": 1, "b": 2}),
    ("f\"{input['name']} has {len(input['items'])}\"", "Ann has 2"),
    ("'{} and {who:>3}'.format(1, who='x')", "1 and   x"),
    ("json.dumps(input['items'][0], indent=None)", '{"n": 1, "t": "a"}'),
    ("json.loads('[1, 2]')[1]", 2),
    ("sorted([3, 1], reverse=True)", [3, 1]),
])
def test_allowed(expression, expected):
    assert _safe_eval(expression, DATA) == expected


def test_regular_expressions_in_filters():
    email = {"subject": "Invoice 12"}
    assert _safe_eval(r"re.search(r'invoice \d+', email['subject'], re.IGNORECASE)", {"email": email, "re": re})
    assert not _safe_eval("re.match('x', email['subject'], flags=re.I)", {"email": email, "re": re})
    assert _safe_eval("[re for re in [1]]", DATA) == [1]   # just a name where the module is not offered


@pytest.mark.parametrize("expression", [
    "json",
    "json.codecs",
    "[json][0]",
    "[json.dumps][0]",
    "json.dumps(input, cls=input)",
    "[json for json in [1]]",
    "re",
    "re.enum",
    "re.compile('x')",
    "[re.I]",
    "input.__class__",
    "[f for f in [input.__len__]]",
    "(x for x in [1]).gi_frame",
    "'{0.real}'.format(1)",
    "'{0[name]}'.format(input)",
    "'{:{a.real}}'.format(1, a=2)",
    "input['name'].format(1)",
    "str.format('{}', 1)",
    "['{0.real}'.format][0](1)",
    "'{x.real}'.format_map({'x': 1})",
    "(lambda: 1)()",
    "open('x')",
    "[f('x') for f in [eval]]",
])
def test_refused(expression):
    with pytest.raises(ValueError):
        _safe_eval(expression, {**DATA, "re": re})
