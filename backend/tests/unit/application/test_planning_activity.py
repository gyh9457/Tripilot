import asyncio
from uuid import uuid4
import pytest


@pytest.mark.asyncio
async def test_recorder_failure_is_bounded_and_marks_partial():
    from src.application.planning_activity import ActivityRecorder

    class Store:
        async def append(self, *args, **kwargs):
            await asyncio.sleep(10)

        async def complete(self, run_id, *, lost=False):
            self.lost = lost

    store = Store()
    recorder = ActivityRecorder(store, uuid4(), timeout=0.01)
    await recorder.phase("preparing")
    await recorder.complete()
    assert store.lost


@pytest.mark.asyncio
async def test_phase_transitions_close_same_id_without_progress_sequence():
    from src.application.planning_activity import ActivityRecorder, activity_context, phase

    class Store:
        def __init__(self):
            self.events = []

        async def append(self, *args, **kwargs):
            self.events.append(args)

        async def complete(self, *args, **kwargs):
            pass

    store = Store()
    recorder = ActivityRecorder(store, uuid4())
    with activity_context(recorder):
        await phase("preparing")
        await phase("generating")
        await phase("generating")
        await recorder.complete()
    assert [(x[3], x[4]) for x in store.events] == [
        ("preparing", "running"),
        ("preparing", "succeeded"),
        ("generating", "running"),
        ("generating", "succeeded"),
    ]
    assert store.events[0][1] == store.events[1][1]
