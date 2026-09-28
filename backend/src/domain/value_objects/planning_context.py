from dataclasses import dataclass
from typing import Any

from src.domain.value_objects.requirement import ParsedRequirement


@dataclass(frozen=True)
class ContextMessage:
    role: str
    content: str


@dataclass(frozen=True)
class PlanningContext:
    history: tuple[ContextMessage, ...]
    latest_user_text: str
    trip_summary: dict[str, Any] | None
    requirement: ParsedRequirement | None = None
    truncated: bool = False
    redaction_count: int = 0
    character_count: int = 0

    @property
    def message_count(self) -> int:
        return len(self.history)

    @property
    def history_used(self) -> bool:
        return bool(self.history)

    @property
    def trip_included(self) -> bool:
        return self.trip_summary is not None
