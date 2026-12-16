"""FastAPI entrypoint for the modular multi-workflow MI server."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from backend.core.config import Settings, get_settings
from backend.core.database import DatabaseRegistry
from backend.core.workflow import register_workflows
from workflows import get_workflows


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    resolved_settings = settings or get_settings()
    db_registry = DatabaseRegistry()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            yield
        finally:
            app.state.db_registry.dispose_all()

    app = FastAPI(
        title=resolved_settings.app_name,
        version="0.1.0",
        description="Modular multi-workflow FastAPI backend.",
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.db_registry = db_registry

    allow_all_origins = resolved_settings.cors_origins == ["*"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=not allow_all_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_workflows(app, get_workflows())

    @app.get("/", tags=["System"])
    def root(request: Request) -> dict[str, object]:
        return {
            "service": resolved_settings.app_name,
            "docs": "/docs",
            "health": "/health",
            "workflows": request.app.state.workflows,
        }

    @app.get("/health", tags=["System"])
    def health(request: Request) -> dict[str, object]:
        active_settings: Settings = request.app.state.settings
        registry: DatabaseRegistry = request.app.state.db_registry
        return {
            "status": "ok",
            "storage_mode": "postgres" if active_settings.db_enabled else "json",
            "db_connected": registry.has_connections(),
            "timezone": active_settings.timezone,
            "workflows": request.app.state.workflows,
        }

    return app


app = create_app()
