from typing import cast
from uuid import uuid4

import pytest

from src.application.use_cases.conversation_use_cases import ConversationUseCases
from src.domain.entities.conversation import Conversation
from src.domain.exceptions import ConversationNotFoundError
from src.domain.interfaces.conversation_repository import ConversationRepository
from src.domain.interfaces.trip_repository import TripRepository


class MemoryConversations:
    def __init__(self):
        self.items: dict = {}

    async def create(self, conv):
        self.items[conv.id] = conv
        return conv

    async def create_once(self, conv):
        existing = self.items.get(conv.id)
        if existing is not None:
            return existing if existing.user_id == conv.user_id else None
        self.items[conv.id] = conv
        return conv


class NoTrips:
    async def get_by_id(self, _trip_id, _user_id):
        return None


async def test_create_with_client_id_reuses_one_conversation():
    repo = MemoryConversations()
    uc = ConversationUseCases(cast(ConversationRepository, repo), cast(TripRepository, NoTrips()))
    user_id, client_id = uuid4(), uuid4()
    first = await uc.create_conversation(user_id, client_conversation_id=client_id)
    second = await uc.create_conversation(user_id, client_conversation_id=client_id)
    assert first.id == second.id == client_id
    assert len(repo.items) == 1


async def test_create_with_client_id_cannot_return_other_users_conversation():
    repo = MemoryConversations()
    client_id = uuid4()
    repo.items[client_id] = Conversation(user_id=uuid4(), id=client_id)
    with pytest.raises(ConversationNotFoundError):
        await ConversationUseCases(
            cast(ConversationRepository, repo), cast(TripRepository, NoTrips())
        ).create_conversation(
            uuid4(), client_conversation_id=client_id
        )
