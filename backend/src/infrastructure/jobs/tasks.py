from uuid import UUID

from arq.worker import Worker
from opentelemetry import trace
from opentelemetry.trace import SpanKind, Status, StatusCode

from src.application.model_actor import model_actor
from src.application.use_cases.trip_use_cases import TripUseCases
from src.domain.value_objects.planning_context import PlanningContext
from src.infrastructure.jobs.progress import RedisGenerationProgress
from src.infrastructure.jobs.publisher import RedisStatusPublisher
from src.infrastructure.llm.planner import LiteLLMItineraryPlanner
from src.infrastructure.observability.tracing import TRIP_ID, extract_trace_context
from src.infrastructure.persistence.conversation_repository import SQLModelConversationRepository
from src.infrastructure.persistence.database import get_session_factory
from src.infrastructure.persistence.trip_repository import SQLModelTripRepository

tracer = trace.get_tracer(__name__)


async def generate_itinerary(
    ctx: Worker,
    trip_id: str,
    user_id: str,
    trace_carrier: dict[str, str] | None = None,
    context: PlanningContext | None = None,
    run_id: str | None = None,
) -> None:
    parent = extract_trace_context(trace_carrier)
    with model_actor(UUID(user_id)), tracer.start_as_current_span(
        "process generate_itinerary",
        context=parent,
        kind=SpanKind.CONSUMER,
        record_exception=False,
        attributes={
            "messaging.system": "redis",
            "messaging.destination.name": "arq:queue",
            "messaging.operation.type": "process",
            TRIP_ID: trip_id,
        },
    ) as span:
        try:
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
                    progress=RedisGenerationProgress(),
                )
                await uc.complete_generation(UUID(trip_id), UUID(user_id), context,
                                             run_id=UUID(run_id) if run_id else None)
        except Exception:
            span.set_attribute("error.type", "internal")
            span.set_status(Status(StatusCode.ERROR))
            raise
