from src.domain.services.requirement_extractor import RequirementExtractor
from src.domain.value_objects.requirement import ParsedRequirement


class ParseRequirementUseCase:
    """单轮无状态的需求解析用例:仅基于当前提交的文本返回 `ParsedRequirement`。"""

    def __init__(self, extractor: RequirementExtractor) -> None:
        self.extractor = extractor

    async def parse(self, text: str) -> ParsedRequirement:
        return await self.extractor.parse(text)
