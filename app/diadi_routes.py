"""HTTP routes for Diadi talks (facilitated two-person conversations).

Kept apart from app/routes.py so upstream changes to the bot API rarely
conflict with Diadi. Mounted in app/main.py.
"""

import hmac
import os
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.diadi_models import (
    CheckIn,
    ClaimRequest,
    ClaimResponse,
    CheckInRequest,
    CheckInResponse,
    ConsentRequest,
    ConsentResponse,
    CreateTalkRequest,
    CreateTalkResponse,
    EndTalkResponse,
    FollowUp,
    FollowUpListResponse,
    FollowUpMessage,
    FollowUpPostRequest,
    HealthReasonModel,
    NotifyRequest,
    NotifyResponse,
    PartnerCreateRequest,
    PartnerPhotoUpload,
    PartnerDetail,
    PartnerListResponse,
    PartnerRememberResponse,
    PartnerSummary,
    PartnerTalk,
    RelationshipHealth,
    RememberRequest,
    RememberResponse,
    PauseResumeResponse,
    StartTalkRequest,
    StartTalkResponse,
    Talk,
    TalkListResponse,
    TalkRequest,
    TalkRequestAnswer,
    TalkRequestCreate,
    TalkRequestListResponse,
    TalkStatus,
    TalkAccessRequest,
    TalkSummary,
)
from app.services.talk_service import talk_service
from core.diadi_env import app_url, client_ip, is_development
from core.rate_limit import enforce
from meetingbaas_pipecat.utils.logger import logger

# Diadi product API for its own frontend; kept out of the public bot API schema.
router = APIRouter(include_in_schema=False)

BOTH_ROLES = {"creator", "invitee"}


def _public_talk(talk: Talk) -> Talk:
    """A talk as the API shows it to either person.

    The owner's session id is the creator's session cookie, so it must never
    leave the server (anyone holding it could act as the creator). Check-in
    answers stay private to each person, as the check-in screen promises."""
    from core.talk_store import TALK_PAUSED_BY, TALK_RESUME_ASKS

    paused = talk.status == TalkStatus.PAUSED
    return talk.model_copy(
        update={
            "paused_by": TALK_PAUSED_BY.get(talk.id) if paused else None,
            "resume_requested_by": (
                sorted(TALK_RESUME_ASKS.get(talk.id, set())) if paused else []
            ),
            "owner_session_id": None,
            "owner_account_id": None,
            "invitee_account_id": None,
            "check_ins": [],
            "notify_emails": {},
            "notified_at": {},
            # The bot's ids let whoever holds them join its audio socket.
            "bot_id": None,
            "client_id": None,
        }
    )


def _unread_for(talk: Talk, role: str) -> int:
    """Notes the other person added after this person last read the follow-ups."""
    seen = talk.follow_ups_seen.get(role, "")
    return sum(
        1
        for item in talk.follow_ups
        for message in item.messages
        if message.role != role and message.created_at > seen
    )


def _me(client_request: Request):
    """This browser's session and, once signed in, its account."""
    return (
        getattr(client_request.state, "user_session_id", None),
        getattr(client_request.state, "account_id", None),
    )


def _role_of(talk: Talk, session_id: Optional[str], account_id: Optional[str]):
    """'creator', 'invitee' or None for a person known by session and account.

    The creator is the browser that made the talk or, once they sign in, their
    account on any device. The partner is known here only by an account they
    signed in to keep the talk; without one, their invite link is their way in."""
    if session_id and session_id == talk.owner_session_id:
        return "creator"
    if account_id and account_id == talk.owner_account_id:
        return "creator"
    if account_id and account_id == talk.invitee_account_id:
        return "invitee"
    return None


def _role_for(talk: Talk, invite_token: Optional[str], client_request: Request) -> str:
    """'invitee' if the invite token matches; otherwise the caller's role by
    session or account; otherwise 403."""
    if invite_token:
        if not talk.invite_token or not hmac.compare_digest(
            invite_token.encode(), talk.invite_token.encode()
        ):
            raise HTTPException(status_code=403, detail="Invalid invite token")
        return "invitee"
    role = _role_of(talk, *_me(client_request))
    if role:
        return role
    raise HTTPException(status_code=403, detail="Not part of this talk")


async def _role_in_talk(
    talk_id: str, client_request: Request, invite_token: Optional[str] = None
) -> Optional[str]:
    """The caller's role ('creator' or 'invitee'), 403 if not part of the
    talk, or None for a talk with no owner to check (internal or very old)."""
    from core.talk_store import get_talk_async

    talk = await get_talk_async(talk_id)
    if talk is None or talk.owner_session_id is None:
        return None
    return _role_for(talk, invite_token, client_request)


async def _require_part_of_talk(
    talk_id: str, client_request: Request, invite_token: Optional[str] = None
) -> None:
    """403 unless the caller is the talk's creator (by session) or, where an
    invite token is accepted, its partner. A missing talk is left to the route
    to report. Talks made without a session (internal or very old ones) have
    no owner to check."""
    from core.talk_store import get_talk_async

    talk = await get_talk_async(talk_id)
    if talk is None or talk.owner_session_id is None:
        return
    _role_for(talk, invite_token, client_request)


def _is_remembered(talk: Talk) -> bool:
    return BOTH_ROLES.issubset(talk.remembered_by)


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

def _limit(client_request: Request, bucket: str, per_hour: int, message: str) -> None:
    """Per browser, and per address (three times as much, for shared networks)."""
    session_id, _account_id = _me(client_request)
    enforce(
        bucket,
        [
            ("session", session_id),
            ("ip", client_ip(client_request.headers, client_request.client)),
        ],
        default_per_hour=per_hour,
        message=message,
    )


def _check_capacity() -> None:
    """Cap the bots running at once (DIADI_MAX_ACTIVE_TALKS), so a burst of
    talks can't run up the meeting, voice and AI bills without limit."""
    from core.talk_store import TALK_STORE

    try:
        cap = int(os.getenv("DIADI_MAX_ACTIVE_TALKS", "10"))
    except ValueError:
        cap = 10
    if cap <= 0:
        return
    running = sum(
        1
        for talk in TALK_STORE.values()
        if talk.status in (TalkStatus.IN_PROGRESS, TalkStatus.PAUSED)
    )
    if running >= cap:
        logger.warning(f"[DIADI] At capacity: {running} talks running (cap {cap})")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Diadi is very busy right now. Try starting your talk again in a few minutes.",
            headers={"Retry-After": "120"},
        )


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
    if request.skip_consent and not is_development():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your partner has to accept the invite before the talk can start",
        )
    _limit(client_request, "create_talk", 20, "You've made a lot of talks in the last hour. Try again later.")
    # Before anything is saved: without a web address there's no invite link.
    link_base = _app_url(client_request).rstrip("/")
    try:
        # The partner sees this name on their invite.
        creator_name = (request.creator_name or "").strip() or "Your partner"

        # Link talk to anonymous user session, and the account if signed in
        owner_session_id, account_id = _me(client_request)
        parent, asked = await _accepted_request(request, owner_session_id, account_id)
        if parent and not request.partner_id:
            # The next talk is with the same person as the one it was asked from.
            request.partner_id = _partner_id_of(parent)
        partner_id = await _choose_partner_id(request, owner_session_id, account_id)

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
        from core.talk_store import update_talk

        talk.partner_id = partner_id
        talk.owner_account_id = account_id
        update_talk(talk.id, talk)
        await _carry_over_creator_memory(talk)
        if parent and asked:
            from datetime import datetime

            asked.status = "scheduled"
            asked.next_talk_id = talk.id
            asked.updated_at = datetime.utcnow().isoformat()
            update_talk(parent.id, parent)

        invite_link = f"{link_base}/invite/{talk.invite_token}"

        return CreateTalkResponse(
            id=talk.id,
            status=talk.status,
            invite_link=invite_link,
            invite_token=talk.invite_token,
        )

    except HTTPException:
        raise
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
    from core.talk_store import talks_for_person

    session_id, account_id = _me(client_request)
    # The talks you started and, with an account, the ones you were invited to
    # and kept. viewer_role says which, so the app opens each the right way.
    talks = [
        t
        for t in await talks_for_person(session_id, account_id)
        if _role_of(t, session_id, account_id)
        and (not status_filter or t.status.value == status_filter)
    ]
    talks.reverse()

    # Apply pagination
    total = len(talks)
    paginated_talks = talks[offset : offset + limit]
    has_more = (offset + limit) < total

    return TalkListResponse(
        talks=[
            _public_talk(t).model_copy(
                update={"viewer_role": _role_of(t, session_id, account_id)}
            )
            for t in paginated_talks
        ],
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
    from core.talk_store import get_talk_by_invite_token_async

    talk = await get_talk_by_invite_token_async(invite_token)

    if not talk:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Talk not found for invite token",
        )

    return _public_talk(talk)


@router.get(
    "/talks/{talk_id}",
    tags=["talks"],
    response_model=Talk,
    responses={
        200: {"description": "Talk details returned"},
        404: {"description": "Talk not found"},
    },
)
async def get_talk(talk_id: str, client_request: Request):
    """
    Get a single talk by ID.

    Args:
        talk_id: The unique talk identifier.

    Returns:
        The Talk object.

    Raises:
        HTTPException: 404 if talk not found.
    """
    await _require_part_of_talk(talk_id, client_request)
    # After a restart only the database has it.
    from core.talk_store import get_talk_async

    talk = await get_talk_async(talk_id)

    if not talk:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Talk not found",
        )

    return _public_talk(talk)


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
async def record_consent(
    talk_id: str, request: ConsentRequest, client_request: Request
):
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
        # A signed-in partner keeps the talk on their account from the start.
        _session_id, account_id = _me(client_request)
        if request.consented and account_id:
            try:
                await _claim(talk, account_id)
            except HTTPException:
                pass  # their own talk, or kept by another account: consent stands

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
    await _require_part_of_talk(talk_id, client_request)
    api_key = _meetingbaas_api_key(client_request)
    # Each start sends a paid bot into a meeting.
    _limit(client_request, "start_talk", 6, "You've started a lot of talks in the last hour. Try again later.")
    _check_capacity()

    try:
        result = await talk_service.start_talk(
            talk_id=talk_id,
            meeting_url=request.meeting_url,
            api_key=api_key,
            client_request=client_request,
        )

        return StartTalkResponse(
            status=result["status"],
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
async def pause_talk(
    talk_id: str, client_request: Request, invite_token: Optional[str] = None
):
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
    # Either person can stop the facilitator: the partner with their invite link.
    role = await _role_in_talk(talk_id, client_request, invite_token)
    try:
        talk = await talk_service.pause_facilitation(talk_id, role=role)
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
async def resume_talk(
    talk_id: str, client_request: Request, invite_token: Optional[str] = None
):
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
    # The facilitator comes back only when both people have asked.
    role = await _role_in_talk(talk_id, client_request, invite_token)
    try:
        talk = await talk_service.resume_facilitation(talk_id, role=role)
        from core.talk_store import TALK_RESUME_ASKS

        return PauseResumeResponse(
            status=talk.status,
            resume_requested_by=sorted(TALK_RESUME_ASKS.get(talk_id, set())),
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
async def end_talk(
    talk_id: str, client_request: Request, invite_token: Optional[str] = None
):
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
    await _require_part_of_talk(talk_id, client_request, invite_token)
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
async def get_talk_summary(
    talk_id: str, client_request: Request, invite_token: Optional[str] = None
):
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
    await _require_part_of_talk(talk_id, client_request, invite_token)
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


@router.get(
    "/talks/{talk_id}/check-in",
    tags=["talks"],
    response_model=CheckInResponse,
    responses={
        403: {"description": "Not the talk's creator or invited partner"},
        404: {"description": "Talk not found"},
    },
)
async def get_check_in(
    talk_id: str, client_request: Request, invite_token: Optional[str] = None
):
    """Whether you have checked in on a talk, and how many of the two people
    have. It never shows anyone's answers."""
    from core.talk_store import get_talk_async

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Talk not found")
    role = _role_for(talk, invite_token, client_request)
    return CheckInResponse(
        talk_id=talk.id,
        role=role,
        check_ins_recorded=len(talk.check_ins),
        checked_in=any(c.role == role for c in talk.check_ins),
    )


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

    role = _role_for(talk, body.invite_token, client_request)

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


def _partner_id_of(talk) -> str:
    """Which of the creator's partners a talk is with. Talks made before
    partner ids existed fall back to the typed name."""
    from core.relationship_health import partner_key

    return talk.partner_id or partner_key(talk.partner_name)


def _creator_name(talk: Talk) -> str:
    creator = next((p for p in talk.participants if p.role == "creator"), None)
    return creator.name if creator else "Your partner"


def _other_name(talk: Talk, role: str) -> str:
    """The other person's name, as this person knows them."""
    return talk.partner_name if role == "creator" else _creator_name(talk)


def _inviter_id(first_talk: Talk) -> str:
    """The partner id, from the invited person's side, for whoever invited
    them: taken from the first talk they were invited to, so it stays the same
    when the inviter later signs in or uses another device."""
    import hashlib

    seed = first_talk.owner_session_id or first_talk.id
    return "i_" + hashlib.sha256(seed.encode()).hexdigest()[:16]


async def _choose_partner_id(
    request, owner_session_id: Optional[str], account_id: Optional[str] = None
) -> str:
    """The partner a new talk is with: the one the creator picked, a new one,
    or (when they did neither) the partner they last used that name for."""
    import uuid

    from core.relationship_health import partner_key

    people = await _people(owner_session_id, account_id)
    stored = await _stored(owner_session_id, account_id)
    if request.partner_id:
        if request.partner_id not in people and request.partner_id not in stored:
            raise HTTPException(status_code=404, detail="Partner not found")
        return request.partner_id
    if not request.new_partner:
        key = partner_key(request.partner_name)
        for pid, (talks, roles) in reversed(list(people.items())):
            name = stored[pid]["name"] if pid in stored else None
            if partner_key(name or _other_name(talks[-1], roles[talks[-1].id])) == key:
                return pid
        for pid, row in reversed(list(stored.items())):
            if partner_key(row["name"]) == key:
                return pid
    return "p_" + uuid.uuid4().hex[:16]


async def _stored(session_id: Optional[str], account_id: Optional[str]) -> dict:
    """Partners this person added themselves: id -> row."""
    from core.database import partners_for

    return {row["id"]: row for row in await partners_for(session_id, account_id)}


async def _partner_groups(
    owner_session_id: Optional[str], account_id: Optional[str] = None
):
    """The talks this person started, grouped by partner, oldest first."""
    from core.talk_store import talks_for_person

    if not owner_session_id and not account_id:
        return {}
    groups = {}
    for talk in await talks_for_person(owner_session_id, account_id):
        if _role_of(talk, owner_session_id, account_id) == "creator":
            groups.setdefault(_partner_id_of(talk), []).append(talk)
    return groups


async def _people(session_id: Optional[str], account_id: Optional[str]):
    """Everyone this person has talked with: partner id -> (talks oldest first,
    their role in each talk). Talks they were invited to (kept on their
    account) join the talks they started with the same person."""
    from core.talk_store import talks_for_person

    if not session_id and not account_id:
        return {}
    started, invited = {}, {}
    roles = {}
    for talk in await talks_for_person(session_id, account_id):
        role = _role_of(talk, session_id, account_id)
        roles[talk.id] = role
        if role == "creator":
            started.setdefault(_partner_id_of(talk), []).append(talk)
        elif role == "invitee":
            who = talk.owner_account_id or talk.owner_session_id or talk.id
            invited.setdefault(who, []).append(talk)
    # The same person can be on both sides: they invited me, and I invited
    # them (to their account). Put those talks together.
    for talks in invited.values():
        inviter = _inviter_id(talks[0])
        owner_account = talks[-1].owner_account_id
        home = inviter if inviter in started else None
        if home is None and owner_account:
            home = next(
                (
                    pid
                    for pid, mine in started.items()
                    if any(t.invitee_account_id == owner_account for t in mine)
                ),
                None,
            )
        started.setdefault(home or inviter, []).extend(talks)
    return {
        pid: (sorted(talks, key=lambda t: t.created_at), roles)
        for pid, talks in started.items()
    }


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


def _open_path(talk: Talk, role: str) -> str:
    if role == "invitee":
        return f"/invite/{talk.invite_token}"
    return f"/talks/{talk.id}"


async def _partner(partner_id: str, talks, with_talks: bool, roles=None):
    from core.relationship_health import assess, not_remembered

    roles = roles or {}

    def role(t):
        return roles.get(t.id, "creator")

    records = {t.id: await _talk_record(t) for t in talks}
    # Only talks both people agreed Diadi may link count towards the pair's
    # health: cross-session memory is opt-in for both (PRD section 2).
    remembered = [
        records[t.id]
        for t in talks
        if t.status == TalkStatus.ENDED and _is_remembered(t)
    ]
    latest = talks[-1]
    # The relationship context is the creator's own framing, so only talks you
    # started supply it.
    started = [t for t in talks if role(t) == "creator"]
    fields = dict(
        id=partner_id,
        name=_other_name(latest, role(latest)),
        relationship_context=started[-1].relationship_context if started else "",
        talk_count=len(talks),
        last_talk_at=latest.created_at,
        health=_health_model(assess(remembered) if remembered else not_remembered()),
        you_remember=role(latest) in latest.remembered_by,
        remembered_talks=len(remembered),
        unread_follow_ups=sum(_unread_for(t, role(t)) for t in talks),
        role=role(latest),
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
                remembered=_is_remembered(t),
                open_follow_ups=sum(
                    1 for f in t.follow_ups if f.status != "done" and f.kind != "whatsapp"
                ),
                unread_follow_ups=_unread_for(t, role(t)),
                role=role(t),
                open_path=_open_path(t, role(t)),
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
    from core.relationship_health import not_remembered
    from core.talk_store import get_talk_by_invite_token_async

    talk = await get_talk_by_invite_token_async(invite_token)
    if not talk:
        raise HTTPException(status_code=404, detail="Talk not found for invite token")
    if not _is_remembered(talk):
        # The partner sees the pair's history only through a talk both of
        # them agreed Diadi may remember.
        return _health_model(not_remembered())
    groups = await _partner_groups(talk.owner_session_id, talk.owner_account_id)
    talks = groups.get(_partner_id_of(talk), [talk])
    partner = await _partner(_partner_id_of(talk), talks, with_talks=False)
    return partner.health


def _with_row(partner, row: Optional[dict]):
    """What you told Diadi about someone wins over what a talk said."""
    if not row:
        return partner
    return partner.model_copy(
        update=dict(
            name=row["name"],
            relationship_context=row["relationship_context"]
            or partner.relationship_context,
            tags=row["tags"],
            source=row["source"],
            has_photo=row["has_photo"],
        )
    )


def _partner_alone(row: dict, with_talks: bool):
    """Someone you added who you haven't had a talk with yet."""
    from core.relationship_health import not_remembered

    fields = dict(
        id=row["id"],
        name=row["name"],
        relationship_context=row["relationship_context"],
        talk_count=0,
        last_talk_at=None,
        health=_health_model(not_remembered()),
        tags=row["tags"],
        source=row["source"],
        has_photo=row["has_photo"],
    )
    return PartnerDetail(**fields, talks=[]) if with_talks else PartnerSummary(**fields)


@router.get("/partners", tags=["partners"], response_model=PartnerListResponse)
async def list_partners(client_request: Request):
    """Everyone you've had a talk with or added yourself, each with the pair's
    health status. Most recent first: the last talk, or when you added them."""
    me = _me(client_request)
    people = await _people(*me)
    stored = await _stored(*me)
    partners = [
        _with_row(await _partner(pid, talks, with_talks=False, roles=roles), stored.get(pid))
        for pid, (talks, roles) in people.items()
    ]
    partners += [_partner_alone(row, False) for pid, row in stored.items() if pid not in people]
    added = {pid: row["created_at"] for pid, row in stored.items()}
    partners.sort(key=lambda p: p.last_talk_at or added.get(p.id, ""), reverse=True)
    return PartnerListResponse(partners=partners)


@router.post(
    "/partners",
    tags=["partners"],
    response_model=PartnerSummary,
    status_code=status.HTTP_201_CREATED,
    responses={429: {"description": "Too many partners added"}},
)
async def add_partner(body: PartnerCreateRequest, client_request: Request):
    """Add someone yourself, before any talk: their name, how you'd describe
    the bond, and tags. Only you see what you write here."""
    import uuid
    from datetime import datetime, timezone

    from core.database import save_partner

    session_id, account_id = _me(client_request)
    if not session_id and not account_id:
        raise HTTPException(status_code=401, detail="No session")
    _limit(client_request, "partner_add", 60, "You've added a lot of people. Try again later.")
    if len(await _stored(session_id, account_id)) >= MAX_PARTNERS:
        raise HTTPException(status_code=429, detail=f"You can add up to {MAX_PARTNERS} people")
    now = datetime.now(timezone.utc).isoformat()
    row = dict(
        id="p_" + uuid.uuid4().hex[:16],
        owner_session_id=session_id,
        owner_account_id=account_id,
        name=body.name,
        relationship_context=body.relationship_context.strip(),
        tags=body.tags,
        source="manual",
        created_at=now,
        updated_at=now,
        has_photo=False,
    )
    await save_partner(row)
    return _partner_alone(row, False)


async def _my_partner_row(partner_id: str, client_request: Request) -> dict:
    row = (await _stored(*_me(client_request))).get(partner_id)
    if not row:
        raise HTTPException(status_code=404, detail="Partner not found")
    return row


@router.delete(
    "/partners/{partner_id}",
    tags=["partners"],
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        404: {"description": "Not someone you added"},
        409: {"description": "You have talks with them"},
    },
)
async def remove_partner(partner_id: str, client_request: Request):
    """Remove someone you added, with what you wrote about them and their
    picture. Someone you've had talks with stays until those talks are deleted."""
    from core.database import delete_partner

    await _my_partner_row(partner_id, client_request)
    if partner_id in await _people(*_me(client_request)):
        raise HTTPException(
            status_code=409, detail="Delete your talks with them first"
        )
    await delete_partner(partner_id)
    # Stop any chat still being read for them; what it read is dropped.
    from core import chat_store

    await chat_store.purge(partner_id)


@router.post(
    "/partners/{partner_id}/photo",
    tags=["partners"],
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        400: {"description": "The content isn't valid base64"},
        404: {"description": "Not someone you added"},
        413: {"description": "Picture too large"},
        415: {"description": "Not a PNG, JPEG or WebP picture"},
    },
)
async def set_partner_photo(
    partner_id: str, body: PartnerPhotoUpload, client_request: Request
):
    """A picture for someone you added (PNG, JPEG or WebP, up to 2 MB)."""
    import base64
    import binascii
    from datetime import datetime, timezone

    from core.database import set_partner_photo as save_photo

    await _my_partner_row(partner_id, client_request)
    if len(body.data_base64) > (MAX_PHOTO_BYTES * 4) // 3 + 8:
        raise HTTPException(status_code=413, detail="Choose a picture under 2 MB")
    try:
        data = base64.b64decode(body.data_base64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=400, detail="The picture couldn't be read")
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=413, detail="Choose a picture under 2 MB")
    content_type = _image_type(data)
    if not content_type:
        raise HTTPException(status_code=415, detail="Choose a PNG, JPEG or WebP picture")
    await save_photo(partner_id, data, content_type, datetime.now(timezone.utc).isoformat())


@router.get(
    "/partners/{partner_id}/photo",
    tags=["partners"],
    responses={404: {"description": "No picture"}},
)
async def get_partner_photo(partner_id: str, client_request: Request):
    """The picture of someone you added. Only you can see it."""
    from core.database import get_partner_photo as load_photo

    await _my_partner_row(partner_id, client_request)
    found = await load_photo(partner_id)
    if not found:
        raise HTTPException(status_code=404, detail="No picture")
    data, content_type = found
    return Response(
        content=data,
        media_type=content_type,
        headers={"Cache-Control": "private, no-cache", "X-Content-Type-Options": "nosniff"},
    )


MAX_PARTNERS = 200
MAX_PHOTO_BYTES = 2 * 1024 * 1024


def _image_type(data: bytes) -> Optional[str]:
    """The picture's type, read from its first bytes, not from what the
    browser claimed."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


@router.get(
    "/partners/{partner_id}",
    tags=["partners"],
    response_model=PartnerDetail,
    responses={404: {"description": "No talks with this partner"}},
)
async def get_partner(partner_id: str, client_request: Request):
    """One partner: the pair's health status, why, and your talks together.
    Someone you added and haven't talked with yet has no talks."""
    me = _me(client_request)
    people = await _people(*me)
    stored = await _stored(*me)
    if partner_id in people:
        talks, roles = people[partner_id]
        partner = await _partner(partner_id, talks, with_talks=True, roles=roles)
        return _with_row(partner, stored.get(partner_id))
    if partner_id in stored:
        return _partner_alone(stored[partner_id], True)
    raise HTTPException(status_code=404, detail="Partner not found")


@router.delete(
    "/talks/{talk_id}",
    tags=["talks"],
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        403: {"description": "Only the talk's creator can delete it"},
        404: {"description": "Talk not found"},
        409: {"description": "End the talk first"},
    },
)
async def delete_talk(talk_id: str, client_request: Request):
    """Delete a talk and everything Diadi kept from it: summary, follow-ups,
    notes, check-ins and any email address. If the pair synced with WhatsApp,
    Diadi also deletes both phone numbers it kept for them, says so in their
    WhatsApp chat and leaves it. The partner's invite link stops working. It
    can't be undone."""
    from core.talk_store import forget_talk, get_talk_async

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Talk not found")
    if _role_for(talk, None, client_request) != "creator":
        raise HTTPException(status_code=403, detail="Only the talk's creator can delete it")
    if talk.status in (TalkStatus.IN_PROGRESS, TalkStatus.PAUSED):
        raise HTTPException(status_code=409, detail="End the talk before deleting it")
    await forget_talk(talk_id)


async def _claim(talk: Talk, account_id: str) -> None:
    """Keep a talk on the invited partner's account, so they find it again on
    any device. One account per talk, and never the creator's own."""
    from core.talk_store import update_talk

    if account_id == talk.owner_account_id:
        raise HTTPException(status_code=400, detail="You started this talk")
    if talk.invitee_account_id and talk.invitee_account_id != account_id:
        raise HTTPException(
            status_code=409, detail="Someone else already keeps this talk on their account"
        )
    if talk.invitee_account_id != account_id:
        talk.invitee_account_id = account_id
        update_talk(talk.id, talk)


@router.post(
    "/talks/{talk_id}/claim",
    tags=["talks"],
    response_model=ClaimResponse,
    responses={
        400: {"description": "You started this talk"},
        401: {"description": "Sign in first"},
        403: {"description": "Invalid invite token"},
        404: {"description": "Talk not found"},
        409: {"description": "Another account already keeps this talk"},
    },
)
async def claim_talk(talk_id: str, body: ClaimRequest, client_request: Request):
    """The invited partner, signed in, keeps this talk on their account. Their
    invite link keeps working either way."""
    from core.talk_store import get_talk_async

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Talk not found")
    _role_for(talk, body.invite_token or "", client_request)
    _session_id, account_id = _me(client_request)
    if not account_id:
        raise HTTPException(status_code=401, detail="Sign in first")
    if _role_of(talk, *_me(client_request)) == "creator":
        raise HTTPException(status_code=400, detail="You started this talk")
    await _claim(talk, account_id)
    return ClaimResponse(talk_id=talk.id, claimed=True)


# =============================================================================
# "Remember our talks": cross-session memory, opt-in for both people
# =============================================================================


async def _carry_over_creator_memory(talk: Talk) -> None:
    """The creator chose 'Remember our talks' for this partner before, so keep
    it on for the new talk. The partner still agrees per talk, because their
    invite link is new each time."""
    from core.talk_store import update_talk

    if not talk.owner_session_id and not talk.owner_account_id:
        return
    groups = await _partner_groups(talk.owner_session_id, talk.owner_account_id)
    earlier = [t for t in groups.get(_partner_id_of(talk), []) if t.id != talk.id]
    if not earlier:
        return
    changed = False
    if "creator" in earlier[-1].remembered_by:
        talk.remembered_by = ["creator"]
        changed = True
    # The creator asked for emails about notes with this partner before.
    if earlier[-1].notify_emails.get("creator"):
        talk.notify_emails = {"creator": earlier[-1].notify_emails["creator"]}
        changed = True
    if changed:
        update_talk(talk.id, talk)


@router.post(
    "/talks/{talk_id}/remember",
    tags=["talks"],
    response_model=RememberResponse,
    responses={
        403: {"description": "Not the talk's creator or invited partner"},
        404: {"description": "Talk not found"},
    },
)
async def set_talk_memory(talk_id: str, body: RememberRequest, client_request: Request):
    """One person turns 'Remember our talks' on or off for this talk. A talk
    counts towards the pair's health only when both have it on, and either can
    turn it off at any time."""
    from core.talk_store import get_talk_async, update_talk

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Talk not found")
    role = _role_for(talk, body.invite_token, client_request)
    roles = set(talk.remembered_by)
    if body.remember:
        roles.add(role)
    else:
        roles.discard(role)
    talk.remembered_by = sorted(roles)
    update_talk(talk.id, talk)
    return RememberResponse(talk_id=talk.id, role=role, remembered_by=talk.remembered_by)


@router.post(
    "/partners/{partner_id}/remember",
    tags=["partners"],
    response_model=PartnerRememberResponse,
    responses={404: {"description": "No talks with this partner"}},
)
async def set_partner_memory(
    partner_id: str, body: RememberRequest, client_request: Request
):
    """You turn 'Remember our talks' on or off for every talk with this
    partner. Turning it off unlinks them at once."""
    from core.talk_store import update_talk

    people = await _people(*_me(client_request))
    if partner_id not in people:
        raise HTTPException(status_code=404, detail="Partner not found")
    talks, my_roles = people[partner_id]
    for talk in talks:
        roles = set(talk.remembered_by)
        if body.remember:
            roles.add(my_roles[talk.id])
        else:
            roles.discard(my_roles[talk.id])
        talk.remembered_by = sorted(roles)
        update_talk(talk.id, talk)
    return PartnerRememberResponse(
        partner_id=partner_id, remember=body.remember, talks_updated=len(talks)
    )


# =============================================================================
# Follow-ups on agreements: the first piece of async messaging
# =============================================================================


async def _seed_follow_ups(talk: Talk) -> Talk:
    """Create follow-ups from the summary's agreements and action items, once.

    Waits for a real summary: the stand-in written when the AI summary fails
    has generic action items that nobody agreed to."""
    from core.talk_store import get_summary_async, update_talk

    if talk.follow_ups_seeded or talk.status != TalkStatus.ENDED:
        return talk
    summary = await get_summary_async(talk.id)
    if not summary or summary.fallback:
        return talk
    items = [
        FollowUp(
            id=f"a{i + 1}",
            kind="agreement",
            title=(a.get("title") or a.get("description") or "Agreement")[:200],
            detail=a.get("description") if a.get("title") else None,
        )
        for i, a in enumerate(summary.key_agreements)
    ] + [
        FollowUp(id=f"t{i + 1}", kind="action", title=text[:200])
        for i, text in enumerate(summary.action_items)
        if text and text.strip()
    ]
    # The pair's WhatsApp chat thread may already be here; keep it.
    talk.follow_ups = items + [f for f in talk.follow_ups if f.kind == "whatsapp"]
    talk.follow_ups_seeded = True
    update_talk(talk.id, talk)
    return talk


@router.get(
    "/talks/{talk_id}/follow-ups",
    tags=["talks"],
    response_model=FollowUpListResponse,
    responses={
        403: {"description": "Not the talk's creator or invited partner"},
        404: {"description": "Talk not found"},
    },
)
async def list_follow_ups(
    talk_id: str, client_request: Request, invite_token: Optional[str] = None
):
    """The talk's agreements and action items, with both people's notes.
    Both people see exactly the same list."""
    from core.talk_store import get_talk_async

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Talk not found")
    role = _role_for(talk, invite_token, client_request)
    talk = await _seed_follow_ups(talk)
    return _follow_up_list(talk, role)


def _follow_up_list(talk: Talk, role: str) -> FollowUpListResponse:
    from core.notify import email_configured

    return FollowUpListResponse(
        talk_id=talk.id,
        ready=talk.follow_ups_seeded,
        follow_ups=talk.follow_ups,
        role=role,
        unread=_unread_for(talk, role),
        email_notices=bool(talk.notify_emails.get(role)),
        email_available=email_configured(),
    )


@router.post(
    "/talks/{talk_id}/follow-ups/seen",
    tags=["talks"],
    response_model=FollowUpListResponse,
    responses={
        403: {"description": "Not the talk's creator or invited partner"},
        404: {"description": "Talk not found"},
    },
)
async def mark_follow_ups_seen(
    talk_id: str, body: TalkAccessRequest, client_request: Request
):
    """This person has read the follow-ups, so nothing in them is new for them."""
    from datetime import datetime

    from core.talk_store import get_talk_async, update_talk

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Talk not found")
    role = _role_for(talk, body.invite_token, client_request)
    talk.follow_ups_seen[role] = datetime.utcnow().isoformat()
    update_talk(talk.id, talk)
    return _follow_up_list(talk, role)


@router.post(
    "/talks/{talk_id}/notify",
    tags=["talks"],
    response_model=NotifyResponse,
    responses={
        403: {"description": "Not the talk's creator or invited partner"},
        404: {"description": "Talk not found"},
    },
)
async def set_note_emails(talk_id: str, body: NotifyRequest, client_request: Request):
    """Get an email when the other person adds a follow-up note, or stop. The
    address is never shown to the other person, and the email holds no note."""
    from core.talk_store import get_talk_async, update_talk

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Talk not found")
    role = _role_for(talk, body.invite_token, client_request)
    email = (body.email or "").strip()
    _limit(client_request, "note_emails", 10, "Too many changes to email notices. Try again later.")
    if email:
        talk.notify_emails[role] = email
    else:
        talk.notify_emails.pop(role, None)
    update_talk(talk.id, talk)
    return NotifyResponse(talk_id=talk.id, role=role, email_notices=bool(email))


def _app_url(client_request: Request) -> str:
    """The web app's address for links in emails and invites.

    Production uses DIADI_APP_URL only: a link built from the request's Host
    header could point at any site the caller names."""
    configured = app_url()
    if configured:
        return configured
    if not is_development():
        logger.error("[DIADI] DIADI_APP_URL is not set; refusing to build links")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="This server's web address isn't set up yet (DIADI_APP_URL)",
        )
    host = client_request.headers.get("x-forwarded-host") or client_request.headers.get(
        "host", "localhost:3000"
    )
    return client_request.headers.get("x-forwarded-proto", "http") + "://" + host


async def _tell_the_other_person(talk: Talk, from_role: str, app_url: str) -> None:
    """Email the other person about a new note, if they asked for that and
    haven't just been emailed about this talk."""
    from datetime import datetime

    from core.notify import due, follow_up_link, send_follow_up_notice
    from core.talk_store import update_talk

    to_role = "invitee" if from_role == "creator" else "creator"
    email = talk.notify_emails.get(to_role)
    if not email or not due(talk.notified_at.get(to_role)):
        return
    if from_role == "creator":
        creator = next((p for p in talk.participants if p.role == "creator"), None)
        from_name = creator.name if creator else "Your partner"
    else:
        invitee = next((p for p in talk.participants if p.role == "invitee"), None)
        from_name = invitee.name if invitee else talk.partner_name
    link = follow_up_link(app_url, talk.id, to_role, talk.invite_token)
    if await send_follow_up_notice(email, from_name, link):
        talk.notified_at[to_role] = datetime.utcnow().isoformat()
        update_talk(talk.id, talk)


@router.post(
    "/talks/{talk_id}/follow-ups/{follow_up_id}",
    tags=["talks"],
    response_model=FollowUp,
    responses={
        400: {"description": "Nothing to add"},
        403: {"description": "Not the talk's creator or invited partner"},
        404: {"description": "Talk or follow-up not found"},
    },
)
async def post_follow_up(
    talk_id: str,
    follow_up_id: str,
    body: FollowUpPostRequest,
    client_request: Request,
):
    """Add a short note to a follow-up and/or mark it done, open or needing a
    change. Notes are capped at 500 characters: working out a disagreement
    belongs in a talk, not in messages."""
    from datetime import datetime

    from core.talk_store import get_talk_async, update_talk

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Talk not found")
    role = _role_for(talk, body.invite_token, client_request)
    text = (body.text or "").strip() or None
    if not text and not body.status:
        raise HTTPException(status_code=400, detail="Add a note or a status")
    item = next((f for f in talk.follow_ups if f.id == follow_up_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Follow-up not found")
    if item.kind == "whatsapp" and (body.status or not text):
        raise HTTPException(status_code=400, detail="The WhatsApp chat takes notes only")
    message = FollowUpMessage(
        role=role,
        text=text,
        status=body.status,
        created_at=datetime.utcnow().isoformat(),
    )
    item.messages.append(message)
    if body.status:
        item.status = body.status
    # Writing a note means you've read what's there.
    talk.follow_ups_seen[role] = datetime.utcnow().isoformat()
    update_talk(talk.id, talk)
    await _tell_the_other_person(talk, role, _app_url(client_request))
    from app.services import whatsapp_service

    await whatsapp_service.safely(whatsapp_service.on_follow_up(talk, item, message))
    return item


# =============================================================================
# Talk requests: asking for the next talk between talks
# =============================================================================

MAX_TALK_REQUEST_TIMES = 3


async def _accepted_request(request, owner_session_id, account_id):
    """For a talk set up from an accepted request: the talk it was asked from
    and the request. Only that talk's creator sets up the next one."""
    from core.talk_store import get_talk_async

    if not request.from_talk_id and not request.from_request_id:
        return None, None
    if not (request.from_talk_id and request.from_request_id):
        raise HTTPException(status_code=400, detail="Give both from_talk_id and from_request_id")
    parent = await get_talk_async(request.from_talk_id)
    if not parent:
        raise HTTPException(status_code=404, detail="Talk not found")
    if _role_of(parent, owner_session_id, account_id) != "creator":
        raise HTTPException(
            status_code=403, detail="Only the person who started that talk can set up the next one"
        )
    asked = next((r for r in parent.talk_requests if r.id == request.from_request_id), None)
    if not asked:
        raise HTTPException(status_code=404, detail="Request not found")
    if asked.status != "accepted":
        raise HTTPException(status_code=409, detail="That request isn't accepted, or already has a talk")
    return parent, asked


def _parse_time(value: str) -> str:
    """A suggested time as ISO8601, or 400."""
    from datetime import datetime

    text = (value or "").strip()
    try:
        datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Not a date and time: {text[:40]}")
    return text


def _talk_request_list(talk: Talk, role: str) -> TalkRequestListResponse:
    return TalkRequestListResponse(
        talk_id=talk.id,
        role=role,
        can_ask=talk.status == TalkStatus.ENDED,
        requests=list(reversed(talk.talk_requests)),
    )


@router.get(
    "/talks/{talk_id}/talk-requests",
    tags=["talks"],
    response_model=TalkRequestListResponse,
    responses={
        403: {"description": "Not the talk's creator or invited partner"},
        404: {"description": "Talk not found"},
    },
)
async def list_talk_requests(
    talk_id: str, client_request: Request, invite_token: Optional[str] = None
):
    """Requests for the next talk made from this one, newest first. Both
    people see the same list."""
    from core.talk_store import get_talk_async

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Talk not found")
    role = _role_for(talk, invite_token, client_request)
    return _talk_request_list(talk, role)


@router.post(
    "/talks/{talk_id}/talk-requests",
    tags=["talks"],
    response_model=TalkRequest,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"description": "Bad goal or times"},
        403: {"description": "Not the talk's creator or invited partner"},
        404: {"description": "Talk not found"},
        409: {"description": "The talk hasn't ended, or you already have an open request"},
    },
)
async def ask_for_a_talk(talk_id: str, body: TalkRequestCreate, client_request: Request):
    """Ask the other person for a talk: a goal, up to three suggested times
    and a short note. Disagreements go to a facilitated talk rather than a
    long message, which is the point of asking."""
    import uuid
    from datetime import datetime

    from core.talk_store import get_talk_async, update_talk

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Talk not found")
    role = _role_for(talk, body.invite_token, client_request)
    if talk.status != TalkStatus.ENDED:
        raise HTTPException(status_code=409, detail="Ask for the next talk once this one has ended")
    if any(r.from_role == role and r.status == "open" for r in talk.talk_requests):
        raise HTTPException(status_code=409, detail="You already have a request waiting for an answer")
    goal = body.goal.strip()
    if not goal:
        raise HTTPException(status_code=400, detail="Say what you'd like to talk about")
    times = [_parse_time(t) for t in body.times if t and t.strip()]
    if len(times) > MAX_TALK_REQUEST_TIMES:
        raise HTTPException(status_code=400, detail="Suggest up to three times")
    _limit(client_request, "talk_requests", 10, "Too many talk requests. Try again later.")
    now = datetime.utcnow().isoformat()
    asked = TalkRequest(
        id="r_" + uuid.uuid4().hex[:12],
        from_role=role,
        goal=goal,
        note=(body.note or "").strip() or None,
        times=times,
        created_at=now,
        updated_at=now,
    )
    talk.talk_requests.append(asked)
    update_talk(talk.id, talk)
    from app.services import whatsapp_service

    await whatsapp_service.safely(whatsapp_service.on_talk_request(talk, asked))
    return asked


@router.post(
    "/talks/{talk_id}/talk-requests/{request_id}",
    tags=["talks"],
    response_model=TalkRequest,
    responses={
        400: {"description": "Pick one of the suggested times"},
        403: {"description": "Not yours to answer or withdraw"},
        404: {"description": "Talk or request not found"},
        409: {"description": "Already answered"},
    },
)
async def answer_talk_request(
    talk_id: str, request_id: str, body: TalkRequestAnswer, client_request: Request
):
    """The other person accepts (picking one of the suggested times, if there
    are any) or declines; the person who asked can withdraw."""
    from datetime import datetime

    from core.talk_store import get_talk_async, update_talk

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Talk not found")
    role = _role_for(talk, body.invite_token, client_request)
    asked = next((r for r in talk.talk_requests if r.id == request_id), None)
    if not asked:
        raise HTTPException(status_code=404, detail="Request not found")
    if asked.status != "open":
        raise HTTPException(status_code=409, detail="This request has already been answered")
    if body.action == "withdraw":
        if role != asked.from_role:
            raise HTTPException(status_code=403, detail="Only the person who asked can withdraw it")
        asked.status = "withdrawn"
    else:
        if role == asked.from_role:
            raise HTTPException(status_code=403, detail="The other person answers your request")
        if body.action == "accept":
            if asked.times:
                if body.time not in asked.times:
                    raise HTTPException(status_code=400, detail="Pick one of the suggested times")
                asked.chosen_time = body.time
            asked.status = "accepted"
        else:
            asked.status = "declined"
        asked.reply = (body.reply or "").strip() or None
    asked.updated_at = datetime.utcnow().isoformat()
    update_talk(talk.id, talk)
    return asked
