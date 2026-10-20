from datetime import date
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.application.use_cases.trip_use_cases import TripUseCases
from src.domain.entities.trip import Trip, TripStatus
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination


@pytest.mark.asyncio
async def test_version_reads_preserve_authenticated_user_and_version_identity():
    trip_id, owner, version_id = uuid4(), uuid4(), uuid4()
    planning = AsyncMock()
    planning.reads.version.return_value = {"id": str(version_id), "snapshot": {"days": []}}
    planning.reads.version_diff.return_value = {
        "from_version_id": str(uuid4()),
        "to_version_id": str(version_id),
        "changes": [],
    }
    use_case = TripUseCases(AsyncMock(), AsyncMock(), planning=planning)
    assert (await use_case.get_version(trip_id, owner, version_id))["id"] == str(version_id)
    assert (await use_case.get_version_diff(trip_id, owner, version_id))["to_version_id"] == str(
        version_id
    )
    planning.reads.version.assert_awaited_once_with(trip_id, owner, version_id)
    planning.reads.version_diff.assert_awaited_once_with(trip_id, owner, version_id)


@pytest.mark.asyncio
async def test_manual_update_uses_atomic_publication_with_baseline():
    owner, baseline = uuid4(), uuid4()
    trip = Trip(
        owner,
        Destination("厦门", "中国"),
        DateRange(date(2099, 5, 1), date(2099, 5, 2)),
        status=TripStatus.GENERATED,
    )
    repo = AsyncMock()
    repo.publish_manual.return_value = trip
    use_case = TripUseCases(repo, AsyncMock())
    assert await use_case.update_trip(trip, baseline_version_id=baseline) is trip
    repo.publish_manual.assert_awaited_once_with(trip, baseline)
    repo.update.assert_not_awaited()
