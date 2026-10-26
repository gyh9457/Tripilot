"""Official document retrieval boundary; evidence contains frozen source snapshots."""
from datetime import date
from typing import Protocol


class TravelKnowledge(Protocol):
    async def retrieve(
        self, destination: str, names: list[str], query: str, visit_date: date | None = None,
    ) -> list[dict]: ...
