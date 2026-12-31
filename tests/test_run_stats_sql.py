"""Run dashboard, metrics and schedule SQL against a real PostgreSQL.

The other DB tests mock the cursor, so invalid SQL passes them unnoticed.
Skipped when no database is reachable (CI provides one).
"""
import importlib.util
import json
import os
import uuid

import psycopg2
import pytest

DSN = os.environ.get("TEST_DATABASE_URL", "postgresql://hiverunr:hiverunr@localhost:5432/hiverunr")


@pytest.fixture
def db(monkeypatch):
    try:
        psycopg2.connect(DSN, connect_timeout=2).close()
    except psycopg2.OperationalError:
        pytest.skip("PostgreSQL not reachable")

    # Load a private copy of the module: conftest.py and test_api_smoke.py
    # patch the shared app.core.db with mocks that outlive their own tests.
    monkeypatch.setenv("DATABASE_URL", DSN)
    spec = importlib.util.find_spec("app.core.db")
    db_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(db_mod)
    db_mod.run_migrations()

    task_id = f"test-{uuid.uuid4()}"
    with db_mod.get_conn() as conn:
        conn.cursor().execute(
            "INSERT INTO runs (task_id, workflow, status) VALUES (%s, %s, 'failed')",
            (task_id, "scripts/cleanup_oldRuns.py"),
        )
    yield db_mod
    with db_mod.get_conn() as conn:
        conn.cursor().execute("DELETE FROM runs WHERE task_id = %s", (task_id,))
    db_mod._pool.closeall()


def test_dashboard_metrics_names_script_runs(db):
    names = [r["flow_name"] for r in db.get_run_metrics()["recent"]]
    assert "Scripts Cleanup Old Runs" in names


def test_flow_analytics_names_script_runs(db):
    scripts = {r["flow_name"]: r["script"] for r in db.get_flow_analytics(days=30)}
    assert scripts["Scripts Cleanup Old Runs"] == "scripts/cleanup_oldRuns.py"


def test_top_failing_names_script_runs(db):
    scripts = {r["name"]: r["script"] for r in db.get_run_metrics()["top_failing"]}
    assert scripts["Scripts Cleanup Old Runs"] == "scripts/cleanup_oldRuns.py"


@pytest.mark.parametrize("q", ["cleanup old runs", "cleanup_oldRuns"])
def test_script_runs_are_found_by_shown_and_stored_name(db, q):
    assert "Scripts Cleanup Old Runs" in [r["flow_name"] for r in db.list_runs(q=q)["runs"]]


def test_script_filter_matches_the_whole_name(db):
    assert db.list_runs(script="scripts/cleanup_oldRuns.py")["total"] >= 1
    assert db.list_runs(script="cleanup")["total"] == 0


def test_close_open_run_keeps_a_stored_outcome(db):
    with db.get_conn() as conn:
        cur = conn.cursor()
        cur.execute("INSERT INTO runs (task_id, status) VALUES ('close-open', 'running')")
    try:
        assert db.close_open_run("close-open", "succeeded", {"a": 1}) is True
        assert db.close_open_run("close-open", "failed", {"error": "late"}) is False
        assert db.get_run_by_task("close-open")["status"] == "succeeded"
    finally:
        with db.get_conn() as conn:
            conn.cursor().execute("DELETE FROM runs WHERE task_id = 'close-open'")


def test_saving_a_flow_only_touches_its_canvas_schedules(db):
    def step(node_id, cron):
        return {"id": node_id, "type": "trigger.cron", "data": {"label": node_id, "config": {"cron": cron}}}

    def schedules():
        return {s["name"]: s for s in db.list_schedules(workspace_id=ws) if s["graph_id"] == graph_id}

    ws = db.get_default_workspace()["id"]
    graph_id = db.create_graph("sync", "", "{}", workspace_id=ws)["id"]
    try:
        db.create_schedule("by hand", workflow="sync", graph_id=graph_id, cron="0 5 * * *", workspace_id=ws)
        db.sync_graph_schedules(graph_id, [step("a", "0 1 * * *"), step("b", "0 2 * * *"), {"id": "x", "type": "action.log"}])
        before = schedules()
        assert set(before) == {"by hand", "a", "b"}
        db.toggle_schedule(before["a"]["id"])

        db.sync_graph_schedules(graph_id, [step("a", "0 3 * * *")])
        after = schedules()
        assert set(after) == {"by hand", "a"}
        assert after["a"]["id"] == before["a"]["id"]
        assert (after["a"]["cron"], after["a"]["enabled"]) == ("0 3 * * *", False)  # still paused
    finally:
        db.delete_graph(graph_id)


def test_run_data_can_be_limited_to_some_flows(db):
    ws = db.get_default_workspace()["id"]
    shown, hidden = (db.create_graph(n, "", "{}", workspace_id=ws)["id"] for n in ("shown", "hidden"))
    try:
        with db.get_conn() as conn:
            for g in (shown, hidden):
                conn.cursor().execute("INSERT INTO runs (task_id, graph_id, status, workspace_id) "
                                      "VALUES (%s, %s, 'failed', %s)", (f"limit-{g}", g, ws))
        for g in (shown, hidden):
            db.create_schedule("s", graph_id=g, cron="0 5 * * *", workspace_id=ws)

        def seen(ids):
            metrics = db.get_run_metrics(ws, graph_ids=ids)
            return [
                [r["flow_name"] for r in db.list_runs(workspace_id=ws, graph_ids=ids)["runs"]],
                [r["flow_name"] for r in metrics["recent"]],
                [r["name"] for r in metrics["top_failing"]],
                [r["flow_name"] for r in db.get_flow_analytics(workspace_id=ws, graph_ids=ids)],
                [s["graph_name"] for s in db.list_schedules(ws, graph_ids=ids)],
            ], (metrics["total"], sum(d["total"] for d in metrics["daily"]),
                sum(d["total"] for d in db.get_daily_analytics(workspace_id=ws, graph_ids=ids)))

        assert seen([shown]) == ([["shown"]] * 5, (1, 1, 1))
        assert seen([]) == ([[]] * 5, (0, 0, 0))
        assert all({"shown", "hidden"} <= set(names) for names in seen(None)[0])
    finally:
        with db.get_conn() as conn:
            conn.cursor().execute("DELETE FROM runs WHERE task_id LIKE 'limit-%'")
        db.delete_graph(shown)
        db.delete_graph(hidden)


def test_example_flows_are_visible_and_stay_deleted(db, monkeypatch):
    from app import seeds
    for name in ("create_graph", "get_default_workspace", "get_graph_by_name", "get_setting", "set_setting"):
        monkeypatch.setattr(seeds, name, getattr(db, name))
    ws = db.get_default_workspace()["id"]
    names = {t["name"] for t in seeds.example_templates()}

    def examples():
        return {g["name"]: g["id"] for g in db.list_graphs(ws, page_size=100) if g["is_example"]}

    try:
        db.set_setting("examples_seeded", "")
        seeds.seed_new_install()
        assert set(examples()) == names
        call = json.loads(db.get_graph(examples()["⛓ Call Another Flow"])["graph_json"])["nodes"][1]
        assert call["data"]["config"]["graph_id"] == str(examples()["🧮 Add Tax"])
        for name in ("⛓ Call Another Flow", "🧮 Add Tax"):
            db.delete_graph(examples()[name])
        assert seeds.seed_example_graphs(ws) == 2
        gone = "🐍 Python Data Transform"
        db.delete_graph(examples()[gone])
        seeds.seed_new_install()                     # the next start
        assert set(examples()) == names - {gone}
        assert seeds.seed_example_graphs(ws) == 1    # Restore examples
        assert set(examples()) == names
    finally:
        for graph_id in examples().values():
            db.delete_graph(graph_id)
