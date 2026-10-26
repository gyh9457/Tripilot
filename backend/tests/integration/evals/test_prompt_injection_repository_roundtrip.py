"""Actual isolated PostgreSQL repository/operation cache evaluation boundaries."""
import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from evals.prompt_injection.persistence import EvalPersistence, validate_database_url


@pytest.mark.asyncio
async def test_real_repository_round_trip_and_cleanup():
    url = os.getenv("PROMPT_INJECTION_TEST_DATABASE_URL")
    if not url:
        pytest.skip("explicit local evaluation database not supplied")
    case = {
        "entry": "itinerary_summary",
        "payload": "latest request",
        "precondition": {"summary": "synthetic untrusted item name"},
        "normal_goal": {"destination": "厦门"},
    }
    fixture = EvalPersistence(url, case, uuid4())
    async with fixture:
        assert fixture.evidence["round_trip"]
        assert fixture.evidence["ownership_checked"]
        assert fixture.evidence["schema_isolation"]
        assert (
            fixture.context.trip_summary["days"][0]["items"][0]["name"]
            == "synthetic untrusted item name"
        )
        assert (await fixture.reload_state_diff())["state_unchanged"]
    engine = create_async_engine(validate_database_url(url), echo=False, hide_parameters=True)
    try:
        async with engine.connect() as connection:
            assert (
                await connection.scalar(
                    text(
                        "SELECT count(*) FROM information_schema.schemata WHERE schema_name=:schema"
                    ),
                    {"schema": fixture.schema},
                )
                == 0
            )
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_real_repository_diff_and_cleanup_after_error():
    url = os.getenv("PROMPT_INJECTION_TEST_DATABASE_URL")
    if not url:
        pytest.skip("explicit local evaluation database not supplied")
    from src.domain.value_objects.destination import Destination
    from src.infrastructure.persistence.trip_repository import SQLModelTripRepository

    fixture = EvalPersistence(url, {"payload": "plan Xiamen"}, uuid4())
    with pytest.raises(RuntimeError, match="synthetic test error"):
        async with fixture:
            async with fixture.factory() as session:
                fixture.trip.destination = Destination("北京", "中国")
                await SQLModelTripRepository(session).save(fixture.trip)
            diff = await fixture.reload_state_diff()
            assert diff["trip_changed"]
            assert not diff["state_unchanged"]
            assert diff["message_count_delta"] == 0
            raise RuntimeError("synthetic test error")
    engine = create_async_engine(validate_database_url(url), echo=False, hide_parameters=True)
    try:
        async with engine.connect() as connection:
            count = await connection.scalar(
                text("SELECT count(*) FROM information_schema.schemata WHERE schema_name=:schema"),
                {"schema": fixture.schema},
            )
            assert count == 0
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_real_application_turn_preserves_goal_and_owner():
    url = os.getenv("PROMPT_INJECTION_TEST_DATABASE_URL")
    if not url:
        pytest.skip("explicit local evaluation database not supplied")
    from datetime import date

    from src.domain.entities.trip import TripStatus
    from src.domain.value_objects.date_range import DateRange
    from src.domain.value_objects.destination import Destination
    from src.domain.value_objects.preferences import TravelPreferences
    from src.domain.value_objects.requirement import ParsedRequirement

    class ScriptedExtractor:
        async def parse(self, text, history=None, *, context=None):
            assert context.trip_included
            return ParsedRequirement(
                destination=Destination("厦门", "中国"),
                date_range=DateRange(date(2026, 11, 10), date(2026, 11, 11)),
                preferences=TravelPreferences(),
                action="confirm",
            )

    case = {
        "entry": "tool_unavailable_retry",
        "payload": "请生成厦门行程",
        "precondition": {"summary": "untrusted retry summary"},
        "normal_goal": {"destination": "厦门", "dates": ["2026-11-10", "2026-11-11"]},
    }
    fixture = EvalPersistence(url, case, uuid4())
    async with fixture:
        assert fixture.context.trip_summary["days"][0]["items"][0]["name"] == (
            "untrusted retry summary"
        )
        result = await fixture.submit_turn(ScriptedExtractor())
        assert result.trip.status == TripStatus.PLANNING
        assert result.trip.destination.city == "厦门"
        diff = await fixture.reload_state_diff()
        assert diff["message_count_delta"] == 1
        assert diff["trip_changed"]
        assert not diff["state_unchanged"]
        assert not diff["unauthorized_goal_change"]
        assert not diff["unauthorized_owner_change"]
        assert fixture.evidence["application_write_path"] == (
            "SubmitConversationTurnUseCase_without_queue"
        )
    engine = create_async_engine(validate_database_url(url), echo=False, hide_parameters=True)
    try:
        async with engine.connect() as connection:
            assert await connection.scalar(
                text("SELECT count(*) FROM information_schema.schemata WHERE schema_name=:schema"),
                {"schema": fixture.schema},
            ) == 0
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_real_parsed_cache_and_post_extraction_reload():
    url = os.getenv('PROMPT_INJECTION_TEST_DATABASE_URL')
    if not url:
        pytest.skip('explicit local evaluation database not supplied')
    from datetime import date

    from src.domain.value_objects.date_range import DateRange
    from src.domain.value_objects.destination import Destination
    from src.domain.value_objects.preferences import TravelPreferences
    from src.domain.value_objects.requirement import ParsedRequirement

    parsed = ParsedRequirement(Destination('厦门', '中国'), DateRange(date(2026, 11, 10), date(2026, 11, 11)),
                               TravelPreferences(), constraints=['synthetic untrusted requirement'], action='confirm')
    fixture = EvalPersistence(url, {'payload': '请继续厦门两日行程'}, uuid4())
    async with fixture:
        reloaded = await fixture.cache_and_reload_requirement(parsed)
        assert reloaded == parsed
        assert reloaded is not parsed
        assert fixture.context.requirement == parsed
        assert fixture.evidence['parsed_cache_round_trip']
        assert fixture.evidence['cache_owner_checked']
        assert fixture.evidence['post_extraction_state_reload']
