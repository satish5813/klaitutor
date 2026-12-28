"""personal_model and personal_example: a learner's consent and the examples kept for their own tutor model (server switch, off by default)

Revision ID: 0024
Revises: 0023
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def _base() -> list:
    return [sa.Column("tenant_id", sa.Uuid(), nullable=False), sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False)]


def upgrade() -> None:
    op.create_table("personal_model", sa.Column("user_id", sa.Uuid(), nullable=False), sa.Column("consent", sa.Boolean(), nullable=False),
                    sa.Column("consented_at", sa.DateTime(timezone=True), nullable=True), sa.Column("status", sa.String(length=20), nullable=False), *_base(),
                    sa.ForeignKeyConstraint(["tenant_id"], ["tenant.id"]), sa.ForeignKeyConstraint(["user_id"], ["app_user.id"]),
                    sa.PrimaryKeyConstraint("id"), sa.UniqueConstraint("user_id"))
    op.create_index(op.f("ix_personal_model_tenant_id"), "personal_model", ["tenant_id"], unique=False)
    op.create_index(op.f("ix_personal_model_user_id"), "personal_model", ["user_id"], unique=False)
    op.create_table("personal_example", sa.Column("user_id", sa.Uuid(), nullable=False), sa.Column("version_id", sa.Uuid(), nullable=False),
                    sa.Column("node_id", sa.String(length=80), nullable=False), sa.Column("question", sa.String(length=400), nullable=False),
                    sa.Column("answer", sa.Text(), nullable=False), sa.Column("citations", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
                    sa.Column("note", sa.Text(), nullable=False), *_base(),
                    sa.ForeignKeyConstraint(["tenant_id"], ["tenant.id"]), sa.ForeignKeyConstraint(["user_id"], ["app_user.id"]),
                    sa.ForeignKeyConstraint(["version_id"], ["course_version.id"], ondelete="CASCADE"), sa.PrimaryKeyConstraint("id"))
    op.create_index(op.f("ix_personal_example_tenant_id"), "personal_example", ["tenant_id"], unique=False)
    op.create_index(op.f("ix_personal_example_user_id"), "personal_example", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_table("personal_example")
    op.drop_table("personal_model")
