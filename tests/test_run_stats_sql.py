"""Run the dashboard/metrics SQL against a real PostgreSQL.

The other DB tests mock the cursor, so invalid SQL passes them unnoticed.
Skipped when no database is reachable (CI provides one).
"""
import importlib.util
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
