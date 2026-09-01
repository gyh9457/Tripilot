from abc import ABC, abstractmethod

from src.domain.value_objects.requirement import ParsedRequirement


class RequirementExtractor(ABC):
    """将自然语言需求文本解析为结构化 `ParsedRequirement` 的抽象。"""

    @abstractmethod
    async def parse(self, text: str) -> ParsedRequirement: ...
