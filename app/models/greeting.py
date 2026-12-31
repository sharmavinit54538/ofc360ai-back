"""SQLAlchemy models for the Dynamic Greeting & Personal Welcome Engine."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class UserGreetingPreference(Base, TimestampMixin):
    """Per-user greeting language, tone, and privacy/context preferences."""

    __tablename__ = "user_greeting_preferences"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_user_greeting_preferences_user_id"),
        Index("ix_user_greeting_preferences_company_user", "company_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    display_name_override: Mapped[str | None] = mapped_column(String(100), nullable=True)
    language: Mapped[str] = mapped_column(
        String(20), nullable=False, default="en-IN", server_default=text("'en-IN'")
    )
    tone: Mapped[str] = mapped_column(
        String(20), nullable=False, default="calm", server_default=text("'calm'")
    )
    show_work_context: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    show_occasions: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    allow_subtle_emoji: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    speak_on_voice_open: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )


class OrgGreetingNote(Base, TimestampMixin):
    """Optional active org-wide greeting banner note managed by HR/Super Admin."""

    __tablename__ = "org_greeting_notes"
    __table_args__ = (
        UniqueConstraint("company_id", name="uq_org_greeting_notes_company_id"),
        Index("ix_org_greeting_notes_active_expiry", "company_id", "is_active", "expires_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    message: Mapped[str | None] = mapped_column(String(280), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )


class OfficeOccasion(Base, TimestampMixin):
    """Tenant-specific company occasions / festivals used in greeting resolution."""

    __tablename__ = "office_occasions"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "title",
            "month_day",
            name="uq_office_occasions_company_title_month_day",
        ),
        Index("ix_office_occasions_company_month_day", "company_id", "month_day"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    month_day: Mapped[str] = mapped_column(String(5), nullable=False)
    greeting_line: Mapped[str] = mapped_column(String(240), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
