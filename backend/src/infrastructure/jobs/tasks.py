from uuid import UUID

from arq.worker import Worker

from src.application.use_cases.trip_use_cases import TripUseCases
from src.infrastructure.jobs.publisher import RedisStatusPublisher
from src.infrastructure.llm.planner import LiteLLMItineraryPlanner
from src.infrastructure.persistence.conversation_repository import SQLModelConversationRepository
from src.infrastructure.persistence.database import get_session_factory
from src.infrastructure.persistence.trip_repository import SQLModelTripRepository


async def generate_itinerary(ctx: Worker, trip_id: str, user_id: str) -> None:
    factory = get_session_factory()
    async with factory() as session:
        # 必须注入 conversations repo，否则 complete_generation 失败分支
        # 抛 RuntimeError("... conversations is required ...")。见 trip-generation
        # 失败回流契约：失败消息不能丢失。
        uc = TripUseCases(
            trips=SQLModelTripRepository(session),
            planner=LiteLLMItineraryPlanner(),
            events=RedisStatusPublisher(),
            conversations=SQLModelConversationRepository(session),
        )
        await uc.complete_generation(UUID(trip_id), UUID(user_id))
