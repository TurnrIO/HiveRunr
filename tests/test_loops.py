"""The steps in a loop run exactly once per item."""
import pytest

from app.core.executor import _LoopPlan, run_graph


def node(nid, ntype="test.step", config=None, **data):
    return {"id": nid, "type": ntype, "data": {"label": nid, "config": config or {}, **data}}


def flow(nodes, links, **extra):
    """links: 'a b' or 'a:handle b', one per line."""
    edges = []
    for i, line in enumerate(links.strip().splitlines()):
        source, target = line.split()
        source, _, handle = source.partition(":")
        edges.append({"id": str(i), "source": source, "target": target, "sourceHandle": handle or None})
    return {"nodes": nodes, "edges": edges, **extra}


def items(value, nid="items"):
    return node(nid, "action.transform", {"expression": value})


@pytest.fixture(params=[False, True], ids=["one by one", "parallel"])
def run(request, monkeypatch):
    """Runs a flow. A 'test.step' records what it got and adds its own id to it."""
    import app.nodes
    real, calls = app.nodes.get_handler, []

    def step(config, inp, context, logger, **kw):
        calls.append((config["name"], inp))
        if inp in config.get("fail", []):
            raise KeyError(inp)
        return f"{inp}{config['name']}"
    monkeypatch.setattr("app.nodes.get_handler", lambda t: step if t == "test.step" else real(t))
    monkeypatch.setattr("app.core.db.load_all_credentials", lambda *a, **k: {})

    def go(nodes, links, **kwargs):
        calls.clear()
        for n in nodes:
            n["data"]["config"].setdefault("name", n["id"])
        result = run_graph(flow(nodes, links, parallel=request.param), **kwargs)
        result["calls"] = list(calls)
        result["trace"] = {t["node_id"]: t for t in result["traces"]}
        assert len(result["trace"]) == len(result["traces"]), "a step has more than one trace"
        return result
    go.calls = calls
    return go


CHAIN = "items loop\nloop:body a\na b\nb c\nc d\nloop:done after"


def chain(**c):
    return [items("[1, 2]"), node("loop", "action.loop"), node("a"), node("b"), node("c", config=c), node("d"), node("after")]


def test_every_step_runs_once_per_item(run):
    r = run(chain(), CHAIN)
    assert r["calls"][:-1] == [("a", 1), ("b", "1a"), ("c", "1ab"), ("d", "1abc"),
                               ("a", 2), ("b", "2a"), ("c", "2ab"), ("d", "2abc")]
    assert r["calls"][-1] == ("after", {"loop_results": ["1a", "2a"], "count": 2})
    assert (r["trace"]["d"]["runs"], r["trace"]["d"]["output"]) == (2, "2abcd")
    assert "runs" not in r["trace"]["after"]


def test_aggregate_collects_every_item_and_ends_the_loop(run):
    r = run([items("[1, 2, 3]"), node("loop", "action.loop"), node("a"), node("all", "action.aggregate"), node("after")],
            "items loop\nloop:body a\na all\nall after")
    assert r["results"]["all"] == {"items": ["1a", "2a", "3a"], "count": 3}
    assert [c for c in r["calls"] if c[0] == "after"] == [("after", {"items": ["1a", "2a", "3a"], "count": 3})]


def test_aggregate_directly_in_a_loop(run):
    r = run([items("[1, 2]"), node("loop", "action.loop"), node("all", "action.aggregate")], "items loop\nloop:body all")
    assert r["results"]["all"]["items"] == [1, 2]


def test_condition_in_a_loop_decides_per_item(run):
    r = run([items("[1, 2, 3]"), node("loop", "action.loop"), node("odd", "action.condition", {"expression": "input % 2 == 1"}),
             node("yes"), node("no"), node("never", "action.condition", {"expression": "input is None"}), node("x"),
             node("all", "action.aggregate")],
            "items loop\nloop:body odd\nodd:true yes\nodd:false no\nyes all\nno all\nloop:body never\nnever:true x")
    assert [c[0] for c in r["calls"]] == ["yes", "no", "yes"]
    assert (r["trace"]["yes"]["runs"], r["trace"]["no"]["runs"]) == (2, 1)
    assert r["trace"]["x"]["status"] == "skipped"
    assert r["results"]["all"]["count"] == 3


def test_loop_in_a_loop(run):
    r = run([items("[[1, 2], [3]]"), node("outer", "action.loop"), node("inner", "action.loop"), node("a"),
             node("some", "action.aggregate"), node("b"), node("all", "action.aggregate"), node("after")],
            "items outer\nouter:body inner\ninner:body a\na some\nsome b\nb all\nouter:done after")
    assert [c[1] for c in r["calls"] if c[0] == "a"] == [1, 2, 3]
    assert [c[1]["items"] for c in r["calls"] if c[0] == "b"] == [["1a", "2a"], ["3a"]]
    assert r["results"]["all"]["count"] == 2
    assert [c[0] for c in r["calls"]].count("after") == 1
    assert r["trace"]["a"]["runs"] == 3


def test_step_behind_both_the_body_and_the_end_runs_once(run):
    r = run([items("[1, 2]"), node("loop", "action.loop"), node("a"), node("join")],
            "items loop\nloop:body a\na join\nloop:done join")
    assert [c[0] for c in r["calls"]] == ["a", "a", "join"]


def test_step_behind_two_loops_runs_once(run):
    r = run([items("[1, 2]"), node("l1", "action.loop"), node("l2", "action.loop"), node("a"), node("b"), node("join")],
            "items l1\nitems l2\nl1:body a\nl2:body b\na join\nb join")
    assert sorted(c[0] for c in r["calls"]) == ["a", "a", "b", "b", "join"]


def test_loop_waits_for_other_steps_its_body_needs(run):
    r = run([items("[1, 2]"), node("loop", "action.loop"), node("a", "action.transform", {"expression": "context['late2'] + str(input)"}),
             node("late1"), node("late2")],
            "items loop\nloop:body a\nitems late1\nlate1 late2\nlate2 a")
    assert r["trace"]["a"]["status"] == "ok"
    assert r["trace"]["a"]["runs"] == 2


@pytest.mark.parametrize("setup", ["empty", "disabled", "not taken"])
def test_loop_without_items_runs_none_of_its_steps(run, setup):
    links = "items if\nif:true loop\nloop:body a\na b\nloop:done after"
    r = run([items("[]" if setup == "empty" else "[1]"),
             node("if", "action.condition", {"expression": "False" if setup == "not taken" else "True"}),
             node("loop", "action.loop", {"field": "input"}, disabled=setup == "disabled"), node("a"), node("b"), node("after")], links)
    assert {"a", "b"}.isdisjoint(c[0] for c in r["calls"])
    assert (r["trace"]["a"]["status"], r["trace"]["b"]["status"]) == ("skipped", "skipped")


def test_error_stops_the_item_but_not_the_loop(run):
    with pytest.raises(RuntimeError, match=r"1 of 2 items failed. Item 1: Node \[c\]") as e:
        run(chain(fail=["1ab"]), CHAIN)
    assert [c[0] for c in run.calls] == ["a", "b", "c", "a", "b", "c", "d"]
    failed = [t for t in e.value.traces if t["status"] == "error"]
    assert [(t["node_id"], t["input"]) for t in failed] == [("c", "1ab")]


def test_retry_and_continue_work_in_a_loop(run):
    nodes = chain(fail=["1ab"])
    nodes[4]["data"].update(retry_max=1, retry_delay=0, fail_mode="continue")
    r = run(nodes, CHAIN)
    assert [c[0] for c in r["calls"]].count("c") == 3
    assert (r["trace"]["c"]["status"], r["trace"]["c"]["attempts"]) == ("error", 2)
    assert r["trace"]["c"]["error"].startswith("1 of 2 items failed. Item 1:")
    assert r["results"]["after"]


def test_starting_from_a_step_in_a_loop_starts_the_loop(run):
    for start in ("b", "all"):
        nodes = [items("[1, 2]"), node("loop", "action.loop"), node("a"), node("b"), node("all", "action.aggregate")]
        r = run(nodes, "items loop\nloop:body a\na b\nb all", start_node_id=start, prior_context={"items": [7, 8]})
        assert r["trace"]["items"]["status"] == "skipped"
        assert r["results"]["all"]["items"] == ["7ab", "8ab"]


def test_canvas_hears_once_about_each_step(run):
    events = []
    run(chain(), CHAIN, node_callback=events.append)
    seen = [(e["type"], e["node_id"]) for e in events]
    assert len(seen) == len(set(seen)) == 2 * 7


def test_loops_that_wait_for_each_other_are_refused():
    nodes = [node("l1", "action.loop"), node("l2", "action.loop"), node("p1"), node("p2"), node("a"), node("b")]
    g = flow(nodes, "l1:body a\nl2:body b\nl1:done p2\np2 b\nl2:done p1\np1 a")
    with pytest.raises(ValueError, match="cycle"):
        _LoopPlan(g["nodes"], g["edges"])
