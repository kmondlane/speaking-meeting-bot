"""Telling everyone on a Diadi call that it is recorded and transcribed.

MeetingBaas, which puts Diadi in the meeting, records every call and has it
transcribed. The two people agree to that in Diadi before the call can start
(Participant.recording_agreed_at). Anyone else who opens the meeting link never
sees Diadi's pages, so Diadi says it in the meeting: in its greeting, which is
also posted in the meeting chat (in a shorter form), and again when somebody new
shows up. That
tells them; it can't get their agreement first (docs/diadi-recording.md).
"""

import asyncio
import json
import os
from typing import Dict, Optional, Set

from loguru import logger

from core.referee import INTRODUCTION

# Said and posted in the chat with the greeting.
RECORDING_NOTICE = (
    "This call is being recorded and transcribed. "
    "If you don't agree to that, please leave the call now."
)
# Said and posted when somebody joins later.
# Whoever it is may have missed the greeting, so it says who is speaking too.
_JOINED = f"For anyone who just joined: {INTRODUCTION}"
JOINED_LATER_NOTICE = f"{_JOINED} {RECORDING_NOTICE}"

# People arriving together hear it once.
WAIT_FOR_OTHERS_SECONDS = 3.0

# Talk id -> every name its meeting has shown so far.
_seen: Dict[str, Set[str]] = {}
_tasks: Dict[str, asyncio.Task] = {}
_sending: Set[asyncio.Task] = set()
# Talks whose bot has been told that both people are in the meeting.
_told_everyone_here: Set[str] = set()


def people_in_meeting(
    talk_id: str, client_id: Optional[str], names: Set[str]
) -> bool:
    """Note who is in the meeting; True if that set off a new notice.

    The first people seen are there for the greeting. A name that comes back
    has been told already.
    """
    seen = _seen.get(talk_id)
    if seen is None:
        if names:
            _seen[talk_id] = set(names)
        return False
    new = names - seen
    if not new:
        return False
    seen |= new
    if talk_id in _tasks:
        return False  # one is about to be said, and they will hear it
    task = asyncio.create_task(_tell(talk_id, client_id))
    _tasks[talk_id] = task
    task.add_done_callback(lambda _done: _tasks.pop(talk_id, None))
    return True


def handle_meeting_people(text: str, client_id: str, bot_name: Optional[str]) -> None:
    """MeetingBaas's list of who is in the meeting, a JSON list of
    {"name", "id", "timestamp", "isSpeaking"}. Does nothing for other bots."""
    # Imported here: core.talk_store loads the app, which loads this module.
    from core.talk_store import get_talk_by_client_id

    talk = get_talk_by_client_id(client_id)
    if talk is None:
        return
    try:
        people = json.loads(text)
    except ValueError:
        return
    if not isinstance(people, list):
        return
    names = {
        str(person.get("name") or "").strip()
        for person in people
        if isinstance(person, dict)
    }
    names -= {"", (bot_name or "").strip()}
    people_in_meeting(talk.id, client_id, names)
    if len(names) >= 2 and talk.id not in _told_everyone_here:
        _tell_everyone_here(talk.id, client_id)


def _tell_everyone_here(talk_id: str, client_id: str) -> None:
    """The greeting waits for both people (scripts/diadi_pipeline.py). The list
    comes again and again, so a bot that isn't connected yet is told later."""
    from app.services.talk_service import talk_service
    from core.connection import registry

    if not registry.get_pipecat(client_id):
        return
    _told_everyone_here.add(talk_id)
    task = asyncio.create_task(
        talk_service._notify_pipecat(client_id, {"action": "everyone_here"})
    )
    _sending.add(task)
    task.add_done_callback(_sending.discard)


def forget(talk_id: str) -> None:
    """The call is over."""
    _seen.pop(talk_id, None)
    _told_everyone_here.discard(talk_id)
    task = _tasks.pop(talk_id, None)
    if task:
        task.cancel()


async def _tell(talk_id: str, client_id: Optional[str]) -> None:
    """Say it aloud and post it in the chat. Aloud is skipped while Diadi is
    paused (scripts/diadi_pipeline.py); the chat message still goes."""
    from app.services.talk_service import talk_service
    from core import recording_choice
    from core.talk_store import get_talk
    from scripts.meetingbaas_api import send_chat_message

    await asyncio.sleep(WAIT_FOR_OTHERS_SECONDS)
    talk = get_talk(talk_id)
    if not talk:
        return
    text = (
        f"{_JOINED} {recording_choice.notice(talk.recording)}"
        if talk.recording
        else JOINED_LATER_NOTICE
    )
    try:
        await talk_service._notify_pipecat(
            # In a gap, after whatever Diadi is saying, and heard to the end
            # even if someone talks over it.
            client_id, {"action": "speak", "text": text, "wait": True, "keep": True}
        )
    except Exception as e:
        logger.warning(f"Talk {talk_id}: could not say the recording notice: {e}")
    posted = bool(talk.bot_id) and await asyncio.to_thread(
        send_chat_message,
        talk.bot_id,
        text,
        os.getenv("MEETING_BAAS_API_KEY", ""),
    )
    logger.info(f"Talk {talk_id}: recording notice for someone new (chat: {posted})")
