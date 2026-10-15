"""Each supplier call/session acquires a shared permit before quota consumption."""
import asyncio
from contextlib import asynccontextmanager

from src.application.cleanup import finish_cleanup
from src.application.operation_context import current_operation
from src.domain.exceptions import PlanningAdmissionError
from src.infrastructure.config import settings
from src.infrastructure.persistence.planning_operations import get_planning_operations


@asynccontextmanager
async def external_permit(kind):
    operations = get_planning_operations()
    op = current_operation()
    operation_id = op.operation_id if op else None
    token = None
    try:
        async with asyncio.timeout(settings.planning_permit_wait_seconds):
            while token is None:
                token = await operations.acquire_permit(kind, operation_id)
                if token is None:
                    await asyncio.sleep(0.05)
    except TimeoutError as exc:
        raise PlanningAdmissionError("external_capacity_unavailable", operation_id=operation_id) from exc
    try:
        yield
    finally:
        await finish_cleanup(operations.release_permit(token), settings.database_pool_timeout_seconds + 1)
