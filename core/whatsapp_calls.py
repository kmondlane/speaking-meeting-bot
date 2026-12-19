"""Calls someone made to the owner on WhatsApp, for that person's timeline.

WAHA reports a call coming in to the linked phone (webhook event
call.received). When the caller is someone whose chat Diadi keeps, the time
of the call, and whether it was video, is kept for the owner alone.

What WhatsApp and WAHA don't tell Diadi, so nothing here claims it: calls
the owner makes, calls from before, whether a call was answered, and how
long it lasted (docs/diadi-whatsapp.md, "Calls").

The rules are the chats' own (core/live_sync.py): nobody else's calls are
kept, group calls aren't, turning live sync off turns this off, and
forgetting the chat or removing the person removes the calls. A call never
reaches the other person, a Diadi call or the pair's health.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from core import database, live_sync, whatsapp_gateway

EVENT = "call.received"
# How many of the latest calls the timeline shows.
SHOWN = 200


async def on_event(event: dict) -> str:
    """One verified webhook event. Returns what happened, for tests and logs;
    never a number."""
    if not live_sync.enabled():
        return "off"
    if event.get("event") != EVENT:
        return "not a call coming in"
    if event.get("session") and event.get("session") != whatsapp_gateway.waha_session():
        return "other session"
    payload = event.get("payload")
    if not isinstance(payload, dict):
        return "no payload"
    if payload.get("isGroup"):
        return "a group call"
    call_id = payload.get("id")
    if not isinstance(call_id, str) or not call_id:
        return "no call id"
    # GOWS adds who started the call, by private id and sometimes by number.
    data = payload.get("_data") if isinstance(payload.get("_data"), dict) else {}
    caller = [data.get("CallCreator"), data.get("CallCreatorAlt"), payload.get("from")]
    # "reading" counts too: a call is told once, and no sweep finds it later.
    kept = await live_sync.kept_chats(while_reading=True)
    found = await live_sync.find_kept(caller, live_sync.own_ids(event), kept)
    if not found:
        return "not a kept chat"
    at = (
        whatsapp_gateway._iso_from_timestamp(payload.get("timestamp"))
        or datetime.now(timezone.utc).isoformat()
    )
    db = database.get_db()
    for partner_id in {p for chat_id in found for p in kept[chat_id]}:
        # Only while the chat is still kept: it may have been forgotten since.
        await db.execute(
            "INSERT OR IGNORE INTO whatsapp_calls (partner_id, call_id, at, video) "
            "SELECT partner_id, ?, ?, ? FROM chat_imports WHERE partner_id = ?",
            (call_id, at, int(bool(payload.get("isVideo"))), partner_id),
        )
    await db.commit()
    return "call kept"


async def calls_for(partner_id: str) -> list[dict[str, Any]]:
    """The calls kept for one person, newest first."""
    cursor = await database.get_db().execute(
        "SELECT at, video FROM whatsapp_calls WHERE partner_id = ? ORDER BY at DESC LIMIT ?",
        (partner_id, SHOWN),
    )
    return [{"at": at, "video": bool(video)} for at, video in await cursor.fetchall()]
