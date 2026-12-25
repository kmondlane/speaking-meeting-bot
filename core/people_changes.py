"""Whether anything behind people's statuses changed, cheaply.

A status (core/health.py) is worked out again on every request from the kept
read and from who wrote when, so the server never holds a stale one. The
screens do: Home, People and a person's page each keep what they
last fetched. Live sync (core/live_sync.py) keeps new messages and starts a
new read without anyone asking, so those screens need a way to find out.

`stamp` is that way: a short fingerprint of what a status, its reason, the
chat lines on People, Home's graph and Coming up rest on, for the people one person added.
The screens ask for it every few seconds and fetch again only when it moved.

It opens no message, asks no model and starts no read: a few indexed
queries over the person's own rows (plus, in the route, their talks), never
a read of a chat. It says nothing about anyone either: an opaque hash, for
the owner alone.

What goes in:

- each person's row (name, relationship, tags: the circles of the wreath);
- how many messages are kept, how many hold a file, and the newest one, as
  live sync keeps them;
- how many reactions are kept, and the newest (core/chat_reactions.py);
- where the chat's import stands, and whether it counts as current
  (core/health.py:is_current), which lapses when the phone stops answering;
- open points hidden or marked (chat_suggestion_marks), which change what
  is still open;
- who was marked for a holiday (core/occasions.py), so its page and Home's
  banner agree on every device;
- where the read stands: running, kept or failed, and when;
- WhatsApp calls received (core/whatsapp_calls.py);
- goals kept, put away or brought into a call with each person
  (core/goal_proposals.py): shown on their page, with "Add goal";
- the hour, since a silence becomes drifting as time passes with no message.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, Optional

from core import database


def _marks(ids: list[str]) -> str:
    return ", ".join("?" for _ in ids)


async def stamp(
    partner_ids: Iterable[str],
    now: Optional[datetime] = None,
    rows: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> str:
    """A fingerprint of everything a status for these people rests on.

    `rows` are the partner rows (id -> row) when the caller has them already;
    they say which chat is kept live, for whether it is current.
    """
    from core import chat_analysis, health

    ids = sorted(set(partner_ids))
    now = now or datetime.now(timezone.utc)
    digest = hashlib.sha256(now.strftime("%Y-%m-%dT%H").encode())
    if not ids:
        return digest.hexdigest()[:20]
    db = database.get_db()
    marks = _marks(ids)
    queries = (
        f"SELECT id, name, relationship_context, tags, updated_at FROM partners "
        f"WHERE id IN ({marks}) ORDER BY id",
        "SELECT partner_id, COUNT(*), MAX(sent_at), COUNT(NULLIF(media, '')) FROM chat_messages "
        f"WHERE partner_id IN ({marks}) GROUP BY partner_id ORDER BY partner_id",
        f"SELECT partner_id, status, messages, newest_at FROM chat_imports "
        f"WHERE partner_id IN ({marks}) ORDER BY partner_id",
        f"SELECT partner_id, status, fingerprint, analysed_at, attempted_at, "
        f"body IS NOT NULL FROM chat_analyses WHERE partner_id IN ({marks}) "
        f"ORDER BY partner_id",
        f"SELECT partner_id, COUNT(*), MAX(at) FROM whatsapp_calls "
        f"WHERE partner_id IN ({marks}) GROUP BY partner_id ORDER BY partner_id",
        "SELECT partner_id, COUNT(*), COUNT(emoji), MAX(at) FROM chat_reactions "
        f"WHERE partner_id IN ({marks}) GROUP BY partner_id ORDER BY partner_id",
        f"SELECT partner_id, suggestion_id, action FROM chat_suggestion_marks "
        f"WHERE partner_id IN ({marks}) ORDER BY partner_id, suggestion_id, action",
        f"SELECT partner_id, occasion_id, action, at FROM occasion_marks "
        f"WHERE partner_id IN ({marks}) ORDER BY partner_id, occasion_id",
        f"SELECT partner_id, id, status, updated_at FROM partner_goals "
        f"WHERE partner_id IN ({marks}) ORDER BY partner_id, id",
    )
    for query in queries:
        cursor = await db.execute(query, ids)
        for row in await cursor.fetchall():
            digest.update(repr(tuple(row)).encode())
        digest.update(b"|")
    # Whether the chat is current, not when it was last looked at: a look
    # that keeps nothing changes no status, but a phone that stopped
    # answering does, half an hour on, whatever the hour.
    if rows is None:
        cursor = await db.execute(f"SELECT * FROM partners WHERE id IN ({marks})", ids)
        rows = {row["id"]: dict(row) for row in await cursor.fetchall()}
    cursor = await db.execute(
        f"SELECT partner_id, status, finished_at FROM chat_imports "
        f"WHERE partner_id IN ({marks}) ORDER BY partner_id",
        ids,
    )
    for imported in await cursor.fetchall():
        row = rows.get(imported["partner_id"])
        if row is not None and health.is_current(dict(row), dict(imported), now):
            digest.update(f"current:{imported['partner_id']}".encode())
    # A read under way shows as "reading" on People; its end is a new status.
    for partner_id in ids:
        if chat_analysis.running(partner_id):
            digest.update(f"running:{partner_id}".encode())
    return digest.hexdigest()[:20]
