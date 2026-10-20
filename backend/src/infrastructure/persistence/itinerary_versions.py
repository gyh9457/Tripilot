"""Immutable published snapshots; callers hold the capacity guard and Trip lock."""

from typing import Any

from src.domain.exceptions import PlanningAdmissionError
from src.domain.services.itinerary_revision import diff_snapshots, snapshot_trip
from src.infrastructure.persistence.models import ItineraryVersionModel


async def append_version(
    session, trip, current, *, kind, scope=None, operation_id=None, run_id=None
):
    parent = (
        await session.get(ItineraryVersionModel, current.current_version_id)
        if current.current_version_id
        else None
    )
    if parent is not None and parent.trip_id != current.id:
        raise PlanningAdmissionError("stale_itinerary_version", http_status=409)
    snapshot = snapshot_trip(trip)
    difference = (
        diff_snapshots(parent.snapshot, snapshot, (scope or {}).get("replacements"))
        if parent
        else {"changes": [], "derived_changes": []}
    )
    labels = {"generation": "重新规划", "manual": "手动修改", "partial": "局部修改"}
    label = labels.get(kind, "方案发布")
    if scope:
        periods = {"day": "全天", "morning": "上午", "afternoon": "下午", "evening": "晚上"}
        label = f"第{scope['day_number']}天{periods[scope['period']]}"
    summary = f"{label}：{len(difference['changes'])} 项内容变化" if parent else "首次发布完整行程"
    version = ItineraryVersionModel(
        trip_id=current.id,
        parent_version_id=parent.id if parent else None,
        sequence=parent.sequence + 1 if parent else 1,
        snapshot=snapshot,
        change_kind=kind,
        scope=scope,
        change_summary=summary,
        operation_id=operation_id,
        run_id=run_id,
    )
    session.add(version)
    await session.flush()
    current.current_version_id = version.id
    trip.current_version_id = version.id
    trip.published_run_id = run_id
    return version


def version_dict(version) -> dict[str, Any]:
    return {
        key: str(value)
        if key in {"id", "trip_id", "parent_version_id", "operation_id", "run_id"}
        and value is not None
        else value.isoformat()
        if key == "created_at" and value is not None
        else value
        for key in (
            "id",
            "trip_id",
            "parent_version_id",
            "sequence",
            "snapshot_schema_version",
            "snapshot",
            "change_kind",
            "scope",
            "change_summary",
            "operation_id",
            "run_id",
            "created_at",
        )
        for value in (getattr(version, key),)
    }
