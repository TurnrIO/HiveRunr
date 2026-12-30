"""A Switch follows the path of the matching case only."""
import json

import pytest

from tests.test_loops import items, node, run  # noqa: F401 — run is a fixture

CASES = [{"match": "a", "label": "A"}, {"match": "b", "label": "B"}, {"match": 3}]
LINKS = "in s\ns:case:A x\ns:case:B y\ns:case:3 z\ns:else n\nx end\ny end"


def switch(value="input", cases=CASES, **data):
    return node("s", "action.switch", {"value": value, "cases": json.dumps(cases)}, **data)


def steps(value, *more, **data):
    return [items(value, "in"), switch(**data), *map(node, ["x", "y", "z", "n", "end", *more])]


def ran(result):
    return [name for name, _ in result["calls"]]


@pytest.mark.parametrize("value,expected", [
    ("'a'", ["x", "end"]), ("'b'", ["y", "end"]), ("3", ["z"]), ("'other'", ["n"]), ("None", ["n"])])
def test_only_the_matching_path_runs(run, value, expected):  # noqa: F811
    result = run(steps(value), LINKS)
    assert ran(result) == expected
    skipped = {n for n, t in result["trace"].items() if t["status"] == "skipped"}
    assert skipped == {"x", "y", "z", "n", "end"} - set(expected)


def test_first_match_wins_and_cases_can_share_a_path(run):  # noqa: F811
    cases = [{"match": "a", "label": "B"}, {"match": "a", "label": "A"}, {"match": "b", "label": "B"}]
    for value in ("'a'", "'b'"):
        nodes = [items(value, "in"), switch(cases=cases), node("x"), node("y")]
        assert ran(run(nodes, "in s\ns:case:A x\ns:case:B y")) == ["y"]


def test_no_match_without_a_path_runs_nothing(run):  # noqa: F811
    assert ran(run([items("'c'", "in"), switch(), node("x"), node("y")], "in s\ns:case:A x\ns:case:B y")) == []


def test_connection_without_a_case_always_runs(run):  # noqa: F811
    """As in flows made before a case had a path."""
    result = run([items("'b'", "in"), switch(), node("x"), node("y"), node("w")], "in s\ns x\ns:case:A x\ns:case:B y\ns:case:A w")
    assert sorted(ran(result)) == ["x", "y"]


def test_path_of_a_case_that_is_gone_fails(run):  # noqa: F811
    with pytest.raises(RuntimeError, match='the case "Old", but there is no such case'):
        run([items("'a'", "in"), switch(), node("x")], "in s\ns:case:Old x")


def test_switch_that_may_fail_follows_no_match(run):  # noqa: F811
    nodes = steps("'a'", fail_mode="continue")
    nodes[1]["data"]["config"]["cases"] = "[{]"
    assert ran_ids(run(nodes, LINKS)) == ["n"]


def ran_ids(result):
    return [t["node_id"] for t in result["traces"] if t["status"] == "ok" and t["type"] == "test.step"]


def test_in_a_loop_every_item_takes_its_own_path(run):  # noqa: F811
    nodes = [items("['a', 'b', 'c', 'a']"), node("loop", "action.loop"), switch(), node("x"), node("y"), node("n")]
    result = run(nodes, "items loop\nloop:body s\ns:case:A x\ns:case:B y\ns:else n")
    assert ran(result) == ["x", "y", "n", "x"]


def test_null_is_a_value_like_any_other(run):  # noqa: F811
    result = run([items("None", "in"), switch(cases=[{"match": None}]), node("x"), node("n")], "in s\ns:case:null x\ns:else n")
    assert ran(result) == ["x"]
