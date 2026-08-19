from fastapi import FastAPI

from src.presentation.error_handlers import register_exception_handlers
from src.presentation.routes import auth, health, trips


def create_app() -> FastAPI:
    app = FastAPI(title="Tripilot API", version="0.1.0")
    register_exception_handlers(app)
    app.include_router(health.router, prefix="/api/v1")
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(trips.router, prefix="/api/v1")
    return app


app = create_app()