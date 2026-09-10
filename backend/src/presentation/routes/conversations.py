from uuid import UUID

from fastapi import APIRouter, Depends

from src.application.use_cases.conversation_use_cases import ConversationUseCases
from src.domain.entities.conversation import MessageRole, derive_title
from src.domain.entities.user import User
from src.presentation.dependencies import (
    get_conversation_use_cases,
    get_current_user,
)
from src.presentation.schemas.conversations import (
    ConversationCreate,
    ConversationDetail,
    ConversationSummary,
    MessageCreate,
    MessageOut,
)

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.post("", response_model=ConversationSummary, status_code=201)
async def create_conversation(
    body: ConversationCreate,
    current_user: User = Depends(get_current_user),
    conversations: ConversationUseCases = Depends(get_conversation_use_cases),
) -> ConversationSummary:
    conv = await conversations.create_conversation(current_user.id, trip_id=body.trip_id)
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
    return ConversationDetail.from_domain(conv, messages, trip_id)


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
