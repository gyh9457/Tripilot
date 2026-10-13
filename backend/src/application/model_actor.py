from contextlib import contextmanager
from contextvars import ContextVar
from uuid import UUID

from src.domain.exceptions import ModelActorRequiredError

_actor: ContextVar[UUID | None] = ContextVar("model_actor", default=None)


@contextmanager
def model_actor(user_id: UUID | None):
    token = _actor.set(user_id)
    try:
        yield
    finally:
        _actor.reset(token)


def current_model_actor() -> UUID:
    actor = _actor.get()
    if actor is None:
        raise ModelActorRequiredError("请登录后使用模型。")
    return actor
