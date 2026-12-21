"""Emoji reactions in the chats Diadi keeps: who reacted to which message,
with which emoji, and when. For the owner alone.

They arrive two ways:

- Live: WAHA's webhook event message.reaction, for either person's reactions,
  a changed one and one taken back. Only a WAHA set to send that event does
  (docs/diadi-whatsapp.md, "Reactions"); nothing else finds a reaction later,
  as WAHA's list of a chat's messages leaves reactions out.
- With the chat: a message that reached the gateway in the phone's own history
  carries the reactions it had then, in WhatsApp's raw record of it.

WhatsApp allows each person one reaction to a message, so one row a side is
kept: the latest. One taken back leaves a row without an emoji, so reading the
history again can't bring it back.

The rules are the chats' own (core/live_sync.py, core/chat_store.py): only
kept chats, the emoji encrypted like a message, and gone with the chat. A
reaction to a message that isn't kept (left out by a word, or older than what
Diadi holds) is never shown or counted. No reaction goes to the model, and
none is read as a feeling: Diadi knows only that someone responded, and when.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Collection, Iterable, Optional

from core import chat_store, database, live_sync, whatsapp_gateway
from core.whatsapp_gateway import Reaction

EVENT = "message.reaction"


def bare_id(message_id: str) -> str:
    """WhatsApp's own id for a message, out of WAHA's true_<chat>_<id>. The
    parts before it differ with who tells it: a reaction names the message
    from the reacting person's side, and by either of their WhatsApp ids."""
    parts = message_id.split("_")
    return parts[2] if len(parts) >= 3 and parts[0] in ("true", "false") else message_id


async def save(partner_id: str, reactions: Iterable[Reaction], live: bool = False) -> None:
    """Keep these, each only if it's newer than the one kept for that message
    and side. `live` ones also win a tie: they arrive in order."""
    fernet = chat_store._fernet()
    if fernet is None:
        raise RuntimeError("no key to keep reactions with")
    newer = ">=" if live else ">"
    db = database.get_db()
    await db.executemany(
        # Only while the chat is kept: it may have been forgotten since.
        "INSERT INTO chat_reactions (partner_id, target_id, from_me, at, emoji) "
        "SELECT partner_id, ?, ?, ?, ? FROM chat_imports WHERE partner_id = ? "
        "ON CONFLICT (partner_id, target_id, from_me) DO UPDATE "
        "SET at = excluded.at, emoji = excluded.emoji "
        f"WHERE excluded.at {newer} chat_reactions.at",
        [
            (
                bare_id(r.message_id),
                int(r.from_me),
                r.at,
                fernet.encrypt(r.emoji.encode()) if r.emoji else None,
                partner_id,
            )
            for r in reactions
        ],
    )
    await db.commit()


async def drop(partner_id: str, message_ids: Collection[str]) -> None:
    """Delete the reactions to these messages: they aren't to be kept."""
    db = database.get_db()
    await db.executemany(
        "DELETE FROM chat_reactions WHERE partner_id = ? AND target_id = ?",
        [(partner_id, bare_id(m)) for m in message_ids],
    )
    await db.commit()


async def times_for(partner_id: str, message_ids: Collection[str]) -> list[dict[str, Any]]:
    """Who reacted, when and to which of these kept messages, oldest first.
    Opens nothing; one taken back isn't there."""
    cursor = await database.get_db().execute(
        "SELECT target_id, from_me, at, emoji FROM chat_reactions "
        "WHERE partner_id = ? AND emoji IS NOT NULL ORDER BY at",
        (partner_id,),
    )
    rows = await cursor.fetchall()
    if not rows:
        return []
    kept = {bare_id(m): m for m in message_ids}
    return [
        {"message_id": kept[target], "from_me": bool(from_me), "at": at, "sealed": bytes(emoji)}
        for target, from_me, at, emoji in rows
        if target in kept
    ]


async def for_messages(partner_id: str, message_ids: Collection[str]) -> list[dict[str, Any]]:
    """The reactions to these kept messages with their emoji, oldest first."""
    fernet = chat_store._fernet()
    if fernet is None:
        return []
    out = []
    for reaction in await times_for(partner_id, message_ids):
        sealed = reaction.pop("sealed")
        try:
            out.append({**reaction, "emoji": fernet.decrypt(sealed).decode()})
        except Exception:
            continue  # kept with another key
    return out


async def moments(partner_ids: Iterable[str], since: str) -> list[str]:
    """When there were reactions to kept messages with any of these people."""
    db = database.get_db()
    cursor = await db.execute(
        "SELECT DISTINCT partner_id FROM chat_reactions WHERE emoji IS NOT NULL AND at >= ?",
        (since,),
    )
    recent = {row[0] for row in await cursor.fetchall()}
    out: list[str] = []
    for partner_id in recent & set(partner_ids):
        cursor = await db.execute(
            "SELECT message_id FROM chat_messages WHERE partner_id = ?", (partner_id,)
        )
        kept = [row[0] for row in await cursor.fetchall()]
        out += [r["at"] for r in await times_for(partner_id, kept) if r["at"] >= since]
    return out


async def on_event(event: dict) -> str:
    """One verified webhook event. Returns what happened, for tests and logs;
    never a number or an emoji."""
    if not live_sync.enabled():
        return "off"
    if event.get("event") != EVENT:
        return "not a reaction"
    if event.get("session") and event.get("session") != whatsapp_gateway.waha_session():
        return "other session"
    payload = event.get("payload")
    if not isinstance(payload, dict):
        return "no payload"
    reaction = _reaction_in(payload)
    if reaction is None:
        return "nothing to keep"
    # GOWS names the chat in "from", whoever reacted; other engines name the
    # sender there and the receiver in "to". "reading" counts too: a reaction
    # is told once, and no sweep finds it later.
    ids = [payload.get(key) for key in ("from", "to", "chatId")]
    kept = await live_sync.kept_chats(while_reading=True)
    found = await live_sync.find_kept(ids, live_sync.own_ids(event), kept)
    if not found:
        return "not a kept chat"
    for partner_id in {p for chat_id in found for p in kept[chat_id]}:
        await save(partner_id, [reaction], live=True)
    return "reaction kept" if reaction.emoji else "reaction taken back"


def _reaction_in(payload: dict) -> Optional[Reaction]:
    said = payload.get("reaction")
    if not isinstance(said, dict) or not isinstance(said.get("text", ""), (str, type(None))):
        return None
    target = whatsapp_gateway._serialized_id(said.get("messageId"))
    if not target:
        return None
    # The phone that reacted says when to the millisecond, which puts a quick
    # change of mind in order. Only believed near WhatsApp's own time.
    told = whatsapp_gateway._iso_from_timestamp(payload.get("timestamp"))
    raw: Any = payload
    for key in ("_data", "Message", "reactionMessage"):
        raw = raw.get(key) if isinstance(raw, dict) else None
    exact = (
        whatsapp_gateway._iso_from_timestamp(raw.get("senderTimestampMS"))
        if isinstance(raw, dict)
        else None
    )
    at = told or exact or datetime.now(timezone.utc).isoformat()
    if told and exact:
        apart = datetime.fromisoformat(exact) - datetime.fromisoformat(told)
        at = exact if abs(apart.total_seconds()) < 60 else told
    return whatsapp_gateway.reaction(target, bool(payload.get("fromMe")), said.get("text"), at)
