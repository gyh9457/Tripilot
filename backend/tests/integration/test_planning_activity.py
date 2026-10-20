import asyncio
from datetime import date
from uuid import uuid4
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy import select

from src.infrastructure.config import Settings
from src.infrastructure.persistence.models import (
    UserModel,
    ConversationModel,
    TripModel,
    PlanningOperationModel,
    PlanningRunModel,
)


@pytest.fixture
async def activity(db_engine):
    from src.infrastructure.persistence.planning_activity import SQLPlanningActivity
    from src.infrastructure.persistence.planning_operations import SQLPlanningOperations

    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    operations = SQLPlanningOperations(factory, Settings(_env_file=None), owner="activity-test")
    ids = {key: uuid4() for key in ("user", "conversation", "trip", "operation", "run")}
    from src.infrastructure.persistence.planning_operations import now_utc

    async with factory() as session, session.begin():
        session.add(
            UserModel(id=ids["user"], email=f"{ids['user']}@test.local", hashed_password="unused")
        )
        await session.flush()
        session.add(ConversationModel(id=ids["conversation"], user_id=ids["user"]))
        await session.flush()
        session.add(
            TripModel(
                id=ids["trip"],
                user_id=ids["user"],
                conversation_id=ids["conversation"],
                city="杭州",
                country="中国",
                start_date=date(2026, 1, 1),
                end_date=date(2026, 1, 1),
                current_run_id=ids["run"],
            )
        )
        await session.flush()
        session.add(
            PlanningOperationModel(
                operation_id=ids["operation"],
                user_id=ids["user"],
                conversation_id=ids["conversation"],
                kind="turn",
                fingerprint="x",
                state="running",
                trip_id=ids["trip"],
                run_id=ids["run"],
                owner_instance="activity-test",
                deadline=now_utc().replace(year=2030),
            )
        )
        await session.flush()
        session.add(
            PlanningRunModel(
                run_id=ids["run"],
                operation_id=ids["operation"],
                trip_id=ids["trip"],
                state="running",
                owner_instance="activity-test",
                deadline=now_utc().replace(year=2030),
                activity_version=1,
            )
        )
    notifications = []

    async def notify(event):
        # Notification may only expose a row already committed.
        async with factory() as session:
            from src.infrastructure.persistence.models import PlanningActivityEventModel

            assert await session.scalar(
                select(PlanningActivityEventModel).where(
                    PlanningActivityEventModel.run_id == ids["run"],
                    PlanningActivityEventModel.seq == event["seq"],
                )
            )
        notifications.append(event)

    return SQLPlanningActivity(factory, notify=notify), operations, ids, notifications


@pytest.mark.asyncio
async def test_concurrent_seq_idempotency_pagination_and_terminal_fencing(activity):
    store, operations, ids, notifications = activity
    activity_id = uuid4()
    first = await store.append(ids["run"], activity_id, "tool", "place_search", "running")
    duplicate = await store.append(ids["run"], activity_id, "tool", "place_search", "running")
    assert first == duplicate
    await asyncio.gather(
        *(store.append(ids["run"], uuid4(), "tool", "place_search", "running") for _ in range(8))
    )
    page = await store.activities(ids["trip"], ids["run"], ids["user"], after_seq=0, limit=3)
    assert [event["seq"] for event in page["items"]] == [1, 2, 3]
    assert page["next_seq"] == 3 and page["has_more"] and page["history_availability"] == "partial"
    assert len(notifications) == 9
    await operations.finish_run(ids["run"], error={"error": "test", "message": "failed"})
    assert await store.append(ids["run"], uuid4(), "phase", "saving", "running") is None
    page = await store.activities(ids["trip"], ids["run"], ids["user"], after_seq=100, limit=3)
    assert (
        page["items"] == []
        and page["next_seq"] == 100
        and not page["has_more"]
        and page["run_state"] == "failed"
    )


@pytest.mark.asyncio
async def test_owner_soft_delete_combinations_and_runs(activity):
    from src.domain.exceptions import PlanningAdmissionError

    store, operations, ids, _ = activity
    runs = await store.runs(ids["conversation"], ids["user"], limit=1)
    assert runs["items"][0]["run_id"] == str(ids["run"])
    assert runs["items"][0]["trigger_message_id"] is None
    for trip, run, user in [
        (ids["trip"], ids["run"], uuid4()),
        (uuid4(), ids["run"], ids["user"]),
        (ids["trip"], uuid4(), ids["user"]),
    ]:
        with pytest.raises(PlanningAdmissionError) as caught:
            await store.activities(trip, run, user)
        assert caught.value.http_status == 404
    async with operations.factory() as session, session.begin():
        from src.infrastructure.persistence.planning_operations import now_utc

        conv = await session.get(ConversationModel, ids["conversation"])
        conv.deleted_at = now_utc()
    with pytest.raises(PlanningAdmissionError) as caught:
        await store.runs(ids["conversation"], ids["user"])
    assert caught.value.http_status == 404
    with pytest.raises(PlanningAdmissionError):
        await store.activities(ids["trip"], ids["run"], ids["user"])


@pytest.mark.asyncio
async def test_final_saving_closes_with_business_terminal_and_rejects_concurrent_tail(activity):
    from uuid import uuid5

    store, operations, ids, notifications = activity
    await store.append(ids["run"], uuid5(ids["run"], "queued"), "phase", "queued", "running")
    await store.append(ids["run"], uuid5(ids["run"], "queued"), "phase", "queued", "succeeded")
    saving = uuid4()
    await store.append(ids["run"], saving, "phase", "saving", "running")
    await store.complete(ids["run"])
    await operations.finish_run(ids["run"], error={"error": "test", "message": "failed"})
    page = await store.activities(ids["trip"], ids["run"], ids["user"])
    assert page["items"][-1]["activity_id"] == str(saving)
    assert page["items"][-1]["state"] == "failed"
    assert page["history_availability"] == "available"
    assert await store.append(ids["run"], uuid4(), "tool", "map_query", "running") is None


@pytest.mark.asyncio
async def test_missing_queue_capture_cannot_be_marked_complete(activity):
    store, operations, ids, _ = activity
    await store.complete(ids["run"])
    await operations.finish_run(ids["run"], error={"error": "test", "message": "failed"})
    page = await store.activities(ids["trip"], ids["run"], ids["user"])
    assert page["history_availability"] == "partial"


@pytest.mark.asyncio
async def test_terminal_activity_failure_does_not_reverse_business_terminal(activity, monkeypatch):
    store, operations, ids, _ = activity
    from src.infrastructure.persistence import planning_activity
    await store.append(ids['run'], uuid4(), 'phase', 'saving', 'running')
    def broken(session, run, *args, **kwargs):
        run.activity_seq += 1
        raise ValueError('synthetic recording failure')
    monkeypatch.setattr(planning_activity, 'append_in_session', broken)
    assert await operations.finish_run(ids['run'], error={'error':'test','message':'failed'})
    page = await store.activities(ids['trip'], ids['run'], ids['user'])
    assert page['run_state'] == 'failed' and page['history_availability'] == 'partial'


async def test_runs_resolve_backfilled_baseline_version_even_without_operation_result(activity):
    from src.infrastructure.persistence.models import ItineraryVersionModel

    store, operations, ids, _ = activity
    version_id = uuid4()
    async with operations.factory.begin() as session:
        op = await session.get(PlanningOperationModel, ids['operation'])
        run = await session.get(PlanningRunModel, ids['run'])
        op.state = run.state = 'succeeded'
        assert op.result_version_id is None
        session.add(ItineraryVersionModel(id=version_id, trip_id=ids['trip'], sequence=1,
                                         snapshot={}, change_kind='baseline', run_id=run.run_id))
    page = await store.runs(ids['conversation'], ids['user'])
    assert page['items'][0]['result_version_id'] == str(version_id)
    assert page['items'][0]['no_change'] is False
