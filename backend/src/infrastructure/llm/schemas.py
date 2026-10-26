"""与 LLM 之间的输出契约。

这些模型同时驱动两件事:`prompts.py` 里发给模型的 JSON Schema,以及模型返回结果的
解析与校验。两者共用一份定义,避免 prompt 与解析代码各写各的而漂移。

它们是 infrastructure 层的「通信契约」,不是领域概念 —— domain 的 `Trip` / `Day` /
`TripItem` 保持独立,由 planner 负责两者的映射。
"""

from typing import Literal

from pydantic import BaseModel, Field


class ItemPlan(BaseModel):
    """行程条目。

    日期与时间以字符串表示:date 为 YYYY-MM-DD,start_time / end_time 为 HH:MM。
    """

    type: str = "activity"
    name: str
    description: str = ""
    location: dict[str, float] | None = None
    start_time: str | None = None
    end_time: str | None = None
    citation_ids: list[str] = Field(default_factory=list)
    knowledge_evidence: list[dict] = Field(default_factory=list)
    knowledge_unknowns: list[str] = Field(default_factory=list)


class DayPlan(BaseModel):
    day_number: int = 1
    date: str | None = None
    items: list[ItemPlan] = Field(default_factory=list)
    # 日级封面图（trip-cover-image）：由 planner 写入或生成后处理注入，可空。
    cover_image: str | None = None


class TripPlan(BaseModel):
    days: list[DayPlan]


class RequirementDestination(BaseModel):
    city: str | None = None
    country: str | None = None
    region: str | None = None


class RequirementDateRange(BaseModel):
    start_date: str | None = None
    end_date: str | None = None


class RequirementPreferences(BaseModel):
    interests: list[str] = Field(default_factory=list)
    budget_level: str | None = None
    pace: str | None = None
    accommodation_type: str | None = None


class RequirementParse(BaseModel):
    """需求解析的 LLM 通信契约。

    字段与现有生成契约对齐(destination / date_range / preferences),并扩展
    travelers / constraints / must_visit。必填信息缺失时对应字段为 null,绝不臆测。
    """

    destination: RequirementDestination | None = None
    date_range: RequirementDateRange | None = None
    preferences: RequirementPreferences | None = None
    travelers: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    must_visit: list[str] = Field(default_factory=list)
    intent: Literal["planning", "inquiry", "off_topic"] = "planning"
    action: Literal["supplement", "revise", "confirm"] = "supplement"
