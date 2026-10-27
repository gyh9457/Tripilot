from dataclasses import replace
from datetime import date

from src.domain.services.requirement_extractor import RequirementExtractor
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.planning_context import PlanningContext
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.requirement import ParsedRequirement
from src.infrastructure.llm import client
from src.infrastructure.llm.prompt_tracking import PromptCall
from src.infrastructure.llm.prompt_versions import get_prompt_identity
from src.infrastructure.llm.prompts import (
    REQUIREMENT_SYSTEM_PROMPT,
    build_context_messages,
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

    使用相同的低优先级数据上下文解析独立与会话需求。
    会话内解析失败抛错；独立解析保留已有需求或返回缺失标记。
    """

    async def parse(
        self, text: str, history: ParsedRequirement | None = None, *,
        context: PlanningContext | None = None,
    ) -> ParsedRequirement:
        inputs = context if context is not None else PlanningContext(
            history=(), latest_user_text=text, trip_summary=None, requirement=history,
        )
        response = await client.llm_chat(
            build_context_messages(REQUIREMENT_SYSTEM_PROMPT, inputs),
            prompt_tracking=PromptCall(get_prompt_identity('requirement_parse')),
        )
        raw = response.choices[0].message.content or ""
        try:
            plan = RequirementParse.model_validate_json(raw)
        except Exception:
            if context is not None:
                raise ValueError("invalid structured requirement response") from None
            # 合并失败:若已有历史累积需求,保留历史值(不丢进度),仅标记本轮未能解析;
            # 首轮无历史时才退化为空结构。意图默认 planning(失败的规划尝试,非离题)。
            if history is not None:
                return replace(
                    history,
                    missing_required=history.missing_required + ["unrecognized"],
                )
            return ParsedRequirement(
                destination=None,
                date_range=None,
                preferences=TravelPreferences(),
                missing_required=["destination.city", "date_range.start", "date_range.end"],
                intent="planning",
            )

        destination = None
        if plan.destination and plan.destination.city:
            # city 为必填项;country 由模型从 city 推断,缺失时按国内行程默认填充,
            # 不列为用户必答项。绝不因 country 缺失而丢弃已抽到的 city。
            country = plan.destination.country or "中国"
            destination = Destination(
                city=plan.destination.city,
                country=country,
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
            missing_required.append("destination.city")
        if date_range is None:
            if start is None:
                missing_required.append("date_range.start")
            if end is None:
                missing_required.append("date_range.end")

        return ParsedRequirement(
            destination=destination,
            date_range=date_range,
            preferences=preferences,
            travelers=plan.travelers,
            constraints=plan.constraints,
            must_visit=plan.must_visit,
            missing_required=missing_required,
            intent=plan.intent,
            action=plan.action,
        )
