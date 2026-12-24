"""The weekly note: an email, on Monday, saying how much is waiting.

Off unless someone turns it on in Settings, and only for an account. It says
how many of each thing there are and links to Home: never a name, a word from
a chat or a status. A week with nothing in it sends nothing.

Sends only with DIADI_REMINDERS=on. The hourly caller and the gathering of
what there is are in app/weekly_note_routes.py; here are the settings, the
wording and what is kept. Each week is taken before it is sent and given back
if sending fails, so at most one note goes out a week.

A stop link's token is kept only as a hash. Every note has its own, so the
link in an older one keeps working.
"""

from __future__ import annotations

import calendar
import hashlib
import os
import secrets
from datetime import date, datetime, timezone
from typing import Any, Iterable, Optional

import pytz

from core import database
from core.diadi_env import app_url
from core.notify import email_configured

# Monday, in the person's own time: from the first hour, with the later ones to
# catch up after a missed or failed run.
SEND_HOURS = range(8, 20)
DAYS_AHEAD = 7

SUBJECT = "Something in Diadi for this week"
# What each count says, for one and for more.
LINES = {
    "dates": (
        "date in the next 7 days",
        "dates in the next 7 days",
    ),
    "quiet": (
        "person it's been quiet with for longer than usual",
        "people it's been quiet with for longer than usual",
    ),
    "messages": ("message waiting for your answer", "messages waiting for your answer"),
    "requests": ("request for a call", "requests for a call"),
}


def reminders_token() -> str:
    return os.getenv("DIADI_REMINDERS_TOKEN", "")


def available() -> bool:
    """Whether this server can really send the note, so Settings only offers
    it where it can."""
    on = os.getenv("DIADI_REMINDERS", "").strip().lower() == "on"
    return bool(on and reminders_token() and email_configured() and app_url())


def now() -> datetime:
    return datetime.now(timezone.utc)


def due_week(at: datetime, time_zone: str) -> Optional[str]:
    """The week to send for, as "2030-W01", if it is time where they are."""
    local = at.astimezone(pytz.timezone(time_zone))
    if local.weekday() != 0 or local.hour not in SEND_HOURS:
        return None
    year, week, _day = local.isocalendar()
    return f"{year}-W{week:02d}"


def next_time(day: str, yearly: bool, today: date) -> Optional[date]:
    """The next time a date comes, or None once it has passed. As nextTime in
    web/src/components/partners/keep-in-mind.tsx."""
    when = date.fromisoformat(day)
    if not yearly:
        return when if when >= today else None
    for year in (today.year, today.year + 1):
        # 29 February is kept on the 28th in other years.
        last = calendar.monthrange(year, when.month)[1]
        again = date(year, when.month, min(when.day, last))
        if again >= today:
            return again
    return None


def counts_of(items: Iterable[Any], today: date) -> dict[str, int]:
    """What the note counts from a "Coming up" list: dates, quiet, messages
    and requests. Nothing else in the list is mentioned."""
    counts = dict.fromkeys(LINES, 0)
    for item in items:
        if item.type == "date":
            when = next_time(item.date, bool(item.yearly), today)
            if when and (when - today).days <= DAYS_AHEAD:
                counts["dates"] += 1
        elif item.type == "drifting":
            counts["quiet"] += 1
        elif item.type == "open_thread" and item.kind in ("message", "request"):
            counts[item.kind + "s"] += 1
    return {kind: n for kind, n in counts.items() if n}


def message(counts: dict[str, int], home_link: str, stop_link: str) -> dict[str, str]:
    lines = "\n".join(
        f"- {n} {LINES[kind][0 if n == 1 else 1]}" for kind, n in counts.items()
    )
    return {
        "subject": SUBJECT,
        "text": (
            f"This week in Diadi:\n\n{lines}\n\n"
            f"See them on Home: {home_link}\n\n"
            "You get this because you turned on the weekly note in Settings. "
            f"To stop it: {stop_link}"
        ),
    }


def example() -> dict[str, str]:
    """What a note looks like, for Settings."""
    return message(
        {"dates": 1, "quiet": 2, "messages": 1},
        "(a link to Home)",
        "(a link that stops it)",
    )


# --- What is kept --------------------------------------------------------------


async def get(account_id: str) -> Optional[dict[str, Any]]:
    cursor = await database.get_db().execute(
        "SELECT enabled, time_zone, week FROM weekly_notes WHERE account_id = ?",
        (account_id,),
    )
    row = await cursor.fetchone()
    return dict(row) if row else None


async def save(account_id: str, enabled: bool, time_zone: str) -> None:
    """Turn it on or off. The week already taken stays, so switching it off and
    on again doesn't bring a second note."""
    db = database.get_db()
    await db.execute(
        "INSERT INTO weekly_notes (account_id, enabled, time_zone) VALUES (?, ?, ?) "
        "ON CONFLICT(account_id) DO UPDATE SET enabled = excluded.enabled, "
        "time_zone = excluded.time_zone",
        (account_id, int(enabled), time_zone),
    )
    await db.commit()


async def subscribers() -> list[dict[str, Any]]:
    cursor = await database.get_db().execute(
        "SELECT w.account_id, w.time_zone, w.week, a.email FROM weekly_notes w "
        "JOIN accounts a ON a.id = w.account_id WHERE w.enabled = 1"
    )
    return [dict(row) for row in await cursor.fetchall()]


async def claim(account_id: str, week: str) -> bool:
    """Take this week for one account. False if it is already taken."""
    db = database.get_db()
    cursor = await db.execute(
        "UPDATE weekly_notes SET week = ? "
        "WHERE account_id = ? AND enabled = 1 AND week IS NOT ?",
        (week, account_id, week),
    )
    await db.commit()
    return cursor.rowcount == 1


async def release(account_id: str, week: str, before: Optional[str]) -> None:
    db = database.get_db()
    await db.execute(
        "UPDATE weekly_notes SET week = ? WHERE account_id = ? AND week = ?",
        (before, account_id, week),
    )
    await db.commit()


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def new_stop_token(account_id: str) -> str:
    token = secrets.token_urlsafe(32)
    db = database.get_db()
    await db.execute(
        "INSERT INTO weekly_note_stops (token_hash, account_id) VALUES (?, ?)",
        (_hash(token), account_id),
    )
    await db.commit()
    return token


async def account_for_stop(token: str) -> Optional[str]:
    cursor = await database.get_db().execute(
        "SELECT account_id FROM weekly_note_stops WHERE token_hash = ?", (_hash(token),)
    )
    row = await cursor.fetchone()
    return row[0] if row else None


async def stop(account_id: str) -> None:
    db = database.get_db()
    await db.execute(
        "UPDATE weekly_notes SET enabled = 0 WHERE account_id = ?", (account_id,)
    )
    await db.commit()
