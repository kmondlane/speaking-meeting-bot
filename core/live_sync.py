"""Keeping the chats Diadi holds current, all the time (Kris, 2026-12-18).

A chat brought in from WhatsApp used to be as old as its last "Sync again".
Now it stays current by itself, two ways:

- The webhook. WAHA tells Diadi about each message on the linked phone
  (app/whatsapp_routes.py). When one belongs to a chat Diadi keeps, that
  chat is looked at again a few seconds later. The event only says which
  chat changed: the messages are read from the gateway, the same way as
  when the chat was brought in, so each is kept once.
- A sweep. Every few minutes Diadi asks the phone which chats have
  something newer than what it keeps and looks at those. This catches what
  the webhook missed: a restart, an event that never arrived, or a WAHA
  that only reports messages coming in (WHATSAPP_HOOK_EVENTS=message
  instead of message.any), which says nothing when the owner writes.

Only chats that are being kept are touched. A chat the person told Diadi to
forget has no row in chat_imports and stays forgotten; words left out are
left out as always (chat_store.keep). Nothing here reads a chat nobody
picked.

A chat brought in before Diadi counted files and reactions is read in full
once more, a few per sweep, for what its messages say of them. That asks the
model nothing.

After new messages are kept, Diadi's read of the chat is made again, at most
once every chat_analysis.REREAD_SECONDS per chat.

Off with DIADI_LIVE_SYNC=off, and whenever bringing chats in is off or there
is no gateway. DIADI_LIVE_SYNC_MINUTES sets how often the sweep runs
(default 10).
"""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timezone
from typing import Any, Optional

from loguru import logger

from core import chat_store, database, profile_pictures, whatsapp_gateway

# How far back one look at a chat reads. More than anyone writes between two
# looks; the full history came in with the import.
LIVE_MESSAGES = 200
# After an event, wait this long for the burst to finish, then look once.
QUIET_SECONDS = 4.0
SWEEP_MINUTES = 10.0
# Chats read in full again per sweep, for files and reactions.
DETAILS_PER_SWEEP = 3

_pending: dict[str, asyncio.Task] = {}
# Looks past their quiet wait and reading the phone. Kept apart from _pending
# so a new event can ask for another look, and forget() can still stop this one.
_looking: dict[str, set[asyncio.Task]] = {}
# The phone's "last message" time for a chat when it was last looked at, so
# a message that isn't kept (a word left out) doesn't cause a look per sweep.
_looked: dict[str, str] = {}
# Chats this server already tried to read in full again, so one that keeps
# failing doesn't hold up the others.
_detailed: set[str] = set()
_loop_task: Optional[asyncio.Task] = None
_checked_at: Optional[str] = None


def enabled() -> bool:
    own = os.getenv("DIADI_LIVE_SYNC", "on").strip().lower()
    return (
        own not in ("off", "0", "false", "no")
        and chat_store.ready()
        and whatsapp_gateway.get_gateway() is not None
    )


def sweep_seconds() -> float:
    try:
        minutes = float(os.getenv("DIADI_LIVE_SYNC_MINUTES", "") or SWEEP_MINUTES)
    except ValueError:
        minutes = SWEEP_MINUTES
    return max(minutes, 0.5) * 60


def checked_at() -> Optional[str]:
    """When the phone was last asked what changed, if ever."""
    return _checked_at


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _when(iso: str) -> datetime:
    when = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


async def kept_chats(while_reading: bool = False) -> dict[str, list[str]]:
    """Each WhatsApp chat id Diadi keeps, with the partners it belongs to.
    while_reading also counts chats being brought in or synced right now."""
    statuses = ("done", "failed", "queued", "reading") if while_reading else ("done", "failed")
    marks = ", ".join("?" for _ in statuses)
    cursor = await database.get_db().execute(
        "SELECT p.whatsapp_chat_id, p.id FROM partners p "
        "JOIN chat_imports i ON i.partner_id = p.id "
        "WHERE p.whatsapp_chat_id IS NOT NULL AND p.whatsapp_chat_id != '' "
        f"AND i.status IN ({marks})",
        statuses,
    )
    out: dict[str, list[str]] = {}
    for chat_id, partner_id in await cursor.fetchall():
        out.setdefault(chat_id, []).append(partner_id)
    return out


def _same_person(chat_id: str) -> list[str]:
    """A phone chat's id under both server names WhatsApp uses for it."""
    user, server = whatsapp_gateway._id_parts(chat_id)
    if server in ("c.us", "s.whatsapp.net"):
        return [f"{user}@c.us", f"{user}@s.whatsapp.net"]
    return [chat_id]


def own_ids(event: dict) -> set[str]:
    """The linked phone's own ids, as an event names them."""
    me = event.get("me") if isinstance(event.get("me"), dict) else {}
    out: set[str] = set()
    for key in ("id", "lid"):
        own = _one_to_one_id(me.get(key))
        if own:
            out.update(_same_person(own))
    return out


def _one_to_one_id(value: Any) -> Optional[str]:
    """A one-to-one chat's id without a device suffix, or None."""
    serialized = whatsapp_gateway._serialized_id(value)
    if not serialized or not whatsapp_gateway.is_one_to_one(serialized):
        return None
    user, server = whatsapp_gateway._id_parts(serialized)
    return f"{user}@{server}"


async def find_kept(ids: list[Any], own: set[str], kept: dict[str, list[str]]) -> list[str]:
    """Which kept chats these WhatsApp ids name, leaving out the owner's own."""
    candidates: list[str] = []
    for value in ids:
        chat_id = _one_to_one_id(value)
        if chat_id and chat_id not in own:
            candidates.extend(c for c in _same_person(chat_id) if c not in candidates)
    found = [c for c in candidates if c in kept]
    if found:
        return found
    # WhatsApp may name the same person by a private id (a LID) in the
    # event and by their number in the chat list, or the other way round.
    gateway = whatsapp_gateway.get_gateway()
    for candidate in candidates:
        if not candidate.endswith("@lid") or gateway is None:
            continue
        try:
            phone = await gateway.phone_for(candidate)
        except whatsapp_gateway.WhatsAppError:
            phone = None
        if phone:
            found = [c for c in _same_person(f"{phone}@c.us") if c in kept and c not in own]
        if found:
            return found
    return []


async def on_event(event: dict) -> str:
    """One verified webhook event. If it is a message in a one-to-one chat
    Diadi keeps, that chat is looked at again shortly. Returns what happened,
    for tests and logs; never a number or any text."""
    if not enabled():
        return "off"
    if event.get("event") not in ("message", "message.any"):
        return "not a message"
    if event.get("session") and event.get("session") != whatsapp_gateway.waha_session():
        return "other session"
    payload = event.get("payload")
    if not isinstance(payload, dict):
        return "no payload"
    # The chat is the sender for a message coming in and the receiver for one
    # the owner wrote; engines differ, so try both and skip the owner's own id.
    kept = await kept_chats()
    ids = [payload.get(key) for key in ("from", "to", "chatId")]
    found = await find_kept(ids, own_ids(event), kept)
    if not found:
        return "not a kept chat"
    for chat_id in found:
        for partner_id in kept[chat_id]:
            nudge(partner_id, chat_id)
    return "chat will be read"


def _all_looking() -> list[asyncio.Task]:
    return [task for tasks in _looking.values() for task in tasks]


def nudge(partner_id: str, chat_id: str, delay: Optional[float] = None) -> None:
    """Look at one kept chat again after a short quiet, once however many
    events arrive meanwhile."""
    if partner_id in _pending:
        return
    wait = QUIET_SECONDS if delay is None else delay
    _pending[partner_id] = asyncio.create_task(_look(partner_id, chat_id, wait))


async def _look(partner_id: str, chat_id: str, delay: float) -> None:
    try:
        if delay > 0:
            await asyncio.sleep(delay)
        # From here a new event may ask for another look.
        if _pending.get(partner_id) is asyncio.current_task():
            _pending.pop(partner_id, None)
        _looking.setdefault(partner_id, set()).add(asyncio.current_task())
        await refresh(partner_id, chat_id)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # never the details: they could name a person
        logger.warning(f"[CHATS] Keeping a chat current failed: {type(exc).__name__}")
        # The look didn't happen: let the next sweep try this chat again.
        _looked.pop(partner_id, None)
    finally:
        if _pending.get(partner_id) is asyncio.current_task():
            _pending.pop(partner_id, None)
        mine = _looking.get(partner_id)
        if mine is not None:
            mine.discard(asyncio.current_task())
            if not mine:
                _looking.pop(partner_id, None)


async def refresh(partner_id: str, chat_id: str) -> int:
    """Read the latest messages of one kept chat and keep the new ones.
    Returns how many were new. Does nothing while the chat is being brought
    in or synced by hand, or once it is no longer kept."""
    gateway = whatsapp_gateway.get_gateway()
    if gateway is None or not enabled() or chat_store.import_running(partner_id):
        return 0
    imported = await chat_store.get_imports([partner_id])
    if not imported:
        return 0  # forgotten, or the person was removed
    in_full = not imported[0]["detailed"]
    messages = await gateway.chat_messages(
        chat_id, chat_store.MESSAGES_PER_CHAT if in_full else LIVE_MESSAGES
    )
    # Forgotten or removed while the phone answered: keep nothing.
    if not await chat_store.get_imports([partner_id]):
        return 0
    before = len(await chat_store.messages_for(partner_id))
    if not await chat_store.keep(partner_id, messages, in_full):
        return 0
    added = len(await chat_store.messages_for(partner_id)) - before
    if added > 0:
        from core import chat_analysis

        try:
            await chat_analysis.soon(partner_id)
        except Exception as exc:
            logger.warning(f"[CHATS] Starting a read failed: {type(exc).__name__}")
    return added


async def sweep() -> int:
    """Ask the phone which kept chats have something newer than what Diadi
    keeps, and look at those. Returns how many chats will be looked at."""
    global _checked_at
    gateway = whatsapp_gateway.get_gateway()
    if gateway is None or not enabled():
        return 0
    kept = await kept_chats()
    if not kept:
        return 0
    link = await gateway.link_state()
    if link.state != "linked":
        return 0
    profile_pictures.soon()
    chats = await gateway.list_chats(chat_store.CHATS_TO_OFFER)
    _checked_at = _now()
    imports = {
        i["partner_id"]: i
        for i in await chat_store.get_imports([p for ids in kept.values() for p in ids])
    }
    looked = 0
    for chat in chats:
        if not chat.last_at:
            continue
        for chat_id in _same_person(chat.chat_id):
            for partner_id in kept.get(chat_id, []):
                newest = (imports.get(partner_id) or {}).get("newest_at")
                if _looked.get(partner_id) == chat.last_at:
                    continue
                if newest and _when(chat.last_at) <= _when(newest):
                    continue
                _looked[partner_id] = chat.last_at
                nudge(partner_id, chat_id, delay=0)
                looked += 1
    waiting = [
        (partner_id, chat_id)
        for chat_id, partner_ids in kept.items()
        for partner_id in partner_ids
        if partner_id not in _detailed and not (imports.get(partner_id) or {}).get("detailed")
    ]
    for partner_id, chat_id in waiting[:DETAILS_PER_SWEEP]:
        _detailed.add(partner_id)
        nudge(partner_id, chat_id, delay=0)
        looked += 1
    return looked


async def _run_loop() -> None:
    while True:
        try:
            await sweep()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning(f"[CHATS] The live sync sweep failed: {type(exc).__name__}")
        await asyncio.sleep(sweep_seconds())


def start() -> None:
    """Start the sweep on the running loop. Called once when the app starts;
    it idles while live sync is off or no chat is kept."""
    global _loop_task
    if _loop_task is None or _loop_task.done():
        _loop_task = asyncio.get_running_loop().create_task(_run_loop())


async def stop() -> None:
    global _loop_task
    tasks: list[Any] = [*_pending.values(), *_all_looking()]
    if _loop_task is not None:
        tasks.append(_loop_task)
    _loop_task = None
    _pending.clear()
    _looking.clear()
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    await profile_pictures.stop()


def forget(partner_id: str) -> None:
    """Stop looking at a chat that is being forgotten or removed."""
    for task in (_pending.pop(partner_id, None), *_looking.pop(partner_id, ())):
        if task is not None and task is not asyncio.current_task():
            task.cancel()
    _looked.pop(partner_id, None)
    _detailed.discard(partner_id)


async def wait() -> None:
    """Tests: let every look that was asked for finish."""
    while _pending or _looking:
        await asyncio.gather(*_pending.values(), *_all_looking(), return_exceptions=True)


def reset_for_tests() -> None:
    global _checked_at
    _pending.clear()
    _looking.clear()
    _looked.clear()
    _detailed.clear()
    _checked_at = None
