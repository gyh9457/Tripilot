from src.application.requirement_limits import validate_parsed_requirement
from src.domain.services.requirement_extractor import RequirementExtractor
from src.domain.value_objects.requirement import ParsedRequirement


class ParseRequirementUseCase:
    """多轮累积的需求解析用例:基于当前文本 + 可选历史需求,返回合并后的 `ParsedRequirement`。"""

    def __init__(self, extractor: RequirementExtractor) -> None:
        self.extractor = extractor

    async def parse(
        self, text: str, history: ParsedRequirement | None = None
    ) -> ParsedRequirement:
        parsed = await self.extractor.parse(text, history)
        validate_parsed_requirement(parsed)
        return parsed
