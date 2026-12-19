"""What to keep in mind about someone: your own notes, for you alone.

The "Keep in mind" section of a person's page (Kris, 2026-12-18) has two
kinds of line. Some come from your chat with them: they are part of Diadi's
read (core/chat_analysis.py, "getting_on", "keep_in_mind" and "dates"), each
citing the messages it rests on. The others you write yourself, and those live
here. A note can be a link, with or without a few words. Diadi never opens a
link: not for a title, a picture or a check, so no site learns it was kept.

Notes are kept encrypted with the chat key, and go when the person is
removed. Forgetting someone's chat leaves them: they are your words, not the
chat's. The other person never sees them, and nothing here reaches the
model, the facilitator or a call.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from typing import Any, Optional

from core import chat_store, database

MAX_NOTE_CHARS = 500
MAX_NOTES = 50


def available() -> bool:
    """Whether there is a key to keep notes with."""
    return chat_store._fernet() is not None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def notes_for(partner_id: str) -> list[dict[str, Any]]:
    """Your notes about someone, oldest first. One kept with another key is
    left out."""
    fernet = chat_store._fernet()
    if fernet is None:
        return []
    cursor = await database.get_db().execute(
        "SELECT id, body, created_at, updated_at, url FROM partner_notes "
        "WHERE partner_id = ? ORDER BY created_at, id",
        (partner_id,),
    )
    out = []
    for note_id, body, created_at, updated_at, url in await cursor.fetchall():
        try:
            text = fernet.decrypt(bytes(body)).decode()
            link = fernet.decrypt(bytes(url)).decode() if url else None
        except Exception:
            continue
        out.append(
            {
                "id": note_id,
                "text": text,
                "url": link,
                "created_at": created_at,
                "updated_at": updated_at,
            }
        )
    return out


async def add(partner_id: str, text: str, url: Optional[str] = None) -> Optional[dict[str, Any]]:
    """Keep a note; None when there are already as many as Diadi keeps."""
    fernet = chat_store._fernet()
    if fernet is None:
        raise RuntimeError("no key")
    db = database.get_db()
    note_id, now = secrets.token_hex(8), _now()
    # Counted in the same statement, so two requests can't both be the last.
    cursor = await db.execute(
        "INSERT INTO partner_notes (id, partner_id, body, url, created_at, updated_at) "
        "SELECT ?, ?, ?, ?, ?, ? WHERE "
        "(SELECT COUNT(*) FROM partner_notes WHERE partner_id = ?) < ?",
        (
            note_id,
            partner_id,
            fernet.encrypt(text.encode()),
            fernet.encrypt(url.encode()) if url else None,
            now,
            now,
            partner_id,
            MAX_NOTES,
        ),
    )
    await db.commit()
    if not cursor.rowcount:
        return None
    return {"id": note_id, "text": text, "url": url, "created_at": now, "updated_at": now}


async def change(
    partner_id: str, note_id: str, text: str, url: Optional[str] = None
) -> bool:
    """Reword a note. False when this person has no such note."""
    fernet = chat_store._fernet()
    if fernet is None:
        raise RuntimeError("no key")
    db = database.get_db()
    cursor = await db.execute(
        "UPDATE partner_notes SET body = ?, url = ?, updated_at = ? WHERE partner_id = ? AND id = ?",
        (
            fernet.encrypt(text.encode()),
            fernet.encrypt(url.encode()) if url else None,
            _now(),
            partner_id,
            note_id,
        ),
    )
    await db.commit()
    return bool(cursor.rowcount)


async def remove(partner_id: str, note_id: str) -> bool:
    db = database.get_db()
    cursor = await db.execute(
        "DELETE FROM partner_notes WHERE partner_id = ? AND id = ?", (partner_id, note_id)
    )
    await db.commit()
    return bool(cursor.rowcount)
