"""Application configuration loaded from environment variables and .env."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field


def _parse_bool(raw: str | None, default: bool = False) -> bool:
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_cors_origins(raw: str | None) -> list[str]:
    if raw is None or raw.strip() == "":
        return ["*"]
    origins = [item.strip() for item in raw.split(",") if item.strip()]
    return origins or ["*"]


class Settings(BaseModel):
    """Typed runtime settings for the shared multi-workflow server."""

    app_name: str = "MI Workflow Server"
    db_enabled: bool = False
    database_url: str | None = None
    local_data_dir: Path = Field(default=Path(".local_data"))
    timezone: str = "Asia/Kolkata"
    api_key: str = ""
    cors_origins: list[str] = Field(default_factory=lambda: ["*"])


def get_settings() -> Settings:
    """Load shared server settings from .env (if present) and process env vars."""
    load_dotenv(override=False)

    return Settings(
        app_name=os.getenv("APP_NAME") or "MI Workflow Server",
        db_enabled=_parse_bool(os.getenv("DB_ENABLED"), default=False),
        database_url=os.getenv("DATABASE_URL") or None,
        local_data_dir=Path(os.getenv("LOCAL_DATA_DIR") or ".local_data"),
        timezone=os.getenv("TIMEZONE") or "Asia/Kolkata",
        api_key=(os.getenv("API_KEY") or "").strip(),
        cors_origins=_parse_cors_origins(os.getenv("CORS_ORIGINS")),
    )
