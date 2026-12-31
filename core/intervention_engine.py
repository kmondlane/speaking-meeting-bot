"""Intervention engine for AI facilitation decisions.

The InterventionEngine monitors talk metrics and decides when and how
to intervene to maintain healthy conversation dynamics. It follows a
minimal intervention philosophy: visual-first, voice only for severe cases.

Intervention Policy (from requirements):
- No more than 1 intervention every 2 minutes
- Visual-first, voice only for severe cases
- Respects blockers (mid-sentence, emotional disclosure, etc.)

On a call where both people were asked when it may step in (core/step_in.py),
it uses only what both picked ("step_in"): a hostile remark, five minutes
left, a long silence, one person doing most of the talking, drift, and
whether it opens by asking each person. Nothing else is said or shown, and
the short prompts (time, silence, balance, drift) come at most
step_in.MOST_PROMPTS times in step_in.PROMPTS_PER. Safety is always on.

On a call set up before that choice, how active the facilitator is comes from
the talk's setup ("activity"):
- "lead": it opens the call and asks each person in turn (what, and whether
  ground rules come first, depends on the kind of call), then speaks its
  balance, time and drift prompts.
- "background": it speaks only when things get hostile, tense or one-sided,
  and keeps silence and drift prompts off for the first 3 minutes.

In both, a hostile remark (name-calling, insults, contempt, threats) gets a
spoken call-out with no start-up wait, going up in steps when it repeats, and
a mention of violence, abuse or self-harm stops the mediating (on_conduct,
core/referee.py).

In both, it also speaks into some long pauses (pause_tick): after
PAUSE_BEFORE_SPEAKING with nobody talking, and less often in the background.

Intervention Priority Order:
1. Escalation (tension > 0.7 for 30s) - Voice
2. Severe Balance (>70/30 for 5 min) - Voice
3. Time Warning (<5 min remaining) - Visual
4. Silence (>15 seconds) - Visual
5. Mild Balance (>65/35 for 3 min) - Visual
6. Goal Drift (off-goal >2 min) - Visual
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Dict, List, Optional
import uuid

from core import pause_prompt, referee, step_in as step_in_choice

LEAD = "lead"
BACKGROUND = "background"


class InterventionType(str, Enum):
    """Types of AI interventions."""

    BALANCE = "balance"
    SILENCE = "silence"
    GOAL_DRIFT = "goal_drift"
    TIME_WARNING = "time_warning"
    ESCALATION = "escalation"
    ICEBREAKER = "icebreaker"
    OPENING = "opening"  # ground rules and each person's aim, when it leads
    CONDUCT = "conduct"  # a hostile remark, called out
    SAFETY = "safety"  # violence, abuse or self-harm was mentioned


class InterventionModality(str, Enum):
    """How the intervention is delivered."""

    VISUAL = "visual"  # Visual prompt in the UI
    VOICE = "voice"  # Spoken by the AI facilitator


class InterventionPriority(str, Enum):
    """Priority levels for intervention queuing."""

    CRITICAL = "critical"  # Escalation detection
    HIGH = "high"  # Severe balance, voice interventions
    MEDIUM = "medium"  # Time warning, standard balance
    LOW = "low"  # Silence, goal drift


@dataclass
class Intervention:
    """An AI intervention to be delivered to participants.

    Attributes:
        id: Unique identifier for tracking.
        type: Type of intervention (balance, silence, etc.).
        modality: How it's delivered (visual or voice).
        message: The intervention message to display/speak.
        target_participant: ID of participant to address (if applicable).
        priority: Priority level for queuing.
        created_at: When the intervention was created.
        metadata: Additional context (e.g., balance percentages).
    """

    type: InterventionType
    modality: InterventionModality
    message: str
    target_participant: Optional[str] = None
    priority: InterventionPriority = InterventionPriority.MEDIUM
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "id": self.id,
            "type": self.type.value,
            "modality": self.modality.value,
            "message": self.message,
            "target_participant": self.target_participant,
            "priority": self.priority.value,
            "created_at": self.created_at.isoformat(),
            "metadata": self.metadata,
        }


# =============================================================================
# Intervention Templates
# =============================================================================


class InterventionTemplates:
    """Pre-written intervention message templates.

    Templates follow the Diadi voice: warm, neutral, non-judgmental.
    Placeholders:
      - {name}: Target participant's name
      - {minutes}: Time remaining
      - {topic}: Conversation topic/goal
    """

    # Balance interventions
    BALANCE_VISUAL = "{name} hasn't shared their perspective yet"
    BALANCE_VISUAL_ALT = "I notice {name} has been quieter - would you like to share?"
    BALANCE_VOICE = "{name}, we haven't heard much from you. What do you think?"
    BALANCE_VOICE_GENTLE = "{name}, what's your take?"

    # Silence interventions
    SILENCE_VISUAL = "Taking a moment..."
    SILENCE_GENTLE = "It's okay to pause. When you're ready..."

    # Time warning interventions
    TIME_5_MIN = "You have about 5 minutes left."
    TIME_5_MIN_TOPIC = "Five minutes left. What do you want settled before you go?"
    TIME_2_MIN = "About 2 minutes remaining."
    TIME_1_MIN = "One minute left to wrap up."

    # Goal drift interventions
    GOAL_DRIFT_VISUAL = "Shall we return to the topic?"
    # The goal isn't read out: it can be long, and they both know it.
    GOAL_DRIFT_VOICE = (
        "You've moved off what you came to talk about. Back to it, or stay here?"
    )

    # Escalation interventions
    ESCALATION_PAUSE = "Would a short break help?"
    ESCALATION_GROUNDING = (
        "Let's take a moment. Would a brief breathing exercise help before continuing?"
    )
    ESCALATION_ACKNOWLEDGE = (
        "I can see this topic brings up strong feelings. "
        "That's understandable. Would you like to pause?"
    )

    # Icebreaker interventions
    ICEBREAKER_START = (
        "Welcome both. Before we begin, I'd like each of you to "
        "share one thing you appreciate about your relationship."
    )
    ICEBREAKER_GOAL = (
        "To start us off: What would a successful outcome "
        "from this conversation look like for each of you?"
    )


# =============================================================================
# Intervention Engine
# =============================================================================


class InterventionEngine:
    """Decides when and how to intervene during a facilitated talk.

    The engine monitors various talk metrics and determines if an
    intervention is warranted. It implements the minimal intervention
    philosophy: intervene only when genuinely helpful, prefer visual
    over voice, and respect natural conversation flow.

    Configuration (from requirements):
        - MIN_INTERVENTION_INTERVAL: 30 seconds between any interventions
        - COOLDOWN_PERIOD: 2 minutes for same-type interventions
        - FIRST_MINUTES_QUIET: 3 minutes grace period at start
        - SILENCE_THRESHOLD: 15 seconds of silence triggers prompt
        - TIME_WARNING_THRESHOLD: 5 minutes remaining triggers warning

    Intervention Blockers:
        - Mid-sentence (speaker actively talking)
        - Emotional disclosure in progress
        - Repair attempt in progress (apology, reconciliation)
        - Too soon since last intervention
        - First 3 minutes of talk
        - Grief or crisis expression
    """

    # Configurable thresholds
    MIN_INTERVENTION_INTERVAL = timedelta(seconds=30)
    COOLDOWN_PERIOD = timedelta(minutes=2)
    SILENCE_THRESHOLD = timedelta(seconds=15)
    FIRST_MINUTES_QUIET = timedelta(minutes=3)
    QUIET_AT_FIRST = (InterventionType.SILENCE, InterventionType.GOAL_DRIFT)
    # The prompts that count towards step_in.MOST_PROMPTS. Hostile remarks,
    # safety and the opening round don't.
    SHORT_PROMPTS = (
        InterventionType.TIME_WARNING,
        InterventionType.SILENCE,
        InterventionType.BALANCE,
        InterventionType.GOAL_DRIFT,
    )
    # A second flagged line inside this is the same outburst, not a repeat.
    CONDUCT_GAP = timedelta(seconds=20)
    # At most one spoken prompt that isn't urgent in this long, so it doesn't
    # take the call over. The rest are shown on screen instead.
    VOICE_PROMPT_GAP = timedelta(seconds=90)
    # The opening round: how long a pause ends an answer, and how long to
    # wait for one before moving on.
    OPENING_PAUSE_SECS = 2.5
    OPENING_MIN_ANSWER_SECS = 2.0
    OPENING_WAIT_SECS = 25.0
    # Past this much talk with no pause the two are already deep in it, and
    # the round is dropped instead of cutting across them later.
    OPENING_MAX_ANSWER_SECS = 45.0
    OPENING_GIVE_UP_SECS = 120.0
    GOAL_DRIFT_THRESHOLD = timedelta(minutes=2)

    # Speaking into a pause (pause_tick). This is how long nobody, the
    # facilitator included, has to have spoken before it says something.
    PAUSE_BEFORE_SPEAKING = timedelta(seconds=30)
    # Longer after something hard: a line the referee flagged, or a long turn.
    PAUSE_AFTER_HARD = timedelta(seconds=60)
    # A quiet that starts this soon after a flagged line follows from it.
    FLAGGED_RECENTLY = timedelta(seconds=60)
    # Seconds one person talks on to make a long turn, and the longest breath
    # that doesn't end it.
    LONG_TURN_SECS = 45.0
    TURN_BREATH_SECS = 3.0
    # It fills some pauses, not all of them: this long between two...
    PAUSE_PROMPT_GAP = {LEAD: timedelta(minutes=2), BACKGROUND: timedelta(minutes=5)}
    # ...and after this many that nobody answered it stays quiet until
    # somebody talks again.
    PAUSE_MAX_UNANSWERED = {LEAD: 2, BACKGROUND: 1}
    # Seconds of talk that count as an answer, and that show a break the
    # facilitator suggested is over (or was never taken).
    PAUSE_ANSWER_SECS = 2.0
    BREAK_OVER_SECS = referee.BREAK_OVER_SECS

    # Time warning thresholds
    TIME_WARNING_5_MIN = timedelta(minutes=5)
    # "Five minutes left" isn't tried again once there is only this much left.
    TIME_WARNING_TOO_LATE = timedelta(minutes=4)
    TIME_WARNING_2_MIN = timedelta(minutes=2)
    TIME_WARNING_1_MIN = timedelta(minutes=1)

    # Escalation thresholds
    TENSION_THRESHOLD = 0.7
    TENSION_DURATION = timedelta(seconds=30)

    def __init__(
        self,
        talk_id: str,
        talk_start: datetime,
        talk_duration_minutes: int = 30,
        facilitator_config: Optional[Dict[str, Any]] = None,
    ):
        """Initialize the intervention engine.

        Args:
            talk_id: Unique talk identifier.
            talk_start: When the talk started.
            talk_duration_minutes: Planned talk duration.
            facilitator_config: Configuration dict with:
                - interrupt_authority: Can interrupt speakers
                - direct_inquiry: Can ask probing questions
                - silence_detection: React to silence
        """
        self.talk_id = talk_id
        self.talk_start = talk_start
        self.talk_duration = timedelta(minutes=talk_duration_minutes)

        # Facilitator configuration
        config = facilitator_config or {}
        self.interrupt_authority = config.get("interrupt_authority", True)
        self.direct_inquiry = config.get("direct_inquiry", True)
        self.silence_detection = config.get("silence_detection", False)
        # Live analysis switches from the talk's setup.
        self.tension_alerts = config.get("tension_alerts", True)
        self.dialogue_equity = config.get("dialogue_equity", True)
        activity = config.get("activity", LEAD)
        self.activity = getattr(activity, "value", activity) or LEAD
        kind = config.get("kind", referee.DISAGREEMENT)
        self.kind = getattr(kind, "value", kind) or referee.DISAGREEMENT
        # What both people picked, or None on a call set up before the choice.
        picked = config.get("step_in")
        self.step_in = None if picked is None else set(picked)
        # When the short prompts it may speak were spoken.
        self.prompts_spoken: List[datetime] = []

        # Hostile remarks answered so far, when the facilitator last answered
        # one, and when one was last flagged, whether or not it was answered.
        self.conduct_count = 0
        self.last_conduct_at: Optional[datetime] = None
        self.last_flagged_at: Optional[datetime] = None
        # The step that was talked over as it began, if the last one was.
        self.step_talked_over: Optional[str] = None
        self.last_voice_prompt: Optional[datetime] = None
        self.end_requested = False

        # Speaking into a pause.
        self.someone_has_spoken = False
        self.last_pause_prompt: Optional[datetime] = None
        self.pauses_unanswered = 0
        self.talk_since_pause_prompt = 0.0
        self.on_break = False
        self.talk_since_break = 0.0
        # The run of talk now or last heard, and whose it is.
        self.turn_secs = 0.0
        self.turn_quiet = 0.0
        self.turn_of: Optional[str] = None
        self.resumed_at: Optional[datetime] = None

        # The opening round, when it leads: None until the greeting is over.
        self.opening_state: Optional[str] = None if self.leads else "done"
        self.opening_since: Optional[datetime] = None
        self.opening_heard = 0.0
        self.opening_quiet = 0.0
        self.opening_waited = 0.0
        self.opening_names: List[str] = []

        # Intervention tracking
        self.last_intervention: Optional[datetime] = None
        self.last_intervention_by_type: Dict[InterventionType, datetime] = {}
        self.intervention_count = 0
        self.intervention_history: List[Intervention] = []

        # Blocker states
        self.is_mid_sentence = False
        self.emotional_disclosure = False
        self.repair_in_progress = False
        self.crisis_detected = False
        self.is_paused = False
        self.paused_at: Optional[datetime] = None

        # Tracking state for duration-based triggers
        self.tension_start: Optional[datetime] = None
        self.goal_drift_start: Optional[datetime] = None
        self.silence_start: Optional[datetime] = None

        # Set once the bot has said its greeting in the meeting.
        self.bot_has_greeted = False

        # Time warning tracking (only trigger once per threshold)
        self.time_warnings_sent: List[timedelta] = []
        # The five-minute line went unheard and may be said again.
        self.time_line_again = False

        # Participant names for templates
        self.participant_names: Dict[str, str] = {}

    @property
    def leads(self) -> bool:
        """Whether the facilitator leads from the start."""
        if self.step_in is not None:
            return step_in_choice.LEAD in self.step_in
        return self.activity != BACKGROUND

    def allows(self, choice: str) -> bool:
        """Whether both people let it step in for this. A call set up before
        they were asked allows everything its setup turned on."""
        return self.step_in is None or choice in self.step_in

    def _watches_balance(self) -> bool:
        """Both picked it; before the choice, the Talking time switch. What
        both picked counts whatever that switch shows on the page: the opening
        says Diadi may step in for it."""
        if self.step_in is None:
            return bool(self.dialogue_equity)
        return step_in_choice.BALANCE in self.step_in

    def _speaks_into_pauses(self) -> bool:
        """Both picked a long silence; before the choice, Silence Detection."""
        if self.step_in is None:
            return bool(self.silence_detection)
        return step_in_choice.SILENCE in self.step_in

    def prompts_left(self) -> bool:
        """Whether a short prompt may still be spoken: at most MOST_PROMPTS in
        PROMPTS_PER, on a call where both were asked."""
        if self.step_in is None:
            return True
        since = datetime.utcnow() - step_in_choice.PROMPTS_PER
        recent = [at for at in self.prompts_spoken if at > since]
        return len(recent) < step_in_choice.MOST_PROMPTS

    def set_participant_names(self, names: Dict[str, str]) -> None:
        """Set participant ID to name mapping for message templates.

        Args:
            names: Dict mapping participant IDs to display names.
        """
        self.participant_names = names

    def set_blocker(self, blocker: str, active: bool) -> None:
        """Set or clear a blocker condition.

        Args:
            blocker: One of "mid_sentence", "emotional_disclosure",
                     "repair_in_progress", "crisis_detected".
            active: Whether the blocker is currently active.
        """
        if blocker == "mid_sentence":
            self.is_mid_sentence = active
        elif blocker == "emotional_disclosure":
            self.emotional_disclosure = active
        elif blocker == "repair_in_progress":
            self.repair_in_progress = active
        elif blocker == "crisis_detected":
            self.crisis_detected = active

    def pause(self) -> None:
        """Pause the intervention engine (kill switch activated)."""
        if self.paused_at is None:
            self.paused_at = datetime.utcnow()
        self.is_paused = True

    def resume(self) -> None:
        """Resume the intervention engine."""
        self.is_paused = False
        if self.paused_at is not None:
            # The call's timer leaves a pause out, and so does this clock:
            # "five minutes left" has to be true.
            self.talk_start += datetime.utcnow() - self.paused_at
            self.paused_at = None
        # Reset duration trackers to avoid immediate interventions
        self.tension_start = None
        self.goal_drift_start = None
        self.silence_start = None
        # A pause is counted from here, not from before the facilitator was off.
        self.resumed_at = datetime.utcnow()

    def get_talk_elapsed(self) -> timedelta:
        """Get time elapsed since talk start, pauses left out."""
        return (self.paused_at or datetime.utcnow()) - self.talk_start

    def get_time_remaining(self) -> timedelta:
        """Get time remaining in the talk."""
        elapsed = self.get_talk_elapsed()
        remaining = self.talk_duration - elapsed
        return max(remaining, timedelta(0))

    def can_intervene(
        self, intervention_type: Optional[InterventionType] = None
    ) -> bool:
        """Check if intervention is allowed right now.

        Evaluates all blocker conditions and timing constraints.

        Args:
            intervention_type: Optional type to check type-specific cooldown.

        Returns:
            True if intervention is allowed, False otherwise.
        """
        # Kill switch active
        if self.is_paused:
            return False

        now = datetime.utcnow()

        # In the background it leaves the first 3 minutes alone for silence
        # and drift. Tension and balance have their own durations, and a
        # hostile remark never waits (on_conduct).
        if not self.leads and intervention_type in self.QUIET_AT_FIRST:
            if self.get_talk_elapsed() < self.FIRST_MINUTES_QUIET:
                return False

        # While it is still opening the talk it says nothing else.
        if self.opening_state not in (None, "done") and intervention_type not in (
            InterventionType.ESCALATION,
        ):
            return False

        # Global cooldown since last intervention
        if self.last_intervention:
            if (now - self.last_intervention) < self.MIN_INTERVENTION_INTERVAL:
                return False

        # Type-specific cooldown
        if intervention_type and intervention_type in self.last_intervention_by_type:
            last_of_type = self.last_intervention_by_type[intervention_type]
            if (now - last_of_type) < self.COOLDOWN_PERIOD:
                return False

        # Blocker conditions
        if self.is_mid_sentence and self.interrupt_authority is False:
            return False

        if self.emotional_disclosure:
            return False

        if self.repair_in_progress:
            return False

        if self.crisis_detected:
            # Crisis = escalate to human support, not AI intervention
            return False

        return True

    def evaluate(
        self,
        balance_status: str,
        balance_result: Optional[Dict[str, Any]] = None,
        silence_duration: Optional[timedelta] = None,
        tension_score: float = 0.0,
        is_on_goal: bool = True,
        session_goal: str = "",
    ) -> Optional[Intervention]:
        """Evaluate current conditions and return intervention if needed.

        Checks conditions in priority order and returns the highest
        priority intervention that should be triggered.

        Args:
            balance_status: "balanced", "mild_imbalance", or "severe_imbalance".
            balance_result: Full balance data with participant info.
            silence_duration: How long the conversation has been silent.
            tension_score: 0.0-1.0 tension level from sentiment analysis.
            is_on_goal: Whether conversation is on topic.
            session_goal: The session goal for context in messages.

        Returns:
            Intervention object if one should trigger, None otherwise.
        """
        if self.end_requested:
            return None

        # Priority order evaluation
        # 1. Escalation (highest priority). Not a choice on the newer calls:
        # the tension reading is a word list, and nobody agreed to it.
        if self.tension_alerts and self.step_in is None:
            intervention = self._check_escalation(tension_score)
            if intervention:
                return intervention

        # 2. Severe balance (voice intervention)
        if self._watches_balance():
            intervention = self._check_severe_balance(balance_status, balance_result)
            if intervention:
                return intervention

        # 3. Time warnings
        if self.allows(step_in_choice.TIME):
            intervention = self._check_time_warning(session_goal)
            if intervention:
                return intervention

        # 4. Silence detection
        if (
            self.silence_detection
            and self.allows(step_in_choice.SILENCE)
            and silence_duration
        ):
            intervention = self._check_silence(silence_duration)
            if intervention:
                return intervention

        # 5. Mild balance (visual intervention)
        if self._watches_balance():
            intervention = self._check_mild_balance(balance_status, balance_result)
            if intervention:
                return intervention

        # 6. Goal drift
        if self.allows(step_in_choice.DRIFT):
            intervention = self._check_goal_drift(is_on_goal, session_goal)
            if intervention:
                return intervention

        return None

    def _check_escalation(self, tension_score: float) -> Optional[Intervention]:
        """Check for escalation condition.

        Triggers voice intervention when tension > 0.7 for 30+ seconds.
        """
        now = datetime.utcnow()

        if tension_score > self.TENSION_THRESHOLD:
            if self.tension_start is None:
                self.tension_start = now
            elif (now - self.tension_start) >= self.TENSION_DURATION:
                if self.can_intervene(InterventionType.ESCALATION):
                    self._start_break()
                    return self._create_intervention(
                        InterventionType.ESCALATION,
                        InterventionModality.VOICE,
                        InterventionTemplates.ESCALATION_PAUSE,
                        priority=InterventionPriority.CRITICAL,
                        metadata={"tension_score": tension_score},
                    )
        else:
            # Reset tension timer when below threshold
            self.tension_start = None

        return None

    def _check_severe_balance(
        self, balance_status: str, balance_result: Optional[Dict[str, Any]]
    ) -> Optional[Intervention]:
        """Check for severe balance imbalance.

        Triggers voice intervention for >70/30 balance sustained.
        Note: Duration tracking is handled by BalanceTracker.
        """
        if balance_status != "severe_imbalance":
            return None

        if not self.can_intervene(InterventionType.BALANCE):
            return None

        # Get quiet participant name for personalized message
        quiet_name = self._get_quiet_participant_name(balance_result)
        # Where both were asked, it is spoken only while prompts are left.
        modality = (
            InterventionModality.VOICE
            if self.step_in is None
            else self._prompt_modality()
        )
        template = (
            InterventionTemplates.BALANCE_VOICE
            if modality == InterventionModality.VOICE
            else InterventionTemplates.BALANCE_VISUAL
        )
        message = template.format(name=quiet_name)

        return self._create_intervention(
            InterventionType.BALANCE,
            modality,
            message,
            target_participant=balance_result.get("quiet_speaker")
            if balance_result
            else None,
            priority=InterventionPriority.HIGH,
            metadata={
                "balance_status": balance_status,
                "balance_result": balance_result,
            },
        )

    def _check_time_warning(self, session_goal: str) -> Optional[Intervention]:
        """Check if time warning should be shown.

        Triggers at 5 min, 2 min, and 1 min remaining (once each).
        """
        if not self.can_intervene(InterventionType.TIME_WARNING):
            return None

        remaining = self.get_time_remaining()
        if (
            remaining <= self.TIME_WARNING_TOO_LATE
            and self.TIME_WARNING_5_MIN not in self.time_warnings_sent
        ):
            # Something held it up: "five minutes left" is no longer true.
            self.time_warnings_sent.append(self.TIME_WARNING_5_MIN)

        # Check thresholds in order (only one per threshold)
        for threshold, template in [
            (self.TIME_WARNING_5_MIN, InterventionTemplates.TIME_5_MIN_TOPIC),
            (self.TIME_WARNING_2_MIN, InterventionTemplates.TIME_2_MIN),
            (self.TIME_WARNING_1_MIN, InterventionTemplates.TIME_1_MIN),
        ]:
            if remaining <= threshold and threshold not in self.time_warnings_sent:
                self.time_warnings_sent.append(threshold)
                message = template
                if "{topic}" in message:
                    message = message.format(topic=session_goal or "your goal")

                return self._create_intervention(
                    InterventionType.TIME_WARNING,
                    self._time_modality()
                    if threshold == self.TIME_WARNING_5_MIN
                    else InterventionModality.VISUAL,
                    message,
                    priority=InterventionPriority.MEDIUM,
                    metadata={
                        "time_remaining_seconds": remaining.total_seconds(),
                        # Its card has been shown already.
                        "again": self.time_line_again
                        and threshold == self.TIME_WARNING_5_MIN,
                    },
                )

        return None

    def _check_silence(self, silence_duration: timedelta) -> Optional[Intervention]:
        """Check for extended silence.

        Triggers visual prompt when silence > 15 seconds.
        """
        if silence_duration < self.SILENCE_THRESHOLD:
            self.silence_start = None
            return None

        if not self.can_intervene(InterventionType.SILENCE):
            return None

        return self._create_intervention(
            InterventionType.SILENCE,
            InterventionModality.VISUAL,
            InterventionTemplates.SILENCE_VISUAL,
            priority=InterventionPriority.LOW,
            metadata={"silence_seconds": silence_duration.total_seconds()},
        )

    def _check_mild_balance(
        self, balance_status: str, balance_result: Optional[Dict[str, Any]]
    ) -> Optional[Intervention]:
        """Check for mild balance imbalance.

        Triggers visual intervention for >65/35 balance sustained.
        """
        if balance_status != "mild_imbalance":
            return None

        if not self.can_intervene(InterventionType.BALANCE):
            return None

        quiet_name = self._get_quiet_participant_name(balance_result)
        # Leading, it says so aloud; in the background this one is on screen
        # and only a severe imbalance is spoken.
        modality = self._prompt_modality()
        template = (
            InterventionTemplates.BALANCE_VOICE_GENTLE
            if modality == InterventionModality.VOICE
            else InterventionTemplates.BALANCE_VISUAL
        )
        message = template.format(name=quiet_name)

        return self._create_intervention(
            InterventionType.BALANCE,
            modality,
            message,
            target_participant=balance_result.get("quiet_speaker")
            if balance_result
            else None,
            priority=InterventionPriority.MEDIUM,
            metadata={"balance_status": balance_status},
        )

    def _check_goal_drift(
        self, is_on_goal: bool, session_goal: str
    ) -> Optional[Intervention]:
        """Check for goal drift.

        Triggers visual prompt when off-goal for > 2 minutes.
        """
        now = datetime.utcnow()

        if not is_on_goal:
            if self.goal_drift_start is None:
                self.goal_drift_start = now
            elif (now - self.goal_drift_start) >= self.GOAL_DRIFT_THRESHOLD:
                if self.can_intervene(InterventionType.GOAL_DRIFT):
                    modality = self._prompt_modality()
                    return self._create_intervention(
                        InterventionType.GOAL_DRIFT,
                        modality,
                        InterventionTemplates.GOAL_DRIFT_VOICE.format(
                            topic=session_goal or "what you came to talk about"
                        )
                        if modality == InterventionModality.VOICE
                        else InterventionTemplates.GOAL_DRIFT_VISUAL,
                        priority=InterventionPriority.LOW,
                        metadata={"session_goal": session_goal},
                    )
        else:
            # Reset goal drift timer when back on topic
            self.goal_drift_start = None

        return None

    def _time_modality(self) -> InterventionModality:
        """The five-minute line. Where both picked it the opening promised it,
        so other prompts never use up its turn; it comes once a call."""
        if self.step_in is not None:
            return InterventionModality.VOICE
        return self._prompt_modality()

    def _prompt_modality(self) -> InterventionModality:
        """Spoken when it may speak and hasn't just spoken; on screen otherwise.

        It may speak when it leads, on a call set up before the choice, or
        while short prompts are left on one where both picked this prompt (the
        caller only asks then). Also on screen when nobody answered the last
        thing said into a pause.
        """
        if self.step_in is None and not self.leads:
            return InterventionModality.VISUAL
        if self.pauses_unanswered or not self.prompts_left():
            return InterventionModality.VISUAL
        now = datetime.utcnow()
        if (
            self.last_voice_prompt
            and (now - self.last_voice_prompt) < self.VOICE_PROMPT_GAP
        ):
            return InterventionModality.VISUAL
        return InterventionModality.VOICE

    def _other_name(self, speaker_id: Optional[str]) -> str:
        others = [n for pid, n in self.participant_names.items() if pid != speaker_id]
        return others[0] if speaker_id and len(others) == 1 else ""

    def on_conduct(
        self, kind: str, speaker_id: Optional[str] = None
    ) -> Optional[Intervention]:
        """What to say about a hostile remark or a safety concern, if anything.

        The bot reports these once the person has finished the line, so the
        answer is spoken straight away: no start-up wait and no cooldown from
        other prompts. Both people get the same steps, counted per talk.
        Returns None after a safety concern, or for a second flagged line in
        the same outburst. While the talk is paused only a safety concern gets
        an answer: the bot reports one for a line said just before the pause.
        """
        if self.crisis_detected or (self.is_paused and kind != referee.SAFETY):
            return None
        now = datetime.utcnow()

        if kind == referee.SAFETY:
            # Safety comes first: the mediating stops for the rest of the talk.
            self.crisis_detected = True
            self.opening_state = "done"
            return self._create_intervention(
                InterventionType.SAFETY,
                InterventionModality.VOICE,
                referee.SAFETY_NOTE,
                priority=InterventionPriority.CRITICAL,
                metadata={
                    "kind": kind,
                    # What the bot says.
                    "spoken": referee.SAFETY_LINE
                    if self.leads
                    else referee.SAFETY_LINE_SHORT,
                },
            )
        if kind not in referee.HOSTILE or self.end_requested:
            return None
        if not self.allows(step_in_choice.INSULTS):
            return None
        if self.last_conduct_at and (now - self.last_conduct_at) < self.CONDUCT_GAP:
            return None

        self.conduct_count += 1
        self.last_conduct_at = self.last_flagged_at = now
        # A hostile remark ends the opening round: the call is no longer easy.
        self.opening_state = "done"
        step = referee.step_for(self.conduct_count)
        name = self.participant_names.get(speaker_id or "", "")
        spoken = referee.line_for(step, kind, name, self._other_name(speaker_id))
        if step == referee.END:
            self.end_requested = True
        elif step == referee.BREAK:
            self._start_break()
        return self._create_intervention(
            InterventionType.CONDUCT,
            InterventionModality.VOICE,
            referee.fill_need(spoken, ""),
            priority=InterventionPriority.CRITICAL,
            metadata={
                "kind": kind,
                "step": step,
                "count": self.conduct_count,
                # What the bot says; a reframe has a slot only the bot fills.
                "spoken": spoken,
                "end_call": step == referee.END,
            },
        )

    def line_unheard(self, intervention_id: str, begun: bool = False) -> None:
        """The bot never got to say this line, or it was cut at the start
        (``begun``).

        Nobody heard it, so it doesn't count: the next hostile remark gets the
        same step, not the one after, and a short prompt is given back. But a
        step talked over twice as it began does count: otherwise two people who
        never let it finish would hear the same first words for ever. The
        five-minute line may be tried again while it is still about true.
        """
        line = next(
            (i for i in reversed(self.intervention_history) if i.id == intervention_id),
            None,
        )
        if line is None or line.metadata.get("unheard"):
            return
        line.metadata["unheard"] = True
        if line.type == InterventionType.CONDUCT:
            step = line.metadata.get("step")
            if begun and step != referee.END:
                if self.step_talked_over == step:
                    self.step_talked_over = None
                    return
                self.step_talked_over = step
            self.conduct_count = max(self.conduct_count - 1, 0)
            self.last_conduct_at = None
            if step == referee.END:
                self.end_requested = False
            elif step == referee.BREAK:
                self.on_break = False
        elif line.type in self.SHORT_PROMPTS:
            if self.last_voice_prompt == line.created_at:
                self.last_voice_prompt = None
            if line.created_at in self.prompts_spoken:
                self.prompts_spoken.remove(line.created_at)
            if (
                line.type == InterventionType.TIME_WARNING
                and self.get_time_remaining() > self.TIME_WARNING_TOO_LATE
                and self.TIME_WARNING_5_MIN in self.time_warnings_sent
            ):
                self.time_warnings_sent.remove(self.TIME_WARNING_5_MIN)
                self.last_intervention_by_type.pop(line.type, None)
                self.time_line_again = True

    def set_opening_order(self, names: List[str]) -> None:
        """Who is asked first and second in the opening round (may be empty)."""
        self.opening_names = [n for n in names if n][:2]

    def opening_tick(
        self, seconds: float, someone_speaking: bool, bot_speaking: bool
    ) -> Optional[Intervention]:
        """Move the opening round on, called about once a second.

        After the greeting (which carries how the call will go and the first
        question) it waits for an answer and a pause, asks the second person,
        waits again, and hands over. It never speaks while someone is.
        """
        if self.opening_state in ("done",) or self.is_paused:
            return None
        now = datetime.utcnow()
        if self.opening_state is None:
            if self.bot_has_greeted and not bot_speaking:
                self.opening_state = "first"
                self._opening_reset(now)
            elif self.get_talk_elapsed().total_seconds() > self.OPENING_GIVE_UP_SECS:
                self.opening_state = "done"
            return None
        if bot_speaking:
            self._opening_reset(now)
            return None

        if someone_speaking:
            self.opening_heard += seconds
            self.opening_quiet = 0.0
            if self.opening_heard >= self.OPENING_MAX_ANSWER_SECS:
                self.opening_state = "done"
            return None
        self.opening_quiet += seconds
        self.opening_waited += seconds
        waited = self.opening_waited
        answered = (
            self.opening_heard >= self.OPENING_MIN_ANSWER_SECS
            and self.opening_quiet >= self.OPENING_PAUSE_SECS
        )
        if not answered and not (
            self.opening_heard == 0 and waited >= self.OPENING_WAIT_SECS
        ):
            return None

        first, second = (self.opening_names + ["", ""])[:2]
        lines = referee.opening_lines(first, second, self.kind)
        if self.opening_state == "first":
            self.opening_state, message = "second", lines["second"]
        else:
            self.opening_state, message = "done", lines["close"]
        self._opening_reset(now)
        return self._create_intervention(
            InterventionType.OPENING,
            InterventionModality.VOICE,
            message,
            priority=InterventionPriority.MEDIUM,
            metadata={"opening": self.opening_state, "call": self.kind},
        )

    def _opening_reset(self, now: datetime) -> None:
        self.opening_since = now
        self.opening_waited = 0.0
        self.opening_heard = 0.0
        self.opening_quiet = 0.0

    def _start_break(self) -> None:
        """The facilitator has suggested a break: leave the quiet alone."""
        self.on_break = True
        self.talk_since_break = 0.0

    def pause_tick(
        self,
        seconds: float,
        someone_speaking: bool,
        bot_speaking: bool,
        last_heard_at: Optional[datetime],
        speaker: Optional[str] = None,
    ) -> bool:
        """Whether to say something into a long pause now, asked every second.

        ``last_heard_at`` is when anyone, the facilitator included, was last
        heard. True means the bot should be asked for a line; the bot finds the
        words (scripts/diadi_pause.py) and reports back (note_pause_prompt).
        Stays False while the talk is paused, during a break the facilitator
        suggested, after a safety concern and once it is ending the call, and
        when Silence Detection is switched off in the talk's setup.
        """
        if self.is_paused or self.crisis_detected or self.end_requested:
            return False
        if not self._speaks_into_pauses():
            return False
        if someone_speaking:
            if self.turn_quiet > self.TURN_BREATH_SECS or (
                speaker and self.turn_of and speaker != self.turn_of
            ):
                self.turn_secs = 0.0
            self.turn_secs += seconds
            self.turn_quiet = 0.0
            self.turn_of = speaker or self.turn_of
            self.someone_has_spoken = True
            self.talk_since_pause_prompt += seconds
            if self.talk_since_pause_prompt >= self.PAUSE_ANSWER_SECS:
                self.pauses_unanswered = 0
            if self.on_break:
                self.talk_since_break += seconds
                self.on_break = self.talk_since_break < self.BREAK_OVER_SECS
            return False
        self.turn_quiet += seconds
        if bot_speaking or not self.bot_has_greeted or not self.someone_has_spoken:
            return False
        if self.on_break or self.emotional_disclosure or self.repair_in_progress:
            return False

        now = datetime.utcnow()
        if not self.leads and self.get_talk_elapsed() < self.FIRST_MINUTES_QUIET:
            return False
        heard = [
            at for at in (last_heard_at, self.resumed_at, self.last_voice_prompt) if at
        ]
        if not heard:
            return False
        quiet_since = max(heard)
        wait = self.PAUSE_BEFORE_SPEAKING
        if self.turn_secs >= self.LONG_TURN_SECS or (
            self.last_flagged_at
            and quiet_since - self.last_flagged_at <= self.FLAGGED_RECENTLY
        ):
            wait = self.PAUSE_AFTER_HARD
        if now - quiet_since <= wait:
            return False
        activity = LEAD if self.leads else BACKGROUND
        if self.pauses_unanswered >= self.PAUSE_MAX_UNANSWERED[activity]:
            return False
        if (
            self.last_pause_prompt
            and now - self.last_pause_prompt < self.PAUSE_PROMPT_GAP[activity]
        ):
            return False
        if not self.prompts_left():
            return False

        self.last_pause_prompt = now
        self.pauses_unanswered += 1
        self.talk_since_pause_prompt = 0.0
        # Nothing else is said while the bot finds its words, and a pause this
        # long means the opening round is over.
        self.last_intervention = now
        self.opening_state = "done"
        return True

    def note_pause_prompt(self, move: str) -> Intervention:
        """Record that the bot spoke into a pause. Its words stay on the bot."""
        return self._create_intervention(
            InterventionType.SILENCE,
            InterventionModality.VOICE,
            pause_prompt.ON_SCREEN,
            priority=InterventionPriority.LOW,
            metadata={"move": move},
        )

    def pause_prompt_missed(self) -> None:
        """Someone spoke before the bot could: that pause doesn't count."""
        self.last_pause_prompt = None
        self.pauses_unanswered = max(self.pauses_unanswered - 1, 0)

    def create_icebreaker(self, session_goal: str = "") -> Optional[Intervention]:
        """Create an icebreaker intervention for talk start.

        Called explicitly at talk start, not part of regular evaluation.

        Args:
            session_goal: Talk goal for context.

        Returns:
            Icebreaker intervention or None if not appropriate.
        """
        # Icebreakers can happen in the first 3 minutes
        if self.can_intervene(InterventionType.ICEBREAKER):
            return self._create_intervention(
                InterventionType.ICEBREAKER,
                InterventionModality.VOICE,
                InterventionTemplates.ICEBREAKER_GOAL,
                priority=InterventionPriority.MEDIUM,
                metadata={"session_goal": session_goal},
            )
        return None

    def _create_intervention(
        self,
        intervention_type: InterventionType,
        modality: InterventionModality,
        message: str,
        target_participant: Optional[str] = None,
        priority: InterventionPriority = InterventionPriority.MEDIUM,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Intervention:
        """Create and record an intervention.

        Updates tracking state and returns the new intervention.
        """
        now = datetime.utcnow()
        intervention = Intervention(
            type=intervention_type,
            modality=modality,
            message=message,
            target_participant=target_participant,
            priority=priority,
            created_at=now,
            metadata=metadata or {},
        )

        # Update tracking
        self.last_intervention = now
        self.last_intervention_by_type[intervention_type] = now
        self.intervention_count += 1
        self.intervention_history.append(intervention)
        if modality == InterventionModality.VOICE:
            self.last_voice_prompt = now
            if intervention_type in self.SHORT_PROMPTS:
                self.prompts_spoken.append(now)

        return intervention

    def _get_quiet_participant_name(
        self, balance_result: Optional[Dict[str, Any]]
    ) -> str:
        """Get the name of the quieter participant.

        Args:
            balance_result: Balance data with participant info.

        Returns:
            Participant name or "the other person" fallback.
        """
        if not balance_result:
            return "the other person"

        quiet_id = balance_result.get("quiet_speaker")
        if quiet_id and quiet_id in self.participant_names:
            return self.participant_names[quiet_id]

        # Try to get from balance result directly
        participant_a = balance_result.get("participantA", {})
        participant_b = balance_result.get("participantB", {})

        a_pct = participant_a.get("percentage", 50)
        b_pct = participant_b.get("percentage", 50)

        if a_pct < b_pct:
            return participant_a.get("name", "the other person")
        elif b_pct < a_pct:
            return participant_b.get("name", "the other person")

        return "the other person"

    def get_stats(self) -> Dict[str, Any]:
        """Get intervention statistics for the talk.

        Returns:
            Dict with intervention counts and history.
        """
        return {
            "talk_id": self.talk_id,
            "total_interventions": self.intervention_count,
            "intervention_rate_per_30min": self._calculate_intervention_rate(),
            "interventions_by_type": self._count_by_type(),
            "interventions_by_modality": self._count_by_modality(),
            "is_paused": self.is_paused,
            "talk_elapsed_seconds": self.get_talk_elapsed().total_seconds(),
            "time_remaining_seconds": self.get_time_remaining().total_seconds(),
        }

    def _calculate_intervention_rate(self) -> float:
        """Calculate interventions per 30 minutes."""
        elapsed_minutes = self.get_talk_elapsed().total_seconds() / 60
        if elapsed_minutes < 1:
            return 0.0
        return (self.intervention_count / elapsed_minutes) * 30

    def _count_by_type(self) -> Dict[str, int]:
        """Count interventions by type."""
        counts: Dict[str, int] = {}
        for intervention in self.intervention_history:
            type_name = intervention.type.value
            counts[type_name] = counts.get(type_name, 0) + 1
        return counts

    def _count_by_modality(self) -> Dict[str, int]:
        """Count interventions by modality."""
        counts: Dict[str, int] = {}
        for intervention in self.intervention_history:
            modality_name = intervention.modality.value
            counts[modality_name] = counts.get(modality_name, 0) + 1
        return counts

    def get_history(self) -> List[Dict[str, Any]]:
        """Get intervention history as serializable dicts."""
        return [intervention.to_dict() for intervention in self.intervention_history]
