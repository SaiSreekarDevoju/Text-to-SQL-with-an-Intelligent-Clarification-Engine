"""Track delivery visibility and owner read receipts."""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"


def upgrade():
    op.add_column("documents", sa.Column("shared", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("analysis_jobs", sa.Column("read_at", sa.Float()))
    op.create_index("ix_job_inbox", "analysis_jobs", ["workspace","owner","read_at","updated"])
    op.create_index("ix_team_dashboard", "documents", ["workspace","shared","kind"])


def downgrade():
    op.drop_index("ix_team_dashboard",table_name="documents")
    op.drop_index("ix_job_inbox",table_name="analysis_jobs")
    op.drop_column("documents","shared")
    op.drop_column("analysis_jobs","read_at")
