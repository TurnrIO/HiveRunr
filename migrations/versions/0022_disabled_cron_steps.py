"""Remove the schedules of Cron steps that are disabled in the canvas.

Revision ID: 0022
Revises: 0021
"""
import json

from alembic import op
import sqlalchemy as sa

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade():
    db = op.get_bind()
    rows = db.execute(sa.text(
        "SELECT s.id, s.node_id, g.graph_json FROM schedules s JOIN graph_workflows g ON g.id = s.graph_id "
        "WHERE s.node_id IS NOT NULL")).fetchall()
    for schedule_id, node_id, graph_json in rows:
        try:
            nodes = json.loads(graph_json or "{}").get("nodes") or []
            disabled = any(str(n.get("id") or f"node-{i}") == node_id and n.get("data", {}).get("disabled")
                           for i, n in enumerate(nodes))
        except (ValueError, AttributeError, TypeError):
            continue   # a flow that cannot be read is left alone
        if disabled:
            db.execute(sa.text("DELETE FROM schedules WHERE id = :id"), {"id": schedule_id})


def downgrade():
    pass   # saving a flow makes its schedules again
