from uuid import UUID

from fastapi import APIRouter, Depends, Response, Header, Query

from src.application.use_cases.conversation_turn_use_case import SubmitConversationTurnUseCase
from src.application.use_cases.conversation_use_cases import ConversationUseCases
from src.domain.entities.conversation import MessageRole, derive_title
from src.domain.entities.user import User
from src.presentation.dependencies import (
    get_conversation_turn_use_case,
    get_conversation_use_cases,
    get_current_user,
    get_planning_activity_use_cases,
    get_paid_user,
)
from src.presentation.schemas.conversations import (
    ConversationCreate,
    ConversationDetail,
    ConversationRename,
    ConversationSummary,
    MessageCreate,
    MessageOut,
    TurnRequest,
    TurnResponse,
)
from src.presentation.schemas.trips import ParsedRequirementOut, TripOut

from src.presentation.schemas.planning_activity import PlanningRunsPage

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.post("/{conversation_id}/turns", response_model=TurnResponse)
async def submit_turn(
    conversation_id: UUID,
    body: TurnRequest,
    current_user: User = Depends(get_paid_user),
    turns: SubmitConversationTurnUseCase = Depends(get_conversation_turn_use_case),
) -> TurnResponse:
    result = await turns.submit(conversation_id, current_user.id, body.message_id, body.text)
    return TurnResponse(
        parsed=ParsedRequirementOut.from_domain(result.parsed),
        user_message=MessageOut.from_domain(result.user_message),
        assistant_message=MessageOut.from_domain(result.assistant_message),
        trip=TripOut.from_domain(result.trip) if result.trip else None,
        revision=result.revision,
    )


@router.post("/{conversation_id}/generation/retry", response_model=TripOut)
async def retry_generation(
    conversation_id: UUID,
    idempotency_key: UUID = Header(alias="Idempotency-Key"),
    source_run_id: UUID | None = Query(default=None),
    current_user: User = Depends(get_paid_user),
    turns: SubmitConversationTurnUseCase = Depends(get_conversation_turn_use_case),
) -> TripOut:
    if source_run_id is not None:
        trip = await turns.retry_generation(conversation_id, current_user.id, idempotency_key, source_run_id=source_run_id)
    else:
        trip = await turns.retry_generation(conversation_id, current_user.id, idempotency_key)
    return TripOut.from_domain(trip)


@router.post("", response_model=ConversationSummary, status_code=201)
async def create_conversation(
    body: ConversationCreate,
    current_user: User = Depends(get_current_user),
    conversations: ConversationUseCases = Depends(get_conversation_use_cases),
) -> ConversationSummary:
    conv = await conversations.create_conversation(
        current_user.id, trip_id=body.trip_id,
        client_conversation_id=body.client_conversation_id,
    )
    if body.client_conversation_id is not None:
        _, messages, _ = await conversations.get_conversation(conv.id, current_user.id)
        return ConversationSummary.from_domain(
            conv, conv.title or derive_title(next(
                (m.content for m in messages if m.role == MessageRole.USER), None
            )),
            has_user_message=any(m.role == MessageRole.USER for m in messages),
        )
    return ConversationSummary.from_domain(conv, derive_title(None))


@router.get("", response_model=list[ConversationSummary])
async def list_conversations(
    current_user: User = Depends(get_current_user),
    conversations: ConversationUseCases = Depends(get_conversation_use_cases),
) -> list[ConversationSummary]:
    items = await conversations.list_conversations(current_user.id)
    return [
        ConversationSummary.from_domain(
            item.conversation,
            item.title,
            trip_id=item.trip_id,
            trip_status=item.trip_status,
            has_user_message=item.has_user_message,
        )
        for item in items
    ]


@router.get("/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    conversations: ConversationUseCases = Depends(get_conversation_use_cases),
) -> ConversationDetail:
    conv, messages, trip_id = await conversations.get_conversation(
        conversation_id, current_user.id
    )
    detail = ConversationDetail.from_domain(conv, messages, trip_id)
    detail.active_operation_id = await conversations.active_operation_id(conversation_id, current_user.id)
    return detail


@router.post("/{conversation_id}/messages", response_model=MessageOut, status_code=201)
async def append_message(
    conversation_id: UUID,
    body: MessageCreate,
    current_user: User = Depends(get_current_user),
    conversations: ConversationUseCases = Depends(get_conversation_use_cases),
) -> MessageOut:
    # 纯记录：端点只持久化消息，不调用 /trips/parse、不触发行程生成（design D3）。
    message = await conversations.append_message(
        conversation_id, current_user.id, MessageRole(body.role), body.content
    )
    return MessageOut.from_domain(message)


@router.patch("/{conversation_id}", response_model=ConversationSummary)
async def rename_conversation(
    conversation_id: UUID,
    body: ConversationRename,
    current_user: User = Depends(get_current_user),
    conversations: ConversationUseCases = Depends(get_conversation_use_cases),
) -> ConversationSummary:
    # 重命名 = 显式标题覆盖（design D2）。返回最新会话摘要（标题已覆盖，无需派生）。
    conv = await conversations.rename_conversation(
        conversation_id, current_user.id, body.title
    )
    # 用已落库的覆盖值（str）；conv.title 字段声明为 str | None，类型上取 body.title 更准确。
    _, messages, _ = await conversations.get_conversation(conversation_id, current_user.id)
    return ConversationSummary.from_domain(
        conv, body.title, has_user_message=any(m.role == MessageRole.USER for m in messages)
    )


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    conversations: ConversationUseCases = Depends(get_conversation_use_cases),
) -> Response:
    # 软删（design D3）；越权/不存在由 use case 抛 ConversationNotFoundError → 404。
    await conversations.delete_conversation(conversation_id, current_user.id)
    return Response(status_code=204)


@router.get("/{conversation_id}/planning-runs", response_model=PlanningRunsPage)
async def get_planning_runs(
    conversation_id: UUID,
    before: str | None = Query(default=None, max_length=512),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    activities = Depends(get_planning_activity_use_cases),
):
    return await activities.runs(conversation_id,current_user.id,before=before,limit=limit)
