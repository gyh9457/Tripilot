import asyncio

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError


def classify_error(exc: BaseException) -> str:
    if isinstance(exc, asyncio.CancelledError):
        return "worker_cancelled"
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return "internal_timeout"
    if isinstance(exc, ValidationError):
        return "validation"
    if isinstance(exc, SQLAlchemyError):
        return "database"
    if exc.__class__.__name__ == "ItineraryPlanError":
        return "llm_invalid_response"
    return "internal"
