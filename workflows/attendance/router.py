"""FastAPI routes for the WFH / WFO attendance workflow."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from backend.core.config import Settings, get_settings
from backend.core.database import DatabaseRegistry
from backend.core.security import verify_api_key
from workflows.attendance.config import AttendanceSettings, get_attendance_settings
from workflows.attendance.repository import (
    AttendanceRepository,
    JsonFileAttendanceRepository,
    PostgresAttendanceRepository,
)
from workflows.attendance.schemas import (
    CalendarMonthResponse,
    DashboardResponse,
    DayMutationResponse,
    DayOverrideInput,
    QuarterDetailResponse,
    ShortcutActionResponse,
    StatusResponse,
)
from workflows.attendance.service import AttendanceService

router = APIRouter(
    tags=["Attendance"],
    dependencies=[Depends(verify_api_key)],
)


def _get_attendance_settings(request: Request) -> AttendanceSettings:
    cached = getattr(request.app.state, "attendance_settings", None)
    if cached is not None:
        return cached
    loaded = get_attendance_settings()
    request.app.state.attendance_settings = loaded
    return loaded


def get_attendance_repository(request: Request) -> Iterator[AttendanceRepository]:
    """Resolve the active repository (local JSON while DB_ENABLED=false, else request-scoped Postgres)."""
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    if settings.db_enabled:
        att_settings = _get_attendance_settings(request)
        db_url = att_settings.resolved_db_url(settings.database_url)
        if not db_url:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="DB_ENABLED=true requires DATABASE_URL or ATTENDANCE_DATABASE_URL",
            )
        registry: DatabaseRegistry = request.app.state.db_registry
        session_factory = registry.get_session_factory("attendance", db_url)
        db = session_factory()
        try:
            yield PostgresAttendanceRepository(db)
        finally:
            db.close()
        return

    cached = getattr(request.app.state, "attendance_repo", None)
    if cached is None:
        cached = JsonFileAttendanceRepository(settings.local_data_dir / "attendance.json")
        request.app.state.attendance_repo = cached
    yield cached


def get_attendance_service(
    request: Request,
    repo: AttendanceRepository = Depends(get_attendance_repository),
) -> AttendanceService:
    """Build an AttendanceService bound to the active settings and optional test clock."""
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    att_settings = _get_attendance_settings(request)
    clock = getattr(request.app.state, "attendance_clock", None)
    return AttendanceService(
        repo=repo,
        settings=settings,
        attendance_settings=att_settings,
        clock=clock,
    )


@router.post("/check-in", response_model=ShortcutActionResponse)
def check_in(
    service: AttendanceService = Depends(get_attendance_service),
) -> ShortcutActionResponse:
    """Start the in-office timer for today (called by iPhone Shortcut on arrival)."""
    return service.check_in()


@router.post("/check-out", response_model=ShortcutActionResponse)
def check_out(
    service: AttendanceService = Depends(get_attendance_service),
) -> ShortcutActionResponse:
    """Stop the active in-office timer (called by iPhone Shortcut on departure)."""
    return service.check_out()


@router.post("/toggle", response_model=ShortcutActionResponse)
def toggle_attendance(
    service: AttendanceService = Depends(get_attendance_service),
) -> ShortcutActionResponse:
    """Single-endpoint toggle for one-tap iPhone Shortcuts."""
    return service.toggle()


@router.get("/status", response_model=StatusResponse)
def get_status(
    service: AttendanceService = Depends(get_attendance_service),
) -> StatusResponse:
    """Get current in-office status, active timer, and today's sessions."""
    return service.get_status()


@router.get("/dashboard", response_model=DashboardResponse)
def get_dashboard(
    year: int | None = Query(default=None, ge=2000, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    service: AttendanceService = Depends(get_attendance_service),
) -> DashboardResponse:
    """Load the live timer and selected month in one authenticated request."""
    return service.get_dashboard(year, month)


@router.get("/calendar", response_model=CalendarMonthResponse)
def get_calendar(
    year: int | None = Query(default=None, ge=2000, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    service: AttendanceService = Depends(get_attendance_service),
) -> CalendarMonthResponse:
    """Get calendar days for a month plus its quarter WFO percentage summary."""
    return service.get_calendar_month(year=year, month=month)


@router.get("/quarter", response_model=QuarterDetailResponse)
def get_quarter(
    year: int | None = Query(default=None, ge=2000, le=2100),
    quarter: int | None = Query(default=None, ge=1, le=4),
    service: AttendanceService = Depends(get_attendance_service),
) -> QuarterDetailResponse:
    """Get full quarterly WFO percentage metrics and monthly breakdown."""
    return service.get_quarter_detail(year=year, quarter=quarter)


@router.put("/days/{day_date}", response_model=DayMutationResponse)
def set_day_override(
    day_date: date,
    payload: DayOverrideInput,
    service: AttendanceService = Depends(get_attendance_service),
) -> DayMutationResponse:
    """Manually mark a day as office, leave, holiday, office_work, or wfh."""
    return service.set_day_override(
        day_date=day_date,
        status=payload.status,
        note=payload.note,
    )


@router.delete("/days/{day_date}/override", response_model=DayMutationResponse)
def clear_day_override(
    day_date: date,
    service: AttendanceService = Depends(get_attendance_service),
) -> DayMutationResponse:
    """Remove a manual override and revert the day to automatic tracking."""
    return service.clear_day_override(day_date=day_date)


@router.delete("/days/{day_date}/sessions/{session_id}", response_model=DayMutationResponse)
def delete_session(
    day_date: date,
    session_id: str,
    service: AttendanceService = Depends(get_attendance_service),
) -> DayMutationResponse:
    """Delete a single active or completed office session."""
    result = service.delete_session(day_date, session_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Session not found on this date.")
    return result
