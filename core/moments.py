"""When a message Diadi suggests stops fitting.

A suggested message answers something said at a time: "I'm hosting tonight",
"are you free tomorrow?". Two days later "sounds fun, what time?" is wrong,
however good it was when it was written. So every suggested message, idea and
draft carries the moment it is about, and is shown only while that moment
lasts (Kris, 2026-12-24):

- the time words in the messages it answers ("tonight", "tomorrow", "this
  weekend", "on Friday"), counted from the day each was sent;
- the time words in the draft itself ("see you tonight"), counted from the day
  it was written;
- the last day the model says it fits ("until"), when it gives one. Around New
  Year a model writes it in the year just gone, which is put right
  (_last_day_meant).

The earliest of these is when it is over. A draft written after the moment
was over may still answer it ("sorry I missed it, how did it go?"), but not
as if it were still ahead: one that asks what time or says "see you there" is
left out.

Days are the reader's own: the browser says its time zone with every request
(app/middleware.py, ReaderTimeMiddleware). Without one, a day is taken to end
when it has ended everywhere, so nothing is put away early because Diadi
guessed the zone.

Only the words are read, here and in memory; nothing is kept and nothing
goes to the model.
"""

from __future__ import annotations

import re
from contextvars import ContextVar
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from functools import lru_cache, partial
from typing import Any, Iterable, Optional

import pytz

# The reader's time zone for this request, set by app/middleware.py. Reads
# started during a request take it with them (asyncio copies it).
_ZONE: ContextVar[Optional[str]] = ContextVar("diadi_reader_zone", default=None)

# The last time zone on Earth to end a day: UTC-12.
_LAST = timezone(timedelta(hours=-12))


def set_zone(name: Optional[str]) -> None:
    _ZONE.set(name if zone_from(name) is not None else None)


def zone_from(name: Optional[str]) -> Optional[tzinfo]:
    """A time zone from its name ("Europe/London"), or None."""
    if not name or len(name) > 64:
        return None
    try:
        return pytz.timezone(name)
    except (pytz.UnknownTimeZoneError, ValueError, AttributeError):
        return None


def reader_zone() -> Optional[tzinfo]:
    """The reader's time zone, when their browser said it."""
    return zone_from(_ZONE.get())


def zone_name() -> Optional[str]:
    return _ZONE.get() if reader_zone() is not None else None


def now() -> datetime:
    return datetime.now(timezone.utc)


def today(at: Optional[datetime] = None) -> date:
    """The reader's date: in their zone, or UTC when it isn't known."""
    at = at or now()
    return at.astimezone(reader_zone() or timezone.utc).date()


def today_line(at: Optional[datetime] = None) -> str:
    """For a prompt: today's date, in the reader's own calendar."""
    day = today(at)
    zone = zone_name()
    where = f" where the reader lives ({zone})" if zone else ""
    return f"Today is {day:%a %Y-%m-%d}{where}."


def local(at: datetime) -> datetime:
    """A time as the reader's clock shows it (UTC when the zone isn't known)."""
    return at.astimezone(reader_zone() or timezone.utc)


def when(iso: str) -> datetime:
    at = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Time words
# ---------------------------------------------------------------------------

_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

# Words for "the day it was said", in the languages the read covers.
_SAME_DAY = re.compile(
    r"\b(?:tonight|tonite|today|this (?:morning|afternoon|evening)|later on|"
    r"hoy|esta (?:noche|tarde|mañana)|hoje|esta noite|ce soir|aujourd'hui|"
    r"heute(?: abend)?|vanavond|vandaag|stasera|oggi)\b",
    re.IGNORECASE,
)
_NEXT_DAY = re.compile(
    r"\b(?:tomorrow|tmrw|tmr|amanhã|demain|domani|"
    # Also "morning": "por la mañana", "esta mañana", "guten Morgen", "heute Morgen".
    r"(?<!\bla )(?<!\besta )(?<!\bcada )(?<!\bbuena )mañana|"
    r"(?<!\bguten )(?<!\bgoede )(?<!\bgoeie )(?<!\bam )(?<!\bjeden )(?<!\bdiesen )(?<!\bheute )(?<!\belke )"
    r"(?<!\bde )morgen)\b",
    re.IGNORECASE,
)
_WEEKEND = re.compile(r"\b(?:this|the) weekend\b", re.IGNORECASE)
_WEEKDAY = re.compile(
    r"\b(next\s+|last\s+|any\s+|every\s+)?(" + "|".join(_WEEKDAYS) + r")\b",
    re.IGNORECASE,
)
# A draft that treats the moment as still ahead.
_AHEAD = re.compile(
    r"\b(?:what time|see you (?:there|then|later|soon)|on my way|count me in|"
    r"i'?ll be there|i'?ll come)\b",
    re.IGNORECASE,
)


def last_day(text: str, said: date) -> Optional[date]:
    """The last day the time words in `text` point at, counted from the day it
    was said; None when it names no day."""
    days = days_named(text, said)
    return max(days) if days else None


def days_named(text: str, said: date) -> list[date]:
    """Every day the time words in `text` point at, counted from the day it
    was said."""
    days: list[date] = []
    if _SAME_DAY.search(text):
        days.append(said)
    if _NEXT_DAY.search(text):
        days.append(said + timedelta(days=1))
    if _WEEKEND.search(text):
        # Through Sunday; said on a Sunday, that Sunday.
        days.append(said + timedelta(days=(6 - said.weekday()) % 7))
    for match in _WEEKDAY.finditer(text):
        # A day gone by, or any one: no moment to end.
        if match.group(1) and match.group(1).split()[0].lower() in ("last", "any", "every"):
            continue
        ahead = (_WEEKDAYS.index(match.group(2).lower()) - said.weekday()) % 7
        if match.group(1):
            # "Next Friday" is this coming one to some, the one after to
            # others: the later, so nothing is put away early.
            ahead = ahead + 7 if ahead else 7
        days.append(said + timedelta(days=ahead))
    return days


def _end_of(day: date) -> datetime:
    """When that day is over for the reader; where they are isn't known, when
    it is over everywhere."""
    zone = reader_zone()
    if zone is None:
        return datetime.combine(day + timedelta(days=1), time(), _LAST)
    midnight = datetime.combine(day + timedelta(days=1), time())
    localize = getattr(zone, "localize", None)
    start = localize(midnight) if localize else midnight.replace(tzinfo=zone)
    return start.astimezone(timezone.utc)


def _day_said(at: datetime) -> date:
    """The day something was said, as the reader's calendar has it (UTC when
    the zone isn't known)."""
    return at.astimezone(reader_zone() or timezone.utc).date()


# Every UTC offset in use, from UTC-12 to UTC+14, in quarter hours.
_OFFSETS = [timedelta(minutes=15 * n) for n in range(-12 * 4, 14 * 4 + 1)]


def ends(text: str, said_at: datetime) -> Optional[datetime]:
    """When the moment `text` speaks of is over, from when it was said.
    Without the reader's zone, once it is over everywhere: the latest end over
    every offset, each counting from its own day. (The day it was said at
    UTC-12 with the end at UTC-12 would put "tonight" said at 11:00 UTC away
    at 12:00 UTC, before the evening anywhere.)"""
    if reader_zone() is not None:
        day = last_day(text, _day_said(said_at))
        return _end_of(day) if day else None
    found: list[datetime] = []
    # The text is looked through once for each day it may have been said on, not
    # once for each offset: a long one took over a second.
    last_from = lru_cache(partial(last_day, text))
    for offset in _OFFSETS:
        zone = timezone(offset)
        day = last_from(said_at.astimezone(zone).date())
        if day is None:
            return None
        found.append(datetime.combine(day + timedelta(days=1), time(), zone))
    return max(found).astimezone(timezone.utc)


def today_ends(text: str, said_at: datetime, at: Optional[datetime] = None) -> Optional[datetime]:
    """When today is over for the reader, if `text` speaks of today ("come
    round tonight", or "tomorrow" said yesterday) and today isn't over yet;
    otherwise None. Same days as ends(): the reader's, or without a zone the
    latest the day could end anywhere, so it doesn't go early: the latest
    end over every offset where the day it names is today."""
    at = at or now()
    if reader_zone() is not None:
        day = _day_said(at)
        if day not in days_named(text, _day_said(said_at)):
            return None
        end = _end_of(day)
        return end if at < end else None
    found: list[datetime] = []
    named_from = lru_cache(partial(days_named, text))
    for offset in _OFFSETS:
        zone = timezone(offset)
        day = at.astimezone(zone).date()
        if day in named_from(said_at.astimezone(zone).date()):
            found.append(datetime.combine(day + timedelta(days=1), time(), zone))
    return max(found).astimezone(timezone.utc) if found else None


def _date(value: Any) -> Optional[date]:
    if not isinstance(value, str):
        return None
    value = value.strip()[:10]
    try:
        day = date.fromisoformat(value)
    except ValueError:
        # The last of February, in a year that has no 29th.
        if not re.fullmatch(r"\d{4}-02-29", value):
            return None
        day = date.fromisoformat(value[:8] + "28")
    # A year no message means ("9999-12-31") is no day, and would run off the
    # end of the calendar when its end is worked out.
    return day if 2000 <= day.year <= 2100 else None


# Nearer ahead than behind: "2026-01-03", written on 29 December 2026.
_HALF_A_YEAR = 183
# A model may be a year or two behind, not more.
_YEARS_BEHIND = 2


def _last_day_meant(until: Any, written: date, cited: list[date]) -> Optional[date]:
    """The model's last day for a message it wrote on `written`, resting on
    messages sent on the days `cited`.

    A last day long gone when the message was written is the coming one with
    the wrong year (eight of 60 drafts vanished that way in a test on 29
    December 2026), as long as it is soon and the messages came after it: a
    message can't have run out before what it answers was said. A chat that
    goes back a year may have one of each: where any was said in the months up
    to that day, it may well be the day that was meant, and isn't moved.
    Otherwise the model is taken at its word, and the message is over."""
    day = _date(until)
    if day is None or day >= written or (cited and max(cited) <= day):
        return day
    if any(0 <= (day - said).days <= _HALF_A_YEAR for said in cited):
        return day
    # Nor in a chat that has been quiet since then.
    if cited and (written - max(cited)).days > _HALF_A_YEAR:
        return day
    # Without the reader's zone it may still be the day before where they are.
    earliest = 0 if reader_zone() is not None else -1
    for year in (written.year, written.year + 1):
        coming = _date(f"{year}-{until.strip()[5:10]}")
        if (
            coming
            and year - day.year <= _YEARS_BEHIND
            and earliest <= (coming - written).days <= _HALF_A_YEAR
        ):
            return coming
    return day


def holiday_itself(until: Any, day: str, written: date, cited: Iterable[dict[str, Any]]) -> bool:
    """Whether the model's last day for a holiday's message is the holiday
    `day` itself, with the wrong year too, and not the one a year ago that
    messages from back then speak of."""
    said_on = [_day_said(when(message["sent_at"])) for message in cited]
    meant = _last_day_meant(until, written, said_on)
    # The day after the holiday, it is over by now and still the one meant.
    return meant is not None and (
        meant.isoformat() == day
        or (meant.isoformat()[4:] == day[4:] and not any(said <= meant for said in said_on))
    )


def over_at(
    *,
    draft: str,
    made_at: Optional[datetime],
    cited: Iterable[dict[str, Any]],
    until: Any = None,
    kind: str = "",
) -> Optional[datetime]:
    """When a suggested message stops fitting, or None while it names no
    moment. `cited` are the messages it rests on (text, sent_at); `made_at`
    when it was written; `until` the model's last day for it.

    A thank-you looks back: what it thanks for having passed doesn't end it."""
    made_at, cited = made_at or now(), list(cited)
    found: list[datetime] = []
    if kind != "thanks":
        for message in cited:
            if not message.get("text"):
                continue
            end = ends(message["text"], when(message["sent_at"]))
            if end is None:
                continue
            if end > made_at:
                found.append(end)
            elif _AHEAD.search(draft):
                # Written after the moment, taking it up as if it were still
                # ahead. "Today" in it is today: its own words end it below.
                found.append(made_at)
    own = ends(draft, made_at)
    if own is not None:
        found.append(own)
    said_on = [_day_said(when(message["sent_at"])) for message in cited]
    day = _last_day_meant(until, _day_said(made_at), said_on)
    if day is not None:
        found.append(_end_of(day))
    return min(found) if found else None


def still_fits(over: Optional[datetime], at: Optional[datetime] = None) -> bool:
    return over is None or (at or now()) < over


PROMPT_RULE = (
    "- Every message is tied to its moment. Read each message's date against today. "
    "When what it is about is already over (an evening that has passed, a day that has "
    "gone, an invitation whose time is past), never answer it as if it were still "
    "ahead: no \"sounds fun, what time?\", no \"see you tonight\". If it still deserves "
    "an answer, write one that fits today, owning that it is late (\"sorry I missed "
    "this, how did it go?\") or picking it up again for a new day. If nothing fits any "
    "more, leave it out.\n"
)
