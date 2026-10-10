import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

from src.infrastructure.observability.metrics import get_metrics_provider, shutdown_metrics
from src.infrastructure.observability.tracing import configure_observability, current_trace_id
from src.presentation.error_handlers import register_exception_handlers
from src.presentation.routes import auth, conversations, health, trips


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        yield
    finally:
        shutdown_metrics()


def create_app() -> FastAPI:
    configure_observability("tripilot-api")
    app = FastAPI(title="Tripilot API", version="0.1.0", lifespan=lifespan)

    # CORS 配置
    origins = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def expose_trace_id(request, call_next):
        response = await call_next(request)
        trace_id = current_trace_id()
        if trace_id is not None:
            response.headers["X-Trace-Id"] = trace_id
        return response

    register_exception_handlers(app)
    app.include_router(health.router, prefix="/api/v1")
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(conversations.router, prefix="/api/v1")
    app.include_router(trips.router, prefix="/api/v1")

    FastAPIInstrumentor.instrument_app(
        app,
        meter_provider=get_metrics_provider(),
        http_capture_headers_server_request=[],
        http_capture_headers_server_response=[],
    )
    return app


app = create_app()
