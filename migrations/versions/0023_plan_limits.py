"""Apply plan limits, and make the owner a member of the default workspace.

Limits were never applied, so nobody is held to one they did not choose:
workspaces on "free", which every workspace got, move to the plan without limits.

Revision ID: 0023
Revises: 0022
"""
from alembic import op
import sqlalchemy as sa

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(sa.text("""
        CREATE TABLE IF NOT EXISTS workspace_runs (
            workspace_id INT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            hour         TIMESTAMPTZ NOT NULL,
            runs         INT NOT NULL,
            PRIMARY KEY (workspace_id, hour)
        )
    """))
    op.execute(sa.text("""
        INSERT INTO workspace_runs (workspace_id, hour, runs)
        SELECT workspace_id, date_trunc('hour', created_at), COUNT(*) FROM runs
        WHERE workspace_id IN (SELECT id FROM workspaces) AND created_at > NOW() - INTERVAL '1 day'
        GROUP BY 1, 2
        ON CONFLICT DO NOTHING
    """))
    op.execute(sa.text("UPDATE workspaces SET plan = 'enterprise' WHERE plan = 'free'"))
    op.execute(sa.text("ALTER TABLE workspaces ALTER COLUMN plan SET DEFAULT 'enterprise'"))
    # Joined when their account was made: the workspace someone joined first is the one they start in
    op.execute(sa.text("""
        INSERT INTO workspace_members (workspace_id, user_id, role, joined_at)
        SELECT w.id, u.id, 'owner', COALESCE(u.created_at, NOW())
        FROM users u JOIN workspaces w ON w.slug = 'default'
        WHERE u.role = 'owner'
        ON CONFLICT (workspace_id, user_id) DO NOTHING
    """))


def downgrade():
    op.execute(sa.text("ALTER TABLE workspaces ALTER COLUMN plan SET DEFAULT 'free'"))
    op.execute(sa.text("DROP TABLE IF EXISTS workspace_runs"))
