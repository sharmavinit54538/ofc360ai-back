"""Service layer for the Dynamic Greeting & Personal Welcome Engine."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from datetime import date, datetime, timedelta, timezone as dt_timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.llm.client import get_llm_client

from app.models.asset import Asset, AssetRequest
from app.models.attendance import Attendance
from app.models.audit_log import AuditLog
from app.models.company import Company
from app.models.employee import Employee
from app.models.employee_document import EmployeeDocument
from app.models.employee_policy_acceptance import PolicyAcknowledgementAssignment
from app.models.greeting import OfficeOccasion, OrgGreetingNote, UserGreetingPreference
from app.models.helpdesk import HelpdeskTicket
from app.models.leave import LeaveRequest
from app.models.payroll import PayrollRun
from app.models.performance import PerformanceReview
from app.models.recruitment import JobRequisition, Offer
from app.models.user import User
from app.models.visitor import Visitor
from app.schemas.greeting import (
    CelebrationItem,
    CelebrationsData,
    GreetingCurrentData,
    GreetingLanguage,
    GreetingPreferenceData,
    GreetingPreferenceUpdateRequest,
    GreetingRespondData,
    GreetingRespondRequest,
    GreetingStarter,
    GreetingTimeBucket,
    GreetingTone,
    OfficeOccasionCreateRequest,
    OfficeOccasionData,
    OrgGreetingNoteData,
    OrgGreetingNoteUpdateRequest,
)

logger = logging.getLogger(__name__)

DEFAULT_TIMEZONE = "Asia/Kolkata"

# Built-in default calendar occasions (merged with tenant occasions).
DEFAULT_CALENDAR_OCCASIONS: tuple[dict[str, str], ...] = (
    {
        "id": "default_new_year",
        "title": "New Year's Day",
        "month_day": "01-01",
        "greeting_line": "Happy New Year! Wishing you a focused and rewarding year ahead.",
    },
    {
        "id": "default_republic_day",
        "title": "Republic Day",
        "month_day": "01-26",
        "greeting_line": "Happy Republic Day!",
    },
    {
        "id": "default_womens_day",
        "title": "International Women's Day",
        "month_day": "03-08",
        "greeting_line": "Happy International Women's Day!",
    },
    {
        "id": "default_labour_day",
        "title": "Labour Day",
        "month_day": "05-01",
        "greeting_line": "Happy Labour Day — thank you for everything you build.",
    },
    {
        "id": "default_independence_day",
        "title": "Independence Day",
        "month_day": "08-15",
        "greeting_line": "Happy Independence Day!",
    },
    {
        "id": "default_gandhi_jayanti",
        "title": "Gandhi Jayanti",
        "month_day": "10-02",
        "greeting_line": "Warm wishes on Gandhi Jayanti.",
    },
    {
        "id": "default_christmas",
        "title": "Christmas",
        "month_day": "12-25",
        "greeting_line": "Merry Christmas! Wishing you warmth and joy.",
    },
)

# Natural greeting rotation templates keyed by (language, tone, time_bucket).
_HEADLINE_POOL: dict[tuple[str, str, str], list[tuple[str, str]]] = {
    ("en-IN", "calm", "early_morning"): [
        ("early_calm_en_01", "Good early morning, {name}."),
        ("early_calm_en_02", "A quiet start to {weekday}, {name}."),
    ],
    ("en-IN", "calm", "morning"): [
        ("morning_calm_en_01", "Good morning, {name}."),
        ("morning_calm_en_02", "Welcome back, {name}. Ready for {weekday}?"),
        ("morning_calm_en_03", "Good morning, {name}. Hope your {weekday} goes smoothly."),
    ],
    ("en-IN", "calm", "afternoon"): [
        ("afternoon_calm_en_01", "Good afternoon, {name}."),
        ("afternoon_calm_en_02", "Hope your {weekday} afternoon is steady, {name}."),
        ("afternoon_calm_en_03", "Good afternoon, {name}. Let's pick up where you left off."),
    ],
    ("en-IN", "calm", "evening"): [
        ("evening_calm_en_01", "Good evening, {name}."),
        ("evening_calm_en_02", "Winding down {weekday}, {name}?"),
    ],
    ("en-IN", "calm", "late_night"): [
        ("night_calm_en_01", "Working late, {name}? I'm here to help."),
        ("night_calm_en_02", "Good evening, {name}. Let's keep things quick tonight."),
    ],
    ("en-IN", "warm", "early_morning"): [
        ("early_warm_en_01", "Rise and shine, {name}!{emoji_sun}"),
        ("early_warm_en_02", "Bright early start on {weekday}, {name}!"),
    ],
    ("en-IN", "warm", "morning"): [
        ("morning_warm_en_01", "Good morning, {name}! Hope today treats you well."),
        ("morning_warm_en_02", "Happy {weekday}, {name}! Great to see you."),
    ],
    ("en-IN", "warm", "afternoon"): [
        ("afternoon_warm_en_01", "Good afternoon, {name}! Hope your day is going great."),
        ("afternoon_warm_en_02", "Hey {name}, hope your {weekday} is moving nicely!"),
    ],
    ("en-IN", "warm", "evening"): [
        ("evening_warm_en_01", "Good evening, {name}! Nice work getting through {weekday}."),
        ("evening_warm_en_02", "Hope you had a great {weekday}, {name}!"),
    ],
    ("en-IN", "warm", "late_night"): [
        ("night_warm_en_01", "Still up, {name}? Let's wrap this up smoothly."),
        ("night_warm_en_02", "Hi {name}, burning the midnight oil? I've got you."),
    ],
    ("en-IN", "direct", "early_morning"): [
        ("early_direct_en_01", "Early start, {name}. What's first?"),
        ("early_direct_en_02", "Ready when you are, {name}."),
    ],
    ("en-IN", "direct", "morning"): [
        ("morning_direct_en_01", "Morning, {name}. What do you need?"),
        ("morning_direct_en_02", "Good morning, {name}. Ready for {weekday}."),
    ],
    ("en-IN", "direct", "afternoon"): [
        ("afternoon_direct_en_01", "Afternoon, {name}. How can I help?"),
        ("afternoon_direct_en_02", "Good afternoon, {name}. Let's get things done."),
    ],
    ("en-IN", "direct", "evening"): [
        ("evening_direct_en_01", "Evening, {name}. Anything left to wrap up?"),
        ("evening_direct_en_02", "Good evening, {name}. Ready for your request."),
    ],
    ("en-IN", "direct", "late_night"): [
        ("night_direct_en_01", "Hi {name}. Tell me what you need."),
        ("night_direct_en_02", "Standing by, {name}."),
    ],
    # Hinglish
    ("hinglish", "calm", "early_morning"): [
        ("early_calm_hg_01", "Subah bakhair, {name}. Shant shuruat ke liye ready."),
        ("early_calm_hg_02", "Good early morning, {name}. Aaj ka din acha rahe."),
    ],
    ("hinglish", "calm", "morning"): [
        ("morning_calm_hg_01", "Good morning, {name}. Aaj ka {weekday} smooth rahe."),
        ("morning_calm_hg_02", "Namaste {name}. Bataiye, aaj kya dekhna hai?"),
    ],
    ("hinglish", "calm", "afternoon"): [
        ("afternoon_calm_hg_01", "Good afternoon, {name}. Kaam kaisa chal raha hai?"),
        ("afternoon_calm_hg_02", "Afternoon, {name}. Jo pending hai usme help kar sakta hoon."),
    ],
    ("hinglish", "calm", "evening"): [
        ("evening_calm_hg_01", "Good evening, {name}. Din wrap up kar rahe hain?"),
        ("evening_calm_hg_02", "Evening, {name}. Bataiye kya check karna hai."),
    ],
    ("hinglish", "calm", "late_night"): [
        ("night_calm_hg_01", "Der raat tak kaam, {name}? Main quick help kar dunga."),
        ("night_calm_hg_02", "Late night session, {name}. Bataiye kya chahiye."),
    ],
    ("hinglish", "warm", "early_morning"): [
        ("early_warm_hg_01", "Good early morning, {name}!{emoji_sun} Badhiya shuruat hai."),
        ("early_warm_hg_02", "Subah subah swag, {name}! Aaj ka din mast jaye."),
    ],
    ("hinglish", "warm", "morning"): [
        ("morning_warm_hg_01", "Good morning, {name}! Aaj ka {weekday} badhiya jaye."),
        ("morning_warm_hg_02", "Namaste {name}! Khushi hui aapko dekh kar."),
    ],
    ("hinglish", "warm", "afternoon"): [
        ("afternoon_warm_hg_01", "Good afternoon, {name}! Sab badhiya chal raha hai na?"),
        ("afternoon_warm_hg_02", "Hey {name}, {weekday} afternoon kaisa ja raha hai?"),
    ],
    ("hinglish", "warm", "evening"): [
        ("evening_warm_hg_01", "Good evening, {name}! Aaj badhiya kaam hua."),
        ("evening_warm_hg_02", "Evening, {name}! Bas thoda aur, phir relax."),
    ],
    ("hinglish", "warm", "late_night"): [
        ("night_warm_hg_01", "Abhi tak jaag rahe ho, {name}? Chalo jaldi khatam karte hain."),
        ("night_warm_hg_02", "Late night grind, {name}! Main hoon na help ke liye."),
    ],
    ("hinglish", "direct", "early_morning"): [
        ("early_direct_hg_01", "Morning, {name}. Pehle kya check karein?"),
        ("early_direct_hg_02", "Ready hoon, {name}. Batao."),
    ],
    ("hinglish", "direct", "morning"): [
        ("morning_direct_hg_01", "Good morning, {name}. Kya kaam hai aaj?"),
        ("morning_direct_hg_02", "Morning, {name}. Seedha start karte hain."),
    ],
    ("hinglish", "direct", "afternoon"): [
        ("afternoon_direct_hg_01", "Afternoon, {name}. Bataiye kya chahiye."),
        ("afternoon_direct_hg_02", "Good afternoon, {name}. Quick action ke liye ready."),
    ],
    ("hinglish", "direct", "evening"): [
        ("evening_direct_hg_01", "Evening, {name}. Kuch pending wrap up karna hai?"),
        ("evening_direct_hg_02", "Good evening, {name}. Command do."),
    ],
    ("hinglish", "direct", "late_night"): [
        ("night_direct_hg_01", "Hi {name}. Batao kya chahiye."),
        ("night_direct_hg_02", "Ready, {name}. Quick khatam karte hain."),
    ],
    # Hindi (hi-IN)
    ("hi-IN", "calm", "early_morning"): [
        ("early_calm_hi_01", "सुप्रभात, {name}। आज की शांत शुरुआत के लिए शुभकामनाएँ।"),
        ("early_calm_hi_02", "नमस्ते {name}। आज का दिन सुगम रहे।"),
    ],
    ("hi-IN", "calm", "morning"): [
        ("morning_calm_hi_01", "सुप्रभात, {name}। बताइए, आज क्या सहायता करूँ?"),
        ("morning_calm_hi_02", "नमस्ते {name}। आपका दिन अच्छा रहे।"),
    ],
    ("hi-IN", "calm", "afternoon"): [
        ("afternoon_calm_hi_01", "नमस्कार, {name}। आज का दिन कैसा चल रहा है?"),
        ("afternoon_calm_hi_02", "शुभ दोपहर, {name}। बताइए, क्या देखना है?"),
    ],
    ("hi-IN", "calm", "evening"): [
        ("evening_calm_hi_01", "शुभ संध्या, {name}। दिन का काम समेटने में मदद करूँ?"),
        ("evening_calm_hi_02", "नमस्ते {name}। बताइए, क्या आवश्यक है?"),
    ],
    ("hi-IN", "calm", "late_night"): [
        ("night_calm_hi_01", "देर तक काम चल रहा है, {name}? मैं तुरंत मदद कर सकता हूँ।"),
        ("night_calm_hi_02", "नमस्ते {name}। बताइए क्या जल्दी पूरा करना है।"),
    ],
    ("hi-IN", "warm", "early_morning"): [
        ("early_warm_hi_01", "सुप्रभात, {name}!{emoji_sun} आपका दिन शानदार रहे।"),
        ("early_warm_hi_02", "नमस्ते {name}! सुबह की प्यारी शुरुआत।"),
    ],
    ("hi-IN", "warm", "morning"): [
        ("morning_warm_hi_01", "सुप्रभात, {name}! आपको देखकर अच्छा लगा।"),
        ("morning_warm_hi_02", "नमस्ते {name}! आज का दिन बहुत शुभ हो।"),
    ],
    ("hi-IN", "warm", "afternoon"): [
        ("afternoon_warm_hi_01", "शुभ दोपहर, {name}! आशा है आपका दिन अच्छा जा रहा है।"),
        ("afternoon_warm_hi_02", "नमस्ते {name}! कैसे चल रहा है आज का काम?"),
    ],
    ("hi-IN", "warm", "evening"): [
        ("evening_warm_hi_01", "शुभ संध्या, {name}! आज आपने बढ़िया काम किया।"),
        ("evening_warm_hi_02", "नमस्ते {name}! दिन अच्छा रहा न?"),
    ],
    ("hi-IN", "warm", "late_night"): [
        ("night_warm_hi_01", "अभी तक काम कर रहे हैं, {name}? चलिए जल्दी पूरा करते हैं।"),
        ("night_warm_hi_02", "नमस्ते {name}! मैं मदद के लिए तैयार हूँ।"),
    ],
    ("hi-IN", "direct", "early_morning"): [
        ("early_direct_hi_01", "सुप्रभात, {name}। पहले क्या देखें?"),
        ("early_direct_hi_02", "तैयार हूँ, {name}। बताइए।"),
    ],
    ("hi-IN", "direct", "morning"): [
        ("morning_direct_hi_01", "सुप्रभात, {name}। आज क्या करना है?"),
        ("morning_direct_hi_02", "नमस्ते {name}। सीधे शुरू करते हैं।"),
    ],
    ("hi-IN", "direct", "afternoon"): [
        ("afternoon_direct_hi_01", "नमस्कार, {name}। बताइए क्या चाहिए?"),
        ("afternoon_direct_hi_02", "शुभ दोपहर, {name}। मैं तैयार हूँ।"),
    ],
    ("hi-IN", "direct", "evening"): [
        ("evening_direct_hi_01", "शुभ संध्या, {name}। कोई बाकी काम है?"),
        ("evening_direct_hi_02", "नमस्ते {name}। निर्देश दें।"),
    ],
    ("hi-IN", "direct", "late_night"): [
        ("night_direct_hi_01", "नमस्ते {name}। बताइए क्या चाहिए।"),
        ("night_direct_hi_02", "तैयार हूँ, {name}।"),
    ],
}

# Pure greeting detector for chat quick-reply endpoint.
_CHAT_GREETING_RE = re.compile(
    r"^\s*(?:hi+|hlo+|helo+|hello+|hey+|hii+|yo+|gm|ga|ge|good\s+(?:morning|afternoon|evening|night)|"
    r"namaste|namaskar|pranam|salaam|salam|sup|kya\s+haal(?:\s+hai)?|kaise\s+ho)\s*[!.,?\s]*$",
    re.IGNORECASE,
)


def resolve_timezone(tz_name: str | None) -> ZoneInfo:
    candidate = (tz_name or DEFAULT_TIMEZONE).strip() or DEFAULT_TIMEZONE
    try:
        return ZoneInfo(candidate)
    except ZoneInfoNotFoundError:
        return ZoneInfo(DEFAULT_TIMEZONE)


def resolve_time_bucket(local_dt: datetime) -> GreetingTimeBucket:
    minutes = local_dt.hour * 60 + local_dt.minute
    if 5 * 60 <= minutes <= 8 * 60 + 59:
        return "early_morning"
    if 9 * 60 <= minutes <= 11 * 60 + 59:
        return "morning"
    if 12 * 60 <= minutes <= 16 * 60 + 59:
        return "afternoon"
    if 17 * 60 <= minutes <= 20 * 60 + 29:
        return "evening"
    return "late_night"


def _normalize_role(role: str | None) -> str:
    if not role:
        return "employee"
    val = role.strip().lower()
    if val in {"super_admin", "superadmin", "hr_admin", "admin", "hr"}:
        return "hr_admin" if val != "super_admin" else "super_admin"
    if val in {"executive", "ceo", "cfo", "cto", "cxo", "director"}:
        return "executive"
    if val in {"manager", "team_lead", "reporting_manager"}:
        return "manager"
    if val in {"it_admin", "it", "sysadmin"}:
        return "it_admin"
    return "employee"


def _role_starters(role: str) -> list[GreetingStarter]:
    """Return 3 clean RBAC-safe starter chips with ZERO fake employee names."""
    norm = _normalize_role(role)
    if norm in {"hr_admin", "super_admin"}:
        return [
            GreetingStarter(label="Review leave requests", prompt="pending leaves", kind="dashboard"),
            GreetingStarter(label="Add a new employee", prompt="add employee", kind="add"),
            GreetingStarter(label="Search employee directory", prompt="all employees", kind="search"),
        ]
    if norm == "executive":
        return [
            GreetingStarter(label="View pending approvals", prompt="pending approvals", kind="dashboard"),
            GreetingStarter(label="Workforce overview", prompt="headcount summary", kind="analytics"),
            GreetingStarter(label="Payroll run status", prompt="payroll status", kind="payroll"),
        ]
    if norm == "manager":
        return [
            GreetingStarter(label="Team leave requests", prompt="team pending leaves", kind="dashboard"),
            GreetingStarter(label="Today's team attendance", prompt="team attendance today", kind="attendance"),
            GreetingStarter(label="Open my team list", prompt="my team", kind="search"),
        ]
    if norm == "it_admin":
        return [
            GreetingStarter(label="Open support tickets", prompt="open IT tickets", kind="dashboard"),
            GreetingStarter(label="Review asset requests", prompt="pending asset requests", kind="assets"),
            GreetingStarter(label="Asset inventory summary", prompt="asset summary", kind="search"),
        ]
    return [
        GreetingStarter(label="Check my attendance", prompt="my attendance today", kind="attendance"),
        GreetingStarter(label="Apply for leave", prompt="apply leave", kind="leave"),
        GreetingStarter(label="View my leave balance", prompt="my leave balance", kind="dashboard"),
    ]


def _days_until_month_day(month_day: str, today: date) -> int | None:
    try:
        month, day = int(month_day[:2]), int(month_day[3:])
    except (ValueError, IndexError):
        return None
    for year in (today.year, today.year + 1):
        try:
            target = date(year, month, day)
        except ValueError:
            # Handle Feb 29 on non-leap years gracefully by skipping to next valid year.
            continue
        diff = (target - today).days
        if diff >= 0:
            return diff
    return None


def _short_first_name(full_name: str | None) -> str:
    if not full_name:
        return "there"
    cleaned = full_name.strip()
    if not cleaned:
        return "there"
    return cleaned.split()[0]


def _clean_spoken(text: str) -> str:
    # Strip emojis/symbols while preserving Latin + Devanagari letters and combining marks (matras).
    cleaned = re.sub(r"[^\w\s\u0900-\u097F.,'’!?-]", "", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", cleaned).strip()


def _format_context_sentence(parts: list[str], language: GreetingLanguage) -> str | None:
    if not parts:
        return None
    if len(parts) == 1:
        summary = parts[0]
    elif len(parts) == 2:
        joiner = " and " if language == "en-IN" else (" aur " if language == "hinglish" else " और ")
        summary = f"{parts[0]}{joiner}{parts[1]}"
    else:
        joiner = ", and " if language == "en-IN" else (", aur " if language == "hinglish" else ", और ")
        summary = f"{', '.join(parts[:-1])}{joiner}{parts[-1]}"
    if language == "en-IN":
        return f"{summary[0].upper()}{summary[1:]} waiting for your review."
    if language == "hinglish":
        return f"Aapke liye {summary} pending hain."
    return f"आपकी समीक्षा के लिए {summary} लंबित हैं।"


class GreetingService:
    """Business logic for personalized dynamic greetings."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_preferences(self, user_id: uuid.UUID, company_id: uuid.UUID | None) -> GreetingPreferenceData:
        result = await self.session.execute(
            select(UserGreetingPreference).where(UserGreetingPreference.user_id == user_id)
        )
        pref = result.scalar_one_or_none()
        if not pref:
            return GreetingPreferenceData()
        return GreetingPreferenceData(
            display_name_override=pref.display_name_override,
            language=pref.language,  # type: ignore[arg-type]
            tone=pref.tone,  # type: ignore[arg-type]
            show_work_context=bool(pref.show_work_context),
            show_occasions=bool(pref.show_occasions),
            allow_subtle_emoji=bool(pref.allow_subtle_emoji),
            speak_on_voice_open=bool(pref.speak_on_voice_open),
        )

    async def upsert_preferences(
        self,
        user_id: uuid.UUID,
        company_id: uuid.UUID | None,
        payload: GreetingPreferenceUpdateRequest,
    ) -> GreetingPreferenceData:
        result = await self.session.execute(
            select(UserGreetingPreference).where(UserGreetingPreference.user_id == user_id)
        )
        pref = result.scalar_one_or_none()
        if pref is None:
            pref = UserGreetingPreference(
                company_id=company_id,
                user_id=user_id,
                display_name_override=payload.display_name_override,
                language=payload.language,
                tone=payload.tone,
                show_work_context=payload.show_work_context,
                show_occasions=payload.show_occasions,
                allow_subtle_emoji=payload.allow_subtle_emoji,
                speak_on_voice_open=payload.speak_on_voice_open,
            )
            self.session.add(pref)
        else:
            pref.company_id = company_id
            pref.display_name_override = payload.display_name_override
            pref.language = payload.language
            pref.tone = payload.tone
            pref.show_work_context = payload.show_work_context
            pref.show_occasions = payload.show_occasions
            pref.allow_subtle_emoji = payload.allow_subtle_emoji
            pref.speak_on_voice_open = payload.speak_on_voice_open
        await self.session.commit()
        await self.session.refresh(pref)
        return GreetingPreferenceData(
            display_name_override=pref.display_name_override,
            language=pref.language,  # type: ignore[arg-type]
            tone=pref.tone,  # type: ignore[arg-type]
            show_work_context=bool(pref.show_work_context),
            show_occasions=bool(pref.show_occasions),
            allow_subtle_emoji=bool(pref.allow_subtle_emoji),
            speak_on_voice_open=bool(pref.speak_on_voice_open),
        )

    async def get_org_note(self, company_id: uuid.UUID | None) -> OrgGreetingNoteData | None:
        if not company_id:
            return None
        result = await self.session.execute(
            select(OrgGreetingNote).where(OrgGreetingNote.company_id == company_id)
        )
        note = result.scalar_one_or_none()
        if not note or not note.is_active or not note.message:
            return None
        now_utc = datetime.now(dt_timezone.utc)
        if note.expires_at is not None:
            exp = note.expires_at if note.expires_at.tzinfo else note.expires_at.replace(tzinfo=dt_timezone.utc)
            if exp <= now_utc:
                return None
        return OrgGreetingNoteData(
            id=note.id,
            message=note.message,
            expires_at=note.expires_at,
            is_active=bool(note.is_active),
            updated_at=note.updated_at,
        )

    async def upsert_org_note(
        self,
        company_id: uuid.UUID,
        actor_id: uuid.UUID,
        actor_email: str | None,
        payload: OrgGreetingNoteUpdateRequest,
    ) -> OrgGreetingNoteData:
        result = await self.session.execute(
            select(OrgGreetingNote).where(OrgGreetingNote.company_id == company_id)
        )
        note = result.scalar_one_or_none()
        is_clear = not payload.is_active or not payload.message
        if note is None:
            action = "GREETING_ORG_NOTE_CLEARED" if is_clear else "GREETING_ORG_NOTE_CREATED"
            note = OrgGreetingNote(
                company_id=company_id,
                message=payload.message,
                expires_at=payload.expires_at,
                is_active=False if is_clear else payload.is_active,
                updated_by_id=actor_id,
            )
            self.session.add(note)
        else:
            action = "GREETING_ORG_NOTE_CLEARED" if is_clear else "GREETING_ORG_NOTE_UPDATED"
            note.message = payload.message
            note.expires_at = payload.expires_at
            note.is_active = False if is_clear else payload.is_active
            note.updated_by_id = actor_id

        await self.session.flush()

        audit = AuditLog(
            user_id=actor_id,
            actor_id=actor_id,
            company_id=company_id,
            action=action,
            entity_type="org_greeting_note",
            entity_id=str(note.id),
            email=actor_email,
            details=f"Org greeting note {'cleared' if is_clear else 'saved'}.",
            metadata_json={
                "is_active": bool(note.is_active),
                "has_message": bool(note.message),
                "expires_at": note.expires_at.isoformat() if note.expires_at else None,
            },
        )
        self.session.add(audit)
        await self.session.commit()
        await self.session.refresh(note)

        return OrgGreetingNoteData(
            id=note.id,
            message=note.message,
            expires_at=note.expires_at,
            is_active=bool(note.is_active),
            updated_at=note.updated_at,
        )

    async def list_occasions(
        self,
        company_id: uuid.UUID | None,
        upcoming_days: int = 30,
        tz_name: str | None = DEFAULT_TIMEZONE,
    ) -> list[OfficeOccasionData]:
        tz = resolve_timezone(tz_name)
        today = datetime.now(tz).date()

        items: list[OfficeOccasionData] = []
        seen_keys: set[tuple[str, str]] = set()

        if company_id:
            result = await self.session.execute(
                select(OfficeOccasion).where(
                    OfficeOccasion.company_id == company_id,
                    OfficeOccasion.is_active.is_(True),
                )
            )
            for row in result.scalars().all():
                days_until = _days_until_month_day(row.month_day, today)
                if days_until is not None and days_until <= upcoming_days:
                    items.append(
                        OfficeOccasionData(
                            id=str(row.id),
                            title=row.title,
                            month_day=row.month_day,
                            greeting_line=row.greeting_line,
                            is_active=bool(row.is_active),
                            is_default=False,
                            days_until=days_until,
                        )
                    )
                    seen_keys.add((row.title.strip().lower(), row.month_day))

        for occ in DEFAULT_CALENDAR_OCCASIONS:
            key = (occ["title"].strip().lower(), occ["month_day"])
            if key in seen_keys:
                continue
            days_until = _days_until_month_day(occ["month_day"], today)
            if days_until is not None and days_until <= upcoming_days:
                items.append(
                    OfficeOccasionData(
                        id=occ["id"],
                        title=occ["title"],
                        month_day=occ["month_day"],
                        greeting_line=occ["greeting_line"],
                        is_active=True,
                        is_default=True,
                        days_until=days_until,
                    )
                )

        items.sort(key=lambda x: (x.days_until if x.days_until is not None else 999, x.title.lower()))
        return items

    async def create_occasion(
        self,
        company_id: uuid.UUID,
        actor_id: uuid.UUID,
        payload: OfficeOccasionCreateRequest,
    ) -> OfficeOccasionData:
        occ = OfficeOccasion(
            company_id=company_id,
            title=payload.title,
            month_day=payload.month_day,
            greeting_line=payload.greeting_line,
            is_active=payload.is_active,
            created_by_id=actor_id,
        )
        self.session.add(occ)
        await self.session.commit()
        await self.session.refresh(occ)
        today = datetime.now(resolve_timezone(DEFAULT_TIMEZONE)).date()
        return OfficeOccasionData(
            id=str(occ.id),
            title=occ.title,
            month_day=occ.month_day,
            greeting_line=occ.greeting_line,
            is_active=bool(occ.is_active),
            is_default=False,
            days_until=_days_until_month_day(occ.month_day, today),
        )

    async def delete_occasion(self, company_id: uuid.UUID, occasion_id: uuid.UUID) -> bool:
        result = await self.session.execute(
            delete(OfficeOccasion).where(
                OfficeOccasion.id == occasion_id,
                OfficeOccasion.company_id == company_id,
            )
        )
        await self.session.commit()
        return (result.rowcount or 0) > 0

    async def list_celebrations(
        self,
        company_id: uuid.UUID | None,
        upcoming_days: int = 30,
        tz_name: str | None = DEFAULT_TIMEZONE,
    ) -> CelebrationsData:
        if not company_id:
            return CelebrationsData(upcoming_days=upcoming_days, items=[])

        tz = resolve_timezone(tz_name)
        today = datetime.now(tz).date()

        result = await self.session.execute(
            select(
                Employee.id,
                Employee.first_name,
                Employee.last_name,
                Employee.department,
                Employee.date_of_birth,
                Employee.joining_date,
            ).where(
                Employee.company_id == company_id,
                Employee.is_deleted.is_(False),
                Employee.is_active.is_(True),
            )
        )

        items: list[CelebrationItem] = []
        for emp_id, first_name, last_name, department, dob, joining_date in result.all():
            display_name = " ".join(p for p in [first_name, last_name] if p and p.strip()).strip() or "Team Member"

            # Birthday: strictly expose month + day ONLY (NEVER birth year or age).
            if dob is not None:
                bday_md = f"{dob.month:02d}-{dob.day:02d}"
                days_until = _days_until_month_day(bday_md, today)
                if days_until is not None and days_until <= upcoming_days:
                    items.append(
                        CelebrationItem(
                            employee_id=emp_id,
                            display_name=display_name,
                            department=department,
                            celebration_type="birthday",
                            birth_month_day=bday_md,
                            days_until=days_until,
                        )
                    )

            # Work Anniversary: month + day + completed years.
            if joining_date is not None:
                anniv_md = f"{joining_date.month:02d}-{joining_date.day:02d}"
                days_until = _days_until_month_day(anniv_md, today)
                if days_until is not None and days_until <= upcoming_days:
                    target_year = today.year if (today + timedelta(days=days_until)).year == today.year else today.year + 1
                    years = target_year - joining_date.year
                    if years >= 1:
                        items.append(
                            CelebrationItem(
                                employee_id=emp_id,
                                display_name=display_name,
                                department=department,
                                celebration_type="work_anniversary",
                                anniversary_month_day=anniv_md,
                                years=years,
                                days_until=days_until,
                            )
                        )

        items.sort(key=lambda x: (x.days_until, x.display_name.lower()))
        return CelebrationsData(upcoming_days=upcoming_days, items=items)

    async def _resolve_user_and_employee(
        self,
        user_id: uuid.UUID,
        company_id: uuid.UUID | None,
    ) -> tuple[User | None, Employee | None]:
        user_res = await self.session.execute(select(User).where(User.id == user_id))
        user = user_res.scalar_one_or_none()
        if not user:
            return None, None

        emp_query = select(Employee).where(
            Employee.is_deleted.is_(False),
            Employee.user_id == user_id,
        )
        if company_id:
            emp_query = emp_query.where(Employee.company_id == company_id)
        emp_res = await self.session.execute(emp_query)
        employee = emp_res.scalars().first()
        return user, employee

    async def _resolve_personal_milestone(
        self,
        employee: Employee | None,
        today: date,
        display_name: str,
        language: GreetingLanguage,
        allow_emoji: bool,
    ) -> tuple[str, str, str] | None:
        """Return (greeting_id, headline, context_line) for the authenticated user's milestone."""
        if not employee:
            return None

        sparkle = " ✨" if allow_emoji else ""
        party = " 🎉" if allow_emoji else ""

        # 1a. New Joiner (joining_date within last 7 days)
        if employee.joining_date is not None:
            days_since_join = (today - employee.joining_date).days
            if 0 <= days_since_join <= 7:
                if language == "hinglish":
                    return (
                        f"milestone_new_joiner_{today.isoformat()}",
                        f"Welcome aboard, {display_name}!{sparkle}",
                        "Aapka pehla week shuru hai — koi bhi help chahiye to batao.",
                    )
                if language == "hi-IN":
                    return (
                        f"milestone_new_joiner_{today.isoformat()}",
                        f"टीम में आपका स्वागत है, {display_name}!{sparkle}",
                        "आपका पहला सप्ताह शुभ हो — किसी भी मदद के लिए पूछें।",
                    )
                return (
                    f"milestone_new_joiner_{today.isoformat()}",
                    f"Welcome aboard, {display_name}!{sparkle}",
                    "Wishing you a great first week — ask me anything as you settle in.",
                )

        # 1b. Birthday today (Month + Day ONLY — NEVER birth year or age!)
        if employee.date_of_birth is not None:
            if (employee.date_of_birth.month, employee.date_of_birth.day) == (today.month, today.day):
                if language == "hinglish":
                    return (
                        f"milestone_birthday_{today.strftime('%m_%d')}",
                        f"Happy Birthday, {display_name}!{party}",
                        "Aaj ka din khoob enjoy karo.",
                    )
                if language == "hi-IN":
                    return (
                        f"milestone_birthday_{today.strftime('%m_%d')}",
                        f"जन्मदिन की हार्दिक शुभकामनाएँ, {display_name}!{party}",
                        "आपका दिन खुशियों से भरा रहे।",
                    )
                return (
                    f"milestone_birthday_{today.strftime('%m_%d')}",
                    f"Happy Birthday, {display_name}!{party}",
                    "Wishing you a wonderful day ahead.",
                )

        # 1c. Work Anniversary (joining_date month+day match, years >= 1)
        if employee.joining_date is not None:
            if (employee.joining_date.month, employee.joining_date.day) == (today.month, today.day):
                years = today.year - employee.joining_date.year
                if years >= 1:
                    yr_label = "year" if years == 1 else "years"
                    if language == "hinglish":
                        return (
                            f"milestone_anniversary_{years}_{today.strftime('%m_%d')}",
                            f"Happy {years}-{yr_label} work anniversary, {display_name}!{sparkle}",
                            f"Team ke saath {years} {yr_label} poore karne par badhai.",
                        )
                    if language == "hi-IN":
                        return (
                            f"milestone_anniversary_{years}_{today.strftime('%m_%d')}",
                            f"{years} वर्ष की कार्य वर्षगांठ की शुभकामनाएँ, {display_name}!{sparkle}",
                            "टीम में आपके योगदान के लिए धन्यवाद।",
                        )
                    return (
                        f"milestone_anniversary_{years}_{today.strftime('%m_%d')}",
                        f"Happy {years}-{yr_label} work anniversary, {display_name}!{sparkle}",
                        f"Thank you for {years} {yr_label} of contribution with the team.",
                    )

        # 1d. Welcome Back After Leave (approved leave ended yesterday)
        yesterday = today - timedelta(days=1)
        try:
            res = await self.session.execute(
                select(func.count(LeaveRequest.id)).where(
                    LeaveRequest.employee_id == employee.id,
                    LeaveRequest.status.in_(["APPROVED", "approved"]),
                    LeaveRequest.end_date == yesterday,
                )
            )
            if (res.scalar() or 0) > 0:
                if language == "hinglish":
                    return (
                        f"milestone_welcome_back_{today.isoformat()}",
                        f"Welcome back, {display_name}.",
                        "Hope chhutti achhi rahi — aaram se catch up karte hain.",
                    )
                if language == "hi-IN":
                    return (
                        f"milestone_welcome_back_{today.isoformat()}",
                        f"वापसी पर स्वागत है, {display_name}।",
                        "आशा है आपका अवकाश अच्छा रहा।",
                    )
                return (
                    f"milestone_welcome_back_{today.isoformat()}",
                    f"Welcome back, {display_name}.",
                    "Hope you had a restful break — let's ease back into the day.",
                )
        except Exception as exc:
            logger.debug("Skipping welcome-back check: %s", exc)

        return None

    async def _safe_scalar_count(self, stmt: Any) -> int:
        try:
            res = await self.session.execute(stmt)
            return int(res.scalar() or 0)
        except Exception as exc:
            logger.debug("Skipping context count query: %s", exc)
            return 0

    async def _build_role_context_line(
        self,
        role: str,
        user_id: uuid.UUID,
        company_id: uuid.UUID | None,
        employee: Employee | None,
        today: date,
        language: GreetingLanguage,
    ) -> str | None:
        """Build 1 short RBAC-safe live work context sentence.

        NEVER exposes salaries, CTCs, PIP notes, POSH cases, raw 360 feedback,
        or other employees' private requests.
        """
        if not company_id:
            return None

        norm = _normalize_role(role)
        parts: list[str] = []

        if norm in {"hr_admin", "super_admin"}:
            leave_cnt = await self._safe_scalar_count(
                select(func.count(LeaveRequest.id))
                .join(Employee, Employee.id == LeaveRequest.employee_id)
                .where(
                    Employee.company_id == company_id,
                    LeaveRequest.status.in_(["PENDING", "pending"]),
                )
            )
            asset_req_cnt = await self._safe_scalar_count(
                select(func.count(AssetRequest.id)).where(
                    AssetRequest.company_id == company_id,
                    AssetRequest.status.in_(["PENDING", "pending"]),
                )
            )
            doc_cnt = await self._safe_scalar_count(
                select(func.count(EmployeeDocument.id))
                .join(Employee, Employee.id == EmployeeDocument.employee_id)
                .where(
                    Employee.company_id == company_id,
                    EmployeeDocument.is_deleted.is_(False),
                    EmployeeDocument.is_verified.is_(False),
                )
            )
            visitor_cnt = await self._safe_scalar_count(
                select(func.count(Visitor.id)).where(
                    Visitor.company_id == company_id,
                    Visitor.status.in_(["EXPECTED", "WAITING", "PENDING", "expected", "waiting", "pending"]),
                )
            )
            if leave_cnt:
                parts.append(f"{leave_cnt} leave request{'s' if leave_cnt != 1 else ''}")
            if asset_req_cnt:
                parts.append(f"{asset_req_cnt} asset request{'s' if asset_req_cnt != 1 else ''}")
            if doc_cnt:
                parts.append(f"{doc_cnt} document verification{'s' if doc_cnt != 1 else ''}")
            if visitor_cnt:
                parts.append(f"{visitor_cnt} waiting visitor pass{'es' if visitor_cnt != 1 else ''}")
            return _format_context_sentence(parts, language)

        if norm == "executive":
            offer_cnt = await self._safe_scalar_count(
                select(func.count(Offer.id)).where(
                    Offer.company_id == company_id,
                    Offer.status.in_(["PENDING", "PENDING_APPROVAL", "pending", "pending_approval"]),
                )
            )
            req_cnt = await self._safe_scalar_count(
                select(func.count(JobRequisition.id)).where(
                    JobRequisition.company_id == company_id,
                    JobRequisition.status.in_(["PENDING", "PENDING_APPROVAL", "pending", "pending_approval"]),
                )
            )
            payroll_cnt = await self._safe_scalar_count(
                select(func.count(PayrollRun.id)).where(
                    PayrollRun.company_id == company_id,
                    PayrollRun.status.in_(["PENDING_APPROVAL", "DRAFT", "REVIEW", "pending_approval"]),
                )
            )
            if offer_cnt:
                parts.append(f"{offer_cnt} offer approval{'s' if offer_cnt != 1 else ''}")
            if req_cnt:
                parts.append(f"{req_cnt} requisition approval{'s' if req_cnt != 1 else ''}")
            if payroll_cnt:
                parts.append(f"{payroll_cnt} payroll run{'s' if payroll_cnt != 1 else ''}")
            return _format_context_sentence(parts, language)

        if norm == "manager":
            if employee:
                direct_leave_cnt = await self._safe_scalar_count(
                    select(func.count(LeaveRequest.id))
                    .join(Employee, Employee.id == LeaveRequest.employee_id)
                    .where(
                        Employee.company_id == company_id,
                        or_(
                            Employee.reporting_manager_id == employee.id,
                            Employee.manager_id == employee.id,
                        ),
                        LeaveRequest.status.in_(["PENDING", "pending"]),
                    )
                )
                if direct_leave_cnt:
                    parts.append(f"{direct_leave_cnt} team leave request{'s' if direct_leave_cnt != 1 else ''}")
            return _format_context_sentence(parts, language)

        if norm == "it_admin":
            ticket_cnt = await self._safe_scalar_count(
                select(func.count(HelpdeskTicket.id)).where(
                    HelpdeskTicket.company_id == company_id,
                    HelpdeskTicket.status.in_(["OPEN", "IN_PROGRESS", "PENDING", "open", "in_progress", "pending"]),
                )
            )
            asset_req_cnt = await self._safe_scalar_count(
                select(func.count(AssetRequest.id)).where(
                    AssetRequest.company_id == company_id,
                    AssetRequest.status.in_(["PENDING", "pending"]),
                )
            )
            if ticket_cnt:
                parts.append(f"{ticket_cnt} open IT ticket{'s' if ticket_cnt != 1 else ''}")
            if asset_req_cnt:
                parts.append(f"{asset_req_cnt} asset request{'s' if asset_req_cnt != 1 else ''}")
            return _format_context_sentence(parts, language)

        # Employee context (strictly self-scoped).
        if employee:
            att_cnt = await self._safe_scalar_count(
                select(func.count(Attendance.id)).where(
                    Attendance.employee_id == employee.id,
                    Attendance.date == today,
                    Attendance.check_in_time.is_not(None),
                )
            )
            policy_cnt = await self._safe_scalar_count(
                select(func.count(PolicyAcknowledgementAssignment.id)).where(
                    PolicyAcknowledgementAssignment.employee_id == employee.id,
                    PolicyAcknowledgementAssignment.company_id == company_id,
                    PolicyAcknowledgementAssignment.status.in_(["PENDING", "OVERDUE", "pending", "overdue"]),
                )
            )
            self_review_cnt = await self._safe_scalar_count(
                select(func.count(PerformanceReview.id)).where(
                    PerformanceReview.employee_id == employee.id,
                    PerformanceReview.self_rating.is_(None),
                )
            )
            if att_cnt == 0:
                if language == "hinglish":
                    parts.append("aaj ka check-in abhi pending hai")
                elif language == "hi-IN":
                    parts.append("आज का चेक-इन अभी बाकी है")
                else:
                    return "You haven't checked in yet today."
            if policy_cnt:
                parts.append(f"{policy_cnt} policy acknowledgement{'s' if policy_cnt != 1 else ''}")
            if self_review_cnt:
                parts.append(f"{self_review_cnt} self-review{'s' if self_review_cnt != 1 else ''}")
            if not parts:
                return None
            if language == "en-IN":
                return f"You have {', '.join(parts)} pending."
            if language == "hinglish":
                return f"Aapke paas {', '.join(parts)} pending hai."
            return f"आपके लिए {', '.join(parts)} लंबित है।"

        return None

    def _pick_time_rotation_headline(
        self,
        *,
        name: str,
        weekday: str,
        time_bucket: GreetingTimeBucket,
        language: GreetingLanguage,
        tone: GreetingTone,
        allow_emoji: bool,
        last_greeting_id: str | None,
    ) -> tuple[str, str]:
        candidates = _HEADLINE_POOL.get(
            (language, tone, time_bucket),
            _HEADLINE_POOL[("en-IN", "calm", "morning")],
        )
        filtered = [c for c in candidates if c[0] != last_greeting_id] or candidates
        # Deterministic daily+weekday index that avoids consecutive repeats.
        idx = hash((date.today().isoformat(), weekday, last_greeting_id or "")) % len(filtered)
        gid, template = filtered[idx]
        headline = template.format(
            name=name,
            weekday=weekday,
            emoji_sun=" ☀️" if allow_emoji else "",
        )
        return gid, headline

    async def _polish_with_ollama(
        self,
        *,
        display_name: str,
        role: str,
        language: GreetingLanguage,
        tone: GreetingTone,
        time_bucket: GreetingTimeBucket,
        weekday: str,
        matched_rule: str,
        base_headline: str,
        base_context_line: str | None,
        allow_emoji: bool,
        surface: str,
        user_message: str | None = None,
    ) -> tuple[str, str | None, str, str] | None:
        """Use local Ollama to naturally phrase the greeting strictly from safe facts.

        Returns (headline, context_line, spoken_greeting, model_name) or None on fallback.
        """
        if not getattr(settings, "OLLAMA_ENABLED", True):
            return None

        model_name = (getattr(settings, "OLLAMA_DEFAULT_MODEL", None) or "llama3.2:3b").strip()
        lang_instruction = {
            "en-IN": "Use crisp, natural Indian English.",
            "hinglish": "Use natural Hinglish (Roman script Hindi + English mix, like 'Good morning Vinit, aaj kya dekhna hai?'). Never use Devanagari.",
            "hi-IN": "Use natural, polite Hindi in Devanagari script.",
        }[language]
        tone_instruction = {
            "calm": "Tone: calm, composed, reassuring, minimal.",
            "warm": "Tone: warm, friendly, encouraging, human.",
            "direct": "Tone: crisp, concise, action-oriented.",
        }[tone]
        emoji_rule = (
            "At most 1 subtle emoji is allowed in headline only; NEVER put emojis in spoken_greeting."
            if allow_emoji
            else "Do NOT use any emojis."
        )

        system_prompt = (
            "You are the greeting writer for OFC360 HR Assistant.\n"
            f"{lang_instruction}\n"
            f"{tone_instruction}\n"
            f"{emoji_rule}\n"
            "STRICT RULES:\n"
            "1. Return ONLY a valid JSON object with keys: headline, context_line, spoken_greeting.\n"
            "2. headline must be ONLY a short greeting addressing the user by first name (max 8 words). Do NOT put pending counts or tasks inside headline.\n"
            "3. Preserve ALL facts and exact numbers from base_context_line. NEVER invent counts, tasks, names, salaries, CTCs, birth years, or ages.\n"
            "4. If base_context_line is null, set context_line to null.\n"
            "5. If base_context_line is non-null, keep context_line to 1 short sentence (max 18 words).\n"
            "6. spoken_greeting should be plain natural text for voice TTS (no emojis, no markdown).\n"
            "7. Output JSON only — no prose, no code fences."
        )

        facts = {
            "user_first_name": display_name,
            "role": _normalize_role(role),
            "weekday": weekday,
            "time_bucket": time_bucket,
            "surface": surface,
            "matched_rule": matched_rule,
            "base_headline": base_headline,
            "base_context_line": base_context_line,
        }
        if user_message:
            facts["user_chat_message"] = user_message

        prompt = f"Write a fresh natural greeting from these verified facts:\n{json.dumps(facts, ensure_ascii=False)}"

        try:
            llm = get_llm_client()
            raw = await asyncio.wait_for(
                llm.complete(
                    prompt=prompt,
                    system=system_prompt,
                    model=model_name,
                    temperature=0.65,
                    num_predict=160,
                    json_mode=True,
                ),
                timeout=15.0,
            )
            cleaned = (raw or "").strip()
            if cleaned.startswith("```"):
                cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE | re.DOTALL).strip()
            parsed = json.loads(cleaned)
            if not isinstance(parsed, dict):
                return None

            headline = str(parsed.get("headline") or "").strip()
            if not headline or len(headline) > 140:
                return None

            raw_ctx = parsed.get("context_line")
            if base_context_line is None:
                context_line = None
            else:
                context_line = str(raw_ctx).strip() if raw_ctx not in (None, "") else base_context_line
                if len(context_line) > 220:
                    context_line = base_context_line

            spoken_raw = str(parsed.get("spoken_greeting") or "").strip()
            spoken = _clean_spoken(spoken_raw) if spoken_raw else _clean_spoken(
                f"{headline} {context_line}" if context_line else headline
            )
            return headline, context_line, spoken, model_name
        except Exception as exc:
            logger.debug("Ollama greeting generation skipped (falling back to template): %s", exc)
            return None

    async def resolve_current_greeting(
        self,
        *,
        user_id: uuid.UUID,
        company_id: uuid.UUID | None,
        role: str,
        timezone_name: str | None = DEFAULT_TIMEZONE,
        language_override: GreetingLanguage | None = None,
        tone_override: GreetingTone | None = None,
        last_greeting_id: str | None = None,
        surface: str = "home",
        use_ai: bool = True,
        user_message: str | None = None,
    ) -> GreetingCurrentData:
        prefs = await self.get_preferences(user_id, company_id)
        language: GreetingLanguage = language_override or prefs.language
        tone: GreetingTone = tone_override or prefs.tone
        allow_emoji = prefs.allow_subtle_emoji and surface != "voice"

        tz = resolve_timezone(timezone_name)
        local_now = datetime.now(tz)
        today = local_now.date()
        weekday = local_now.strftime("%A")
        time_bucket = resolve_time_bucket(local_now)

        user, employee = await self._resolve_user_and_employee(user_id, company_id)
        raw_name = prefs.display_name_override or (
            employee.first_name if employee and employee.first_name else (user.name if user else None)
        )
        display_name = _short_first_name(raw_name)
        starters = _role_starters(role)

        # Always compute base time-of-day headline so we have a clean fallback.
        rot_id, rot_headline = self._pick_time_rotation_headline(
            name=display_name,
            weekday=weekday,
            time_bucket=time_bucket,
            language=language,
            tone=tone,
            allow_emoji=allow_emoji,
            last_greeting_id=last_greeting_id,
        )

        greeting_id = rot_id
        headline = rot_headline
        context_line: str | None = None
        matched_rule = "time_rotation"

        # 1. Personal Milestone (highest priority)
        milestone = await self._resolve_personal_milestone(
            employee=employee,
            today=today,
            display_name=display_name,
            language=language,
            allow_emoji=allow_emoji,
        )
        if milestone:
            greeting_id, headline, context_line = milestone
            matched_rule = "personal_milestone"
        else:
            # 2. Active Org Greeting Banner Note
            org_note = await self.get_org_note(company_id)
            if org_note and org_note.message:
                greeting_id = f"org_note_{org_note.id}"
                context_line = org_note.message
                matched_rule = "org_note"
            else:
                # 3. Company Occasion / Festival
                occasion_matched = False
                if prefs.show_occasions:
                    occasions = await self.list_occasions(company_id, upcoming_days=0, tz_name=timezone_name)
                    if occasions:
                        occ = occasions[0]
                        greeting_id = f"occasion_{occ.id}"
                        context_line = occ.greeting_line
                        matched_rule = "occasion"
                        occasion_matched = True

                # 4. Live RBAC-safe Role Context Subtitle
                if not occasion_matched and prefs.show_work_context:
                    ctx = await self._build_role_context_line(
                        role=role,
                        user_id=user_id,
                        company_id=company_id,
                        employee=employee,
                        today=today,
                        language=language,
                    )
                    if ctx:
                        context_line = ctx
                        matched_rule = "role_context"

        spoken = _clean_spoken(f"{headline} {context_line}" if context_line else headline)
        generated_by: str = "template"
        model_used: str | None = None

        if use_ai:
            ai_result = await self._polish_with_ollama(
                display_name=display_name,
                role=role,
                language=language,
                tone=tone,
                time_bucket=time_bucket,
                weekday=weekday,
                matched_rule=matched_rule,
                base_headline=headline,
                base_context_line=context_line,
                allow_emoji=allow_emoji,
                surface=surface,
                user_message=user_message,
            )
            if ai_result:
                headline, context_line, spoken, model_used = ai_result
                generated_by = "ollama"
                greeting_id = f"{greeting_id}_ai"

        return GreetingCurrentData(
            greeting_id=greeting_id,
            headline=headline,
            context_line=context_line,
            spoken_greeting=spoken,
            matched_rule=matched_rule,  # type: ignore[arg-type]
            time_bucket=time_bucket,
            language=language,
            tone=tone,
            starters=starters,
            generated_by=generated_by,  # type: ignore[arg-type]
            model=model_used,
        )

    async def _gather_safe_live_facts(
        self,
        *,
        user_id: uuid.UUID,
        company_id: uuid.UUID | None,
        role: str,
        display_name: str,
        employee: Employee | None,
        today: date,
        local_now: datetime,
    ) -> dict[str, Any]:
        """Gather a strictly RBAC-safe, privacy-safe live snapshot from PostgreSQL.

        NEVER includes salaries, CTCs, PIP notes, POSH cases, raw 360 feedback,
        credentials, or other employees' private requests.
        """
        norm = _normalize_role(role)
        facts: dict[str, Any] = {
            "user_first_name": display_name,
            "role": norm,
            "local_date": today.isoformat(),
            "weekday": local_now.strftime("%A"),
            "local_time": local_now.strftime("%H:%M"),
            "company_name": None,
        }

        if company_id:
            try:
                comp_res = await self.session.execute(
                    select(Company.name).where(Company.id == company_id)
                )
                facts["company_name"] = comp_res.scalar_one_or_none()
            except Exception:
                pass

            org_note = await self.get_org_note(company_id)
            if org_note and org_note.message:
                facts["active_org_banner"] = org_note.message

            occasions = await self.list_occasions(company_id, upcoming_days=7, tz_name=str(local_now.tzinfo or DEFAULT_TIMEZONE))
            if occasions:
                facts["upcoming_occasions"] = [
                    {"title": o.title, "month_day": o.month_day, "days_until": o.days_until}
                    for o in occasions[:3]
                ]

        # Self-scoped facts for the authenticated user (if linked to an employee record).
        if employee:
            att_res = await self.session.execute(
                select(Attendance.check_in_time, Attendance.check_out_time, Attendance.status)
                .where(
                    Attendance.employee_id == employee.id,
                    Attendance.date == today,
                )
                .order_by(Attendance.created_at.desc())
                .limit(1)
            )
            att_row = att_res.first()
            facts["my_attendance_today"] = (
                {
                    "checked_in": att_row[0] is not None,
                    "check_in_time": str(att_row[0]) if att_row[0] else None,
                    "check_out_time": str(att_row[1]) if att_row[1] else None,
                    "status": str(att_row[2]) if att_row[2] else None,
                }
                if att_row
                else {"checked_in": False}
            )
            facts["my_pending_leave_requests"] = await self._safe_scalar_count(
                select(func.count(LeaveRequest.id)).where(
                    LeaveRequest.employee_id == employee.id,
                    LeaveRequest.status.in_(["PENDING", "pending"]),
                )
            )
            facts["my_pending_policy_acks"] = await self._safe_scalar_count(
                select(func.count(PolicyAcknowledgementAssignment.id)).where(
                    PolicyAcknowledgementAssignment.employee_id == employee.id,
                    PolicyAcknowledgementAssignment.status.in_(["PENDING", "OVERDUE", "pending", "overdue"]),
                )
            )
            facts["my_pending_self_reviews"] = await self._safe_scalar_count(
                select(func.count(PerformanceReview.id)).where(
                    PerformanceReview.employee_id == employee.id,
                    PerformanceReview.self_rating.is_(None),
                )
            )

        # Role-gated org summary counts (NO private details, NO salaries/POSH/PIP).
        if company_id and norm in {"hr_admin", "super_admin"}:
            facts["active_employees_count"] = await self._safe_scalar_count(
                select(func.count(Employee.id)).where(
                    Employee.company_id == company_id,
                    Employee.is_deleted.is_(False),
                    Employee.is_active.is_(True),
                )
            )
            facts["pending_leave_approvals"] = await self._safe_scalar_count(
                select(func.count(LeaveRequest.id))
                .join(Employee, Employee.id == LeaveRequest.employee_id)
                .where(
                    Employee.company_id == company_id,
                    LeaveRequest.status.in_(["PENDING", "pending"]),
                )
            )
            facts["pending_asset_requests"] = await self._safe_scalar_count(
                select(func.count(AssetRequest.id)).where(
                    AssetRequest.company_id == company_id,
                    AssetRequest.status.in_(["PENDING", "pending"]),
                )
            )
            facts["pending_document_verifications"] = await self._safe_scalar_count(
                select(func.count(EmployeeDocument.id))
                .join(Employee, Employee.id == EmployeeDocument.employee_id)
                .where(
                    Employee.company_id == company_id,
                    EmployeeDocument.is_deleted.is_(False),
                    EmployeeDocument.is_verified.is_(False),
                )
            )
            facts["waiting_visitor_passes"] = await self._safe_scalar_count(
                select(func.count(Visitor.id)).where(
                    Visitor.company_id == company_id,
                    Visitor.status.in_(["EXPECTED", "WAITING", "PENDING", "expected", "waiting", "pending"]),
                )
            )
        elif company_id and norm == "executive":
            facts["active_employees_count"] = await self._safe_scalar_count(
                select(func.count(Employee.id)).where(
                    Employee.company_id == company_id,
                    Employee.is_deleted.is_(False),
                    Employee.is_active.is_(True),
                )
            )
            facts["pending_offer_approvals"] = await self._safe_scalar_count(
                select(func.count(Offer.id)).where(
                    Offer.company_id == company_id,
                    Offer.status.in_(["PENDING", "PENDING_APPROVAL", "pending", "pending_approval"]),
                )
            )
            facts["pending_requisition_approvals"] = await self._safe_scalar_count(
                select(func.count(JobRequisition.id)).where(
                    JobRequisition.company_id == company_id,
                    JobRequisition.status.in_(["PENDING", "PENDING_APPROVAL", "pending", "pending_approval"]),
                )
            )
            facts["pending_payroll_runs"] = await self._safe_scalar_count(
                select(func.count(PayrollRun.id)).where(
                    PayrollRun.company_id == company_id,
                    PayrollRun.status.in_(["PENDING_APPROVAL", "DRAFT", "REVIEW", "pending_approval"]),
                )
            )
        elif company_id and norm == "manager" and employee:
            facts["team_pending_leave_approvals"] = await self._safe_scalar_count(
                select(func.count(LeaveRequest.id))
                .join(Employee, Employee.id == LeaveRequest.employee_id)
                .where(
                    Employee.company_id == company_id,
                    or_(
                        Employee.reporting_manager_id == employee.id,
                        Employee.manager_id == employee.id,
                    ),
                    LeaveRequest.status.in_(["PENDING", "pending"]),
                )
            )
        elif company_id and norm == "it_admin":
            facts["open_it_tickets"] = await self._safe_scalar_count(
                select(func.count(HelpdeskTicket.id)).where(
                    HelpdeskTicket.company_id == company_id,
                    HelpdeskTicket.status.in_(["OPEN", "IN_PROGRESS", "PENDING", "open", "in_progress", "pending"]),
                )
            )
            facts["pending_asset_requests"] = await self._safe_scalar_count(
                select(func.count(AssetRequest.id)).where(
                    AssetRequest.company_id == company_id,
                    AssetRequest.status.in_(["PENDING", "pending"]),
                )
            )

        return facts

    async def _answer_any_message_with_ollama(
        self,
        *,
        user_message: str,
        facts: dict[str, Any],
        language: GreetingLanguage,
        tone: GreetingTone,
        allow_emoji: bool,
    ) -> tuple[str, str, str | None, str, str] | None:
        """Answer ANY user message accurately using live safe facts + local Ollama.

        Returns (headline, answer, context_line, spoken_greeting, model_name) or None.
        """
        if not getattr(settings, "OLLAMA_ENABLED", True):
            return None

        model_name = (getattr(settings, "OLLAMA_DEFAULT_MODEL", None) or "llama3.2:3b").strip()
        lang_instruction = {
            "en-IN": "Respond in crisp, natural Indian English.",
            "hinglish": "Respond in natural Hinglish (Roman script Hindi + English mix). Never use Devanagari.",
            "hi-IN": "Respond in natural, polite Hindi in Devanagari script.",
        }[language]
        tone_instruction = {
            "calm": "Tone: calm, clear, respectful, reassuring.",
            "warm": "Tone: warm, friendly, helpful, human.",
            "direct": "Tone: direct, crisp, accurate, to the point.",
        }[tone]
        emoji_rule = (
            "At most 1 subtle emoji allowed in headline; NEVER put emojis in spoken_greeting."
            if allow_emoji
            else "Do NOT use any emojis."
        )

        system_prompt = (
            "You are the OFC360 AI Assistant.\n"
            "The user can ask you ANYTHING — HR/workspace questions, attendance, leaves, company info, "
            "or general knowledge/how-to questions.\n"
            f"{lang_instruction}\n"
            f"{tone_instruction}\n"
            f"{emoji_rule}\n"
            "STRICT RULES:\n"
            "1. Return ONLY a valid JSON object with keys: headline, answer, context_line, spoken_greeting.\n"
            "2. Directly and accurately answer the user's exact message in 'answer' (1-4 short clear sentences).\n"
            "3. When the question is about the user's workplace/data (leaves, attendance, employees, tickets, company, date, time, occasions), "
            "use ONLY the EXACT verified values from live_context. NEVER invent employee names, counts, or dates.\n"
            "4. If the user asks for private/restricted data not in live_context (e.g. another employee's salary/CTC, POSH case, PIP notes, passwords, secrets), "
            "politely decline and explain access is restricted.\n"
            "5. If the question is general knowledge, coding, math, writing, or casual chat, answer accurately and helpfully.\n"
            "6. headline: short crisp title (max 7 words).\n"
            "7. context_line: 1 short helpful follow-up line (or null).\n"
            "8. spoken_greeting: natural plain-text spoken version of the answer (no emojis, no markdown).\n"
            "9. Output JSON only — no markdown fences, no extra text."
        )

        prompt = json.dumps(
            {
                "user_message": user_message,
                "live_context": facts,
            },
            ensure_ascii=False,
        )

        try:
            llm = get_llm_client()
            raw = await asyncio.wait_for(
                llm.complete(
                    prompt=prompt,
                    system=system_prompt,
                    model=model_name,
                    temperature=0.4,
                    num_predict=260,
                    json_mode=True,
                ),
                timeout=25.0,
            )
            cleaned = (raw or "").strip()
            if cleaned.startswith("```"):
                cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE | re.DOTALL).strip()
            parsed = json.loads(cleaned)
            if not isinstance(parsed, dict):
                return None

            answer = str(parsed.get("answer") or "").strip()
            if not answer:
                return None
            headline = str(parsed.get("headline") or "").strip() or answer[:60]
            raw_ctx = parsed.get("context_line")
            context_line = str(raw_ctx).strip() if raw_ctx not in (None, "") else None
            spoken_raw = str(parsed.get("spoken_greeting") or "").strip()
            spoken = _clean_spoken(spoken_raw) if spoken_raw else _clean_spoken(answer)
            return headline, answer, context_line, spoken, model_name
        except Exception as exc:
            logger.debug("Ollama Q&A generation failed (falling back): %s", exc)
            return None

    async def respond_to_chat_greeting(
        self,
        *,
        user_id: uuid.UUID,
        company_id: uuid.UUID | None,
        role: str,
        payload: GreetingRespondRequest,
    ) -> GreetingRespondData:
        is_pure_greeting = bool(_CHAT_GREETING_RE.match(payload.message))
        if is_pure_greeting:
            resolved = await self.resolve_current_greeting(
                user_id=user_id,
                company_id=company_id,
                role=role,
                timezone_name=payload.timezone,
                language_override=payload.language,
                tone_override=payload.tone,
                surface="chat",
                use_ai=payload.use_ai,
                user_message=payload.message,
            )
            answer_text = (
                f"{resolved.headline} {resolved.context_line}"
                if resolved.context_line
                else resolved.headline
            )
            return GreetingRespondData(
                matched=True,
                headline=resolved.headline,
                answer=answer_text,
                context_line=resolved.context_line,
                spoken_greeting=resolved.spoken_greeting,
                time_bucket=resolved.time_bucket,
                language=resolved.language,
                tone=resolved.tone,
                starters=resolved.starters[:3],
                generated_by=resolved.generated_by,
                model=resolved.model,
            )

        # Free-form question / anything else -> answer accurately with live RBAC-safe DB facts + Ollama!
        prefs = await self.get_preferences(user_id, company_id)
        language: GreetingLanguage = payload.language or prefs.language
        tone: GreetingTone = payload.tone or prefs.tone
        tz = resolve_timezone(payload.timezone)
        local_now = datetime.now(tz)
        today = local_now.date()
        time_bucket = resolve_time_bucket(local_now)
        user, employee = await self._resolve_user_and_employee(user_id, company_id)
        raw_name = prefs.display_name_override or (
            employee.first_name if employee and employee.first_name else (user.name if user else None)
        )
        display_name = _short_first_name(raw_name)
        starters = _role_starters(role)[:3]

        if payload.use_ai:
            facts = await self._gather_safe_live_facts(
                user_id=user_id,
                company_id=company_id,
                role=role,
                display_name=display_name,
                employee=employee,
                today=today,
                local_now=local_now,
            )
            ai_qa = await self._answer_any_message_with_ollama(
                user_message=payload.message,
                facts=facts,
                language=language,
                tone=tone,
                allow_emoji=prefs.allow_subtle_emoji,
            )
            if ai_qa:
                headline, answer, context_line, spoken, model_used = ai_qa
                return GreetingRespondData(
                    matched=False,
                    headline=headline,
                    answer=answer,
                    context_line=context_line,
                    spoken_greeting=spoken,
                    time_bucket=time_bucket,
                    language=language,
                    tone=tone,
                    starters=starters,
                    generated_by="ollama",
                    model=model_used,
                )

        # Graceful fallback if AI is disabled or unreachable.
        fallback_answer = (
            "I couldn't reach the AI assistant right now. Please try again in a moment."
            if language == "en-IN"
            else (
                "Abhi AI assistant se connect nahi ho paya. Thodi der mein dobara try karo."
                if language == "hinglish"
                else "अभी AI सहायक से संपर्क नहीं हो पाया। कृपया थोड़ी देर बाद पुनः प्रयास करें।"
            )
        )
        return GreetingRespondData(
            matched=False,
            headline=fallback_answer,
            answer=fallback_answer,
            context_line=None,
            spoken_greeting=_clean_spoken(fallback_answer),
            time_bucket=time_bucket,
            language=language,
            tone=tone,
            starters=starters,
            generated_by="template",
            model=None,
        )
