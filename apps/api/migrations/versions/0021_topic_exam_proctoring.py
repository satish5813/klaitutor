"""proctor events for topic exams: no blueprint

Revision ID: 0021
Revises: 0020
"""
import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("proctor_event", "blueprint_id", existing_type=sa.UUID(), nullable=True)


def downgrade() -> None:
    op.execute("delete from proctor_event where blueprint_id is null")
    op.alter_column("proctor_event", "blueprint_id", existing_type=sa.UUID(), nullable=False)
