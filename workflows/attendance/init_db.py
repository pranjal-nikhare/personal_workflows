"""Standalone script to create the separate attendance PostgreSQL database and tables.

Usage (when you are ready to connect PostgreSQL):
    .venv/bin/python -m workflows.attendance.init_db

After running this script, set `DB_ENABLED=true` in `.env` and restart the server.
"""

from __future__ import annotations

import sys

import psycopg
from psycopg import sql
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from backend.core.config import get_settings
from workflows.attendance.config import get_attendance_settings
from workflows.attendance.models import AttendanceBase


def _to_psycopg_dsn(sqlalchemy_url: str) -> str:
    parsed = make_url(sqlalchemy_url)
    return parsed.set(drivername="postgresql").render_as_string(hide_password=False)


def init_attendance_database() -> None:
    """Create the dedicated attendance database (if missing) and initialize tables."""
    settings = get_settings()
    att_settings = get_attendance_settings()
    target_url = att_settings.resolved_db_url(settings.database_url)
    if not target_url:
        raise RuntimeError(
            "DATABASE_URL (or ATTENDANCE_DATABASE_URL) must be set before initializing Postgres."
        )

    parsed_target = make_url(target_url)
    target_db_name = parsed_target.database
    if not target_db_name:
        raise RuntimeError("Target database name is empty.")

    maintenance_url = parsed_target.set(database="postgres").render_as_string(
        hide_password=False
    )
    maintenance_dsn = _to_psycopg_dsn(maintenance_url)

    print(f"Checking PostgreSQL for database '{target_db_name}'...")
    with psycopg.connect(maintenance_dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s",
                (target_db_name,),
            )
            exists = cur.fetchone() is not None
            if not exists:
                cur.execute(
                    sql.SQL("CREATE DATABASE {}").format(
                        sql.Identifier(target_db_name)
                    )
                )
                print(f"Created database '{target_db_name}'.")
            else:
                print(f"Database '{target_db_name}' already exists.")

    print("Creating attendance tables if missing...")
    engine = create_engine(target_url, future=True)
    try:
        AttendanceBase.metadata.create_all(engine)
    finally:
        engine.dispose()

    print(
        f"Done. Set DB_ENABLED=true in your .env to switch attendance storage to '{target_db_name}'."
    )


if __name__ == "__main__":
    try:
        init_attendance_database()
    except Exception as exc:
        print(f"Error initializing attendance database: {exc}", file=sys.stderr)
        sys.exit(1)
