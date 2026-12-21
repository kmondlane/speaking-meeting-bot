"""How much you were in touch each day, across everyone, for Home's graph.

Only counts, of what Diadi already keeps: messages in the chats you brought in
(both ways), calls someone made to you on WhatsApp (core/whatsapp_calls.py)
and Diadi calls that took place. No message is opened to be counted, no model
is asked and nothing is stored. A day with nothing kept isn't listed, so a
gap is never filled in.

Someone whose read says a person may be at risk is left out altogether, their
calls too, as Diadi recommends and shows nothing there elsewhere.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any, Iterable, Mapping

from core import chat_analysis, database

# Today and the 89 days before it. The page draws as many (days.ts).
DAYS = 90


async def at_risk(partner_ids: Iterable[str]) -> set[str]:
    """Whose kept read says someone may be at risk. Also when reading chats
    has since been switched off: the last answer stands."""
    out = set()
    for partner_id in partner_ids:
        result = ((await chat_analysis._stored(partner_id)) or {}).get("result")
        if result and result.get("safety"):
            out.add(partner_id)
    return out


async def _message_minutes(ids: list[str], since: str) -> list[tuple[str, int]]:
    """(minute, how many messages) for these people's chats.

    The same message can arrive from the linked phone and from an export (ids
    starting "x_"). As in chat_store.messages_for, but without opening any:
    per person, minute and side, as many as the source with more has."""
    marks = ", ".join("?" for _ in ids)
    cursor = await database.get_db().execute(
        "SELECT minute, MAX(n) FROM ("
        " SELECT partner_id, substr(sent_at, 1, 16) AS minute, from_me,"
        "  substr(message_id, 1, 2) = 'x_' AS exported, COUNT(*) AS n"
        f" FROM chat_messages WHERE partner_id IN ({marks}) AND sent_at >= ?"
        " GROUP BY partner_id, minute, from_me, exported"
        ") GROUP BY partner_id, minute, from_me",
        (*ids, since),
    )
    return [(row[0], row[1]) for row in await cursor.fetchall()]


async def by_day(
    chats: Iterable[str],
    held: Mapping[str, Iterable[datetime]],
    zone: tzinfo,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Each day with something on it, oldest first: {date, messages, calls}.

    `chats` are the people you added; `held` is when your Diadi calls with
    each person took place. Days are the reader's own, in `zone`."""
    now = now or datetime.now(timezone.utc)
    first = now.astimezone(zone).date() - timedelta(days=DAYS - 1)
    # A day early, in UTC, whatever the zone; the days themselves decide.
    since = (first - timedelta(days=1)).isoformat()
    hidden = await at_risk(chats)
    ids = sorted(set(chats) - hidden)
    messages: Counter[date] = Counter()
    calls: Counter[date] = Counter()

    def day(at: datetime) -> date:
        return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone(zone).date()

    if ids:
        for minute, count in await _message_minutes(ids, since):
            messages[day(datetime.fromisoformat(minute))] += count
        marks = ", ".join("?" for _ in ids)
        cursor = await database.get_db().execute(
            f"SELECT at FROM whatsapp_calls WHERE partner_id IN ({marks}) AND at >= ?",
            (*ids, since),
        )
        for (at,) in await cursor.fetchall():
            calls[day(chat_analysis._when(at))] += 1
    for partner_id, moments in held.items():
        if partner_id not in hidden:
            for at in moments:
                calls[day(at)] += 1
    today = day(now)
    return [
        {"date": d.isoformat(), "messages": messages[d], "calls": calls[d]}
        for d in sorted(messages.keys() | calls.keys())
        if first <= d <= today
    ]
