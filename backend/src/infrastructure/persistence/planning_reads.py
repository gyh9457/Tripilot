"""Planning context reads finish before external calls and SSE waits."""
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
