"""Workflow registry abstractions for mounting independent workflows onto FastAPI."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import APIRouter, FastAPI


@dataclass(frozen=True, slots=True)
class WorkflowSpec:
    """Metadata and router registration bundle for a backend workflow."""

    name: str
    prefix: str
    description: str
    router: APIRouter
    db_name: str | None = None


def register_workflows(app: FastAPI, workflows: list[WorkflowSpec]) -> None:
    """Mount each workflow router onto the FastAPI application."""
    registered: list[dict[str, str | None]] = []
    for workflow in workflows:
        app.include_router(workflow.router, prefix=workflow.prefix)
        registered.append(
            {
                "name": workflow.name,
                "prefix": workflow.prefix,
                "description": workflow.description,
                "db_name": workflow.db_name,
            }
        )
    app.state.workflows = registered
