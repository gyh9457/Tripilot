import asyncio
from datetime import date
from uuid import UUID, uuid4, uuid7

import fakeredis.aioredis
import pytest

from src.application.use_cases.trip_use_cases import TripUseCases
from src.domain.entities.conversation import (
    Conversation,
    Message,
    MessageRole,
    MessageType,
)
from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.exceptions import (
    ConversationNotFoundError,
    ConversationRequiredError,
    TripNotFoundError,
)
from src.domain.interfaces.conversation_repository import ConversationRepository
from src.domain.interfaces.job_queue import JobQueue
from src.domain.interfaces.status_publisher import StatusPublisher
from src.domain.interfaces.trip_repository import TripRepository
from src.domain.services.itinerary_planner import ItineraryPlanner
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.generation_progress import GenerationStage
from src.domain.value_objects.preferences import TravelPreferences
from src.infrastructure.jobs.progress import RedisGenerationProgress


class FakeTripRepository(TripRepository):
    """内存仓储，与 SQLModelTripRepository 同语义：list/get 默认过滤软删。"""

    def __init__(self):
        self._trips: dict = {}

    async def save(self, trip: Trip) -> Trip:
        self._trips[(trip.id, trip.user_id)] = trip
        return trip

    async def get_by_id(self, trip_id, user_id):
        t = self._trips.get((trip_id, user_id))
        if t is None or t.deleted_at is not None:
            return None
        return t

    async def list_by_user(self, user_id):
        return [
            t
            for (tid, uid), t in self._trips.items()
            if uid == user_id and t.deleted_at is None
        ]

    async def update(self, trip: Trip) -> Trip:
        t = self._trips.get((trip.id, trip.user_id))
        if t is None or t.deleted_at is not None:
            raise TripNotFoundError("trip not found")
        self._trips[(trip.id, trip.user_id)] = trip
        return trip

    async def delete(self, trip_id, user_id):
        from datetime import datetime, timezone

        t = self._trips.get((trip_id, user_id))
        if t is None or t.deleted_at is not None:
            raise TripNotFoundError("trip not found")
        t.deleted_at = datetime.now(timezone.utc).replace(tzinfo=None)

    async def get_by_conversation_id(self, conversation_id, user_id):
        for (tid, uid), t in self._trips.items():
            if (
                t.conversation_id == conversation_id
                and uid == user_id
                and t.deleted_at is None
            ):
                return t
        return None


class FakeConversationRepository(ConversationRepository):
    def __init__(self):
        self._convs: dict = {}
        self._msgs: list[Message] = []

    async def create(self, conversation: Conversation) -> Conversation:
        self._convs[(conversation.id, conversation.user_id)] = conversation
        return conversation

    async def create_once(self, conversation: Conversation) -> Conversation | None:
        existing = next(
            (c for (cid, _), c in self._convs.items() if cid == conversation.id), None
        )
        if existing is not None:
            return existing if existing.user_id == conversation.user_id else None
        return await self.create(conversation)

    async def list_by_user(self, user_id):
        return [
            (c, None)
            for (cid, uid), c in self._convs.items()
            if uid == user_id
        ]

    async def get_with_messages(self, conversation_id, user_id):
        c = self._convs.get((conversation_id, user_id))
        if c is None:
            return None
        msgs = [m for m in self._msgs if m.conversation_id == conversation_id]
        return c, msgs, None

    async def append_message(self, conversation_id, user_id, message: Message):
        c = self._convs.get((conversation_id, user_id))
        if c is None:
            return None
        message.conversation_id = conversation_id
        self._msgs.append(message)
        return message

    async def append_message_once(self, conversation_id, user_id, message: Message):
        existing = next((m for m in self._msgs if m.id == message.id), None)
        if existing is not None:
            return existing if existing.conversation_id == conversation_id else None
        return await self.append_message(conversation_id, user_id, message)

    @property
    def messages(self) -> list[Message]:
        return list(self._msgs)

    async def delete_messages_by_type(self, conversation_id, message_type):
        # conversation-native-ui D1：重跑前清除旧失败消息。
        self._msgs = [
            m
            for m in self._msgs
            if not (m.conversation_id == conversation_id and m.type == message_type)
        ]

    async def get_by_id(self, conversation_id, user_id):
        # conversation-item-actions：fake 仅用于 trip use case 的会话归属校验，按需返回。
        return self._convs.get((conversation_id, user_id))

    async def update(self, conversation: Conversation) -> None:
        key = (conversation.id, conversation.user_id)
        if key in self._convs:
            self._convs[key] = conversation

    async def soft_delete(self, conversation_id, user_id) -> bool:
        key = (conversation_id, user_id)
        if key in self._convs:
            del self._convs[key]
            return True
        return False


class FakePlanner(ItineraryPlanner):
    """FakePlanner 不再设 status（status 由 use case 控制）；仅填 days 或抛异常。"""

    def __init__(self, fail: bool = False, cancel: bool = False):
        self.fail = fail
        self.cancel = cancel
        self.calls = 0

    async def generate(self, trip: Trip) -> Trip:
        self.calls += 1
        if self.cancel:
            # arq job_timeout 到期 / worker 重启时生成被取消：
            # CancelledError 是 BaseException 子类，except Exception 抓不到。
            raise asyncio.CancelledError()
        if self.fail:
            raise RuntimeError("llm down")
        trip.days = [
            Day(day_number=1, items=[TripItem(type="attraction", name="浅草寺", order=1)])
        ]
        return trip


class FakeJobQueue(JobQueue):
    def __init__(self):
        self.jobs: list = []

    async def enqueue_trip_generation(self, trip_id, user_id):
        self.jobs.append((trip_id, user_id))


class FakeStatusPublisher(StatusPublisher):
    def __init__(self):
        self.events: list = []
        self.failed_flags: list = []

    async def publish(self, trip_id, status, failed: bool = False, run_id=None):
        self.events.append((trip_id, status))
        self.failed_flags.append(failed)


def make_dest() -> Destination:
    return Destination("东京", "日本")


def make_range() -> DateRange:
    return DateRange(date(2026, 9, 1), date(2026, 9, 3))


def make_prefs() -> TravelPreferences:
    return TravelPreferences(interests=["美食"])


def make_uc(
    repo,
    planner,
    conv_repo=None,
    queue=None,
    events=None,
) -> TripUseCases:
    return TripUseCases(
        trips=repo,
        planner=planner,
        queue=queue if queue is not None else FakeJobQueue(),
        events=events if events is not None else FakeStatusPublisher(),
        conversations=conv_repo if conv_repo is not None else FakeConversationRepository(),
    )


async def _seed_conversation(conv_repo: FakeConversationRepository, user_id: UUID) -> UUID:
    conv = Conversation(user_id=user_id)
    await conv_repo.create(conv)
    return conv.id


async def test_progress_completes_only_after_full_trip_is_saved():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    progress = RedisGenerationProgress(redis)
    repo = FakeTripRepository()
    conv_repo = FakeConversationRepository()
    user_id, run_id = uuid4(), uuid7()
    conv_id = await _seed_conversation(conv_repo, user_id)
    trip = Trip(user_id=user_id, destination=make_dest(), date_range=make_range(),
                preferences=make_prefs(), conversation_id=conv_id)
    await repo.save(trip)
    await progress.claim_run(trip.id, run_id)

    class Planner(ItineraryPlanner):
        async def generate(self, trip, context=None, *, progress=None):
            for stage in (GenerationStage.GENERATING, GenerationStage.VALIDATING,
                          GenerationStage.ENRICHING):
                await progress(stage)
            trip.days = [Day(day_number=1, items=[TripItem(type="attraction", name="浅草寺", order=1)])]
            return trip

    class Repository(FakeTripRepository):
        async def save(self, trip):
            if trip.status == TripStatus.GENERATED:
                latest = await progress.snapshot(trip.id)
                assert latest.stage == GenerationStage.SAVING
                assert trip.days
            return await super().save(trip)

    checked_repo = Repository()
    await checked_repo.save(trip)
    uc = TripUseCases(checked_repo, Planner(), events=FakeStatusPublisher(),
                      conversations=conv_repo, progress=progress)
    await uc.complete_generation(trip.id, user_id, run_id=run_id)
    assert trip.status == TripStatus.GENERATED
    assert (await progress.snapshot(trip.id)).stage == GenerationStage.COMPLETED


async def test_old_run_cannot_publish_failure_or_complete_new_run():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    progress = RedisGenerationProgress(redis)
    repo = FakeTripRepository()
    conv_repo = FakeConversationRepository()
    user_id = uuid4()
    conv_id = await _seed_conversation(conv_repo, user_id)
    trip = Trip(user_id=user_id, destination=make_dest(), date_range=make_range(),
                preferences=make_prefs(), conversation_id=conv_id)
    await repo.save(trip)
    old_run, new_run = uuid7(), uuid7()
    await progress.claim_run(trip.id, old_run)
    await progress.claim_run(trip.id, new_run)
    planner = FakePlanner(fail=True)
    events = FakeStatusPublisher()
    uc = TripUseCases(repo, planner, events=events, conversations=conv_repo, progress=progress)
    await uc.complete_generation(trip.id, user_id, run_id=old_run)
    assert planner.calls == 0
    assert events.events == []
    assert conv_repo.messages == []


async def test_save_failure_ends_progress_without_completed():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    progress = RedisGenerationProgress(redis)
    conv_repo = FakeConversationRepository()
    user_id, run_id = uuid4(), uuid7()
    conv_id = await _seed_conversation(conv_repo, user_id)
    trip = Trip(user_id=user_id, destination=make_dest(), date_range=make_range(),
                preferences=make_prefs(), conversation_id=conv_id)

    class Repository(FakeTripRepository):
        async def save(self, value):
            if value.status == TripStatus.GENERATED:
                raise RuntimeError("database unavailable")
            return await super().save(value)

    class Planner(ItineraryPlanner):
        async def generate(self, value, context=None, *, progress=None):
            value.days = [Day(day_number=1, items=[TripItem(type="attraction", name="浅草寺", order=1)])]
            return value

    repo = Repository()
    await repo.save(trip)
    await progress.claim_run(trip.id, run_id)
    events = FakeStatusPublisher()
    uc = TripUseCases(repo, Planner(), events=events, conversations=conv_repo, progress=progress)
    await uc.complete_generation(trip.id, user_id, run_id=run_id)
    assert (await progress.snapshot(trip.id)).stage == GenerationStage.FAILED
    assert trip.status == TripStatus.PLANNING
    assert events.failed_flags[-1] is True


@pytest.mark.parametrize("error", [asyncio.CancelledError, TimeoutError])
async def test_cancel_or_timeout_ends_progress(error):
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    progress = RedisGenerationProgress(redis)
    repo, conv_repo = FakeTripRepository(), FakeConversationRepository()
    user_id, run_id = uuid4(), uuid7()
    conv_id = await _seed_conversation(conv_repo, user_id)
    trip = Trip(user_id=user_id, destination=make_dest(), date_range=make_range(),
                preferences=make_prefs(), conversation_id=conv_id)
    await repo.save(trip)
    await progress.claim_run(trip.id, run_id)

    class Planner(ItineraryPlanner):
        async def generate(self, value, context=None, *, progress=None):
            raise error("interrupted")

    events = FakeStatusPublisher()
    await TripUseCases(repo, Planner(), events=events, conversations=conv_repo,
                       progress=progress).complete_generation(trip.id, user_id, run_id=run_id)
    assert (await progress.snapshot(trip.id)).stage == GenerationStage.FAILED
    assert events.failed_flags[-1] is True


async def test_create_trip_enqueues_and_returns_planning():
    repo = FakeTripRepository()
    planner = FakePlanner()
    queue = FakeJobQueue()
    conv_repo = FakeConversationRepository()
    user_id = uuid4()
    conv_id = await _seed_conversation(conv_repo, user_id)
    uc = make_uc(repo, planner, conv_repo=conv_repo, queue=queue)

    trip, _ = await uc.create_trip(
        user_id, make_dest(), make_range(), make_prefs(), conversation_id=conv_id
    )

    assert trip.status == TripStatus.PLANNING
    assert trip.days == []
    assert planner.calls == 0  # 不再在请求内调用 LLM
    assert queue.jobs == [(trip.id, user_id)]
    saved = await repo.get_by_id(trip.id, user_id)
    assert saved is not None


async def test_create_trip_requires_conversation_id():
    repo = FakeTripRepository()
    uc = make_uc(repo, FakePlanner())
    user_id = uuid4()

    with pytest.raises(ConversationRequiredError):
        await uc.create_trip(
            user_id,
            make_dest(),
            make_range(),
            make_prefs(),
            conversation_id=None,  # type: ignore[arg-type]
        )


async def test_create_trip_with_unknown_conversation_raises():
    repo = FakeTripRepository()
    conv_repo = FakeConversationRepository()  # 空，未 seed
    uc = make_uc(repo, FakePlanner(), conv_repo=conv_repo)
    user_id = uuid4()

    with pytest.raises(ConversationNotFoundError):
        await uc.create_trip(
            user_id,
            make_dest(),
            make_range(),
            make_prefs(),
            conversation_id=uuid4(),
        )


async def test_create_trip_with_other_users_conversation_raises():
    repo = FakeTripRepository()
    conv_repo = FakeConversationRepository()
    other_id = uuid4()
    foreign_conv = await _seed_conversation(conv_repo, other_id)
    uc = make_uc(repo, FakePlanner(), conv_repo=conv_repo)
    user_id = uuid4()

    with pytest.raises(ConversationNotFoundError):
        await uc.create_trip(
            user_id,
            make_dest(),
            make_range(),
            make_prefs(),
            conversation_id=foreign_conv,
        )


async def test_complete_generation_success_flips_to_generated(monkeypatch):
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    import src.application.use_cases.trip_use_cases as use_case_module

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(use_case_module, "tracer", provider.get_tracer("test"))
    repo = FakeTripRepository()
    conv_repo = FakeConversationRepository()
    events = FakeStatusPublisher()
    uc = make_uc(repo, FakePlanner(), conv_repo=conv_repo, events=events)
    user_id = uuid4()
    conv_id = await _seed_conversation(conv_repo, user_id)
    trip, _ = await uc.create_trip(
        user_id, make_dest(), make_range(), make_prefs(), conversation_id=conv_id
    )

    await uc.complete_generation(trip.id, user_id)

    updated = await repo.get_by_id(trip.id, user_id)
    assert updated is not None
    assert updated.status == TripStatus.GENERATED
    assert len(updated.days) == 1
    assert events.events == [(trip.id, TripStatus.GENERATED)]
    assert conv_repo.messages == []  # 成功不写失败消息
    spans = {span.name: span for span in exporter.get_finished_spans()}
    assert {"trip.generation", "trip.persist"} <= spans.keys()
    generation_attributes = spans["trip.generation"].attributes
    assert generation_attributes is not None
    assert generation_attributes["trip.id"] == str(trip.id)
    assert generation_attributes["tripilot.llm.call_count"] == 0


@pytest.mark.parametrize("admission_refusal", [False, True])
async def test_complete_generation_failure_writes_message_keeps_planning(admission_refusal):
    repo = FakeTripRepository()
    conv_repo = FakeConversationRepository()
    events = FakeStatusPublisher()
    planner = FakePlanner(fail=True)
    if admission_refusal:
        from src.domain.exceptions import ModelQuotaUnavailableError
        from unittest.mock import AsyncMock
        planner.generate = AsyncMock(side_effect=ModelQuotaUnavailableError("额度服务暂不可用"))
    uc = make_uc(repo, planner, conv_repo=conv_repo, events=events)
    user_id = uuid4()
    conv_id = await _seed_conversation(conv_repo, user_id)
    trip, _ = await uc.create_trip(
        user_id, make_dest(), make_range(), make_prefs(), conversation_id=conv_id
    )

    # 不应向外抛异常
    await uc.complete_generation(trip.id, user_id)

    updated = await repo.get_by_id(trip.id, user_id)
    assert updated is not None
    assert updated.status == TripStatus.PLANNING  # 失败不回翻为终态
    assert events.events == [(trip.id, TripStatus.PLANNING)]

    msgs = conv_repo.messages
    assert len(msgs) == 1
    msg = msgs[0]
    assert msg.role == MessageRole.ASSISTANT
    assert msg.type == MessageType.GENERATION_FAILED
    assert msg.conversation_id == conv_id
    assert msg.content == ("model_quota_unavailable: 额度服务暂不可用" if admission_refusal
                           else "生成暂时失败，请稍后重试。")
    assert "llm down" not in msg.content


async def test_complete_generation_cancelled_writes_failure_and_publishes_failed():
    """arq 超时取消以 CancelledError 中断：须写失败消息且推 failed 事件。

    否则 trip 停在「无 GENERATED 也无失败回流」的半生成态，前端永远卡在生成。
    """
    repo = FakeTripRepository()
    conv_repo = FakeConversationRepository()
    events = FakeStatusPublisher()
    uc = make_uc(repo, FakePlanner(cancel=True), conv_repo=conv_repo, events=events)
    user_id = uuid4()
    conv_id = await _seed_conversation(conv_repo, user_id)
    trip, _ = await uc.create_trip(
        user_id, make_dest(), make_range(), make_prefs(), conversation_id=conv_id
    )

    await uc.complete_generation(trip.id, user_id)  # 不应向外抛 CancelledError

    updated = await repo.get_by_id(trip.id, user_id)
    assert updated is not None
    assert updated.status == TripStatus.PLANNING
    assert events.events == [(trip.id, TripStatus.PLANNING)]
    assert events.failed_flags == [True]

    msgs = conv_repo.messages
    assert len(msgs) == 1
    assert msgs[0].type == MessageType.GENERATION_FAILED


async def test_complete_generation_skips_non_planning():
    repo = FakeTripRepository()
    conv_repo = FakeConversationRepository()
    planner = FakePlanner()
    events = FakeStatusPublisher()
    uc = make_uc(repo, planner, conv_repo=conv_repo, events=events)
    user_id = uuid4()
    conv_id = await _seed_conversation(conv_repo, user_id)
    trip, _ = await uc.create_trip(
        user_id, make_dest(), make_range(), make_prefs(), conversation_id=conv_id
    )
    await uc.complete_generation(trip.id, user_id)  # 已完成 → generated
    planner.calls = 0
    events.events.clear()

    await uc.complete_generation(trip.id, user_id)  # 幂等：不再生成

    assert planner.calls == 0
    assert events.events == []


async def test_complete_generation_missing_trip_is_noop():
    repo = FakeTripRepository()
    planner = FakePlanner()
    events = FakeStatusPublisher()
    uc = make_uc(repo, planner, events=events)

    await uc.complete_generation(uuid4(), uuid4())

    assert planner.calls == 0
    assert events.events == []


async def test_complete_generation_failure_without_conversations_repo_raises():
    # worker 注入错（无 conversations 仓储）→ 失败消息无落点应立即报错。
    repo = FakeTripRepository()
    planner = FakePlanner(fail=True)
    events = FakeStatusPublisher()
    uc = TripUseCases(
        trips=repo,
        planner=planner,
        events=events,
        conversations=None,  # 故意漏注
    )
    user_id = uuid4()
    conv_id = uuid4()  # 任意占位
    trip = Trip(
        user_id=user_id,
        destination=make_dest(),
        date_range=make_range(),
        preferences=make_prefs(),
        conversation_id=conv_id,
    )
    await repo.save(trip)

    with pytest.raises(RuntimeError, match="conversations is required"):
        await uc.complete_generation(trip.id, user_id)


async def test_list_and_get_trip():
    repo = FakeTripRepository()
    conv_repo = FakeConversationRepository()
    uc = make_uc(repo, FakePlanner(), conv_repo=conv_repo)
    user_id = uuid4()
    conv_id = await _seed_conversation(conv_repo, user_id)
    created, _ = await uc.create_trip(
        user_id, make_dest(), make_range(), make_prefs(), conversation_id=conv_id
    )

    assert len(await uc.list_trips(user_id)) == 1
    got = await uc.get_trip(created.id, user_id)
    assert got.id == created.id


async def test_get_missing_trip_raises():
    uc = make_uc(FakeTripRepository(), FakePlanner())
    with pytest.raises(TripNotFoundError):
        await uc.get_trip(uuid4(), uuid4())


async def test_update_trip():
    repo = FakeTripRepository()
    conv_repo = FakeConversationRepository()
    uc = make_uc(repo, FakePlanner(), conv_repo=conv_repo)
    user_id = uuid4()
    conv_id = await _seed_conversation(conv_repo, user_id)
    created, _ = await uc.create_trip(
        user_id, make_dest(), make_range(), make_prefs(), conversation_id=conv_id
    )
    created.status = TripStatus.GENERATED

    updated = await uc.update_trip(created)

    assert updated.status == TripStatus.GENERATED


async def test_delete_trip_soft_delete_hides_from_list():
    repo = FakeTripRepository()
    conv_repo = FakeConversationRepository()
    uc = make_uc(repo, FakePlanner(), conv_repo=conv_repo)
    user_id = uuid4()
    conv_id = await _seed_conversation(conv_repo, user_id)
    created, _ = await uc.create_trip(
        user_id, make_dest(), make_range(), make_prefs(), conversation_id=conv_id
    )

    await uc.delete_trip(created.id, user_id)
    # 软删后 get_trip 抛 TripNotFoundError（404），与 trip-generation「行程读取过滤软删除」契约一致
    with pytest.raises(TripNotFoundError):
        await uc.get_trip(created.id, user_id)
    # 列表不含软删行
    assert await uc.list_trips(user_id) == []

    # 再删一次：已软删，not found
    with pytest.raises(TripNotFoundError):
        await uc.delete_trip(created.id, user_id)


async def test_create_trip_upsert_existing_keeps_id_resets_and_requeues():
    # conversation-native-ui D1：同会话已存在行程 → upsert（保留 id、重置 PLANNING、重入队）。
    repo = FakeTripRepository()
    conv_repo = FakeConversationRepository()
    queue = FakeJobQueue()
    uc = make_uc(repo, FakePlanner(), conv_repo=conv_repo, queue=queue)
    user_id = uuid4()
    conv_id = await _seed_conversation(conv_repo, user_id)

    first, created_first = await uc.create_trip(
        user_id, make_dest(), make_range(), make_prefs(), conversation_id=conv_id
    )
    assert created_first is True
    first.status = TripStatus.GENERATED
    await repo.update(first)

    second, created_second = await uc.create_trip(
        user_id,
        Destination("大阪", "日本"),
        make_range(),
        make_prefs(),
        conversation_id=conv_id,
    )
    assert created_second is False
    assert second.id == first.id  # 原地保留
    assert second.status == TripStatus.PLANNING  # 重置
    assert second.destination.city == "大阪"  # 覆盖需求
    assert queue.jobs == [(first.id, user_id), (first.id, user_id)]  # 重入队
    saved = await repo.get_by_id(second.id, user_id)
    assert saved is not None and saved.status == TripStatus.PLANNING


async def test_create_trip_upsert_clears_old_failure_message():
    # conversation-native-ui D1：重跑前清除该会话旧 GENERATION_FAILED 消息。
    repo = FakeTripRepository()
    conv_repo = FakeConversationRepository()
    uc = make_uc(repo, FakePlanner(fail=True), conv_repo=conv_repo)
    user_id = uuid4()
    conv_id = await _seed_conversation(conv_repo, user_id)
    trip, _ = await uc.create_trip(
        user_id, make_dest(), make_range(), make_prefs(), conversation_id=conv_id
    )
    await uc.complete_generation(trip.id, user_id)  # 写一条失败消息
    assert any(m.type == MessageType.GENERATION_FAILED for m in conv_repo.messages)

    await uc.create_trip(
        user_id, make_dest(), make_range(), make_prefs(), conversation_id=conv_id
    )
    assert all(m.type != MessageType.GENERATION_FAILED for m in conv_repo.messages)


def _metric_points(reader, name):
    data = reader.get_metrics_data()
    return [point for resource in data.resource_metrics for scope in resource.scope_metrics
            for metric in scope.metrics if metric.name == name for point in metric.data.data_points] if data else []


@pytest.mark.parametrize("outcome,error_type", [("success", "none"), ("failure", "internal"),
                                                 ("cancel", "worker_cancelled"), ("save", "database")])
async def test_planning_metrics_records_one_started_terminal_and_duration(metric_reader, outcome, error_type):
    class Repository(FakeTripRepository):
        async def save(self, value):
            if outcome == "save" and value.status == TripStatus.GENERATED:
                raise RuntimeError("database unavailable")
            return await super().save(value)

    repo = Repository()
    user_id = uuid4()
    trip = Trip(user_id=user_id, destination=make_dest(), date_range=make_range(), preferences=make_prefs())
    await repo.save(trip)
    uc = make_uc(repo, FakePlanner(fail=outcome == "failure", cancel=outcome == "cancel"))
    await uc.complete_generation(trip.id, user_id)
    assert sum(p.value for p in _metric_points(metric_reader, "tripilot.planning.started")) == 1
    points = _metric_points(metric_reader, "tripilot.planning.completed")
    assert [(dict(p.attributes), p.value) for p in points] == [
        ({"result": "success" if outcome == "success" else "failure", "error_type": error_type}, 1)]
    assert sum(p.count for p in _metric_points(metric_reader, "tripilot.planning.duration")) == 1


async def test_planning_metrics_skips_missing_and_completed_trips(metric_reader):
    repo = FakeTripRepository()
    trip = Trip(user_id=uuid4(), destination=make_dest(), date_range=make_range(), preferences=make_prefs(), status=TripStatus.GENERATED)
    await repo.save(trip)
    uc = make_uc(repo, FakePlanner())
    await uc.complete_generation(uuid4(), trip.user_id)
    await uc.complete_generation(trip.id, trip.user_id)
    assert _metric_points(metric_reader, "tripilot.planning.started") == []
    assert _metric_points(metric_reader, "tripilot.planning.completed") == []


async def test_planning_metrics_superseded_after_start(metric_reader, monkeypatch):
    repo = FakeTripRepository()
    trip = Trip(user_id=uuid4(), destination=make_dest(), date_range=make_range(), preferences=make_prefs())
    await repo.save(trip)
    uc = make_uc(repo, FakePlanner())
    states = iter([True, False])
    async def current(*args):
        return next(states)
    monkeypatch.setattr(uc, "_run_is_current", current)
    await uc.complete_generation(trip.id, trip.user_id)
    points = _metric_points(metric_reader, "tripilot.planning.completed")
    assert [(dict(p.attributes), p.value) for p in points] == [({"result": "superseded", "error_type": "none"}, 1)]
    assert sum(p.count for p in _metric_points(metric_reader, "tripilot.planning.duration")) == 1


async def test_planning_metrics_success_is_persisted_even_when_publish_fails(metric_reader):
    class Events(FakeStatusPublisher):
        async def publish(self, *args, **kwargs):
            raise RuntimeError("publisher unavailable")

    repo = FakeTripRepository()
    trip = Trip(user_id=uuid4(), destination=make_dest(), date_range=make_range(), preferences=make_prefs())
    await repo.save(trip)
    uc = make_uc(repo, FakePlanner(), events=Events())
    with pytest.raises(RuntimeError, match="publisher unavailable"):
        await uc.complete_generation(trip.id, trip.user_id)
    points = _metric_points(metric_reader, "tripilot.planning.completed")
    assert [(dict(p.attributes), p.value) for p in points] == [({"result": "success", "error_type": "none"}, 1)]


async def test_planning_metrics_skip_stale_before_start(metric_reader, monkeypatch):
    repo = FakeTripRepository()
    trip = Trip(user_id=uuid4(), destination=make_dest(), date_range=make_range(), preferences=make_prefs())
    await repo.save(trip)
    uc = make_uc(repo, FakePlanner())
    async def current(*args):
        return False
    monkeypatch.setattr(uc, "_run_is_current", current)
    await uc.complete_generation(trip.id, trip.user_id)
    assert _metric_points(metric_reader, "tripilot.planning.started") == []
    assert _metric_points(metric_reader, "tripilot.planning.completed") == []


async def test_create_rejects_model_extracted_long_dates_before_trip_write():
    from src.domain.exceptions import InvalidDateRangeError
    user_id = uuid4()
    conv = Conversation(user_id=user_id)
    conversations = FakeConversationRepository()
    await conversations.create(conv)
    trips = FakeTripRepository()
    use_cases = TripUseCases(trips=trips, planner=FakePlanner(), conversations=conversations)
    with pytest.raises(InvalidDateRangeError):
        await use_cases.create_trip(user_id, Destination('Tokyo', 'Japan'),
            DateRange(date(2026, 1, 1), date(2026, 1, 31)), TravelPreferences(), conv.id)
    assert await trips.list_by_user(user_id) == []


@pytest.mark.parametrize('interests', [['x'] * 51, ['x' * 2001]])
async def test_model_preferences_cannot_bypass_bounds_before_trip_write(interests):
    from src.domain.exceptions import DomainError
    user_id = uuid4()
    conv = Conversation(user_id=user_id)
    conversations = FakeConversationRepository()
    await conversations.create(conv)
    trips = FakeTripRepository()
    use_cases = TripUseCases(trips=trips, planner=FakePlanner(), conversations=conversations)
    with pytest.raises(DomainError) as caught:
        await use_cases.create_trip(user_id, Destination('Tokyo', 'Japan'),
            DateRange(date(2026, 1, 1), date(2026, 1, 2)),
            TravelPreferences(interests=interests), conv.id)
    assert caught.value.http_status == 422
    assert await trips.list_by_user(user_id) == []
