from src.application.requirement_limits import validate_parsed_requirement
from src.domain.services.requirement_extractor import RequirementExtractor
from src.domain.value_objects.requirement import ParsedRequirement


class ParseRequirementUseCase:
    """多轮累积的需求解析用例:基于当前文本 + 可选历史需求,返回合并后的 `ParsedRequirement`。"""

    def __init__(self, extractor: RequirementExtractor, planning=None) -> None:
        self.extractor = extractor
        self.planning = planning

    async def parse(
        self, text: str, history: ParsedRequirement | None = None, *, user_id=None, operation_id=None
    ) -> ParsedRequirement:
        if self.planning is not None:
            if user_id is None or operation_id is None:
                raise ValueError("user_id and operation_id are required")
            return await self.planning.parse(user_id, operation_id, text)
        parsed = await self.extractor.parse(text, history)
        validate_parsed_requirement(parsed)
        return parsed
