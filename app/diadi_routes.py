"""HTTP routes for Diadi talks (facilitated two-person conversations).

Kept apart from app/routes.py so upstream changes to the bot API rarely
conflict with Diadi. Mounted in app/main.py.
"""

import os
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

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
    DeleteTalkResponse,
    EndTalkResponse,
    FollowUp,
    FollowUpAddRequest,
    FollowUpListResponse,
    FollowUpMessage,
    FollowUpPostRequest,
    HealthReasonModel,
    HealthSetAside,
    NotifyRequest,
    NotifyResponse,
    PartnerCreateRequest,
    PartnerDescribeRequest,
    PartnerPhotoUpload,
    PartnerRenameRequest,
    PartnerDetail,
    PartnerListResponse,
    PartnerRememberResponse,
    PartnerSummary,
    PartnerTalk,
    RelationshipHealth,
    RememberRequest,
    RememberResponse,
    PauseResumeResponse,
    RecordingAgreementRequest,
    RecordingAgreementResponse,
    RecordingChoice,
    RecordingDeletionsResponse,
    RecordingOptionsResponse,
    RecordingTerms,
    StepInRequest,
    StepInView,
    TranscriptResponse,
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
from app.diadi_access import (  # noqa: F401  (old names, kept for other modules)
    BOTH_ROLES,
    UNNAMED,
    app_url_for as _app_url,
    as_you_call_them as _as_you_call_them,
    creator_name as _creator_name,
    held_at as _held_at,
    inviter_id as _inviter_id,
    is_remembered as _is_remembered,
    limit as _limit,
    me as _me,
    my_partner_row as _my_partner_row,
    open_path as _open_path,
    other_name as _other_name,
    partner_groups as _partner_groups,
    partner_id_of as _partner_id_of,
    people as _people,
    renamed_calls as _renamed_calls,
    require_part_of_talk as _require_part_of_talk,
    role_for as _role_for,
    role_in_talk as _role_in_talk,
    role_of as _role_of,
    stored_partners as _stored,
    talk_record as _talk_record,
    unheard_follow_ups,
)
from app.services.talk_service import (
    ALREADY_STARTING,
    deleting,
    has_live_bot,
    is_starting,
    live_bots,
    starting_besides,
    talk_service,
)
from core import call_summary, kept_transcripts, recording_choice, stage, step_in
from core.diadi_env import is_development
from meetingbaas_pipecat.utils.logger import logger

# Diadi product API for its own frontend; kept out of the public bot API schema.
router = APIRouter(include_in_schema=False)

def _public_talk(talk: Talk, role: Optional[str]) -> Talk:
    """A talk as the API shows it to one of its two people (role).

    The owner's session id is the creator's session cookie, so it must never
    leave the server (anyone holding it could act as the creator). Check-in
    answers stay private to each person, as the check-in screen promises.

    How the creator described the two of you, and which of their people this
    is, are the creator's alone: the description can come from Diadi's reading
    of their chat. Only the creator gets them."""
    from core.talk_store import TALK_PAUSED_BY, TALK_RESUME_ASKS

    paused = talk.status == TalkStatus.PAUSED
    creators_own = (
        {} if role == "creator" else {"relationship_context": "", "partner_id": None}
    )
    choice = talk.recording
    terms = (
        RecordingTerms(
            key=recording_choice.key(choice),
            title=recording_choice.title(choice),
            facts=recording_choice.facts(choice),
            link_line=recording_choice.link_line(choice),
        )
        if choice
        else None
    )
    # An agreement to something else (an earlier choice or wording) isn't one.
    # When each lets Diadi step in stays theirs: each reads only what both
    # picked, and their own answer.
    participants = [
        (
            p
            if recording_choice.agreed(choice, p)
            else p.model_copy(update={"recording_agreed_at": None})
        ).model_copy(update={"step_in": None})
        for p in talk.participants
    ]
    # What both picked would give the other's answer away while it can still be
    # changed: tick everything, read what matches, untick. Diadi says it at the
    # start of the call instead.
    both = step_in.agreed(talk)
    can_change = talk.status in (
        TalkStatus.DRAFT,
        TalkStatus.PENDING_CONSENT,
        TalkStatus.READY,
    )
    step_in_view = (
        StepInView(
            mine=step_in.mine(talk, role),
            agreed=[] if can_change else step_in.in_order(both),
            both_answered=step_in.both_answered(talk),
        )
        if both is not None
        else None
    )
    return talk.model_copy(
        update={
            "recording_terms": terms,
            "step_in_view": step_in_view,
            "participants": participants,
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
            **creators_own,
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

def _check_capacity(talk_id: str) -> None:
    """Cap the bots running at once (DIADI_MAX_ACTIVE_TALKS), so a burst of
    talks can't run up the meeting, voice and AI bills without limit. Counts
    the calls under way, any other bot still running, and the other calls
    being started."""
    from core.talk_store import TALK_STORE

    try:
        cap = int(os.getenv("DIADI_MAX_ACTIVE_TALKS", "10"))
    except ValueError:
        cap = 10
    if cap <= 0:
        return
    under_way = {
        talk.client_id or talk.id
        for talk in TALK_STORE.values()
        if talk.status in (TalkStatus.IN_PROGRESS, TalkStatus.PAUSED)
    }
    running = len(under_way | live_bots()) + starting_besides(talk_id)
    if running >= cap:
        logger.warning(f"[DIADI] At capacity: {running} talks running (cap {cap})")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Diadi is very busy right now. Try starting your call again in a few minutes.",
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
    for the partner. The creator is implicitly consented to the facilitator, but
    still has to agree to the recording before the call can start.
    """
    if request.skip_consent and not is_development():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="They have to accept the invite before the call can start",
        )
    _limit(client_request, "create_talk", 20, "You've made a lot of calls in the last hour. Try again later.")
    # Before anything is saved: without a web address there's no invite link.
    link_base = _app_url(client_request).rstrip("/")
    try:
        # The partner sees this name on their invite.
        creator_name = (request.creator_name or "").strip() or UNNAMED

        # Link talk to anonymous user session, and the account if signed in
        owner_session_id, account_id = _me(client_request)
        parent, asked = await _accepted_request(request, owner_session_id, account_id)
        if parent and not request.partner_id:
            # The next talk is with the same person as the one it was asked from.
            request.partner_id = _partner_id_of(parent)
        partner_id = await _choose_partner_id(request, owner_session_id, account_id)
        # The call is shared with them, so it goes by the name from before
        # you changed it. You still see yours (app/diadi_access.py).
        from core.relationship_health import partner_key

        row = (await _stored(owner_session_id, account_id)).get(partner_id)
        if (
            row
            and row["name_before"]
            and partner_key(request.partner_name) == partner_key(row["name"])
        ):
            request.partner_name = row["name_before"]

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
            # With no key to keep a transcript with, there is no choice to
            # make: the call is recorded as calls were before.
            recording=request.recording if kept_transcripts.available() else None,
            step_in=request.step_in,
        )
        from core.talk_store import update_talk

        talk.partner_id = partner_id
        talk.owner_account_id = account_id
        update_talk(talk.id, talk)
        await _keep_partner(talk)
        await _carry_over_creator_memory(talk)
        if parent and asked:
            from datetime import datetime

            asked.status = "scheduled"
            asked.next_talk_id = talk.id
            asked.updated_at = datetime.utcnow().isoformat()
            update_talk(parent.id, parent)
        if request.from_goal_id:
            # The goal you kept is this talk's now.
            from core import goal_proposals

            await goal_proposals.let_go(
                owner_session_id, account_id, request.from_goal_id, "talk"
            )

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
            detail="Failed to create call",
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
    yours = await _renamed_calls(session_id, account_id)

    def shown(t: Talk) -> Talk:
        role = _role_of(t, session_id, account_id)
        return _as_you_call_them(_public_talk(t, role), role, yours.get(t.id)).model_copy(
            update={"viewer_role": role}
        )

    return TalkListResponse(
        talks=[shown(t) for t in paginated_talks],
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
            detail="Call not found for invite token",
        )

    # Whoever holds the link, the creator included, reads it as the partner does.
    return _public_talk(talk, "invitee")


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
            detail="Call not found",
        )

    who = _me(client_request)
    yours = await _renamed_calls(*who)
    role = _role_of(talk, *who)
    shown = _public_talk(talk, role).model_copy(update={"viewer_role": role})
    return _as_you_call_them(shown, role, yours.get(talk.id))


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
            recording_agreed=request.recording_agreed,
            agreed_to=request.agreed_to,
            remember=request.remember,
            step_in=request.step_in,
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
            participants=_public_talk(talk, "invitee").participants,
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
    "/talks/{talk_id}/recording-agreement",
    tags=["talks"],
    response_model=RecordingAgreementResponse,
    responses={
        400: {"description": "The partner hasn't accepted the invite yet"},
        403: {"description": "Not the talk's creator or invited partner"},
        404: {"description": "Talk not found"},
    },
)
async def agree_to_recording(
    talk_id: str, body: RecordingAgreementRequest, client_request: Request
):
    """You agree that this call is recorded and transcribed. It can't start
    until both of you have. Each person can only agree for themselves."""
    from core.talk_store import get_talk_async

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Call not found")
    role = _role_for(talk, body.invite_token, client_request)
    try:
        agreed_at = await talk_service.agree_to_recording(
            talk_id, role, body.agreed_to, body.remember
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return RecordingAgreementResponse(
        talk_id=talk_id, role=role, recording_agreed_at=agreed_at
    )


@router.put(
    "/talks/{talk_id}/step-in",
    tags=["talks"],
    response_model=Talk,
    responses={
        400: {"description": "The call has started, or you haven't accepted yet"},
        403: {"description": "Not the talk's creator or invited partner"},
        404: {"description": "Talk not found"},
    },
)
async def change_step_in(talk_id: str, body: StepInRequest, client_request: Request):
    """Your answer to "When may Diadi step in without being asked?", before
    the call starts. Each person answers for themselves; Diadi uses only what
    both picked. Safety is always on and isn't a choice."""
    from core.talk_store import get_talk_async

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Call not found")
    role = _role_for(talk, body.invite_token, client_request)
    try:
        talk = await talk_service.change_step_in(talk_id, role, list(body.choices))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return _public_talk(talk, role).model_copy(update={"viewer_role": role})


@router.put(
    "/talks/{talk_id}/recording",
    tags=["talks"],
    response_model=Talk,
    responses={
        400: {"description": "The call has started, or has no recording choice"},
        403: {"description": "Only the call's creator can change it"},
        404: {"description": "Talk not found"},
    },
)
async def change_recording(
    talk_id: str, body: RecordingChoice, client_request: Request
):
    """Change what a call records and keeps, before it starts. You both agree
    again before it can."""
    from core.talk_store import get_talk_async

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Call not found")
    if _role_for(talk, None, client_request) != "creator":
        raise HTTPException(
            status_code=403, detail="Only the call's creator can change it"
        )
    try:
        talk = await talk_service.change_recording(talk_id, body)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return _public_talk(talk, "creator").model_copy(update={"viewer_role": "creator"})


@router.get(
    "/me/recording-options", tags=["talks"], response_model=RecordingOptionsResponse
)
async def recording_options():
    """Whether this Diadi can offer a choice of what is kept."""
    return RecordingOptionsResponse(offered=kept_transcripts.available())


@router.get(
    "/talks/{talk_id}/transcript",
    tags=["talks"],
    response_model=TranscriptResponse,
    responses={
        403: {"description": "Not the talk's creator or invited partner"},
        404: {"description": "Talk not found"},
    },
)
async def get_transcript(
    talk_id: str, client_request: Request, invite_token: Optional[str] = None
):
    """The transcript Diadi kept of a call, for the two people in it."""
    from core.talk_store import get_talk_async

    await _require_part_of_talk(talk_id, client_request, invite_token)
    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Call not found")
    if not talk.recording:
        return TranscriptResponse(status="not_offered")
    return TranscriptResponse(**await kept_transcripts.transcript_for(talk_id))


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
    - Both participants agreed that the call is recorded and transcribed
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
    _limit(client_request, "start_talk", 6, "You've started a lot of calls in the last hour. Try again later.")
    _check_capacity(talk_id)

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
            detail="Failed to start call",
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
    talk_id: str,
    client_request: Request,
    invite_token: Optional[str] = None,
    on_break: bool = False,
):
    """
    Pause AI facilitation for a talk (kill switch).

    This immediately pauses AI interventions while keeping the talk active.
    The talk status transitions from "in_progress" to "paused".
    Participants can still continue their conversation without AI assistance.

    Args:
        talk_id: The talk identifier.
        on_break: Pressed on a card that offers a break: Diadi also says so
            and puts the break card up.

    Returns:
        PauseResumeResponse with status "paused".

    Raises:
        HTTPException: 404 if talk not found, 400 if not in progress.
    """
    # Either person can stop the facilitator: the partner with their invite link.
    role = await _role_in_talk(talk_id, client_request, invite_token)
    try:
        if on_break:
            talk = await stage.take_break(talk_id, role)
        else:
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
            detail="Failed to pause call",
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
            detail="Failed to resume call",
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
            detail="Failed to end call",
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
            detail="Call not found",
        )

    # Get the summary (checks in-memory first, falls back to SQLite)
    summary = await get_summary_async(talk_id)
    if not summary:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Summary not available",
        )

    return summary.model_copy(update={"writing": await call_summary.writing(talk_id)})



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
        raise HTTPException(status_code=404, detail="Call not found")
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
        409: {"description": "Talk has not ended, or both have checked in"},
    },
)
async def record_check_in(talk_id: str, body: CheckInRequest, client_request: Request):
    """Record one person's check-in after a talk (how heard, understood and
    moved forward they felt). The partner proves who they are with their invite
    token; the creator with their session. Checking in again replaces the
    earlier answers until both have checked in. After that they are final:
    changing yours and watching the shared status would show the other's."""
    from datetime import datetime

    from core.talk_store import get_talk_async, update_talk

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Call not found")
    if talk.status != TalkStatus.ENDED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Check-ins open once the call has ended",
        )

    role = _role_for(talk, body.invite_token, client_request)
    # Older talks have no mark: both answers being there says the same.
    if talk.check_ins_final or len(talk.check_ins) > 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You've both checked in on this call, so the answers can't change",
        )

    check_in = CheckIn(
        role=role,
        felt_heard=body.felt_heard,
        understood=body.understood,
        progress=body.progress,
        created_at=datetime.utcnow().isoformat(),
    )
    talk.check_ins = [c for c in talk.check_ins if c.role != role] + [check_in]
    talk.check_ins_final = len(talk.check_ins) > 1
    update_talk(talk.id, talk)
    return CheckInResponse(
        talk_id=talk.id, role=role, check_ins_recorded=len(talk.check_ins)
    )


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


def _by_hand(stored: dict) -> int:
    """How many of these people count towards MAX_PARTNERS. Those brought in
    from WhatsApp don't: there is no cap on them, and a whole address book
    must not stop you adding someone yourself."""
    return sum(row["source"] != "whatsapp_import" for row in stored.values())


async def _keep_partner(talk: Talk) -> None:
    """Save who a new talk is with as one of the creator's people, as if they
    had added them, unless they already are. Only ids made for one person
    ("p_") are saved: older talks' ids come from the typed name, and an
    inviter's from their side, so other people can have the same ones."""
    from datetime import datetime, timezone

    from core.database import save_partner

    if not talk.partner_id or not talk.partner_id.startswith("p_"):
        return
    stored = await _stored(talk.owner_session_id, talk.owner_account_id)
    if talk.partner_id in stored or _by_hand(stored) >= MAX_PARTNERS:
        return
    now = datetime.now(timezone.utc).isoformat()
    await save_partner(
        dict(
            id=talk.partner_id,
            owner_session_id=talk.owner_session_id,
            owner_account_id=talk.owner_account_id,
            name=talk.partner_name,
            relationship_context=talk.relationship_context.strip(),
            tags=[],
            source="manual",
            created_at=now,
            updated_at=now,
        )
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
    )


async def _evidence(row: dict, imported: Optional[dict], seen: dict):
    """What a person's status rests on (health.gather), with what _partner
    kept of the calls in `seen`."""
    from datetime import datetime

    from core import health

    held = [datetime.fromisoformat(at) for at in seen.get("held", [])]
    return await health.gather(row, imported, seen.get("calls"), held)


async def page_standing(row: dict, imported: Optional[dict], client_request: Request):
    """How things stand with someone you added, from the same evidence as
    their page, calls included: what a mark on a reason is held to."""
    from core import health

    seen: dict = {}
    found = (await _people(*_me(client_request))).get(row["id"])
    if found:
        talks, roles = found
        await _partner(row["id"], talks, with_talks=False, roles=roles, seen=seen)
    evidence, _ = await _evidence(row, imported, seen)
    return health.assess(evidence)


async def _standing(partner, row: dict, imported: Optional[dict], seen: dict, quotes: bool):
    """The person as the one who added them sees them: how things stand by
    Diadi's one health model (core/health.py), from their messages first and
    from the calls when there are any. Theirs alone. `seen` is what _partner
    kept of the calls; the messages behind a reason go only to one person's
    page, never to a list."""
    from core import chat_analysis, health

    evidence, cited = await _evidence(row, imported, seen)
    found = health.assess(evidence)
    # What the person said doesn't look right: on their page only, and never
    # where Diadi gives no status.
    uncounted, noted = {}, set()
    if quotes and found.status:
        uncounted, noted = await chat_analysis.status_marks(row["id"])
    reasons = [
        HealthReasonModel(
            signal=r.signal,
            tone=r.tone,
            message=r.message,
            cites=[c for c in r.cites if c in cited] if quotes else [],
            id=r.id,
            counts=bool(r.cites),
            noted=r.id in noted,
        )
        for r in found.reasons
    ]
    shown = {c for r in reasons for c in r.cites}
    # Diadi's guess at the bond waits for the same bar as the rest of the read.
    if partner.relationship_suggested and (
        evidence.uncovered
        or not health.enough_to_say(when for when, _ in evidence.times)
    ):
        partner = partner.model_copy(
            update=dict(
                relationship_context=seen.get("own_words", ""),
                tags=[],
                relationship_suggested=False,
            )
        )
    return partner.model_copy(
        update=dict(
            health=partner.health.model_copy(
                update=dict(
                    status=found.status.value if found.status else "not_shown",
                    label=found.label,
                    reason=found.reason,
                    reasons=reasons,
                    basis=found.basis,
                    private=True,
                    signs=found.signs,
                    drifting=found.drifting,
                    set_aside=[
                        HealthSetAside(id=key, message=said) for key, said in uncounted.items()
                    ],
                    status_noted=bool(found.status) and f"status-{found.status.value}" in noted,
                    # With no status there is nothing for a trend to be of.
                    **(
                        {}
                        if found.status and not found.uncovered
                        else {"trend": "not_enough_data"}
                    ),
                    quotes={c: q for c, q in cited.items() if c in shown},
                )
            )
        )
    )


async def _partner(partner_id: str, talks, with_talks: bool, roles=None, seen=None):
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
    held = [at for at in map(_held_at, talks) if at]
    calls = assess(remembered) if remembered else not_remembered()
    if seen is not None:
        seen.update(calls=calls, held=held)
    # The relationship context is the creator's own framing, so only talks you
    # started supply it.
    started = [t for t in talks if role(t) == "creator"]
    if seen is not None and started:
        seen.update(own_words=started[-1].relationship_context)
    fields = dict(
        id=partner_id,
        name=_other_name(latest, role(latest)),
        relationship_context=started[-1].relationship_context if started else "",
        talk_count=len(held),
        last_talk_at=max(held, default=None),
        # What the calls show. For someone you added, _standing replaces it.
        health=_health_model(calls),
        you_remember=role(latest) in latest.remembered_by,
        remembered_talks=len(remembered),
        unread_follow_ups=sum(_unread_for(t, role(t)) for t in talks),
        role=role(latest),
    )
    if not with_talks:
        return PartnerSummary(**fields)
    untouched = {t.id: await unheard_follow_ups(t) for t in talks}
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
                    1
                    for f in t.follow_ups
                    if f.status != "done"
                    and f.kind != "whatsapp"
                    and f.id not in untouched[t.id]
                ),
                unread_follow_ups=_unread_for(t, role(t)),
                role=role(t),
                open_path=_open_path(t, role(t)),
            )
            for t in reversed(talks)
        ],
    )


async def calls_over_time(talks) -> list:
    """What the finished calls both people agreed Diadi may remember showed,
    after each one: (when it was held, the result), oldest first."""
    from datetime import datetime

    from core.relationship_health import assess

    out, records = [], []
    for t in talks:
        if t.status == TalkStatus.ENDED and _is_remembered(t) and _held_at(t):
            records.append(await _talk_record(t))
            out.append((datetime.fromisoformat(_held_at(t)), assess(records)))
    return out


@router.get(
    "/talks/invite/{invite_token}/health",
    tags=["partners"],
    response_model=RelationshipHealth,
    responses={404: {"description": "Talk not found for invite token"}},
)
async def get_health_by_invite_token(invite_token: str):
    """What the pair's finished calls show, for the invited partner.

    It rests only on what the two share: the calls both agreed Diadi may
    remember. The person who added them sees more, from their own messages
    (core/health.py); none of that ever reaches this link. The partner has no
    account, so their invite link is how they see it."""
    from core.relationship_health import not_remembered
    from core.talk_store import get_talk_by_invite_token_async

    talk = await get_talk_by_invite_token_async(invite_token)
    if not talk:
        raise HTTPException(status_code=404, detail="Call not found for invite token")
    if not _is_remembered(talk):
        # The partner sees the pair's history only through a talk both of
        # them agreed Diadi may remember.
        return _health_model(not_remembered())
    groups = await _partner_groups(talk.owner_session_id, talk.owner_account_id)
    talks = groups.get(_partner_id_of(talk), [talk])
    partner = await _partner(_partner_id_of(talk), talks, with_talks=False)
    return partner.health


def _calls_by_your_name(partner, row: dict) -> dict:
    """Your calls with someone you renamed, titled with your name for them."""
    if not row["name_before"] or not isinstance(partner, PartnerDetail):
        return {}
    return {
        "talks": [
            t.model_copy(update={"title": f"Call with {row['name']}"})
            if t.role == "creator" and (t.title or "").startswith("Call with ")
            else t
            for t in partner.talks
        ]
    }


def _with_row(partner, row: Optional[dict]):
    """What you told Diadi about someone wins over what a talk said."""
    if not row:
        return partner
    return partner.model_copy(
        update=dict(
            **_calls_by_your_name(partner, row),
            name=row["name"],
            relationship_context=row["relationship_context"]
            or partner.relationship_context,
            tags=row["tags"],
            source=row["source"],
            has_photo=row["has_photo"],
            relationship_suggested=row.get("relationship_by") == "diadi",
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
        relationship_suggested=row.get("relationship_by") == "diadi",
    )
    return PartnerDetail(**fields, talks=[]) if with_talks else PartnerSummary(**fields)


@router.get("/partners", tags=["partners"], response_model=PartnerListResponse)
async def list_partners(client_request: Request):
    """Everyone you've had a talk with or added yourself, each with the pair's
    health status. Most recent first: the last talk held or set up, or when
    you added them."""
    me = _me(client_request)
    people = await _people(*me)
    stored = await _stored(*me)
    from core import chat_analysis, chat_store

    imports = {i["partner_id"]: i for i in await chat_store.get_imports(list(stored))}
    for pid in imports:
        await chat_analysis.catch_up(pid)
    partners = []
    for pid, (talks, roles) in people.items():
        seen: dict = {}
        partner = _with_row(
            await _partner(pid, talks, with_talks=False, roles=roles, seen=seen), stored.get(pid)
        )
        if pid in stored:
            partner = await _standing(partner, stored[pid], imports.get(pid), seen, False)
        partners.append(partner)
    for pid, row in stored.items():
        if pid not in people:
            partners.append(
                await _standing(_partner_alone(row, False), row, imports.get(pid), {}, False)
            )
    recent = {pid: row["created_at"] for pid, row in stored.items()}
    recent |= {pid: talks[-1].created_at for pid, (talks, _) in people.items()}
    partners.sort(key=lambda p: max(p.last_talk_at or "", recent[p.id]), reverse=True)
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
    if _by_hand(await _stored(session_id, account_id)) >= MAX_PARTNERS:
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


@router.put(
    "/partners/{partner_id}/relationship",
    tags=["partners"],
    response_model=PartnerDetail,
    responses={404: {"description": "Not someone you added"}},
)
async def describe_partner(
    partner_id: str, body: PartnerDescribeRequest, client_request: Request
):
    """Say how you'd describe the bond with someone you added, in your own
    words and tags. Saving replaces Diadi's guess from your chat, if it made
    one, and Diadi doesn't guess again afterwards. Only you see it."""
    from datetime import datetime, timezone

    from core.database import describe_partner as save

    await _my_partner_row(partner_id, client_request)
    _limit(client_request, "partner_describe", 120, "Too many changes. Try again later.")
    await save(
        partner_id,
        body.relationship_context.strip(),
        body.tags,
        datetime.now(timezone.utc).isoformat(),
    )
    return await get_partner(partner_id, client_request)


@router.put(
    "/partners/{partner_id}/name",
    tags=["partners"],
    response_model=PartnerDetail,
    responses={404: {"description": "Not someone you added"}},
)
async def rename_partner(
    partner_id: str, body: PartnerRenameRequest, client_request: Request
):
    """Change what you call someone you added. Only you see it: the person
    you invite to a call never does, and nothing from WhatsApp writes over it."""
    from datetime import datetime, timezone

    from core import chat_store
    from core.database import rename_partner as save

    await _my_partner_row(partner_id, client_request)
    _limit(client_request, "partner_rename", 60, "Too many changes. Try again later.")
    if await save(partner_id, body.name, datetime.now(timezone.utc).isoformat()):
        # What Diadi wrote from your chat names them, so it is written again.
        await chat_store.read_now(partner_id)
    return await get_partner(partner_id, client_request)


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
            status_code=409, detail="Delete your calls with them first"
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
    from core.profile_pictures import image_type

    await _my_partner_row(partner_id, client_request)
    if len(body.data_base64) > (MAX_PHOTO_BYTES * 4) // 3 + 8:
        raise HTTPException(status_code=413, detail="Choose a picture under 2 MB")
    try:
        data = base64.b64decode(body.data_base64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=400, detail="The picture couldn't be read")
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=413, detail="Choose a picture under 2 MB")
    content_type = image_type(data)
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
    from core import chat_store

    row = stored.get(partner_id)
    imported = next(iter(await chat_store.get_imports([partner_id])), None) if row else None
    if partner_id in people:
        talks, roles = people[partner_id]
        seen: dict = {}
        partner = await _partner(partner_id, talks, with_talks=True, roles=roles, seen=seen)
        partner = _with_row(partner, row)
        return await _standing(partner, row, imported, seen, True) if row else partner
    if row:
        return await _standing(_partner_alone(row, True), row, imported, {}, True)
    raise HTTPException(status_code=404, detail="Partner not found")


async def _not_while_starting(talk_id: str):
    """A delete waits for a start to finish, and no start begins during it."""
    if is_starting(talk_id):
        raise HTTPException(status_code=409, detail=ALREADY_STARTING)
    with deleting(talk_id):
        yield


@router.delete(
    "/talks/{talk_id}",
    tags=["talks"],
    response_model=DeleteTalkResponse,
    responses={
        204: {"description": "Deleted; the call never started, so nothing was recorded"},
        403: {"description": "Only the talk's creator can delete it"},
        404: {"description": "Talk not found"},
        409: {"description": "End the talk first"},
    },
    dependencies=[Depends(_not_while_starting)],
)
async def delete_talk(talk_id: str, client_request: Request):
    """Delete a talk and everything Diadi kept from it: summary, follow-ups,
    notes, check-ins and any email address. If the pair synced with WhatsApp,
    Diadi also deletes both phone numbers it kept for them, says so in their
    WhatsApp chat and leaves it. The partner's invite link stops working. It
    can't be undone.

    Diadi's copy of the transcript goes too. The recording and transcript at
    MeetingBaas are deleted too. When
    MeetingBaas doesn't confirm that, the call is still deleted here and Diadi
    keeps asking (core/recording_deletion.py). A recording another deployment
    made isn't asked for: the answer is 'not_asked'. A call that had more than
    one bot is 'deleted' only when every recording is."""
    from core import recording_deletion
    from core.talk_store import forget_talk, get_talk_async

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Call not found")
    if _role_for(talk, None, client_request) != "creator":
        raise HTTPException(status_code=403, detail="Only the call's creator can delete it")
    if talk.status in (TalkStatus.IN_PROGRESS, TalkStatus.PAUSED) or has_live_bot(talk):
        raise HTTPException(status_code=409, detail="End the call before deleting it")
    me = _me(client_request)
    ask, left = await kept_transcripts.recordings_of(talk.id, talk.bot_id)
    # First, so no recording can be lost track of.
    for bot_id in ask:
        await recording_deletion.ask(bot_id, *me)
    for bot_id in {talk.bot_id, *ask, *left} - {None}:
        await kept_transcripts.drop(bot_id)
    await forget_talk(talk_id)
    # Someone known only from this talk (an older one, so never saved as one of
    # your people) is gone with it, and so are the goals kept for them.
    from core import goal_proposals

    partner_id = _partner_id_of(talk)
    if partner_id not in await _people(*me) and partner_id not in await _stored(*me):
        await goal_proposals.forget(*me, partner_id)
    if not (talk.bot_id or ask or left):
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    outcomes = {recording_deletion.NOT_ASKED} if left else set()
    for bot_id in ask:
        outcome = await recording_deletion.attempt(
            bot_id, getattr(client_request.state, "api_key", None)
        )
        # It was written down above, so no row means confirmed since then.
        if outcome == recording_deletion.NOT_ASKED:
            outcome = recording_deletion.DELETED
        outcomes.add(outcome)
    # The least finished of them; 'deleted' only when all are.
    unfinished = (
        recording_deletion.NOT_ASKED,
        recording_deletion.NOT_FOUND,
        recording_deletion.WAITING,
    )
    return DeleteTalkResponse(
        recording=next(
            (o for o in unfinished if o in outcomes), recording_deletion.DELETED
        )
    )


@router.get(
    "/me/recording-deletions", tags=["talks"], response_model=RecordingDeletionsResponse
)
async def recording_deletions(client_request: Request):
    """Recordings of calls you deleted that MeetingBaas hasn't confirmed
    deleting yet."""
    from core import recording_deletion

    return await recording_deletion.pending_for(*_me(client_request))


async def _claim(talk: Talk, account_id: str) -> None:
    """Keep a talk on the invited partner's account, so they find it again on
    any device. One account per talk, and never the creator's own."""
    from core.talk_store import update_talk

    if account_id == talk.owner_account_id:
        raise HTTPException(status_code=400, detail="You started this call")
    if talk.invitee_account_id and talk.invitee_account_id != account_id:
        raise HTTPException(
            status_code=409, detail="Someone else already keeps this call on their account"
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
        raise HTTPException(status_code=404, detail="Call not found")
    _role_for(talk, body.invite_token or "", client_request)
    _session_id, account_id = _me(client_request)
    if not account_id:
        raise HTTPException(status_code=401, detail="Sign in first")
    if _role_of(talk, *_me(client_request)) == "creator":
        raise HTTPException(status_code=400, detail="You started this call")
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
        raise HTTPException(status_code=404, detail="Call not found")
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

    Only a summary made from what was said counts: one that states facts only,
    or was written without hearing the call, has nothing anyone agreed to."""
    from core.talk_store import get_summary_async, update_talk

    if talk.follow_ups_seeded or talk.status != TalkStatus.ENDED:
        return talk
    summary = await get_summary_async(talk.id)
    if not summary or summary.fallback or summary.unheard:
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
    # Keep what is already here: the WhatsApp chat thread and anything either
    # person wrote down.
    talk.follow_ups = items + talk.follow_ups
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
        raise HTTPException(status_code=404, detail="Call not found")
    role = _role_for(talk, invite_token, client_request)
    talk = await _seed_follow_ups(talk)
    return await _follow_up_list(talk, role)


async def _follow_up_list(talk: Talk, role: str) -> FollowUpListResponse:
    from core.notify import email_configured

    untouched = await unheard_follow_ups(talk)

    return FollowUpListResponse(
        talk_id=talk.id,
        ready=talk.follow_ups_seeded,
        words_kept=talk.recording is not None,
        follow_ups=[
            f.model_copy(update={"unheard": True}) if f.id in untouched else f
            for f in talk.follow_ups
        ],
        role=role,
        unread=_unread_for(talk, role),
        email_notices=bool(talk.notify_emails.get(role)),
        email_available=email_configured(),
    )


MAX_ADDED_FOLLOW_UPS = 20


@router.post(
    "/talks/{talk_id}/follow-ups",
    tags=["talks"],
    response_model=FollowUp,
    responses={
        400: {"description": "Nothing to add, or the list is full"},
        403: {"description": "Not the talk's creator or invited partner"},
        404: {"description": "Talk not found"},
        409: {"description": "The talk hasn't ended"},
    },
)
async def add_follow_up(
    talk_id: str, body: FollowUpAddRequest, client_request: Request
):
    """Either person writes down something they agreed, once the talk has
    ended. It says who wrote it, and both see it."""
    from core.talk_store import get_talk_async, update_talk

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Call not found")
    role = _role_for(talk, body.invite_token, client_request)
    if talk.status != TalkStatus.ENDED:
        raise HTTPException(status_code=409, detail="This call hasn't ended yet")
    title = body.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Write what you agreed")
    _limit(client_request, "follow_ups_added", 60, "Too many additions. Try again later.")
    talk = await _seed_follow_ups(talk)
    if sum(1 for f in talk.follow_ups if f.added_by) >= MAX_ADDED_FOLLOW_UPS:
        raise HTTPException(status_code=400, detail="This call's list is full")
    item = FollowUp(
        id=f"h{uuid.uuid4().hex[:8]}", kind="agreement", title=title, added_by=role
    )
    talk.follow_ups.append(item)
    update_talk(talk.id, talk)
    return item


@router.delete(
    "/talks/{talk_id}/follow-ups/{follow_up_id}",
    tags=["talks"],
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        403: {"description": "Not the talk's creator or invited partner"},
        404: {"description": "Talk or summary item not found"},
    },
)
async def remove_summary_item(
    talk_id: str,
    follow_up_id: str,
    client_request: Request,
    invite_token: Optional[str] = None,
):
    """Either person takes out an agreement or action item that the summary
    got wrong. It goes from the list and from the summary, for both, along
    with its notes and done mark. What either of them added as an item of
    their own stays."""
    from core.talk_store import (
        get_summary_async,
        get_talk_async,
        store_summary,
        update_talk,
    )

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Call not found")
    _role_for(talk, invite_token, client_request)
    item = next(
        (
            f
            for f in talk.follow_ups
            if f.id == follow_up_id and not f.added_by and f.kind != "whatsapp"
        ),
        None,
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    talk.follow_ups.remove(item)
    update_talk(talk.id, talk)
    summary = await get_summary_async(talk.id)
    if summary:
        if item.kind == "agreement":
            kept = [
                a
                for a in summary.key_agreements
                if (a.get("title") or a.get("description") or "Agreement")[:200]
                != item.title
            ]
            summary = summary.model_copy(
                update={"key_agreements": kept, "agreements_unsure": True}
            )
        else:
            kept = [t for t in summary.action_items if t[:200] != item.title]
            summary = summary.model_copy(update={"action_items": kept})
        store_summary(talk.id, summary)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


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
        raise HTTPException(status_code=404, detail="Call not found")
    role = _role_for(talk, body.invite_token, client_request)
    talk.follow_ups_seen[role] = datetime.utcnow().isoformat()
    update_talk(talk.id, talk)
    return await _follow_up_list(talk, role)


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
        raise HTTPException(status_code=404, detail="Call not found")
    role = _role_for(talk, body.invite_token, client_request)
    email = (body.email or "").strip()
    _limit(client_request, "note_emails", 10, "Too many changes to email notices. Try again later.")
    if email:
        talk.notify_emails[role] = email
    else:
        talk.notify_emails.pop(role, None)
    update_talk(talk.id, talk)
    return NotifyResponse(talk_id=talk.id, role=role, email_notices=bool(email))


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
        from_name = creator.name if creator else UNNAMED
    else:
        invitee = next((p for p in talk.participants if p.role == "invitee"), None)
        yours = await _renamed_calls(talk.owner_session_id, talk.owner_account_id)
        from_name = yours.get(talk.id) or (
            invitee.name if invitee else talk.partner_name
        )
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
        raise HTTPException(status_code=404, detail="Call not found")
    role = _role_for(talk, body.invite_token, client_request)
    text = (body.text or "").strip() or None
    if not text and not body.status:
        raise HTTPException(status_code=400, detail="Add a note or a status")
    from core.rate_limit import enforce

    # By call, not by browser: a note can go on to the pair's WhatsApp chat.
    # Each person has their own, so one can't use up the other's. No more than
    # that chat takes from one person, so a note past it is refused here, not
    # kept and quietly left out of the chat.
    enforce(
        "follow_up",
        [("talk", f"{talk.id}:{role}")],
        default_per_hour=30,
        message="That's a lot of notes in an hour. Try again later.",
    )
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
        raise HTTPException(status_code=404, detail="Call not found")
    if _role_of(parent, owner_session_id, account_id) != "creator":
        raise HTTPException(
            status_code=403, detail="Only the person who started that call can set up the next one"
        )
    asked = next((r for r in parent.talk_requests if r.id == request.from_request_id), None)
    if not asked:
        raise HTTPException(status_code=404, detail="Request not found")
    if asked.status != "accepted":
        raise HTTPException(status_code=409, detail="That request isn't accepted, or already has a call")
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
        raise HTTPException(status_code=404, detail="Call not found")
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
        raise HTTPException(status_code=404, detail="Call not found")
    role = _role_for(talk, body.invite_token, client_request)
    if talk.status != TalkStatus.ENDED:
        raise HTTPException(status_code=409, detail="Ask for the next call once this one has ended")
    if any(r.from_role == role and r.status == "open" for r in talk.talk_requests):
        raise HTTPException(status_code=409, detail="You already have a request waiting for an answer")
    goal = body.goal.strip()
    if not goal:
        raise HTTPException(status_code=400, detail="Say what you'd like to talk about")
    times = [_parse_time(t) for t in body.times if t and t.strip()]
    if len(times) > MAX_TALK_REQUEST_TIMES:
        raise HTTPException(status_code=400, detail="Suggest up to three times")
    _limit(client_request, "talk_requests", 10, "Too many call requests. Try again later.")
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
        raise HTTPException(status_code=404, detail="Call not found")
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
