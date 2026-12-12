"""HTTP routes for Diadi talks (facilitated two-person conversations).

Kept apart from app/routes.py so upstream changes to the bot API rarely
conflict with Diadi. Mounted in app/main.py.
"""

import os
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, status

from app.diadi_models import (
    CheckIn,
    CheckInRequest,
    CheckInResponse,
    ConsentRequest,
    ConsentResponse,
    CreateTalkRequest,
    CreateTalkResponse,
    EndTalkResponse,
    HealthReasonModel,
    PartnerDetail,
    PartnerListResponse,
    PartnerSummary,
    PartnerTalk,
    RelationshipHealth,
    PauseResumeResponse,
    StartTalkRequest,
    StartTalkResponse,
    Talk,
    TalkListResponse,
    TalkStatus,
    TalkSummary,
)
from app.services.talk_service import talk_service
from meetingbaas_pipecat.utils.logger import logger

# Diadi product API for its own frontend; kept out of the public bot API schema.
router = APIRouter(include_in_schema=False)


def _meetingbaas_api_key(client_request: Request) -> str:
    """MeetingBaas key for a talk: this server's own, else the caller's header.

    Talk routes are authenticated by the anonymous session cookie, so the
    browser does not need to hold a MeetingBaas key. The server's key wins so
    a talk's bot is always created and removed with the same key, whatever a
    frontend happens to send (an old build sends a placeholder).
    """
    api_key = os.getenv("MEETING_BAAS_API_KEY", "") or getattr(
        client_request.state, "api_key", None
    )
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No MeetingBaas API key: set MEETING_BAAS_API_KEY on the server",
        )
    return api_key

@router.post(
    "/talks",
    tags=["talks"],
    response_model=CreateTalkResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        201: {"description": "Talk successfully created"},
        400: {"description": "Bad request - Missing required fields or invalid data"},
    },
)
async def create_talk(
    request: CreateTalkRequest,
    client_request: Request,
):
    """
    Create a new Diadi facilitation talk.

    Creates a talk in pending_consent status and generates an invite token
    for the partner. The creator is implicitly consented.
    """
    try:
        # Get creator name from the first participant (creator)
        # For now, we use a placeholder - in production, this would come from auth
        creator_name = "Talk Creator"

        # Link talk to anonymous user session
        owner_session_id = getattr(client_request.state, "user_session_id", None)

        talk = await talk_service.create_talk(
            creator_name=creator_name,
            partner_name=request.partner_name,
            goal=request.goal,
            relationship_context=request.relationship_context,
            facilitator_config=request.facilitator,
            duration_minutes=request.duration_minutes,
            platform=request.platform,
            scheduled_at=request.scheduled_at,
            meeting_url=request.meeting_url,
            skip_consent=request.skip_consent,
            owner_session_id=owner_session_id,
        )

        # Build the invite link
        # In production, this would use BASE_URL or request headers
        base_url = (
            client_request.headers.get("x-forwarded-proto", "http")
            + "://"
            + client_request.headers.get("host", "localhost:7014")
        )
        invite_link = f"{base_url}/invite/{talk.invite_token}"

        return CreateTalkResponse(
            id=talk.id,
            status=talk.status,
            invite_link=invite_link,
            invite_token=talk.invite_token,
        )

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Error creating talk: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create talk",
        )


@router.get(
    "/talks",
    tags=["talks"],
    response_model=TalkListResponse,
    responses={
        200: {"description": "List of talks returned"},
    },
)
async def list_talks(
    client_request: Request,
    status_filter: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
):
    """
    List talks for the current user, optionally filtered by status.

    Args:
        status_filter: Optional status to filter by (e.g., "draft", "in_progress").
        limit: Maximum number of talks to return (default 50).
        offset: Number of talks to skip for pagination (default 0).

    Returns:
        Object with talks array, total count, and hasMore flag.
    """
    from core.talk_store import list_talks_async

    owner_session_id = getattr(client_request.state, "user_session_id", None)
    talks = await list_talks_async(
        owner_session_id=owner_session_id, status=status_filter
    )

    # Apply pagination
    total = len(talks)
    paginated_talks = talks[offset : offset + limit]
    has_more = (offset + limit) < total

    return TalkListResponse(
        talks=paginated_talks,
        total=total,
        hasMore=has_more,
    )


@router.get(
    "/talks/invite/{invite_token}",
    tags=["talks"],
    response_model=Talk,
    responses={
        200: {"description": "Talk details returned"},
        404: {"description": "Talk not found for invite token"},
    },
)
async def get_talk_by_invite_token(invite_token: str):
    """
    Get a talk by its invite token.

    This endpoint is used by partners to view talk details before consenting.
    The invite token is included in the invite link shared by the talk creator.

    Args:
        invite_token: The unique invite token from the invite link.

    Returns:
        The Talk object (with limited fields for privacy).

    Raises:
        HTTPException: 404 if no talk found for the invite token.
    """
    talk = talk_service.get_talk_by_invite_token(invite_token)

    if not talk:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Talk not found for invite token",
        )

    return talk


@router.get(
    "/talks/{talk_id}",
    tags=["talks"],
    response_model=Talk,
    responses={
        200: {"description": "Talk details returned"},
        404: {"description": "Talk not found"},
    },
)
async def get_talk(talk_id: str):
    """
    Get a single talk by ID.

    Args:
        talk_id: The unique talk identifier.

    Returns:
        The Talk object.

    Raises:
        HTTPException: 404 if talk not found.
    """
    talk = talk_service.get_talk(talk_id)

    if not talk:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Talk not found",
        )

    return talk


@router.post(
    "/talks/{talk_id}/consent",
    tags=["talks"],
    response_model=ConsentResponse,
    responses={
        200: {"description": "Consent recorded successfully"},
        400: {"description": "Invalid invite token or consent already recorded"},
        404: {"description": "Talk not found"},
    },
)
async def record_consent(talk_id: str, request: ConsentRequest):
    """
    Record partner consent for a talk.

    When a partner receives an invite link, they view the talk details and
    can choose to consent or decline. This endpoint records their decision.

    - If consented: Partner is added to participants, and if both parties have
      consented, the talk status transitions to "ready".
    - If declined: The talk is archived privately (creator is not notified
      of the specific reason).

    Args:
        talk_id: The talk identifier.
        request: ConsentRequest with invite_token, invitee_name, and consented flag.

    Returns:
        ConsentResponse with updated status and participants list.

    Raises:
        HTTPException: 404 if talk not found, 400 if invalid token.
    """
    try:
        talk = await talk_service.record_consent(
            talk_id=talk_id,
            invite_token=request.invite_token,
            invitee_name=request.invitee_name,
            consented=request.consented,
        )

        return ConsentResponse(
            status=talk.status,
            participants=talk.participants,
        )

    except ValueError as e:
        error_message = str(e)
        if "not found" in error_message.lower():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=error_message,
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=error_message,
            )
    except Exception as e:
        logger.error(f"Error recording consent: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to record consent",
        )


@router.post(
    "/talks/{talk_id}/start",
    tags=["talks"],
    response_model=StartTalkResponse,
    responses={
        200: {"description": "Talk started successfully"},
        400: {"description": "Talk not ready to start or invalid request"},
        404: {"description": "Talk not found"},
        500: {"description": "Failed to start talk (MeetingBaas or Pipecat error)"},
    },
)
async def start_talk(
    talk_id: str,
    request: StartTalkRequest,
    client_request: Request,
):
    """
    Start a Diadi facilitation talk.

    This endpoint initiates the live talk by:
    1. Loading the configured facilitator persona
    2. Creating a MeetingBaas bot to join the meeting
    3. Starting a Pipecat process for AI audio pipeline
    4. Transitioning the talk status to "in_progress"

    Prerequisites:
    - Talk must exist and be in "ready" status (both participants consented)
    - A valid meeting URL must be provided

    Args:
        talk_id: The talk identifier.
        request: StartTalkRequest with meeting_url.

    Returns:
        StartTalkResponse with status, bot_id, client_id, and event_url.

    Raises:
        HTTPException: 404 if talk not found, 400 if not ready, 500 if start fails.
    """
    api_key = _meetingbaas_api_key(client_request)

    try:
        result = await talk_service.start_talk(
            talk_id=talk_id,
            meeting_url=request.meeting_url,
            api_key=api_key,
            client_request=client_request,
        )

        return StartTalkResponse(
            status=result["status"],
            bot_id=result["bot_id"],
            client_id=result["client_id"],
            event_url=result["event_url"],
        )

    except ValueError as e:
        error_message = str(e)
        if "not found" in error_message.lower():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=error_message,
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=error_message,
            )
    except RuntimeError as e:
        logger.error(f"Failed to start talk {talk_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Unexpected error starting talk {talk_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to start talk",
        )


@router.post(
    "/talks/{talk_id}/pause",
    tags=["talks"],
    response_model=PauseResumeResponse,
    responses={
        200: {"description": "Facilitation paused successfully"},
        400: {"description": "Talk not in progress"},
        404: {"description": "Talk not found"},
    },
)
async def pause_talk(talk_id: str):
    """
    Pause AI facilitation for a talk (kill switch).

    This immediately pauses AI interventions while keeping the talk active.
    The talk status transitions from "in_progress" to "paused".
    Participants can still continue their conversation without AI assistance.

    Args:
        talk_id: The talk identifier.

    Returns:
        PauseResumeResponse with status "paused".

    Raises:
        HTTPException: 404 if talk not found, 400 if not in progress.
    """
    try:
        talk = await talk_service.pause_facilitation(talk_id)
        return PauseResumeResponse(status=talk.status)

    except ValueError as e:
        error_message = str(e)
        if "not found" in error_message.lower():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=error_message,
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=error_message,
            )
    except Exception as e:
        logger.error(f"Error pausing talk {talk_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to pause talk",
        )


@router.post(
    "/talks/{talk_id}/resume",
    tags=["talks"],
    response_model=PauseResumeResponse,
    responses={
        200: {"description": "Facilitation resumed successfully"},
        400: {"description": "Talk not paused"},
        404: {"description": "Talk not found"},
    },
)
async def resume_talk(talk_id: str):
    """
    Resume AI facilitation for a paused talk.

    This re-enables AI interventions for a previously paused talk.
    The talk status transitions from "paused" back to "in_progress".

    Args:
        talk_id: The talk identifier.

    Returns:
        PauseResumeResponse with status "in_progress".

    Raises:
        HTTPException: 404 if talk not found, 400 if not paused.
    """
    try:
        talk = await talk_service.resume_facilitation(talk_id)
        return PauseResumeResponse(status=talk.status)

    except ValueError as e:
        error_message = str(e)
        if "not found" in error_message.lower():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=error_message,
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=error_message,
            )
    except Exception as e:
        logger.error(f"Error resuming talk {talk_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to resume talk",
        )


@router.post(
    "/talks/{talk_id}/end",
    tags=["talks"],
    response_model=EndTalkResponse,
    responses={
        200: {"description": "Talk ended successfully"},
        400: {"description": "Talk cannot be ended (not in progress or paused)"},
        404: {"description": "Talk not found"},
    },
)
async def end_talk(talk_id: str, client_request: Request):
    """
    End a Diadi facilitation talk.

    This endpoint ends the talk by:
    1. Terminating the Pipecat AI process
    2. Making the MeetingBaas bot leave the meeting
    3. Closing all WebSocket connections
    4. Cleaning up in-memory state
    5. Broadcasting talk end event to connected clients
    6. Triggering async summary generation

    The talk must be in "in_progress" or "paused" status to be ended.

    Args:
        talk_id: The talk identifier.

    Returns:
        EndTalkResponse with status "ended" and summaryAvailable flag.

    Raises:
        HTTPException: 404 if talk not found, 400 if talk cannot be ended.
    """
    api_key = _meetingbaas_api_key(client_request)

    try:
        result = await talk_service.end_talk(
            talk_id=talk_id,
            api_key=api_key,
        )

        return EndTalkResponse(
            status=result["status"],
            summary_available=result["summary_available"],
        )

    except ValueError as e:
        error_message = str(e)
        if "not found" in error_message.lower():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=error_message,
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=error_message,
            )
    except Exception as e:
        logger.error(f"Error ending talk {talk_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to end talk",
        )


@router.get(
    "/talks/{talk_id}/summary",
    tags=["talks"],
    response_model=TalkSummary,
    responses={
        200: {"description": "Talk summary returned"},
        404: {"description": "Talk not found or summary not available"},
    },
)
async def get_talk_summary(talk_id: str, client_request: Request):
    """
    Get the summary for a completed talk.

    Returns the AI-generated summary including:
    - Consensus summary of the conversation
    - Key agreements reached
    - Action items identified
    - Talk balance metrics
    - Intervention count

    The summary is generated asynchronously when a talk ends.
    It may take a few seconds to become available after talk end.

    Args:
        talk_id: The talk identifier.

    Returns:
        TalkSummary object with conversation insights.

    Raises:
        HTTPException: 404 if talk not found or summary not yet available.
    """
    # Import here to avoid circular dependency
    from core.talk_store import get_talk_async, get_summary_async

    # First check if the talk exists
    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Talk not found",
        )

    # Get the summary (checks in-memory first, falls back to SQLite)
    summary = await get_summary_async(talk_id)
    if not summary:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Summary not available",
        )

    return summary



# =============================================================================
# Post-talk check-ins and relationship health
# =============================================================================


@router.post(
    "/talks/{talk_id}/check-in",
    tags=["talks"],
    response_model=CheckInResponse,
    responses={
        403: {"description": "Not the talk's creator or invited partner"},
        404: {"description": "Talk not found"},
        409: {"description": "Talk has not ended"},
    },
)
async def record_check_in(talk_id: str, body: CheckInRequest, client_request: Request):
    """Record one person's check-in after a talk (how heard, understood and
    moved forward they felt). The partner proves who they are with their invite
    token; the creator with their session. Checking in again replaces the
    earlier answers."""
    from datetime import datetime

    from core.talk_store import get_talk_async, update_talk

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Talk not found")
    if talk.status != TalkStatus.ENDED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Check-ins open once the talk has ended",
        )

    session_id = getattr(client_request.state, "user_session_id", None)
    if body.invite_token:
        if body.invite_token != talk.invite_token:
            raise HTTPException(status_code=403, detail="Invalid invite token")
        role = "invitee"
    elif session_id and session_id == talk.owner_session_id:
        role = "creator"
    else:
        raise HTTPException(status_code=403, detail="Not part of this talk")

    check_in = CheckIn(
        role=role,
        felt_heard=body.felt_heard,
        understood=body.understood,
        progress=body.progress,
        created_at=datetime.utcnow().isoformat(),
    )
    talk.check_ins = [c for c in talk.check_ins if c.role != role] + [check_in]
    update_talk(talk.id, talk)
    return CheckInResponse(
        talk_id=talk.id, role=role, check_ins_recorded=len(talk.check_ins)
    )


async def _partner_groups(owner_session_id: Optional[str]):
    """The owner's talks grouped by partner, oldest talk first in each group."""
    from core.relationship_health import partner_key
    from core.talk_store import list_talks_async

    from core.talk_store import TALK_STORE

    if not owner_session_id:
        return {}
    # Saving to the database runs in the background, so the in-memory copy of a
    # talk is the newest one (for example a check-in made a moment ago).
    by_id = {t.id: t for t in await list_talks_async(owner_session_id=owner_session_id)}
    by_id.update(TALK_STORE)
    talks = [t for t in by_id.values() if t.owner_session_id == owner_session_id]
    groups = {}
    for talk in sorted(talks, key=lambda t: t.created_at):
        groups.setdefault(partner_key(talk.partner_name), []).append(talk)
    return groups


async def _talk_record(talk):
    from core.relationship_health import CheckInScores, TalkRecord
    from core.talk_store import get_summary_async

    summary = await get_summary_async(talk.id)
    return TalkRecord(
        talk_id=talk.id,
        created_at=talk.created_at,
        check_ins=[
            CheckInScores(c.role, c.felt_heard, c.understood, c.progress)
            for c in talk.check_ins
        ],
        balance_status=talk.balance_status
        or (summary.balance.status if summary else None),
        escalations=talk.intervention_counts.get("escalation", 0),
        # A stand-in summary (AI unavailable) says nothing about agreements.
        agreements=len(summary.key_agreements)
        if summary and not summary.fallback
        else None,
    )


def _health_model(result) -> RelationshipHealth:
    return RelationshipHealth(
        status=result.status.value,
        label=result.label,
        trend=result.trend.value,
        reasons=[
            HealthReasonModel(signal=r.signal, tone=r.tone, message=r.message)
            for r in result.reasons
        ],
        talks_considered=result.talks_considered,
        signals=result.signals,
    )


async def _partner(partner_id: str, talks, with_talks: bool):
    from core.relationship_health import assess

    records = {t.id: await _talk_record(t) for t in talks}
    ended = [records[t.id] for t in talks if t.status == TalkStatus.ENDED]
    latest = talks[-1]
    fields = dict(
        id=partner_id,
        name=latest.partner_name,
        relationship_context=latest.relationship_context,
        talk_count=len(talks),
        last_talk_at=latest.created_at,
        health=_health_model(assess(ended)),
    )
    if not with_talks:
        return PartnerSummary(**fields)
    return PartnerDetail(
        **fields,
        talks=[
            PartnerTalk(
                id=t.id,
                title=t.title,
                goal=t.goal,
                status=t.status,
                created_at=t.created_at,
                check_ins_recorded=len(t.check_ins),
                balance_status=records[t.id].balance_status,
                escalations=records[t.id].escalations,
                agreements=records[t.id].agreements,
            )
            for t in reversed(talks)
        ],
    )


@router.get(
    "/talks/invite/{invite_token}/health",
    tags=["partners"],
    response_model=RelationshipHealth,
    responses={404: {"description": "Talk not found for invite token"}},
)
async def get_health_by_invite_token(invite_token: str):
    """The same health status the creator sees, for the invited partner.

    Diadi promises symmetric visibility: neither person gets a private read
    on the relationship. The partner has no account, so their invite link is
    how they see it."""
    from core.relationship_health import partner_key

    talk = talk_service.get_talk_by_invite_token(invite_token)
    if not talk:
        raise HTTPException(status_code=404, detail="Talk not found for invite token")
    groups = await _partner_groups(talk.owner_session_id)
    talks = groups.get(partner_key(talk.partner_name), [talk])
    partner = await _partner(partner_key(talk.partner_name), talks, with_talks=False)
    return partner.health


@router.get("/partners", tags=["partners"], response_model=PartnerListResponse)
async def list_partners(client_request: Request):
    """Everyone you've had a talk with, each with the pair's health status."""
    owner_session_id = getattr(client_request.state, "user_session_id", None)
    groups = await _partner_groups(owner_session_id)
    partners = [
        await _partner(pid, talks, with_talks=False) for pid, talks in groups.items()
    ]
    partners.sort(key=lambda p: p.last_talk_at or "", reverse=True)
    return PartnerListResponse(partners=partners)


@router.get(
    "/partners/{partner_id}",
    tags=["partners"],
    response_model=PartnerDetail,
    responses={404: {"description": "No talks with this partner"}},
)
async def get_partner(partner_id: str, client_request: Request):
    """One partner: the pair's health status, why, and your talks together."""
    owner_session_id = getattr(client_request.state, "user_session_id", None)
    groups = await _partner_groups(owner_session_id)
    talks = groups.get(partner_id)
    if not talks:
        raise HTTPException(status_code=404, detail="Partner not found")
    return await _partner(partner_id, talks, with_talks=True)
