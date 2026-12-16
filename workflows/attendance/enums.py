"""Status enumerations for WFH / WFO attendance tracking."""

from __future__ import annotations

from enum import Enum


class DayStatus(str, Enum):
    """Assignable day statuses for manual overrides and effective work status."""

    OFFICE = "office"
    WFH = "wfh"
    LEAVE = "leave"
    HOLIDAY = "holiday"
    OFFICE_WORK = "office_work"


class CalendarDisplayStatus(str, Enum):
    """Display statuses returned for calendar grid cells."""

    OFFICE = "office"
    WFH = "wfh"
    LEAVE = "leave"
    HOLIDAY = "holiday"
    OFFICE_WORK = "office_work"
    WEEKEND = "weekend"
    UPCOMING = "upcoming"
