"""Attendance workflow plugin registration."""

from __future__ import annotations

from backend.core.workflow import WorkflowSpec
from workflows.attendance.router import router

WORKFLOW = WorkflowSpec(
    name="attendance",
    prefix="/api/v1/attendance",
    description="WFH / WFO tracking via iPhone Shortcuts and calendar overrides",
    router=router,
    db_name="mi_attendance",
)
