"""Durable, content-limited planning activity history.

Revision ID: b3c4d5e6f7a8
Revises: b1c2d3e4f5a6
"""

import sqlalchemy as sa
from alembic import op

revision = "b3c4d5e6f7a8"
down_revision = "b1c2d3e4f5a6"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("planning_runs", sa.Column("activity_version", sa.Integer(), nullable=True))
    op.add_column(
        "planning_runs",
        sa.Column("activity_history_state", sa.String(16), nullable=False, server_default="legacy"),
    )
    op.add_column(
        "planning_runs", sa.Column("activity_seq", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column(
        "planning_runs",
        sa.Column("activity_complete", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "planning_activity_events",
        sa.Column(
            "run_id",
            sa.Uuid(),
            sa.ForeignKey("planning_runs.run_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("seq", sa.Integer(), primary_key=True),
        sa.Column("activity_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.UniqueConstraint("run_id", "activity_id", "state"),
    )
    op.create_index(
        "ix_planning_activity_events_activity_id", "planning_activity_events", ["activity_id"]
    )


def downgrade():
    op.drop_table("planning_activity_events")
    for name in ("activity_complete", "activity_seq", "activity_history_state", "activity_version"):
        op.drop_column("planning_runs", name)
