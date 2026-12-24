"""Deleting a call's recording at MeetingBaas when the call is deleted here
(Kris, 2026-12-22).

MeetingBaas holds each call's video, sound and transcript. Deleting a call in
Diadi asks MeetingBaas to delete those for good, with the transcription
service's copy. It can refuse (it does while a call is still being
transcribed) or be out of reach, and the call is deleted in Diadi either way.
So the bot's id, which is what MeetingBaas knows the recording by, is written
down first and crossed out only when MeetingBaas confirms. Until then Diadi
asks again, ever less often, and tells the person who deleted the call.

A row holds the bot's id, who asked, when, and which deployment may ask:
nothing about the call.

A copy of the database can run elsewhere with the same MeetingBaas key, and
the recordings it names belong to the deployment it was copied from. So which
deployment made each bot is written down when the call starts, and only that
one asks. A bot with no maker written down (a call from before this, or a
failed write) is asked for only where DIADI_DELETE_OLD_RECORDINGS=on, which is
production alone. attempt() is the only way to MeetingBaas's delete, and it
refuses by the same rule.

Deleting a call does this, and so does a call's recording choice once the
transcript is copied or its days are up (core/kept_transcripts.py), and
deleting the account of whoever started it, with nobody's id on the row
(docs/diadi-recording.md).
"""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from loguru import logger

from core.database import get_db
from core.diadi_env import deployment

DELETED = "deleted"
# MeetingBaas has no such recording under our key. That isn't a confirmation
# (the key may be for another account), so it is still asked for.
NOT_FOUND = "not_found"
WAITING = "waiting"
# This deployment didn't make the recording, so it isn't asking.
NOT_ASKED = "not_asked"

CHECK_SECONDS = 60.0
FIRST_RETRY = timedelta(minutes=2)
LONGEST_WAIT = timedelta(hours=6)
NOTE_TRIES = 3
NOTE_WAIT_SECONDS = 0.2

_loop_task: Optional[asyncio.Task] = None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _wait_after(tries: int) -> timedelta:
    return min(FIRST_RETRY * 2 ** min(tries, 10), LONGEST_WAIT)


def _may_ask(made_by: Optional[str]) -> bool:
    """Whether this deployment may ask for a recording made by `made_by`
    (None when that was never written down)."""
    if made_by:
        return made_by == deployment()
    return os.getenv("DIADI_DELETE_OLD_RECORDINGS", "").strip().lower() == "on"


async def note_made(bot_id: str) -> None:
    """Write down that this deployment made the bot. Never raises: a call
    that has started goes on, and its bot counts as not known."""
    for tries_left in reversed(range(NOTE_TRIES)):
        try:
            db = get_db()
            await db.execute(
                "INSERT OR REPLACE INTO bots_made (bot_id, made_by) VALUES (?, ?)",
                (bot_id, deployment()),
            )
            await db.commit()
            return
        except Exception as e:
            if not tries_left:
                logger.error(
                    f"Could not write down who made bot {bot_id}: {type(e).__name__}"
                )
                return
            await asyncio.sleep(NOTE_WAIT_SECONDS)


async def _maker(bot_id: str) -> Optional[str]:
    """Which deployment made this bot, or None when nothing says."""
    db = get_db()
    for table in ("bots_made", "call_recordings"):
        cursor = await db.execute(
            f"SELECT made_by FROM {table} WHERE bot_id = ?", (bot_id,)
        )
        row = await cursor.fetchone()
        if row and row[0]:
            return row[0]
    return None


async def made_elsewhere(bot_id: str) -> bool:
    """Whether it is written down that another deployment made this bot, which
    then isn't this one's to take out of its meeting.

    False when nothing says who made it, or that can't be read: a call started
    here before this was written down, or whose note failed, looks the same as
    one from a copied database, and a bot left in a real meeting is worse."""
    try:
        maker = await _maker(bot_id)
    except Exception as e:
        logger.error(f"Could not read who made bot {bot_id}: {type(e).__name__}")
        return False
    return maker is not None and maker != deployment()


async def may_ask_for(bot_id: str) -> bool:
    """Whether this deployment may ask for this bot's recording to go."""
    return _may_ask(await _maker(bot_id))


async def ask(bot_id: str, session_id: Optional[str], account_id: Optional[str]) -> None:
    """Write down that this recording has to go, before the call that names
    it is deleted. Writes nothing when it isn't this deployment's to delete."""
    now = _now()
    db = get_db()
    if not await may_ask_for(bot_id):
        return
    # Diadi may have asked already, for a call's recording choice: whoever
    # now deletes the call is the one to tell.
    await db.execute(
        "INSERT INTO recording_deletions "
        "(bot_id, session_id, account_id, asked_at, next_try_at, made_by) "
        "VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(bot_id) DO UPDATE SET made_by = excluded.made_by, "
        "session_id = COALESCE(excluded.session_id, session_id), "
        "account_id = COALESCE(excluded.account_id, account_id)",
        # The caller tries at once; the loop leaves it alone until then.
        (
            bot_id,
            session_id,
            account_id,
            now.isoformat(),
            (now + FIRST_RETRY).isoformat(),
            deployment(),
        ),
    )
    await db.commit()


async def attempt(bot_id: str, api_key: Optional[str] = None) -> str:
    """Ask MeetingBaas once. Returns DELETED, NOT_FOUND or WAITING, or
    NOT_ASKED, without asking, when there is no row this deployment may act
    on."""
    from scripts import meetingbaas_api

    db = get_db()
    cursor = await db.execute(
        "SELECT tries, made_by FROM recording_deletions WHERE bot_id = ?", (bot_id,)
    )
    row = await cursor.fetchone()
    if row is None or not _may_ask(row[1]):
        return NOT_ASKED
    tries = row[0]
    # This server's own key made the bot, so it comes first.
    api_key = os.getenv("MEETING_BAAS_API_KEY", "") or api_key
    status = None
    if api_key:
        status = await asyncio.to_thread(
            meetingbaas_api.delete_recording, bot_id, api_key
        )
    if status == 200:
        await db.execute("DELETE FROM recording_deletions WHERE bot_id = ?", (bot_id,))
        await db.commit()
        return DELETED
    outcome = NOT_FOUND if status == 404 else WAITING
    await db.execute(
        "UPDATE recording_deletions SET tries = ?, outcome = ?, next_try_at = ? "
        "WHERE bot_id = ?",
        (tries + 1, outcome, (_now() + _wait_after(tries)).isoformat(), bot_id),
    )
    await db.commit()
    return outcome


async def try_due() -> None:
    """Ask again for every recording whose wait is over."""
    cursor = await get_db().execute(
        "SELECT bot_id FROM recording_deletions WHERE next_try_at <= ? "
        "ORDER BY next_try_at",
        (_now().isoformat(),),
    )
    for (bot_id,) in await cursor.fetchall():
        await attempt(bot_id)


async def pending_for(session_id: Optional[str], account_id: Optional[str]) -> dict:
    """How many recordings this person deleted that MeetingBaas hasn't
    confirmed: {'waiting': n, 'not_found': n}. Only those this deployment
    is still asking for."""
    cursor = await get_db().execute(
        "SELECT outcome, made_by FROM recording_deletions "
        "WHERE account_id = ? OR (account_id IS NULL AND session_id = ?)",
        (account_id, session_id),
    )
    counts = {WAITING: 0, NOT_FOUND: 0}
    for outcome, made_by in await cursor.fetchall():
        if _may_ask(made_by):
            counts[outcome] += 1
    return counts


async def _run_loop() -> None:
    while True:
        try:
            await try_due()
        except Exception as e:
            logger.warning(f"Could not retry recording deletions: {type(e).__name__}")
        await asyncio.sleep(CHECK_SECONDS)


def start() -> None:
    """Start asking again on the running loop. Called once at startup."""
    global _loop_task
    if _loop_task is None or _loop_task.done():
        _loop_task = asyncio.get_running_loop().create_task(_run_loop())


async def stop() -> None:
    global _loop_task
    task, _loop_task = _loop_task, None
    if task is not None:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
