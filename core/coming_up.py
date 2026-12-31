"""What needs the owner's attention with each person, for "Coming up".

Everything here is worked out from what Diadi already keeps, for the person
who keeps it alone. No model is asked, and nothing new is stored except that
an insight was seen.

- Drifting: longer without contact than is usual for the two of you. It is
  the health model's own answer (core/health.py, `drifting`), so this list
  and a person's status never disagree. The yardstick is your own rhythm with
  that person, never a number of days that fits everyone. Someone you write to daily drifts within days; a
  friend you hear from every other month doesn't for a season. Too little
  history and there is no rhythm, so nothing is said.
- A tense exchange that isn't settled: the health model's own answer too, with
  its status and its reason in the words the person's page has. Worked out only
  where the kept read found one, since Home asks every minute. Beside a silence
  it is said on that card; beside an unanswered message it has its own.
- An unanswered message: the last message in the chat is theirs, isn't only a
  sign-off ("ok", a thumbs up), and has waited longer than you usually take.
- For today: a message of theirs you haven't answered that asks something of
  you about today ("come round tonight at 8?", or "tomorrow" said yesterday).
  It can't wait for your usual reply time, so it shows straight away, even
  when they wrote again after it, and goes once you answer (write, react or
  call) or the day is over, in your own calendar (core/moments.py). The feed
  puts it at the top (core/feed.py). A missed party taught this (Kris, 2026-12-24).

These claim something about now ("you haven't written"), so they are only made
of a chat that Diadi is keeping current. A chat brought in from an export, or
one whose phone hasn't answered for a while, stays silent: you may well have
written since.

Where the read shows someone may be at risk Diadi recommends nothing: they get
one card on Home, above everything, that only opens their page
(app/coming_up_routes.py). Nothing is recommended before a chat has been read
either, and where suggestions are turned off for a person it doesn't nudge about writing
to them, as everywhere else.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Optional

from core import (
    chat_analysis,
    chat_media,
    chat_reactions,
    feed,
    health,
    keep_rules,
    moments,
    whatsapp_calls,
)
from core.health import is_sign_off, rhythm  # noqa: F401  (also used from here)
from core.relationship_health import HealthResult

# A message waits at least this long before it counts as unanswered.
MIN_WAIT_HOURS = 1.0
# After this it's no longer something to answer; drifting takes over.
MAX_WAIT_DAYS = health.MAX_WAIT_DAYS
# How long an insight counts as new.
INSIGHT_DAYS = 7
QUOTE_CHARS = 140
# Their messages in a row, newest first, looked through for one about today.
TODAY_LOOKS_BACK = 20
# A message about today asks something of you: a question, or an invitation
# to you. Anything else about today waits as any message does, and so does
# news that only names a plan ("had lunch with Sam today", "I'm coming home
# tonight", "invited to a party tonight"): the top of Home is no place for it.
_ASKS = re.compile(
    r"\?|¿|\b(?:come (?:over|round|around|by|along|out|with)|join (?:us|me)|fancy|"
    r"up for|(?:you|u) (?:want|wanna)|you in|are you (?:free|around)|invite you|"
    r"let me know|lmk|rsvp|ven(?:te|ir)?|vienes|vem|viens|kommst|vieni)\b",
    re.IGNORECASE,
)


def _drifting(moments: list[datetime], by: str, now: datetime) -> Optional[dict[str, Any]]:
    found = health.drifting(moments, now)
    if found is None:
        return None
    return {
        "type": "drifting",
        "id": "drifting",
        "at": found["since"],
        "last_at": found["last_at"],
        "usual_days": found["usual_days"],
        "by": by,
    }


async def _unsettled(
    row: dict[str, Any],
    imported: dict[str, Any],
    held: list[datetime],
    calls: HealthResult,
    now: datetime,
) -> Optional[dict[str, Any]]:
    """The status and the plain reason where a tense exchange isn't settled,
    exactly as the person's page gives them, or None."""
    evidence, _ = await health.gather(row, imported, calls, held, now)
    found = health.assess(evidence, now)
    if health.ring(found) != "tense":
        return None
    reason = next(r for r in found.reasons if r.signal == "tone" and r.tone == "concern")
    cited = set(reason.cites)
    return {
        "status": found.status.value,
        "status_label": found.label,
        "reason": reason.message,
        "at": max(m.at for m in evidence.tense if cited.issuperset(m.cites)).isoformat(),
    }


_current = health.is_current
_times = health.message_times


async def _unanswered(
    partner_id: str,
    times: list[dict[str, Any]],
    reactions: list[dict[str, Any]],
    last_call: Optional[datetime],
    now: datetime,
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
    if health.answered_by_reaction(last, reactions):
        return None
    opened = await chat_analysis.open_messages(partner_id, {last["message_id"]})
    message = opened.get(last["message_id"])
    if not health.asks_for_answer(message):
        return None
    return {
        "type": "open_thread",
        "kind": "message",
        "id": "message:" + last["message_id"],
        "at": sent.isoformat(),
        # A list read at a glance is no place for someone's health.
        "title": _quote(message, keep_rules.about_health(message["text"])),
        # For its place in the feed; never said on the page.
        "asks": feed.wants_answer(message["text"], sent, now),
    }


def _quote(message: dict[str, Any], hidden: bool) -> Optional[str]:
    """Their words for the list, shortened; None when they may not be shown."""
    if hidden:
        return None
    words = " ".join(chat_media.shown(message).split())
    if len(words) > QUOTE_CHARS:
        words = words[: QUOTE_CHARS - 1].rstrip() + "…"
    return words


async def _for_today(
    partner_id: str,
    times: list[dict[str, Any]],
    reactions: list[dict[str, Any]],
    last_call: Optional[datetime],
    now: datetime,
    read_until: Optional[str],
) -> Optional[dict[str, Any]]:
    """Their newest unanswered message that asks something of you about
    today, while today lasts. Not only the last message: "ok" or a second
    message after the invitation doesn't put it away. Yours after it does,
    and so do a reaction to it and a call since. Only one the read has
    looked at for signs that someone is at risk (`read_until`, the newest it
    read): nothing goes first on Home before that; a new message is read
    within minutes (chat_analysis.soon)."""
    theirs: list[dict[str, Any]] = []
    for message in reversed(times):
        if message["from_me"] or len(theirs) >= TODAY_LOOKS_BACK:
            break
        theirs.append(message)
    if len(times) >= chat_analysis.MIN_MESSAGES:
        if not read_until:
            return None
        read = chat_analysis._when(read_until)
        theirs = [m for m in theirs if chat_analysis._when(m["sent_at"]) <= read]
    theirs = [
        m
        for m in theirs
        if not health.answered_by_reaction(m, reactions)
        and not (last_call and last_call > chat_analysis._when(m["sent_at"]))
    ]
    if not theirs:
        return None
    opened = await chat_analysis.open_messages(
        partner_id, {m["message_id"] for m in theirs}
    )
    for last in theirs:
        message = opened.get(last["message_id"])
        if not health.asks_for_answer(message) or not _ASKS.search(message["text"]):
            continue
        sent = chat_analysis._when(last["sent_at"])
        ends = moments.today_ends(message["text"], sent, now)
        if ends is None:
            continue
        # Health and anything else kept out of what Diadi shows: it is still
        # for today, but its words aren't on the list.
        hidden = keep_rules.sensitive(
            {"text": "", "cites": [last["message_id"]]}, {last["message_id"]: message}
        )
        return {
            "type": "open_thread",
            "kind": "message",
            "id": "message:" + last["message_id"],
            "at": sent.isoformat(),
            "title": _quote(message, hidden),
            "today": True,
            "ends_at": ends.isoformat(),
        }
    return None


async def for_person(
    row: dict[str, Any],
    imported: Optional[dict[str, Any]],
    held: list[datetime],
    call_planned: bool,
    now: Optional[datetime] = None,
    calls_show: Optional[Callable[[], Awaitable[HealthResult]]] = None,
) -> tuple[list[dict[str, Any]], bool]:
    """What there is with someone the owner added, from their kept chat and
    the calls held. Also whether Diadi must recommend nothing here.
    `calls_show`: what their finished calls show, for the status beside a tense
    exchange. Without it nothing is said of one."""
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
    if read["unread"] and len(times) >= chat_analysis.MIN_MESSAGES:
        # Nobody has looked for signs that someone is at risk: no nudges yet.
        return out, False
    reactions = await chat_reactions.times_for(partner_id, [m["message_id"] for m in times])
    last_call = max(held, default=None)
    # Something for today can't wait for your usual reply time.
    waiting = await _for_today(
        partner_id, times, reactions, last_call, now, read["read_until"]
    )
    waiting = waiting or await _unanswered(partner_id, times, reactions, last_call, now)
    tense = None
    if read["tense"] and calls_show and not call_planned:
        tense = await _unsettled(row, imported, held, await calls_show(), now)
    if not waiting and (not times or call_planned):
        return out, False
    calls = [chat_analysis._when(c["at"]) for c in await whatsapp_calls.calls_for(partner_id)]
    written = [chat_analysis._when(m["sent_at"]) for m in times]
    reacted = [chat_analysis._when(r["at"]) for r in reactions]
    in_touch = [*written, *reacted, *calls, *held]
    usual = rhythm(in_touch)
    usual_days = usual.usual_days if usual else None
    drift = None
    if waiting:
        out.append(
            {
                **waiting,
                "way": way,
                "suggestion_id": read["reply_id"],
                "usual_days": usual_days,
            }
        )
    else:
        drift = _drifting(in_touch, "contact", now)
    if drift:
        # One card for the two of you: the silence, and what came before it.
        out.append({**(tense or {}), **drift, "way": way})
    elif tense:
        out.append(
            {**tense, "type": "unsettled", "id": "unsettled", "usual_days": usual_days, "way": way}
        )
    return out, False
