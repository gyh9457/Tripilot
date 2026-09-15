import asyncio
from datetime import datetime, timezone
from uuid import UUID

from src.domain.entities.conversation import Message, MessageRole, MessageType
from src.domain.entities.trip import Trip, TripStatus
from src.domain.exceptions import (
    ConversationNotFoundError,
    ConversationRequiredError,
    TripNotFoundError,
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)
from src.domain.interfaces.conversation_repository import ConversationRepository
from src.domain.interfaces.job_queue import JobQueue
from src.domain.interfaces.status_publisher import StatusPublisher
from src.domain.interfaces.trip_repository import TripRepository
from src.domain.services.itinerary_planner import ItineraryPlanner
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences


class TripUseCases:
    def __init__(
        self,
        trips: TripRepository,
        planner: ItineraryPlanner,
        queue: JobQueue | None = None,
        events: StatusPublisher | None = None,
        conversations: ConversationRepository | None = None,
    ) -> None:
        self.trips = trips
        self.planner = planner
        self.queue = queue
        self.events = events
        self.conversations = conversations

    async def create_trip(
        self,
        user_id: UUID,
        destination: Destination,
        date_range: DateRange,
        preferences: TravelPreferences,
        conversation_id: UUID,
    ) -> tuple[Trip, bool]:
        # 行程不能脱离会话独立存在（trip-generation spec）。
        # 应用层防御性拦截：通常 presentation 层 Pydantic 已拦截 None，
        # 此处应对内部调用/worker 路径的 type drift。
        if conversation_id is None:
            raise ConversationRequiredError(
                "conversation_id is required: trip must belong to a conversation"
            )

        # 会话归属校验：会话须存在且归属同一用户。
        if self.conversations is None:
            raise ConversationRequiredError(
                "conversations repository is not configured; cannot verify ownership"
            )
        owned = await self.conversations.get_with_messages(conversation_id, user_id)
        if owned is None:
            raise ConversationNotFoundError("conversation not found or not owned")

        # conversation-native-ui D1：创建语义升级为 upsert（ensure-trip-for-conversation）。
        # 同会话已存在非软删行程 → 原地保留 id、重置 PLANNING、覆盖需求、清旧失败消息、重入队。
        existing = await self.trips.get_by_conversation_id(conversation_id, user_id)
        if existing is not None:
            existing.destination = destination
            existing.date_range = date_range
            existing.preferences = preferences
            existing.status = TripStatus.PLANNING
            existing.updated_at = _utc_now()
            await self._clear_failure_messages(conversation_id)
            await self.trips.save(existing)  # merge 按 PK 更新；days 由 worker 重填
            if self.queue is not None:
                await self.queue.enqueue_trip_generation(existing.id, user_id)
            return existing, False

        trip = Trip(
            user_id=user_id,
            destination=destination,
            date_range=date_range,
            preferences=preferences,
            conversation_id=conversation_id,
        )

        await self.trips.save(trip)  # 状态默认 TripStatus.PLANNING
        if self.queue is not None:
            await self.queue.enqueue_trip_generation(trip.id, user_id)
        return trip, True

    async def complete_generation(self, trip_id: UUID, user_id: UUID) -> None:
        trip = await self.trips.get_by_id(trip_id, user_id)
        if trip is None or trip.status != TripStatus.PLANNING:
            # 已生成或已被软删则直接放弃幂等重入；
            # 不在 PLANNING 状态调用本函数视为调用方 bug，直接吞掉 + 出版。
            return
        try:
            trip = await self.planner.generate(trip)
            trip.status = TripStatus.GENERATED
        except (Exception, asyncio.CancelledError) as exc:
            # 失败不回翻为终态（TripStatus.FAILED 已废弃）。
            # 写 GENERATION_FAILED 消息到所属会话，行程保持 PLANNING。
            # 同时捕获 CancelledError：arq 任务超时被取消（默认 job_timeout=300s）
            # 或 worker 重启都会以 CancelledError 中断生成；若不捕获，trip 会永久
            # 停在有失败消息也没有 GENERATED 的半生成态，前端 SSE 永远等不到
            # GENERATED → 表现为「卡在生成」。捕获后记录失败，前端可感知并重试。
            await self._write_failure_message(
                trip, reason=_summarize_exception(exc)
            )
            await self._publish(trip.id, trip.status, failed=True)
            return
        await self.trips.save(trip)
        await self._publish(trip.id, trip.status)

    async def list_trips(self, user_id: UUID) -> list[Trip]:
        return await self.trips.list_by_user(user_id)

    async def get_trip(self, trip_id: UUID, user_id: UUID) -> Trip:
        trip = await self.trips.get_by_id(trip_id, user_id)
        if trip is None:
            raise TripNotFoundError("trip not found")
        return trip

    async def update_trip(self, trip: Trip) -> Trip:
        return await self.trips.update(trip)

    async def delete_trip(self, trip_id: UUID, user_id: UUID) -> None:
        await self.trips.delete(trip_id, user_id)

    async def _publish(
        self, trip_id: UUID, status: TripStatus, failed: bool = False
    ) -> None:
        if self.events is not None:
            await self.events.publish(trip_id, status, failed=failed)

    async def _clear_failure_messages(self, conversation_id: UUID) -> None:
        # conversation-native-ui D1：重跑前清除该会话旧 GENERATION_FAILED 消息，
        # 避免成功后气泡残留。conversations 未注入时静默跳过（写失败消息本就会重建）。
        if self.conversations is None:
            return
        await self.conversations.delete_messages_by_type(
            conversation_id, MessageType.GENERATION_FAILED
        )

    async def _write_failure_message(self, trip: Trip, reason: str) -> None:
        # 行程必属会话（必填校验已落地），此处不再有"无会话"分支。
        if self.conversations is None:
            # worker 进程未注入 conversations 仓储——属部署/接线 bug，
            # 不应静默吞掉，避免失败消息无落点。
            raise RuntimeError(
                "TripUseCases.conversations is required for failure message writing; "
                "worker must inject SQLModelConversationRepository"
            )
        if trip.conversation_id is None:
            # 基线兼容：历史行程允许 conversation_id 为空，这些行若有失败需求
            # 走 422/500 是合理的——本 change 后的新行程不再有此情况。
            return

        message = Message(
            conversation_id=trip.conversation_id,
            role=MessageRole.ASSISTANT,
            type=MessageType.GENERATION_FAILED,
            content=reason,
        )
        result = await self.conversations.append_message(
            conversation_id=trip.conversation_id,
            user_id=trip.user_id,
            message=message,
        )
        if result is None:
            # 会话在 generation 期间被删除——罕见的竞态；
            # 静默放过即可，生成失败本身已在线呈现
            # （Trip 仍 PLANNING，未来重生成会再走这一路径）。
            return


def _summarize_exception(exc: BaseException) -> str:
    # 截短错误消息防止对话流被超长堆栈污染。
    msg = str(exc) or exc.__class__.__name__
    return msg[:500]
