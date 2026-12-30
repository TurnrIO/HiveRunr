"""Mark the example flows, instead of recognising them by an emoji in their name.

Revision ID: 0021
Revises: 0020
"""
from alembic import op
import sqlalchemy as sa

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

EXAMPLES = [
    "📧 Daily Digest Email", "🤖 LLM Summariser", "🔄 Loop + Notify Per Item",
    "⚠ Conditional Alert", "🐍 Python Data Transform", "⏰ Scheduled Cron Flow",
]


def upgrade():
    op.execute("ALTER TABLE graph_workflows ADD COLUMN IF NOT EXISTS is_example BOOLEAN NOT NULL DEFAULT false")
    op.get_bind().execute(sa.text("UPDATE graph_workflows SET is_example = true WHERE name = ANY(:names)"),
                          {"names": EXAMPLES})


def downgrade():
    op.execute("ALTER TABLE graph_workflows DROP COLUMN IF EXISTS is_example")
