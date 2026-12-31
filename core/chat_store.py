"""Messages brought in from WhatsApp, kept encrypted (docs/diadi-first-run.md).

The person who linked WhatsApp picks the people who matter; Diadi reads both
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
import re
from datetime import datetime, timezone
from typing import Any, Optional

from loguru import logger

from core import chat_media, database, whatsapp_gateway
from core.diadi_env import is_development

# How much of each chat to read, and how many recent chats to offer: guesses
# to try out (docs/diadi-first-run.md, "Still open"). There is no cap on how
# many people can be brought in (Kris, 2026-12-18).
MESSAGES_PER_CHAT = 2000
CHATS_TO_OFFER = 100
# Chats read from the phone at the same time. The rest wait their turn as
# "queued", so picking many people doesn't ask the gateway for all at once.
READS_AT_ONCE = 3

# Development only, so the app runs without setup. Never used in production.
_DEV_KEY = b"ZGlhZGktZGV2ZWxvcG1lbnQta2V5LW5vdC1zZWNyZXQ="

_tasks: dict[str, asyncio.Task] = {}
# Partners whose import is being set up: the task isn't in _tasks yet.
_starting: set[str] = set()
_gate: Optional[tuple[Any, asyncio.Semaphore]] = None


def _reading_gate() -> asyncio.Semaphore:
    """Lets READS_AT_ONCE chats be read at a time, on the running loop."""
    global _gate
    loop = asyncio.get_running_loop()
    if _gate is None or _gate[0] is not loop:
        _gate = (loop, asyncio.Semaphore(READS_AT_ONCE))
    return _gate[1]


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
    """Store messages for a partner; ones already stored are skipped, but
    for the kind of file in them if Diadi hadn't looked before."""
    fernet = _fernet()
    if fernet is None:
        raise RuntimeError("no key to keep messages with")
    db = database.get_db()
    before = db.total_changes
    await db.executemany(
        "INSERT OR IGNORE INTO chat_messages "
        "(partner_id, message_id, from_me, sent_at, body, media) VALUES (?, ?, ?, ?, ?, ?)",
        [
            (
                partner_id,
                m.message_id,
                1 if m.from_me else 0,
                m.sent_at,
                fernet.encrypt(m.text.encode()),
                m.media or "",
            )
            for m in messages
        ],
    )
    added = db.total_changes - before
    await db.executemany(
        "UPDATE chat_messages SET media = ? "
        "WHERE partner_id = ? AND message_id = ? AND media IS NULL",
        [(m.media or "", partner_id, m.message_id) for m in messages],
    )
    await db.commit()
    return added


async def fill_media(partner_id: Optional[str] = None) -> int:
    """Note the kind of file in messages kept before Diadi looked, from the
    word kept in its place ("[photo]"). For one partner, once the phone has
    said what it knows; otherwise for every chat export, which nothing reads
    again (when the app starts). Each message is opened for this once."""
    fernet = _fernet()
    if fernet is None:
        return 0
    db = database.get_db()
    which = "partner_id = ?" if partner_id else "substr(message_id, 1, 2) = 'x_'"
    cursor = await db.execute(
        f"SELECT partner_id, message_id, body FROM chat_messages WHERE media IS NULL AND {which}",
        (partner_id,) if partner_id else (),
    )
    found = []
    for owner, message_id, body in await cursor.fetchall():
        try:
            text = fernet.decrypt(bytes(body)).decode()
        except Exception:
            continue  # kept with another key
        found.append((chat_media.kind_of_text(text) or "", owner, message_id))
    await db.executemany(
        "UPDATE chat_messages SET media = ? WHERE partner_id = ? AND message_id = ?", found
    )
    await db.commit()
    return len(found)


async def messages_for(partner_id: str) -> list[dict[str, Any]]:
    """A partner's messages, oldest first, decrypted. "media" is the kind of
    file in one, or None; the text never says it (core/chat_media.py), since
    this is where the model's prompts get their messages."""
    fernet = _fernet()
    if fernet is None:
        return []
    db = database.get_db()
    cursor = await db.execute(
        "SELECT message_id, from_me, sent_at, body, media FROM chat_messages "
        "WHERE partner_id = ? ORDER BY sent_at",
        (partner_id,),
    )
    rows = await cursor.fetchall()
    # A long chat takes a while to open: not on the server's event loop.
    return await asyncio.to_thread(_opened, fernet, rows)


async def newest_messages(partner_id: str, limit: int) -> list[dict[str, Any]]:
    """The last `limit` of messages_for, fetching and opening only those.

    Rows are taken a whole minute at a time, newest first: copies of one
    message are only looked for within a minute."""
    fernet = _fernet()
    if fernet is None:
        return []
    db = database.get_db()
    found: list[dict[str, Any]] = []
    before = "\uffff"  # later than any time
    while before and len(found) < limit:
        # More than are missing once some turned out to be copies, so that a
        # chat with many of them isn't taken a minute at a time.
        take = max(limit - len(found), limit // 8)
        cursor = await db.execute(
            "SELECT substr(sent_at, 1, 16) FROM chat_messages "
            "WHERE partner_id = ? AND sent_at < ? "
            "ORDER BY sent_at DESC LIMIT 1 OFFSET ?",
            (partner_id, before, take - 1),
        )
        row = await cursor.fetchone()
        since = row[0] if row else ""
        cursor = await db.execute(
            "SELECT message_id, from_me, sent_at, body, media FROM chat_messages "
            "WHERE partner_id = ? AND sent_at >= ? AND sent_at < ? ORDER BY sent_at",
            (partner_id, since, before),
        )
        rows = await cursor.fetchall()
        found = await asyncio.to_thread(_opened, fernet, rows) + found
        before = since
    return found[-limit:]


async def messages_since(
    partner_ids: list[str], since: str
) -> dict[str, list[dict[str, Any]]]:
    """messages_for, for several people at once: only what was sent at `since`
    (UTC) or later, by partner. Someone with nothing since isn't there."""
    fernet = _fernet()
    if fernet is None or not partner_ids:
        return {}
    marks = ",".join("?" for _ in partner_ids)
    cursor = await database.get_db().execute(
        "SELECT partner_id, message_id, from_me, sent_at, body, media FROM chat_messages "
        f"WHERE partner_id IN ({marks}) AND sent_at >= ? ORDER BY sent_at",
        (*partner_ids, since),
    )
    by_partner: dict[str, list[tuple]] = {}
    for partner_id, *row in await cursor.fetchall():
        by_partner.setdefault(partner_id, []).append(tuple(row))
    return await asyncio.to_thread(
        lambda: {pid: _opened(fernet, rows) for pid, rows in by_partner.items()}
    )


async def how_many_between(partner_ids: list[str], since: str, until: str) -> dict[str, int]:
    """How many messages are kept from between two times (UTC), by partner.
    Opens none."""
    if not partner_ids:
        return {}
    marks = ",".join("?" for _ in partner_ids)
    cursor = await database.get_db().execute(
        f"SELECT partner_id, COUNT(*) FROM chat_messages WHERE partner_id IN ({marks}) "
        "AND sent_at >= ? AND sent_at < ? GROUP BY partner_id",
        (*partner_ids, since, until),
    )
    return {row[0]: row[1] for row in await cursor.fetchall()}


def _opened(fernet: Any, rows: Any) -> list[dict[str, Any]]:
    """Rows of chat_messages, oldest first, as messages, each once. Touches no
    database, so it can run in a thread."""
    # The same message can arrive from the linked phone and from an export
    # (ids starting "x_"), which may name a file differently or not at all.
    # Per minute, side and words, keep as many as the source with more has: "ok"
    # sent twice stays two, but the phone's copy and the export's copy of one
    # message are one.
    groups: dict[tuple, dict[bool, list]] = {}
    for message_id, from_me, sent_at, body, media in rows:
        try:
            text = fernet.decrypt(bytes(body)).decode()
        except Exception:
            continue  # kept with another key
        media = chat_media.kind_of_text(text) if media is None else media or None
        # An export kept before there was a limit may hold a longer one.
        text = chat_media.plain(text[: whatsapp_gateway.LONGEST], media)
        message = {
            "message_id": message_id,
            "from_me": bool(from_me),
            "sent_at": sent_at,
            "text": text,
            "media": media,
        }
        same = (sent_at[:16], bool(from_me), text)
        from_export = message_id.startswith("x_")
        groups.setdefault(same, {True: [], False: []})[from_export].append(message)
    out = []
    for by_source in groups.values():
        phone, export = by_source[False], by_source[True]
        out.extend(phone if len(phone) >= len(export) else export)
    out.sort(key=lambda m: m["sent_at"])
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
        f"SELECT partner_id, status, messages, oldest_at, newest_at, error, started_at, finished_at, detailed, exported_at "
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
        "detailed",
        "exported_at",
    )
    return [dict(zip(names, row)) for row in await cursor.fetchall()]


MAX_WORDS = 30
MAX_WORD_LENGTH = 40


async def words_left_out(account_id: Optional[str]) -> list[str]:
    """Words whose messages this account doesn't want kept."""
    fernet = _fernet()
    if not account_id or fernet is None:
        return []
    cursor = await database.get_db().execute(
        "SELECT words FROM chat_filters WHERE account_id = ?", (account_id,)
    )
    row = await cursor.fetchone()
    if not row:
        return []
    try:
        import json

        return list(json.loads(fernet.decrypt(bytes(row[0])).decode()))
    except Exception:
        return []


def _left_out(text: str, words: list[str]) -> bool:
    """Whether a word starts any word of the text: "loan" leaves out "loans",
    but "hi" doesn't leave out "this" or "which"."""
    # The word kept in place of a file isn't the person's: "photo" leaves out no photo.
    lowered = chat_media.plain(text, chat_media.kind_of_text(text)).lower()
    return any(re.search(r"(?<!\w)" + re.escape(word), lowered) for word in words)


async def set_words_left_out(account_id: str, words: list[str]) -> int:
    """Save the list, and delete kept messages that contain any of the words
    from every partner of the account. Returns how many were deleted."""
    import json

    fernet = _fernet()
    if fernet is None:
        raise RuntimeError("no key to keep messages with")
    clean = list(dict.fromkeys(w.strip().lower() for w in words if w.strip()))
    db = database.get_db()
    if clean:
        await db.execute(
            "INSERT INTO chat_filters (account_id, words) VALUES (?, ?) "
            "ON CONFLICT(account_id) DO UPDATE SET words = excluded.words",
            (account_id, fernet.encrypt(json.dumps(clean).encode())),
        )
    else:
        await db.execute("DELETE FROM chat_filters WHERE account_id = ?", (account_id,))
    await db.commit()
    if not clean:
        return 0
    cursor = await db.execute(
        "SELECT id FROM partners WHERE owner_account_id = ?", (account_id,)
    )
    removed = 0
    from core import draft_changes

    for (partner_id,) in await cursor.fetchall():
        await draft_changes.leave_out(partner_id, clean)
        rows = await db.execute(
            "SELECT message_id, body FROM chat_messages WHERE partner_id = ?",
            (partner_id,),
        )
        doomed = []
        for message_id, body in await rows.fetchall():
            try:
                text = fernet.decrypt(bytes(body)).decode()
            except Exception:
                continue
            if _left_out(text, clean):
                doomed.append((partner_id, message_id))
        if doomed:
            # Count messages as the person sees them: one kept from both the
            # phone and an export is one message, though two rows.
            from core import chat_reactions

            before = len(await messages_for(partner_id))
            await chat_reactions.drop(partner_id, [m for _, m in doomed])
            await db.executemany(
                "DELETE FROM chat_messages WHERE partner_id = ? AND message_id = ?",
                doomed,
            )
            await db.commit()
            removed += before - len(await messages_for(partner_id))
            if await get_imports([partner_id]):
                await summarise(partner_id)
    return removed


async def forget_messages(partner_id: str) -> None:
    """Delete what's kept of a chat, keeping the person."""
    await purge(partner_id)


async def _owner_account(partner_id: str) -> Optional[str]:
    cursor = await database.get_db().execute(
        "SELECT owner_account_id FROM partners WHERE id = ?", (partner_id,)
    )
    row = await cursor.fetchone()
    return row[0] if row else None


async def _partner_exists(partner_id: str) -> bool:
    cursor = await database.get_db().execute(
        "SELECT 1 FROM partners WHERE id = ?", (partner_id,)
    )
    return await cursor.fetchone() is not None


async def purge(partner_id: str) -> None:
    """Delete everything kept for a partner, and stop reading their chat."""
    task = _tasks.pop(partner_id, None)
    if task is not None and task is not asyncio.current_task():
        task.cancel()
    from core import live_sync

    live_sync.forget(partner_id)
    db = database.get_db()
    await db.execute("DELETE FROM chat_messages WHERE partner_id = ?", (partner_id,))
    await db.execute("DELETE FROM chat_reactions WHERE partner_id = ?", (partner_id,))
    await db.execute("DELETE FROM chat_imports WHERE partner_id = ?", (partner_id,))
    await db.execute("DELETE FROM whatsapp_calls WHERE partner_id = ?", (partner_id,))
    await db.commit()
    # What was made of the chat goes with it.
    from core import chat_analysis, draft_changes

    await chat_analysis.forget(partner_id)
    # And what the person changed in the messages written from it.
    await draft_changes.forget(partner_id)
    # So does a relationship Diadi guessed from it and nobody checked.
    await database.clear_suggested_relationship(partner_id, _now())


async def keep(
    partner_id: str, messages: list[whatsapp_gateway.ChatMessage], in_full: bool = False
) -> bool:
    """Save messages, the reactions they came with and the summary, unless the
    partner was removed meanwhile: then nothing is left behind. False when
    they're gone. `in_full` says this was all the phone has of the chat."""
    from core import chat_reactions

    if not await _partner_exists(partner_id):
        await purge(partner_id)
        return False
    words = await words_left_out(await _owner_account(partner_id))
    if words:
        left_out = [m.message_id for m in messages if _left_out(m.text, words)]
        messages = [m for m in messages if not _left_out(m.text, words)]
        await chat_reactions.drop(partner_id, left_out)
    await save_messages(partner_id, messages)
    if in_full:
        await fill_media(partner_id)
    await summarise(partner_id, **({"detailed": 1} if in_full else {}))
    # After the summary: a reaction is kept only for a chat that is.
    await chat_reactions.save(partner_id, [r for m in messages for r in m.reactions])
    # Removed while saving: the removal's delete may have run before ours.
    if not await _partner_exists(partner_id):
        await purge(partner_id)
        return False
    return True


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


async def mark_exported(partner_id: str) -> None:
    """Note that an export was just added."""
    await _set_import(partner_id, exported_at=_now())


async def start_import(partner_id: str, chat_id: str) -> None:
    """Begin bringing in one chat, in the background.

    One read at a time per person: a call while one is starting or running
    does nothing. The place is taken before the first await, so requests that
    arrive together can't each start a read.
    """
    if import_running(partner_id):
        return
    _starting.add(partner_id)
    try:
        db = database.get_db()
        await db.execute(
            "INSERT OR REPLACE INTO chat_imports "
            "(partner_id, status, messages, started_at) VALUES (?, 'queued', 0, ?)",
            (partner_id, _now()),
        )
        await db.commit()
        _tasks[partner_id] = asyncio.create_task(_run_import(partner_id, chat_id))
    finally:
        _starting.discard(partner_id)


async def _run_import(partner_id: str, chat_id: str) -> None:
    gateway = whatsapp_gateway.get_gateway()
    try:
        if gateway is None:
            raise whatsapp_gateway.WhatsAppError("WhatsApp is off on this Diadi")
        async with _reading_gate():
            await _set_import(partner_id, status="reading")
            messages = await gateway.chat_messages(chat_id, MESSAGES_PER_CHAT)
            kept = await keep(partner_id, messages, in_full=True)
        if kept:
            await read_now(partner_id)
    except Exception as exc:  # the person sees "couldn't read", never the details
        logger.warning(f"[CHATS] Bringing in a chat failed: {type(exc).__name__}")
        try:
            await _set_import(
                partner_id, status="failed", error="couldn't_read", finished_at=_now()
            )
        except Exception:
            pass
    finally:
        if _tasks.get(partner_id) is asyncio.current_task():
            _tasks.pop(partner_id, None)


async def fail_orphaned_imports() -> int:
    """When the app starts: imports still "queued" or "reading" belonged to
    a server that stopped, and nothing will finish them. Mark them failed so
    the person sees that and can sync again, instead of a wait that never
    ends. Returns how many there were."""
    db = database.get_db()
    cursor = await db.execute(
        "UPDATE chat_imports SET status = 'failed', error = 'couldn''t_read', "
        "finished_at = ? WHERE status IN ('queued', 'reading')",
        (_now(),),
    )
    await db.commit()
    return cursor.rowcount


async def read_now(partner_id: str) -> None:
    """Start Diadi's read of a chat that was just brought in, so it is
    there before the person opens the partner (core/chat_analysis.py).
    Bringing the chat in has worked whether or not this does."""
    from core import chat_analysis

    try:
        await chat_analysis.start(partner_id)
    except Exception as exc:
        logger.warning(f"[CHATS] Starting a read failed: {type(exc).__name__}")


async def wait_for_imports() -> None:
    """Tests: let every running import finish."""
    while _tasks:
        await asyncio.gather(*list(_tasks.values()), return_exceptions=True)


def import_running(partner_id: str) -> bool:
    return partner_id in _tasks or partner_id in _starting


def partner_chat_id(row: dict) -> Optional[str]:
    chat_id = row.get("whatsapp_chat_id")
    return chat_id if isinstance(chat_id, str) and chat_id else None
