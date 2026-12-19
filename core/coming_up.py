"""What needs the owner's attention with each person, for "Coming up".

Everything here is worked out from what Diadi already keeps, for the person
who keeps it alone. No model is asked, and nothing new is stored except that
an insight was seen.

- Drifting: longer without contact than is usual for the two of you. The
  yardstick is your own rhythm with that person (`rhythm`), never a number of
  days that fits everyone. Someone you write to daily drifts within days; a
  friend you hear from every other month doesn't for a season. Too little
  history and there is no rhythm, so nothing is said.
- An unanswered message: the last message in the chat is theirs, isn't only a
  sign-off ("ok", a thumbs up), and has waited longer than you usually take.

Both claim something about now ("you haven't written"), so they are only made
of a chat that Diadi is keeping current. A chat brought in from an export, or
one whose phone hasn't answered for a while, stays silent: you may well have
written since.

Where the read shows someone may be at risk Diadi recommends nothing, and
where suggestions are turned off for a person it doesn't nudge about writing
to them, as everywhere else.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from statistics import median, quantiles
from typing import Any, Iterable, Optional

from core import chat_analysis, chat_store, database, keep_rules, live_sync, whatsapp_calls

# Fewer gaps between days in touch than this, and there's no rhythm to speak of.
MIN_GAPS = 5
# Only the latest gaps count: how the two of you are now, not years ago.
GAPS = 40
# Drifting is this many times the usual gap, and also past the longer gaps
# you two normally have (nine in ten are shorter than `quantiles` gives).
TIMES_USUAL = 2.0
PAST_LONG_GAPS = 1.25
# A message waits at least this long before it counts as unanswered.
MIN_WAIT_HOURS = 1.0
# After this it's no longer something to answer; drifting takes over.
MAX_WAIT_DAYS = 30
# A chat is current if the phone was read within this many sweeps.
CURRENT_SWEEPS = 3
# How long an insight counts as new.
INSIGHT_DAYS = 7
QUOTE_CHARS = 140

# Messages that close a conversation rather than ask for anything. English
# only, and only when they're the whole message.
_CLOSING = (
    r"(ok(ay)?|k|kk|yes|yep|yeah|yup|no|nope|sure|cool|great|perfect|lovely|nice|fine|"
    r"(thanks?( you)?|thx|ty|cheers)( (so|very) much| a lot)?|will do|sounds good|got it|"
    r"no problem|no worries|np|you too|same|bye|good ?night|night|see you( then| soon| there)?|"
    r"(ha)+h?|lol)"
)
_SIGN_OFF = re.compile(rf"{_CLOSING}( {_CLOSING})*")


@dataclass(frozen=True)
class Rhythm:
    usual_days: float
    quiet_after_days: float


def rhythm(moments: Iterable[datetime]) -> Optional[Rhythm]:
    """How often two people are usually in touch, from the days they were.
    Days, not messages: forty messages in an evening are one time in touch."""
    days = sorted({m.date() for m in moments})
    gaps = [(b - a).days for a, b in zip(days, days[1:])][-GAPS:]
    if len(gaps) < MIN_GAPS:
        return None
    usual = float(median(gaps))
    longer = quantiles(gaps, n=10, method="inclusive")[-1]
    return Rhythm(usual, max(TIMES_USUAL * usual, PAST_LONG_GAPS * longer))


def is_sign_off(text: str) -> bool:
    words = " ".join(re.findall(r"\w+", text.casefold()))
    return not words or _SIGN_OFF.fullmatch(words) is not None


def _drifting(moments: list[datetime], by: str, now: datetime) -> Optional[dict[str, Any]]:
    found = rhythm(moments)
    if found is None:
        return None
    last = max(moments)
    crossed = last + timedelta(days=found.quiet_after_days)
    if now <= crossed:
        return None
    return {
        "type": "drifting",
        "id": "drifting",
        "at": crossed.isoformat(),
        "last_at": last.isoformat(),
        "usual_days": found.usual_days,
        "by": by,
    }


def _current(row: dict[str, Any], imported: dict[str, Any], now: datetime) -> bool:
    """Whether the kept chat is the chat as it stands, near enough."""
    if not live_sync.enabled() or chat_store.partner_chat_id(row) is None:
        return False
    if imported["status"] != "done":
        return False
    seen = [t for t in (imported["finished_at"], live_sync.checked_at()) if t]
    if not seen:
        return False
    age = now - max(chat_analysis._when(t) for t in seen)
    return age.total_seconds() <= CURRENT_SWEEPS * live_sync.sweep_seconds()


async def _times(partner_id: str) -> list[dict[str, Any]]:
    """Who wrote and when, oldest first. Opens no message."""
    cursor = await database.get_db().execute(
        "SELECT message_id, from_me, sent_at FROM chat_messages "
        "WHERE partner_id = ? ORDER BY sent_at",
        (partner_id,),
    )
    return [
        {"message_id": row[0], "from_me": bool(row[1]), "sent_at": row[2]}
        for row in await cursor.fetchall()
    ]


async def _unanswered(
    partner_id: str, times: list[dict[str, Any]], last_call: Optional[datetime], now: datetime
) -> Optional[dict[str, Any]]:
    if not times or times[-1]["from_me"]:
        return None
    last = times[-1]
    sent = chat_analysis._when(last["sent_at"])
    waited = now - sent
    usual = chat_analysis.counts(times)["your_reply_minutes"] or 0
    if waited < timedelta(hours=MIN_WAIT_HOURS) or waited < timedelta(minutes=usual):
        return None
    # You've had a call since: whatever it was, you two have spoken.
    if waited > timedelta(days=MAX_WAIT_DAYS) or (last_call and last_call > sent):
        return None
    opened = await chat_analysis.open_messages(partner_id, {last["message_id"]})
    text = opened.get(last["message_id"], {}).get("text")
    if text is None or is_sign_off(text):
        return None
    words = " ".join(text.split())
    if len(words) > QUOTE_CHARS:
        words = words[: QUOTE_CHARS - 1].rstrip() + "…"
    return {
        "type": "open_thread",
        "kind": "message",
        "id": "message:" + last["message_id"],
        "at": sent.isoformat(),
        # A list read at a glance is no place for someone's health.
        "title": None if keep_rules.about_health(text) else words,
    }


async def for_person(
    row: dict[str, Any],
    imported: Optional[dict[str, Any]],
    held: list[datetime],
    call_planned: bool,
    now: Optional[datetime] = None,
) -> tuple[list[dict[str, Any]], bool]:
    """What there is with someone the owner added, from their kept chat and
    the calls held. Also whether Diadi must recommend nothing here."""
    now = now or datetime.now(timezone.utc)
    partner_id = row["id"]
    if imported is None:
        # Known from calls alone, so only calls are claimed.
        drift = _drifting(held, "call", now) if held and not call_planned else None
        return ([drift] if drift else []), False
    read = await chat_analysis.for_coming_up(partner_id)
    if read is None:  # reading chats is switched off
        return [], False
    if read["safety"]:
        return [], True
    way = "call" if read["heated"] else "message"
    out: list[dict[str, Any]] = []
    for point in read["dates"]:
        out.append(
            {
                "type": "date",
                "id": "date:" + point["id"],
                "title": point["title"],
                "date": point["date"],
                "yearly": point["yearly"],
                "way": "message",
            }
        )
    insight = read["insight"]
    if insight and now - chat_analysis._when(insight["at"]) <= timedelta(days=INSIGHT_DAYS):
        out.append(
            {
                "type": "insight",
                "id": insight["id"],
                "title": insight["text"],
                "at": insight["at"],
                "way": "call" if read["heated"] else insight["way"],
            }
        )
    if read["muted"] or not _current(row, imported, now):
        return out, False
    times = await _times(partner_id)
    waiting = await _unanswered(partner_id, times, max(held, default=None), now)
    if waiting:
        out.append({**waiting, "way": way, "suggestion_id": read["reply_id"]})
    elif times and not call_planned:
        calls = [chat_analysis._when(c["at"]) for c in await whatsapp_calls.calls_for(partner_id)]
        written = [chat_analysis._when(m["sent_at"]) for m in times]
        drift = _drifting([*written, *calls, *held], "contact", now)
        if drift:
            out.append({**drift, "way": way})
    return out, False
