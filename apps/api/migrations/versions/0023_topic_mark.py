"""topic_mark: a learner's own flags on a topic (read, doubt, wants another example)

Revision ID: 0023
Revises: 0022
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "topic_mark",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("node_id", sa.String(length=80), nullable=False),
        sa.Column("marks", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenant.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"]),
        sa.ForeignKeyConstraint(["version_id"], ["course_version.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "version_id", "node_id"),
    )
    op.create_index(op.f("ix_topic_mark_tenant_id"), "topic_mark", ["tenant_id"], unique=False)
    op.create_index(op.f("ix_topic_mark_user_id"), "topic_mark", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_topic_mark_user_id"), table_name="topic_mark")
    op.drop_index(op.f("ix_topic_mark_tenant_id"), table_name="topic_mark")
    op.drop_table("topic_mark")
