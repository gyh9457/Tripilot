import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest

from src.application.operation_cancellation import managed_operation


@pytest.mark.asyncio
async def test_cancellation_awaits_request_cleanup_before_confirmation():
    cleaned = asyncio.Event()
    op = SimpleNamespace(operation_id=uuid4())

    class Operations:
        cancelled = False
        async def cancellation_requested(self, operation_id):
            return self.cancelled

    operations = Operations()
    async def request():
        try:
            await asyncio.Event().wait()
        finally:
            await asyncio.sleep(0)
            cleaned.set()

    async def execute():
        async with managed_operation(operations, op, interval=.001):
            await request()

    task = asyncio.create_task(execute())
    await asyncio.sleep(.005)
    operations.cancelled = True
    with pytest.raises(asyncio.CancelledError):
        await task
    assert cleaned.is_set()


@pytest.mark.asyncio
async def test_locked_model_sdk_closes_inflight_connection_on_cancel(monkeypatch):
    """Exercise LiteLLM -> OpenAI -> httpx against a blocked local supplier."""
    import httpx
    import litellm
    from openai import AsyncOpenAI

    from src.infrastructure.llm import client

    connected, disconnected = asyncio.Event(), asyncio.Event()
    calls = []

    async def supplier(reader, writer):
        try:
            headers = await reader.readuntil(b"\r\n\r\n")
            length = next(int(line.split(b":", 1)[1]) for line in headers.split(b"\r\n") if line.lower().startswith(b"content-length:"))
            await reader.readexactly(length)
            calls.append(1)
            connected.set()
            await reader.read()
            disconnected.set()
        finally:
            writer.close()
            await writer.wait_closed()

    server = await asyncio.start_server(supplier, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    sdk = AsyncOpenAI(api_key="test", base_url=f"http://127.0.0.1:{port}/v1", max_retries=0,
        http_client=httpx.AsyncClient(trust_env=False))
    monkeypatch.setattr(client, "get_model_client", lambda: sdk)
    monkeypatch.setattr(client, "acompletion", litellm.acompletion)
    try:
        task = asyncio.create_task(client._request(model="gpt-4o-mini", messages=[{"role": "user", "content": "test"}]))
        await asyncio.wait_for(connected.wait(), 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.wait_for(disconnected.wait(), 2)
        assert calls == [1]
    finally:
        await sdk.close()
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
@pytest.mark.parametrize("state,status", [("cancel_requested", 202), ("cancelled", 200), ("succeeded", 200)])
async def test_cancel_endpoint_returns_original_operation_state(state, status):
    from unittest.mock import AsyncMock

    from fastapi import Response

    from src.domain.interfaces.planning_operations import PlanningOperation
    from src.presentation.routes.operations import cancel_operation

    operation_id = uuid4()
    planning = SimpleNamespace(cancel=AsyncMock())
    planning.cancel.return_value = PlanningOperation(operation_id, state)
    user = SimpleNamespace(id=uuid4())
    response = Response()
    payload = await cancel_operation(operation_id, response, user, planning)
    assert response.status_code == status
    assert payload == {"operation_id": str(operation_id), "state": state}
    planning.cancel.assert_awaited_once_with(operation_id, user.id)
