from uuid import uuid4

from src.domain.entities.conversation import Conversation
from src.presentation.schemas.conversations import ConversationSummary


def test_conversation_summary_exposes_message_presence():
    conv = Conversation(user_id=uuid4())
    empty = ConversationSummary.from_domain(conv, "东京之旅", has_user_message=False)
    populated = ConversationSummary.from_domain(conv, "新对话", has_user_message=True)
    assert empty.model_dump()["has_user_message"] is False
    assert populated.model_dump()["has_user_message"] is True
