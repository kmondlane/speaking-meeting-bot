"""How much you were in touch each day, across everyone, and how things stood
with the people you were in touch with, for Home's graph.

How much is only counts, of what Diadi already keeps: messages in the chats you
brought in (both ways), how many of them held a photo or another file
(core/chat_media.py), emoji reactions (core/chat_reactions.py), calls someone
made to you on WhatsApp (core/whatsapp_calls.py) and Diadi calls that took
place. No message is opened to be counted, no model is asked and nothing is
stored. A day with nothing kept isn't listed, so a
gap is never filled in.

How things stood is the health model's own status (core/health.py:as_of),
worked out again from what had happened by that day, one per person you were
in touch with that day, and the average of those. It comes from the kept read
and who wrote when: the model isn't asked again. Diadi has no tone for every
message, and doesn't make one up. A person counts for no day before what the
read looked at, nor while it's too early to tell; a day with nobody left to
go on has no tone.

Someone whose read says a person may be at risk is left out altogether, their
calls too, as Diadi recommends and shows nothing there elsewhere.
"""

from __future__ import annotations

import asyncio
import hashlib
from collections import Counter, OrderedDict, defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any, Iterable, Mapping

from core import chat_analysis, chat_media, chat_reactions, database, health
from core.relationship_health import HealthResult, HealthStatus

# Today and the 89 days before it. The page draws as many (days.ts).
DAYS = 90

# Worst to best: the scale the average is taken on.
SCALE = (
    HealthStatus.STRAINED,
    HealthStatus.NEEDS_CARE,
    HealthStatus.STEADY,
    HealthStatus.FLOURISHING,
)


@dataclass
class Person:
    """What says how things stood with one person, day by day."""

    evidence: health.Evidence
    # When your Diadi calls with them took place.
    held: list[datetime] = field(default_factory=list)
    # What the calls showed after each one that counts, oldest first.
    calls: list[tuple[datetime, HealthResult]] = field(default_factory=list)


def average(standing: Mapping[str, int]) -> str | None:
    """One status for the day, everyone weighing the same. Halfway between
    two, the one that asks for more care."""
    people = sum(standing.values())
    if not people:
        return None
    total = sum(SCALE.index(HealthStatus(status)) * n for status, n in standing.items())
    # The nearest, with a half going down; in whole numbers.
    return SCALE[(2 * total + people - 1) // (2 * people)].value


# Worked out already: a fingerprint of all it rests on -> {day: status}. Only
# hashes, days and statuses, in memory, so a new message redoes one person.
_worked_out: OrderedDict[str, dict[date, str]] = OrderedDict()
MAX_WORKED_OUT = 1000


def _days_of(person: Person, zone: tzinfo, first: date) -> dict[date, str]:
    """How things stood with one person on each day you were in touch, as of
    the last contact that day."""
    # Whether the chat is current, and what waits now, say nothing of then.
    e = replace(person.evidence, current=False, waiting_since=None)
    mark = hashlib.sha256(repr((e, person.held, person.calls, str(zone), first)).encode())
    key = mark.hexdigest()
    if key in _worked_out:
        _worked_out.move_to_end(key)
        return _worked_out[key]
    # A day early whatever the zone, so older ones needn't be converted.
    since = datetime(first.year, first.month, first.day, tzinfo=timezone.utc) - timedelta(days=1)
    last: dict[date, datetime] = {}
    for at in [*(at for at, _ in [*e.times, *e.reactions]), *e.also_in_touch, *person.held]:
        if at >= since and (day := at.astimezone(zone).date()) >= first:
            last[day] = max(at, last.get(day, at))
    out = {}
    for day, at in last.items():
        calls = next((found for when, found in reversed(person.calls) if when <= at), None)
        status = health.as_of(replace(e, calls=calls), at)
        if status:
            out[day] = status.value
    _worked_out[key] = out
    while len(_worked_out) > MAX_WORKED_OUT:
        _worked_out.popitem(last=False)
    return out


def standing_by_day(
    people: Iterable[Person], zone: tzinfo, first: date
) -> dict[date, Counter[str]]:
    """For each day from `first`: how many of the people you were in touch
    with stood at each status."""
    out: dict[date, Counter[str]] = defaultdict(Counter)
    for person in people:
        for day, status in _days_of(person, zone, first).items():
            out[day][status] += 1
    return out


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
    people: Mapping[str, Person] | None = None,
) -> list[dict[str, Any]]:
    """Each day with something on it, oldest first: {date, messages, media,
    reactions, calls, tone, standing}. `media` is how many of the messages held
    a file, by kind.

    `chats` are the people you added; `held` is when your Diadi calls with
    each person took place; `people` is what says how things stood with each.
    Days are the reader's own, in `zone`."""
    now = now or datetime.now(timezone.utc)
    first = now.astimezone(zone).date() - timedelta(days=DAYS - 1)
    # A day early, in UTC, whatever the zone; the days themselves decide.
    since = (first - timedelta(days=1)).isoformat()
    hidden = await at_risk(chats)
    ids = sorted(set(chats) - hidden)
    messages: Counter[date] = Counter()
    calls: Counter[date] = Counter()
    reactions: Counter[date] = Counter()
    media: dict[date, Counter[str]] = defaultdict(Counter)

    def day(at: datetime) -> date:
        return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone(zone).date()

    if ids:
        for minute, count in await _message_minutes(ids, since):
            messages[day(datetime.fromisoformat(minute))] += count
        for minute, kinds in await chat_media.by_minute(ids, since):
            media[day(datetime.fromisoformat(minute))] += kinds
        for at in await chat_reactions.moments(ids, since):
            reactions[day(chat_analysis._when(at))] += 1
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
    # Only arithmetic, but for every day and person: off the event loop.
    seen = [person for partner_id, person in (people or {}).items() if partner_id not in hidden]
    standing = await asyncio.to_thread(standing_by_day, seen, zone, first)
    return [
        {
            "date": d.isoformat(),
            "messages": messages[d],
            "media": {kind: media[d][kind] for kind in chat_media.KINDS if media[d][kind]},
            "reactions": reactions[d],
            "calls": calls[d],
            "tone": average(standing.get(d, {})),
            "standing": dict(standing.get(d, {})),
        }
        for d in sorted(messages.keys() | reactions.keys() | calls.keys())
        if first <= d <= today
    ]
