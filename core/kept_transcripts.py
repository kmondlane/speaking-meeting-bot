"""Diadi's own copy of a call's transcript, and deleting what was to be kept
only for a while (core/recording_choice.py).

A row is made when Diadi sends its bot to a call that has a recording choice.
Calls without one have no row, so nothing here can touch them: what this does
at MeetingBaas can't be undone.

For each row:
- Once MeetingBaas has the transcript, it is copied here, encrypted with the
  chat key.
- "Transcript only": once the copy has been stored a while and reads back,
  MeetingBaas is asked to delete everything it holds
  (core/recording_deletion.py, which asks until it is confirmed). With no
  transcript to copy it is asked after NOTHING_LIMIT; when copying keeps
  failing, after FAILING_LIMIT, because the sound was promised not to be kept.
- When the days are up, the copy here is deleted and MeetingBaas is asked.

Staging shares production's MeetingBaas account and runs on a copy of its
database, so a row also says which deployment made it, and only that one asks
MeetingBaas anything for it.

Nothing here logs what was said, a name or a signed address.
"""

from __future__ import annotations

import asyncio
import json
import os
import platform
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from loguru import logger

from core import chat_store, recording_deletion
from core.database import get_db

NOTHING_LIMIT = timedelta(hours=24)
FAILING_LIMIT = timedelta(days=7)
# The database is copied to lasting storage every minute or so (core/db_backup.py):
# the only other copy of a transcript isn't deleted before that has happened.
SETTLE = timedelta(minutes=5)
CHECK_SECONDS = 60.0
SHORTEST_WAIT = timedelta(minutes=1)
LONGEST_WAIT = timedelta(hours=6)

COPIED, NOTHING, FAILED = "copied", "nothing", "failed"

_loop_task: Optional[asyncio.Task] = None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def deployment() -> str:
    """Which running Diadi this is. Cloud Run sets K_SERVICE, which differs
    between production and staging and stays the same across deploys."""
    return (
        os.getenv("DIADI_DEPLOYMENT")
        or os.getenv("K_SERVICE")
        or f"local:{platform.node()}"
    )


def available() -> bool:
    """Whether there is a key to keep a transcript with. Without one, no
    recording choice is offered: Diadi never keeps a transcript in the clear."""
    return chat_store._fernet() is not None


async def keep(talk_id: str, bot_id: str, choice: Any, summary: bool = False) -> None:
    """Note a bot Diadi just sent to a call with a recording choice. summary:
    both had agreed by now that the transcript is sent to write the summary;
    nothing agreed later counts for this call."""
    now = _now()
    expires = now + timedelta(days=choice.days) if choice.days else None
    db = get_db()
    await db.execute(
        "INSERT OR IGNORE INTO call_recordings "
        "(bot_id, talk_id, made_by, keep, created_at, expires_at, next_try_at, summary) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            bot_id,
            talk_id,
            deployment(),
            choice.keep,
            now.isoformat(),
            expires.isoformat() if expires else None,
            (now + SHORTEST_WAIT).isoformat(),
            "allowed" if summary else None,
        ),
    )
    await db.commit()


async def wake(bot_id: str) -> None:
    """MeetingBaas says the call is over: look on the next pass."""
    db = get_db()
    await db.execute(
        "UPDATE call_recordings SET next_try_at = ? "
        "WHERE bot_id = ? AND copied_at IS NULL AND asked_at IS NULL",
        (_now().isoformat(), bot_id),
    )
    await db.commit()


async def drop(bot_id: str) -> None:
    """The call was deleted and MeetingBaas is being asked: nothing left to do."""
    db = get_db()
    await db.execute("DELETE FROM call_recordings WHERE bot_id = ?", (bot_id,))
    await db.commit()


async def already_gone(bot_id: str) -> bool:
    """Whether MeetingBaas has already confirmed deleting this recording."""
    cursor = await get_db().execute(
        "SELECT 1 FROM call_recordings WHERE bot_id = ? AND asked_at IS NOT NULL "
        "AND bot_id NOT IN (SELECT bot_id FROM recording_deletions)",
        (bot_id,),
    )
    return await cursor.fetchone() is not None


async def recordings_of(
    talk_id: str, bot_id: Optional[str]
) -> tuple[list[str], list[str]]:
    """For deleting the account of whoever started a call: the bots whose
    recordings MeetingBaas is asked to delete, and those it isn't asked for.
    Confirmed deleted ones are in neither.

    This can't be undone, and staging holds a copy of production's database
    with the same MeetingBaas key. So a bot with a row is asked for only by the
    deployment that made it, and one without a row (an older call) only where
    DIADI_DELETE_OLD_RECORDINGS=on, which only production sets. One already
    being asked for stays asked for.
    """
    db = get_db()
    cursor = await db.execute(
        "SELECT bot_id, made_by FROM call_recordings WHERE talk_id = ? OR bot_id = ?",
        (talk_id, bot_id),
    )
    made_by = {row["bot_id"]: row["made_by"] for row in await cursor.fetchall()}
    if bot_id:
        made_by.setdefault(bot_id, None)
    old_too = os.getenv("DIADI_DELETE_OLD_RECORDINGS", "").strip().lower() == "on"
    ask: list[str] = []
    left: list[str] = []
    for bot, maker in made_by.items():
        if await already_gone(bot):
            continue
        cursor = await db.execute(
            "SELECT 1 FROM recording_deletions WHERE bot_id = ?", (bot,)
        )
        waiting = await cursor.fetchone() is not None
        mine = old_too if maker is None else maker == deployment()
        (ask if waiting or mine else left).append(bot)
    return ask, left


def open_transcript(blob: Optional[bytes]) -> Optional[list[dict[str, str]]]:
    fernet = chat_store._fernet()
    if not blob or fernet is None:
        return None
    try:
        return json.loads(fernet.decrypt(bytes(blob)))
    except Exception:
        return None


async def transcript_for(talk_id: str) -> dict[str, Any]:
    """A call's transcript as its two people read it: status 'kept', 'waiting',
    'deleted' (the days are up) or 'none' (there is none to show)."""
    cursor = await get_db().execute(
        "SELECT transcript, expires_at, next_try_at, asked_at, made_by "
        "FROM call_recordings WHERE talk_id = ?",
        (talk_id,),
    )
    row = await cursor.fetchone()
    out: dict[str, Any] = {"status": "none", "lines": [], "delete_on": None}
    if not row:
        return out
    out["delete_on"] = row["expires_at"]
    if row["expires_at"] and row["expires_at"] <= _now().isoformat():
        out["status"] = "deleted"
    elif (lines := open_transcript(row["transcript"])) is not None:
        out.update(status="kept", lines=lines)
    elif (
        row["transcript"] is None
        and row["asked_at"] is None
        and row["next_try_at"]
        and row["made_by"] == deployment()
    ):
        out["status"] = "waiting"
    return out


def parse(data: Any) -> Optional[list[dict[str, str]]]:
    """The lines of a MeetingBaas transcription file, as {"speaker", "text"}.

    openapi-v2.json describes {"result": {"utterances": [{speaker, text}]}}.
    That the signed file has this shape hasn't been seen in a real call, so
    the list is also looked for a level up or down. None when it isn't found:
    an empty list means nobody spoke.
    """
    found = None
    if isinstance(data, list):
        found = data
    elif isinstance(data, dict):
        for holder in (data.get("result"), data, data.get("transcription")):
            if isinstance(holder, dict) and isinstance(holder.get("utterances"), list):
                found = holder["utterances"]
                break
    if found is None:
        return None
    lines = []
    for item in found:
        if not isinstance(item, dict) or not isinstance(item.get("text"), str):
            return None
        speaker = item.get("speaker")
        if isinstance(speaker, int):
            speaker = f"Speaker {speaker + 1}"
        if item["text"].strip():
            lines.append(
                {
                    "speaker": speaker.strip() if isinstance(speaker, str) else "",
                    "text": item["text"].strip(),
                }
            )
    return lines


async def _copy(bot_id: str) -> str:
    """Try once to bring the transcript here: COPIED, NOTHING (there is none
    to copy, or not yet) or FAILED (there may be one and it couldn't be)."""
    from scripts import meetingbaas_api

    api_key = os.getenv("MEETING_BAAS_API_KEY", "")
    if not api_key or not available():
        return FAILED
    status, bot = await asyncio.to_thread(meetingbaas_api.get_bot, bot_id, api_key)
    if status == 404:
        return NOTHING
    if bot is None:
        return FAILED
    if bot.get("artifacts_deleted") or bot.get("status") != "completed":
        return NOTHING
    url = bot.get("transcription")
    if not url:
        return NOTHING
    data = await asyncio.to_thread(meetingbaas_api.fetch_transcript, url)
    lines = parse(data) if data is not None else None
    if lines is None:
        logger.warning(f"Bot {bot_id}: its transcript couldn't be read")
        return FAILED
    if not lines:
        return NOTHING
    db = get_db()
    # No row any more (the call was deleted meanwhile) means nothing is stored.
    await db.execute(
        "UPDATE call_recordings SET transcript = ?, copied_at = ? "
        "WHERE bot_id = ? AND talk_id IS NOT NULL",
        (
            chat_store._fernet().encrypt(json.dumps(lines).encode()),
            _now().isoformat(),
            bot_id,
        ),
    )
    await db.commit()
    return COPIED


async def _ask_to_delete(bot_id: str) -> None:
    # Nobody pressed delete, so nobody is told it is still waiting.
    await recording_deletion.ask(bot_id, None, None)
    db = get_db()
    await db.execute(
        "UPDATE call_recordings SET asked_at = ? WHERE bot_id = ?",
        (_now().isoformat(), bot_id),
    )
    await db.commit()
    await recording_deletion.attempt(bot_id)


async def _next(bot_id: str, when: Optional[str]) -> None:
    db = get_db()
    await db.execute(
        "UPDATE call_recordings SET next_try_at = ? WHERE bot_id = ?", (when, bot_id)
    )
    await db.commit()


async def _advance(row: Any) -> None:
    """Do what is due for one row and say when to look again."""
    bot_id, expires = row["bot_id"], row["expires_at"]
    now = _now()
    transcript_only = row["keep"] == "transcript"
    if expires and expires <= now.isoformat():
        if row["asked_at"] is None:
            await _ask_to_delete(bot_id)
        return await _next(bot_id, None)
    if row["asked_at"] is not None:
        return await _next(bot_id, expires)
    if row["talk_id"] is None:  # the call is gone from Diadi
        if transcript_only:
            await _ask_to_delete(bot_id)
        return await _next(bot_id, expires)
    age = now - datetime.fromisoformat(row["created_at"])
    wait = min(max(age / 10, SHORTEST_WAIT), LONGEST_WAIT)
    later = (now + wait).isoformat()
    if expires:
        later = min(later, expires)
    if row["copied_at"] is None:
        outcome = await _copy(bot_id)
        if outcome == COPIED:
            settled = (_now() + SETTLE).isoformat()
            return await _next(bot_id, settled if transcript_only else expires)
        if age < (NOTHING_LIMIT if outcome == NOTHING else FAILING_LIMIT):
            return await _next(bot_id, later)
    elif transcript_only and open_transcript(row["transcript"]) is None and age < FAILING_LIMIT:
        # It doesn't read back: MeetingBaas's copy may be the only one.
        return await _next(bot_id, later)
    if transcript_only:
        await _ask_to_delete(bot_id)
    await _next(bot_id, expires)


async def try_due() -> None:
    """Delete the copies whose days are up, then do what is due for the calls
    this deployment made."""
    now = _now().isoformat()
    db = get_db()
    await db.execute(
        "UPDATE call_recordings SET transcript = NULL "
        "WHERE transcript IS NOT NULL AND expires_at <= ?",
        (now,),
    )
    await db.commit()
    cursor = await db.execute(
        "SELECT * FROM call_recordings WHERE made_by = ? AND next_try_at <= ? "
        "ORDER BY next_try_at",
        (deployment(), now),
    )
    for row in await cursor.fetchall():
        try:
            await _advance(row)
        except Exception as e:
            logger.warning(
                f"Bot {row['bot_id']}: recording step failed: {type(e).__name__}"
            )
    from core import call_summary

    await call_summary.try_due()


async def _run_loop() -> None:
    while True:
        try:
            await try_due()
        except Exception as e:
            logger.warning(f"Could not look after transcripts: {type(e).__name__}")
        await asyncio.sleep(CHECK_SECONDS)


def start() -> None:
    """Start on the running loop. Called once at startup."""
    global _loop_task
    if _loop_task is None or _loop_task.done():
        _loop_task = asyncio.get_running_loop().create_task(_run_loop())


async def stop() -> None:
    global _loop_task
    task, _loop_task = _loop_task, None
    if task is not None:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
