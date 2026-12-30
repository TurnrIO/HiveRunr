"""A Cron step that is disabled in the canvas has no schedule. Needs a PostgreSQL, which CI provides."""
import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

import psycopg2
import pytest

from tests.test_run_stats_sql import db  # noqa: F401 — a fixture

URL = os.environ.get("TEST_DATABASE_URL")


def cron(node_id, **data):
    return {"id": node_id, "type": "trigger.cron", "data": {"config": {"cron": "0 5 * * *"}, **data}}


def test_disabled_step_has_no_schedule(db):  # noqa: F811
    with db.get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id FROM workspaces LIMIT 1")
        workspace = cur.fetchone()[0]
    graph_id = db.create_graph("cron test", "", "{}", workspace_id=workspace)["id"]
    own = db.create_schedule("own", cron="0 6 * * *", graph_id=graph_id, workspace_id=workspace)["id"]

    def steps():
        return {s["node_id"] for s in db.list_schedules(workspace) if s["graph_id"] == graph_id}

    try:
        db.sync_graph_schedules(graph_id, [cron("a"), cron("b", disabled=True)])
        assert steps() == {None, "a"}
        db.sync_graph_schedules(graph_id, [cron("a", disabled=True), cron("b")])
        assert steps() == {None, "b"}
        assert own in {s["id"] for s in db.list_schedules(workspace)}
    finally:
        db.delete_graph(graph_id)


@pytest.mark.skipif(not URL, reason="needs TEST_DATABASE_URL")
def test_update_removes_schedules_that_were_left():
    admin = psycopg2.connect(URL)
    admin.autocommit = True
    admin.cursor().execute("DROP DATABASE IF EXISTS disabled_cron")
    admin.cursor().execute("CREATE DATABASE disabled_cron")
    url = urlsplit(URL)._replace(path="/disabled_cron").geturl()

    def upgrade(version):
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", version], check=True, capture_output=True,
                       cwd=Path(__file__).parent.parent, env={**os.environ, "DATABASE_URL": url})

    try:
        upgrade("0021")
        with psycopg2.connect(url) as conn:
            cur = conn.cursor()
            flows = [json.dumps({"nodes": [cron("on"), cron("off", disabled=True)]}), "not json"]
            for number, graph_json in enumerate(flows):
                cur.execute("INSERT INTO graph_workflows (name, slug, graph_json) VALUES ('f', %s, %s) RETURNING id",
                            (f"s{number}", graph_json))
                graph_id = cur.fetchone()[0]
                for node_id in ("on", "off", None):
                    cur.execute("INSERT INTO schedules (name, graph_id, node_id, cron) VALUES (%s, %s, %s, '0 5 * * *')",
                                (f"{number} {node_id}", graph_id, node_id))
        conn.close()
        upgrade("head")
        conn = psycopg2.connect(url)
        cur = conn.cursor()
        cur.execute("SELECT name FROM schedules ORDER BY name")
        assert [r[0] for r in cur.fetchall()] == ["0 None", "0 on", "1 None", "1 off", "1 on"]
        conn.close()
    finally:
        admin.cursor().execute("DROP DATABASE disabled_cron WITH (FORCE)")
        admin.close()
