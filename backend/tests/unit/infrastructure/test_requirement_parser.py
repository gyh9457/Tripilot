import json
from datetime import date

import pytest

from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.infrastructure.llm import client
from src.infrastructure.llm.requirement_parser import LLMRequirementExtractor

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
        "travelers": ["带娃", "2 位老人"],
        "constraints": ["不要太商业化"],
        "must_visit": ["迪士尼"],
    },
    ensure_ascii=False,
)

_AMBIGUOUS_JSON = json.dumps(
    {
        "destination": None,
        "date_range": None,
        "preferences": None,
        "travelers": [],
        "constraints": [],
        "must_visit": [],
    },
    ensure_ascii=False,
)


def patch_llm(monkeypatch, response: str) -> None:
    async def fake_complete(system_prompt, user_prompt, *, model=None):
        return response

    monkeypatch.setattr(client, "llm_complete", fake_complete)


async def test_parses_valid_requirement(monkeypatch):
    patch_llm(monkeypatch, _VALID_JSON)

    parsed = await LLMRequirementExtractor().parse("下周末带娃去上海玩两天，不要太商业化")

    assert parsed.destination == Destination("上海", "中国", None)
    assert parsed.date_range is not None
    assert parsed.date_range.start_date == date(2026, 9, 12)
    assert parsed.date_range.end_date == date(2026, 9, 14)
    assert parsed.preferences.interests == ["亲子", "美食"]
    assert parsed.preferences.budget_level == "low"
    assert parsed.preferences.pace == "relaxed"
    assert parsed.travelers == ["带娃", "2 位老人"]
    assert parsed.constraints == ["不要太商业化"]
    assert parsed.must_visit == ["迪士尼"]
    assert parsed.missing_required == []


async def test_trip_type_merged_into_interests(monkeypatch):
    """行程类型/主题应并入 interests,而非独立意图字段(契约本就无该字段)。"""
    patch_llm(monkeypatch, _VALID_JSON)

    parsed = await LLMRequirementExtractor().parse("亲子游")

    assert "亲子" in parsed.preferences.interests


async def test_ambiguous_requirement_marks_missing(monkeypatch):
    patch_llm(monkeypatch, _AMBIGUOUS_JSON)

    parsed = await LLMRequirementExtractor().parse("想去海边")

    assert parsed.destination is None
    assert parsed.date_range is None
    assert parsed.missing_required == ["destination", "date_range"]


async def test_malformed_llm_output_falls_back_to_missing(monkeypatch):
    """LLM 返回非 JSON 时,不臆测填充,直接判为必填项缺失。"""
    patch_llm(monkeypatch, "这不是 JSON")

    parsed = await LLMRequirementExtractor().parse("随便说点什么")

    assert parsed.destination is None
    assert parsed.date_range is None
    assert parsed.missing_required == ["destination", "date_range"]


async def test_absent_preferences_use_domain_defaults(monkeypatch):
    patch_llm(monkeypatch, _AMBIGUOUS_JSON)

    parsed = await LLMRequirementExtractor().parse("想去海边")

    assert isinstance(parsed.preferences, TravelPreferences)
    assert parsed.preferences.budget_level == "medium"
    assert parsed.preferences.pace == "moderate"
