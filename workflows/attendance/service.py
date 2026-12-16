"""Business logic for WFO/WFH attendance tracking and quarterly metrics."""

from __future__ import annotations

import math
from calendar import month_abbr, monthrange
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Callable
from zoneinfo import ZoneInfo

from backend.core.config import Settings
from workflows.attendance.config import AttendanceSettings, get_attendance_settings
from workflows.attendance.enums import CalendarDisplayStatus, DayStatus
from workflows.attendance.repository import AttendanceRepository
from workflows.attendance.schemas import (
    ActiveSessionResponse,
    CalendarDayResponse,
    CalendarMonthResponse,
    DashboardResponse,
    DayMutationResponse,
    DayRecord,
    QuarterDetailResponse,
    QuarterMonthBreakdown,
    QuarterSummaryResponse,
    SessionRecord,
    ShortcutActionResponse,
    StatusResponse,
)


NON_WORKING = {CalendarDisplayStatus.LEAVE, CalendarDisplayStatus.HOLIDAY}


def quarter_for_month(month: int) -> int:
    """Return quarter number (1..4) for a calendar month (1..12)."""
    return (month - 1) // 3 + 1


def quarter_bounds(year: int, quarter: int) -> tuple[date, date]:
    """Return inclusive (start_date, end_date) for a given year and quarter (1..4)."""
    start_month = (quarter - 1) * 3 + 1
    end_month = start_month + 2
    last_day = monthrange(year, end_month)[1]
    return date(year, start_month, 1), date(year, end_month, last_day)


class AttendanceService:
    """Coordinates iPhone Shortcut check-ins/outs, calendar state, and quarter metrics."""

    def __init__(
        self,
        repo: AttendanceRepository,
        settings: Settings,
        attendance_settings: AttendanceSettings | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._repo = repo
        self._settings = settings
        self._attendance_settings = attendance_settings or get_attendance_settings()
        self._tz = ZoneInfo(settings.timezone)
        self._clock = clock or (lambda: datetime.now(self._tz))

    def _now(self) -> datetime:
        current = self._clock()
        if current.tzinfo is None:
            return current.replace(tzinfo=self._tz)
        return current.astimezone(self._tz)

    def _auto_close_cutoff(self, check_in_at: datetime, day_date: date) -> datetime:
        local_in = check_in_at.astimezone(self._tz)
        end_of_day = datetime.combine(day_date, time(23, 59, 59), tzinfo=self._tz)
        max_out = local_in + timedelta(
            hours=self._attendance_settings.auto_close_max_hours
        )
        cutoff = min(max_out, end_of_day)
        return max(cutoff, local_in)

    def _session_seconds(self, session: SessionRecord, now: datetime) -> int:
        if session.duration_seconds is not None:
            return max(0, session.duration_seconds)
        if session.check_out_at is not None:
            return max(0, int((session.check_out_at - session.check_in_at).total_seconds()))
        if session.day_date < now.date():
            cutoff = self._auto_close_cutoff(session.check_in_at, session.day_date)
            return max(0, int((cutoff - session.check_in_at).total_seconds()))
        return max(0, int((now - session.check_in_at).total_seconds()))

    def _build_day_response(
        self,
        day_date: date,
        day_record: DayRecord | None,
        sessions: list[SessionRecord],
        today: date,
        now: datetime,
    ) -> CalendarDayResponse:
        total_seconds = sum(self._session_seconds(s, now) for s in sessions)
        total_minutes = total_seconds // 60
        is_weekend = day_date.weekday() >= 5
        is_future = day_date > today
        is_today = day_date == today

        has_qualified_session = (
            bool(sessions)
            and total_seconds >= self._attendance_settings.wfo_min_minutes * 60
        )
        auto_status = DayStatus.OFFICE if has_qualified_session else None
        manual_status = day_record.manual_status if day_record else None

        if manual_status is not None:
            effective = CalendarDisplayStatus(manual_status.value)
            is_overridden = True
        elif auto_status is not None:
            effective = CalendarDisplayStatus.OFFICE
            is_overridden = False
        elif is_weekend:
            effective = CalendarDisplayStatus.WEEKEND
            is_overridden = False
        elif is_future:
            effective = CalendarDisplayStatus.UPCOMING
            is_overridden = False
        else:
            effective = CalendarDisplayStatus.WFH
            is_overridden = False

        return CalendarDayResponse(
            date=day_date,
            day_of_week=day_date.weekday(),
            is_weekend=is_weekend,
            is_today=is_today,
            is_future=is_future,
            effective_status=effective,
            manual_status=manual_status,
            auto_status=auto_status,
            is_overridden=is_overridden,
            note=day_record.note if day_record else None,
            total_office_seconds=total_seconds,
            total_office_minutes=total_minutes,
            sessions=sessions,
        )

    def _load_day_responses(
        self, start: date, end: date, now: datetime
    ) -> list[CalendarDayResponse]:
        days_map, sessions = self._repo.get_days_and_sessions_in_range(start, end)
        sessions_by_day: dict[date, list[SessionRecord]] = defaultdict(list)
        for session in sessions:
            sessions_by_day[session.day_date].append(session)

        today = now.date()
        results: list[CalendarDayResponse] = []
        cursor = start
        while cursor <= end:
            results.append(
                self._build_day_response(
                    day_date=cursor,
                    day_record=days_map.get(cursor),
                    sessions=sessions_by_day.get(cursor, []),
                    today=today,
                    now=now,
                )
            )
            cursor += timedelta(days=1)
        return results

    def _compute_quarter_summary(
        self, year: int, quarter: int, now: datetime
    ) -> tuple[QuarterSummaryResponse, list[CalendarDayResponse]]:
        start_date, end_date = quarter_bounds(year, quarter)
        today = now.date()
        if today < start_date:
            as_of_date = start_date - timedelta(days=1)
        elif today > end_date:
            as_of_date = end_date
        else:
            as_of_date = today

        day_items = self._load_day_responses(start_date, end_date, now)

        total_weekdays_qtd = 0
        leave_days_qtd = 0
        holiday_days_qtd = 0
        office_days_qtd = 0
        office_work_days_qtd = 0
        wfh_days_qtd = 0

        total_weekdays_full = 0
        leave_days_full = 0
        holiday_days_full = 0
        office_days_full = 0
        office_work_days_full = 0
        wfh_days_full = 0

        remaining_weekdays = 0
        total_office_seconds = 0

        for item in day_items:
            total_office_seconds += item.total_office_seconds
            in_qtd = item.date <= as_of_date
            is_weekday = not item.is_weekend

            if is_weekday:
                total_weekdays_full += 1
                if in_qtd:
                    total_weekdays_qtd += 1
                if item.date > today and item.effective_status not in NON_WORKING:
                    remaining_weekdays += 1

            if item.effective_status == CalendarDisplayStatus.LEAVE:
                if is_weekday:
                    leave_days_full += 1
                    if in_qtd:
                        leave_days_qtd += 1
            elif item.effective_status == CalendarDisplayStatus.HOLIDAY and is_weekday:
                holiday_days_full += 1
                if in_qtd:
                    holiday_days_qtd += 1
            elif item.effective_status == CalendarDisplayStatus.OFFICE:
                office_days_full += 1
                if in_qtd:
                    office_days_qtd += 1
            elif item.effective_status == CalendarDisplayStatus.OFFICE_WORK:
                office_work_days_full += 1
                if in_qtd:
                    office_work_days_qtd += 1
            elif item.effective_status == CalendarDisplayStatus.WFH and is_weekday:
                wfh_days_full += 1
                if in_qtd:
                    wfh_days_qtd += 1

        wfo_days_qtd = office_days_qtd + office_work_days_qtd
        working_days_qtd = max(0, total_weekdays_qtd - leave_days_qtd - holiday_days_qtd)
        qtd_percentage = (
            round((wfo_days_qtd / working_days_qtd) * 100.0, 1)
            if working_days_qtd > 0
            else 0.0
        )

        wfo_days_full = office_days_full + office_work_days_full
        working_days_full = max(0, total_weekdays_full - leave_days_full - holiday_days_full)
        full_quarter_percentage = (
            round((wfo_days_full / working_days_full) * 100.0, 1)
            if working_days_full > 0
            else 0.0
        )

        target_required = math.ceil(
            (self._attendance_settings.wfo_target_percent / 100.0) * working_days_full
        )
        days_needed = max(0, target_required - wfo_days_full)

        summary = QuarterSummaryResponse(
            year=year,
            quarter=quarter,
            start_date=start_date,
            end_date=end_date,
            as_of_date=as_of_date,
            target_percentage=self._attendance_settings.wfo_target_percent,
            total_weekdays_qtd=total_weekdays_qtd,
            leave_days_qtd=leave_days_qtd,
            holiday_days_qtd=holiday_days_qtd,
            working_days_qtd=working_days_qtd,
            wfo_days_qtd=wfo_days_qtd,
            qtd_percentage=qtd_percentage,
            total_weekdays_full=total_weekdays_full,
            leave_days_full=leave_days_full,
            holiday_days_full=holiday_days_full,
            working_days_full=working_days_full,
            wfo_days_full=wfo_days_full,
            full_quarter_percentage=full_quarter_percentage,
            office_days_qtd=office_days_qtd,
            office_work_days_qtd=office_work_days_qtd,
            wfh_days_qtd=wfh_days_qtd,
            office_days_full=office_days_full,
            office_work_days_full=office_work_days_full,
            wfh_days_full=wfh_days_full,
            remaining_weekdays=remaining_weekdays,
            days_needed_for_target=days_needed,
            total_office_minutes=total_office_seconds // 60,
        )
        return summary, day_items

    def check_in(self) -> ShortcutActionResponse:
        """Start an in-office session for today (idempotent if already checked in today)."""
        return self._change_session("check-in")

    def check_out(self) -> ShortcutActionResponse:
        return self._change_session("check-out")

    def toggle(self) -> ShortcutActionResponse:
        return self._change_session("toggle")

    def _change_session(self, action: str) -> ShortcutActionResponse:
        now = self._now()
        today = now.date()
        active, day_record, today_sessions = self._repo.get_status_snapshot(today)
        if action == "check-out" or (
            action == "toggle" and active is not None and active.day_date == today
        ):
            return self._finish_session(now, active, day_record, today_sessions)

        if active is not None and active.day_date == today:
            day_resp = self._build_day_response(
                today, day_record, today_sessions, today, now
            )
            session_minutes = self._session_seconds(active, now) // 60
            return ShortcutActionResponse(
                action="already_checked_in",
                date=today,
                is_in_office=True,
                checked_in_at=active.check_in_at.astimezone(self._tz),
                checked_out_at=None,
                session_minutes=session_minutes,
                today_minutes=day_resp.total_office_minutes,
                day_status=day_resp.effective_status,
                message=f"Already checked in since {active.check_in_at.astimezone(self._tz).strftime('%I:%M %p')}.",
            )

        if active is not None and active.day_date < today:
            cutoff = self._auto_close_cutoff(active.check_in_at, active.day_date)
            duration = max(0, int((cutoff - active.check_in_at).total_seconds()))
            self._repo.close_session(
                session_id=active.id,
                check_out_at=cutoff,
                duration_seconds=duration,
                auto_closed=True,
            )

        created = self._repo.create_session(today, now)
        today_sessions.append(created)
        day_resp = self._build_day_response(today, day_record, today_sessions, today, now)

        return ShortcutActionResponse(
            action="checked_in",
            date=today,
            is_in_office=True,
            checked_in_at=created.check_in_at.astimezone(self._tz),
            checked_out_at=None,
            session_minutes=0,
            today_minutes=day_resp.total_office_minutes,
            day_status=day_resp.effective_status,
            message=f"Checked in at {now.strftime('%I:%M %p')}.",
        )

    def _finish_session(
        self, now: datetime, active: SessionRecord | None,
        day_record: DayRecord | None, today_sessions: list[SessionRecord],
    ) -> ShortcutActionResponse:
        today = now.date()

        if active is None:
            day_resp = self._build_day_response(
                today, day_record, today_sessions, today, now
            )
            return ShortcutActionResponse(
                action="no_active_session",
                date=today,
                is_in_office=False,
                checked_in_at=None,
                checked_out_at=None,
                session_minutes=0,
                today_minutes=day_resp.total_office_minutes,
                day_status=day_resp.effective_status,
                message="No active office session to check out from.",
            )

        duration_seconds = max(0, int((now - active.check_in_at).total_seconds()))
        closed = self._repo.close_session(
            session_id=active.id,
            check_out_at=now,
            duration_seconds=duration_seconds,
            auto_closed=False,
        )
        ref_date = closed.day_date
        if ref_date == today:
            ref_sessions = [closed if s.id == closed.id else s for s in today_sessions]
        else:
            days, ref_sessions = self._repo.get_days_and_sessions_in_range(ref_date, ref_date)
            day_record = days.get(ref_date)
        day_resp = self._build_day_response(
            ref_date, day_record, ref_sessions, today, now
        )
        session_minutes = duration_seconds // 60

        return ShortcutActionResponse(
            action="checked_out",
            date=ref_date,
            is_in_office=False,
            checked_in_at=closed.check_in_at.astimezone(self._tz),
            checked_out_at=now,
            session_minutes=session_minutes,
            today_minutes=day_resp.total_office_minutes,
            day_status=day_resp.effective_status,
            message=(
                f"Checked out at {now.strftime('%I:%M %p')} "
                f"({session_minutes} min session, {day_resp.total_office_minutes} min total)."
            ),
        )

    def get_status(self) -> StatusResponse:
        """Return live office presence and today's tracked sessions."""
        return self._status_at(self._now())

    def _status_at(self, now: datetime) -> StatusResponse:
        today = now.date()
        active, today_record, today_sessions = self._repo.get_status_snapshot(today)
        day_resp = self._build_day_response(
            today, today_record, today_sessions, today, now
        )

        active_resp: ActiveSessionResponse | None = None
        if active is not None:
            active_resp = ActiveSessionResponse(
                id=active.id,
                day_date=active.day_date,
                check_in_at=active.check_in_at.astimezone(self._tz),
                elapsed_seconds=self._session_seconds(active, now),
            )

        return StatusResponse(
            is_in_office=active is not None and active.day_date == today,
            today=today,
            timezone=self._settings.timezone,
            active_session=active_resp,
            today_total_seconds=day_resp.total_office_seconds,
            today_day_status=day_resp.effective_status,
            today_sessions=today_sessions,
        )

    def get_calendar_month(
        self, year: int | None = None, month: int | None = None
    ) -> CalendarMonthResponse:
        """Return calendar days for the requested month along with quarter summary."""
        return self._calendar_at(self._now(), year, month)

    def get_dashboard(self, year: int | None, month: int | None) -> DashboardResponse:
        now = self._now()
        return DashboardResponse(
            status=self._status_at(now),
            calendar=self._calendar_at(now, year, month),
        )

    def _calendar_at(
        self, now: datetime, year: int | None, month: int | None
    ) -> CalendarMonthResponse:
        target_year = year if year is not None else now.year
        target_month = month if month is not None else now.month
        quarter = quarter_for_month(target_month)

        summary, quarter_days = self._compute_quarter_summary(target_year, quarter, now)
        month_days = [d for d in quarter_days if d.date.month == target_month]

        return CalendarMonthResponse(
            year=target_year,
            month=target_month,
            quarter=quarter,
            days=month_days,
            quarter_summary=summary,
        )

    def get_quarter_detail(
        self, year: int | None = None, quarter: int | None = None
    ) -> QuarterDetailResponse:
        """Return quarterly summary plus per-month breakdown."""
        now = self._now()
        target_year = year if year is not None else now.year
        target_quarter = quarter if quarter is not None else quarter_for_month(now.month)

        summary, day_items = self._compute_quarter_summary(target_year, target_quarter, now)
        start_month = (target_quarter - 1) * 3 + 1
        months: list[QuarterMonthBreakdown] = []

        for m in range(start_month, start_month + 3):
            m_days = [d for d in day_items if d.date.month == m]
            weekdays = [d for d in m_days if not d.is_weekend]
            working = [d for d in weekdays if d.effective_status not in NON_WORKING]
            working_full = len(working)
            working_qtd = sum(d.date <= summary.as_of_date for d in working)
            wfo_qtd = sum(
                1
                for d in m_days
                if d.date <= summary.as_of_date
                and d.effective_status
                in {CalendarDisplayStatus.OFFICE, CalendarDisplayStatus.OFFICE_WORK}
            )
            wfo_full = sum(
                1
                for d in m_days
                if d.effective_status
                in {CalendarDisplayStatus.OFFICE, CalendarDisplayStatus.OFFICE_WORK}
            )

            months.append(
                QuarterMonthBreakdown(
                    month=m,
                    label=month_abbr[m],
                    working_days_qtd=working_qtd,
                    wfo_days_qtd=wfo_qtd,
                    qtd_percentage=(
                        round((wfo_qtd / working_qtd) * 100.0, 1)
                        if working_qtd > 0
                        else 0.0
                    ),
                    working_days_full=working_full,
                    wfo_days_full=wfo_full,
                    full_quarter_percentage=(
                        round((wfo_full / working_full) * 100.0, 1)
                        if working_full > 0
                        else 0.0
                    ),
                    office_days=sum(
                        1
                        for d in m_days
                        if d.effective_status == CalendarDisplayStatus.OFFICE
                    ),
                    office_work_days=sum(
                        1
                        for d in m_days
                        if d.effective_status == CalendarDisplayStatus.OFFICE_WORK
                    ),
                    leave_days=sum(d.effective_status == CalendarDisplayStatus.LEAVE for d in weekdays),
                    holiday_days=sum(
                        d.effective_status == CalendarDisplayStatus.HOLIDAY for d in weekdays
                    ),
                    wfh_days=sum(
                        1
                        for d in m_days
                        if not d.is_weekend
                        and d.effective_status == CalendarDisplayStatus.WFH
                    ),
                    total_office_minutes=sum(d.total_office_seconds for d in m_days) // 60,
                )
            )

        return QuarterDetailResponse(summary=summary, months=months)

    def set_day_override(
        self, day_date: date, status: DayStatus, note: str | None = None
    ) -> DayMutationResponse:
        """Manually set a calendar day's status (office, leave, holiday, office_work, wfh)."""
        self._repo.upsert_day_override(
            day_date=day_date,
            manual_status=status,
            note=note.strip() if note else None,
        )
        return self._day_mutation_response(day_date)

    def clear_day_override(self, day_date: date) -> DayMutationResponse:
        """Clear a day's manual override and revert to automatic tracking."""
        self._repo.upsert_day_override(
            day_date=day_date,
            manual_status=None,
            note=None,
        )
        return self._day_mutation_response(day_date)

    def delete_session(self, day_date: date, session_id: str) -> DayMutationResponse | None:
        """Remove a single check-in without changing manual status or other sessions."""
        if not self._repo.delete_session(day_date, session_id):
            return None
        return self._day_mutation_response(day_date)

    def _day_mutation_response(self, day_date: date) -> DayMutationResponse:
        now = self._now()
        quarter = quarter_for_month(day_date.month)
        summary, days = self._compute_quarter_summary(day_date.year, quarter, now)
        day_resp = days[(day_date - summary.start_date).days]
        return DayMutationResponse(day=day_resp, quarter_summary=summary)
