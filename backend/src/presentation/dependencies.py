import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable
from typing import Annotated

import redis.asyncio as aioredis
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.exc import SQLAlchemyError

from src.application.model_actor import model_actor
from src.application.use_cases.planning_operation_use_cases import PlanningOperationUseCases
from src.infrastructure.persistence.planning_operations import SQLPlanningOperations
from src.infrastructure.persistence.planning_reads import SQLPlanningReads
from src.infrastructure.runtime_resources import get_business_redis
from src.application.use_cases.auth_use_cases import AuthUseCases
from src.application.use_cases.conversation_turn_use_case import SubmitConversationTurnUseCase
from src.application.use_cases.conversation_use_cases import ConversationUseCases
from src.application.use_cases.requirement_use_cases import ParseRequirementUseCase
from src.application.use_cases.trip_use_cases import TripUseCases
from src.domain.entities.user import User
from src.domain.exceptions import InvalidCredentialsError, PlanningAdmissionError
from src.domain.interfaces.auth import PasswordHasher, TokenService
from src.domain.interfaces.conversation_repository import ConversationRepository
from src.domain.interfaces.email import EmailSender
from src.domain.interfaces.job_queue import JobQueue
from src.domain.interfaces.status_publisher import StatusPublisher
from src.domain.interfaces.trip_repository import TripRepository
from src.domain.interfaces.user_repository import UserRepository
from src.infrastructure.auth.jwt import JWTTokenService
from src.infrastructure.auth.password import BcryptPasswordHasher
from src.infrastructure.config import settings
from src.infrastructure.email.console_email import ConsoleEmailSender
from src.infrastructure.jobs.progress import RedisGenerationProgress
from src.infrastructure.jobs.publisher import RedisStatusPublisher
from src.infrastructure.jobs.queue import ArqJobQueue
from src.infrastructure.llm.planner import LiteLLMItineraryPlanner
from src.infrastructure.llm.requirement_parser import LLMRequirementExtractor
from src.infrastructure.persistence.conversation_repository import SQLModelConversationRepository
from src.infrastructure.persistence.database import get_session, get_session_factory, bounded_session
from src.infrastructure.persistence.trip_repository import SQLModelTripRepository
from src.infrastructure.persistence.user_repository import SQLModelUserRepository
from src.infrastructure.rate_limits import RedisRateLimiter, rate_key


def get_trip_repository(session: AsyncSession = Depends(get_session)) -> TripRepository:
    return SQLModelTripRepository(session)


def get_conversation_repository(
    session: AsyncSession = Depends(get_session),
) -> ConversationRepository:
    return SQLModelConversationRepository(session)


def get_user_repository(session: AsyncSession = Depends(get_session)) -> UserRepository:
    return SQLModelUserRepository(session)


def get_password_hasher() -> PasswordHasher:
    return BcryptPasswordHasher()


def get_token_service() -> TokenService:
    return JWTTokenService()


def get_email_sender() -> EmailSender:
    return ConsoleEmailSender()


def get_auth_use_cases(
    user_repo: UserRepository = Depends(get_user_repository),
    hasher: PasswordHasher = Depends(get_password_hasher),
    tokens: TokenService = Depends(get_token_service),
    email_sender: EmailSender = Depends(get_email_sender),
) -> AuthUseCases:
    return AuthUseCases(
        users=user_repo,
        password_hasher=hasher,
        token_service=tokens,
        email_sender=email_sender,
    )


def get_stream_session_check(
    request: Request,
    auth: AuthUseCases = Depends(get_auth_use_cases),
    factory: async_sessionmaker[AsyncSession] = Depends(get_session_factory),
) -> Callable[[], Awaitable[User]]:
    """Each SSE revalidation uses its own short session and injected auth services."""
    async def check() -> User:
        async with bounded_session(factory) as session:
            independent_auth = AuthUseCases(
                SQLModelUserRepository(session), auth.password_hasher,
                auth.token_service, auth.email_sender,
            )
            return await independent_auth.get_user_from_token(request.cookies["access_token"])
    return check


def get_redis() -> aioredis.Redis:
    return get_business_redis()


def get_job_queue() -> JobQueue:
    return ArqJobQueue(RedisGenerationProgress())


def get_status_publisher(redis: aioredis.Redis = Depends(get_redis)) -> StatusPublisher:
    return RedisStatusPublisher(redis)


def get_planning_operation_use_cases(
    factory=Depends(get_session_factory), queue: JobQueue = Depends(get_job_queue),
) -> PlanningOperationUseCases:
    from src.infrastructure.llm.knowledge import KnowledgeExplainer
    return PlanningOperationUseCases(SQLPlanningOperations(factory), SQLPlanningReads(factory),
        LLMRequirementExtractor(), queue, parse_timeout_seconds=settings.planning_parse_timeout_seconds, events=RedisStatusPublisher(), knowledge_explainer=KnowledgeExplainer())


def get_trip_use_cases(
    trip_repo: TripRepository = Depends(get_trip_repository),
    conversations: ConversationRepository = Depends(get_conversation_repository),
    queue: JobQueue = Depends(get_job_queue),
    events: StatusPublisher = Depends(get_status_publisher),
    planning: PlanningOperationUseCases = Depends(get_planning_operation_use_cases),
) -> TripUseCases:
    return TripUseCases(
        trips=trip_repo,
        planner=LiteLLMItineraryPlanner(),
        queue=queue,
        events=events,
        conversations=conversations,
        planning=planning,
    )


def get_conversation_use_cases(
    planning=Depends(get_planning_operation_use_cases),
    conversations: ConversationRepository = Depends(get_conversation_repository),
    trips: TripRepository = Depends(get_trip_repository),
) -> ConversationUseCases:
    return ConversationUseCases(conversations=conversations, trips=trips, operations=planning.operations)


def get_requirement_use_cases(planning=Depends(get_planning_operation_use_cases)) -> ParseRequirementUseCase:
    return ParseRequirementUseCase(extractor=LLMRequirementExtractor(), planning=planning)


def get_conversation_turn_use_case(
    conversations: ConversationRepository = Depends(get_conversation_repository),
    trips: TripRepository = Depends(get_trip_repository),
    generation: TripUseCases = Depends(get_trip_use_cases),
    planning: PlanningOperationUseCases = Depends(get_planning_operation_use_cases),
) -> SubmitConversationTurnUseCase:
    return SubmitConversationTurnUseCase(conversations, trips, LLMRequirementExtractor(), generation, planning=planning)


async def get_current_user(
    request: Request,
    auth: AuthUseCases = Depends(get_auth_use_cases),
) -> User:
    token = request.cookies.get("access_token")
    if not token:
        raise InvalidCredentialsError("未登录")
    try:
        async with asyncio.timeout(settings.database_pool_timeout_seconds):
            user = await auth.get_user_from_token(token)
            session = getattr(auth.users, "session", None)
            if isinstance(session, AsyncSession):
                await session.rollback()
        return user
    except (SQLAlchemyError, OSError, TimeoutError) as exc:
        raise PlanningAdmissionError("admission_unavailable") from exc


def get_rate_limiter(redis=Depends(get_redis)) -> RedisRateLimiter:
    return RedisRateLimiter(redis)


async def get_paid_user(
    request: Request,
    user: User = Depends(get_current_user),
    limiter: RedisRateLimiter = Depends(get_rate_limiter),
) -> AsyncGenerator[User]:
    ip = request.client.host if request.client else "unknown"
    await limiter.check([
        (rate_key("paid-user", str(user.id)), settings.paid_user_per_minute),
        (rate_key("paid-ip", ip), settings.paid_ip_per_minute),
    ])
    with model_actor(user.id):
        yield user


def get_planning_activity_use_cases():
    from src.application.use_cases.planning_activity_use_cases import PlanningActivityUseCases
    from src.infrastructure.persistence.planning_activity import SQLPlanningActivity
    return PlanningActivityUseCases(SQLPlanningActivity())


def get_evaluation_access(user: Annotated[User, Depends(get_current_user)]) -> bool:
    from uuid import UUID
    try:
        allowed = {UUID(value.strip()) for value in
                   settings.knowledge_eval_admin_user_ids.split(',') if value.strip()}
    except ValueError:
        return False
    return user.id in allowed


def require_evaluation_admin(
    user: Annotated[User, Depends(get_current_user)],
    allowed: Annotated[bool, Depends(get_evaluation_access)],
) -> User:
    from fastapi import HTTPException
    if not allowed:
        raise HTTPException(status_code=403, detail='Evaluation access denied')
    return user


def get_evaluation_use_cases():
    from src.application.use_cases.knowledge_evaluation_use_cases import KnowledgeEvaluationUseCases
    from src.infrastructure.evaluations.repository import FileKnowledgeEvaluationRepository
    return KnowledgeEvaluationUseCases(
        FileKnowledgeEvaluationRepository(settings.knowledge_eval_report_dir))
