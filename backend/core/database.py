"""Lazy per-workflow SQLAlchemy engine registry."""

from __future__ import annotations

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker


class DatabaseRegistry:
    """Manages isolated SQLAlchemy engines and session factories per workflow.

    Engines are created lazily only when explicitly requested (e.g., when
    `DB_ENABLED=true`), so workflows can run without a database connection.
    """

    def __init__(self) -> None:
        self._engines: dict[str, Engine] = {}
        self._session_factories: dict[str, sessionmaker[Session]] = {}

    def get_session_factory(
        self, workflow_name: str, database_url: str
    ) -> sessionmaker[Session]:
        """Return (and lazily initialize) a sessionmaker for a workflow database."""
        if workflow_name not in self._session_factories:
            engine = create_engine(
                database_url,
                pool_pre_ping=False,
                pool_recycle=300,
                future=True,
            )
            self._engines[workflow_name] = engine
            self._session_factories[workflow_name] = sessionmaker(
                bind=engine,
                autoflush=False,
                expire_on_commit=False,
            )
        return self._session_factories[workflow_name]

    def has_connections(self) -> bool:
        """Return True if any workflow engine has been initialized."""
        return bool(self._engines)

    def dispose_all(self) -> None:
        """Dispose all initialized SQLAlchemy engines."""
        for engine in self._engines.values():
            engine.dispose()
        self._engines.clear()
        self._session_factories.clear()
