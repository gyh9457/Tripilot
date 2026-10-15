from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlmodel import select

from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.exceptions import TripNotFoundError
from src.domain.interfaces.trip_repository import TripRepository
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.time_slot import TimeSlot
from src.infrastructure.persistence.models import DayModel, TripItemModel, TripModel, PlanningRunModel


def _utc_now() -> datetime:
    # 与 trip.py 的 _utc_now 保持一致：naive UTC，避免时区序列化坑。
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _item_to_model(item: TripItem, day_id: UUID) -> TripItemModel:
    ts = item.time_slot
    return TripItemModel(
        id=item.id,
        type=item.type,
        name=item.name,
        description=item.description,
        location=item.location,
        start_time=ts.start if ts else None,
        end_time=ts.end if ts else None,
        order=item.order,
        day_id=day_id,
    )


def _day_to_model(day: Day, trip_id: UUID) -> DayModel:
    model = DayModel(
        id=day.id,
        trip_id=trip_id,
        day_number=day.day_number,
        date=day.date,
        cover_image=day.cover_image,
    )
    model.items = [_item_to_model(i, day.id) for i in day.items]
    return model


def _trip_to_model(trip: Trip) -> TripModel:
    model = TripModel(
        id=trip.id,
        user_id=trip.user_id,
        city=trip.destination.city,
        country=trip.destination.country,
        region=trip.destination.region,
        start_date=trip.date_range.start_date,
        end_date=trip.date_range.end_date,
        interests=trip.preferences.interests,
        budget_level=trip.preferences.budget_level,
        pace=trip.preferences.pace,
        accommodation_type=trip.preferences.accommodation_type,
        status=trip.status.value,
        conversation_id=trip.conversation_id,
        deleted_at=trip.deleted_at,
        current_run_id=trip.run_id,
    )
    model.days = [_day_to_model(d, trip.id) for d in trip.days]
    return model


def _model_to_trip(model: TripModel) -> Trip:
    days = []
    for dm in sorted(model.days, key=lambda d: d.day_number):
        items = []
        for im in sorted(dm.items, key=lambda i: i.order):
            ts = (
                TimeSlot(start=im.start_time, end=im.end_time)
                if im.start_time and im.end_time
                else None
            )
            items.append(
                TripItem(
                    id=im.id,
                    type=im.type,
                    name=im.name,
                    description=im.description,
                    location=im.location,
                    time_slot=ts,
                    order=im.order,
                )
            )
        days.append(
            Day(
                id=dm.id,
                day_number=dm.day_number,
                date=dm.date,
                items=items,
                cover_image=dm.cover_image,
            )
        )
    return Trip(
        id=model.id,
        user_id=model.user_id,
        destination=Destination(model.city, model.country, model.region),
        date_range=DateRange(model.start_date, model.end_date),
        preferences=TravelPreferences(
            interests=model.interests,
            budget_level=model.budget_level,
            pace=model.pace,
            accommodation_type=model.accommodation_type,
        ),
        status=TripStatus(model.status),
        days=days,
        created_at=model.created_at,
        updated_at=model.updated_at,
        conversation_id=model.conversation_id,
        deleted_at=model.deleted_at,
        run_id=model.current_run_id,
    )


class SQLModelTripRepository(TripRepository):
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def save(self, trip: Trip) -> Trip:
        model = _trip_to_model(trip)
        await self.session.merge(model)
        await self.session.commit()
        return trip

    async def get_by_id(self, trip_id: UUID, user_id: UUID) -> Trip | None:
        result = await self.session.execute(
            select(TripModel)
            .options(
                selectinload(TripModel.days).selectinload(DayModel.items),  # type: ignore[arg-type]
            )
            .where(
                TripModel.id == trip_id,
                TripModel.user_id == user_id,
                TripModel.deleted_at.is_(None),  # type: ignore[arg-type]
            )
        )
        model = result.scalar_one_or_none()
        if model is None:
            return None
        trip = _model_to_trip(model)
        if model.current_run_id:
            run = await self.session.get(PlanningRunModel, model.current_run_id)
            trip.operation_id = run.operation_id if run else None
        return trip

    async def get_by_conversation_id(
        self, conversation_id: UUID, user_id: UUID
    ) -> Trip | None:
        # conversation-native-ui D1：创建 upsert 按会话反查非软删行程。
        result = await self.session.execute(
            select(TripModel)
            .options(
                selectinload(TripModel.days).selectinload(DayModel.items),  # type: ignore[arg-type]
            )
            .where(
                TripModel.conversation_id == conversation_id,
                TripModel.user_id == user_id,
                TripModel.deleted_at.is_(None),  # type: ignore[arg-type]
            )
        )
        model = result.scalar_one_or_none()
        if model is None:
            return None
        trip = _model_to_trip(model)
        if model.current_run_id:
            run = await self.session.get(PlanningRunModel, model.current_run_id)
            trip.operation_id = run.operation_id if run else None
        return trip

    async def list_by_user(self, user_id: UUID) -> list[Trip]:
        result = await self.session.execute(
            select(TripModel)
            .options(
                selectinload(TripModel.days).selectinload(DayModel.items),  # type: ignore[arg-type]
            )
            .where(
                TripModel.user_id == user_id,
                TripModel.deleted_at.is_(None),  # type: ignore[arg-type]
            )
        )
        return [_model_to_trip(m) for m in result.scalars().all()]

    async def update(self, trip: Trip) -> Trip:
        result = await self.session.execute(
            select(TripModel)
            .options(
                selectinload(TripModel.days).selectinload(DayModel.items),  # type: ignore[arg-type]
            )
            .where(
                TripModel.id == trip.id,
                TripModel.user_id == trip.user_id,
                TripModel.deleted_at.is_(None),  # type: ignore[arg-type]
            )
        )
        model = result.scalar_one_or_none()
        if model is None:
            raise TripNotFoundError("trip not found")

        for day in list(model.days):
            await self.session.delete(day)

        model.city = trip.destination.city
        model.country = trip.destination.country
        model.region = trip.destination.region
        model.start_date = trip.date_range.start_date
        model.end_date = trip.date_range.end_date
        model.interests = trip.preferences.interests
        model.budget_level = trip.preferences.budget_level
        model.pace = trip.preferences.pace
        model.accommodation_type = trip.preferences.accommodation_type
        model.status = trip.status.value
        model.updated_at = trip.updated_at
        model.conversation_id = trip.conversation_id
        model.days = [_day_to_model(d, trip.id) for d in trip.days]
        await self.session.commit()
        await self.session.refresh(model)
        return trip

    async def delete(self, trip_id: UUID, user_id: UUID) -> None:
        # 软删：设 deleted_at 不物理删除（trip-generation spec）。
        # 读取层 WHERE deleted_at IS NULL 自动对软删行返回 None，
        # 唯一索引 uq_trips_conversation_id 允许同会话历史软删后再创建新行程。
        result = await self.session.execute(
            select(TripModel).where(
                TripModel.id == trip_id,
                TripModel.user_id == user_id,
                TripModel.deleted_at.is_(None),  # type: ignore[arg-type]
            )
        )
        model = result.scalar_one_or_none()
        if model is None:
            raise TripNotFoundError("trip not found")
        model.deleted_at = _utc_now()
        await self.session.commit()