from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload
from sqlmodel import col, select

from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.exceptions import TripNotFoundError, PlanningAdmissionError
from src.domain.interfaces.trip_repository import TripRepository
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.time_slot import TimeSlot
from src.infrastructure.persistence.models import DayModel, TripItemModel, TripModel, PlanningRunModel, PlanningOperationModel, ItineraryVersionModel, ConversationModel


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
        knowledge_evidence=item.knowledge_evidence,
        knowledge_unknowns=item.knowledge_unknowns,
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
        current_version_id=trip.current_version_id,
        created_at=trip.created_at,
        updated_at=trip.updated_at,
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
                    knowledge_evidence=im.knowledge_evidence or [],
                    knowledge_unknowns=im.knowledge_unknowns or [],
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
        current_version_id=model.current_version_id,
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
                col(TripModel.deleted_at).is_(None),  # type: ignore[arg-type]
                (col(TripModel.conversation_id).is_(None) | col(TripModel.conversation_id).in_(select(ConversationModel.id).where(ConversationModel.user_id == user_id, col(ConversationModel.deleted_at).is_(None)))),
            )
        )
        model = result.scalar_one_or_none()
        if model is None:
            return None
        trip = _model_to_trip(model)
        if model.current_run_id:
            run = await self.session.get(PlanningRunModel, model.current_run_id)
            trip.operation_id = run.operation_id if run else None
            op = await self.session.get(PlanningOperationModel, run.operation_id) if run else None
            trip.revision = op.revision if op else None
        if model.current_version_id:
            version = await self.session.get(ItineraryVersionModel, model.current_version_id)
            trip.published_run_id = version.run_id if version and version.trip_id == model.id else None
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
                col(TripModel.deleted_at).is_(None),  # type: ignore[arg-type]
                (col(TripModel.conversation_id).is_(None) | col(TripModel.conversation_id).in_(select(ConversationModel.id).where(ConversationModel.user_id == user_id, col(ConversationModel.deleted_at).is_(None)))),
            )
        )
        model = result.scalar_one_or_none()
        if model is None:
            return None
        trip = _model_to_trip(model)
        if model.current_run_id:
            run = await self.session.get(PlanningRunModel, model.current_run_id)
            trip.operation_id = run.operation_id if run else None
            op = await self.session.get(PlanningOperationModel, run.operation_id) if run else None
            trip.revision = op.revision if op else None
        if model.current_version_id:
            version = await self.session.get(ItineraryVersionModel, model.current_version_id)
            trip.published_run_id = version.run_id if version and version.trip_id == model.id else None
        return trip

    async def list_by_user(self, user_id: UUID) -> list[Trip]:
        result = await self.session.execute(
            select(TripModel)
            .options(
                selectinload(TripModel.days).selectinload(DayModel.items),  # type: ignore[arg-type]
            )
            .where(
                TripModel.user_id == user_id,
                col(TripModel.deleted_at).is_(None),  # type: ignore[arg-type]
                (col(TripModel.conversation_id).is_(None) | col(TripModel.conversation_id).in_(select(ConversationModel.id).where(ConversationModel.user_id == user_id, col(ConversationModel.deleted_at).is_(None)))),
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
                col(TripModel.deleted_at).is_(None),  # type: ignore[arg-type]
                (col(TripModel.conversation_id).is_(None) | col(TripModel.conversation_id).in_(select(ConversationModel.id).where(ConversationModel.user_id == trip.user_id, col(ConversationModel.deleted_at).is_(None)))),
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

    async def publish_manual(self, trip: Trip, baseline_version_id: UUID) -> Trip:
        from src.domain.interfaces.planning_operations import ACTIVE_STATES
        from src.infrastructure.persistence.itinerary_versions import append_version
        from src.infrastructure.persistence.planning_operations import SQLPlanningOperations
        # Use exactly the generation lock order even when the repository session
        # already performed request reads.
        if self.session.in_transaction():
            await self.session.rollback()
        factory = async_sessionmaker(self.session.bind, expire_on_commit=False)
        async with SQLPlanningOperations(factory).transaction() as session:
            current = await session.get(TripModel, trip.id, with_for_update=True)
            conversation = await session.get(ConversationModel, current.conversation_id) if current and current.conversation_id else None
            if (current is None or current.user_id != trip.user_id or current.deleted_at is not None
                    or conversation is None or conversation.user_id != trip.user_id or conversation.deleted_at is not None):
                raise TripNotFoundError('trip not found')
            active = await session.scalar(select(PlanningOperationModel).where(
                (PlanningOperationModel.trip_id == trip.id) | (PlanningOperationModel.conversation_id == current.conversation_id), col(PlanningOperationModel.state).in_(ACTIVE_STATES)))
            if active:
                raise PlanningAdmissionError('generation_in_progress', operation_id=active.operation_id, run_id=active.run_id)
            if current.current_version_id != baseline_version_id:
                raise PlanningAdmissionError('stale_itinerary_version', http_status=409)
            if current.current_version_id is not None and trip.status != TripStatus.GENERATED:
                raise PlanningAdmissionError('invalid_trip_status', '已发布行程不能降为规划中。', http_status=422)
            from src.domain.services.itinerary_revision import snapshot_trip
            parent = await session.get(ItineraryVersionModel, baseline_version_id)
            candidate = snapshot_trip(trip)
            if parent is not None and all(candidate.get(key) == value for key, value in parent.snapshot.items() if key != 'updated_at'):
                trip.current_version_id = baseline_version_id
                return trip
            trip.run_id = current.current_run_id
            trip.updated_at = _utc_now()
            # Merge stable IDs rather than deleting and re-inserting referenced days.
            trip.current_version_id = current.current_version_id
            model = await session.merge(_trip_to_model(trip))
            await append_version(session, trip, model, kind='manual')
        return trip

    async def delete(self, trip_id: UUID, user_id: UUID) -> None:
        # 软删：设 deleted_at 不物理删除（trip-generation spec）。
        # 读取层 WHERE deleted_at IS NULL 自动对软删行返回 None，
        # 唯一索引 uq_trips_conversation_id 允许同会话历史软删后再创建新行程。
        result = await self.session.execute(
            select(TripModel).where(
                TripModel.id == trip_id,
                TripModel.user_id == user_id,
                col(TripModel.deleted_at).is_(None),  # type: ignore[arg-type]
                (col(TripModel.conversation_id).is_(None) | col(TripModel.conversation_id).in_(select(ConversationModel.id).where(ConversationModel.user_id == user_id, col(ConversationModel.deleted_at).is_(None)))),
            )
        )
        model = result.scalar_one_or_none()
        if model is None:
            raise TripNotFoundError("trip not found")
        model.deleted_at = _utc_now()
        await self.session.commit()