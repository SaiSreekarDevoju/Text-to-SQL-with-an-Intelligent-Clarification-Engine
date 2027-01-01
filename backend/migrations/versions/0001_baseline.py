from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None


def upgrade():
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    if "audit_logs" not in existing:
        op.create_table(
            "audit_logs",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=True),
            sa.Column("action", sa.String(length=80), nullable=True),
            sa.Column("object_id", sa.String(length=64), nullable=True),
            sa.Column("created", sa.Float(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
    if "auth_attempts" not in existing:
        op.create_table(
            "auth_attempts",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("bucket", sa.String(length=64), nullable=True),
            sa.Column("created", sa.Float(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            op.f("ix_auth_attempts_bucket"), "auth_attempts", ["bucket"], unique=False
        )
        op.create_index(
            op.f("ix_auth_attempts_created"), "auth_attempts", ["created"], unique=False
        )
    if "conversations" not in existing:
        op.create_table(
            "conversations",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=True),
            sa.Column("workspace", sa.String(length=64), nullable=True),
            sa.Column("title", sa.String(length=200), nullable=True),
            sa.Column("created", sa.Float(), nullable=True),
            sa.Column("updated", sa.Float(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            op.f("ix_conversations_user_id"), "conversations", ["user_id"], unique=False
        )
    if "measures" not in existing:
        op.create_table(
            "measures",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace", sa.String(length=64), nullable=True),
            sa.Column("source", sa.String(length=60), nullable=True),
            sa.Column("label", sa.String(length=60), nullable=True),
            sa.Column("definition", sa.Text(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("workspace", "source", "label"),
        )
    if "organizations" not in existing:
        op.create_table(
            "organizations",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("name", sa.String(length=100), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
    if "query_feedback" not in existing:
        op.create_table(
            "query_feedback",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=True),
            sa.Column("turn_id", sa.String(length=64), nullable=True),
            sa.Column("rating", sa.Integer(), nullable=True),
            sa.Column("comment", sa.Text(), nullable=True),
            sa.Column("created", sa.Float(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
    if "query_intents" not in existing:
        op.create_table(
            "query_intents",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("conversation_id", sa.String(length=64), nullable=True),
            sa.Column("user_id", sa.String(length=64), nullable=True),
            sa.Column("question", sa.Text(), nullable=True),
            sa.Column("intent", sa.Text(), nullable=True),
            sa.Column("response", sa.Text(), nullable=True),
            sa.Column("state", sa.String(length=40), nullable=True),
            sa.Column("version", sa.Integer(), nullable=True),
            sa.Column("rounds", sa.Integer(), nullable=True),
            sa.Column("created", sa.Float(), nullable=True),
            sa.Column("updated", sa.Float(), nullable=True),
            sa.Column("request_id", sa.String(length=80), nullable=True),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("user_id", "request_id"),
        )
        op.create_index(
            op.f("ix_query_intents_conversation_id"),
            "query_intents",
            ["conversation_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_query_intents_user_id"), "query_intents", ["user_id"], unique=False
        )
    if "saved_queries" not in existing:
        op.create_table(
            "saved_queries",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=True),
            sa.Column("turn_id", sa.String(length=64), nullable=True),
            sa.Column("title", sa.String(length=200), nullable=True),
            sa.Column("created", sa.Float(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
    if "sessions" not in existing:
        op.create_table(
            "sessions",
            sa.Column("token_hash", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=True),
            sa.Column("csrf", sa.String(length=64), nullable=True),
            sa.Column("expires", sa.Float(), nullable=True),
            sa.PrimaryKeyConstraint("token_hash"),
        )
    if "users" not in existing:
        op.create_table(
            "users",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("username", sa.String(length=100), nullable=True),
            sa.Column("password_hash", sa.Text(), nullable=True),
            sa.Column("role", sa.String(length=30), nullable=True),
            sa.Column("workspace", sa.String(length=64), nullable=True),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("username"),
        )
    if "workers" not in existing:
        op.create_table(
            "workers",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("updated", sa.Float(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
    if "analysis_jobs" not in existing:
        op.create_table(
            "analysis_jobs",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace", sa.String(length=64), nullable=True),
            sa.Column("owner", sa.String(length=64), nullable=True),
            sa.Column("source", sa.String(length=60), nullable=True),
            sa.Column("question", sa.Text(), nullable=True),
            sa.Column("prior", sa.Text(), nullable=True),
            sa.Column("state", sa.String(length=30), nullable=True),
            sa.Column("result", sa.Text(), nullable=True),
            sa.Column("saved", sa.String(length=120), nullable=True),
            sa.Column("created", sa.Float(), nullable=True),
            sa.Column("updated", sa.Float(), nullable=True),
            sa.Column("request_id", sa.String(length=80), nullable=True),
            sa.ForeignKeyConstraint(
                ["owner"],
                ["users.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("owner", "request_id"),
        )
        op.create_index(
            op.f("ix_analysis_jobs_owner"), "analysis_jobs", ["owner"], unique=False
        )
        op.create_index(
            op.f("ix_analysis_jobs_state"), "analysis_jobs", ["state"], unique=False
        )
        op.create_index(
            op.f("ix_analysis_jobs_workspace"),
            "analysis_jobs",
            ["workspace"],
            unique=False,
        )
    if "workspaces" not in existing:
        op.create_table(
            "workspaces",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("organization", sa.String(length=64), nullable=True),
            sa.Column("name", sa.String(length=100), nullable=True),
            sa.ForeignKeyConstraint(
                ["organization"],
                ["organizations.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        # ### end Alembic commands ###


def downgrade():
    raise RuntimeError("Restore the pre-upgrade backup to revert the baseline")
