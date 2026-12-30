"""Link schedules to the canvas step that made them.

Revision ID: 0019
Revises: 0018

Changes:
  • schedules.node_id — id of the trigger.cron step a schedule comes from;
    NULL for schedules made on the Schedules page. Saving a flow only touches
    schedules that have one.
  • Existing schedules that match a cron step of their flow are linked to it.
  • Schedules without a workspace get the one of their flow, so they are listed.
"""
import json

from alembic import op
import sqlalchemy as sa

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(sa.text("ALTER TABLE schedules ADD COLUMN IF NOT EXISTS node_id TEXT"))
    op.execute(sa.text("""
        UPDATE schedules s SET workspace_id = g.workspace_id
        FROM graph_workflows g
        WHERE g.id = s.graph_id AND s.workspace_id IS NULL
    """))

    # Until now, saving a flow wrote its schedules straight from its cron steps,
    # so name, cron and time zone identify them. Others were made by hand.
    conn = op.get_bind()
    rows = conn.execute(sa.text("""
        SELECT s.id, s.graph_id, s.name, s.cron, s.timezone, g.graph_json
        FROM schedules s JOIN graph_workflows g ON g.id = s.graph_id
        WHERE s.workflow IS NULL AND s.node_id IS NULL
        ORDER BY s.id
    """)).mappings().all()
    taken = set()
    for row in rows:
        try:
            nodes = json.loads(row["graph_json"] or "{}").get("nodes") or []
        except (ValueError, AttributeError):
            continue
        for i, node in enumerate(nodes):
            if not isinstance(node, dict) or node.get("type") != "trigger.cron":
                continue
            node_id = str(node.get("id") or f"node-{i}")
            data = node.get("data") or {}
            cfg = data.get("config") or {}
            expected = (
                (data.get("label") or "Cron Trigger").strip(),
                (cfg.get("cron") or "0 9 * * *").strip(),
                (cfg.get("timezone") or "UTC").strip() or "UTC",
            )
            key = (row["graph_id"], node_id)
            if key not in taken and expected == (row["name"], row["cron"], row["timezone"]):
                taken.add(key)
                conn.execute(sa.text("UPDATE schedules SET node_id = :n WHERE id = :i"),
                             {"n": node_id, "i": row["id"]})
                break


def downgrade():
    op.execute(sa.text("ALTER TABLE schedules DROP COLUMN IF EXISTS node_id"))
