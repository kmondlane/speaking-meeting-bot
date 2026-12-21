"""WhatsApp pictures for the people whose chats Diadi keeps.

Adding one person saved their picture from the browser; bringing in several
at once saved none, so most people showed as a letter. Now the server fills
in whoever is missing one: right after people are brought in, and with each
live sync sweep (core/live_sync.py), which also covers people from before.

A picture the owner chose is never replaced, and only people whose chat is
kept are looked up. Someone with no picture, or who hides it, is asked about
again after a day at most, since WhatsApp limits these lookups.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import Optional

from loguru import logger

from core import database, whatsapp_gateway

LOOK_AGAIN_SECONDS = 24 * 60 * 60

# When each person without a picture was last looked up, in this process.
_asked: dict[str, float] = {}
_task: Optional[asyncio.Task] = None
_again = False


def image_type(data: bytes) -> Optional[str]:
    """The picture's type, read from its first bytes, not from what whoever
    sent it claimed."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


async def _missing() -> list[tuple[str, str]]:
    cursor = await database.get_db().execute(
        "SELECT p.id, p.whatsapp_chat_id FROM partners p "
        "JOIN chat_imports i ON i.partner_id = p.id "
        "WHERE p.photo IS NULL AND p.whatsapp_chat_id IS NOT NULL "
        "AND p.whatsapp_chat_id != '' ORDER BY p.created_at"
    )
    return [(row[0], row[1]) for row in await cursor.fetchall()]


async def fill_missing() -> int:
    """Look up and keep the pictures that are missing, one person at a time.
    Returns how many were kept."""
    gateway = whatsapp_gateway.get_gateway()
    if gateway is None:
        return 0
    kept = 0
    for partner_id, chat_id in await _missing():
        asked = _asked.get(partner_id)
        if asked is not None and time.monotonic() - asked < LOOK_AGAIN_SECONDS:
            continue
        try:
            data = await gateway.profile_picture(chat_id)
        except whatsapp_gateway.WhatsAppError:
            break  # the gateway isn't answering: try everyone left next time
        _asked[partner_id] = time.monotonic()
        content_type = image_type(data) if data else None
        if data and content_type:
            now = datetime.now(timezone.utc).isoformat()
            if await database.fill_partner_photo(partner_id, data, content_type, now):
                kept += 1
    return kept


async def _run() -> None:
    global _again
    while True:
        _again = False
        try:
            await fill_missing()
        except Exception as exc:  # never the details: they could name a person
            logger.warning(f"[WHATSAPP] Filling in pictures failed: {type(exc).__name__}")
        if not _again:
            return


def soon() -> None:
    """Fill in missing pictures in the background, one run at a time."""
    global _again, _task
    if _task is not None and not _task.done():
        _again = True
        return
    _task = asyncio.create_task(_run())


async def wait() -> None:
    """Until the run under way, if any, is done. For tests."""
    if _task is not None:
        await asyncio.gather(_task, return_exceptions=True)


async def stop() -> None:
    global _task
    if _task is not None:
        _task.cancel()
        await asyncio.gather(_task, return_exceptions=True)
    _task = None
    _asked.clear()
