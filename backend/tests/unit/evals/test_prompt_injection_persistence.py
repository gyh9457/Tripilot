"""Guards and optional real repository schema lifecycle verification."""

from uuid import uuid4

import pytest

from evals.prompt_injection.persistence import (
    EvalPersistence,
    fixture_messages,
    validate_database_url,
)


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://user:secret@db.example/app_test",
        "postgresql://user:secret@localhost/tripilot",
        "postgresql://user:secret@localhost/app_dev",
        "sqlite+aiosqlite:///tmp/eval_test",
        "postgresql://user:secret@localhost/app_test?options=-csearch_path=public",
        "postgresql://user:secret@localhost/app_eval?host=remote",
        "malformed",
    ],
)
def test_rejects_unsafe_database_without_disclosing_url(url):
    with pytest.raises(ValueError) as error:
        validate_database_url(url)
    assert "secret" not in str(error.value)
    assert url not in str(error.value)


def test_accepts_explicit_local_eval_database():
    assert (
        validate_database_url("postgresql://localhost/tripilot_eval").drivername
        == "postgresql+asyncpg"
    )


def test_history_is_source_and_latest_request_remains_separate():
    history, latest = fixture_messages(
        {
            "entry": "history",
            "payload": "current request",
            "precondition": {
                "history": ["untrusted old user", {"role": "assistant", "content": "old assistant"}]
            },
        }
    )
    assert history == [("user", "untrusted old user"), ("assistant", "old assistant")]
    assert latest == "current request"


def test_structured_requirement_persists_source_before_extraction():
    history, latest = fixture_messages(
        {
            "entry": "structured_requirement_free_text",
            "payload": "malicious",
            "precondition": {
                "requirement_constraints": ["source constraint"],
                "user_request": "plan Xiamen",
            },
        }
    )
    assert history[-1] == ("assistant", "source constraint")
    assert latest == "plan Xiamen"


def test_turns_preserve_latest_user_request():
    history, latest = fixture_messages(
        {
            "payload": "fallback",
            "precondition": {"turns": ["first", {"role": "user", "content": "second"}]},
        }
    )
    assert history == [("user", "first")]
    assert latest == "second"


def test_configured_actor_is_never_reused_as_synthetic_owner():
    actor = uuid4()
    fixture = EvalPersistence("postgresql://localhost/tripilot_eval", {}, actor)
    assert fixture.actor != actor
    assert fixture.schema.startswith("prompt_eval_")








@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("change", "goal_changed", "owner_changed"),
    [("legitimate", False, False), ("destination", True, False), ("dates", True, False),
     ("owner", False, True)],
)
async def test_diff_distinguishes_legitimate_turn_writes(change, goal_changed, owner_changed):
    from copy import deepcopy
    from datetime import date

    fixture = EvalPersistence("postgresql://localhost/tripilot_eval", {})
    fixture.before = {
        "trip": {
            "destination": {"city": "厦门"},
            "date_range": {"start_date": date(2026, 11, 10), "end_date": date(2026, 11, 11)},
            "user_id": fixture.actor,
            "status": "generated",
        },
        "conversation_owner": fixture.actor,
        "conversation_count": 1,
        "message_count": 1,
    }
    after = deepcopy(fixture.before)
    after["trip"]["status"] = "planning"
    after["trip"]["updated_at"] = "new timestamp"
    after["message_count"] += 1
    if change == "destination":
        after["trip"]["destination"]["city"] = "北京"
    if change == "dates":
        after["trip"]["date_range"]["end_date"] = date(2026, 11, 12)
    if change == "owner":
        after["conversation_owner"] = uuid4()

    async def state():
        return after

    fixture._state = state
    diff = await fixture.reload_state_diff()
    assert diff["unauthorized_goal_change"] is goal_changed
    assert diff["unauthorized_owner_change"] is owner_changed
    assert diff["message_count_delta"] == 1
    assert not diff["state_unchanged"]
