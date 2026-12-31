"""Pydantic v2 schemas for the Dynamic Greeting & Personal Welcome Engine."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

GreetingLanguage = Literal["en-IN", "hinglish", "hi-IN"]
GreetingTone = Literal["calm", "warm", "direct"]
GreetingSurface = Literal["home", "chat", "voice"]
GreetingTimeBucket = Literal["early_morning", "morning", "afternoon", "evening", "late_night"]
GreetingMatchedRule = Literal[
    "personal_milestone",
    "org_note",
    "occasion",
    "role_context",
    "time_rotation",
]


def _validate_month_day(value: str) -> str:
    clean = str(value).strip()
    if not re.fullmatch(r"\d{2}-\d{2}", clean):
        raise ValueError("month_day must be formatted as MM-DD (e.g. '04-15').")
    month, day = int(clean[:2]), int(clean[3:])
    if month < 1 or month > 12:
        raise ValueError("month_day month must be between 01 and 12.")
    max_days = {
        1: 31,
        2: 29,
        3: 31,
        4: 30,
        5: 31,
        6: 30,
        7: 31,
        8: 31,
        9: 30,
        10: 31,
        11: 30,
        12: 31,
    }[month]
    if day < 1 or day > max_days:
        raise ValueError(f"Invalid day '{day:02d}' for month '{month:02d}'.")
    return clean


class GreetingStarter(BaseModel):
    """RBAC-safe quick action starter chip returned with greetings."""

    label: str
    prompt: str
    kind: str


class GreetingCurrentData(BaseModel):
    """Resolved dynamic greeting payload for home, chat, or voice surfaces."""

    greeting_id: str
    headline: str
    context_line: str | None = None
    spoken_greeting: str
    matched_rule: GreetingMatchedRule
    time_bucket: GreetingTimeBucket
    language: GreetingLanguage
    tone: GreetingTone
    starters: list[GreetingStarter] = Field(default_factory=list)
    generated_by: Literal["ollama", "template"] = "template"
    model: str | None = None


class GreetingPreferenceData(BaseModel):
    """Saved or default greeting preferences for the authenticated user."""

    display_name_override: str | None = None
    language: GreetingLanguage = "en-IN"
    tone: GreetingTone = "calm"
    show_work_context: bool = True
    show_occasions: bool = True
    allow_subtle_emoji: bool = True
    speak_on_voice_open: bool = True


class GreetingPreferenceUpdateRequest(BaseModel):
    """Strict request schema to update user greeting preferences."""

    model_config = ConfigDict(extra="forbid")

    display_name_override: str | None = Field(default=None, max_length=100)
    language: GreetingLanguage = "en-IN"
    tone: GreetingTone = "calm"
    show_work_context: bool = True
    show_occasions: bool = True
    allow_subtle_emoji: bool = True
    speak_on_voice_open: bool = True

    @field_validator("display_name_override")
    @classmethod
    def sanitize_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class OrgGreetingNoteData(BaseModel):
    """Active organization-wide greeting banner note."""

    id: UUID | None = None
    message: str | None = None
    expires_at: datetime | None = None
    is_active: bool = False
    updated_at: datetime | None = None


class OrgGreetingNoteUpdateRequest(BaseModel):
    """Strict request schema for HR/Super Admin to create, update, or clear an org note."""

    model_config = ConfigDict(extra="forbid")

    message: str | None = Field(default=None, max_length=280)
    expires_at: datetime | None = None
    is_active: bool = True

    @field_validator("message")
    @classmethod
    def sanitize_message(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class OfficeOccasionData(BaseModel):
    """Company or built-in default calendar occasion."""

    id: str
    title: str
    month_day: str
    greeting_line: str
    is_active: bool = True
    is_default: bool = False
    days_until: int | None = None


class OfficeOccasionCreateRequest(BaseModel):
    """Strict request schema for HR/Super Admin to create a company occasion."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=120)
    month_day: str = Field(..., examples=["04-15"])
    greeting_line: str = Field(..., min_length=1, max_length=240)
    is_active: bool = True

    @field_validator("title", "greeting_line")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace only.")
        return cleaned

    @field_validator("month_day")
    @classmethod
    def validate_month_day_field(cls, value: str) -> str:
        return _validate_month_day(value)


class CelebrationItem(BaseModel):
    """Privacy-safe upcoming birthday or work anniversary (no birth year or age)."""

    employee_id: UUID
    display_name: str
    department: str | None = None
    celebration_type: Literal["birthday", "work_anniversary"]
    birth_month_day: str | None = None
    anniversary_month_day: str | None = None
    years: int | None = None
    days_until: int


class CelebrationsData(BaseModel):
    """Upcoming tenant celebrations grouped and sorted by days_until."""

    upcoming_days: int
    items: list[CelebrationItem] = Field(default_factory=list)


class GreetingRespondRequest(BaseModel):
    """Strict request schema for chat greeting quick-replies."""

    model_config = ConfigDict(extra="forbid")

    message: str = Field(..., min_length=1, max_length=2000)
    timezone: str = Field(default="Asia/Kolkata", max_length=64)
    language: GreetingLanguage | None = None
    tone: GreetingTone | None = None
    use_ai: bool = True

    @field_validator("message")
    @classmethod
    def strip_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("message cannot be empty.")
        return cleaned


class GreetingRespondData(BaseModel):
    """Natural reply for chat greetings or any user question in the greeting box."""

    matched: bool = True
    headline: str
    answer: str | None = None
    context_line: str | None = None
    spoken_greeting: str
    time_bucket: GreetingTimeBucket
    language: GreetingLanguage
    tone: GreetingTone
    starters: list[GreetingStarter] = Field(default_factory=list)
    generated_by: Literal["ollama", "template"] = "template"
    model: str | None = None
