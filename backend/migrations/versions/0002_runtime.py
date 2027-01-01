from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"


def upgrade():
    columns = {
        c["name"] for c in sa.inspect(op.get_bind()).get_columns("analysis_jobs")
    }
    for name, kind in [
        ("lease", sa.String(64)),
        ("expires", sa.Float()),
        ("stage", sa.String(60)),
        ("attempts", sa.Integer()),
        ("parent_job", sa.String(64)),
    ]:
        if name not in columns:
            op.add_column("analysis_jobs", sa.Column(name, kind))
    op.create_table(
        "identities",
        sa.Column(
            "user_id", sa.String(64), sa.ForeignKey("users.id"), primary_key=True
        ),
        sa.Column("email", sa.String(254), unique=True),
        sa.Column("verified", sa.Boolean()),
        sa.Column("suspended", sa.Boolean()),
        sa.Column("secret", sa.Text()),
        sa.Column("enabled", sa.Boolean()),
        sa.Column("last_step", sa.BigInteger()),
    )
    op.create_table(
        "capabilities",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.String(64), sa.ForeignKey("users.id")),
        sa.Column("purpose", sa.String(32)),
        sa.Column("expires", sa.Float()),
        sa.Column("payload", sa.Text()),
    )
    op.create_table(
        "documents",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("workspace", sa.String(64), nullable=False),
        sa.Column("owner", sa.String(64), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("title", sa.String(120)),
        sa.Column("body", sa.Text()),
        sa.Column("created", sa.Float()),
    )
    op.create_index("ix_documents_owner", "documents", ["workspace", "owner", "kind"])
    op.create_index(
        "ix_jobs_owner_date", "analysis_jobs", ["workspace", "owner", "created"]
    )
    op.create_index("ix_jobs_claim", "analysis_jobs", ["state", "expires", "created"])


def downgrade():
    raise RuntimeError(
        "Restore the verified pre-upgrade snapshot with its matching key"
    )
