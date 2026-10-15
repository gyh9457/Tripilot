import pytest
from unittest.mock import AsyncMock
from uuid import uuid4
from src.domain.interfaces.planning_operations import PlanningOperation


@pytest.mark.asyncio
async def test_completed_parse_replay_does_not_call_extractor_or_dispatch():
    from src.application.use_cases.planning_operation_use_cases import PlanningOperationUseCases
    from src.domain.value_objects.requirement import ParsedRequirement
    from src.domain.value_objects.preferences import TravelPreferences
    from src.application.operation_codec import encode
    operation_id, user_id = uuid4(), uuid4()
    parsed = ParsedRequirement(None, None, TravelPreferences(), intent="off_topic")
    operations = AsyncMock()
    operations.reserve.return_value = PlanningOperation(operation_id, "succeeded", response={"parsed": encode(parsed)}, response_status=200)
    extractor = AsyncMock()
    result = await PlanningOperationUseCases(operations, AsyncMock(), extractor, AsyncMock()).parse(user_id, operation_id, "hello")
    assert result.intent == "off_topic"
    extractor.parse.assert_not_awaited()
