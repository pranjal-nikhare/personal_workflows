"""SQLAlchemy ORM models for the dedicated attendance PostgreSQL database."""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AttendanceBase(DeclarativeBase):
    """Isolated SQLAlchemy declarative base for the attendance database."""


class AttendanceDayModel(AttendanceBase):
    """Per-day attendance metadata and optional manual status override."""

    __tablename__ = "attendance_days"

    day_date: Mapped[date] = mapped_column(Date, primary_key=True)
    manual_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now, nullable=False
    )

    sessions: Mapped[list[OfficeSessionModel]] = relationship(
        back_populates="day",
        cascade="all, delete-orphan",
        order_by="OfficeSessionModel.check_in_at",
    )


class OfficeSessionModel(AttendanceBase):
    """Individual office check-in / check-out session triggered by iPhone Shortcuts."""

    __tablename__ = "office_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    day_date: Mapped[date] = mapped_column(
        Date,
        ForeignKey("attendance_days.day_date", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    check_in_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    check_out_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    auto_closed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    day: Mapped[AttendanceDayModel] = relationship(back_populates="sessions")
