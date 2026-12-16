"""Attendance-specific configuration loaded from environment variables."""

from __future__ import annotations

import os

from dotenv import load_dotenv
from pydantic import BaseModel
from sqlalchemy.engine import make_url


def _parse_int(raw: str | None, default: int) -> int:
    if raw is None or raw.strip() == "":
        return default
    return int(raw.strip())


def _parse_float(raw: str | None, default: float) -> float:
    if raw is None or raw.strip() == "":
        return default
    return float(raw.strip())


class AttendanceSettings(BaseModel):
    """Configuration isolated to the WFO/WFH attendance workflow."""

    db_name: str = "mi_attendance"
    database_url: str | None = None
    wfo_min_minutes: int = 0
    wfo_target_percent: float = 60.0
    auto_close_max_hours: int = 9

    def resolved_db_url(self, core_database_url: str | None) -> str | None:
        """Return the PostgreSQL URL for the dedicated attendance database."""
        if self.database_url:
            return self.database_url
        if not core_database_url:
            return None
        parsed = make_url(core_database_url)
        return parsed.set(database=self.db_name).render_as_string(hide_password=False)


def get_attendance_settings() -> AttendanceSettings:
    """Load attendance workflow settings from .env and process env vars."""
    load_dotenv(override=False)

    return AttendanceSettings(
        db_name=os.getenv("ATTENDANCE_DB_NAME") or "mi_attendance",
        database_url=os.getenv("ATTENDANCE_DATABASE_URL") or None,
        wfo_min_minutes=_parse_int(os.getenv("WFO_MIN_MINUTES"), default=0),
        wfo_target_percent=_parse_float(os.getenv("WFO_TARGET_PERCENT"), default=60.0),
        auto_close_max_hours=_parse_int(os.getenv("AUTO_CLOSE_MAX_HOURS"), default=9),
    )
