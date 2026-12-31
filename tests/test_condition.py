"""A Condition follows one path, also when it fails but the flow may continue."""
import pytest

from tests.test_loops import items, node, run  # noqa: F401 — run is a fixture

LINKS = "in c\nc:true yes\nc:false no\nyes end\nno end"


def steps(value, expression="input['n'] > 1", **data):
    return [items(value, "in"), node("c", "action.condition", {"expression": expression}, **data),
            *map(node, ["yes", "no", "end"])]


def ran(result):
    return [t["node_id"] for t in result["traces"] if t["type"] == "test.step" and t["status"] == "ok"]


@pytest.mark.parametrize("value,expected", [("{'n': 2}", ["yes", "end"]), ("{'n': 1}", ["no", "end"])])
def test_follows_one_path(run, value, expected):  # noqa: F811
    assert ran(run(steps(value), LINKS)) == expected


@pytest.mark.parametrize("expression", ["input['n'] >", "input['n'] > 1"], ids=["not Python", "wrong type"])
def test_failed_condition_that_may_continue_follows_false(run, expression):  # noqa: F811
    result = run(steps("{'n': 'x'}", expression, fail_mode="continue"), LINKS)
    assert result["trace"]["c"]["status"] == "error"
    assert ran(result) == ["no", "end"]
    assert result["trace"]["yes"]["status"] == "skipped"


def test_failed_condition_stops_the_run_by_default(run):  # noqa: F811
    with pytest.raises(RuntimeError):
        run(steps("{'n': 'x'}"), LINKS)
    assert run.calls == []


def test_in_a_loop_only_the_failed_item_follows_false(run):  # noqa: F811
    nodes = [items("[{'n': 2}, {'n': 'x'}, {'n': 1}]"), node("loop", "action.loop"),
             node("c", "action.condition", {"expression": "input['n'] > 1"}, fail_mode="continue"), node("yes"), node("no")]
    result = run(nodes, "items loop\nloop:body c\nc:true yes\nc:false no")
    assert [name for name, _ in result["calls"]] == ["yes", "no", "no"]
