"""Pydantic schemas for the attendance workflow."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from workflows.attendance.enums import CalendarDisplayStatus, DayStatus


class DayRecord(BaseModel):
    """Persisted per-day record from storage."""

    day_date: date
    manual_status: DayStatus | None = None
    note: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class SessionRecord(BaseModel):
    """Persisted office check-in/out session from storage."""

    id: str
    day_date: date
    check_in_at: datetime
    check_out_at: datetime | None = None
    duration_seconds: int | None = None
    auto_closed: bool = False


class DayOverrideInput(BaseModel):
    """Payload to manually mark or correct a calendar day's status."""

    status: DayStatus
    note: str | None = Field(default=None, max_length=500)


class ShortcutActionResponse(BaseModel):
    """Concise response tailored for iPhone Shortcuts notifications."""

    action: Literal[
        "checked_in",
        "already_checked_in",
        "checked_out",
        "no_active_session",
    ]
    date: date
    is_in_office: bool
    checked_in_at: datetime | None = None
    checked_out_at: datetime | None = None
    session_minutes: int = 0
    today_minutes: int = 0
    day_status: CalendarDisplayStatus
    message: str


class ActiveSessionResponse(BaseModel):
    """Active in-office session with live elapsed seconds."""

    id: str
    day_date: date
    check_in_at: datetime
    elapsed_seconds: int


class StatusResponse(BaseModel):
    """Live attendance status for today."""

    is_in_office: bool
    today: date
    timezone: str
    active_session: ActiveSessionResponse | None = None
    today_total_seconds: int
    today_day_status: CalendarDisplayStatus
    today_sessions: list[SessionRecord]


class CalendarDayResponse(BaseModel):
    """Single day payload rendered in the calendar UI."""

    date: date
    day_of_week: int
    is_weekend: bool
    is_today: bool
    is_future: bool
    effective_status: CalendarDisplayStatus
    manual_status: DayStatus | None = None
    auto_status: DayStatus | None = None
    is_overridden: bool
    note: str | None = None
    total_office_seconds: int
    total_office_minutes: int
    sessions: list[SessionRecord]


class QuarterSummaryResponse(BaseModel):
    """Quarterly WFO compliance metrics (both QTD and full-quarter)."""

    year: int
    quarter: int
    start_date: date
    end_date: date
    as_of_date: date
    target_percentage: float
    total_weekdays_qtd: int
    leave_days_qtd: int
    holiday_days_qtd: int
    working_days_qtd: int
    wfo_days_qtd: int
    qtd_percentage: float
    total_weekdays_full: int
    leave_days_full: int
    holiday_days_full: int
    working_days_full: int
    wfo_days_full: int
    full_quarter_percentage: float
    office_days_qtd: int
    office_work_days_qtd: int
    wfh_days_qtd: int
    office_days_full: int
    office_work_days_full: int
    wfh_days_full: int
    remaining_weekdays: int
    days_needed_for_target: int
    total_office_minutes: int


class CalendarMonthResponse(BaseModel):
    """Month calendar payload paired with its enclosing quarter summary."""

    year: int
    month: int
    quarter: int
    days: list[CalendarDayResponse]
    quarter_summary: QuarterSummaryResponse


class DashboardResponse(BaseModel):
    status: StatusResponse
    calendar: CalendarMonthResponse


class DayMutationResponse(BaseModel):
    """Response returned after updating or resetting a day override."""

    day: CalendarDayResponse
    quarter_summary: QuarterSummaryResponse


class QuarterMonthBreakdown(BaseModel):
    """Per-month attendance breakdown inside a quarter."""

    month: int
    label: str
    working_days_qtd: int
    wfo_days_qtd: int
    qtd_percentage: float
    working_days_full: int
    wfo_days_full: int
    full_quarter_percentage: float
    office_days: int
    office_work_days: int
    leave_days: int
    holiday_days: int
    wfh_days: int
    total_office_minutes: int


class QuarterDetailResponse(BaseModel):
    """Detailed quarterly report with monthly breakdown."""

    summary: QuarterSummaryResponse
    months: list[QuarterMonthBreakdown]
