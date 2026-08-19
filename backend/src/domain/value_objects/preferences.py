from dataclasses import dataclass, field


@dataclass(frozen=True)
class TravelPreferences:
    interests: list[str] = field(default_factory=list)
    budget_level: str = "medium"
    pace: str = "moderate"
    accommodation_type: str | None = None
