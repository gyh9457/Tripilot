import asyncio
from datetime import UTC, datetime
from uuid import UUID

from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

from src.application.requirement_limits import validate_trip_requirements
from src.domain.entities.conversation import Message, MessageRole, MessageType
from src.domain.entities.trip import Trip, TripStatus
from src.domain.exceptions import (
    ModelAdmissionError,
    ConversationNotFoundError,
    ConversationRequiredError,
    TripNotFoundError,
)
from src.domain.interfaces.conversation_repository import ConversationRepository
from src.domain.interfaces.job_queue import JobQueue
from src.domain.interfaces.status_publisher import StatusPublisher
from src.domain.interfaces.generation_progress import GenerationProgressPublisher
from src.domain.interfaces.trip_repository import TripRepository
from src.domain.services.itinerary_planner import ItineraryPlanner
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.planning_context import PlanningContext
from src.domain.value_objects.generation_progress import GenerationStage
from src.infrastructure.observability.errors import classify_error
from src.infrastructure.observability.generation import (
    generation_telemetry,
    set_generation_attributes,
)
from src.infrastructure.observability.metrics import planning_metrics
from src.infrastructure.observability.tracing import TRIP_ID

tracer = trace.get_tracer(__name__)


def _utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class TripUseCases:
    def __init__(
        self,
        trips: TripRepository,
        planner: ItineraryPlanner,
        queue: JobQueue | None = None,
        events: StatusPublisher | None = None,
        conversations: ConversationRepository | None = None,
        progress: GenerationProgressPublisher | None = None,
        planning=None,
    ) -> None:
        self.trips = trips
        self.planner = planner
        self.queue = queue
        self.events = events
        self.conversations = conversations
        self.progress = progress
        self.planning = planning

    async def create_trip(
        self,
        user_id: UUID,
        destination: Destination,
        date_range: DateRange,
        preferences: TravelPreferences,
        conversation_id: UUID,
        context: PlanningContext | None = None,
        *, operation_id: UUID | None = None,
    ) -> tuple[Trip, bool]:
        if self.planning is not None:
            if operation_id is None:
                raise ValueError("operation_id is required")
            return await self.planning.create_trip(user_id, destination, date_range, preferences, conversation_id, operation_id=operation_id, context=context)
        validate_trip_requirements(destination, date_range, preferences)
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
                if context is None:
                    await self.queue.enqueue_trip_generation(existing.id, user_id)
                else:
                    await self.queue.enqueue_trip_generation(existing.id, user_id, context)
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
            if context is None:
                await self.queue.enqueue_trip_generation(trip.id, user_id)
            else:
                await self.queue.enqueue_trip_generation(trip.id, user_id, context)
        return trip, True

    async def complete_generation(self, trip_id: UUID, user_id: UUID,
                                  context: PlanningContext | None = None,
                                  run_id: UUID | None = None) -> None:
        with tracer.start_as_current_span(
            "trip.generation",
            attributes={TRIP_ID: str(trip_id)},
            record_exception=False,
        ) as span, generation_telemetry() as stats, planning_metrics() as metrics:
            trip = await self.trips.get_by_id(trip_id, user_id)
            if trip is None or trip.status != TripStatus.PLANNING:
                span.set_attribute("tripilot.generation.skipped", True)
                return
            if not await self._run_is_current(trip_id, run_id):
                span.set_attribute("tripilot.generation.skipped", True)
                return
            seq = 0

            async def report(stage: GenerationStage) -> None:
                nonlocal seq
                seq += 1
                if self.progress is not None and run_id is not None:
                    try:
                        await self.progress.publish(trip_id, run_id, stage, seq)
                    except Exception:
                        span.add_event("trip.progress.error", {"stage": stage.value})
            if context is not None:
                if trip.conversation_id is None or self.conversations is None or await self.conversations.get_with_messages(trip.conversation_id, user_id) is None:
                    span.set_attribute("tripilot.generation.skipped", True)
                    return
                for name, value in {
                    "history_used": context.history_used,
                    "message_count": context.message_count,
                    "trip_included": context.trip_included,
                    "truncated": context.truncated,
                    "character_count": context.character_count,
                    "redaction_count": context.redaction_count,
                }.items():
                    span.set_attribute(f"tripilot.context.{name}", value)
            metrics.start()
            try:
                await report(GenerationStage.STARTED)
                if run_id is None or self.progress is None:
                    trip = await self.planner.generate(trip) if context is None else await self.planner.generate(trip, context)
                else:
                    trip = await self.planner.generate(trip, context, progress=report)
                if not await self._run_is_current(trip_id, run_id):
                    metrics.finish("superseded")
                    return
                trip.status = TripStatus.GENERATED
            except (Exception, asyncio.CancelledError) as exc:
                if not await self._run_is_current(trip_id, run_id):
                    metrics.finish("superseded")
                    return
                error_type = classify_error(exc)
                metrics.finish("failure", error_type)
                span.set_attribute("error.type", error_type)
                span.set_status(Status(StatusCode.ERROR))
                await self._write_failure_message(
                    trip, reason=_summarize_exception(exc)
                )
                try:
                    await self._publish(trip.id, trip.status, failed=True, run_id=run_id)
                finally:
                    await report(GenerationStage.FAILED)
                set_generation_attributes(span, stats)
                return
            with tracer.start_as_current_span(
                "trip.persist",
                attributes={TRIP_ID: str(trip.id)},
                record_exception=False,
            ) as persist_span:
                try:
                    await report(GenerationStage.SAVING)
                    await self.trips.save(trip)
                except Exception as exc:
                    metrics.finish("failure", "database")
                    persist_span.set_attribute("error.type", "database")
                    persist_span.set_status(Status(StatusCode.ERROR))
                    trip.status = TripStatus.PLANNING
                    try:
                        await self._write_failure_message(trip, reason=_summarize_exception(exc))
                    except Exception:
                        pass
                    try:
                        await self._publish(trip.id, trip.status, failed=True, run_id=run_id)
                    finally:
                        await report(GenerationStage.FAILED)
                    set_generation_attributes(span, stats)
                    return
            metrics.finish("success")
            try:
                await self._publish(trip.id, trip.status, run_id=run_id)
            finally:
                await report(GenerationStage.COMPLETED)
            set_generation_attributes(span, stats)

    async def _run_is_current(self, trip_id: UUID, run_id: UUID | None) -> bool:
        if self.progress is None or run_id is None:
            return True
        try:
            current = await self.progress.current_run(trip_id)
        except Exception:
            return True
        return current is None or current == run_id

    async def list_trips(self, user_id: UUID) -> list[Trip]:
        return await self.trips.list_by_user(user_id)

    async def get_trip(self, trip_id: UUID, user_id: UUID) -> Trip:
        if self.planning is not None:
            trip = await self.planning.reads.trip(trip_id, user_id)
            if trip is None:
                raise TripNotFoundError("trip not found")
            return trip
        trip = await self.trips.get_by_id(trip_id, user_id)
        if trip is None:
            raise TripNotFoundError("trip not found")
        return trip

    async def update_trip(self, trip: Trip, *, baseline_version_id: UUID | None = None) -> Trip:
        if baseline_version_id is not None:
            return await self.trips.publish_manual(trip, baseline_version_id)
        return await self.trips.update(trip)

    async def get_version(self, trip_id: UUID, user_id: UUID, version_id: UUID) -> dict:
        if self.planning is None:
            raise TripNotFoundError("version not found")
        return await self.planning.reads.version(trip_id, user_id, version_id)

    async def get_version_diff(self, trip_id: UUID, user_id: UUID, version_id: UUID) -> dict:
        if self.planning is None:
            raise TripNotFoundError("version not found")
        return await self.planning.reads.version_diff(trip_id, user_id, version_id)

    async def delete_trip(self, trip_id: UUID, user_id: UUID) -> None:
        await self.trips.delete(trip_id, user_id)

    async def _publish(
        self, trip_id: UUID, status: TripStatus, failed: bool = False,
        run_id: UUID | None = None,
    ) -> None:
        if self.events is not None:
            if run_id is None:
                await self.events.publish(trip_id, status, failed=failed)
            else:
                await self.events.publish(trip_id, status, failed=failed, run_id=run_id)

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
    if isinstance(exc, ModelAdmissionError):
        return f"{exc.code}: {exc}"
    return "生成暂时失败，请稍后重试。"
