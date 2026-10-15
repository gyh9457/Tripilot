from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.domain.exceptions import DomainError, ModelQuotaExceededError
from src.infrastructure.observability.diagnostics import sensitive_key


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        errors = []
        for error in exc.errors():
            safe = dict(error)
            if any(sensitive_key(part) for part in error.get("loc", ())):
                safe["input"] = "[REDACTED]"
                if "ctx" in safe:
                    safe["ctx"] = "[REDACTED]"
            elif "input" in safe and isinstance(safe["input"], (dict, list, tuple)):
                def protect_fields(value):
                    if isinstance(value, dict):
                        return {key: "[REDACTED]" if sensitive_key(key) else protect_fields(item) for key, item in value.items()}
                    if isinstance(value, (list, tuple)):
                        return [protect_fields(item) for item in value]
                    return value
                safe["input"] = protect_fields(safe["input"])
            errors.append(safe)
        return JSONResponse(status_code=422, content=jsonable_encoder({"detail": errors}))

    @app.exception_handler(DomainError)
    async def domain_error_handler(request: Request, exc: DomainError):
        return JSONResponse(
            status_code=exc.http_status,
            headers={"Retry-After": str(exc.retry_after)} if getattr(exc, "retry_after", None) else None,
            content={"error": exc.code, "message": str(exc), **({"reset_at": exc.reset_at.isoformat()} if isinstance(exc, ModelQuotaExceededError) else {"reset_at": exc.reset_at} if getattr(exc, "reset_at", None) else {}),
                **({"operation_id": str(exc.operation_id)} if getattr(exc, "operation_id", None) else {}),
                **({"run_id": str(exc.run_id)} if getattr(exc, "run_id", None) else {})},
        )