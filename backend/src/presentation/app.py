import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.presentation.error_handlers import register_exception_handlers
from src.presentation.routes import auth, conversations, health, trips


def create_app() -> FastAPI:
    app = FastAPI(title="Tripilot API", version="0.1.0")

    # CORS 配置
    origins = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)
    app.include_router(health.router, prefix="/api/v1")
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(conversations.router, prefix="/api/v1")
    app.include_router(trips.router, prefix="/api/v1")
    return app


app = create_app()