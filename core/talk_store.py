"""Talk storage for Diadi facilitation talks.

Hybrid storage: in-memory dicts for active runtime state (timers, trackers,
WebSocket connections) and SQLite for persistent talk/summary data.
"""

import asyncio
import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional, Set, Tuple

from fastapi import WebSocket
from loguru import logger

from app.diadi_models import Talk, TalkSummary
from core import pause_prompt, referee, step_in
from core.balance_tracker import BalanceTracker
from core.intervention_engine import (
    Intervention,
    InterventionEngine,
    InterventionModality,
    InterventionType,
)
from core.tension import TensionMeter

# In-memory talk storage (Alpha)
# Maps talk_id -> Talk object
TALK_STORE: Dict[str, Talk] = {}

# Talk events for WebSocket broadcast
# Maps talk_id -> list of connected WebSockets
TALK_EVENTS: Dict[str, List[WebSocket]] = {}

# Talk summaries storage (Alpha)
# Maps talk_id -> TalkSummary object
TALK_SUMMARIES: Dict[str, TalkSummary] = {}

# Talk runtime timers
@dataclass
class TalkTimerState:
    started_at: datetime
    paused_at: Optional[datetime] = None
    paused_seconds: float = 0.0

    def elapsed_seconds(self) -> float:
        now = self.paused_at or datetime.utcnow()
        elapsed = (now - self.started_at).total_seconds() - self.paused_seconds
        return max(elapsed, 0.0)

    def pause(self) -> None:
        if self.paused_at is None:
            self.paused_at = datetime.utcnow()

    def resume(self) -> None:
        if self.paused_at is not None:
            self.paused_seconds += (datetime.utcnow() - self.paused_at).total_seconds()
            self.paused_at = None


TALK_TIMER_STATE: Dict[str, TalkTimerState] = {}
TALK_TIMER_TASKS: Dict[str, asyncio.Task] = {}
TALK_INTERVENTION_ENGINES: Dict[str, InterventionEngine] = {}
TALK_BALANCE_TRACKERS: Dict[str, BalanceTracker] = {}
TALK_SPEAKER_MAPS: Dict[str, Dict[str, str]] = {}
# Talks whose balance comes from the meeting's own speaker list: each name the
# meeting shows, and which of the two people it is (None: can't tell).
TALK_MEETING_NAMES: Dict[str, Dict[str, Optional[str]]] = {}
TALK_LAST_SPEECH_AT: Dict[str, datetime] = {}
# Whether the facilitator's own voice is playing in the meeting right now.
TALK_BOT_SPEAKING: Dict[str, bool] = {}
TALK_BOT_LAST_SPOKE_AT: Dict[str, datetime] = {}
# Seconds between the facilitator's closing words being over and the talk
# ending, for the last of the sound to be heard.
END_AFTER_CLOSING_SECS = 2.0
# The longest it waits to hear that they were said.
CLOSING_WORDS_WAIT_SECS = 60.0


@dataclass
class ClosingWords:
    """The words a call is waiting for before Diadi leaves it."""

    line_id: str
    # Whether they were heard, once the bot has reported it.
    said: "asyncio.Future[bool]"
    # Diadi's own decision to leave, not the two people's.
    unless_unheard: bool
    leaving: "Optional[asyncio.Task[None]]" = None


TALK_CLOSING: Dict[str, ClosingWords] = {}
# A safety line the bot has been given: its id, and a future for when it is over.
# Diadi doesn't leave a call, whatever the reason, in the middle of one.
TALK_SAFETY_LINES: Dict[str, "Tuple[str, asyncio.Future[bool]]"] = {}
SAFETY_LINE_WAIT_SECS = 45.0
TALK_IS_SPEAKING: Dict[str, bool] = {}
# Latest tension level the bot sent for each talk, and when (see core/tension.py).
TALK_TENSION: Dict[str, Tuple[float, datetime]] = {}
# Who paused the facilitator ("creator" or "invitee"), and who has since
# asked to resume it. It resumes only once both have asked.
TALK_PAUSED_BY: Dict[str, str] = {}
TALK_RESUME_ASKS: Dict[str, Set[str]] = {}
# Whether the bot last judged the talk to be on its goal, and when.
TALK_ON_GOAL: Dict[str, Tuple[bool, datetime]] = {}
TALK_BALANCE_METRICS: Dict[str, Dict[str, Any]] = {}


# =============================================================================
# Helper Functions for Talk CRUD Operations
# =============================================================================


def get_talk(talk_id: str) -> Optional[Talk]:
    """Retrieve a talk by ID. Checks in-memory first, then SQLite."""
    talk = TALK_STORE.get(talk_id)
    if talk:
        return talk
    # Fall back to database for historical talks
    try:
        import asyncio

        from core.database import load_talk

        loop = asyncio.get_event_loop()
        if loop.is_running():
            # We're inside an async context but called synchronously.
            # Return None here; callers in async routes should use get_talk_async.
            return None
        data = loop.run_until_complete(load_talk(talk_id))
        if data:
            return Talk.model_validate_json(data)
    except Exception:
        pass
    return None


async def get_talk_async(talk_id: str) -> Optional[Talk]:
    """Async version of get_talk. Checks in-memory first, then SQLite."""
    talk = TALK_STORE.get(talk_id)
    if talk:
        return talk
    try:
        from core.database import load_talk

        data = await load_talk(talk_id)
        if data:
            return Talk.model_validate_json(data)
    except Exception:
        pass
    return None


def get_talk_by_invite_token(invite_token: str) -> Optional[Talk]:
    """Retrieve a talk by its invite token (in-memory only for active talks)."""
    for talk in TALK_STORE.values():
        if talk.invite_token == invite_token:
            return talk
    return None


async def get_talk_by_invite_token_async(invite_token: str) -> Optional[Talk]:
    """Async version of get_talk_by_invite_token. Checks in-memory first, then
    SQLite, so an invite link still works for a talk that ended before a
    restart."""
    talk = get_talk_by_invite_token(invite_token)
    if talk:
        return talk
    try:
        from core.database import load_talk_by_invite_token

        data = await load_talk_by_invite_token(invite_token)
        if data:
            return Talk.model_validate_json(data)
    except Exception:
        pass
    return None


def get_talk_by_client_id(client_id: str) -> Optional[Talk]:
    """Retrieve a talk by its Pipecat client ID (in-memory only)."""
    for talk in TALK_STORE.values():
        if talk.client_id == client_id:
            return talk
    return None


def create_talk(talk: Talk) -> Talk:
    """Store a new talk in memory and persist to SQLite."""
    TALK_STORE[talk.id] = talk
    _persist_talk_async(talk)
    return talk


def update_talk(talk_id: str, talk: Talk) -> Optional[Talk]:
    """Update a talk in memory and persist to SQLite."""
    TALK_STORE[talk_id] = talk
    _persist_talk_async(talk)
    return talk


def delete_talk(talk_id: str) -> bool:
    """Delete a talk from memory and SQLite."""
    if talk_id in TALK_STORE:
        del TALK_STORE[talk_id]
        stop_talk_timer(talk_id)
        stop_balance_tracker(talk_id)
        TALK_BALANCE_METRICS.pop(talk_id, None)
        if talk_id in TALK_EVENTS:
            del TALK_EVENTS[talk_id]
        if talk_id in TALK_SUMMARIES:
            del TALK_SUMMARIES[talk_id]
        # Also delete from database
        try:
            import asyncio

            from core.database import delete_talk_from_db

            asyncio.ensure_future(delete_talk_from_db(talk_id))
        except Exception:
            pass
        return True
    return False


async def list_talks_async(
    owner_session_id: Optional[str] = None,
    status: Optional[str] = None,
) -> List[Talk]:
    """List talks from SQLite, filtered by owner and/or status.

    Falls back to in-memory if database is not available.
    """
    try:
        from core.database import load_talks_for_owner

        if owner_session_id:
            rows = await load_talks_for_owner(owner_session_id)
            talks = [Talk.model_validate_json(r) for r in rows]
        else:
            # No owner filter — return in-memory talks
            talks = list(TALK_STORE.values())
    except Exception:
        talks = list(TALK_STORE.values())

    if status:
        talks = [t for t in talks if t.status.value == status]
    talks.sort(key=lambda t: t.created_at, reverse=True)
    return talks


async def talks_for_person(
    session_id: Optional[str], account_id: Optional[str]
) -> List[Talk]:
    """Every talk this person is part of: ones this browser started, and with
    an account, ones they started or were invited to on any device. Saving
    runs in the background, so the in-memory copy of a talk wins."""
    from core.database import load_talks_for_account, load_talks_for_owner

    rows: List[str] = []
    try:
        if session_id:
            rows += await load_talks_for_owner(session_id)
        if account_id:
            rows += await load_talks_for_account(account_id)
    except Exception:
        rows = []
    by_id = {}
    for row in rows:
        talk = Talk.model_validate_json(row)
        by_id[talk.id] = talk
    by_id.update(TALK_STORE)

    def mine(t: Talk) -> bool:
        if session_id and t.owner_session_id == session_id:
            return True
        return bool(account_id) and account_id in (t.owner_account_id, t.invitee_account_id)

    return sorted((t for t in by_id.values() if mine(t)), key=lambda t: t.created_at)


def list_talks(status: Optional[str] = None) -> List[Talk]:
    """Synchronous list of in-memory talks (legacy compatibility)."""
    talks = list(TALK_STORE.values())
    if status:
        talks = [t for t in talks if t.status.value == status]
    talks.sort(key=lambda t: t.created_at, reverse=True)
    return talks


def _persist_talk_async(talk: Talk) -> None:
    """Fire-and-forget persist a talk to SQLite."""
    try:
        import asyncio

        from core.database import persist_talk

        owner = talk.owner_session_id or ""
        asyncio.ensure_future(persist_talk(talk.id, owner, talk.model_dump_json()))
    except Exception as e:
        logger.debug(f"Failed to persist talk {talk.id}: {e}")


# =============================================================================
# Talk Timer Management
# =============================================================================


async def _run_talk_timer(talk_id: str, duration_minutes: int) -> None:
    duration_seconds = max(duration_minutes, 0) * 60

    while True:
        state = TALK_TIMER_STATE.get(talk_id)
        if not state:
            return

        if state.paused_at is None:
            elapsed = state.elapsed_seconds()
            remaining = max(duration_seconds - int(elapsed), 0)

            percent_complete = 0
            if duration_seconds > 0:
                percent_complete = min(
                    int((elapsed / duration_seconds) * 100), 100
                )

            minutes = remaining // 60
            seconds = remaining % 60

            await broadcast_talk_event(
                talk_id,
                "time_remaining",
                {
                    "minutes": minutes,
                    "seconds": seconds,
                    "totalSecondsRemaining": remaining,
                    "percentComplete": percent_complete,
                },
            )

            talk = get_talk(talk_id)
            balance_snapshot = get_balance_snapshot(talk_id)
            if (
                balance_snapshot
                and balance_snapshot.get("status") != "waiting_for_speakers"
                and (talk is None or talk.facilitator.dialogue_equity)
            ):
                await broadcast_talk_event(
                    talk_id,
                    "balance_update",
                    balance_snapshot,
                )
            if talk is not None and talk.facilitator.sentiment_analysis:
                level = get_tension(talk_id)
                await broadcast_talk_event(
                    talk_id,
                    "tone_update",
                    {"level": round(level, 3), "label": tone_label(level)},
                )

            engine = TALK_INTERVENTION_ENGINES.get(talk_id)
            if engine:
                talk_goal = talk.goal if talk else ""
                balance_result = None
                balance_status = "balanced"

                tracker = TALK_BALANCE_TRACKERS.get(talk_id)
                if tracker:
                    if balance_snapshot and balance_snapshot.get("status") != "waiting_for_speakers":
                        balance_result = {
                            **balance_snapshot,
                            "quiet_speaker": tracker.get_quiet_speaker(),
                            "dominant_speaker": tracker.get_dominant_speaker(),
                        }

                    trigger = tracker.check_intervention_trigger()
                    if trigger == "balance":
                        balance_status = "mild_imbalance"
                    elif trigger == "severe_balance":
                        balance_status = "severe_imbalance"

                silence_duration = None
                if not is_anyone_speaking(talk_id):
                    last_spoke_at = get_last_speech_at(talk_id)
                    if last_spoke_at:
                        silence_duration = datetime.utcnow() - last_spoke_at

                opening = engine.opening_tick(
                    1.0, is_anyone_speaking(talk_id), is_bot_speaking(talk_id)
                )
                if opening and talk:
                    await broadcast_talk_event(talk_id, "intervention", opening.to_dict())
                    await speak_intervention(talk, opening)

                intervention = engine.evaluate(
                    balance_status=balance_status,
                    balance_result=balance_result,
                    silence_duration=silence_duration,
                    tension_score=get_tension(talk_id),
                    is_on_goal=get_on_goal(talk_id),
                    session_goal=talk_goal,
                )
                if intervention:
                    if not intervention.metadata.get("again"):
                        await broadcast_talk_event(
                            talk_id, "intervention", intervention.to_dict()
                        )
                    if talk:
                        await speak_intervention(talk, intervention)
                    if tracker and intervention.type == InterventionType.BALANCE:
                        tracker.reset_intervention_timers(
                            spoken=intervention.modality == InterventionModality.VOICE
                        )

                talking = [
                    person
                    for person, spoke in (tracker.speakers if tracker else {}).items()
                    if spoke.is_speaking
                ]
                if talk and engine.pause_tick(
                    1.0,
                    is_anyone_speaking(talk_id),
                    is_bot_speaking(talk_id),
                    get_last_heard_at(talk_id),
                    speaker=talking[0] if len(talking) == 1 else None,
                ):
                    await ask_for_pause_line(talk)

            if remaining <= 0:
                # Time's up: end the talk so the bot leaves the meeting. Ending
                # stops this timer, so it runs as its own task.
                TALK_END_TASKS[talk_id] = asyncio.create_task(end_talk_when_time_is_up(talk_id))
                return

        await asyncio.sleep(1)


async def speak_intervention(talk: Talk, intervention: Intervention) -> None:
    """Have the bot say a voice intervention in the meeting.

    Visual interventions only appear in the web app. A voice one is also
    spoken, if the talk lets the facilitator interrupt; the bot stays quiet
    on its own while the talk is paused.
    """
    if intervention.modality != InterventionModality.VOICE:
        return
    # Refereeing and the opening round don't hang on "interrupt authority":
    # they wait for the speaker to finish, so nobody is cut off. Nor does
    # anything on a call where both people picked when it may step in.
    always = step_in.chosen(talk) or intervention.type in (
        InterventionType.CONDUCT,
        InterventionType.SAFETY,
        InterventionType.OPENING,
    )
    if not always and not talk.facilitator.interrupt_authority:
        return
    # The kind only: with the bot's own "[SPEECH-INJECT]" lines this says what
    # each thing it said in a call was.
    logger.info(f"Talk {talk.id}: speaking a prompt ({intervention.type.value})")
    from app.services.talk_service import talk_service

    message = {
        "action": "speak",
        "text": intervention.metadata.get("spoken") or intervention.message,
        # Hold the line until nobody is mid-sentence.
        "wait": True,
        # The bot reports whether it was heard (record_line_outcome).
        "line_id": intervention.id,
    }
    if intervention.type == InterventionType.SAFETY:
        # Heard to the end, even if someone talks over it, and as soon as
        # nobody is mid-sentence. Pressing Pause meanwhile doesn't stop it.
        message["keep"] = message["urgent"] = message["while_paused"] = True
    elif intervention.metadata.get("end_call"):
        message["closing"] = True
    elif intervention.type == InterventionType.CONDUCT:
        # Fast talk is when it is needed, and a real gap may not come.
        message["soon"] = True
    if intervention.metadata.get("step") == referee.BREAK:
        # The bot waits longer through a silence it asked for.
        message["break"] = True
    await talk_service._notify_pipecat(talk.client_id, message)


def pause_people(talk: Talk) -> List[Dict[str, Any]]:
    """The two people as the bot needs them for a pause line: what to call each
    (Person A and B in Anonymous Mode) and the names the meeting may show."""
    if len(talk.participants) != 2:
        return []
    shown = TALK_MEETING_NAMES.get(talk.id, {})
    names = display_names(talk)
    people = []
    for person in talk.participants:
        say = names[person.id].strip()
        if not talk.facilitator.anonymous_mode:
            say = say.split()[0] if say else ""
        known = [name for name, pid in shown.items() if pid == person.id]
        people.append({"say": say, "names": [person.name, *known]})
    return people


async def ask_for_pause_line(talk: Talk) -> None:
    """Have the bot say something into a long pause.

    Only the bot has what was said, so it is asked for a line rather than
    given one (scripts/diadi_pause.py), and reports back with a
    ``pause_prompt`` event.
    """
    from app.services.talk_service import talk_service

    tracker = TALK_BALANCE_TRACKERS.get(talk.id)
    quiet_id = tracker.get_quiet_speaker() if tracker else None
    ids = [p.id for p in talk.participants]
    people = pause_people(talk)
    # The person who set the call up wrote the goal, so "my" in it is theirs.
    author = next((p.id for p in talk.participants if p.role == "creator"), None)

    def label(person_id: Optional[str]) -> str:
        return "AB"[ids.index(person_id)] if people and person_id in ids else ""

    logger.info(f"Talk {talk.id}: a long pause, asking the bot for a line")
    await talk_service._notify_pipecat(
        talk.client_id,
        {
            "action": "speak_into_pause",
            "people": people,
            "quieter": label(quiet_id),
            "goal_by": label(author),
        },
    )


async def record_pause_prompt(talk_id: str, spoken: bool, move: str, source: str) -> None:
    """What the bot did about a long pause: whether it spoke and the kind of
    line, never the words."""
    logger.info(
        f"Talk {talk_id}: long pause, "
        f"{'spoke' if spoken else 'stayed quiet'} ({move}, {source})"
    )
    engine = TALK_INTERVENTION_ENGINES.get(talk_id)
    if not engine:
        return
    if not spoken:
        if move != pause_prompt.QUIET:
            engine.pause_prompt_missed()
        return
    intervention = engine.note_pause_prompt(move)
    await broadcast_talk_event(talk_id, "intervention", intervention.to_dict())


async def record_conduct(talk_id: str, kind: str, speaker: Optional[str] = None) -> None:
    """A hostile remark or a safety concern the bot heard: answer it now.

    Only the kind and the speaker's name in the meeting arrive, never the
    words. The call-out is spoken at once instead of waiting for the timer,
    and the last step ends the talk after the facilitator's closing words.
    """
    if kind == referee.SAFETY:
        # Noted even when Diadi says nothing (paused, say): the call's words
        # are never sent on. A line first spoken during a pause isn't checked.
        from core import call_summary

        try:
            await call_summary.note_safety(talk_id)
        except Exception as e:
            logger.warning(f"Talk {talk_id}: safety not noted: {type(e).__name__}")
    engine = TALK_INTERVENTION_ENGINES.get(talk_id)
    talk = get_talk(talk_id)
    if not engine or not talk:
        return
    speaker_id = TALK_MEETING_NAMES.get(talk_id, {}).get(speaker or "")
    if speaker and speaker_id is None and len(talk.participants) == 2:
        # Placed only if the name shares a word with one person's; else nameless.
        speaker_id = match_meeting_names(talk.participants, [speaker]).get(speaker)
    intervention = engine.on_conduct(kind, speaker_id)
    if not intervention:
        return
    logger.info(
        f"Talk {talk_id}: {intervention.type.value} "
        f"({kind}, step {intervention.metadata.get('step', '-')})"
    )
    await broadcast_talk_event(talk_id, "intervention", intervention.to_dict())
    if kind == referee.SAFETY:
        said = asyncio.get_running_loop().create_future()
        TALK_SAFETY_LINES[talk_id] = (intervention.id, said)
        await _safety_comes_before_leaving(talk_id)
    if intervention.metadata.get("end_call"):
        wait_for_closing_words(talk_id, intervention.id, unless_unheard=True)
    await speak_intervention(talk, intervention)


def wait_for_closing_words(talk_id: str, line_id: str, unless_unheard: bool) -> None:
    """End the talk once the bot has said its last words (``line_id``). Call it
    before they are sent. With ``unless_unheard`` the talk goes on if it never
    got to say them: nobody has been told that it is leaving."""
    if talk_id in TALK_END_TASKS:
        if not unless_unheard and talk_id in TALK_CLOSING:
            # It was leaving on its own account, and now they ask for it too.
            TALK_CLOSING[talk_id].unless_unheard = False
        return
    closing = TALK_CLOSING[talk_id] = ClosingWords(
        line_id, asyncio.get_running_loop().create_future(), unless_unheard
    )
    closing.leaving = asyncio.create_task(end_talk_after_closing(talk_id))
    TALK_END_TASKS[talk_id] = closing.leaving


async def _safety_line_over(talk_id: str) -> None:
    """Wait, for a while, for a safety line the bot is saying or about to."""
    _line_id, said = TALK_SAFETY_LINES.get(talk_id, ("", None))
    if said is not None:
        await asyncio.wait([said], timeout=SAFETY_LINE_WAIT_SECS)
        TALK_SAFETY_LINES.pop(talk_id, None)


async def _safety_comes_before_leaving(talk_id: str) -> None:
    """A safety line is due while Diadi is on its way out. If leaving was its
    own idea it stays, silent, as after any safety concern. If they asked it to
    end the call it still does, but not before the safety line is over."""
    closing = TALK_CLOSING.get(talk_id)
    if closing is None or not closing.unless_unheard:
        return  # Leaving waits for the line by itself (_safety_line_over).
    TALK_CLOSING.pop(talk_id, None)
    if closing.leaving is not None:
        closing.leaving.cancel()
    # Not an end for another reason, like the time running out.
    if TALK_END_TASKS.get(talk_id) is closing.leaving:
        TALK_END_TASKS.pop(talk_id, None)
    engine = TALK_INTERVENTION_ENGINES.get(talk_id)
    if engine:
        engine.end_requested = False
    await broadcast_talk_event(
        talk_id, "intervention_closed", {"interventionId": closing.line_id}
    )


async def record_line_outcome(
    talk_id: str, line_id: str, heard: bool, begun: bool = False
) -> None:
    """Whether a line the server gave the bot was heard, as the bot reports it,
    or was at least begun."""
    engine = TALK_INTERVENTION_ENGINES.get(talk_id)
    if engine and not heard:
        logger.info(f"Talk {talk_id}: a line wasn't heard, so it doesn't count")
        engine.line_unheard(line_id, begun)
    closing = TALK_CLOSING.get(talk_id)
    if closing and closing.line_id == line_id and not closing.said.done():
        closing.said.set_result(heard)
    safety_id, said = TALK_SAFETY_LINES.get(talk_id, ("", None))
    if said is not None and safety_id == line_id and not said.done():
        said.set_result(heard)


async def end_talk_after_closing(talk_id: str) -> None:
    """End a talk the facilitator has just closed, once it has said so."""
    import os

    from app.services.talk_service import talk_service
    from core import stage

    try:
        closing = TALK_CLOSING[talk_id]
        try:
            heard = await asyncio.wait_for(closing.said, CLOSING_WORDS_WAIT_SECS)
        except asyncio.TimeoutError:
            heard = True  # no word from the bot: don't stay for ever
        if closing.unless_unheard and not heard:
            logger.info(f"Talk {talk_id}: goes on, its closing words weren't heard")
            await stage.acknowledge(talk_id, closing.line_id)
            await broadcast_talk_event(
                talk_id, "intervention_closed", {"interventionId": closing.line_id}
            )
            return
        await _safety_line_over(talk_id)
        await asyncio.sleep(END_AFTER_CLOSING_SECS)
        await _safety_line_over(talk_id)
        # From here nothing calls it off half way.
        TALK_CLOSING.pop(talk_id, None)
        await talk_service.end_talk(talk_id, os.getenv("MEETING_BAAS_API_KEY", ""))
        logger.info(f"Talk {talk_id} ended: the facilitator closed it")
    except Exception as e:
        logger.error(f"Talk {talk_id}: failed to end after closing: {e}")
    finally:
        # A safety line may have put another wait in this one's place.
        if TALK_END_TASKS.get(talk_id) is asyncio.current_task():
            TALK_CLOSING.pop(talk_id, None)
            TALK_END_TASKS.pop(talk_id, None)


def record_bot_speaking(talk_id: str, is_speaking: bool) -> None:
    """Whether the facilitator's voice is playing, as the bot reports it."""
    TALK_BOT_SPEAKING[talk_id] = is_speaking
    TALK_BOT_LAST_SPOKE_AT[talk_id] = datetime.utcnow()
    engine = TALK_INTERVENTION_ENGINES.get(talk_id)
    if engine and is_speaking:
        engine.bot_has_greeted = True


def is_bot_speaking(talk_id: str) -> bool:
    return TALK_BOT_SPEAKING.get(talk_id, False)


async def end_talk_when_time_is_up(talk_id: str) -> None:
    """End a talk whose time ran out, as the end button would."""
    import os

    from app.services.talk_service import talk_service

    try:
        await _safety_line_over(talk_id)
        await talk_service.end_talk(talk_id, os.getenv("MEETING_BAAS_API_KEY", ""))
        logger.info(f"Talk {talk_id} ended: its time ran out")
    except Exception as e:
        logger.error(f"Talk {talk_id}: failed to end when time ran out: {e}")
    finally:
        TALK_END_TASKS.pop(talk_id, None)


async def end_talk_after_call_ended(talk_id: str, reason: str) -> None:
    """End a talk whose bot is already out of the meeting (removed, call
    over, or never got in), so the talk doesn't sit in progress forever."""
    from app.services.talk_service import talk_service

    try:
        await talk_service.end_talk(talk_id, "", bot_already_gone=True)
        logger.info(f"Talk {talk_id} ended: the bot is out of the meeting ({reason})")
    except ValueError as e:
        # Not in progress or paused: nothing to end.
        logger.info(f"Talk {talk_id}: not ended after the call ended: {e}")
    except Exception as e:
        logger.error(f"Talk {talk_id}: failed to end after the call ended: {e}")
    finally:
        TALK_END_TASKS.pop(talk_id, None)


def schedule_talk_end_after_call_ended(talk_id: str, reason: str) -> None:
    """Run end_talk_after_call_ended in the background, once per talk."""
    if talk_id in TALK_END_TASKS:
        return
    TALK_END_TASKS[talk_id] = asyncio.create_task(
        end_talk_after_call_ended(talk_id, reason)
    )


# Ends started in the background, kept so they are not garbage-collected mid-run.
TALK_END_TASKS: Dict[str, "asyncio.Task[None]"] = {}


def _cancel_talk_timer(talk_id: str) -> None:
    task = TALK_TIMER_TASKS.pop(talk_id, None)
    if task and not task.done():
        task.cancel()


def start_talk_timer(talk_id: str, duration_minutes: int) -> None:
    _cancel_talk_timer(talk_id)
    TALK_TIMER_STATE[talk_id] = TalkTimerState(started_at=datetime.utcnow())
    TALK_TIMER_TASKS[talk_id] = asyncio.create_task(
        _run_talk_timer(talk_id, duration_minutes)
    )


def pause_talk_timer(talk_id: str) -> None:
    state = TALK_TIMER_STATE.get(talk_id)
    if state:
        state.pause()
    engine = TALK_INTERVENTION_ENGINES.get(talk_id)
    if engine:
        engine.pause()


def resume_talk_timer(talk_id: str) -> None:
    state = TALK_TIMER_STATE.get(talk_id)
    if state:
        state.resume()
    engine = TALK_INTERVENTION_ENGINES.get(talk_id)
    if engine:
        engine.resume()


def stop_talk_timer(talk_id: str) -> None:
    _cancel_talk_timer(talk_id)
    TALK_TIMER_STATE.pop(talk_id, None)


ANONYMOUS_NAMES = {"creator": "Person A", "invitee": "Person B"}


def display_names(talk: Talk) -> Dict[str, str]:
    """The names the facilitator uses, by participant id: their own names, or
    Person A and Person B in Anonymous Mode."""
    if talk.facilitator.anonymous_mode:
        return {
            p.id: ANONYMOUS_NAMES.get(p.role, "Person") for p in talk.participants
        }
    return {p.id: p.name for p in talk.participants}


def opening_order(talk: Talk) -> List[str]:
    """Who the facilitator asks first when it opens the talk: the person who
    was invited, then the one who set the goal. Empty in Anonymous Mode, where
    it asks who would like to start."""
    if talk.facilitator.anonymous_mode or len(talk.participants) != 2:
        return []
    people = sorted(talk.participants, key=lambda p: p.role != "invitee")
    return [p.name.split()[0] if p.name.strip() else "" for p in people]


def tone_label(level: float) -> str:
    """Plain words for a tension level from core.tension."""
    if level >= 0.7:
        return "tense"
    if level >= 0.35:
        return "warming"
    return "calm"


def start_intervention_engine(talk: Talk) -> None:
    engine = InterventionEngine(
        talk_id=talk.id,
        talk_start=datetime.utcnow(),
        talk_duration_minutes=talk.duration_minutes,
        facilitator_config={
            "interrupt_authority": talk.facilitator.interrupt_authority,
            "direct_inquiry": talk.facilitator.direct_inquiry,
            "silence_detection": talk.facilitator.silence_detection,
            "tension_alerts": talk.facilitator.tension_alerts,
            "dialogue_equity": talk.facilitator.dialogue_equity,
            "activity": talk.facilitator.activity,
            "kind": talk.facilitator.kind,
            # What both people let it step in for; None on older calls.
            "step_in": step_in.agreed(talk),
        },
    )
    engine.set_participant_names(display_names(talk))
    engine.set_opening_order(opening_order(talk))
    TALK_INTERVENTION_ENGINES[talk.id] = engine


def stop_intervention_engine(talk_id: str) -> None:
    TALK_INTERVENTION_ENGINES.pop(talk_id, None)
    _line_id, said = TALK_SAFETY_LINES.pop(talk_id, ("", None))
    if said is not None:
        said.cancel()  # Nothing waits for it once the call is over.


def get_intervention_history(talk_id: str) -> Optional[List[Dict[str, Any]]]:
    """Return intervention history for a talk if available."""
    engine = TALK_INTERVENTION_ENGINES.get(talk_id)
    if not engine:
        return None
    return engine.get_history()


def start_balance_tracker(talk: Talk) -> None:
    """Initialize talk balance tracking for a talk."""
    TALK_BALANCE_TRACKERS[talk.id] = BalanceTracker(talk.id)
    TALK_SPEAKER_MAPS[talk.id] = {}
    TALK_MEETING_NAMES.pop(talk.id, None)
    TALK_LAST_SPEECH_AT[talk.id] = datetime.utcnow()
    TALK_IS_SPEAKING[talk.id] = False


def stop_balance_tracker(talk_id: str) -> None:
    """Stop and clean up balance tracking state."""
    TALK_BALANCE_TRACKERS.pop(talk_id, None)
    TALK_SPEAKER_MAPS.pop(talk_id, None)
    TALK_MEETING_NAMES.pop(talk_id, None)
    TALK_LAST_SPEECH_AT.pop(talk_id, None)
    TALK_IS_SPEAKING.pop(talk_id, None)
    TALK_TENSION.pop(talk_id, None)
    TALK_BOT_SPEAKING.pop(talk_id, None)
    TALK_BOT_LAST_SPOKE_AT.pop(talk_id, None)
    TALK_ON_GOAL.pop(talk_id, None)


def get_balance_tracker(talk_id: str) -> Optional[BalanceTracker]:
    """Return the BalanceTracker for a talk if available."""
    return TALK_BALANCE_TRACKERS.get(talk_id)


def get_last_speech_at(talk_id: str) -> Optional[datetime]:
    """Return the last time a participant spoke in the talk."""
    return TALK_LAST_SPEECH_AT.get(talk_id)


def get_last_heard_at(talk_id: str) -> Optional[datetime]:
    """When anyone was last heard, the facilitator included."""
    times = [TALK_LAST_SPEECH_AT.get(talk_id), TALK_BOT_LAST_SPOKE_AT.get(talk_id)]
    return max((at for at in times if at), default=None)


def _resolve_speaker_id(talk_id: str, speaker_label: str) -> Optional[str]:
    mapping = TALK_SPEAKER_MAPS.setdefault(talk_id, {})
    if speaker_label in mapping:
        return mapping[speaker_label]

    talk = get_talk(talk_id)
    if not talk:
        return None

    assigned = set(mapping.values())
    for participant in talk.participants:
        if participant.id not in assigned:
            mapping[speaker_label] = participant.id
            return participant.id

    # A label beyond the two people could be either of them, or someone else in
    # the room. Counting it as the first person's made them seem to dominate.
    return None


def record_speaker_activity(
    talk_id: str, speaker_label: str, is_speaking: bool
) -> Optional[BalanceTracker]:
    """Update balance tracker with per-speaker activity."""
    tracker = TALK_BALANCE_TRACKERS.get(talk_id)
    if not tracker:
        return None

    participant_id = _resolve_speaker_id(talk_id, speaker_label)
    if not participant_id:
        return None

    tracker.update_speaker(participant_id, is_speaking)
    if is_speaking:
        TALK_LAST_SPEECH_AT[talk_id] = datetime.utcnow()

    TALK_IS_SPEAKING[talk_id] = any(
        metrics.is_speaking for metrics in tracker.speakers.values()
    )

    return tracker


def unaccented(text: str) -> str:
    """The text without accents: transcribers and meetings often drop them."""
    return "".join(
        c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)
    )


def match_meeting_names(
    participants: List[Any], names: List[str]
) -> Dict[str, Optional[str]]:
    """Which of the two people each name in the meeting is.

    A name is the person whose name it shares the most words with. If one is
    left without a name and one name without a person, they go together; with
    no match at all, two names go in the order given. Anyone else is None.
    """

    def words(name: str) -> Set[str]:
        plain = unaccented(name).lower()
        return {w for w in re.findall(r"\w+", plain) if len(w) > 1}

    found: Dict[str, Optional[str]] = {name: None for name in names}
    for name in names:
        shared = [len(words(name) & words(p.name)) for p in participants]
        if max(shared) and shared.count(max(shared)) == 1:
            found[name] = participants[shared.index(max(shared))].id
    free = [p for p in participants if p.id not in found.values()]
    left = [name for name in names if found[name] is None]
    if len(left) == len(free):
        for name, person in zip(left, free):
            found[name] = person.id
    return found


def record_meeting_speakers(talk_id: str, speaking: Dict[str, bool]) -> None:
    """Talk time from the meeting's own list of who is speaking.

    The meeting knows who is who. The transcriber's labels are only a guess
    from the sound, and it can split or merge two voices, so once this list
    places both people it replaces them (see record_speaker_durations). A
    name missing from the list is not speaking.
    """
    tracker = TALK_BALANCE_TRACKERS.get(talk_id)
    talk = get_talk(talk_id)
    if not tracker or not talk or len(talk.participants) != 2:
        return
    known = TALK_MEETING_NAMES.get(talk_id, {})
    if any(name not in known for name in speaking):
        found = match_meeting_names(talk.participants, list({**known, **speaking}))
        if {p.id for p in talk.participants} - set(found.values()):
            if not known:
                return
            # Someone else joined: the two already placed stay as they were.
            found = {**dict.fromkeys(speaking), **known}
        if not known:
            # Drop what the labels had guessed before the list arrived.
            tracker.speakers.clear()
        TALK_MEETING_NAMES[talk_id] = known = found
    if not known:
        return
    for participant in talk.participants:
        tracker.update_speaker(
            participant.id,
            any(speaking.get(n) for n, pid in known.items() if pid == participant.id),
        )
    if any(speaking.values()):
        TALK_LAST_SPEECH_AT[talk_id] = datetime.utcnow()


def record_speech_activity(talk_id: str, is_speaking: bool) -> None:
    """Track generic speech activity for silence detection.

    Stopping counts too: silence runs from the end of what someone said, not
    from when they started.
    """
    TALK_IS_SPEAKING[talk_id] = is_speaking
    TALK_LAST_SPEECH_AT[talk_id] = datetime.utcnow()


def record_tension(talk_id: str, level: float) -> None:
    """Keep the tension level the bot measured, clamped to 0..1."""
    TALK_TENSION[talk_id] = (min(max(float(level), 0.0), 1.0), datetime.utcnow())


def get_tension(talk_id: str, now: Optional[datetime] = None) -> float:
    """Current tension for a talk, fading while no new level arrives.

    Fades at the bot meter's own half-life, so a talk that has gone quiet
    after a heated stretch does not keep counting as tense.
    """
    entry = TALK_TENSION.get(talk_id)
    if not entry:
        return 0.0
    level, at = entry
    elapsed = max(((now or datetime.utcnow()) - at).total_seconds(), 0.0)
    return level * math.pow(0.5, elapsed / TensionMeter.HALF_LIFE)


# The bot checks about once a minute; an answer older than this no longer
# says anything about the talk, so it counts as on goal.
GOAL_ANSWER_TTL_SECS = 150


def record_on_goal(talk_id: str, on_goal: bool) -> None:
    """Keep the bot's latest judgement of whether the talk is on its goal."""
    TALK_ON_GOAL[talk_id] = (bool(on_goal), datetime.utcnow())


def get_on_goal(talk_id: str, now: Optional[datetime] = None) -> bool:
    """True unless the bot recently said the talk has left its goal."""
    entry = TALK_ON_GOAL.get(talk_id)
    if not entry:
        return True
    on_goal, at = entry
    if ((now or datetime.utcnow()) - at).total_seconds() > GOAL_ANSWER_TTL_SECS:
        return True
    return on_goal


def record_speaker_durations(
    talk_id: str, durations_ms: Dict[str, int]
) -> Optional[BalanceTracker]:
    """Update balance tracker with diarized speaker durations.

    Only until the meeting's own speaker list has placed both people.
    """
    tracker = TALK_BALANCE_TRACKERS.get(talk_id)
    if not tracker:
        return None
    if talk_id in TALK_MEETING_NAMES:
        return tracker

    updated = False
    for speaker_label, duration_ms in durations_ms.items():
        participant_id = _resolve_speaker_id(talk_id, str(speaker_label))
        if not participant_id:
            continue
        tracker.add_speaking_duration(participant_id, duration_ms)
        updated = True

    if updated:
        TALK_LAST_SPEECH_AT[talk_id] = datetime.utcnow()

    return tracker


def is_anyone_speaking(talk_id: str) -> bool:
    """Return True if anyone is currently speaking in the talk."""
    return TALK_IS_SPEAKING.get(talk_id, False)


def get_balance_snapshot(talk_id: str) -> Optional[Dict[str, Any]]:
    """Return the latest balance snapshot with participant names."""
    tracker = TALK_BALANCE_TRACKERS.get(talk_id)
    talk = get_talk(talk_id)
    if not tracker or not talk:
        return None

    balance = tracker.get_balance()
    if balance.waiting_for_speakers:
        return {"status": "waiting_for_speakers"}

    names = display_names(talk)
    payload = balance.to_dict()
    payload["participantA"]["name"] = names.get(
        balance.participant_a_id, "Participant A"
    )
    payload["participantB"]["name"] = names.get(
        balance.participant_b_id, "Participant B"
    )
    # The speaking timer: each person's talk time so far, in seconds.
    for key, pid in (
        ("participantA", balance.participant_a_id),
        ("participantB", balance.participant_b_id),
    ):
        payload[key]["seconds"] = int(tracker.get_current_speaking_time(pid) / 1000)
    return payload


def store_balance_metrics(talk_id: str, metrics: Dict[str, Any]) -> None:
    """Persist final balance metrics for summaries."""
    TALK_BALANCE_METRICS[talk_id] = metrics


def get_balance_metrics(talk_id: str) -> Optional[Dict[str, Any]]:
    """Return persisted balance metrics if available."""
    return TALK_BALANCE_METRICS.get(talk_id)


# =============================================================================
# WebSocket Event Connection Management
# =============================================================================


# Connections (by id(), a WebSocket can't be hashed) of the invited person.
_INVITEE_CONNECTIONS: Set[int] = set()


def invitee_view(event_type: str, data: dict) -> Optional[dict]:
    """An event as the invited person's page gets it, or None for not at all.

    Their page shows the facilitator's cards and whether it is paused. Balance,
    tone and the numbers and names an intervention carries stay with the person
    who set the call up.
    """
    if event_type == "session_state":
        keep = ("status", "facilitatorPaused", "aiStatus")
        return {key: data[key] for key in keep if key in data}
    if event_type == "intervention_closed":
        return data
    if event_type != "intervention":
        return None
    step = (data.get("metadata") or {}).get("step")
    return {
        **{k: data.get(k) for k in ("id", "type", "modality", "message", "created_at")},
        "metadata": {"step": step} if step else {},
    }


def register_event_connection(
    talk_id: str, websocket: WebSocket, invitee: bool = False
) -> None:
    """Register a WebSocket connection for talk events.

    Args:
        talk_id: The talk identifier.
        websocket: The WebSocket connection to register.
        invitee: Whether it is the invited person, who gets less.
    """
    if invitee:
        _INVITEE_CONNECTIONS.add(id(websocket))
    if talk_id not in TALK_EVENTS:
        TALK_EVENTS[talk_id] = []
    TALK_EVENTS[talk_id].append(websocket)


def unregister_event_connection(talk_id: str, websocket: WebSocket) -> None:
    """Unregister a WebSocket connection from talk events.

    Args:
        talk_id: The talk identifier.
        websocket: The WebSocket connection to unregister.
    """
    _INVITEE_CONNECTIONS.discard(id(websocket))
    if talk_id in TALK_EVENTS:
        try:
            TALK_EVENTS[talk_id].remove(websocket)
        except ValueError:
            pass  # WebSocket not in list


def get_event_connections(talk_id: str) -> List[WebSocket]:
    """Get all WebSocket connections for a talk.

    Args:
        talk_id: The talk identifier.

    Returns:
        List of WebSocket connections for the talk.
    """
    return TALK_EVENTS.get(talk_id, [])


async def broadcast_talk_event(
    talk_id: str, event_type: str, data: dict
) -> None:
    """Broadcast an event to all connected clients for a talk.

    Args:
        talk_id: The talk identifier.
        event_type: The type of event (e.g., "session_state", "balance_update").
        data: The event data to broadcast.
    """
    from datetime import datetime

    connections = get_event_connections(talk_id)
    event = {
        "type": event_type,
        "data": data,
        "timestamp": datetime.utcnow().isoformat(),
    }
    theirs = invitee_view(event_type, data)
    for ws in connections:
        sent = event
        if id(ws) in _INVITEE_CONNECTIONS:
            if theirs is None:
                continue
            sent = {**event, "data": theirs}
        try:
            await ws.send_json(sent)
        except Exception:
            # Connection closed, will be cleaned up on disconnect
            pass
    # The facilitator's video tile follows the same events (core/stage.py).
    from core import stage

    try:
        await stage.on_talk_event(talk_id, event_type, data)
    except Exception as e:
        logger.warning(f"Talk {talk_id}: the video tile didn't update: {e}")


async def close_event_connections(talk_id: str) -> None:
    """Close all event WebSocket connections for a talk.

    This should be called after a talk ends to properly close all
    WebSocket connections with code 1000, preventing reconnection attempts.

    Args:
        talk_id: The talk identifier.
    """
    connections = TALK_EVENTS.pop(talk_id, [])
    for ws in connections:
        _INVITEE_CONNECTIONS.discard(id(ws))
        try:
            await ws.close(code=1000, reason="Call ended")
        except Exception:
            pass  # Connection already closed


# =============================================================================
# Talk Summary Storage
# =============================================================================


def store_summary(talk_id: str, summary: TalkSummary) -> TalkSummary:
    """Store a talk summary in memory and persist to SQLite."""
    TALK_SUMMARIES[talk_id] = summary
    try:
        import asyncio

        from core.database import persist_talk_summary

        asyncio.ensure_future(persist_talk_summary(talk_id, summary.model_dump_json()))
    except Exception as e:
        logger.debug(f"Failed to persist summary for talk {talk_id}: {e}")
    return summary


def get_summary(talk_id: str) -> Optional[TalkSummary]:
    """Retrieve a talk summary. Checks in-memory first, then SQLite."""
    summary = TALK_SUMMARIES.get(talk_id)
    if summary:
        return summary
    # Fall back to database
    try:
        import asyncio

        from core.database import load_talk_summary

        loop = asyncio.get_event_loop()
        if loop.is_running():
            return None
        data = loop.run_until_complete(load_talk_summary(talk_id))
        if data:
            return TalkSummary.model_validate_json(data)
    except Exception:
        pass
    return None


async def get_summary_async(talk_id: str) -> Optional[TalkSummary]:
    """Async version of get_summary."""
    summary = TALK_SUMMARIES.get(talk_id)
    if summary:
        return summary
    try:
        from core.database import load_talk_summary

        data = await load_talk_summary(talk_id)
        if data:
            return TalkSummary.model_validate_json(data)
    except Exception:
        pass
    return None


def _delete_bot_files(*ids) -> None:
    """The bot's transcript and ready signal on disk, for a deleted talk."""
    import os
    import re

    from utils.runtime import get_state_dir

    state_dir = get_state_dir()
    for bot_file_id in ids:
        # Our own uuids; anything else is not a file name we made.
        if not bot_file_id or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", str(bot_file_id)):
            continue
        for folder, suffix in (("transcripts", ".json"), ("ready_signals", ".ready")):
            path = os.path.join(state_dir, folder, f"{bot_file_id}{suffix}")
            try:
                os.remove(path)
            except FileNotFoundError:
                pass
            except OSError as e:
                logger.warning(f"Could not delete {folder} file for a deleted talk: {e}")


async def forget_talk(talk_id: str) -> None:
    """Delete a talk and everything kept with it (summary, follow-ups,
    check-ins, notes, emails), from memory and from the database. The pair's
    WhatsApp numbers go too, and Diadi stops syncing their chat."""
    from core.database import delete_talk_from_db

    talk = await get_talk_async(talk_id)
    if talk is not None:
        _delete_bot_files(talk.client_id, talk.bot_id)
        from app.services import whatsapp_service

        await whatsapp_service.safely(whatsapp_service.forget_talk(talk))
    for store in (
        TALK_STORE, TALK_SUMMARIES, TALK_BALANCE_METRICS, TALK_TENSION, TALK_ON_GOAL,
        TALK_PAUSED_BY, TALK_RESUME_ASKS,
    ):
        store.pop(talk_id, None)
    stop_talk_timer(talk_id)
    stop_balance_tracker(talk_id)
    stop_intervention_engine(talk_id)
    TALK_EVENTS.pop(talk_id, None)
    try:
        await delete_talk_from_db(talk_id)
    except RuntimeError:
        # No database (some tests run without one).
        pass


def delete_summary(talk_id: str) -> bool:
    """Delete a talk summary by talk ID.

    Args:
        talk_id: The talk identifier.

    Returns:
        True if the summary was deleted, False if not found.
    """
    if talk_id in TALK_SUMMARIES:
        del TALK_SUMMARIES[talk_id]
        return True
    return False
