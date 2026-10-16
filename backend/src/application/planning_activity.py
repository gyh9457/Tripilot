"""Best-effort capture, isolated from business outcomes and progress sequence."""

import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
from uuid import uuid4

from src.domain.interfaces.planning_activity import PlanningActivityStore

_current = ContextVar("planning_activity", default=None)


@contextmanager
def activity_context(recorder):
    token = _current.set(recorder)
    try:
        yield recorder
    finally:
        _current.reset(token)


def current_activity():
    return _current.get()


async def phase(code):
    recorder = current_activity()
    if recorder:
        await recorder.phase(code)


async def fallback():
    recorder = current_activity()
    if recorder:
        await recorder.emit(uuid4(), "fallback", "map_unavailable", "succeeded")


class ActivityRecorder:
    def __init__(self, store: PlanningActivityStore, run_id, *, timeout=2):
        self.store, self.run_id, self.timeout = store, run_id, timeout
        self.lost = False
        self.active_phase = None

    async def emit(self, activity_id, kind, code, state, *, subject=None, count=None):
        try:
            async with asyncio.timeout(self.timeout):
                return await self.store.append(
                    self.run_id, activity_id, kind, code, state, subject=subject, count=count
                )
        except Exception:  # noqa: BLE001 - Activity failures cannot change business outcomes.
            self.lost = True
            return None

    async def phase(self, code):
        if self.active_phase and self.active_phase[1] == code:
            return
        if self.active_phase:
            activity_id, previous = self.active_phase
            await self.emit(activity_id, "phase", previous, "succeeded")
        activity_id = uuid4()
        self.active_phase = (activity_id, code)
        await self.emit(activity_id, "phase", code, "running")

    async def complete(self, *, failed=False):
        if self.active_phase:
            activity_id, code = self.active_phase
            # Saving is closed in the durable business terminal transaction.
            if code != "saving":
                await self.emit(activity_id, "phase", code, "failed" if failed else "succeeded")
            self.active_phase = None
        try:
            async with asyncio.timeout(self.timeout):
                await self.store.complete(self.run_id, lost=self.lost)
        except Exception:  # noqa: BLE001 - Activity failures cannot change business outcomes.
            self.lost = True
