"""与 LLM 之间的输出契约。

这些模型同时驱动两件事:`prompts.py` 里发给模型的 JSON Schema,以及模型返回结果的
解析与校验。两者共用一份定义,避免 prompt 与解析代码各写各的而漂移。

它们是 infrastructure 层的「通信契约」,不是领域概念 —— domain 的 `Trip` / `Day` /
`TripItem` 保持独立,由 planner 负责两者的映射。
"""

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


class DayPlan(BaseModel):
    day_number: int = 1
    date: str | None = None
    items: list[ItemPlan] = Field(default_factory=list)


class TripPlan(BaseModel):
    days: list[DayPlan]
