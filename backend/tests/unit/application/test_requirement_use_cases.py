import json
import uuid
from datetime import date

from litellm import ModelResponse

from src.application.use_cases.requirement_use_cases import ParseRequirementUseCase
from src.domain.exceptions import IncompleteRequirementError
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.requirement import ParsedRequirement
from src.infrastructure.llm import client
from src.infrastructure.llm.requirement_parser import LLMRequirementExtractor
from src.presentation.schemas.trips import (
    CreateTripRequest,
    ParsedRequirementOut,
)

_VALID_JSON = json.dumps(
    {
        "destination": {"city": "上海", "country": "中国", "region": None},
        "date_range": {"start_date": "2026-09-12", "end_date": "2026-09-14"},
        "preferences": {
            "interests": ["亲子", "美食"],
            "budget_level": "low",
            "pace": "relaxed",
            "accommodation_type": None,
        },
        "travelers": ["带娃"],
        "constraints": ["不要太商业化"],
        "must_visit": ["迪士尼"],
    },
    ensure_ascii=False,
)


def patch_llm(monkeypatch, response: str) -> None:
    async def fake_chat(messages, *, model=None, prompt_tracking=None):
        return ModelResponse(choices=[{"message": {"role": "assistant", "content": response}}])

    monkeypatch.setattr(client, "llm_chat", fake_chat)


async def test_use_case_parses(monkeypatch):
    patch_llm(monkeypatch, _VALID_JSON)

    parsed = await ParseRequirementUseCase(extractor=LLMRequirementExtractor()).parse(
        "下周末带娃去上海"
    )

    assert parsed.destination == Destination("上海", "中国", None)
    assert parsed.missing_required == []


async def test_incomplete_parse_raises_on_to_create_params(monkeypatch):
    patch_llm(monkeypatch, json.dumps({"destination": None, "date_range": None}))

    parsed = await ParseRequirementUseCase(extractor=LLMRequirementExtractor()).parse(
        "想去海边"
    )

    assert parsed.missing_required == ["destination.city", "date_range.start", "date_range.end"]
    try:
        parsed.to_create_params()
        assert False, "expected IncompleteRequirementError"
    except IncompleteRequirementError:
        pass


async def test_parsed_result_maps_to_existing_contract(monkeypatch):
    """解析结果可机械映射为现有 `CreateTripRequest`,生成侧无需改动即可消费。"""
    patch_llm(monkeypatch, _VALID_JSON)

    parsed = await ParseRequirementUseCase(extractor=LLMRequirementExtractor()).parse(
        "下周末带娃去上海"
    )

    out = ParsedRequirementOut.from_domain(parsed)
    assert out.destination is not None
    assert out.date_range is not None
    request = CreateTripRequest.model_validate({
        "destination": out.destination.model_dump(),
        "date_range": out.date_range.model_dump(),
        "preferences": out.preferences.model_dump(),
        "conversation_id": uuid.uuid4(),
    })

    assert request.destination.city == "上海"
    assert request.date_range.start_date == date(2026, 9, 12)
    assert request.preferences.interests == ["亲子", "美食"]
    assert request.preferences.budget_level == "low"


async def test_use_case_forwards_history_to_extractor(monkeypatch):
    """use case 的 history 参数应透传给 extractor,进入合并 prompt。"""
    captured: dict[str, str] = {}

    async def fake_chat(messages, *, model=None, prompt_tracking=None):
        captured["user_prompt"] = "\n".join(m["content"] for m in messages if m["role"] != "system")
        return ModelResponse(choices=[{"message": {"role": "assistant", "content": _VALID_JSON}}])

    monkeypatch.setattr(client, "llm_chat", fake_chat)

    history = ParsedRequirement(
        destination=Destination("成都", "中国", None),
        date_range=DateRange(date(2026, 9, 15), date(2026, 9, 19)),
        preferences=TravelPreferences(interests=["美食"]),
        missing_required=[],
        intent="planning",
    )
    await ParseRequirementUseCase(extractor=LLMRequirementExtractor()).parse(
        "预算改 6000", history
    )

    assert "成都" in captured["user_prompt"]


async def test_parse_rejects_model_dates_longer_than_30_days(monkeypatch):
    import pytest
    from src.domain.exceptions import InvalidDateRangeError
    payload = json.loads(_VALID_JSON)
    payload['date_range'] = {'start_date': '2026-01-01', 'end_date': '2026-01-31'}
    patch_llm(monkeypatch, json.dumps(payload))
    with pytest.raises(InvalidDateRangeError):
        await ParseRequirementUseCase(LLMRequirementExtractor()).parse('31 days in Tokyo')
