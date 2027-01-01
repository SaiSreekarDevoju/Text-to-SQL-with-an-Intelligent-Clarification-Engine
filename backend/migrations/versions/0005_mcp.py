"""MCP grants, tool activity, and job bindings."""

from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"


def upgrade():
    for name, kind in [
        ("mcp_client", sa.String(64)),
        ("mcp_expires", sa.Float()),
        ("mcp_plan", sa.Text()),
        ("mcp_version", sa.Integer()),
    ]:
        op.add_column("analysis_jobs", sa.Column(name, kind))
    op.create_index(
        "ix_job_client",
        "analysis_jobs",
        ["workspace", "owner", "mcp_client", "created"],
    )
    op.create_table(
        "mcp_grants",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("owner", sa.String(64), nullable=False),
        sa.Column("workspace", sa.String(64), nullable=False),
        sa.Column("name", sa.String(90), nullable=False),
        sa.Column("source", sa.String(60), nullable=False),
        sa.Column("scopes", sa.Text(), nullable=False),
        sa.Column("digest", sa.String(64), unique=True),
        sa.Column("subject", sa.String(256)),
        sa.Column("oauth_id", sa.String(256)),
        sa.Column("created", sa.Float(), nullable=False),
        sa.Column("expires", sa.Float(), nullable=False),
        sa.Column("revoked", sa.Float()),
        sa.Column("schema_hash", sa.String(64)),
        sa.Column("quality", sa.Text()),
    )
    op.create_index("ix_mcp_owner", "mcp_grants", ["workspace", "owner"])
    op.create_unique_constraint(
        "uq_issuer_pair", "mcp_grants", ["subject", "oauth_id"]
    ) if op.get_bind().dialect.name == "postgresql" else op.create_index(
        "uq_issuer_pair", "mcp_grants", ["subject", "oauth_id"], unique=True
    )
    op.create_table(
        "mcp_events",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("workspace", sa.String(64)),
        sa.Column("owner", sa.String(64)),
        sa.Column("client", sa.String(64)),
        sa.Column("tool", sa.String(64)),
        sa.Column("outcome", sa.String(30)),
        sa.Column("transport", sa.String(18)),
        sa.Column("duration", sa.Float()),
        sa.Column("created", sa.Float()),
        sa.Column("analysis", sa.String(64)),
    )
    op.create_index("ix_mcp_activity", "mcp_events", ["workspace", "client", "created"])


def downgrade():
    raise RuntimeError(
        "Restore a pre-upgrade snapshot to retain consistent analysis history"
    )
