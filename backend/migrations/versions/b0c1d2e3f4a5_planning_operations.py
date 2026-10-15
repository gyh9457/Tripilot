"""Persistent operation identities and shared planning capacity.

Revision ID: b0c1d2e3f4a5
Revises: a9b0c1d2e3f4
"""
from alembic import op
import sqlalchemy as sa

revision = "b0c1d2e3f4a5"
down_revision = "a9b0c1d2e3f4"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("trips", sa.Column("current_run_id", sa.Uuid(), nullable=True))
    op.create_index("ix_trips_current_run_id", "trips", ["current_run_id"])
    op.create_table("planning_capacity_guard", sa.Column("id", sa.Integer(), primary_key=True))
    op.execute("INSERT INTO planning_capacity_guard (id) VALUES (1)")
    op.create_table("planning_operations",
        sa.Column("operation_id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), sa.ForeignKey("conversations.id")),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("trip_id", sa.Uuid(), sa.ForeignKey("trips.id")),
        sa.Column("run_id", sa.Uuid()),
        sa.Column("owner_instance", sa.String(64)),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("started_at", sa.DateTime()), sa.Column("finished_at", sa.DateTime()),
        sa.Column("deadline", sa.DateTime(), nullable=False),
        sa.Column("response", sa.JSON()), sa.Column("response_status", sa.Integer()), sa.Column("error", sa.JSON()))
    for field in ("user_id", "conversation_id", "state", "trip_id", "run_id", "owner_instance"):
        op.create_index(f"ix_planning_operations_{field}", "planning_operations", [field])
    op.create_table("planning_runs",
        sa.Column("run_id", sa.Uuid(), primary_key=True),
        sa.Column("operation_id", sa.Uuid(), sa.ForeignKey("planning_operations.operation_id"), nullable=False, unique=True),
        sa.Column("trip_id", sa.Uuid(), sa.ForeignKey("trips.id"), nullable=False),
        sa.Column("state", sa.String(32), nullable=False), sa.Column("owner_instance", sa.String(64)),
        sa.Column("created_at", sa.DateTime(), nullable=False), sa.Column("queue_cleaned", sa.Boolean(), nullable=False, server_default="false"), sa.Column("queued_at", sa.DateTime()),
        sa.Column("started_at", sa.DateTime()), sa.Column("finished_at", sa.DateTime()),
        sa.Column("deadline", sa.DateTime(), nullable=False), sa.Column("error", sa.JSON()))
    for field in ("trip_id", "state", "owner_instance"):
        op.create_index(f"ix_planning_runs_{field}", "planning_runs", [field])
    op.create_table("planning_external_permits",
        sa.Column("token", sa.Uuid(), primary_key=True), sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("operation_id", sa.Uuid(), sa.ForeignKey("planning_operations.operation_id")),
        sa.Column("owner_instance", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False), sa.Column("deadline", sa.DateTime(), nullable=False))
    for field in ("kind", "operation_id", "owner_instance"):
        op.create_index(f"ix_planning_external_permits_{field}", "planning_external_permits", [field])


def downgrade():
    op.drop_table("planning_external_permits")
    op.drop_table("planning_runs")
    op.drop_table("planning_operations")
    op.drop_table("planning_capacity_guard")
    op.drop_index("ix_trips_current_run_id", table_name="trips")
    op.drop_column("trips", "current_run_id")
