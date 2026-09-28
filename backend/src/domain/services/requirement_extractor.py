from abc import ABC, abstractmethod

from src.domain.value_objects.planning_context import PlanningContext
from src.domain.value_objects.requirement import ParsedRequirement


class RequirementExtractor(ABC):
    """将自然语言需求文本解析为结构化 `ParsedRequirement` 的抽象。

    支持多轮累积解析:传入 `history`(上一轮已合并的需求)时由实现层与当前 `text`
    合并;不传则为首轮解析。
    """

    @abstractmethod
    async def parse(
        self, text: str, history: ParsedRequirement | None = None, *,
        context: PlanningContext | None = None,
    ) -> ParsedRequirement: ...
