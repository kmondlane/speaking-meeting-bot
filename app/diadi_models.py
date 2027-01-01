"""Data models for Diadi talks (facilitated conversations) layered on the bot API."""

import re
from datetime import datetime
from enum import Enum
from typing import Annotated, Any, Dict, List, Literal, Optional
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    Field,
    computed_field,
    field_validator,
    model_validator,
)


# =============================================================================
# Diadi Talk Enums
# =============================================================================


class TalkStatus(str, Enum):
    """Status of a Diadi facilitation talk."""

    DRAFT = "draft"
    PENDING_CONSENT = "pending_consent"
    READY = "ready"
    IN_PROGRESS = "in_progress"
    PAUSED = "paused"
    ENDING = "ending"
    ENDED = "ended"
    ARCHIVED = "archived"


class Platform(str, Enum):
    """Meeting platform for the session."""

    ZOOM = "zoom"
    MEET = "meet"
    TEAMS = "teams"
    DIADI = "diadi"  # Future: native video


class FacilitatorPersona(str, Enum):
    """Available AI facilitator personas."""

    NEUTRAL_MEDIATOR = "neutral_mediator"
    DEEP_EMPATH = "deep_empath"
    DECISION_CATALYST = "decision_catalyst"


class InterventionType(str, Enum):
    """Types of AI interventions."""

    BALANCE = "balance"
    SILENCE = "silence"
    GOAL_DRIFT = "goal_drift"
    TIME_WARNING = "time_warning"
    ESCALATION = "escalation"
    ICEBREAKER = "icebreaker"


class InterventionModality(str, Enum):
    """How the intervention is delivered."""

    VISUAL = "visual"
    VOICE = "voice"


# =============================================================================
# Diadi Talk Models
# =============================================================================


class RecordingChoice(BaseModel):
    """What is recorded and kept for a call (core/recording_choice.py)."""

    keep: Literal["transcript", "sound", "picture"] = Field(
        default="transcript",
        description="'transcript' alone, or the transcript with the sound, or with "
        "the picture and sound",
    )
    days: Optional[Literal[7, 30, 90]] = Field(
        default=30, description="Days it is kept; null means until you delete it"
    )


class RecordingTerms(BaseModel):
    """A call's recording choice in words, for what people read and agree to."""

    key: str = Field(..., description="Sent back with an agreement")
    title: str
    facts: List[str]
    link_line: str


class Participant(BaseModel):
    """A participant in a Diadi talk."""

    id: str = Field(..., description="Unique identifier for the participant")
    name: str = Field(..., description="Display name of the participant")
    role: str = Field(
        ..., description="Role in the session: 'creator' or 'invitee'"
    )
    consented: bool = Field(
        default=False,
        description="Whether the participant has consented to AI facilitation",
    )
    recording_agreed_at: Optional[str] = Field(
        None,
        description=(
            "When they agreed that the call is recorded and transcribed (ISO8601). "
            "A call can't start until both have"
        ),
    )
    recording_agreed_to: Optional[str] = Field(
        None,
        description="The recording choice and wording version they agreed to; "
        "none on calls set up without a choice",
    )
    step_in: Optional[List[str]] = Field(
        None,
        description=(
            "When they let Diadi step in without being asked (core/step_in.py "
            "CHOICES); none until they answer, and on calls set up before the "
            "choice. Never shown to the other person"
        ),
    )


class FacilitatorActivity(str, Enum):
    """How active the facilitator is in a call."""

    LEAD = "lead"  # opens the call, asks each person, keeps turns fair
    BACKGROUND = "background"  # speaks little: hostile, tense, one-sided or a long pause


class CallKind(str, Enum):
    """What the call is for: how Diadi opens it and the guide it answers by.
    Safety and hostile remarks are handled the same in every kind."""

    CATCH_UP = "catch_up"
    DECIDE = "decide"
    DISAGREEMENT = "disagreement"


class FacilitatorVoice(str, Enum):
    """Voices to choose from (config/cartesia_voices.py CHOICES)."""

    JACQUELINE = "jacqueline"
    ALFIE = "alfie"
    MARVIN = "marvin"
    RONAN = "ronan"
    AILSA = "ailsa"
    SAIRA = "saira"


class FacilitatorConfig(BaseModel):
    """Configuration for the AI facilitator."""

    persona: FacilitatorPersona = Field(
        default=FacilitatorPersona.NEUTRAL_MEDIATOR,
        description="The facilitator persona to use",
    )
    kind: CallKind = Field(
        default=CallKind.DISAGREEMENT,
        description=(
            "What the call is for: 'catch_up', 'decide' or 'disagreement'. It sets "
            "the opening and the guide the facilitator answers by"
        ),
    )
    activity: FacilitatorActivity = Field(
        default=FacilitatorActivity.LEAD,
        description=(
            "How active the facilitator is: 'lead' opens the call, asks each "
            "person in turn and keeps turns fair; "
            "'background' speaks only when things get hostile, tense or one-sided, "
            "or now and then after a long pause"
        ),
    )
    voice: Optional[FacilitatorVoice] = Field(
        default=None,
        description="The voice it speaks with; none means the persona's own",
    )
    interrupt_authority: bool = Field(
        default=True,
        description="Facilitator may pause speakers to clarify",
    )
    direct_inquiry: bool = Field(
        default=True,
        description="Asks challenging, data-driven questions",
    )
    silence_detection: bool = Field(
        default=False,
        description=(
            "A note on screen after about 15 seconds of silence, and sometimes "
            "a spoken line after 30"
        ),
    )
    anonymous_mode: bool = Field(
        default=False,
        description=(
            "Keep names away from the AI: nudges, the balance view and the "
            "summary say Person A and Person B"
        ),
    )
    sentiment_analysis: bool = Field(
        default=True,
        description="Show the room's tone live during the talk",
    )
    tension_alerts: bool = Field(
        default=True,
        description="Offer a pause when tension stays high",
    )
    dialogue_equity: bool = Field(
        default=True,
        description="Show each person's speaking time and nudge when one dominates",
    )


StepInChoice = Literal["insults", "time", "silence", "balance", "drift", "lead"]


class StepInView(BaseModel):
    """When Diadi may step in, as one of the two people reads it. Each sees
    their own answer, never the other's; and, once the call has started and
    neither can change theirs, what both picked."""

    mine: Optional[List[StepInChoice]] = Field(
        None, description="What you picked; none until you answer"
    )
    agreed: List[StepInChoice] = Field(
        default_factory=list,
        description="What both picked; empty until the call has started",
    )
    both_answered: bool = Field(
        False, description="Whether both of you have answered for yourselves"
    )


class StepInRequest(BaseModel):
    """Your answer to "When may Diadi step in without being asked?"."""

    choices: List[StepInChoice] = Field(
        ..., max_length=6, description="What you tick; an empty list means only when called on"
    )
    invite_token: Optional[str] = Field(
        None, description="For the invited partner: their invite token"
    )


class CheckIn(BaseModel):
    """One person's answers after a talk: how heard, understood and moved
    forward they felt (1-5 each). Feeds the pair's relationship health."""

    role: str = Field(..., description="'creator' or 'invitee'")
    felt_heard: int = Field(..., ge=1, le=5, description="I felt heard")
    understood: int = Field(
        ..., ge=1, le=5, description="My partner understood what matters to me"
    )
    progress: int = Field(..., ge=1, le=5, description="We moved forward")
    created_at: str = Field(..., description="ISO8601 timestamp")


class FollowUpMessage(BaseModel):
    """A short note on an agreement or action item, seen by both people."""

    role: str = Field(..., description="'creator' or 'invitee'")
    text: Optional[str] = Field(None, max_length=500)
    status: Optional[str] = Field(
        None, description="Status this note set: 'open', 'done' or 'needs_change'"
    )
    created_at: str
    via: Optional[str] = Field(
        None, description="'whatsapp' when it was written in the pair's WhatsApp chat"
    )


class FollowUp(BaseModel):
    """An agreement or action item, from a talk's summary or written down by
    one of the two, followed up between talks. Both people see the same item
    and the same notes."""

    id: str
    kind: str = Field(
        ...,
        description="'agreement', 'action', or 'whatsapp' (the pair's WhatsApp chat, "
        "synced both ways; it has notes but no status of its own)",
    )
    title: str
    detail: Optional[str] = None
    status: str = Field("open", description="'open', 'done' or 'needs_change'")
    added_by: Optional[str] = Field(
        None,
        description="'creator' or 'invitee' when one of them wrote it down, "
        "None when it came from the summary",
    )
    messages: List[FollowUpMessage] = Field(default_factory=list)
    unheard: bool = Field(
        False,
        description="True when it came from a summary written without hearing "
        "the call and nobody has acted on it, so it isn't counted. Worked out "
        "when read, never stored",
    )


class TalkRequest(BaseModel):
    """One person asking the other for a talk, from a talk they had.

    Async messaging is best for arranging the next talk, not for working
    things out in writing (docs/diadi-async-messaging.md), so a request
    carries a goal, a few suggested times and a short note. Both people see
    the same request. Accepting it lets the talk's creator set up the next
    talk with the goal and time filled in."""

    id: str
    from_role: str = Field(..., description="'creator' or 'invitee'")
    goal: str = Field(..., max_length=200)
    note: Optional[str] = Field(None, max_length=500)
    times: List[str] = Field(
        default_factory=list, description="Suggested start times (ISO8601), up to 3"
    )
    status: str = Field(
        "open",
        description="'open', 'accepted', 'declined', 'withdrawn' or 'scheduled'",
    )
    chosen_time: Optional[str] = Field(
        None, description="The suggested time the other person accepted"
    )
    reply: Optional[str] = Field(None, max_length=500)
    next_talk_id: Optional[str] = Field(
        None, description="The talk set up from this request, once there is one"
    )
    created_at: str
    updated_at: str


class Talk(BaseModel):
    """A Diadi facilitation talk."""

    id: str = Field(..., description="Unique talk identifier")
    title: Optional[str] = Field(None, description="Optional talk title")
    goal: str = Field(..., max_length=200, description="Talk goal (max 200 chars)")
    relationship_context: str = Field(
        ..., description="Description of the relationship dynamic"
    )
    partner_name: str = Field(..., description="Name of the invited partner")
    partner_id: Optional[str] = Field(
        None,
        description=(
            "The creator's partner this talk is with. Talks with the same "
            "partner_id are the same pair, whatever name was typed. Older "
            "talks have none and are grouped by name."
        ),
    )
    platform: Platform = Field(
        default=Platform.MEET, description="Meeting platform to use"
    )
    meeting_url: Optional[str] = Field(
        None, description="URL of the external meeting"
    )
    duration_minutes: int = Field(
        default=30, description="Planned talk duration in minutes"
    )
    scheduled_at: Optional[str] = Field(
        None, description="ISO8601 timestamp for scheduled talks"
    )
    status: TalkStatus = Field(
        default=TalkStatus.DRAFT, description="Current talk status"
    )
    participants: List[Participant] = Field(
        default_factory=list, description="Talk participants"
    )
    facilitator: FacilitatorConfig = Field(
        default_factory=FacilitatorConfig, description="Facilitator configuration"
    )
    created_at: str = Field(..., description="ISO8601 timestamp of creation")
    started_at: Optional[str] = Field(
        None,
        description="When it first started. None until then, and on older talks",
    )
    invite_token: str = Field(..., description="Token for partner invitation link")
    recording: Optional[RecordingChoice] = Field(
        None,
        description="What is recorded and kept; none on calls set up before there "
        "was a choice",
    )
    recording_terms: Optional[RecordingTerms] = Field(
        None, description="Filled in when the call is read; never stored"
    )
    asks_step_in: bool = Field(
        False,
        description="Set up when each person was asked when Diadi may step in "
        "(core/step_in.py); false on calls set up before that",
    )
    step_in_view: Optional[StepInView] = Field(
        None,
        description="When Diadi may step in, for whoever reads it; none on calls "
        "set up before the choice. Never stored",
    )
    bot_id: Optional[str] = Field(
        None, description="MeetingBaas bot ID when talk is active"
    )
    client_id: Optional[str] = Field(
        None, description="Internal client ID for WebSocket routing"
    )
    owner_session_id: Optional[str] = Field(
        None, description="Anonymous user session that owns this talk"
    )
    owner_account_id: Optional[str] = Field(
        None, description="The creator's account, once they sign in (never shown by the API)"
    )
    invitee_account_id: Optional[str] = Field(
        None,
        description="The partner's account, if they signed in to keep this talk "
        "(never shown by the API)",
    )
    viewer_role: Optional[str] = Field(
        None,
        description="In a list of your talks: whether you started it ('creator') or "
        "were invited ('invitee'). Also on a call you open. Never stored.",
    )
    check_ins: List[CheckIn] = Field(
        default_factory=list, description="Post-talk check-ins, one per person"
    )
    check_ins_final: bool = Field(
        False,
        description="Both have checked in, so neither can again, even once an "
        "answer is gone with a deleted account",
    )
    intervention_counts: Dict[str, int] = Field(
        default_factory=dict,
        description="How often each kind of intervention fired, recorded at the end",
    )
    balance_status: Optional[str] = Field(
        None, description="Final talk balance status, recorded at the end"
    )
    remembered_by: List[str] = Field(
        default_factory=list,
        description="Roles that agreed Diadi may link this talk with the pair's "
        "other talks (cross-session memory is opt-in for both)",
    )
    paused_by: Optional[str] = Field(
        None,
        description="While the facilitator is paused: who paused it ('creator' or "
        "'invitee'). Live only, never stored.",
    )
    resume_requested_by: List[str] = Field(
        default_factory=list,
        description="While paused: who has asked to bring the facilitator back. It "
        "returns only when both have. Live only, never stored.",
    )
    follow_ups: List[FollowUp] = Field(
        default_factory=list,
        description="Agreements and action items from the summary, followed up",
    )
    follow_ups_seeded: bool = Field(
        False, description="Whether follow-ups were created from the summary"
    )
    follow_ups_seen: Dict[str, str] = Field(
        default_factory=dict,
        description="Role -> when they last read the follow-ups (ISO8601)",
    )
    notify_emails: Dict[str, str] = Field(
        default_factory=dict,
        description="Role -> email for new-note notices (opt-in; never shown by the API)",
    )
    notified_at: Dict[str, str] = Field(
        default_factory=dict, description="Role -> when they were last emailed"
    )
    talk_requests: List[TalkRequest] = Field(
        default_factory=list,
        description="Requests for the next talk, made from this one",
    )


class TalkBalanceMetrics(BaseModel):
    """Talk balance metrics for a talk."""

    participant_a: Dict[str, Any] = Field(
        ..., description="Metrics for participant A: {id, name, percentage}"
    )
    participant_b: Dict[str, Any] = Field(
        ..., description="Metrics for participant B: {id, name, percentage}"
    )
    status: str = Field(
        ...,
        description="Balance status: 'balanced', 'mild_imbalance', or 'severe_imbalance'",
    )


class InterventionRecord(BaseModel):
    """Record of an intervention during a talk."""

    id: str = Field(..., description="Unique intervention identifier")
    type: InterventionType = Field(..., description="Type of intervention")
    modality: InterventionModality = Field(
        ..., description="How the intervention was delivered"
    )
    message: str = Field(..., description="The intervention message")
    target_participant: Optional[str] = Field(
        None, description="ID of the targeted participant, if any"
    )
    created_at: str = Field(..., description="ISO8601 timestamp")


_OLD_STAND_IN = re.compile(r"A \d+-minute facilitated conversation took place ")


class TalkSummary(BaseModel):
    """Post-talk summary."""

    talk_id: str = Field(..., description="ID of the talk")
    duration_minutes: Optional[int] = Field(
        None, description="How long the call ran, or null if unknown"
    )
    consensus_summary: str = Field(
        ...,
        description="The summary text. Without a transcript, only known facts",
    )
    action_items: List[str] = Field(
        default_factory=list, description="List of action items"
    )
    balance: Optional[TalkBalanceMetrics] = Field(
        None, description="Final talk balance, or null if nothing measured it"
    )
    intervention_count: int = Field(
        ..., description="Number of interventions during talk"
    )
    key_agreements: List[Dict[str, str]] = Field(
        default_factory=list,
        description="Key agreements reached: [{title, description}]",
    )
    fallback: bool = Field(
        False,
        description="True when the summary states facts only (no transcript, or "
        "the AI summary failed), so an empty agreement list means 'unknown', "
        "not 'none reached'",
    )
    from_transcript: bool = Field(
        False, description="True when AI wrote this from the call's transcript"
    )
    agreements_unsure: bool = Field(
        False,
        description="True when an agreement was dropped or taken out, so an empty "
        "list means 'unknown', not 'none reached'",
    )
    writing: bool = Field(
        False,
        description="True while the summary from the transcript is still being "
        "written. Worked out when read, never stored",
    )

    @computed_field
    @property
    def unheard(self) -> bool:
        """Written without hearing the call: an older summary that says what was
        discussed or agreed though nothing that was said was read. Its
        agreements and action items count for nothing.

        Those are the ones a model wrote from the goal alone (neither facts
        only nor from a transcript), and the older stand-ins for when the model
        failed, which opened with a claim about the conversation."""
        if self.from_transcript:
            return False
        return not self.fallback or bool(_OLD_STAND_IN.match(self.consensus_summary))


# =============================================================================
# Diadi Talk Request/Response Models
# =============================================================================


class CreateTalkRequest(BaseModel):
    """Request to create a new talk."""

    goal: str = Field(..., max_length=200, description="Talk goal (max 200 chars)")
    relationship_context: str = Field(
        ..., max_length=1000, description="Description of the relationship dynamic"
    )
    partner_name: str = Field(..., max_length=100, description="Name of the invited partner")
    partner_id: Optional[str] = Field(
        None,
        max_length=64,
        description="Talk with someone you've talked with before (an id from GET /partners)",
    )
    new_partner: bool = Field(
        False,
        description=(
            "This is someone new, even if you've talked with someone of the "
            "same name before. Without it and without partner_id, a talk with "
            "a name you've used before joins that partner."
        ),
    )
    creator_name: Optional[str] = Field(
        None, max_length=100, description="Your name, as your partner will see it"
    )
    facilitator: FacilitatorConfig = Field(
        default_factory=FacilitatorConfig, description="Facilitator configuration"
    )
    duration_minutes: int = Field(default=30, description="Talk duration in minutes")
    scheduled_at: Optional[str] = Field(
        None,
        max_length=64,
        description="ISO8601 timestamp for scheduled talks, or null for immediate",
    )
    platform: Platform = Field(default=Platform.MEET, description="Meeting platform")
    meeting_url: Optional[str] = Field(
        None,
        max_length=2000,
        # Shown to the partner as a link, so only a web address.
        pattern=r"^https?://\S+$",
        description="URL for external meeting platforms (Zoom/Meet/Teams). Not required for diadi platform.",
    )
    skip_consent: bool = Field(
        default=False,
        description="Skip partner consent for testing (creates talk in ready status)",
    )
    recording: RecordingChoice = Field(
        default_factory=RecordingChoice, description="What is recorded and kept"
    )
    step_in: Optional[List[StepInChoice]] = Field(
        None,
        max_length=6,
        description="When you let Diadi step in without being asked; none means "
        "no answer yet, never the defaults",
    )
    from_talk_id: Optional[str] = Field(
        None,
        max_length=64,
        description="Set up the talk an accepted request asked for: the talk the request was made from",
    )
    from_request_id: Optional[str] = Field(
        None, max_length=64, description="With from_talk_id: the accepted request"
    )
    from_goal_id: Optional[str] = Field(
        None, max_length=64, description="A goal you kept (GET /goals, stage saved) this talk is for"
    )

    class Config:
        json_schema_extra = {
            "example": {
                "goal": "Discuss our equity split and reach agreement on fair terms",
                "relationship_context": "Co-founders, 3 years working together, high trust but recent friction",
                "partner_name": "David Miller",
                "facilitator": {
                    "persona": "neutral_mediator",
                    "interrupt_authority": True,
                    "direct_inquiry": True,
                    "silence_detection": False,
                },
                "duration_minutes": 45,
                "scheduled_at": None,
                "platform": "meet",
                "meeting_url": "https://meet.google.com/abc-defg-hij",
            }
        }


class CreateTalkResponse(BaseModel):
    """Response after creating a talk."""

    id: str = Field(..., description="Unique talk identifier")
    status: TalkStatus = Field(
        ..., description="Talk status (pending_consent or ready)"
    )
    invite_link: str = Field(..., description="Full URL for partner invitation")
    invite_token: str = Field(..., description="Token for invitation")


class ConsentRequest(BaseModel):
    """Request to record consent for a session."""

    invite_token: str = Field(..., description="Invitation token from the invite link")
    invitee_name: str = Field(..., max_length=100, description="Name of the invitee")
    consented: bool = Field(..., description="Whether the invitee consents")
    recording_agreed: bool = Field(
        False,
        description=(
            "Whether the invitee agrees that the call is recorded and "
            "transcribed. Needed to accept"
        ),
    )
    agreed_to: Optional[str] = Field(
        None,
        max_length=64,
        description="The key of the recording terms they read (recording_terms.key)",
    )
    remember: bool = Field(
        False,
        description=(
            "Whether the invitee also chose 'Remember our calls' for this call. "
            "Optional; false changes nothing"
        ),
    )
    step_in: Optional[List[StepInChoice]] = Field(
        None,
        max_length=6,
        description="When the invitee lets Diadi step in without being asked",
    )


class RecordingAgreementRequest(BaseModel):
    """You agree that this call is recorded and transcribed."""

    agreed: Literal[True] = Field(..., description="Only true can be recorded")
    invite_token: Optional[str] = Field(
        None, description="For the invited partner: their invite token"
    )
    agreed_to: Optional[str] = Field(
        None,
        max_length=64,
        description="The key of the recording terms you read (recording_terms.key)",
    )
    remember: bool = Field(
        False,
        description=(
            "Whether you also chose 'Remember our calls' for this call. "
            "Optional; false changes nothing"
        ),
    )


class TranscriptLine(BaseModel):
    speaker: str = Field(..., description="The name the meeting showed, if any")
    text: str


class TranscriptResponse(BaseModel):
    """The transcript Diadi kept of a call, for its two people."""

    status: Literal["not_offered", "waiting", "kept", "deleted", "none"] = Field(
        ..., description="'not_offered' on calls set up without a recording choice"
    )
    lines: List[TranscriptLine] = Field(default_factory=list)
    delete_on: Optional[str] = Field(
        None, description="When it is deleted; null means when the call is"
    )


class RecordingOptionsResponse(BaseModel):
    offered: bool = Field(..., description="Whether a recording choice can be made")


class RecordingAgreementResponse(BaseModel):
    """Who has agreed that the call is recorded and transcribed."""

    talk_id: str
    role: str = Field(..., description="Your role: 'creator' or 'invitee'")
    recording_agreed_at: str


class ConsentResponse(BaseModel):
    """Response after recording consent."""

    status: TalkStatus = Field(..., description="Updated talk status")
    participants: List[Participant] = Field(
        ..., description="Updated participants list"
    )


class StartTalkRequest(BaseModel):
    """Request to start a talk."""

    meeting_url: Optional[str] = Field(
        None,
        max_length=2000,
        description="URL of the meeting to join (required for external platforms)",
    )


class StartTalkResponse(BaseModel):
    """Response after starting a talk."""

    status: TalkStatus = Field(..., description="Talk status (in_progress)")
    event_url: str = Field(..., description="WebSocket URL for talk events")


class TalkEventPayload(BaseModel):
    """Payload for WebSocket talk events."""

    type: str = Field(
        ...,
        description="Event type: 'balance_update' | 'intervention' | 'session_state' | etc.",
    )
    data: Dict[str, Any] = Field(..., description="Event data payload")
    timestamp: str = Field(
        default_factory=lambda: datetime.utcnow().isoformat(),
        description="ISO8601 timestamp of the event",
    )


class PauseResumeResponse(BaseModel):
    """Response model for pause/resume actions."""

    status: TalkStatus = Field(
        ..., description="Talk status after pause/resume"
    )
    resume_requested_by: List[str] = Field(
        default_factory=list,
        description="Who has asked to resume ('creator', 'invitee'); it resumes when both have",
    )


class EndTalkResponse(BaseModel):
    """Response after ending a talk."""

    status: TalkStatus = Field(..., description="Talk status (ended)")
    summary_available: bool = Field(
        default=False, description="Whether the summary is ready"
    )


class DeleteTalkResponse(BaseModel):
    """What became of a deleted call's recording at MeetingBaas."""

    recording: Literal["deleted", "waiting", "not_found", "not_asked"] = Field(
        ...,
        description="'deleted' once MeetingBaas confirms; 'waiting' when it hasn't "
        "yet and Diadi keeps asking; 'not_found' when it has no such recording, "
        "which Diadi doesn't take as confirmed; 'not_asked' when this copy of "
        "Diadi has no record of making it, so it didn't ask",
    )


class RecordingDeletionsResponse(BaseModel):
    """Recordings of calls you deleted that MeetingBaas hasn't confirmed."""

    waiting: int = Field(..., description="Not deleted yet; Diadi keeps asking")
    not_found: int = Field(..., description="MeetingBaas can't find these")


class TalkListResponse(BaseModel):
    """Response for listing talks."""

    talks: List[Talk] = Field(..., description="List of talks")
    total: int = Field(..., description="Total number of talks")
    hasMore: bool = Field(..., description="Whether there are more talks")



# =============================================================================
# Check-ins and relationship health
# =============================================================================


class CheckInRequest(BaseModel):
    """Answers after a talk. The partner sends the invite token from their link;
    the creator is known from their session."""

    invite_token: Optional[str] = Field(
        None, description="Invite token, when the partner is checking in"
    )
    felt_heard: int = Field(..., ge=1, le=5)
    understood: int = Field(..., ge=1, le=5)
    progress: int = Field(..., ge=1, le=5)


class CheckInResponse(BaseModel):
    talk_id: str
    role: str
    check_ins_recorded: int = Field(
        ..., description="How many of the two people have checked in"
    )
    checked_in: bool = Field(
        True, description="Whether the person asking has checked in on this talk"
    )


class HealthReasonModel(BaseModel):
    signal: str = Field(..., description="Which signal this reason comes from")
    tone: str = Field(..., description="'concern', 'positive' or 'info'")
    message: str
    cites: List[str] = Field(
        default_factory=list, description="Ids of the messages it rests on, in `quotes`"
    )
    id: str = Field("", description="Names it for 'This doesn't look right'")
    counts: bool = Field(
        False, description="It cites messages, so saying it looks wrong stops it counting"
    )
    noted: bool = Field(False, description="You said it doesn't look right; only noted")


class HealthSetAside(BaseModel):
    """A reason you said doesn't look right, which no longer counts."""

    id: str
    message: str


class HealthDrifting(BaseModel):
    """Longer without contact than is usual for the two of you."""

    since: str = Field(..., description="When the silence became unusual")
    last_at: str = Field(..., description="When you were last in touch")
    usual_days: float = Field(..., description="Your usual gap between days in touch")


class HealthQuote(BaseModel):
    """A message a reason rests on, as kept now, shortened."""

    from_me: bool
    sent_at: str
    text: str


class RelationshipHealth(BaseModel):
    """How things stand (core/health.py). For the person who added someone it
    is theirs alone and rests on their messages first; `private` says so. On
    an invite link it is only what the finished calls show."""

    status: str = Field(
        ...,
        description=(
            "'flourishing', 'steady', 'needs_care', 'strained' or 'too_early'; "
            "'not_shown' when Diadi gives no status because someone may be at risk"
        ),
    )
    label: str = Field(..., description="The status in words")
    reason: Optional[str] = Field(None, description="One plain line on why")
    basis: str = Field("calls", description="'chat', 'calls', 'chat_and_calls' or 'none'")
    private: bool = Field(
        False, description="Only the person asking sees it; the other person never does"
    )
    signs: Dict[str, str] = Field(
        default_factory=dict,
        description="tone, two_way, rhythm, plans and unresolved, each in a word",
    )
    drifting: Optional[HealthDrifting] = None
    quotes: Dict[str, HealthQuote] = Field(
        default_factory=dict, description="The messages reasons cite; one person's page only"
    )
    set_aside: List[HealthSetAside] = Field(
        default_factory=list, description="Reasons that no longer count; one person's page only"
    )
    status_noted: bool = Field(False, description="You said the status doesn't look right")
    trend: str = Field(
        ..., description="'improving', 'stable', 'declining' or 'not_enough_data'"
    )
    reasons: List[HealthReasonModel]
    talks_considered: int


class PartnerTalk(BaseModel):
    id: str
    title: Optional[str] = None
    goal: str
    status: TalkStatus
    created_at: str
    check_ins_recorded: int = Field(
        0, description="How many of the two people checked in (answers stay private)"
    )
    balance_status: Optional[str] = None
    escalations: int = 0
    agreements: Optional[int] = None
    remembered: bool = Field(
        False, description="Both people agreed Diadi may link this talk"
    )
    open_follow_ups: int = 0
    unread_follow_ups: int = Field(
        0, description="Notes from your partner you haven't read yet"
    )
    role: str = Field("creator", description="Whether you started this talk or were invited")
    open_path: str = Field(
        "", description="Where in the app you open this talk: /talks/{id} or /invite/{token}"
    )


class PartnerSummary(BaseModel):
    id: str
    name: str
    relationship_context: str
    talk_count: int = Field(
        ..., description="Talks that took place; planned or declined ones don't count"
    )
    last_talk_at: Optional[str] = Field(
        None, description="When the latest of those started"
    )
    health: RelationshipHealth
    you_remember: bool = Field(
        False, description="You've turned on 'Remember our talks' with this partner"
    )
    remembered_talks: int = Field(
        0, description="Finished talks both of you agreed Diadi may link"
    )
    unread_follow_ups: int = Field(
        0, description="Notes from this partner you haven't read yet, across talks"
    )
    role: str = Field(
        "creator", description="Whether you started your latest talk with them or were invited"
    )
    tags: List[str] = Field(default_factory=list, description="How you'd describe the bond")
    source: str = Field(
        "talk",
        description="'talk' (known from talks only), 'manual' (you added them) "
        "or 'whatsapp_import'",
    )
    has_photo: bool = Field(False, description="GET /partners/{id}/photo has a picture")
    relationship_suggested: bool = Field(
        False,
        description="relationship_context and tags are Diadi's guess from your chat, "
        "filled in for you to check and edit; false once you've saved your own",
    )


class PartnerDescribeRequest(BaseModel):
    """How you'd describe the bond with someone you added: yours to edit."""

    relationship_context: str = Field("", max_length=2000)
    tags: List[str] = Field(default_factory=list, max_length=8)

    @field_validator("tags")
    @classmethod
    def _clean_tags(cls, value: List[str]) -> List[str]:
        out: List[str] = []
        for tag in value:
            tag = tag.strip()[:30]
            if tag and tag not in out:
                out.append(tag)
        return out


class PartnerRenameRequest(BaseModel):
    """What you call someone you added. Only you see it."""

    name: str = Field(..., min_length=1, max_length=80)

    @field_validator("name")
    @classmethod
    def _one_line(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Add their name")
        return value


class PartnerCreateRequest(BaseModel):
    """Someone you add yourself, before any talk."""

    name: str = Field(..., min_length=1, max_length=80)
    relationship_context: str = Field("", max_length=2000)
    tags: List[str] = Field(default_factory=list, max_length=8)

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Add their name")
        return value

    @field_validator("tags")
    @classmethod
    def _clean_tags(cls, value: List[str]) -> List[str]:
        out: List[str] = []
        for tag in value:
            tag = tag.strip()[:30]
            if tag and tag not in out:
                out.append(tag)
        return out


class PartnerPhotoUpload(BaseModel):
    """A picture for someone you added: PNG, JPEG or WebP, base64-encoded."""

    data_base64: str = Field(..., min_length=1)


class PartnerDetail(PartnerSummary):
    talks: List[PartnerTalk]


class PartnerListResponse(BaseModel):
    partners: List[PartnerSummary]


class RememberRequest(BaseModel):
    """Turn 'Remember our talks' on or off. The partner sends their invite token."""

    invite_token: Optional[str] = None
    remember: bool


class RememberResponse(BaseModel):
    talk_id: str
    role: str
    remembered_by: List[str]


class PartnerRememberResponse(BaseModel):
    partner_id: str
    remember: bool
    talks_updated: int


class FollowUpAddRequest(BaseModel):
    """Write down something the two of you agreed."""

    invite_token: Optional[str] = None
    title: str = Field(..., max_length=200)


class FollowUpPostRequest(BaseModel):
    """A note and/or a status change on a follow-up."""

    invite_token: Optional[str] = None
    text: Optional[str] = Field(None, max_length=500)
    status: Optional[str] = Field(
        None, pattern="^(open|done|needs_change)$"
    )


class TalkRequestCreate(BaseModel):
    """Ask the other person for a talk."""

    invite_token: Optional[str] = None
    goal: str = Field(..., min_length=1, max_length=200)
    note: Optional[str] = Field(None, max_length=500)
    times: List[str] = Field(default_factory=list, max_length=3)


class TalkRequestAnswer(BaseModel):
    """Accept or decline a request (the other person), or withdraw it (the sender)."""

    invite_token: Optional[str] = None
    action: str = Field(..., pattern="^(accept|decline|withdraw)$")
    time: Optional[str] = Field(None, max_length=64)
    reply: Optional[str] = Field(None, max_length=500)


class TalkRequestListResponse(BaseModel):
    talk_id: str
    role: str = Field(..., description="Who is reading: 'creator' or 'invitee'")
    can_ask: bool = Field(
        ..., description="This talk has ended, so either person can ask for the next one"
    )
    requests: List[TalkRequest]


class FollowUpListResponse(BaseModel):
    talk_id: str
    words_kept: bool = Field(False, description="Diadi keeps this call's transcript")
    ready: bool = Field(
        ..., description="False until the summary's agreements have been read in"
    )
    follow_ups: List[FollowUp]
    role: str = Field("creator", description="Who is reading: 'creator' or 'invitee'")
    unread: int = Field(0, description="Notes from the other person you haven't read yet")
    email_notices: bool = Field(
        False, description="You get an email when the other person adds a note"
    )
    email_available: bool = Field(
        False, description="This Diadi can send email (an email provider is set up)"
    )


class TalkAccessRequest(BaseModel):
    """Identifies the caller: the creator by their session, the partner by token."""

    invite_token: Optional[str] = None


class SignInRequest(BaseModel):
    """Ask for a sign-in link by email. Works the same for a new or existing account."""

    email: str = Field(
        ..., max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    )
    name: Optional[str] = Field(None, max_length=100)
    next: Optional[str] = Field(
        None, max_length=300, description="App path to return to after signing in"
    )


class SignInResponse(BaseModel):
    sent: bool = Field(..., description="Whether an email went out")
    dev_link: Optional[str] = Field(
        None,
        description="Local development only, when no email provider is set: the link itself",
    )


class ChangeEmailRequest(BaseModel):
    email: str = Field(
        ..., max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    )


class LinkPreviewResponse(BaseModel):
    """What an emailed link will do, shown before it is used."""

    email: str
    kind: str = Field(..., description="sign_in or email_change")
    same_browser: bool = Field(
        ..., description="Whether this browser is the one that asked for the link"
    )


class VerifyRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=200)


class AccountResponse(BaseModel):
    signed_in: bool
    email: Optional[str] = None
    name: Optional[str] = None
    sign_in_available: bool = Field(
        True, description="Whether this server can send sign-in emails"
    )
    next: Optional[str] = Field(None, description="Where to go after signing in")
    email_changed: bool = Field(
        False, description="This link confirmed a new email address for the account"
    )
    recent: bool = Field(
        False,
        description=(
            "This browser opened an emailed link just now, as deleting the account "
            "or changing its email needs"
        ),
    )
    keeps_here: bool = Field(
        False,
        description="Not signed in, but this browser has calls, people or notes of its own",
    )


class AccountRecordingsResponse(BaseModel):
    not_asked: int = Field(
        ...,
        description=(
            "Calls you started whose recordings deleting the account won't ask "
            "MeetingBaas to delete"
        ),
    )


class RenameRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)


class ClaimRequest(BaseModel):
    """The invited partner, signed in, keeps this talk on their account."""

    invite_token: str


class ClaimResponse(BaseModel):
    talk_id: str
    claimed: bool


class NotifyRequest(BaseModel):
    """Get, or stop getting, an email when the other person adds a note."""

    invite_token: Optional[str] = None
    email: Optional[str] = Field(
        None,
        max_length=254,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
        description="Where to send notices; leave empty to stop them",
    )


class NotifyResponse(BaseModel):
    talk_id: str
    role: str
    email_notices: bool


# =============================================================================
# Talk preparation: shared files and private notes
# =============================================================================


class TalkFileInfo(BaseModel):
    """A file added to a talk. Shared files are seen by both people; private
    ones only by the person who added them. The content is fetched apart."""

    id: str
    owner_role: str = Field(..., description="'creator' or 'invitee'")
    visibility: str = Field(..., description="'shared' or 'private'")
    name: str
    content_type: str
    kind: str = Field(..., description="'text', 'audio', 'pdf' or 'image'")
    size: int = Field(..., description="Size in bytes")
    created_at: str
    mine: bool = Field(False, description="Whether the caller added it")


class Artifact(TalkFileInfo):
    """A talk file, on the partner page: shared with both of you, or yours."""

    talk_id: str
    talk_title: str


class PartnerArtifacts(BaseModel):
    partner_id: str
    name: str
    files: List[Artifact]


class ArtifactsByPerson(BaseModel):
    people: List[PartnerArtifacts]


class TalkFileUpload(BaseModel):
    """A file to add to a talk, its content base64-encoded."""

    invite_token: Optional[str] = Field(None, max_length=200)
    name: str = Field(..., min_length=1, max_length=120)
    content_type: str = Field("", max_length=100)
    visibility: str = Field(..., pattern="^(shared|private)$")
    data_base64: str = Field(..., min_length=1)


class TalkFileListResponse(BaseModel):
    """The files the caller can see on a talk."""

    talk_id: str
    role: str
    files: List[TalkFileInfo]
    max_bytes: int = Field(..., description="Largest file accepted, in bytes")


class PrepNote(BaseModel):
    """A person's private preparation note for a talk. Only they see it; it
    never goes to the other person or to the facilitator."""

    talk_id: str
    role: str
    text: str = ""
    updated_at: Optional[str] = None


class PrepNoteUpdate(BaseModel):
    """Change your private preparation note."""

    invite_token: Optional[str] = Field(None, max_length=200)
    text: str = Field("", max_length=5000)


# =============================================================================
# WhatsApp sync between talks (docs/diadi-whatsapp.md)
# =============================================================================


class WhatsAppPending(BaseModel):
    """Someone asked to join and hasn't yet shown a number is theirs. The
    number they typed isn't kept."""

    code: str
    asked_at: str
    talk_id: str


class WhatsAppPair(BaseModel):
    """What Diadi keeps to sync one pair with a WhatsApp group. Stored apart
    from talks (core/database.py whatsapp_pairs); never sent to a browser."""

    id: str
    owner_session_id: Optional[str] = None
    owner_account_id: Optional[str] = None
    partner_id: str
    phones: Dict[str, str] = Field(
        default_factory=dict,
        description="Role -> number (digits), only for people who opted in",
    )
    proven: List[str] = Field(
        default_factory=list,
        description="Roles whose number wrote to Diadi with the code they were shown",
    )
    pending: Dict[str, WhatsAppPending] = Field(
        default_factory=dict, description="Role -> a number still to be shown to be theirs"
    )
    consented_at: Dict[str, str] = Field(default_factory=dict)
    group_id: Optional[str] = None
    invite_sent: List[str] = Field(
        default_factory=list,
        description="Roles WhatsApp wouldn't add, so Diadi sent them the invite link",
    )
    problem: Optional[str] = Field(
        None, description="Why there is no group yet: 'busy' (daily cap) or 'unreachable'"
    )
    talk_ids: List[str] = Field(default_factory=list)
    created_at: str


class WhatsAppJoinRequest(BaseModel):
    """One person asks to be added to a WhatsApp chat with the other."""

    invite_token: Optional[str] = Field(None, max_length=200)
    phone: str = Field(..., min_length=4, max_length=32)
    consent: bool = Field(
        ...,
        description="The person ticked 'Add me to a WhatsApp chat with {other} "
        "for messages between talks'",
    )


class WhatsAppPerson(BaseModel):
    name: str
    opted_in: bool = False
    number_ending: Optional[str] = Field(
        None, description="Last 3 digits of your own number; never the other person's"
    )
    invite_sent: bool = Field(
        False, description="WhatsApp wouldn't add them, so Diadi sent them an invite link"
    )


class WhatsAppProof(BaseModel):
    """How to show a number is yours: send this from it, on WhatsApp."""

    text: str
    link: str = Field(..., description="Opens WhatsApp with the message written")
    number: str = Field(..., description="Diadi's own WhatsApp number, to send it to")


class WhatsAppStatus(BaseModel):
    enabled: bool = Field(..., description="This Diadi syncs with WhatsApp")
    talk_id: str
    role: str
    state: str = Field(
        ...,
        description="'off', 'not_joined' (you haven't opted in), 'confirm' (send the "
        "message in `proof` from your WhatsApp), 'waiting' (for the "
        "other person), 'chat_created', 'busy' (Diadi can't start new chats today) "
        "or 'trouble' (WhatsApp couldn't be reached; Diadi tries again)",
    )
    can_join: bool = Field(
        False, description="You can opt in: the invited person must accept the talk first, "
        "and the creator must be in"
    )
    proof: Optional[WhatsAppProof] = Field(
        None, description="Set while your own number waits to be confirmed"
    )
    you: WhatsAppPerson
    other: WhatsAppPerson


class WhatsAppLink(BaseModel):
    """This Diadi's WhatsApp link, for the account page."""

    state: str = Field(
        ...,
        description="'off', 'linked', 'scan_qr', 'starting', 'stopped', 'failed' or 'unreachable'",
    )
    can_link: bool = Field(..., description="Whether this account may link a phone")
    can_export: bool = Field(
        False, description="Whether chat exports can be added: chat import is on, with a key"
    )
    phone_ending: Optional[str] = Field(None, description="Last 4 digits, owner only")
    name: Optional[str] = Field(None, description="WhatsApp name, owner only")


class WhatsAppChatChoice(BaseModel):
    """A one-to-one chat on the linked phone you could bring in."""

    chat_id: str
    name: str
    last_at: Optional[str] = Field(None, description="Last message, ISO 8601")
    partner_id: Optional[str] = Field(
        None, description="Already brought in as this partner"
    )


class WhatsAppChatList(BaseModel):
    chats: List[WhatsAppChatChoice]
    phone_ending: Optional[str] = Field(None, description="The linked number's last 4 digits")


class WhatsAppContactChoice(BaseModel):
    """Someone saved in the linked phone's contacts you could add."""

    chat_id: str
    other_id: Optional[str] = Field(
        None, description="The same person's other WhatsApp id, if known"
    )
    name: str
    partner_id: Optional[str] = Field(
        None, description="Already brought in as this partner"
    )


class WhatsAppContactList(BaseModel):
    contacts: List[WhatsAppContactChoice]


class WhatsAppPictureRequest(BaseModel):
    chat_id: str = Field(..., min_length=1, max_length=100)


class WhatsAppImportRequest(BaseModel):
    # Everyone offered may be picked at once: recent chats
    # (chat_store.CHATS_TO_OFFER) and saved contacts
    # (whatsapp_gateway.CONTACTS_TO_READ). This only bounds the request;
    # there is no cap on how many people you bring in.
    chat_ids: List[str] = Field(..., min_length=1, max_length=6000)


class WhatsAppImportItem(BaseModel):
    """Bringing one person in: how far it got."""

    partner_id: str
    name: str
    status: str = Field(..., description="'queued', 'reading', 'done' or 'failed'")
    messages: int = Field(0, description="Messages kept so far")
    oldest_at: Optional[str] = Field(None, description="How far back WhatsApp gave")
    newest_at: Optional[str] = None
    read: Optional[str] = Field(
        None,
        description="Diadi's read of the chat, which starts once it is in: 'reading', "
        "'ready', 'failed', 'too_few' (messages), 'off' "
        "or 'no_model'. Null while the chat is still being brought in.",
    )


class WhatsAppImportStatus(BaseModel):
    people: List[WhatsAppImportItem]
    picked: List[str] = Field(
        default_factory=list,
        description="Right after bringing people in: their partner ids, in the order picked",
    )
    already_in: List[str] = Field(
        default_factory=list,
        description="Which of those were in Diadi before",
    )


class ChatHistory(BaseModel):
    """What Diadi keeps of one person's chat with you, for their history page."""

    enabled: bool = Field(..., description="Bringing chats in is on and has a key")
    from_phone: bool = Field(
        ..., description="They were brought in from the linked WhatsApp, which can sync again"
    )
    can_sync: bool = Field(..., description="You may sync again from the linked phone now")
    live: bool = Field(
        False, description="Diadi keeps this chat current by itself (core/live_sync.py)"
    )
    status: Optional[str] = Field(None, description="'queued', 'reading', 'done' or 'failed'")
    messages: int = 0
    oldest_at: Optional[str] = None
    newest_at: Optional[str] = None
    synced_at: Optional[str] = Field(None, description="When it last finished")
    exported_at: Optional[str] = Field(None, description="When an export was last added")
    latest_text: Optional[str] = Field(
        None, description="The latest kept message, shortened; only you see it"
    )
    latest_from_me: Optional[bool] = None
    latest_at: Optional[str] = None


class SharedCounts(BaseModel):
    """What one of you sent, counted by kind. No file is ever opened."""

    image: int = 0
    video: int = 0
    voice: int = Field(0, description="Voice notes")
    sticker: int = 0
    document: int = 0
    other: int = Field(0, description="Files whose kind isn't known, or none of these")
    reactions: int = Field(0, description="Emoji reactions to a message")


class SharedDay(BaseModel):
    date: str = Field(..., description="YYYY-MM-DD, a day in your own calendar")
    from_you: SharedCounts
    from_them: SharedCounts


class ChatShared(BaseModel):
    """Photos, videos, other files and reactions in one kept chat, counted for
    each of you: in all, and for each day with any, newest first."""

    from_you: SharedCounts
    from_them: SharedCounts
    days: List[SharedDay] = Field(default_factory=list)


class ChatExportUpload(BaseModel):
    """A WhatsApp "Export chat" file (.txt, or the .zip an iPhone makes)."""

    name: str = Field(..., max_length=200)
    data_base64: str
    me: Optional[str] = Field(
        None, max_length=200, description="Which sender in the file is you, when asked"
    )
    utc_offset_minutes: int = Field(
        0,
        ge=-14 * 60,
        le=14 * 60,
        description="The phone's offset from UTC today (London in summer: 60), "
        "used when time_zone is missing or unknown",
    )
    time_zone: Optional[str] = Field(
        None,
        max_length=64,
        description="The phone's time zone (\"Europe/London\"): each message is "
        "moved to UTC with its own date's offset, across clock changes",
    )


class ChatExportResult(BaseModel):
    added: int = Field(..., description="Messages that weren't kept already")
    history: ChatHistory


class ManagedPerson(BaseModel):
    """Someone whose chat Diadi keeps, on the Manage sync page."""

    partner_id: str
    name: str
    from_phone: bool
    status: Optional[str] = None
    messages: int = 0
    oldest_at: Optional[str] = None
    synced_at: Optional[str] = None


class ManageSync(BaseModel):
    """Everything kept from WhatsApp for this account, and how."""

    enabled: bool = Field(..., description="Bringing chats in is on and has a key")
    can_link: bool = Field(..., description="This account may link the phone")
    linked: bool = Field(
        ..., description="This Diadi's WhatsApp is linked, told only if you may link"
    )
    can_sync: bool = Field(..., description="This account may read the linked phone")
    live: bool = Field(
        False, description="Chats from the linked phone are kept current by themselves"
    )
    phone_ending: Optional[str] = Field(None, description="Last 4 digits, owner only")
    people: List[ManagedPerson]
    words: List[str] = Field(..., description="Words whose messages aren't kept")
    max_words: int


class WordsLeftOut(BaseModel):
    words: List[str] = Field(..., max_length=30)


class WordsSaved(BaseModel):
    words: List[str]
    removed: int = Field(..., description="Kept messages deleted because of the words")


class WhatsAppDeploymentStatus(BaseModel):
    state: str = Field(..., description="'off', 'linked', 'not_linked' or 'unreachable'")


# =============================================================================
# Your profile and settings, from real counts (app/profile_routes.py)
# =============================================================================


class ProfileCounts(BaseModel):
    talks_held: int
    minutes_talked: int
    people: int
    agreements: int
    follow_ups_done: int
    coming_up: int


class ProfileTalk(BaseModel):
    talk_id: str
    goal: str
    other_name: str
    status: str
    when: str
    role: str
    invite_token: Optional[str] = None


class Profile(BaseModel):
    signed_in: bool
    name: Optional[str] = None
    email: Optional[str] = None
    member_since: Optional[str] = None
    counts: ProfileCounts
    active: List[ProfileTalk]
    recent: List[ProfileTalk]


class Preferences(BaseModel):
    facilitator: Optional[FacilitatorPersona] = None


class WeeklyNoteExample(BaseModel):
    subject: str
    text: str


class WeeklyNote(BaseModel):
    """The weekly note's switch. `available` is false where this server can't
    send it, or nobody is signed in."""

    available: bool
    on: bool
    time_zone: Optional[str] = None
    example: WeeklyNoteExample


class WeeklyNoteUpdate(BaseModel):
    on: bool
    time_zone: str = Field(..., max_length=64)


class WeeklyNoteSent(BaseModel):
    sent: int
    failed: int


# ---------------------------------------------------------------------------
# Goals: what each of your talks set out to do, and what came of it
# ---------------------------------------------------------------------------


class GoalStep(BaseModel):
    """An agreement or action from the talk's summary."""

    id: str
    kind: str
    title: str
    status: str
    unheard: bool = False


class GoalItem(BaseModel):
    """One talk's goal, with the person, where the talk is, and its follow-ups.

    stage: setting_up (not started yet), live (in progress or paused),
    follow_up (ended, with follow-ups not done), done (ended, nothing open),
    asked (a talk request not set up yet), or saved (a goal you wrote, or kept
    from Diadi's proposals, with no talk yet; only you see it)."""

    id: str
    goal: str
    partner_id: str
    partner_name: str
    stage: str
    talk_status: Optional[str] = None
    when: str
    scheduled_at: Optional[str] = None
    open_path: str
    talk_id: Optional[str] = None
    invite_token: Optional[str] = Field(
        None, description="Only on talks you were invited to: your own link's token"
    )
    steps: List[GoalStep] = Field(default_factory=list)
    steps_done: int = 0
    asked_by_you: Optional[bool] = None


class ComingUpItem(BaseModel):
    """One thing that needs your attention with someone. Only you see it.

    type:
    - date: a birthday or plan from Keep in mind (title, date, yearly)
    - call: a planned or live call, or an agreed time for one (title, at,
      stage, talk_status, open_path, as GoalItem)
    - drifting: longer without contact than is usual for you two (last_at,
      usual_days, by; at is when it passed what's usual). With status,
      status_label and reason where a tense exchange isn't settled either
    - unsettled: a tense exchange that isn't settled, with someone it isn't
      quiet with (status, status_label and reason, as on their page; at is when)
    - open_thread: kind message (theirs, unanswered; title is its words),
      request (they asked for a call) or goal (one you set, with no call yet).
      A message asking something of you about today has today and ends_at,
      and is listed straight away. usual_days and asks give a message its
      place in the feed (core/feed.py)
    - insight: something new Diadi noticed in your chat (title)
    - safety: the chat suggests someone may not be safe (status_label). Nothing
      about what was said, and no suggestion: their page has it. Only in
      GET /coming-up"""

    id: str
    type: str
    kind: Optional[str] = None
    partner_id: str
    partner_name: str
    has_photo: bool = False
    can_write: bool = Field(True, description="False for someone you only know from a call")
    title: Optional[str] = None
    at: Optional[str] = None
    date: Optional[str] = Field(None, description="YYYY-MM-DD, a day in your own calendar")
    yearly: bool = False
    stage: Optional[str] = None
    talk_status: Optional[str] = None
    open_path: Optional[str] = None
    last_at: Optional[str] = None
    usual_days: Optional[float] = None
    by: Optional[str] = Field(None, description="contact, or call when only calls are known")
    suggestion_id: Optional[str] = Field(None, description="Diadi's drafted reply, if any")
    way: Optional[str] = Field(None, description="As AnalysisPoint.way")
    status: Optional[str] = Field(None, description="needs_care or strained: core/health.py")
    status_label: Optional[str] = None
    reason: Optional[str] = Field(None, description="The status's plain reason, never their words")
    asks: bool = Field(False, description="Their message still wants an answer now (core/feed.py)")
    today: bool = Field(False, description="Their message is about today, still unanswered")
    ends_at: Optional[str] = Field(None, description="When today is over for you")


class ComingUp(BaseModel):
    items: List[ComingUpItem] = Field(default_factory=list)


class OccasionPerson(BaseModel):
    """Someone you added, and where they stand for a holiday (core/occasions.py)."""

    partner_id: str
    name: str
    has_photo: bool = False
    tags: List[str] = Field(default_factory=list)
    said: bool = Field(False, description="You wished them well")
    said_by: Optional[Literal["message", "you"]] = Field(
        None, description="Seen in your chat, or marked by you"
    )
    said_at: Optional[str] = None
    wished_you_at: Optional[str] = None
    waiting: bool = Field(
        False, description="They wished you well and you haven't written or reacted since"
    )
    skipped: bool = Field(False, description="You left them out")


class OccasionSummary(BaseModel):
    """A holiday whose page is open now."""

    id: str
    name: str
    wish: str = Field(..., description="As in 'you wished them a merry Christmas'")
    greetings: List[str] = Field(..., description="To choose from, for today")
    people_count: int = Field(..., description="Everyone you added but those you left out")
    said_count: int
    waiting_count: int


class Occasions(BaseModel):
    occasions: List[OccasionSummary] = Field(default_factory=list)


class OccasionPage(OccasionSummary):
    people: List[OccasionPerson] = Field(default_factory=list)


class OccasionMark(BaseModel):
    mark: Literal["said", "not_said", "skipped"]


class OccasionDraftAsk(BaseModel):
    greeting: str = Field(..., max_length=80, description="One of the page's, as chosen")
    about: str = Field("", max_length=2000, description="Your own words for it, if any")
    not_this: str = Field("", max_length=1500, description="The messages you want others than")
    anyway: bool = Field(False, description="You asked for them after they were held back")


class ActivityDay(BaseModel):
    date: str = Field(..., description="YYYY-MM-DD, a day in your own calendar")
    messages: int = 0
    media: Dict[str, int] = Field(
        default_factory=dict,
        description="How many of the messages held a file, by kind: 'image', 'video', "
        "'voice', 'sticker', 'document' or 'other'",
    )
    reactions: int = Field(0, description="Emoji reactions, from either side")
    calls: int = 0
    tone: Optional[str] = Field(
        None,
        description="How things stood with the people you were in touch with that day, on "
        "average: 'flourishing', 'steady', 'needs_care' or 'strained'. None when Diadi "
        "can't say",
    )
    standing: Dict[str, int] = Field(
        default_factory=dict, description="How many of them stood at each status that day"
    )


class Activity(BaseModel):
    """How much you were in touch each day, across everyone, and how things
    stood. Only you see it.
    Days with nothing kept are left out."""

    days: List[ActivityDay] = Field(default_factory=list)


class CitedMessage(BaseModel):
    """A message a point comes from, as kept now, shortened. Around a
    suggested message, `text` is None for one that touches on health or
    anything else Diadi keeps out of what it shows: who wrote then, not what."""

    from_me: bool
    sent_at: str
    text: Optional[str] = None


class GoalProposal(BaseModel):
    """A goal Diadi proposes with someone you have no open goal with. Only
    you see it. Always from a real talk or real messages."""

    id: str
    partner_id: str
    partner_name: str
    goal: str
    why: str
    source: str = Field(..., description="'talk' (one you finished) or 'chat'")
    quotes: List[CitedMessage] = Field(
        default_factory=list, description="From a chat: the messages it comes from"
    )
    talk_at: Optional[str] = Field(None, description="From a talk: when it was")
    talk_path: Optional[str] = Field(None, description="From a talk: where to open it")


class GoalList(BaseModel):
    goals: List[GoalItem]
    proposals: List[GoalProposal] = Field(
        default_factory=list, description="For people with no open goal, best first for each"
    )


class ProposalAccept(BaseModel):
    """Keep a proposed goal, in its own words or yours."""

    partner_id: str = Field(..., max_length=64)
    goal: str = Field(..., min_length=1, max_length=200)

    @field_validator("goal")
    @classmethod
    def _has_words(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Write a goal first")
        return value


class OwnGoal(ProposalAccept):
    """A goal of your own with someone, in your words."""


class ProposalDismiss(BaseModel):
    partner_id: str = Field(..., max_length=64)


# ---------------------------------------------------------------------------
# What Diadi makes of a chat, for the person who brought it in
# ---------------------------------------------------------------------------


class AnalysisPoint(BaseModel):
    """One point, with the ids of the messages it comes from."""

    id: Optional[str] = Field(None, description="On the insight: to say it doesn't look right")
    title: Optional[str] = None
    text: Optional[str] = None
    why: Optional[str] = None
    goal: Optional[str] = None
    way: Optional[str] = Field(
        None,
        description="For a next step or a goal: better in a 'message' or on a 'call', "
        "when the read says. Null: a message is offered, unless `safety`",
    )
    cites: List[str]


class KeepInMindPoint(BaseModel):
    """Something about the person worth remembering, from your chat."""

    id: str
    text: str
    cites: List[str]


class GettingOnPoint(KeepInMindPoint):
    """Something in your chat that can help you get on with them.

    kind: works (went down well), careful (bothered them), reach (how or when
    they like to be in touch) or open (raised and not settled)."""

    kind: Literal["works", "careful", "reach", "open"]


class KeepInMindDate(BaseModel):
    """A date someone mentioned in your chat, with its messages. For a yearly
    one only the day and month count."""

    id: str
    title: str
    date: str = Field(..., description="YYYY-MM-DD")
    yearly: bool = False
    cites: List[str]


class PartnerNoteText(BaseModel):
    """A note, a link, or a link with a few words on what it is."""

    text: str = Field("", max_length=500)
    url: Optional[str] = Field(None, max_length=2000, description="http or https")

    @field_validator("text")
    @classmethod
    def _tidy(cls, value: str) -> str:
        return value.strip()

    @field_validator("url")
    @classmethod
    def _web_address(cls, value: Optional[str]) -> Optional[str]:
        """Only what opens a web page: never javascript: or a local file, and
        no name or password hidden in front of the site."""
        value = (value or "").strip()
        if not value:
            return None
        if "://" not in value:
            value = "https://" + value
        try:
            parts = urlsplit(value)
            host, _port = parts.hostname or "", parts.port
        except ValueError:
            host, parts = "", None
        if (
            not parts
            or parts.scheme.lower() not in ("http", "https")
            or "." not in host.strip(".")
            or parts.username is not None
            or re.search(r"[\s\\\x00-\x1f]", value)
        ):
            raise ValueError("That doesn't look like a web address")
        return value

    @model_validator(mode="after")
    def _not_blank(self) -> "PartnerNoteText":
        if not self.text and not self.url:
            raise ValueError("Write something first")
        return self


class PartnerNote(BaseModel):
    """Your own note or link about someone. Only you see it."""

    id: str
    text: str
    url: Optional[str] = None
    created_at: str
    updated_at: str


class PartnerNotes(BaseModel):
    notes: List[PartnerNote]


class ChatCounts(BaseModel):
    """Counted from the messages, without a model."""

    messages: int
    from_you: int
    from_them: int
    first_at: Optional[str] = None
    last_at: Optional[str] = None
    you_started: int
    they_started: int
    your_reply_minutes: Optional[int] = None
    their_reply_minutes: Optional[int] = None


class ChatGlanceStep(BaseModel):
    title: str
    goal: Optional[str] = Field(None, description="Null once you dismissed it")
    way: Optional[str] = Field(None, description="As AnalysisPoint.way")


class ChatGlanceSuggestion(BaseModel):
    id: str
    kind: str
    reason: str


class MessageSuggestion(BaseModel):
    """A message Diadi suggests the person send next. Only they see it, and
    only they can send it."""

    id: str
    kind: str = Field(
        ..., description="reply, thanks, follow_through, reach_out, repair or ask_talk"
    )
    reason: str = Field(..., description="What was said and when; never a guess at feelings")
    draft: str
    goal: Optional[str] = Field(None, description="For repair and ask_talk: a goal for the talk")
    cites: List[str]
    reply_to: Optional[str] = Field(
        None, description="Id of the message it answers (its text is in `quotes`), to send as a reply"
    )
    around: List[str] = Field(
        default_factory=list,
        description="Ids of the stretch of conversation it comes from, both sides, "
        "oldest first, cited ones included; their text is in `quotes`",
    )


class ChatGlance(BaseModel):
    """One person's kept read in a line, for the home screen. Only you see it."""

    partner_id: str
    read: Optional[str] = Field(
        None,
        description="reading, ready, failed, too_few, off or no_model; null "
        "while the chat is still being brought in",
    )
    insight: Optional[str] = None
    next_step: Optional[ChatGlanceStep] = None
    suggestion: Optional[ChatGlanceSuggestion] = Field(
        None, description="The first message Diadi suggests sending, without its draft"
    )
    safety: bool = Field(
        False, description="The chat shows someone may be at risk: Diadi recommends nothing"
    )
    messages: int = 0
    newest_at: Optional[str] = Field(None, description="Your last kept message")


class ChatGlances(BaseModel):
    people: List[ChatGlance]


class PeopleChanges(BaseModel):
    """An opaque mark of what everyone's status rests on (core/people_changes.py).
    It moves when something does: a screen fetches again only then."""

    stamp: str


class ChatAnalysis(BaseModel):
    """What Diadi makes of your chat with someone. Only you see it.

    status: off, no_model, too_few, reading, ready or failed."""

    status: str
    updating: bool = False
    current: bool = True
    early: bool = Field(
        False,
        description="Too few messages to say anything about the two of you yet: "
        "insight, focus, summary, next steps, goal and moments are left out",
    )
    uncovered: bool = Field(
        False,
        description="Most of the chat is in a language Diadi can't check: the same "
        "are left out as when `early`",
    )
    analysed_at: Optional[str] = None
    read_by: Optional[str] = Field(
        None, description="The model that read it, for someone whose chat goes to Amazon"
    )
    messages_read: Optional[int] = None
    insight: Optional[AnalysisPoint] = None
    focus: Optional[AnalysisPoint] = None
    next_steps: List[AnalysisPoint] = Field(default_factory=list)
    summary: Optional[AnalysisPoint] = None
    proposed_goal: Optional[AnalysisPoint] = None
    moments: List[AnalysisPoint] = Field(default_factory=list)
    keep_in_mind: List[KeepInMindPoint] = Field(
        default_factory=list, description="Things to remember about them, from the chat"
    )
    getting_on: List[GettingOnPoint] = Field(
        default_factory=list, description="What can help you get on with them, from the chat"
    )
    dates: List[KeepInMindDate] = Field(
        default_factory=list, description="Dates mentioned in the chat, still to come or yearly"
    )
    counts: Optional[ChatCounts] = None
    quotes: Dict[str, CitedMessage] = Field(default_factory=dict)
    suggestions: List[MessageSuggestion] = Field(
        default_factory=list, description="Messages to send next, most useful first"
    )
    drafts: bool = Field(False, description="Suggested messages are on for this Diadi")
    heated: bool = Field(False, description="The last exchange is an argument still going")
    safety: bool = Field(
        False, description="The chat shows someone may be at risk: Diadi suggests nothing"
    )
    raised_by: List[str] = Field(
        default_factory=list,
        description="With `safety`: ids of the messages that raised it, in `raised_quotes`. "
        "Empty when Diadi can't say which they were",
    )
    raised_around: List[str] = Field(
        default_factory=list, description="`raised_by` with the messages around them, oldest first"
    )
    raised_quotes: Dict[str, CitedMessage] = Field(
        default_factory=dict,
        description="Those messages whole, also about health or anything else Diadi "
        "keeps out elsewhere. For this person's page alone",
    )
    wrote_since: bool = Field(
        False, description="You've written since the read, so its suggestions are put away"
    )
    muted: bool = Field(False, description="You asked Diadi not to suggest messages here")


class SuggestionMark(BaseModel):
    action: Literal["copied", "opened", "dismissed"]
    why: Optional[Literal["wrong", "not_now", "not_diadis_business"]] = None
    kind: Optional[str] = Field(None, max_length=32)


class SuggestionsMuted(BaseModel):
    muted: bool


class StartedFrom(BaseModel):
    """A suggestion a message was started from, and is still about after
    changes to it. Its words are looked up here, never taken from the page."""

    id: str = Field(..., max_length=64, description="As MessageSuggestion.id or WriteIdea.id")
    cites: List[Annotated[str, Field(max_length=200)]] = Field(
        default_factory=list,
        max_length=20,
        description="Ids of the messages it rests on, for when it is no longer kept",
    )
    in_box: bool = Field(
        True,
        description="Its first line was put in the box, to be changed there. Otherwise it is a "
        "topic you switched on, for the message to take up",
    )


class MessageAbout(BaseModel):
    """What a message goes with."""

    reply_to: Optional[str] = Field(
        None, max_length=200, description="Id of the message of theirs you are answering"
    )
    started_from: List[StartedFrom] = Field(default_factory=list, max_length=6)


class DraftAsk(MessageAbout):
    about: str = Field("", max_length=1500, description="What it is about, or what you want to say")
    message: str = Field(
        "", max_length=2000, description="What is in the message box: a note, or the message itself"
    )
    not_these: List[Annotated[str, Field(max_length=4000)]] = Field(
        default_factory=list, max_length=30, description="The messages you want others than"
    )

    @model_validator(mode="after")
    def _something_to_say(self):
        if not self.about.strip() and not self.message.strip() and not self.started_from:
            raise ValueError("Say what it is about, or write something")
        return self


class MessageDraft(BaseModel):
    text: str
    why: str = Field(..., description="How it differs, in a few words; may be empty")
    reply_to: Optional[str] = Field(None, description="As MessageSuggestion.reply_to")
    cites: List[str] = Field(
        default_factory=list, description="Ids of the messages it was made from"
    )
    around: List[str] = Field(
        default_factory=list,
        description="Ids of the stretch of conversation it comes from, both sides, "
        "oldest first, cited ones included; their text is in `quotes`",
    )


class BetterLive(BaseModel):
    reason: str
    goal: str


class MessageDrafts(BaseModel):
    """Messages saying what you asked to say. status: ready, no_model,
    failed, or help (your words or the chat show someone may be at risk)."""

    status: str
    uses_chat: bool = False
    drafts: List[MessageDraft] = Field(default_factory=list)
    live: Optional[BetterLive] = None
    missing: Optional[str] = Field(
        None, description="Set when nothing specific was found to write from: what to add"
    )
    unsure: bool = Field(
        False,
        description="What was drafted said something nothing shows, or was for a day gone by, "
        "and missing asks about it",
    )
    as_it_is: bool = Field(
        False, description="You had written the message, and nothing in it needed putting right"
    )
    quotes: Dict[str, CitedMessage] = Field(
        default_factory=dict, description="The messages the drafts answer or cite, by id"
    )


class OccasionDrafts(MessageDrafts):
    """Messages for a holiday, to choose from."""

    held_back: bool = Field(
        False, description="Nothing was drafted, for a reason that isn't said on screen"
    )


class LatestMessage(BaseModel):
    """One of the last messages in a kept chat, for writing to that person.
    `text` is None when it touches on health or anything else Diadi keeps
    out of what it shows (core/keep_rules.py): the message is there, its
    words aren't repeated."""

    message_id: str
    from_me: bool
    sent_at: str
    text: Optional[str] = None


class WriteContext(BaseModel):
    """What helps in writing to someone you added, beside the message. Only
    you see it. The status and what to keep in mind come with the person and
    the read; this adds the last messages, what is coming up with them and
    your open goals with them.

    chat: none (no kept chat) or kept. at_risk: the read shows someone may
    be at risk, so nothing is recommended. whatsapp_number: their number, in
    digits, so your own WhatsApp opens at your chat with them; None when
    Diadi doesn't know it. ring: why an ordinary phone call might help now,
    "quiet" (quieter than usual for you two) or "tense" (a tense exchange not
    settled), or None. Only with their number, never where someone may be at
    risk or while suggestions are muted (core/health.py:ring)."""

    chat: str = "none"
    whatsapp_number: Optional[str] = None
    at_risk: bool = False
    ring: Optional[str] = None
    trying: bool = Field(
        False,
        description="This person was chosen to try another model with: what you change "
        "in its messages is kept (POST /partners/{id}/write/changes)",
    )
    messages: List[LatestMessage] = Field(default_factory=list)
    coming_up: List[ComingUpItem] = Field(default_factory=list)
    goals: List[GoalItem] = Field(default_factory=list)


class DraftChange(BaseModel):
    """A message as Diadi put it in the box, and as it left the box."""

    wrote: str = Field(..., min_length=1, max_length=1500)
    used: str = Field(..., min_length=1, max_length=1500)
    how: Literal["copied", "opened"]


class DraftChangeAsk(DraftChange):
    read_by: Optional[str] = Field(
        None,
        max_length=100,
        description="For a message suggested by a read of the chat: ChatAnalysis.read_by",
    )


class KeptDraftChange(DraftChange):
    id: str
    at: str
    model: str


class DraftChanges(BaseModel):
    """What you changed in Diadi's messages to someone, the latest first. Only
    you see it."""

    changes: List[KeptDraftChange] = Field(default_factory=list)


class WriteIdea(BaseModel):
    """Something you could say, from your chat: what to bring up, a first
    line in your own words there, and why. Always cites messages."""

    id: str
    kind: str
    title: str
    opener: str
    why: str
    cites: List[str]
    reply_to: Optional[str] = Field(None, description="As MessageSuggestion.reply_to")
    around: List[str] = Field(
        default_factory=list,
        description="Ids of the stretch of conversation it comes from, both sides, "
        "oldest first, cited ones included; their text is in `quotes`",
    )


class WriteIdeas(BaseModel):
    """status: ready, off (switched off), no_chat (no kept chat, or too
    little of one), reading (the chat hasn't been read yet), not_shown
    (someone may be at risk: no suggestions), muted (you asked Diadi to stop
    suggesting for this person), no_model or failed."""

    status: str
    heated: bool = False
    ideas: List[WriteIdea] = Field(default_factory=list)
    quotes: Dict[str, CitedMessage] = Field(
        default_factory=dict, description="The messages the ideas cite, by id"
    )


class MessageChangeAsk(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000, description="The message as it is")
    how: str = Field(
        ..., min_length=1, max_length=300, description="What to change in it. Said to Diadi, never kept"
    )


class MessageChanged(BaseModel):
    """status: ready, no_model, failed, unchanged (it couldn't be done without
    saying something nobody said), or help (someone may be at risk)."""

    status: str
    text: Optional[str] = None


class MessageCheckAsk(MessageAbout):
    text: str = Field(..., min_length=1, max_length=2000)
    about: str = Field("", max_length=1500, description="What it is about, if you said")


class JourneyPoint(BaseModel):
    """The pair's health status as it stood after one linked talk."""

    talk_id: str
    created_at: str
    title: str
    status: str
    label: str
    open_path: str


class WhatsAppCall(BaseModel):
    """A call this person made to you on WhatsApp. Whether you answered, and
    how long it lasted, isn't known (core/whatsapp_calls.py)."""

    at: str
    video: bool = False


class PartnerJourney(BaseModel):
    partner_id: str
    name: str
    points: List[JourneyPoint]
    whatsapp_calls: List[WhatsAppCall] = Field(
        default_factory=list,
        description="Only for a person you brought in, and only you see them",
    )


# =============================================================================
# Getting ready for a talk (core/talk_coach.py). Only the asker sees these.
# =============================================================================


class CoachAsk(BaseModel):
    invite_token: Optional[str] = Field(None, max_length=200)


class OpenersAsk(CoachAsk):
    instruction: str = Field("", max_length=200)
    previous: List[str] = Field(default_factory=list, max_length=3)


class ToneAsk(CoachAsk):
    draft: str = Field(..., min_length=1, max_length=2000)


class FrictionPoint(BaseModel):
    title: str
    text: str
    try_saying: str
    cites: List[str] = Field(default_factory=list)


class CitedText(BaseModel):
    text: str
    cites: List[str]


class TalkFriction(BaseModel):
    """status: ready, no_model or failed. uses_chat says whether your
    WhatsApp chat with the other person was read."""

    status: str
    uses_chat: bool = False
    messages_read: int = 0
    points: List[FrictionPoint] = Field(default_factory=list)
    motivators: List[CitedText] = Field(default_factory=list)
    watch_for: List[CitedText] = Field(default_factory=list)
    quotes: Dict[str, CitedMessage] = Field(default_factory=dict)


class OpeningLine(BaseModel):
    text: str
    why: str


class TalkOpeners(BaseModel):
    status: str
    lines: List[OpeningLine] = Field(default_factory=list)


class ToneLevel(BaseModel):
    level: str  # strong, fine or needs_care
    note: str


class ToneRefinement(BaseModel):
    quote: str
    instead: str
    why: str


class ToneCheck(BaseModel):
    status: str
    clarity: Optional[ToneLevel] = None
    directness: Optional[ToneLevel] = None
    warmth: Optional[ToneLevel] = None
    refinement: Optional[ToneRefinement] = None


# Rehearsal (core/rehearsal.py): Diadi plays the other person. Never kept.


class RehearsalTurn(BaseModel):
    from_: Literal["you", "them"] = Field(..., alias="from")
    text: str = Field(..., min_length=1, max_length=1000)

    model_config = {"populate_by_name": True}


class RehearseAsk(CoachAsk):
    style: Literal["guarded", "pushes_back", "open", "worried"] = "open"
    mode: Literal["opening", "hard_moment", "agreement"] = "opening"
    guidance: Literal["off", "light", "more"] = "light"
    turns: List[RehearsalTurn] = Field(default_factory=list, max_length=40)


class RehearsalReply(BaseModel):
    """status: ready, no_model or failed. uses_chat says whether your
    WhatsApp chat with the other person shaped how Diadi plays them."""

    status: str
    uses_chat: bool = False
    reply: Optional[str] = None
    note: Optional[str] = None
