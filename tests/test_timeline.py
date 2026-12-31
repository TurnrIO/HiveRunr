"""Every step that ran records when it started and ended, for the timeline."""
from tests.test_loops import items, node, run  # noqa: F401 — run is a fixture


def wait(nid, seconds="0.1"):
    return node(nid, "action.delay", {"seconds": seconds})


def test_steps_record_when_they_ran(run):  # noqa: F811
    trace = run([wait("a"), wait("b"), node("off", disabled=True)], "a b\nb off")["trace"]
    a, b = trace["a"], trace["b"]
    assert b["started_at"] >= a["ended_at"]
    for t in (a, b):
        assert abs((t["ended_at"] - t["started_at"]) - t["duration_ms"]) <= 1
        assert t["duration_ms"] >= 100
    assert "started_at" not in trace["off"]


def test_steps_side_by_side_overlap_only_in_parallel(run, request):  # noqa: F811
    trace = run([node("in"), wait("a", "0.3"), wait("b", "0.3")], "in a\nin b")["trace"]
    first, second = sorted((trace["a"], trace["b"]), key=lambda t: t["started_at"])
    overlap = second["started_at"] < first["ended_at"]
    assert overlap == ("parallel" in request.node.name.split("[")[1])


def test_step_in_a_loop_spans_all_its_items(run):  # noqa: F811
    nodes = [items("[1, 2, 3]"), node("loop", "action.loop"), wait("a"), wait("b")]
    trace = run(nodes, "items loop\nloop:body a\na b")["trace"]
    a, b = trace["a"], trace["b"]
    assert a["runs"] == 3 and a["duration_ms"] >= 300
    assert a["ended_at"] - a["started_at"] >= a["duration_ms"] + 190   # step b ran in between, twice
    assert a["started_at"] < b["started_at"] < a["ended_at"] < b["ended_at"]


def test_failed_step_is_on_the_timeline(run):  # noqa: F811
    bad = node("bad", "action.transform", {"expression": "nope"}, fail_mode="continue")
    t = run([wait("a"), bad], "a bad")["trace"]["bad"]
    assert t["status"] == "error" and t["ended_at"] >= t["started_at"] > 0
