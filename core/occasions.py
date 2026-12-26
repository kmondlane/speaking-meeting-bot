"""Holidays: who you have wished well, and who wished you (Kris, 2026-12-25).

Around a holiday, Home has a banner that opens its page
(app/occasion_routes.py). The page lists everyone you added with, for each:

- whether you wished them well. Diadi sees it in what you wrote in your kept
  chat with them (core/greetings.py), or you mark it yourself, for a greeting
  given by text, by phone or in person. What you mark wins, until you write
  another greeting.
- whether they wished you, and you haven't written or reacted since. That
  claims something about now, so it is only said of a chat Diadi keeps
  current, as in core/coming_up.py, and never where someone may be at risk or
  suggestions are muted.

Which greeting to give someone is always yours to choose: nothing here, or on
the page, guesses what anyone celebrates. Nothing is sent, and no model is
asked. All that is kept is what you marked, for that holiday that year.

To add a holiday, add it to OCCASIONS. The page and its banner come with it.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Optional

from core import chat_analysis, chat_reactions, chat_store, database, greetings, health, moments

MARKS = ("said", "not_said", "skipped")
# The list goes by how much you two wrote in this long before the holiday, so
# it stays in the same order all through it.
CLOSE_DAYS = 90
# "You too!" gives a greeting back when it comes this soon after theirs.
RETURNED_WITHIN = timedelta(days=2)


@dataclass(frozen=True)
class Occasion:
    key: str
    name: str
    # "You wished 3 people <wish>."
    wish: str
    month: int
    day: int
    # Days around the day itself: when its page is open, and from when a
    # greeting counts.
    opens_before: int
    closes_after: int
    counts_before: int
    greeting: greetings.Greeting
    # To choose from, for a message.
    greetings: tuple[str, ...]
    # The same once the day has passed by more than `late_after` days.
    late_greetings: tuple[str, ...] = ()
    late_after: int = 0


OCCASIONS = (
    Occasion(
        key="christmas",
        name="Christmas",
        wish="a merry Christmas",
        month=12,
        day=25,
        opens_before=7,
        closes_after=3,
        counts_before=10,
        greeting=greetings.CHRISTMAS,
        greetings=("Merry Christmas", "Happy Christmas", "Happy holidays"),
        late_greetings=("Hope you had a lovely Christmas", "Happy holidays"),
        late_after=1,
    ),
    Occasion(
        key="new-year",
        name="New Year",
        wish="a happy New Year",
        month=1,
        day=1,
        opens_before=3,
        closes_after=6,
        # "Merry Christmas and a happy New Year" counts for both.
        counts_before=12,
        greeting=greetings.NEW_YEAR,
        greetings=("Happy New Year",),
    ),
)


@dataclass(frozen=True)
class Open:
    """A holiday whose page is open: this year's."""

    occasion: Occasion
    on: date

    @property
    def id(self) -> str:
        return f"{self.occasion.key}-{self.on.year}"

    @property
    def since(self) -> datetime:
        """When a greeting starts to count, on the reader's clock."""
        return _start_of(self.on - timedelta(days=self.occasion.counts_before))

    def greetings(self, today: date) -> tuple[str, ...]:
        """What to choose from today: never "Merry Christmas" days after it."""
        late = today > self.on + timedelta(days=self.occasion.late_after)
        return (late and self.occasion.late_greetings) or self.occasion.greetings


def _start_of(day: date) -> datetime:
    zone = moments.reader_zone() or timezone.utc
    midnight = datetime.combine(day, time())
    localize = getattr(zone, "localize", None)
    start = localize(midnight) if localize else midnight.replace(tzinfo=zone)
    return start.astimezone(timezone.utc)


def open_on(today: date) -> list[Open]:
    """The holidays whose pages are open that day, soonest first."""
    out = []
    for occasion in OCCASIONS:
        for year in (today.year, today.year + 1):
            on = date(year, occasion.month, occasion.day)
            opens = on - timedelta(days=occasion.opens_before)
            if opens <= today <= on + timedelta(days=occasion.closes_after):
                out.append(Open(occasion, on))
    return sorted(out, key=lambda found: found.on)


def find(occasion_id: str, today: date) -> Optional[Open]:
    return next((found for found in open_on(today) if found.id == occasion_id), None)


# ---------------------------------------------------------------------------
# What you marked yourself
# ---------------------------------------------------------------------------


async def mark(occasion_id: str, partner_id: str, action: str) -> None:
    """`said`: you wished them well some other way. `not_said`: you haven't
    after all. `skipped`: not this person."""
    if action not in MARKS:
        raise ValueError("not a mark")
    db = database.get_db()
    await db.execute(
        "INSERT OR REPLACE INTO occasion_marks (partner_id, occasion_id, action, at) "
        "VALUES (?, ?, ?, ?)",
        (partner_id, occasion_id, action, moments.now().isoformat()),
    )
    await db.commit()


async def _marks(occasion_id: str, partner_ids: list[str]) -> dict[str, tuple[str, str]]:
    places = ", ".join("?" for _ in partner_ids)
    cursor = await database.get_db().execute(
        "SELECT partner_id, action, at FROM occasion_marks "
        f"WHERE occasion_id = ? AND partner_id IN ({places})",
        (occasion_id, *partner_ids),
    )
    return {row[0]: (row[1], row[2]) for row in await cursor.fetchall()}


# ---------------------------------------------------------------------------
# Who stands where
# ---------------------------------------------------------------------------


def greeted(
    messages: list[dict[str, Any]], greeting: greetings.Greeting
) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]]]:
    """Your latest greeting among these messages (oldest first), and theirs:
    a "happy holidays" a week ago, answered, doesn't stand in for today's.
    "You too!" soon after theirs is yours."""
    mine: Optional[dict[str, Any]] = None
    theirs: Optional[dict[str, Any]] = None
    for message in messages:
        said = greetings.says(message["text"], greeting)
        if not message["from_me"]:
            theirs = message if said else theirs
        elif said or (
            theirs
            and moments.when(message["sent_at"]) - moments.when(theirs["sent_at"])
            <= RETURNED_WITHIN
            and greetings.returns(message["text"])
        ):
            mine = message
    return mine, theirs


async def wishes_sent(found: Open, partner_ids: list[str], but: str) -> list[str]:
    """What you wrote to wish others well this season, any holiday's greeting,
    the latest to each and not the one to `but`: how your greetings run
    (core/holiday_messages.py)."""
    ids = [pid for pid in partner_ids if pid != but]
    # Nothing of any chat reaches the model while that is switched off.
    if not ids or not chat_analysis.drafts_enabled():
        return []
    messages = await chat_store.messages_since(ids, found.since.isoformat())

    def latest() -> list[str]:
        sent = (
            [
                m["text"]
                for m in chat
                if m["from_me"]
                and any(greetings.says(m["text"], o.greeting) for o in OCCASIONS)
            ]
            for chat in messages.values()
        )
        return [texts[-1] for texts in sent if texts]

    return await asyncio.to_thread(latest)


async def _may_nudge(partner_id: str, kept: int) -> tuple[bool, bool]:
    """Whether Diadi may say they are waiting for you, and whether someone may
    be at risk: the same answers as Coming up's (core/coming_up.py)."""
    read = await chat_analysis.for_coming_up(partner_id)
    if read is None:
        return False, False
    if read["safety"]:
        return False, True
    if read["muted"] or (read["unread"] and kept >= chat_analysis.MIN_MESSAGES):
        return False, False
    return True, False


async def people_for(found: Open, rows: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Everyone in `rows` (your partner rows, by id) and where they stand,
    those you write with most first."""
    ids = list(rows)
    if not ids:
        return []
    marked = await _marks(found.id, ids)
    since = found.since
    messages: dict[str, list[dict[str, Any]]] = {}
    # Diadi reads nothing in a chat while reading chats is switched off.
    if chat_analysis.analysis_enabled():
        messages = await chat_store.messages_since(ids, since.isoformat())
    # A long holiday's worth of messages: not on the server's event loop.
    wished = await asyncio.to_thread(
        lambda: {pid: greeted(chat, found.occasion.greeting) for pid, chat in messages.items()}
    )
    before = await chat_store.how_many_between(
        ids, (since - timedelta(days=CLOSE_DAYS)).isoformat(), since.isoformat()
    )
    imports = {i["partner_id"]: i for i in await chat_store.get_imports(ids)}
    now = datetime.now(timezone.utc)

    out = []
    for partner_id, row in rows.items():
        mine, theirs = wished.get(partner_id, (None, None))
        action, at = marked.get(partner_id, (None, None))
        by = None
        if action == "said":
            by = "you"
        elif mine and (not at or moments.when(mine["sent_at"]) > moments.when(at)):
            by = "message"
        person = {
            "partner_id": partner_id,
            "name": row["name"],
            "has_photo": bool(row["has_photo"]),
            "tags": row["tags"],
            "said": by is not None,
            "said_by": by,
            "said_at": mine["sent_at"] if by == "message" and mine else at if by else None,
            "skipped": action == "skipped" and by is None,
            "wished_you_at": theirs["sent_at"] if theirs else None,
            "waiting": False,
        }
        if theirs and by is None:
            imported = imports.get(partner_id)
            may, at_risk = await _may_nudge(partner_id, (imported or {}).get("messages") or 0)
            if at_risk:
                person["wished_you_at"] = None
            since_theirs = [
                m for m in messages[partner_id] if m["sent_at"] >= theirs["sent_at"]
            ]
            written = any(m["from_me"] for m in since_theirs)
            if (
                may
                and not person["skipped"]
                and not written
                and imported
                and health.is_current(row, imported, now)
            ):
                # A heart on the photo they sent after it answers it as well.
                reactions = await chat_reactions.times_for(
                    partner_id, [m["message_id"] for m in since_theirs]
                )
                person["waiting"] = not any(r["from_me"] for r in reactions)
        out.append(person)
    out.sort(key=lambda p: (-before.get(p["partner_id"], 0), p["name"].casefold()))
    return out
