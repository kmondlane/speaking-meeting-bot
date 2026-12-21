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
- An unanswered message: the last message in the chat is theirs, isn't only a
  sign-off ("ok", a thumbs up), and has waited longer than you usually take.

Both claim something about now ("you haven't written"), so they are only made
of a chat that Diadi is keeping current. A chat brought in from an export, or
one whose phone hasn't answered for a while, stays silent: you may well have
written since.

Where the read shows someone may be at risk Diadi recommends nothing, nor
before a chat has been read, and
where suggestions are turned off for a person it doesn't nudge about writing
to them, as everywhere else.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from core import chat_analysis, chat_media, chat_reactions, health, keep_rules, whatsapp_calls
from core.health import is_sign_off, rhythm  # noqa: F401  (also used from here)

# A message waits at least this long before it counts as unanswered.
MIN_WAIT_HOURS = 1.0
# After this it's no longer something to answer; drifting takes over.
MAX_WAIT_DAYS = health.MAX_WAIT_DAYS
# How long an insight counts as new.
INSIGHT_DAYS = 7
QUOTE_CHARS = 140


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
    text = message["text"]
    words = " ".join(chat_media.shown(message).split())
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
    if read["unread"] and len(times) >= chat_analysis.MIN_MESSAGES:
        # Nobody has looked for signs that someone is at risk: no nudges yet.
        return out, False
    reactions = await chat_reactions.times_for(partner_id, [m["message_id"] for m in times])
    waiting = await _unanswered(partner_id, times, reactions, max(held, default=None), now)
    if waiting:
        out.append({**waiting, "way": way, "suggestion_id": read["reply_id"]})
    elif times and not call_planned:
        calls = [chat_analysis._when(c["at"]) for c in await whatsapp_calls.calls_for(partner_id)]
        written = [chat_analysis._when(m["sent_at"]) for m in times]
        reacted = [chat_analysis._when(r["at"]) for r in reactions]
        drift = _drifting([*written, *reacted, *calls, *held], "contact", now)
        if drift:
            out.append({**drift, "way": way})
    return out, False
