"""Deleting a call's recording at MeetingBaas when the call is deleted here
(Kris, 2026-12-22).

MeetingBaas holds each call's video, sound and transcript. Deleting a call in
Diadi asks MeetingBaas to delete those for good, with the transcription
service's copy. It can refuse (it does while a call is still being
transcribed) or be out of reach, and the call is deleted in Diadi either way.
So the bot's id, which is what MeetingBaas knows the recording by, is written
down first and crossed out only when MeetingBaas confirms. Until then Diadi
asks again, ever less often, and tells the person who deleted the call.

A row holds the bot's id, who asked and when: nothing about the call.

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

DELETED = "deleted"
# MeetingBaas has no such recording under our key. That isn't a confirmation
# (the key may be for another account), so it is still asked for.
NOT_FOUND = "not_found"
WAITING = "waiting"

CHECK_SECONDS = 60.0
FIRST_RETRY = timedelta(minutes=2)
LONGEST_WAIT = timedelta(hours=6)

_loop_task: Optional[asyncio.Task] = None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _wait_after(tries: int) -> timedelta:
    return min(FIRST_RETRY * 2 ** min(tries, 10), LONGEST_WAIT)


async def ask(bot_id: str, session_id: Optional[str], account_id: Optional[str]) -> None:
    """Write down that this recording has to go, before the call that names
    it is deleted."""
    now = _now()
    db = get_db()
    # Diadi may have asked already, for a call's recording choice: whoever
    # now deletes the call is the one to tell.
    await db.execute(
        "INSERT INTO recording_deletions "
        "(bot_id, session_id, account_id, asked_at, next_try_at) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(bot_id) DO UPDATE SET "
        "session_id = COALESCE(excluded.session_id, session_id), "
        "account_id = COALESCE(excluded.account_id, account_id)",
        # The caller tries at once; the loop leaves it alone until then.
        (bot_id, session_id, account_id, now.isoformat(), (now + FIRST_RETRY).isoformat()),
    )
    await db.commit()


async def attempt(bot_id: str, api_key: Optional[str] = None) -> str:
    """Ask MeetingBaas once. Returns DELETED, NOT_FOUND or WAITING."""
    from scripts import meetingbaas_api

    # This server's own key made the bot, so it comes first.
    api_key = os.getenv("MEETING_BAAS_API_KEY", "") or api_key
    status = None
    if api_key:
        status = await asyncio.to_thread(
            meetingbaas_api.delete_recording, bot_id, api_key
        )
    db = get_db()
    if status == 200:
        await db.execute("DELETE FROM recording_deletions WHERE bot_id = ?", (bot_id,))
        await db.commit()
        return DELETED
    outcome = NOT_FOUND if status == 404 else WAITING
    cursor = await db.execute(
        "SELECT tries FROM recording_deletions WHERE bot_id = ?", (bot_id,)
    )
    row = await cursor.fetchone()
    tries = row[0] if row else 0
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
    confirmed: {'waiting': n, 'not_found': n}."""
    cursor = await get_db().execute(
        "SELECT outcome, COUNT(*) FROM recording_deletions "
        "WHERE account_id = ? OR (account_id IS NULL AND session_id = ?) "
        "GROUP BY outcome",
        (account_id, session_id),
    )
    counts = {WAITING: 0, NOT_FOUND: 0}
    for outcome, count in await cursor.fetchall():
        counts[outcome] += count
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
