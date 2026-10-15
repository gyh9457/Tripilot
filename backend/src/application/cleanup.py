"""Finite DB cleanup survives repeated cancellation of its calling task."""
import asyncio

from anyio import CancelScope


async def finish_cleanup(awaitable, timeout_seconds):
    async def complete():
        async with asyncio.timeout(timeout_seconds):
            return await awaitable

    cleanup = asyncio.create_task(complete())
    cancelled = False
    with CancelScope(shield=True):
        while True:
            try:
                result = await asyncio.shield(cleanup)
                break
            except asyncio.CancelledError:
                cancelled = True
                if cleanup.done():
                    result = cleanup.result()
                    break
    if cancelled:
        raise asyncio.CancelledError
    return result
