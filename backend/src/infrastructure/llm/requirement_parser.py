from dataclasses import replace
from datetime import date

from src.domain.services.requirement_extractor import RequirementExtractor
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.requirement import ParsedRequirement
from src.infrastructure.llm import client
from src.infrastructure.llm.prompts import (
    REQUIREMENT_SYSTEM_PROMPT,
    build_requirement_user_prompt,
)
from src.infrastructure.llm.schemas import RequirementParse


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


class LLMRequirementExtractor(RequirementExtractor):
    """基于 LLM 的需求抽取实现。

    复用现有 `llm_complete`(返回字符串),由提示词约束模型输出 JSON,再解析为
    `ParsedRequirement`。解析失败或字段非法时一律归入 `missing_required`,绝不臆测填充。
    """

    async def parse(self, text: str) -> ParsedRequirement:
        raw = await client.llm_complete(
            REQUIREMENT_SYSTEM_PROMPT, build_requirement_user_prompt(text)
        )
        try:
            plan = RequirementParse.model_validate_json(raw)
        except Exception:
            # 输出不可信:不猜测,直接判为必填项缺失。意图未知,默认 planning
            # (视为一次失败的规划尝试,交由缺失字段引导补全,而非误判为离题)。
            return ParsedRequirement(
                destination=None,
                date_range=None,
                preferences=TravelPreferences(),
                missing_required=["destination", "date_range"],
                intent="planning",
            )

        destination = None
        if plan.destination and plan.destination.city and plan.destination.country:
            destination = Destination(
                city=plan.destination.city,
                country=plan.destination.country,
                region=plan.destination.region,
            )

        start, end = (
            _parse_date(plan.date_range.start_date if plan.date_range else None),
            _parse_date(plan.date_range.end_date if plan.date_range else None),
        )
        date_range = DateRange(start_date=start, end_date=end) if start and end and end >= start else None

        preferences = TravelPreferences()
        if plan.preferences:
            if plan.preferences.interests:
                preferences = replace(preferences, interests=plan.preferences.interests)
            if plan.preferences.budget_level:
                preferences = replace(preferences, budget_level=plan.preferences.budget_level)
            if plan.preferences.pace:
                preferences = replace(preferences, pace=plan.preferences.pace)
            if plan.preferences.accommodation_type:
                preferences = replace(
                    preferences, accommodation_type=plan.preferences.accommodation_type
                )

        missing_required: list[str] = []
        if destination is None:
            missing_required.append("destination")
        if date_range is None:
            missing_required.append("date_range")

        return ParsedRequirement(
            destination=destination,
            date_range=date_range,
            preferences=preferences,
            travelers=plan.travelers,
            constraints=plan.constraints,
            must_visit=plan.must_visit,
            missing_required=missing_required,
            intent=plan.intent,
        )
