"""CoverImageResolver 单元测试（trip-cover-image D2）。

覆盖复用优先路径、白名单过滤、按日 ≤1 次定向补取兜底、失败不抛错。
全部用假 MCP 会话，不触网。
"""

import contextlib
from dataclasses import replace
from typing import Any

import pytest

from src.domain.services.text_redaction import redact_sensitive
from src.domain.value_objects.generation_progress import GenerationStage
from src.infrastructure.llm import mcp_bridge
from src.infrastructure.llm.cover_image import CoverImageResolver
from src.infrastructure.llm.schemas import DayPlan, ItemPlan, TripPlan
from tests.map_tools import execution

ALLOWED = ["store.is.autonavi.com"]
GOOD_URL = "https://store.is.autonavi.com/showpic/abc123"
OTHER_GOOD_URL = "https://store.is.autonavi.com/showpic/def456"


class _FakeMcpSession:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.calls: list[tuple[str, dict]] = []

    async def list_tools(self) -> list[dict]:
        return []

    async def execute_tool(self, name: str, arguments: dict[str, Any]):
        self.calls.append((name, arguments))
        return execution(self._handler(name, arguments))


def patch_open_session(monkeypatch: pytest.MonkeyPatch, session: Any) -> None:
    @contextlib.asynccontextmanager
    async def fake():
        yield session

    monkeypatch.setattr(mcp_bridge.amap_bridge, "open_session", fake)


def make_plan(*, days: int = 1, poi: str = "浅草寺") -> TripPlan:
    return TripPlan(
        days=[
            DayPlan(
                day_number=i + 1,
                date=f"2026-09-0{i + 1}",
                items=[ItemPlan(type="attraction", name=poi)],
            )
            for i in range(days)
        ]
    )


def _tool_messages(*urls: str) -> list[dict]:
    content = "{" + ", ".join(f'"photo": "{u}"' for u in urls) + "}"
    return [{"role": "tool", "tool_call_id": "c1", "content": content}]


async def test_enrichment_reports_map_only_for_supplements_and_reuses_existing_images(monkeypatch):
    session = _FakeMcpSession(lambda _name, _args: "")
    patch_open_session(monkeypatch, session)
    stages = []
    async def report(stage):
        stages.append(stage)
    await CoverImageResolver(ALLOWED).resolve(make_plan(), None, progress=report)
    assert stages == [
        GenerationStage.ENRICHING, GenerationStage.GATHERING_INFORMATION,
        GenerationStage.ENRICHING,
    ]
    assert len(session.calls) == 1

    stages.clear()
    session.calls.clear()
    plan = await CoverImageResolver(ALLOWED).resolve(make_plan(), _tool_messages(GOOD_URL), progress=report)
    assert stages == [GenerationStage.ENRICHING]
    assert plan.days[0].cover_image == GOOD_URL
    assert session.calls == []


async def test_non_whitelisted_url_in_messages_ignored(monkeypatch) -> None:
    """非白名单域名的 URL 被忽略，走补取路径。"""
    session = _FakeMcpSession(lambda n, a: f'{{"photo": "{GOOD_URL}"}}')
    patch_open_session(monkeypatch, session)

    plan = await CoverImageResolver(ALLOWED).resolve(
        make_plan(), _tool_messages("https://evil.example.com/x.jpg")
    )

    assert plan.days[0].cover_image == GOOD_URL
    assert len(session.calls) == 1


async def test_supplement_uses_photo_beyond_model_text_limit(monkeypatch):
    prefix = " " * 3999 + "{"
    session = _FakeMcpSession(lambda _name, _args: prefix)
    original_execute = session.execute_tool

    async def execute_tool(name, arguments):
        result = await original_execute(name, arguments)
        return replace(result, complete_text=prefix + f'"photo": "{GOOD_URL}"}}')

    monkeypatch.setattr(session, "execute_tool", execute_tool)
    patch_open_session(monkeypatch, session)

    plan = await CoverImageResolver(ALLOWED).resolve(make_plan(), None)

    assert plan.days[0].cover_image == GOOD_URL
    assert len(session.calls) == 1


async def test_redacted_tool_image_url_does_not_abort_enrichment(monkeypatch) -> None:
    patch_open_session(monkeypatch, None)
    redacted, _ = redact_sensitive(GOOD_URL)

    plan = await CoverImageResolver(ALLOWED).resolve(
        make_plan(), _tool_messages(redacted)
    )

    assert plan.days[0].cover_image is None


async def test_supplement_at_most_once_per_day(monkeypatch) -> None:
    """已采集结果无可用图时，每日至多补取 1 次。"""
    session = _FakeMcpSession(lambda n, a: f'{{"photo": "{GOOD_URL}"}}')
    patch_open_session(monkeypatch, session)

    plan = await CoverImageResolver(ALLOWED).resolve(make_plan(days=3), messages=None)

    assert [d.cover_image for d in plan.days] == [GOOD_URL, GOOD_URL, GOOD_URL]
    assert len(session.calls) == 3  # 3 天各 1 次
    assert all(name == "maps_text_search" for name, _ in session.calls)


async def test_supplement_empty_result_leaves_null(monkeypatch) -> None:
    session = _FakeMcpSession(lambda n, a: "")
    patch_open_session(monkeypatch, session)

    plan = await CoverImageResolver(ALLOWED).resolve(make_plan(), messages=None)

    assert plan.days[0].cover_image is None


async def test_supplement_unavailable_session_leaves_null(monkeypatch) -> None:
    """MCP 不可用（会话为 None）时保持 null，不抛错。"""
    patch_open_session(monkeypatch, None)

    plan = await CoverImageResolver(ALLOWED).resolve(make_plan(), messages=None)

    assert plan.days[0].cover_image is None


async def test_supplement_exception_swallowed(monkeypatch) -> None:
    def boom(n, a):
        raise RuntimeError("network down")

    patch_open_session(monkeypatch, _FakeMcpSession(boom))

    plan = await CoverImageResolver(ALLOWED).resolve(make_plan(), messages=None)

    assert plan.days[0].cover_image is None


async def test_day_without_items_stays_null(monkeypatch) -> None:
    session = _FakeMcpSession(lambda n, a: f'{{"photo": "{GOOD_URL}"}}')
    patch_open_session(monkeypatch, session)

    plan = TripPlan(days=[DayPlan(day_number=1, date="2026-09-01", items=[])])
    plan = await CoverImageResolver(ALLOWED).resolve(plan, _tool_messages(GOOD_URL))

    assert plan.days[0].cover_image is None
    assert session.calls == []


async def test_planner_set_invalid_url_reset_to_pool(monkeypatch) -> None:
    """planner 直接写入非白名单地址时应被丢弃，改用可用图。"""
    session = _FakeMcpSession(lambda n, a: "")
    patch_open_session(monkeypatch, session)

    plan = make_plan()
    plan.days[0].cover_image = "http://evil.example.com/x.jpg"

    plan = await CoverImageResolver(ALLOWED).resolve(plan, _tool_messages(OTHER_GOOD_URL))

    assert plan.days[0].cover_image == OTHER_GOOD_URL


async def test_planner_set_whitelisted_url_preserved(monkeypatch) -> None:
    """planner 已填白名单地址则原样保留，不再补取。"""
    session = _FakeMcpSession(lambda n, a: "")
    patch_open_session(monkeypatch, session)

    plan = make_plan()
    plan.days[0].cover_image = GOOD_URL

    plan = await CoverImageResolver(ALLOWED).resolve(plan, messages=None)

    assert plan.days[0].cover_image == GOOD_URL
    assert session.calls == []


async def test_shared_capacity_refusal_stops_cover_supplements(monkeypatch):
    from src.domain.exceptions import PlanningAdmissionError
    @contextlib.asynccontextmanager
    async def unavailable():
        raise PlanningAdmissionError("external_capacity_unavailable")
        yield  # pragma: no cover
    monkeypatch.setattr(mcp_bridge.amap_bridge, "open_session", unavailable)
    with pytest.raises(PlanningAdmissionError) as caught:
        await CoverImageResolver(ALLOWED).resolve(make_plan(days=2), None)
    assert caught.value.code == "external_capacity_unavailable"
