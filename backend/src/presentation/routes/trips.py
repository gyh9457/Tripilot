from datetime import date, time
from uuid import UUID

from fastapi import APIRouter, Depends

from src.application.use_cases.trip_use_cases import TripUseCases
from src.domain.entities.trip import Day, TripItem, TripStatus
from src.domain.entities.user import User
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.time_slot import TimeSlot
from src.presentation.dependencies import get_current_user, get_trip_use_cases
from src.presentation.schemas.trips import (
    CreateTripRequest,
    DayOut,
    TripOut,
    UpdateTripRequest,
)

router = APIRouter(prefix="/trips", tags=["trips"])


def _day_from_out(d: DayOut) -> Day:
    items = [
        TripItem(
            type=it.type,
            name=it.name,
            description=it.description,
            location=it.location,
            time_slot=TimeSlot(start=it.start_time, end=it.end_time)
            if it.start_time and it.end_time
            else None,
            order=it.order,
        )
        for it in d.items
    ]
    return Day(day_number=d.day_number, date=d.date, items=items)


@router.post("", response_model=TripOut, status_code=201)
async def create_trip(
    body: CreateTripRequest,
    current_user: User = Depends(get_current_user),
    trips: TripUseCases = Depends(get_trip_use_cases),
) -> TripOut:
    trip = await trips.create_trip(
        current_user.id,
        Destination(
            city=body.destination.city,
            country=body.destination.country,
            region=body.destination.region,
        ),
        DateRange(
            start_date=body.date_range.start_date,
            end_date=body.date_range.end_date,
        ),
        TravelPreferences(**body.preferences.model_dump()),
    )
    return TripOut.from_domain(trip)


@router.get("", response_model=list[TripOut])
async def list_trips(
    current_user: User = Depends(get_current_user),
    trips: TripUseCases = Depends(get_trip_use_cases),
) -> list[TripOut]:
    return [TripOut.from_domain(t) for t in await trips.list_trips(current_user.id)]


@router.get("/{trip_id}", response_model=TripOut)
async def get_trip(
    trip_id: UUID,
    current_user: User = Depends(get_current_user),
    trips: TripUseCases = Depends(get_trip_use_cases),
) -> TripOut:
    trip = await trips.get_trip(trip_id, current_user.id)
    return TripOut.from_domain(trip)


@router.patch("/{trip_id}", response_model=TripOut)
async def update_trip(
    trip_id: UUID,
    body: UpdateTripRequest,
    current_user: User = Depends(get_current_user),
    trips: TripUseCases = Depends(get_trip_use_cases),
) -> TripOut:
    trip = await trips.get_trip(trip_id, current_user.id)
    if body.status is not None:
        trip.status = TripStatus(body.status)
    if body.days is not None:
        trip.days = [_day_from_out(d) for d in body.days]
    updated = await trips.update_trip(trip)
    return TripOut.from_domain(updated)


@router.delete("/{trip_id}", status_code=204)
async def delete_trip(
    trip_id: UUID,
    current_user: User = Depends(get_current_user),
    trips: TripUseCases = Depends(get_trip_use_cases),
) -> None:
    await trips.delete_trip(trip_id, current_user.id)