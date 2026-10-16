"""Persist user cancellation and last successful trip restoration."""
from alembic import op
import sqlalchemy as sa

revision = "b1c2d3e4f5a6"
down_revision = "b0c1d2e3f4a5"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("planning_operations", sa.Column("cancel_requested_at", sa.DateTime(), nullable=True))
    op.add_column("planning_operations", sa.Column("previous_trip", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("planning_operations", "previous_trip")
    op.drop_column("planning_operations", "cancel_requested_at")
