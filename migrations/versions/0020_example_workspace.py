"""Put the example flows in the default workspace.

Revision ID: 0020
Revises: 0019

They were created without a workspace, so nobody could see them. Other flows
without one are left alone: they can come from a deleted workspace and must
not appear in someone else's.
"""
from alembic import op
import sqlalchemy as sa

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None

# As created by app/seeds.py up to this revision
EXAMPLES = [
    "📧 Daily Digest Email", "🤖 LLM Summariser", "🔄 Loop + Notify Per Item",
    "⚠ Conditional Alert", "🐍 Python Data Transform", "⏰ Scheduled Cron Flow",
]


def upgrade():
    op.get_bind().execute(sa.text("""
        UPDATE graph_workflows
        SET workspace_id = (SELECT id FROM workspaces WHERE slug = 'default')
        WHERE workspace_id IS NULL AND name = ANY(:names)
    """), {"names": EXAMPLES})


def downgrade():
    pass
