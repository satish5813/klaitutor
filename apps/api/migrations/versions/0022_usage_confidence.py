"""model_usage.confidence: how much of a small-model answer came from the cited notes

Revision ID: 0022
Revises: 0021
"""
import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("model_usage", sa.Column("confidence", sa.Numeric(5, 3), nullable=True))


def downgrade() -> None:
    op.drop_column("model_usage", "confidence")
