"""Messages brought in from WhatsApp, kept encrypted (docs/diadi-first-run.md).

The person who linked WhatsApp picks up to ten people; Diadi reads both
sides of each chat through the gateway and keeps the text here, encrypted
at rest with a server key. Only that person ever sees what is made from it.
Removing a partner deletes their messages (core/database.py).

Bringing chats in is on unless DIADI_CHAT_IMPORT is "off". Analysing the
other person's messages still has an open legal question, so this switch
turns the whole thing off in one place.

The key is DIADI_CHAT_KEY, a Fernet key (32 url-safe base64 bytes). In
development a fixed key stands in so tests and the e2e walk run; in
production, without a key, nothing is brought in.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, Optional

from loguru import logger

from core import database, whatsapp_gateway
from core.diadi_env import is_development

# A partner cap and how much of each chat to read: both guesses to try out
# (docs/diadi-first-run.md, "Still open").
MAX_PEOPLE = 10
MESSAGES_PER_CHAT = 2000
CHATS_TO_OFFER = 30

# Development only, so the app runs without setup. Never used in production.
_DEV_KEY = b"ZGlhZGktZGV2ZWxvcG1lbnQta2V5LW5vdC1zZWNyZXQ="

_tasks: dict[str, asyncio.Task] = {}


def import_enabled() -> bool:
    import os

    return os.getenv("DIADI_CHAT_IMPORT", "on").strip().lower() not in (
        "off",
        "0",
        "false",
        "no",
    )


def _fernet():
    import os

    from cryptography.fernet import Fernet

    key = os.getenv("DIADI_CHAT_KEY", "").strip().encode()
    if not key:
        if not is_development():
            return None
        key = _DEV_KEY
    try:
        return Fernet(key)
    except ValueError:
        logger.error("[CHATS] DIADI_CHAT_KEY is not a valid key; nothing is brought in")
        return None


def ready() -> bool:
    """Bringing chats in is switched on and there's a key to keep them with."""
    return import_enabled() and _fernet() is not None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def save_messages(
    partner_id: str, messages: list[whatsapp_gateway.ChatMessage]
) -> int:
    """Store messages for a partner; ones already stored are skipped."""
    fernet = _fernet()
    if fernet is None:
        raise RuntimeError("no key to keep messages with")
    db = database.get_db()
    before = db.total_changes
    await db.executemany(
        "INSERT OR IGNORE INTO chat_messages (partner_id, message_id, from_me, sent_at, body) "
        "VALUES (?, ?, ?, ?, ?)",
        [
            (
                partner_id,
                m.message_id,
                1 if m.from_me else 0,
                m.sent_at,
                fernet.encrypt(m.text.encode()),
            )
            for m in messages
        ],
    )
    await db.commit()
    return db.total_changes - before


async def messages_for(partner_id: str) -> list[dict[str, Any]]:
    """A partner's messages, oldest first, decrypted."""
    fernet = _fernet()
    if fernet is None:
        return []
    db = database.get_db()
    cursor = await db.execute(
        "SELECT message_id, from_me, sent_at, body FROM chat_messages "
        "WHERE partner_id = ? ORDER BY sent_at",
        (partner_id,),
    )
    out = []
    seen: set = set()
    for message_id, from_me, sent_at, body in await cursor.fetchall():
        try:
            text = fernet.decrypt(bytes(body)).decode()
        except Exception:
            continue  # kept with another key
        # The same message can arrive from the linked phone and from an
        # export; keep it once (same minute, same side, same words).
        same = (sent_at[:16], bool(from_me), text)
        if same in seen:
            continue
        seen.add(same)
        out.append(
            {
                "message_id": message_id,
                "from_me": bool(from_me),
                "sent_at": sent_at,
                "text": text,
            }
        )
    return out


async def _set_import(partner_id: str, **fields: Any) -> None:
    db = database.get_db()
    columns = ", ".join(f"{k} = ?" for k in fields)
    await db.execute(
        f"UPDATE chat_imports SET {columns} WHERE partner_id = ?",
        (*fields.values(), partner_id),
    )
    await db.commit()


async def get_imports(partner_ids: list[str]) -> list[dict[str, Any]]:
    if not partner_ids:
        return []
    db = database.get_db()
    marks = ",".join("?" for _ in partner_ids)
    cursor = await db.execute(
        f"SELECT partner_id, status, messages, oldest_at, newest_at, error, started_at, finished_at "
        f"FROM chat_imports WHERE partner_id IN ({marks})",
        partner_ids,
    )
    names = (
        "partner_id",
        "status",
        "messages",
        "oldest_at",
        "newest_at",
        "error",
        "started_at",
        "finished_at",
    )
    return [dict(zip(names, row)) for row in await cursor.fetchall()]


async def summarise(partner_id: str, **extra: Any) -> dict[str, Any]:
    """Record what's now kept for a partner: count and dates, once each."""
    kept = await messages_for(partner_id)
    fields = dict(
        status="done",
        messages=len(kept),
        oldest_at=kept[0]["sent_at"] if kept else None,
        newest_at=kept[-1]["sent_at"] if kept else None,
        finished_at=_now(),
        **extra,
    )
    db = database.get_db()
    await db.execute(
        "INSERT OR IGNORE INTO chat_imports (partner_id, status, messages, started_at) "
        "VALUES (?, 'done', 0, ?)",
        (partner_id, _now()),
    )
    await _set_import(partner_id, **fields)
    return fields


async def start_import(partner_id: str, chat_id: str) -> None:
    """Begin bringing in one chat, in the background."""
    db = database.get_db()
    await db.execute(
        "INSERT OR REPLACE INTO chat_imports (partner_id, status, messages, started_at) "
        "VALUES (?, 'queued', 0, ?)",
        (partner_id, _now()),
    )
    await db.commit()
    _tasks[partner_id] = asyncio.create_task(_run_import(partner_id, chat_id))


async def _run_import(partner_id: str, chat_id: str) -> None:
    gateway = whatsapp_gateway.get_gateway()
    try:
        if gateway is None:
            raise whatsapp_gateway.WhatsAppError("WhatsApp is off on this Diadi")
        await _set_import(partner_id, status="reading")
        messages = await gateway.chat_messages(chat_id, MESSAGES_PER_CHAT)
        await save_messages(partner_id, messages)
        await summarise(partner_id)
    except Exception as exc:  # the person sees "couldn't read", never the details
        logger.warning(f"[CHATS] Bringing in a chat failed: {type(exc).__name__}")
        try:
            await _set_import(
                partner_id, status="failed", error="couldn't_read", finished_at=_now()
            )
        except Exception:
            pass
    finally:
        _tasks.pop(partner_id, None)


async def wait_for_imports() -> None:
    """Tests: let every running import finish."""
    while _tasks:
        await asyncio.gather(*list(_tasks.values()), return_exceptions=True)


def import_running(partner_id: str) -> bool:
    return partner_id in _tasks


def partner_chat_id(row: dict) -> Optional[str]:
    chat_id = row.get("whatsapp_chat_id")
    return chat_id if isinstance(chat_id, str) and chat_id else None
