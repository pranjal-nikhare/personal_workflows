"""Top-level workflow registry mounted onto the main FastAPI server."""

from __future__ import annotations

from backend.core.workflow import WorkflowSpec
from workflows.attendance import WORKFLOW as ATTENDANCE_WORKFLOW


def get_workflows() -> list[WorkflowSpec]:
    """Return all enabled workflow specs to mount onto the FastAPI app."""
    return [
        ATTENDANCE_WORKFLOW,
    ]
