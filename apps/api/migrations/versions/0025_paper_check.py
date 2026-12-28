"""paper_check: the local SLM's advice on each question (clear, one right answer, key right); never blocks or changes a question

Revision ID: 0025
Revises: 0024
"""
import sqlalchemy as sa
from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("paper_check", sa.Column("version_id", sa.Uuid(), nullable=False), sa.Column("item_id", sa.Uuid(), nullable=False),
                    sa.Column("item_revision", sa.Integer(), nullable=False), sa.Column("model", sa.String(length=120), nullable=False),
                    sa.Column("ok", sa.Boolean(), nullable=False), sa.Column("issue", sa.Text(), nullable=False),
                    sa.Column("tenant_id", sa.Uuid(), nullable=False), sa.Column("id", sa.Uuid(), nullable=False),
                    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
                    sa.ForeignKeyConstraint(["tenant_id"], ["tenant.id"]),
                    sa.ForeignKeyConstraint(["version_id"], ["course_version.id"], ondelete="CASCADE"),
                    sa.ForeignKeyConstraint(["item_id"], ["item.id"], ondelete="CASCADE"),
                    sa.PrimaryKeyConstraint("id"), sa.UniqueConstraint("item_id", "item_revision"))
    op.create_index(op.f("ix_paper_check_tenant_id"), "paper_check", ["tenant_id"], unique=False)
    op.create_index(op.f("ix_paper_check_version_id"), "paper_check", ["version_id"], unique=False)


def downgrade() -> None:
    op.drop_table("paper_check")
