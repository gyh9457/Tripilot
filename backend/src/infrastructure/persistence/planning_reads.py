"""Planning context reads finish before external calls and SSE waits."""
from sqlmodel import col
from src.infrastructure.persistence.conversation_repository import SQLModelConversationRepository
from src.infrastructure.persistence.database import bounded_session, get_session_factory
from src.infrastructure.persistence.trip_repository import SQLModelTripRepository


class SQLPlanningReads:
    def __init__(self, factory=None):
        self.factory = factory or get_session_factory()

    async def context(self, conversation_id, user_id):
        async with bounded_session(self.factory) as session:
            owned = await SQLModelConversationRepository(session).get_with_messages(conversation_id, user_id)
            trip = await SQLModelTripRepository(session).get_by_conversation_id(conversation_id, user_id)
            return owned, trip

    async def trip(self, trip_id, user_id):
        async with bounded_session(self.factory) as session:
            return await SQLModelTripRepository(session).get_by_id(trip_id, user_id)

    async def version(self, trip_id, user_id, version_id):
        from sqlalchemy.exc import SQLAlchemyError
        from src.domain.exceptions import PlanningAdmissionError
        from src.infrastructure.persistence.models import ItineraryVersionModel
        from src.infrastructure.persistence.itinerary_versions import version_dict
        try:
            async with bounded_session(self.factory) as session:
                trip = await SQLModelTripRepository(session).get_by_id(trip_id, user_id)
                version = await session.get(ItineraryVersionModel, version_id)
                if trip is None or version is None or version.trip_id != trip_id:
                    raise PlanningAdmissionError('operation_not_found')
                return version_dict(version)
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            raise PlanningAdmissionError('admission_unavailable') from exc

    async def version_diff(self, trip_id, user_id, version_id):
        from src.domain.services.itinerary_revision import diff_snapshots
        from uuid import UUID
        version = await self.version(trip_id, user_id, version_id)
        parent = await self.version(trip_id, user_id, UUID(version['parent_version_id'])) if version['parent_version_id'] else None
        scope = version['scope']
        difference = diff_snapshots(parent['snapshot'], version['snapshot'], (scope or {}).get('replacements')) if parent else {'changes': [], 'derived_changes': []}
        for change in difference['changes']:
            change['period'] = (scope or {}).get('period')
        return {'from_version_id': version['parent_version_id'], 'to_version_id': version['id'],
                'scope': scope, 'baseline': parent is None, **difference}

    async def pending_revision(self, conversation_id, user_id):
        from sqlalchemy import select
        from src.infrastructure.persistence.models import PlanningOperationModel
        from src.domain.interfaces.planning_operations import TERMINAL_STATES
        async with bounded_session(self.factory) as session:
            if await SQLModelConversationRepository(session).get_with_messages(conversation_id, user_id) is None:
                from src.domain.exceptions import PlanningAdmissionError
                raise PlanningAdmissionError("operation_not_found")
            latest = await session.scalar(select(PlanningOperationModel).where(
                col(PlanningOperationModel.conversation_id) == conversation_id,
                col(PlanningOperationModel.user_id) == user_id,
                col(PlanningOperationModel.state).in_(TERMINAL_STATES),
                col(PlanningOperationModel.response).is_not(None),
            ).order_by(col(PlanningOperationModel.created_at).desc()).limit(1))
            revision = (latest.response or {}).get('revision') if latest else None
            return revision if revision and revision.get('state') == 'clarification' else None

    async def failed_revision(self, conversation_id, user_id, source_run_id=None):
        from sqlalchemy import select
        from src.domain.exceptions import PlanningAdmissionError
        from src.infrastructure.persistence.models import PlanningOperationModel, PlanningRunModel, TripModel
        async with bounded_session(self.factory) as session:
            if await SQLModelConversationRepository(session).get_with_messages(conversation_id, user_id) is None:
                from src.domain.exceptions import PlanningAdmissionError
                raise PlanningAdmissionError("operation_not_found")
            query = select(PlanningOperationModel).join(PlanningRunModel, col(PlanningRunModel.operation_id) == PlanningOperationModel.operation_id).join(TripModel, col(TripModel.id) == PlanningRunModel.trip_id).where(
                col(TripModel.id) == PlanningOperationModel.trip_id, col(TripModel.user_id) == user_id,
                col(TripModel.conversation_id) == conversation_id, col(TripModel.deleted_at).is_(None),
                col(PlanningOperationModel.conversation_id) == conversation_id,
                col(PlanningOperationModel.user_id) == user_id,
                col(PlanningRunModel.state).in_(('failed', 'timed_out', 'interrupted')))
            if source_run_id:
                query = query.where(col(PlanningRunModel.run_id) == source_run_id)
            rows = (await session.execute(query.order_by(col(PlanningOperationModel.created_at).desc()))).scalars().all()
            for op in rows:
                if (op.revision or {}).get('mode') == 'partial':
                    return op.revision
            if source_run_id:
                raise PlanningAdmissionError('operation_not_found')
            return None
