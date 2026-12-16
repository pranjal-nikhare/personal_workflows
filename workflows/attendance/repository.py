"""Storage repositories for the attendance workflow (JSON local & PostgreSQL)."""

from __future__ import annotations

import json
import os
import threading
import uuid
from abc import ABC, abstractmethod
from datetime import date, datetime, timezone
from pathlib import Path

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session, joinedload

from workflows.attendance.enums import DayStatus
from workflows.attendance.models import AttendanceDayModel, OfficeSessionModel
from workflows.attendance.schemas import DayRecord, SessionRecord


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AttendanceRepository(ABC):
    """Persistence contract for attendance days and office sessions."""

    @abstractmethod
    def get_day(self, day_date: date) -> DayRecord | None:
        """Fetch a single day record if it exists."""

    @abstractmethod
    def ensure_day(self, day_date: date) -> DayRecord:
        """Ensure a day record exists and return it."""

    @abstractmethod
    def upsert_day_override(
        self,
        day_date: date,
        manual_status: DayStatus | None,
        note: str | None,
    ) -> DayRecord:
        """Create or update a day's manual status override and note."""

    @abstractmethod
    def get_days_in_range(self, start: date, end: date) -> dict[date, DayRecord]:
        """Return day records keyed by date within [start, end] inclusive."""

    @abstractmethod
    def get_active_session(self) -> SessionRecord | None:
        """Return the currently open office session (check_out_at is None), if any."""

    @abstractmethod
    def create_session(self, day_date: date, check_in_at: datetime) -> SessionRecord:
        """Create a new open office session."""

    @abstractmethod
    def close_session(
        self,
        session_id: str,
        check_out_at: datetime,
        duration_seconds: int,
        auto_closed: bool = False,
    ) -> SessionRecord:
        """Close an existing open office session."""

    @abstractmethod
    def delete_session(self, day_date: date, session_id: str) -> bool:
        """Delete only the matching session on this date."""

    @abstractmethod
    def get_sessions_in_range(self, start: date, end: date) -> list[SessionRecord]:
        """Return all sessions whose day_date falls within [start, end] inclusive."""

    def get_days_and_sessions_in_range(
        self, start: date, end: date
    ) -> tuple[dict[date, DayRecord], list[SessionRecord]]:
        """Fetch days and sessions for a range (overridden in Postgres for 1-query batching)."""
        return self.get_days_in_range(start, end), self.get_sessions_in_range(start, end)

    def get_status_snapshot(
        self, today: date
    ) -> tuple[SessionRecord | None, DayRecord | None, list[SessionRecord]]:
        """Fetch active session, today's day record, and today's sessions."""
        return (
            self.get_active_session(),
            self.get_day(today),
            self.get_sessions_in_range(today, today),
        )


class JsonFileAttendanceRepository(AttendanceRepository):
    """Thread-safe atomic JSON file repository used when DB_ENABLED=false."""

    def __init__(self, file_path: Path) -> None:
        self._file_path = file_path
        self._lock = threading.Lock()

    def _read_data(self) -> dict[str, dict]:
        if not self._file_path.exists():
            return {"days": {}, "sessions": []}
        raw = self._file_path.read_text(encoding="utf-8").strip()
        if not raw:
            return {"days": {}, "sessions": []}
        data = json.loads(raw)
        if "days" not in data:
            data["days"] = {}
        if "sessions" not in data:
            data["sessions"] = []
        return data

    def _write_data(self, data: dict) -> None:
        self._file_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._file_path.with_suffix(f"{self._file_path.suffix}.tmp")
        tmp_path.write_text(
            json.dumps(data, indent=2, sort_keys=True), encoding="utf-8"
        )
        os.replace(tmp_path, self._file_path)

    @staticmethod
    def _to_day_record(payload: dict) -> DayRecord:
        return DayRecord.model_validate(payload)

    @staticmethod
    def _to_session_record(payload: dict) -> SessionRecord:
        return SessionRecord.model_validate(payload)

    def get_day(self, day_date: date) -> DayRecord | None:
        with self._lock:
            data = self._read_data()
            entry = data["days"].get(day_date.isoformat())
            return self._to_day_record(entry) if entry else None

    def ensure_day(self, day_date: date) -> DayRecord:
        key = day_date.isoformat()
        with self._lock:
            data = self._read_data()
            existing = data["days"].get(key)
            if existing:
                return self._to_day_record(existing)
            now = _utc_now()
            record = DayRecord(
                day_date=day_date,
                manual_status=None,
                note=None,
                created_at=now,
                updated_at=now,
            )
            data["days"][key] = record.model_dump(mode="json")
            self._write_data(data)
            return record

    def upsert_day_override(
        self,
        day_date: date,
        manual_status: DayStatus | None,
        note: str | None,
    ) -> DayRecord:
        key = day_date.isoformat()
        with self._lock:
            data = self._read_data()
            now = _utc_now()
            existing = data["days"].get(key)
            created_at = (
                datetime.fromisoformat(existing["created_at"])
                if existing and existing.get("created_at")
                else now
            )
            record = DayRecord(
                day_date=day_date,
                manual_status=manual_status,
                note=note,
                created_at=created_at,
                updated_at=now,
            )
            data["days"][key] = record.model_dump(mode="json")
            self._write_data(data)
            return record

    def get_days_in_range(self, start: date, end: date) -> dict[date, DayRecord]:
        with self._lock:
            data = self._read_data()
            result: dict[date, DayRecord] = {}
            for key, payload in data["days"].items():
                parsed_date = date.fromisoformat(key)
                if start <= parsed_date <= end:
                    result[parsed_date] = self._to_day_record(payload)
            return result

    def get_active_session(self) -> SessionRecord | None:
        with self._lock:
            data = self._read_data()
            open_sessions = [
                self._to_session_record(item)
                for item in data["sessions"]
                if item.get("check_out_at") is None
            ]
            if not open_sessions:
                return None
            open_sessions.sort(key=lambda s: s.check_in_at, reverse=True)
            return open_sessions[0]

    def create_session(self, day_date: date, check_in_at: datetime) -> SessionRecord:
        with self._lock:
            data = self._read_data()
            record = SessionRecord(
                id=str(uuid.uuid4()),
                day_date=day_date,
                check_in_at=check_in_at,
                check_out_at=None,
                duration_seconds=None,
                auto_closed=False,
            )
            data["sessions"].append(record.model_dump(mode="json"))
            self._write_data(data)
            return record

    def close_session(
        self,
        session_id: str,
        check_out_at: datetime,
        duration_seconds: int,
        auto_closed: bool = False,
    ) -> SessionRecord:
        with self._lock:
            data = self._read_data()
            for idx, item in enumerate(data["sessions"]):
                if item["id"] == session_id:
                    updated = SessionRecord(
                        id=item["id"],
                        day_date=date.fromisoformat(item["day_date"]),
                        check_in_at=datetime.fromisoformat(item["check_in_at"]),
                        check_out_at=check_out_at,
                        duration_seconds=duration_seconds,
                        auto_closed=auto_closed,
                    )
                    data["sessions"][idx] = updated.model_dump(mode="json")
                    self._write_data(data)
                    return updated
            raise KeyError(f"Session {session_id} not found")

    def delete_session(self, day_date: date, session_id: str) -> bool:
        with self._lock:
            data = self._read_data()
            for index, item in enumerate(data["sessions"]):
                if item["id"] == session_id and item["day_date"] == day_date.isoformat():
                    del data["sessions"][index]
                    self._write_data(data)
                    return True
            return False

    def get_sessions_in_range(self, start: date, end: date) -> list[SessionRecord]:
        with self._lock:
            data = self._read_data()
            sessions: list[SessionRecord] = []
            for item in data["sessions"]:
                parsed_date = date.fromisoformat(item["day_date"])
                if start <= parsed_date <= end:
                    sessions.append(self._to_session_record(item))
            sessions.sort(key=lambda s: s.check_in_at)
            return sessions


class PostgresAttendanceRepository(AttendanceRepository):
    """SQLAlchemy 2.x PostgreSQL repository (used only when DB_ENABLED=true)."""

    def __init__(self, session: Session) -> None:
        self._db = session

    @staticmethod
    def _to_day_record(model: AttendanceDayModel) -> DayRecord:
        return DayRecord(
            day_date=model.day_date,
            manual_status=(
                DayStatus(model.manual_status) if model.manual_status else None
            ),
            note=model.note,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    @staticmethod
    def _to_session_record(model: OfficeSessionModel) -> SessionRecord:
        return SessionRecord(
            id=model.id,
            day_date=model.day_date,
            check_in_at=model.check_in_at,
            check_out_at=model.check_out_at,
            duration_seconds=model.duration_seconds,
            auto_closed=model.auto_closed,
        )

    def get_day(self, day_date: date) -> DayRecord | None:
        row = self._db.get(AttendanceDayModel, day_date)
        return self._to_day_record(row) if row else None

    def ensure_day(self, day_date: date) -> DayRecord:
        row = self._db.get(AttendanceDayModel, day_date)
        if row is None:
            now = _utc_now()
            row = AttendanceDayModel(
                day_date=day_date,
                manual_status=None,
                note=None,
                created_at=now,
                updated_at=now,
            )
            self._db.add(row)
            self._db.commit()
            self._db.refresh(row)
        return self._to_day_record(row)

    def upsert_day_override(
        self,
        day_date: date,
        manual_status: DayStatus | None,
        note: str | None,
    ) -> DayRecord:
        now = _utc_now()
        row = self._db.get(AttendanceDayModel, day_date)
        if row is None:
            row = AttendanceDayModel(
                day_date=day_date,
                manual_status=manual_status.value if manual_status else None,
                note=note,
                created_at=now,
                updated_at=now,
            )
            self._db.add(row)
        else:
            row.manual_status = manual_status.value if manual_status else None
            row.note = note
            row.updated_at = now
        self._db.commit()
        self._db.refresh(row)
        return self._to_day_record(row)

    def get_days_in_range(self, start: date, end: date) -> dict[date, DayRecord]:
        stmt = select(AttendanceDayModel).where(
            AttendanceDayModel.day_date >= start,
            AttendanceDayModel.day_date <= end,
        )
        rows = self._db.scalars(stmt).all()
        return {row.day_date: self._to_day_record(row) for row in rows}

    def get_active_session(self) -> SessionRecord | None:
        stmt = (
            select(OfficeSessionModel)
            .where(OfficeSessionModel.check_out_at.is_(None))
            .order_by(OfficeSessionModel.check_in_at.desc())
            .limit(1)
        )
        row = self._db.scalar(stmt)
        return self._to_session_record(row) if row else None

    def create_session(self, day_date: date, check_in_at: datetime) -> SessionRecord:
        if self._db.get(AttendanceDayModel, day_date) is None:
            now = _utc_now()
            self._db.add(
                AttendanceDayModel(
                    day_date=day_date,
                    created_at=now,
                    updated_at=now,
                )
            )
            self._db.flush()
        model = OfficeSessionModel(
            id=str(uuid.uuid4()),
            day_date=day_date,
            check_in_at=check_in_at,
            check_out_at=None,
            duration_seconds=None,
            auto_closed=False,
        )
        self._db.add(model)
        self._db.commit()
        self._db.refresh(model)
        return self._to_session_record(model)

    def close_session(
        self,
        session_id: str,
        check_out_at: datetime,
        duration_seconds: int,
        auto_closed: bool = False,
    ) -> SessionRecord:
        model = self._db.get(OfficeSessionModel, session_id)
        if model is None:
            raise KeyError(f"Session {session_id} not found")
        model.check_out_at = check_out_at
        model.duration_seconds = duration_seconds
        model.auto_closed = auto_closed
        self._db.commit()
        self._db.refresh(model)
        return self._to_session_record(model)

    def delete_session(self, day_date: date, session_id: str) -> bool:
        stmt = delete(OfficeSessionModel).where(
            OfficeSessionModel.id == session_id,
            OfficeSessionModel.day_date == day_date,
        ).returning(OfficeSessionModel.id)
        deleted = self._db.scalar(stmt)
        self._db.commit()
        return deleted is not None

    def get_sessions_in_range(self, start: date, end: date) -> list[SessionRecord]:
        stmt = (
            select(OfficeSessionModel)
            .where(
                OfficeSessionModel.day_date >= start,
                OfficeSessionModel.day_date <= end,
            )
            .order_by(OfficeSessionModel.check_in_at.asc())
        )
        rows = self._db.scalars(stmt).all()
        return [self._to_session_record(row) for row in rows]

    def get_days_and_sessions_in_range(
        self, start: date, end: date
    ) -> tuple[dict[date, DayRecord], list[SessionRecord]]:
        stmt = (
            select(AttendanceDayModel)
            .options(joinedload(AttendanceDayModel.sessions))
            .where(
                AttendanceDayModel.day_date >= start,
                AttendanceDayModel.day_date <= end,
            )
        )
        day_models = self._db.scalars(stmt).unique().all()
        days_map: dict[date, DayRecord] = {}
        sessions: list[SessionRecord] = []
        for day_model in day_models:
            days_map[day_model.day_date] = self._to_day_record(day_model)
            for s in day_model.sessions:
                sessions.append(self._to_session_record(s))
        sessions.sort(key=lambda s: s.check_in_at)
        return days_map, sessions

    def get_status_snapshot(
        self, today: date
    ) -> tuple[SessionRecord | None, DayRecord | None, list[SessionRecord]]:
        stmt = (
            select(AttendanceDayModel)
            .options(joinedload(AttendanceDayModel.sessions))
            .where(
                or_(
                    AttendanceDayModel.day_date == today,
                    AttendanceDayModel.sessions.any(
                        OfficeSessionModel.check_out_at.is_(None)
                    ),
                )
            )
        )
        day_models = self._db.scalars(stmt).unique().all()
        today_record: DayRecord | None = None
        today_sessions: list[SessionRecord] = []
        open_sessions: list[SessionRecord] = []

        for day_model in day_models:
            if day_model.day_date == today:
                today_record = self._to_day_record(day_model)
            for s in day_model.sessions:
                rec = self._to_session_record(s)
                if day_model.day_date == today:
                    today_sessions.append(rec)
                if rec.check_out_at is None:
                    open_sessions.append(rec)

        today_sessions.sort(key=lambda s: s.check_in_at)
        open_sessions.sort(key=lambda s: s.check_in_at, reverse=True)
        active = open_sessions[0] if open_sessions else None
        return active, today_record, today_sessions
