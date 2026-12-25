"""Talk service for Diadi facilitation talks.

Handles talk lifecycle, state transitions, and business logic.
"""

import asyncio
import hmac
import json
from collections import Counter
from contextlib import contextmanager
import secrets
import re
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, List, Optional

from loguru import logger

from app.diadi_models import (
    FacilitatorActivity,
    FacilitatorConfig,
    Participant,
    Platform,
    RecordingChoice,
    Talk,
    TalkStatus,
)
from core import (
    call_summary,
    kept_transcripts,
    recording_choice,
    recording_deletion,
    referee,
    step_in as step_in_choice,
)
from core.recording_notice import RECORDING_NOTICE, forget as forget_people
from core.talk_store import (
    close_event_connections,
    opening_order,
    create_talk as store_create_talk,
    get_talk as store_get_talk,
    get_talk_async as store_get_talk_async,
    get_talk_by_invite_token as store_get_talk_by_token,
    get_summary,
    list_talks as store_list_talks,
    get_balance_snapshot,
    get_balance_tracker,
    get_intervention_history,
    TALK_PAUSED_BY,
    TALK_RESUME_ASKS,
    pause_talk_timer,
    resume_talk_timer,
    store_balance_metrics,
    start_balance_tracker,
    start_intervention_engine,
    start_talk_timer,
    stop_balance_tracker,
    stop_intervention_engine,
    stop_talk_timer,
    update_talk as store_update_talk,
)

ALLOWED_DURATIONS = {15, 30, 45, 60}
MEET_URL_PATTERN = re.compile(r"^https://meet\.google\.com/[a-z0-9-]+(?:\?.*)?$", re.IGNORECASE)
# The bot only goes where the platform says: a link to any other site would
# send a paid bot (and the pair's voices) somewhere else.
ZOOM_URL_PATTERN = re.compile(
    r"^https://(?:[a-z0-9-]+\.)*zoom\.(?:us|com)/\S+$", re.IGNORECASE
)
TEAMS_URL_PATTERN = re.compile(
    r"^https://(?:teams\.microsoft\.com|teams\.live\.com)/\S+$", re.IGNORECASE
)
MAX_MEETING_URL_LENGTH = 2000

# The facilitator speaks only when someone calls on it or when the intervention
# policy (core/intervention_engine.py) has it speak, never on every turn. These
# work alongside the name the meeting shows. A bare "facilitator" or "mediator"
# is left out: people say those about the facilitator, not to it.
FACILITATOR_WAKE_PHRASES = ["Diadi", "Dyadi", "hey facilitator"]
RECORDING_NOT_AGREED = (
    "Both of you have to agree that the call is recorded and transcribed "
    "before it can start"
)
RECORDING_CHANGED = (
    "What this call records has changed, or this page is old. Reload it, read "
    "what's kept and agree again"
)
ALREADY_STARTING = "This call is already starting. Give it a moment"
# Calls being started: no second start, and their recording choice can no
# longer change.
_STARTING: set = set()
BEING_DELETED = "This call is being deleted"
ALREADY_ANSWERED = "This invite can't be answered any more: the call was started or cancelled"
# How many requests are deleting each call: none of those may start, or a bot
# would join a call that is gone.
_DELETING: Dict[str, int] = {}


def is_starting(talk_id: str) -> bool:
    return talk_id in _STARTING


def starting_besides(talk_id: str) -> int:
    """How many other calls are being started."""
    return len(_STARTING - {talk_id})


def live_bots() -> set:
    """The client ids of the bots running in this process, whatever their
    calls' statuses say."""
    from core.connection import PIPECAT_PROCESSES

    return {
        client_id
        for client_id, process in PIPECAT_PROCESSES.items()
        if process and process.poll() is None
    }


def has_live_bot(talk: Talk) -> bool:
    return bool(talk.client_id) and talk.client_id in live_bots()


@contextmanager
def deleting(*talk_ids: str) -> Iterator[None]:
    """Keep these calls from starting while they are deleted. Check
    is_starting first, with no await in between."""
    for talk_id in talk_ids:
        _DELETING[talk_id] = _DELETING.get(talk_id, 0) + 1
    try:
        yield
    finally:
        for talk_id in talk_ids:
            _DELETING[talk_id] -= 1
            if not _DELETING[talk_id]:
                del _DELETING[talk_id]
# How every Diadi call opens: who it is, and that it is an AI. The invite says
# so too, and a voice that doesn't sounds evasive.
GREETING = "Hi, I'm Diadi, an AI."
HOW_TO_CALL_ON_IT = "Say my name if you want me."
# Said instead of what they agreed, on a call set up before they were asked.
STAYS_QUIET = "I'll stay quiet unless you need me."


# A call still "running" after this long was left open, so how long it really
# ran isn't known.
MAX_KNOWN_CALL_MINUTES = 240


def _minutes_run(first_heard_at: Optional[datetime]) -> Optional[int]:
    """How long the call ran, from the first words heard to now, or None if
    unknown. Not from talk.started_at: that is when the bot was asked for, and
    it may never have been let in."""
    if not first_heard_at:
        return None
    started = first_heard_at.replace(tzinfo=timezone.utc)  # the tracker's UTC
    minutes = round((datetime.now(timezone.utc) - started).total_seconds() / 60)
    return minutes if 0 <= minutes <= MAX_KNOWN_CALL_MINUTES else None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def opening_message(
    notice: str,
    activity: Any,
    order: List[str],
    kind: str = referee.DISAGREEMENT,
    goal: str = "",
    step_in: Optional[set] = None,
    both_answered: bool = True,
) -> str:
    """What the facilitator says when it joins: a few short sentences.

    Who it is, what the two people agreed it may step in for, how to call on
    it, the recording notice, then one question to start. ``step_in`` is what
    both picked (core/step_in.py); None for a call set up before they were
    asked, where ``activity`` says whether it leads. Leading, the first person
    is asked the kind of call's question and the engine's opening round asks
    the second; otherwise one person is simply asked to begin. No ground
    rules: those come only if someone is hostile (core/referee.py).
    """
    if step_in is None:
        leads = (
            getattr(activity, "value", activity)
            != FacilitatorActivity.BACKGROUND.value
        )
        agreed = "" if leads else STAYS_QUIET
    else:
        leads = step_in_choice.LEAD in step_in
        agreed = step_in_choice.agreement_sentence(step_in, both_answered)
    first = (order + [""])[0]
    if leads:
        begin = referee.opening_lines(*(order + ["", ""])[:2], kind, goal)["first"]
    elif step_in is None:
        begin = ""
    else:
        begin = f"{first}, do you want to start?" if first else "Who'd like to start?"
    said = (GREETING, agreed, HOW_TO_CALL_ON_IT, notice.strip(), begin)
    return " ".join(part for part in said if part)


# The longest entry_message MeetingBaas's spec allows (openapi-v2.json).
CHAT_MESSAGE_LIMIT = 500


def joining_chat_message(greeting: str, notice: str) -> str:
    """What is posted in the meeting chat: who it is, the recording notice and
    how to call on it, without the question, so that it fits."""
    message = f"{greeting.rstrip()} {notice} {HOW_TO_CALL_ON_IT}"
    if len(message) > CHAT_MESSAGE_LIMIT:
        message = f"{notice} {HOW_TO_CALL_ON_IT}"
    return message


class TalkService:
    """Manages talk lifecycle and state transitions."""

    def _normalize_meeting_url(self, meeting_url: Optional[str]) -> Optional[str]:
        if meeting_url is None:
            return None
        cleaned = meeting_url.strip()
        return cleaned or None

    def _validate_duration(self, duration_minutes: int) -> None:
        if duration_minutes not in ALLOWED_DURATIONS:
            raise ValueError("Duration must be one of 15, 30, 45, or 60 minutes")

    def _validate_meeting_url(
        self, platform: Platform, meeting_url: Optional[str]
    ) -> Optional[str]:
        normalized = self._normalize_meeting_url(meeting_url)

        if platform == Platform.DIADI:
            # Diadi-hosted calls have no outside link; never keep one, since
            # the partner's invite page would show it as "Open the meeting".
            return None

        if not normalized:
            raise ValueError("Meeting URL is required for external platforms")

        if len(normalized) > MAX_MEETING_URL_LENGTH:
            raise ValueError("Meeting URL is too long")
        if platform == Platform.MEET and not MEET_URL_PATTERN.match(normalized):
            raise ValueError("Meeting URL must be a valid Google Meet link")
        if platform == Platform.ZOOM and not ZOOM_URL_PATTERN.match(normalized):
            raise ValueError("Meeting URL must be a Zoom link")
        if platform == Platform.TEAMS and not TEAMS_URL_PATTERN.match(normalized):
            raise ValueError("Meeting URL must be a Microsoft Teams link")

        return normalized

    def _build_talk_state_payload(
        self,
        talk: Talk,
        ai_status: Optional[str] = None,
        facilitator_paused: Optional[bool] = None,
    ) -> Dict[str, Any]:
        paused = facilitator_paused
        if paused is None:
            paused = talk.status == TalkStatus.PAUSED

        status_value = talk.status.value
        if ai_status is None:
            if status_value == TalkStatus.ENDING.value:
                ai_status = "ending"
            elif paused:
                ai_status = "paused"
            elif status_value == TalkStatus.IN_PROGRESS.value:
                ai_status = "listening"
            else:
                ai_status = "idle"

        return {
            "status": status_value,
            "goal": talk.goal,
            "durationMinutes": talk.duration_minutes,
            "participants": [
                {
                    "id": p.id,
                    "name": p.name,
                    "role": p.role,
                    "consented": p.consented,
                }
                for p in talk.participants
            ],
            "facilitatorConfig": {
                "persona": talk.facilitator.persona.value,
                "interruptAuthority": talk.facilitator.interrupt_authority,
                "directInquiry": talk.facilitator.direct_inquiry,
                "silenceDetection": talk.facilitator.silence_detection,
                "anonymousMode": talk.facilitator.anonymous_mode,
                "sentimentAnalysis": talk.facilitator.sentiment_analysis,
                "tensionAlerts": talk.facilitator.tension_alerts,
                "dialogueEquity": talk.facilitator.dialogue_equity,
            },
            "facilitatorPaused": paused,
            "aiStatus": ai_status,
            # Who paused, and who has asked to resume: it resumes only when
            # both have (PRD 7.6, kill switch).
            "pausedBy": TALK_PAUSED_BY.get(talk.id) if paused else None,
            "resumeRequestedBy": sorted(TALK_RESUME_ASKS.get(talk.id, set())) if paused else [],
        }

    async def create_talk(
        self,
        creator_name: str,
        partner_name: str,
        goal: str,
        relationship_context: str,
        facilitator_config: Optional[FacilitatorConfig] = None,
        duration_minutes: int = 30,
        platform: Platform = Platform.MEET,
        scheduled_at: Optional[str] = None,
        meeting_url: Optional[str] = None,
        skip_consent: bool = False,
        owner_session_id: Optional[str] = None,
        recording: Optional[RecordingChoice] = None,
        step_in: Optional[List[str]] = None,
    ) -> Talk:
        """Create a new talk in pending_consent status (or ready in dev mode).

        Args:
            creator_name: Name of the talk creator.
            partner_name: Name of the invited partner.
            goal: The talk goal (max 200 chars).
            relationship_context: Context about the relationship.
            facilitator_config: Optional facilitator configuration.
            duration_minutes: Talk duration in minutes.
            platform: Meeting platform to use.
            scheduled_at: Optional scheduled time (ISO format).
            meeting_url: Optional meeting URL for external platforms.
            skip_consent: Skip partner consent for testing (creates talk in ready status).
            step_in: When the creator lets Diadi step in without being asked
                (core/step_in.py); None until they answer. The partner answers
                for themselves when they accept.

        Returns:
            The created Talk object.
        """
        self._validate_duration(duration_minutes)
        meeting_url = self._validate_meeting_url(platform, meeting_url)

        talk_id = secrets.token_urlsafe(16)
        invite_token = secrets.token_urlsafe(32)
        creator_id = secrets.token_urlsafe(8)

        if facilitator_config is None:
            facilitator_config = FacilitatorConfig()

        # Build participants list
        participants = [
            Participant(
                id=creator_id,
                name=creator_name,
                role="creator",
                consented=True,  # Creator implicitly consents
                # No answer stays no answer: it is never taken as the defaults.
                step_in=step_in_choice.clean(step_in),
            )
        ]

        # If skip_consent, add a test partner and set status to READY
        if skip_consent:
            partner_id = secrets.token_urlsafe(8)
            participants.append(
                Participant(
                    id=partner_id,
                    name=partner_name,
                    role="invitee",
                    consented=True,  # Test partner auto-consents
                    # and answers as the creator did.
                    step_in=step_in_choice.clean(step_in),
                )
            )
            for person in participants:
                person.recording_agreed_at = _now()
                if recording:
                    person.recording_agreed_to = recording_choice.key(recording)
            initial_status = TalkStatus.READY
            logger.info(f"Skipping consent for talk {talk_id} (dev mode)")
        else:
            initial_status = TalkStatus.PENDING_CONSENT

        talk = Talk(
            id=talk_id,
            title=f"Call with {partner_name}",
            goal=goal,
            relationship_context=relationship_context,
            partner_name=partner_name,
            platform=platform,
            meeting_url=meeting_url,
            duration_minutes=duration_minutes,
            scheduled_at=scheduled_at,
            status=initial_status,
            participants=participants,
            facilitator=facilitator_config,
            created_at=datetime.utcnow().isoformat(),
            invite_token=invite_token,
            owner_session_id=owner_session_id,
            recording=recording,
            asks_step_in=True,
        )

        store_create_talk(talk)
        logger.info(f"Created talk {talk_id}")

        return talk

    def get_talk(self, talk_id: str) -> Optional[Talk]:
        """Retrieve a talk by ID.

        Args:
            talk_id: The unique talk identifier.

        Returns:
            The Talk object if found, None otherwise.
        """
        return store_get_talk(talk_id)

    def get_talk_by_invite_token(self, invite_token: str) -> Optional[Talk]:
        """Retrieve a talk by its invite token.

        Args:
            invite_token: The unique invite token.

        Returns:
            The Talk object if found, None otherwise.
        """
        return store_get_talk_by_token(invite_token)

    def list_talks(self, status: Optional[str] = None) -> List[Talk]:
        """List all talks, optionally filtered by status.

        Args:
            status: Optional status filter (e.g., "draft", "in_progress").

        Returns:
            List of Talk objects matching the filter.
        """
        return store_list_talks(status)

    async def record_consent(
        self,
        talk_id: str,
        invite_token: str,
        invitee_name: str,
        consented: bool,
        recording_agreed: bool = False,
        agreed_to: Optional[str] = None,
        remember: bool = False,
        step_in: Optional[List[str]] = None,
    ) -> Talk:
        """Record partner consent and transition status if both consented.

        Args:
            talk_id: The talk identifier.
            invite_token: The invite token for verification.
            invitee_name: Name of the invitee.
            consented: Whether the invitee consented.
            recording_agreed: Whether they agreed that the call is recorded and
                transcribed. Accepting needs it; declining doesn't.
            agreed_to: The key of the recording terms they read.
            remember: Whether they also chose "Remember our calls". Optional.
            step_in: When they let Diadi step in without being asked. None
                (an older page) is no answer: they have agreed to nothing.

        Returns:
            The updated Talk object.

        Raises:
            ValueError: If talk not found, invalid token, or the call has
                started or was cancelled.
        """
        talk = await store_get_talk_async(talk_id)
        if not talk:
            raise ValueError("Call not found")
        if not talk.invite_token or not hmac.compare_digest(
            str(invite_token or "").encode(), talk.invite_token.encode()
        ):
            raise ValueError("Invalid invite token")
        # An answer sets the status, so only before the call starts.
        if talk_id in _STARTING:
            raise ValueError(ALREADY_STARTING)
        if talk.status not in (TalkStatus.PENDING_CONSENT, TalkStatus.READY):
            raise ValueError(ALREADY_ANSWERED)

        if consented and not recording_agreed:
            raise ValueError(
                "To accept, you have to agree that the call is recorded and "
                "transcribed. Reload the page if you don't see where."
            )
        if consented and talk.recording:
            if agreed_to != recording_choice.key(talk.recording):
                raise ValueError(RECORDING_CHANGED)
        if consented:
            invitee_id = secrets.token_urlsafe(8)
            talk.participants.append(
                Participant(
                    id=invitee_id,
                    name=invitee_name,
                    role="invitee",
                    consented=True,
                    recording_agreed_at=_now(),
                    recording_agreed_to=agreed_to if talk.recording else None,
                    # A call set up before the choice stays as it was: the
                    # creator never answered, and that is never a yes.
                    step_in=(
                        step_in_choice.clean(step_in)
                        if step_in_choice.chosen(talk)
                        else None
                    ),
                )
            )
            if remember:
                talk.remembered_by = sorted({*talk.remembered_by, "invitee"})
            # Check if both consented
            if all(p.consented for p in talk.participants):
                talk.status = TalkStatus.READY
                logger.info(f"Talk {talk_id} is ready - both parties consented")
        else:
            # Decline is private - don't notify creator
            talk.status = TalkStatus.ARCHIVED
            logger.info(f"Talk {talk_id} archived - partner declined")

        store_update_talk(talk_id, talk)
        return talk

    async def agree_to_recording(
        self,
        talk_id: str,
        role: str,
        agreed_to: Optional[str] = None,
        remember: bool = False,
    ) -> str:
        """Note that one person agrees the call is recorded and transcribed.

        The creator does so on the call's page; the partner when accepting, or
        here if they accepted before Diadi asked. ``remember`` also turns on
        "Remember our calls" for that person's side; False changes nothing.

        Returns:
            When they agreed (the first time, if they already had).

        Raises:
            ValueError: If the talk isn't found or that person isn't in it yet.
        """
        talk = await store_get_talk_async(talk_id)
        if not talk:
            raise ValueError("Call not found")
        people = [p for p in talk.participants if p.role == role]
        if not people:
            raise ValueError("Accept the invite first")
        current = recording_choice.key(talk.recording) if talk.recording else None
        if current and agreed_to != current:
            raise ValueError(RECORDING_CHANGED)
        earlier = recording_choice.agreed(talk.recording, people[0])
        agreed_at = people[0].recording_agreed_at if earlier else _now()
        for person in people:
            if not recording_choice.agreed(talk.recording, person):
                person.recording_agreed_at = agreed_at
                person.recording_agreed_to = current
        if remember:
            talk.remembered_by = sorted({*talk.remembered_by, role})
        store_update_talk(talk_id, talk)
        logger.info(f"Talk {talk_id}: the {role} agreed to the recording")
        return agreed_at

    async def change_step_in(
        self, talk_id: str, role: str, choices: List[str]
    ) -> Talk:
        """Change one person's answer to when Diadi may step in, before the call
        starts. Only their own: Diadi uses what both picked.

        Raises:
            ValueError: If the call has started, or that person isn't in it yet.
        """
        talk = await store_get_talk_async(talk_id)
        if not talk:
            raise ValueError("Call not found")
        if not step_in_choice.chosen(talk):
            raise ValueError("This call was set up before there was a choice")
        before_start = (TalkStatus.PENDING_CONSENT, TalkStatus.READY)
        if talk_id in _STARTING or talk.status not in before_start:
            raise ValueError("This can only be changed before the call starts")
        people = [p for p in talk.participants if p.role == role]
        if not people:
            raise ValueError("Accept the invite first")
        for person in people:
            person.step_in = step_in_choice.clean(choices)
        store_update_talk(talk_id, talk)
        logger.info(f"Talk {talk_id}: the {role} changed when Diadi may step in")
        return talk

    async def change_recording(self, talk_id: str, choice: RecordingChoice) -> Talk:
        """Change what a call records, before it starts. Both people are then
        asked to agree again.

        Raises:
            ValueError: If the call has started or was set up without a choice.
        """
        talk = await store_get_talk_async(talk_id)
        if not talk:
            raise ValueError("Call not found")
        if talk.recording is None:
            raise ValueError("This call was set up before there was a choice")
        before_start = (TalkStatus.PENDING_CONSENT, TalkStatus.READY)
        if talk_id in _STARTING or talk.status not in before_start:
            raise ValueError("What's kept can only be changed before the call starts")
        if choice != talk.recording:
            talk.recording = choice
            for person in talk.participants:
                person.recording_agreed_at = None
                person.recording_agreed_to = None
            store_update_talk(talk_id, talk)
        return talk

    async def start_talk(
        self,
        talk_id: str,
        meeting_url: Optional[str],
        api_key: str,
        client_request: Any,
    ) -> Dict[str, Any]:
        """Start the talk: send the facilitator bot through the /bots launch path.

        Args:
            talk_id: The talk identifier.
            meeting_url: Optional meeting platform URL (required for external platforms).
            api_key: The MeetingBaas API key for bot creation.
            client_request: The incoming FastAPI request (used for public URLs).

        Returns:
            Dict with status and event_url (the bot's ids stay on the server).

        Raises:
            ValueError: If talk not found or not ready.
            RuntimeError: If bot creation fails.
        """
        # Each start sends a bot, so one at a time. Taken before the call is
        # read, with no await between the check and the add.
        if talk_id in _STARTING:
            raise ValueError(ALREADY_STARTING)
        if talk_id in _DELETING:
            raise ValueError(BEING_DELETED)
        _STARTING.add(talk_id)
        try:
            talk = await store_get_talk_async(talk_id)
            if not talk:
                raise ValueError("Call not found")
            if talk.status != TalkStatus.READY:
                raise ValueError(
                    f"Call not ready to start (current status: {talk.status.value})"
                )
            if talk.platform == Platform.DIADI:
                raise ValueError("Diadi platform is coming soon")
            if not all(
                recording_choice.agreed(talk.recording, p) for p in talk.participants
            ):
                raise ValueError(RECORDING_NOT_AGREED)

            meeting_url = meeting_url or talk.meeting_url
            meeting_url = self._validate_meeting_url(talk.platform, meeting_url)
            return await self._send_bot(talk, meeting_url, api_key, client_request)
        finally:
            _STARTING.discard(talk_id)

    async def _send_bot(
        self, talk: Talk, meeting_url: Optional[str], api_key: str, client_request: Any
    ) -> Dict[str, Any]:
        """start_talk, once the call may start."""
        talk_id = talk.id
        choice = talk.recording

        # Imported here to avoid a circular import (app.routes imports models).
        from fastapi.responses import JSONResponse

        from app.models import BotRequest
        from app.routes import _live_client_id, launch_bot
        from config.cartesia_voices import CHOICES
        from config.persona_utils import persona_manager

        # Facilitator persona, with the same fallbacks the fork used.
        persona_name = talk.facilitator.persona.value
        for candidate in (persona_name, "neutral_mediator", "baas_onboarder"):
            if candidate in persona_manager.personas:
                if candidate != persona_name:
                    logger.warning(
                        f"Persona '{persona_name}' not found, falling back to {candidate}"
                    )
                persona_name = candidate
                break
        logger.info(f"Using persona '{persona_name}' for talk {talk_id}")

        # Someone who came straight from the meeting link hasn't been told it is
        # recorded. This is said aloud, and MeetingBaas posts it in the chat.
        # A call with a recording choice posts a shorter version; an earlier one
        # posts what it says, as it always did. Every facilitator opens the
        # same short way; the persona's own greeting isn't used on a call.
        chat_message = (
            joining_chat_message(GREETING, recording_choice.notice(choice))
            if choice
            else None
        )
        kind = talk.facilitator.kind.value
        notice = recording_choice.notice(choice) if choice else RECORDING_NOTICE
        entry_message = opening_message(
            notice,
            talk.facilitator.activity,
            opening_order(talk),
            kind=kind,
            goal=talk.goal,
            step_in=step_in_choice.agreed(talk),
            both_answered=step_in_choice.both_answered(talk),
        )

        # Shared text files (chat exports, notes both people added) are
        # background for the facilitator. Private preparation never is.
        from app.diadi_prep_routes import shared_text_sources

        shared_sources = await shared_text_sources(talk_id)

        bot_request = BotRequest(
            meeting_url=meeting_url,
            personas=[persona_name],
            entry_message=entry_message,
            prompt_data_sources=shared_sources or None,
            prompt_data_token_limit=6000,
            extra={
                "talk_id": talk_id,
                "goal": talk.goal,
                "facilitator_persona": persona_name,
            },
            enable_tools=False,  # no weather/time tools in a facilitated talk
            # Also turns off the bot's own prompts to fill a silence.
            respond_mode="mentioned",
            wake_phrases=FACILITATOR_WAKE_PHRASES,
            # Says in the meeting that it records; "Diadi" still calls on it.
            bot_name=recording_choice.bot_name(choice) if choice else "",
        )
        # What both had agreed to as the bot goes is what counts for the summary.
        summary = recording_choice.summary_allowed(talk)
        # The talk's state lives in this process, so the bot must too.
        result = await launch_bot(
            bot_request,
            client_request,
            api_key=api_key,
            allow_forward=False,
            # The goal is what both people agreed to talk about; the bot uses
            # it to tell whether the talk has drifted (scripts/diadi_goal.py).
            # The guide is what it answers by when called on, for this kind.
            persona_extras={
                "diadi_talk_id": talk_id,
                "diadi_goal": talk.goal or "",
                "diadi_guide": referee.guide_for(kind),
                # Said again if the greeting is talked over before it is heard.
                "diadi_notice": notice,
            },
            # The voice chosen for this call; none keeps the persona's own.
            voice_id=CHOICES[talk.facilitator.voice.value]
            if talk.facilitator.voice
            else None,
            recording_mode=recording_choice.recording_mode(choice) if choice else None,
            chat_message=chat_message,
            silence_timeout=referee.BREAK_WAIT_SECS,
        )
        if isinstance(result, JSONResponse):
            try:
                body = json.loads(result.body)
                message = body.get("message") or "Failed to create MeetingBaas bot"
            except Exception:
                message = "Failed to create MeetingBaas bot"
            raise RuntimeError(message)

        meetingbaas_bot_id = result.bot_id
        # Only the deployment that made a bot may delete its recording.
        await recording_deletion.note_made(meetingbaas_bot_id)
        client_id = _live_client_id(meetingbaas_bot_id)
        logger.info(
            f"Talk {talk_id}: MeetingBaas bot {meetingbaas_bot_id}, client {client_id}"
        )

        # Update talk state
        talk.status = TalkStatus.IN_PROGRESS
        talk.started_at = talk.started_at or datetime.now(timezone.utc).isoformat()
        talk.meeting_url = meeting_url
        talk.bot_id = meetingbaas_bot_id
        talk.client_id = client_id

        store_update_talk(talk_id, talk)
        logger.info(f"Talk {talk_id} started successfully")
        if choice:
            # Both were promised this, so a busy database gets more than one try.
            for wait in (0.2, 1.0, None):
                try:
                    await kept_transcripts.keep(
                        talk_id, meetingbaas_bot_id, choice, summary
                    )
                    break
                except Exception as e:
                    if wait is None:
                        logger.error(
                            f"Talk {talk_id}: its recording won't be copied or "
                            f"deleted by itself: {type(e).__name__}"
                        )
                    else:
                        await asyncio.sleep(wait)

        forget_people(talk_id)
        # Start time tracking and broadcast initial state
        start_talk_timer(talk_id, talk.duration_minutes)
        start_balance_tracker(talk)
        start_intervention_engine(talk)
        try:
            from core.talk_store import broadcast_talk_event

            await broadcast_talk_event(
                talk_id,
                "session_state",
                self._build_talk_state_payload(talk),
            )
        except Exception as e:
            logger.warning(f"Failed to broadcast talk start state: {e}")

        return {
            "status": talk.status,
            "event_url": f"/talks/{talk_id}/events",
        }

    async def end_talk(
        self, talk_id: str, api_key: str, *, bot_already_gone: bool = False
    ) -> Dict[str, Any]:
        """End the talk, cleanup resources, generate summary.

        This method handles the full talk end lifecycle following the proven
        cleanup order from leave_bot():
        1. Idempotency check (return early if already ended/ending)
        2. Set transitional ENDING status and broadcast
        3. Capture metrics while trackers are still active
        4. Call MeetingBaas API to make bot leave
        5. Mark router as closing to prevent further messages
        6. Close WebSocket connections gracefully
        7. Wait grace period for messages to flush (0.5s)
        8. Terminate Pipecat process
        9. Clean up in-memory state
        10. Stop timers and trackers
        11. Update talk status to ENDED
        12. Broadcast final session_state event
        13. Generate summary

        Args:
            talk_id: The talk identifier.
            api_key: The MeetingBaas API key for bot removal.
            bot_already_gone: The bot is already out of the meeting (MeetingBaas
                reported the call over), so don't ask MeetingBaas to remove it.

        Returns:
            Dict with status and summary_available flag.

        Raises:
            ValueError: If talk not found or not in a state that can be ended.
        """
        talk = await store_get_talk_async(talk_id)
        if not talk:
            raise ValueError("Call not found")

        # Idempotency: If already ended, return cached result
        live = has_live_bot(talk)
        if talk.status == TalkStatus.ENDED and not live:
            logger.info(f"Talk {talk_id} already ended, returning cached result")
            return {
                "status": talk.status,
                "summary_available": get_summary(talk_id) is not None,
            }

        # Idempotency: If already ending, return current status
        if talk.status == TalkStatus.ENDING:
            logger.warning(f"Talk {talk_id} is already ending")
            return {
                "status": talk.status,
                "summary_available": False,
            }

        # Talk can be ended from in_progress or paused states, and from any
        # other while its bot is still running
        if talk.status not in [TalkStatus.IN_PROGRESS, TalkStatus.PAUSED] and not live:
            raise ValueError(
                f"Call cannot be ended (current status: {talk.status.value})"
            )

        # Import dependencies here to avoid circular imports
        from core.connection import MEETING_DETAILS, PIPECAT_PROCESSES, registry
        from core.process import terminate_process_gracefully
        from core.router import router as message_router
        from core.talk_store import broadcast_talk_event
        from scripts.meetingbaas_api import leave_meeting_bot

        from core.lifecycle import STOPPING_BOTS

        client_id = talk.client_id
        bot_id = talk.bot_id

        # The child exits once its socket closes below; tell the process
        # watcher that exit is expected.
        if client_id:
            STOPPING_BOTS.add(client_id)

        # =====================================================================
        # STEP 1: Set transitional ENDING status and broadcast
        # =====================================================================
        talk.status = TalkStatus.ENDING
        store_update_talk(talk_id, talk)
        logger.info(f"Talk {talk_id} transitioning to ending status")

        try:
            await broadcast_talk_event(
                talk_id,
                "session_state",
                {
                    **self._build_talk_state_payload(
                        talk, ai_status="ending", facilitator_paused=True
                    ),
                },
            )
        except Exception as e:
            logger.warning(f"Failed to broadcast ending state: {e}")

        # =====================================================================
        # STEP 2: Capture metrics BEFORE cleanup (while trackers still active)
        # =====================================================================
        intervention_history = get_intervention_history(talk_id)

        balance_metrics = None
        duration_minutes = None
        balance_snapshot = get_balance_snapshot(talk_id)
        tracker = get_balance_tracker(talk_id)
        # With no talk time the tracker still reports 50/50, and nothing shows
        # that a call took place.
        measured = tracker is not None and any(
            tracker.get_current_speaking_time(p.id) > 0 for p in talk.participants
        )
        if measured and balance_snapshot.get("status") != "waiting_for_speakers":
            duration_minutes = _minutes_run(tracker.first_heard_at)
            balance_metrics = {
                "participant_a": {
                    "id": balance_snapshot["participantA"]["id"],
                    "name": balance_snapshot["participantA"]["name"],
                    "percentage": balance_snapshot["participantA"]["percentage"],
                },
                "participant_b": {
                    "id": balance_snapshot["participantB"]["id"],
                    "name": balance_snapshot["participantB"]["name"],
                    "percentage": balance_snapshot["participantB"]["percentage"],
                },
                "status": balance_snapshot["status"],
            }
            store_balance_metrics(talk_id, balance_metrics)

        # Keep what relationship health needs on the talk itself, since the
        # engines and trackers are gone once the talk ends.
        talk.intervention_counts = dict(
            Counter(
                str(entry["type"])
                for entry in (intervention_history or [])
                if entry.get("type")
            )
        )
        if balance_metrics:
            talk.balance_status = balance_metrics["status"]

        # =====================================================================
        # STEP 3: Call MeetingBaas API to make the bot leave FIRST
        # =====================================================================
        # A database copied from another deployment holds that one's running
        # calls: they end here, and their bots stay where they are.
        if bot_id and not bot_already_gone and await recording_deletion.made_elsewhere(
            bot_id
        ):
            logger.warning(f"Bot {bot_id} belongs to another deployment: not removed")
        elif bot_id and not bot_already_gone:
            try:
                result = leave_meeting_bot(bot_id=bot_id, api_key=api_key)
                if result:
                    logger.info(f"Bot {bot_id} successfully left the meeting")
                else:
                    logger.warning(f"Failed to remove bot {bot_id} from meeting")
            except Exception as e:
                logger.error(f"Error calling leave_meeting_bot: {e}")

        # =====================================================================
        # STEP 4: Mark router as closing BEFORE disconnecting WebSockets
        # =====================================================================
        if client_id:
            message_router.mark_closing(client_id)
            logger.debug(f"Marked client {client_id} as closing")

        # =====================================================================
        # STEP 5: Close WebSocket connections gracefully
        # =====================================================================
        if client_id:
            # Close Pipecat WebSocket first
            if client_id in registry.pipecat_connections:
                try:
                    await registry.disconnect(client_id, is_pipecat=True)
                    logger.info(f"Closed Pipecat WebSocket for talk {talk_id}")
                except Exception as e:
                    logger.error(f"Error closing Pipecat WebSocket: {e}")

            # Then close the MeetingBaas audio WebSocket
            if registry.get_client(client_id):
                try:
                    await registry.disconnect(client_id)
                    logger.info(f"Closed client WebSocket for talk {talk_id}")
                except Exception as e:
                    logger.error(f"Error closing client WebSocket: {e}")

        # =====================================================================
        # STEP 6: CRITICAL - Wait grace period for messages to flush
        # =====================================================================
        await asyncio.sleep(0.5)
        logger.debug(f"Grace period complete for talk {talk_id}")

        # =====================================================================
        # STEP 7: Terminate Pipecat process AFTER WebSockets are closed
        # =====================================================================
        if client_id and client_id in PIPECAT_PROCESSES:
            process = PIPECAT_PROCESSES[client_id]
            if process and process.poll() is None:  # Process is still running
                try:
                    if terminate_process_gracefully(process, timeout=3.0):
                        logger.info(
                            f"Gracefully terminated Pipecat process for talk {talk_id}"
                        )
                    else:
                        logger.warning(
                            f"Had to forcefully kill Pipecat process for talk {talk_id}"
                        )
                except Exception as e:
                    logger.error(f"Error terminating Pipecat process: {e}")

            # Remove from process tracking
            PIPECAT_PROCESSES.pop(client_id, None)
        if client_id:
            STOPPING_BOTS.discard(client_id)

        # =====================================================================
        # STEP 8: Clean up in-memory state
        # =====================================================================
        if client_id and client_id in MEETING_DETAILS:
            MEETING_DETAILS.pop(client_id, None)
            logger.info(f"Cleaned up meeting details for talk {talk_id}")

        # =====================================================================
        # STEP 9: Stop time tracking and runtime engines
        # =====================================================================
        stop_talk_timer(talk_id)
        stop_intervention_engine(talk_id)
        stop_balance_tracker(talk_id)
        forget_people(talk_id)

        # =====================================================================
        # STEP 10: Update talk status to ENDED
        # =====================================================================
        talk.status = TalkStatus.ENDED
        store_update_talk(talk_id, talk)
        logger.info(f"Talk {talk_id} ended successfully")

        # =====================================================================
        # STEP 11: Broadcast final session_state event
        # =====================================================================
        try:
            await broadcast_talk_event(
                talk_id,
                "session_state",
                {
                    **self._build_talk_state_payload(
                        talk, ai_status="idle", facilitator_paused=False
                    ),
                },
            )
        except Exception as e:
            logger.warning(f"Error broadcasting talk end event: {e}")

        # Close all event WebSocket connections with code 1000 to prevent reconnection
        try:
            await close_event_connections(talk_id)
        except Exception as e:
            logger.warning(f"Error closing event connections: {e}")

        # =====================================================================
        # STEP 12: Generate summary
        # =====================================================================
        summary_available = await self._generate_summary(
            talk_id,
            balance_metrics=balance_metrics,
            intervention_history=intervention_history,
            duration_minutes=duration_minutes,
        )

        return {
            "status": talk.status,
            "summary_available": summary_available,
        }

    async def pause_facilitation(self, talk_id: str, role: Optional[str] = None) -> Talk:
        """Pause AI facilitation (kill switch).

        Immediately pauses AI interventions while keeping the talk active.
        This is the kill switch functionality that gives participants control.

        Args:
            talk_id: The talk identifier.

        Returns:
            The updated Talk object with status "paused".

        Raises:
            ValueError: If talk not found or not in progress.
        """
        talk = await store_get_talk_async(talk_id)
        if not talk:
            raise ValueError("Call not found")

        if talk.status != TalkStatus.IN_PROGRESS:
            raise ValueError("Call not in progress")

        talk.status = TalkStatus.PAUSED
        store_update_talk(talk_id, talk)
        if role:
            TALK_PAUSED_BY[talk_id] = role
        else:
            TALK_PAUSED_BY.pop(talk_id, None)
        TALK_RESUME_ASKS.pop(talk_id, None)
        logger.info(f"Paused facilitation for talk {talk_id}")

        # Notify Pipecat to stop interventions
        await self._notify_pipecat(talk.client_id, {"action": "pause"})

        pause_talk_timer(talk_id)

        # Broadcast pause event to connected clients
        from core.talk_store import broadcast_talk_event

        await broadcast_talk_event(
            talk_id,
            "session_state",
            {
                **self._build_talk_state_payload(
                    talk, ai_status="paused", facilitator_paused=True
                ),
            },
        )

        return talk

    async def resume_facilitation(self, talk_id: str, role: Optional[str] = None) -> Talk:
        """Resume AI facilitation after pause, once both people agree.

        Either person can pause at once, but the facilitator comes back only
        when both have asked (PRD 7.6: re-enable only with explicit consent
        from both). With a role, this records that person's ask and resumes
        when the other has asked too; without one (internal callers) it
        resumes at once.

        Args:
            talk_id: The talk identifier.

        Returns:
            The updated Talk object with status "in_progress".

        Raises:
            ValueError: If talk not found or not paused.
        """
        talk = await store_get_talk_async(talk_id)
        if not talk:
            raise ValueError("Call not found")

        if talk.status != TalkStatus.PAUSED:
            raise ValueError("Call not paused")

        from core.talk_store import broadcast_talk_event

        if role:
            asks = TALK_RESUME_ASKS.setdefault(talk_id, set())
            asks.add(role)
            # Everyone who agreed to the facilitator must agree to bring it
            # back. A partner who never accepted isn't asked.
            needed = {
                p.role
                for p in talk.participants
                if p.consented and p.role in ("creator", "invitee")
            } | {role}
            if not needed.issubset(asks):
                logger.info(f"Resume asked for talk {talk_id}; waiting for the other person")
                await broadcast_talk_event(
                    talk_id,
                    "session_state",
                    {**self._build_talk_state_payload(talk, ai_status="paused", facilitator_paused=True)},
                )
                return talk

        talk.status = TalkStatus.IN_PROGRESS
        store_update_talk(talk_id, talk)
        TALK_PAUSED_BY.pop(talk_id, None)
        TALK_RESUME_ASKS.pop(talk_id, None)
        logger.info(f"Resumed facilitation for talk {talk_id}")

        # Notify Pipecat to resume interventions
        await self._notify_pipecat(talk.client_id, {"action": "resume"})

        resume_talk_timer(talk_id)

        # Broadcast resume event to connected clients
        from core.talk_store import broadcast_talk_event

        await broadcast_talk_event(
            talk_id,
            "session_state",
            {
                **self._build_talk_state_payload(
                    talk, ai_status="listening", facilitator_paused=False
                ),
            },
        )

        return talk

    async def _generate_summary(
        self,
        talk_id: str,
        balance_metrics: Optional[Dict[str, Any]] = None,
        intervention_history: Optional[List[Dict[str, Any]]] = None,
        duration_minutes: Optional[int] = None,
    ) -> bool:
        """Store the post-talk summary.

        Args:
            talk_id: The talk identifier.
            balance_metrics: Optional talk balance metrics to include.
            intervention_history: Optional intervention history to include.
            duration_minutes: How long the call ran, or None if unknown.

        Returns:
            True if summary was generated and stored, False otherwise.
        """
        talk = await store_get_talk_async(talk_id)
        if not talk:
            logger.warning(f"Cannot generate summary: talk {talk_id} not found")
            return False

        # Import summary service here to avoid circular imports
        from app.services.summary_service import summary_service
        from core.talk_store import store_summary

        try:
            # Prepare participants data
            # In Anonymous Mode the summary model never sees names.
            from core.talk_store import display_names

            names = display_names(talk)
            participants = [
                {"id": p.id, "name": names.get(p.id, p.name), "role": p.role}
                for p in talk.participants
            ]

            # The facts first. When both agreed, the summary from the kept
            # transcript replaces them later (core/call_summary.py).
            # Generate summary via SummaryService
            summary = await summary_service.generate_summary(
                talk_id=talk_id,
                goal=talk.goal,
                duration_minutes=duration_minutes,
                participants=participants,
                balance_metrics=balance_metrics,
                intervention_history=intervention_history,
            )

            if summary:
                later = False
                try:
                    later = await call_summary.mark_due(talk)
                except Exception as e:
                    logger.warning(
                        f"Talk {talk_id}: left at its facts: {type(e).__name__}"
                    )
                # Store the summary
                store_summary(talk_id, summary)
                logger.info(f"Generated and stored summary for talk {talk_id}")
                from app.services import whatsapp_service

                # Otherwise it is told once the summary is settled.
                if not later:
                    await whatsapp_service.safely(
                        whatsapp_service.on_summary_ready(talk)
                    )
                return True
            else:
                logger.warning(
                    f"Summary generation returned None for talk {talk_id}"
                )
                return False

        except Exception as e:
            logger.error(f"Error generating summary for talk {talk_id}: {e}")
            return False

    async def _notify_pipecat(self, client_id: Optional[str], message: dict) -> None:
        """Send a control message to Pipecat process.

        Args:
            client_id: The client ID for the Pipecat connection.
            message: The message to send.
        """
        if not client_id:
            return
        from core.connection import registry
        from datetime import datetime

        pipecat_ws = registry.get_pipecat(client_id)
        if not pipecat_ws:
            return

        payload = {
            "type": "control",
            "data": message,
            "timestamp": datetime.utcnow().isoformat(),
        }
        try:
            from protobufs import frames_pb2

            frame = frames_pb2.Frame()
            frame.text.text = json.dumps(payload)
            await pipecat_ws.send_bytes(frame.SerializeToString())
        except Exception as e:
            logger.debug(f"Failed to notify Pipecat {client_id}: {e}")


# Create global service instance
talk_service = TalkService()
