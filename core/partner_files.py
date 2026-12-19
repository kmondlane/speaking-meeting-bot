"""Files you keep about someone: the other half of your own notes.

Part of "Keep in mind" (core/partner_notes.py), under the same rules. A
file's name, type and content are encrypted with the chat key; only its size
and when it was added are kept in the clear. Files go when the person is
removed, and stay when their chat is forgotten: they are yours, not the
chat's. The other person never sees them, and nothing here reaches the model,
the facilitator or a call.

They live in the database, which is copied whole to the backup whenever it
changes (core/db_backup.py), so what one owner can keep is capped.
"""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timezone
from typing import Any, Optional

from core import chat_store, database

# Per person, and for all of one owner's people together.
MAX_FILES = 20
MAX_TOTAL_BYTES = 40 * 1024 * 1024

# Every file of whoever added this partner: on their account once they have
# one, otherwise from this browser.
_OWNERS_FILES = (
    "SELECT f.size FROM partner_files f JOIN partners p ON p.id = f.partner_id "
    "JOIN partners mine ON mine.id = ? WHERE "
    "(mine.owner_account_id IS NOT NULL AND p.owner_account_id = mine.owner_account_id) OR "
    "(mine.owner_account_id IS NULL AND p.owner_account_id IS NULL "
    "AND p.owner_session_id = mine.owner_session_id)"
)


def _opened(fernet: Any, row: Any) -> Optional[dict[str, Any]]:
    """A row as the page shows it; None for one kept with another key."""
    file_id, about, size, created_at = row[:4]
    try:
        info = json.loads(fernet.decrypt(bytes(about)).decode())
    except Exception:
        return None
    return {"id": file_id, "size": size, "created_at": created_at, **info}


async def files_for(partner_id: str) -> list[dict[str, Any]]:
    """Your files about someone, oldest first, without their content."""
    fernet = chat_store._fernet()
    if fernet is None:
        return []
    cursor = await database.get_db().execute(
        "SELECT id, about, size, created_at FROM partner_files "
        "WHERE partner_id = ? ORDER BY created_at, id",
        (partner_id,),
    )
    files = [_opened(fernet, row) for row in await cursor.fetchall()]
    return [f for f in files if f]


async def add(
    partner_id: str, name: str, kind: str, content_type: str, data: bytes
) -> Optional[dict[str, Any]]:
    """Keep a file; None when there is no room for it."""
    fernet = chat_store._fernet()
    if fernet is None:
        raise RuntimeError("no key")
    db = database.get_db()
    info = {"name": name, "kind": kind, "content_type": content_type}
    file_id, now = secrets.token_hex(8), datetime.now(timezone.utc).isoformat()
    # Counted in the same statement, so two uploads can't both be the last.
    cursor = await db.execute(
        "INSERT INTO partner_files (id, partner_id, about, data, size, created_at) "
        "SELECT ?, ?, ?, ?, ?, ? WHERE "
        "(SELECT COUNT(*) FROM partner_files WHERE partner_id = ?) < ? "
        f"AND (SELECT COALESCE(SUM(size), 0) FROM ({_OWNERS_FILES})) + ? <= ?",
        (
            file_id,
            partner_id,
            fernet.encrypt(json.dumps(info).encode()),
            fernet.encrypt(data),
            len(data),
            now,
            partner_id,
            MAX_FILES,
            partner_id,
            len(data),
            MAX_TOTAL_BYTES,
        ),
    )
    await db.commit()
    if not cursor.rowcount:
        return None
    return {"id": file_id, "size": len(data), "created_at": now, **info}


async def content(partner_id: str, file_id: str) -> Optional[dict[str, Any]]:
    """One file with its content, as "data"; None when this person has no such file."""
    fernet = chat_store._fernet()
    if fernet is None:
        return None
    cursor = await database.get_db().execute(
        "SELECT id, about, size, created_at, data FROM partner_files "
        "WHERE partner_id = ? AND id = ?",
        (partner_id, file_id),
    )
    row = await cursor.fetchone()
    opened = _opened(fernet, row) if row else None
    return {**opened, "data": fernet.decrypt(bytes(row[4]))} if opened else None


async def remove(partner_id: str, file_id: str) -> bool:
    db = database.get_db()
    cursor = await db.execute(
        "DELETE FROM partner_files WHERE partner_id = ? AND id = ?", (partner_id, file_id)
    )
    await db.commit()
    return bool(cursor.rowcount)
