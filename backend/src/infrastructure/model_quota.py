from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlmodel import select

from src.domain.exceptions import (
    ModelAccountInactiveError,
    ModelAdmissionError,
    ModelQuotaExceededError,
    ModelQuotaUnavailableError,
)
from src.infrastructure.config import settings
from src.infrastructure.persistence.database import get_session_factory, bounded_session
from src.infrastructure.persistence.models import ModelQuotaModel, UserModel


def _utc_now() -> datetime:
    return datetime.now(UTC)


class ModelQuota:
    def __init__(self, factory: async_sessionmaker[AsyncSession], *, user_limit: int,
                 global_limit: int, clock: Callable[[], datetime] = _utc_now):
        self.factory = factory
        self.user_limit = user_limit
        self.global_limit = global_limit
        self.clock = clock

    async def consume(self, user_id: UUID) -> None:
        try:
            async with bounded_session(self.factory) as session, session.begin():
                # Disabling the account updates this same row. Admission and disable
                # serialize here; the supplier is called only after this txn commits.
                user = (await session.execute(select(UserModel).where(UserModel.id == user_id).with_for_update())).scalar_one_or_none()
                if user is None or not user.is_active:
                    raise ModelAccountInactiveError("账号不可用，请联系管理员。")
                now = self.clock().astimezone(UTC)
                day = now.date()
                counters = []
                for scope, limit in [("global", self.global_limit), (str(user_id), self.user_limit)]:
                    await session.execute(insert(ModelQuotaModel).values(day=day, scope=scope, used=0).on_conflict_do_nothing())
                    row = (await session.execute(select(ModelQuotaModel).where(ModelQuotaModel.day == day, ModelQuotaModel.scope == scope).with_for_update())).scalar_one()
                    if row.used >= limit:
                        reset = datetime.combine(day + timedelta(days=1), time(), UTC)
                        raise ModelQuotaExceededError(reset, max(1, int((reset - now).total_seconds())))
                    counters.append(row)
                for row in counters:
                    row.used += 1
        except ModelAdmissionError:
            raise
        except Exception:  # noqa: BLE001 — quota storage failures must fail closed
            raise ModelQuotaUnavailableError("模型额度服务暂不可用，请稍后重试。") from None

    async def usage(self, user_id: UUID) -> dict:
        now = self.clock().astimezone(UTC)
        try:
            async with bounded_session(self.factory) as session:
                row = await session.get(ModelQuotaModel, (now.date(), str(user_id)))
                used = row.used if row else 0
        except Exception:  # noqa: BLE001 — quota storage failures must fail closed
            raise ModelQuotaUnavailableError("模型额度服务暂不可用，请稍后重试。") from None
        return {"used": used, "limit": self.user_limit, "remaining": max(0, self.user_limit - used),
                "reset_at": datetime.combine(now.date() + timedelta(days=1), time(), UTC)}


def get_model_quota() -> ModelQuota:
    return ModelQuota(get_session_factory(), user_limit=settings.model_user_daily_limit,
                      global_limit=settings.model_global_daily_limit)
