from dataclasses import dataclass, field

from src.domain.exceptions import IncompleteRequirementError
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences


@dataclass(frozen=True)
class ParsedRequirement:
    """自然语言需求解析后的结构化结果(槽位填充)。

    承载现有生成契约的核心参数(destination / date_range / preferences),并扩展
    travelers / constraints / must_visit 等高频自然语言信号。当必填信息不足时,
    `missing_required` 标出缺失项,核心字段置空,由调用方在交互层引导补全。
    """

    destination: Destination | None
    date_range: DateRange | None
    preferences: TravelPreferences
    travelers: list[str] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)
    must_visit: list[str] = field(default_factory=list)
    missing_required: list[str] = field(default_factory=list)
    intent: str = "planning"
    action: str = "supplement"

    @property
    def is_complete(self) -> bool:
        return not self.missing_required

    def to_create_params(
        self,
    ) -> tuple[Destination, DateRange, TravelPreferences]:
        """导出可被现有 `TripUseCases.create_trip` 直接消费的核心参数。

        信息不完整时抛出 `IncompleteRequirementError`,调用方应先检查
        `missing_required` 再决定引导补全还是继续。
        """
        if not self.is_complete:
            raise IncompleteRequirementError(
                f"需求信息不完整,缺失: {', '.join(self.missing_required)}"
            )
        assert self.destination is not None and self.date_range is not None
        return self.destination, self.date_range, self.preferences
