"""Immutable successful itinerary versions and frozen operation revisions.

Revision ID: b4d5e6f7a8b9
Revises: b3c4d5e6f7a8
"""

import json
from datetime import timedelta
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "b4d5e6f7a8b9"
down_revision = "b3c4d5e6f7a8"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "itinerary_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("trip_id", sa.Uuid(), sa.ForeignKey("trips.id"), nullable=False),
        sa.Column("parent_version_id", sa.Uuid(), nullable=True),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("snapshot_schema_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("change_kind", sa.String(16), nullable=False),
        sa.Column("scope", sa.JSON(), nullable=True),
        sa.Column("change_summary", sa.String(), nullable=False, server_default=""),
        sa.Column("operation_id", sa.Uuid(), sa.ForeignKey("planning_operations.operation_id")),
        sa.Column("run_id", sa.Uuid(), sa.ForeignKey("planning_runs.run_id"), unique=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("trip_id", "sequence"),
        sa.UniqueConstraint("trip_id", "id"),
        sa.ForeignKeyConstraint(
            ["trip_id", "parent_version_id"],
            ["itinerary_versions.trip_id", "itinerary_versions.id"],
            name="fk_version_parent_same_trip",
        ),
    )
    op.create_index("ix_itinerary_versions_trip_id", "itinerary_versions", ["trip_id"])
    op.add_column("trips", sa.Column("current_version_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_trip_current_version", "trips", "itinerary_versions", ["current_version_id"], ["id"]
    )
    op.add_column("planning_operations", sa.Column("revision", sa.JSON(), nullable=True))
    op.add_column("planning_operations", sa.Column("result_version_id", sa.Uuid(), nullable=True))
    op.add_column(
        "planning_operations",
        sa.Column("no_change", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    connection = op.get_bind()
    for trip in connection.execute(
        sa.text("SELECT * FROM trips WHERE status='GENERATED' AND deleted_at IS NULL")
    ).mappings():
        days = list(
            connection.execute(
                sa.text("SELECT * FROM days WHERE trip_id=:trip ORDER BY day_number"),
                {"trip": trip["id"]},
            ).mappings()
        )
        count = (trip["end_date"] - trip["start_date"]).days + 1
        if len(days) != count or [d["day_number"] for d in days] != list(range(1, count + 1)):
            continue
        saved_days = []
        valid = True
        for day in days:
            expected = trip["start_date"] + timedelta(days=day["day_number"] - 1)
            items = list(
                connection.execute(
                    sa.text('SELECT * FROM trip_items WHERE day_id=:day ORDER BY "order", id'),
                    {"day": day["id"]},
                ).mappings()
            )
            if not items or day["date"] is not None and day["date"] != expected:
                valid = False
                break
            saved_items = []
            for item in items:
                start, end = item["start_time"], item["end_time"]
                if (start is None) != (end is None) or start is not None and start >= end:
                    valid = False
                    break
                saved_items.append(
                    {
                        "id": str(item["id"]),
                        "type": item["type"],
                        "name": item["name"],
                        "description": item["description"],
                        "location": item["location"],
                        "start_time": start.isoformat() if start else None,
                        "end_time": end.isoformat() if end else None,
                        "order": item["order"],
                    }
                )
            saved_days.append(
                {
                    "id": str(day["id"]),
                    "day_number": day["day_number"],
                    "date": day["date"].isoformat() if day["date"] else None,
                    "cover_image": day["cover_image"],
                    "items": saved_items,
                }
            )
        if not valid:
            continue
        snapshot = {
            "id": str(trip["id"]),
            "user_id": str(trip["user_id"]),
            "conversation_id": str(trip["conversation_id"]) if trip["conversation_id"] else None,
            "destination": {
                "city": trip["city"],
                "country": trip["country"],
                "region": trip["region"],
            },
            "date_range": {
                "start_date": trip["start_date"].isoformat(),
                "end_date": trip["end_date"].isoformat(),
            },
            "preferences": {
                key: trip[key]
                for key in ("interests", "budget_level", "pace", "accommodation_type")
            },
            "created_at": trip["created_at"].isoformat(),
            "updated_at": trip["updated_at"].isoformat(),
            "days": saved_days,
        }
        # Only a matching known successful run can own this historical result.
        source = (
            connection.execute(
                sa.text(
                    "SELECT r.run_id,r.operation_id FROM planning_runs r JOIN planning_operations o ON o.operation_id=r.operation_id WHERE r.run_id=:run AND r.trip_id=:trip AND r.state='succeeded' AND o.state='succeeded' AND o.user_id=:user AND o.conversation_id IS NOT DISTINCT FROM :conversation"
                ),
                {
                    "run": trip["current_run_id"],
                    "trip": trip["id"],
                    "user": trip["user_id"],
                    "conversation": trip["conversation_id"],
                },
            )
            .mappings()
            .first()
        )
        version_id = uuid4()
        connection.execute(
            sa.text(
                "INSERT INTO itinerary_versions(id,trip_id,sequence,snapshot_schema_version,snapshot,change_kind,change_summary,operation_id,run_id,created_at) VALUES (:id,:trip,1,1,CAST(:snapshot AS json),'baseline','Historical baseline',:operation,:run,:created)"
            ),
            {
                "id": version_id,
                "trip": trip["id"],
                "snapshot": json.dumps(snapshot),
                "operation": source["operation_id"] if source else None,
                "run": source["run_id"] if source else None,
                "created": trip["updated_at"],
            },
        )
        connection.execute(
            sa.text("UPDATE trips SET current_version_id=:version WHERE id=:trip"),
            {"version": version_id, "trip": trip["id"]},
        )


def downgrade():
    op.drop_constraint("fk_trip_current_version", "trips", type_="foreignkey")
    op.drop_column("trips", "current_version_id")
    for column in ("no_change", "result_version_id", "revision"):
        op.drop_column("planning_operations", column)
    op.drop_table("itinerary_versions")
