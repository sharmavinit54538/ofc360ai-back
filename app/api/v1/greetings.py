"""Dynamic Greeting & Personal Welcome Engine API routes."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rbac import require_tenant_hr_admin
from app.db.database import get_db_session
from app.middleware.auth import get_current_user_claims
from app.schemas.auth import APIResponse
from app.schemas.greeting import (
    CelebrationsData,
    GreetingCurrentData,
    GreetingLanguage,
    GreetingPreferenceData,
    GreetingPreferenceUpdateRequest,
    GreetingRespondData,
    GreetingRespondRequest,
    GreetingSurface,
    GreetingTone,
    OfficeOccasionCreateRequest,
    OfficeOccasionData,
    OrgGreetingNoteData,
    OrgGreetingNoteUpdateRequest,
)
from app.services.greeting_service import GreetingService

router = APIRouter(prefix="/greetings", tags=["Greetings"])


def _extract_context(claims: dict) -> tuple[uuid.UUID, uuid.UUID | None, str, str | None]:
    sub = claims.get("sub")
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User ID missing from credentials.",
        )
    user_id = uuid.UUID(str(sub))
    raw_cid = claims.get("company_id") or claims.get("tenant_id")
    company_id = uuid.UUID(str(raw_cid)) if raw_cid else None
    role = str(claims.get("role") or "employee")
    email = claims.get("email")
    return user_id, company_id, role, str(email) if email else None


def _require_admin_company(claims: dict) -> tuple[uuid.UUID, uuid.UUID, str | None]:
    user_id, company_id, _, email = _extract_context(claims)
    if not company_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Organization context is required for this action.",
        )
    return user_id, company_id, email


@router.get(
    "/current",
    response_model=APIResponse[GreetingCurrentData],
    summary="Resolve current personalized greeting",
)
async def get_current_greeting(
    claims: Annotated[dict, Depends(get_current_user_claims)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    timezone: str = Query(default="Asia/Kolkata", max_length=64),
    language: GreetingLanguage | None = Query(default=None),
    tone: GreetingTone | None = Query(default=None),
    last_greeting_id: str | None = Query(default=None, max_length=120),
    surface: GreetingSurface = Query(default="home"),
    use_ai: bool = Query(default=True, description="Use local Ollama to phrase the greeting naturally with template fallback"),
) -> APIResponse[GreetingCurrentData]:
    user_id, company_id, role, _ = _extract_context(claims)
    service = GreetingService(session)
    data = await service.resolve_current_greeting(
        user_id=user_id,
        company_id=company_id,
        role=role,
        timezone_name=timezone,
        language_override=language,
        tone_override=tone,
        last_greeting_id=last_greeting_id,
        surface=surface,
        use_ai=use_ai,
    )
    return APIResponse(
        success=True,
        message="Greeting resolved successfully.",
        data=data,
        errors=None,
    )


@router.get(
    "/preferences",
    response_model=APIResponse[GreetingPreferenceData],
    summary="Get authenticated user's greeting preferences",
)
async def get_greeting_preferences(
    claims: Annotated[dict, Depends(get_current_user_claims)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> APIResponse[GreetingPreferenceData]:
    user_id, company_id, _, _ = _extract_context(claims)
    service = GreetingService(session)
    data = await service.get_preferences(user_id, company_id)
    return APIResponse(
        success=True,
        message="Greeting preferences retrieved successfully.",
        data=data,
        errors=None,
    )


@router.put(
    "/preferences",
    response_model=APIResponse[GreetingPreferenceData],
    summary="Update authenticated user's greeting preferences",
)
async def update_greeting_preferences(
    payload: GreetingPreferenceUpdateRequest,
    claims: Annotated[dict, Depends(get_current_user_claims)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> APIResponse[GreetingPreferenceData]:
    user_id, company_id, _, _ = _extract_context(claims)
    service = GreetingService(session)
    data = await service.upsert_preferences(user_id, company_id, payload)
    return APIResponse(
        success=True,
        message="Greeting preferences updated successfully.",
        data=data,
        errors=None,
    )


@router.get(
    "/org-note",
    response_model=APIResponse[OrgGreetingNoteData | None],
    summary="Get active organization greeting banner note",
)
async def get_org_greeting_note(
    claims: Annotated[dict, Depends(get_current_user_claims)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> APIResponse[OrgGreetingNoteData | None]:
    _, company_id, _, _ = _extract_context(claims)
    service = GreetingService(session)
    data = await service.get_org_note(company_id)
    return APIResponse(
        success=True,
        message="Organization greeting note retrieved successfully.",
        data=data,
        errors=None,
    )


@router.put(
    "/org-note",
    response_model=APIResponse[OrgGreetingNoteData],
    summary="Create, update, or clear organization greeting banner note (HR/Super Admin only)",
)
async def update_org_greeting_note(
    payload: OrgGreetingNoteUpdateRequest,
    claims: Annotated[dict, Depends(require_tenant_hr_admin)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> APIResponse[OrgGreetingNoteData]:
    actor_id, company_id, actor_email = _require_admin_company(claims)
    service = GreetingService(session)
    data = await service.upsert_org_note(company_id, actor_id, actor_email, payload)
    return APIResponse(
        success=True,
        message="Organization greeting note updated successfully.",
        data=data,
        errors=None,
    )


@router.get(
    "/occasions",
    response_model=APIResponse[list[OfficeOccasionData]],
    summary="List upcoming tenant and default calendar occasions",
)
async def list_occasions(
    claims: Annotated[dict, Depends(get_current_user_claims)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    upcoming_days: int = Query(default=30, ge=0, le=366),
    timezone: str = Query(default="Asia/Kolkata", max_length=64),
) -> APIResponse[list[OfficeOccasionData]]:
    _, company_id, _, _ = _extract_context(claims)
    service = GreetingService(session)
    data = await service.list_occasions(company_id, upcoming_days=upcoming_days, tz_name=timezone)
    return APIResponse(
        success=True,
        message="Occasions retrieved successfully.",
        data=data,
        errors=None,
    )


@router.post(
    "/occasions",
    status_code=status.HTTP_201_CREATED,
    response_model=APIResponse[OfficeOccasionData],
    summary="Create a company occasion (HR/Super Admin only)",
)
async def create_occasion(
    payload: OfficeOccasionCreateRequest,
    claims: Annotated[dict, Depends(require_tenant_hr_admin)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> APIResponse[OfficeOccasionData]:
    actor_id, company_id, _ = _require_admin_company(claims)
    service = GreetingService(session)
    data = await service.create_occasion(company_id, actor_id, payload)
    return APIResponse(
        success=True,
        message="Occasion created successfully.",
        data=data,
        errors=None,
    )


@router.delete(
    "/occasions/{occasion_id}",
    response_model=APIResponse[dict[str, str]],
    summary="Delete a company occasion (HR/Super Admin only)",
)
async def delete_occasion(
    occasion_id: uuid.UUID,
    claims: Annotated[dict, Depends(require_tenant_hr_admin)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> APIResponse[dict[str, str]]:
    _, company_id, _ = _require_admin_company(claims)
    service = GreetingService(session)
    deleted = await service.delete_occasion(company_id, occasion_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Occasion not found.",
        )
    return APIResponse(
        success=True,
        message="Occasion deleted successfully.",
        data={"id": str(occasion_id)},
        errors=None,
    )


@router.get(
    "/celebrations",
    response_model=APIResponse[CelebrationsData],
    summary="List upcoming privacy-safe birthdays and work anniversaries",
)
async def list_celebrations(
    claims: Annotated[dict, Depends(get_current_user_claims)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    upcoming_days: int = Query(default=30, ge=0, le=366),
    timezone: str = Query(default="Asia/Kolkata", max_length=64),
) -> APIResponse[CelebrationsData]:
    _, company_id, _, _ = _extract_context(claims)
    service = GreetingService(session)
    data = await service.list_celebrations(company_id, upcoming_days=upcoming_days, tz_name=timezone)
    return APIResponse(
        success=True,
        message="Upcoming celebrations retrieved successfully.",
        data=data,
        errors=None,
    )


@router.post(
    "/respond",
    response_model=APIResponse[GreetingRespondData],
    summary="Respond to a chat greeting with an RBAC-safe quick reply",
)
async def respond_to_greeting(
    payload: GreetingRespondRequest,
    claims: Annotated[dict, Depends(get_current_user_claims)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> APIResponse[GreetingRespondData]:
    user_id, company_id, role, _ = _extract_context(claims)
    service = GreetingService(session)
    data = await service.respond_to_chat_greeting(
        user_id=user_id,
        company_id=company_id,
        role=role,
        payload=payload,
    )
    return APIResponse(
        success=True,
        message="Greeting reply generated successfully.",
        data=data,
        errors=None,
    )
