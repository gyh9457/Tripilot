"""Read-only access to per-run planning facts."""

from src.domain.interfaces.planning_activity import PlanningActivityStore


class PlanningActivityUseCases:
    def __init__(self, store: PlanningActivityStore):
        self.store = store

    async def runs(self, conversation_id, user_id, *, before=None, limit=20):
        return await self.store.runs(conversation_id, user_id, before=before, limit=limit)

    async def activities(self, trip_id, run_id, user_id, *, after_seq=0, limit=100):
        return await self.store.activities(
            trip_id, run_id, user_id, after_seq=after_seq, limit=limit
        )
