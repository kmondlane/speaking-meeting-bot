"""The order of Home's feed: what is most pressing first, across everyone.

It sorts what "Coming up" already found (core/coming_up.py) and adds nothing
to it, so whoever that list leaves out (a person you muted) isn't here either.
No model is asked, and no number is shown: the order is all there is to see.

Before everything, today's things too: anyone whose chat suggests someone may
not be safe, one card each, by name. Diadi doesn't rank who is in more danger.

1. Today: a call that is live or about to start, then a message about today you
   haven't answered, then today's birthdays, plans and calls still ahead.
2. Tomorrow's dates and calls, soonest first. There can be dozens of people
   waiting for an answer, and under them these would be missed.
3. Someone waiting for your answer: a call they asked for, then a message that
   still wants an answer now (wants_answer: a day it names isn't over, or it
   asked something in the past week), then the rest. Within each, the people
   you're in touch with most often first. Then whoever has waited longest, so
   nobody slips by within the week; among the rest the newest, as an answer
   there matters less the longer it has been.
4. Dates and calls in the rest of the next 7 days, soonest first.
5. People worth a look: where a tense exchange isn't settled, Strained before
   Needs care (core/health.py), then where it's been quiet for longer than is
   usual for you two. Within each, those you're in touch with most often first.
   Goals you set and haven't acted on come after them.
6. New from your chats, newest first.
7. Dates and calls further off, soonest first.

In 1, 3, 5 and 6 nobody comes twice before everyone there has come once, so
one person with several things doesn't fill the top. 2, 4 and 7 stay in time
order whoever they are with.

The same list at the same moment always comes out the same: what is still
even is settled by who and what it is. Days are the reader's own
(core/moments.py).
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, time, timedelta
from typing import Any, Iterable, Optional

from core import moments, weekly_note

# A call this close is the next thing you do; one that should have started
# this long ago may still be about to.
CALL_SOON = timedelta(hours=1)
CALL_LATE = timedelta(minutes=30)
# Web and Home agree on this (web/src/components/coming-up/order.ts).
DAYS_AHEAD = 7
# The parts that are days, and stay in time order.
_DAYS = (2, 4, 7)
# How often two people are usually in touch, in days: most days, most weeks,
# most months, less. Finer than this, a day's difference between two friends
# would count for more than who has been waiting.
_OFTEN = (1.5, 7, 45)
# A question with no day in it presses for this long. After that the moment for
# it has mostly gone, and it would stay above everyone who wrote since.
ASK_FRESH = timedelta(days=7)
# A word of two letters and a question mark ("Hm?", "Eh?") reacts, and asks
# nothing. Longer ones may ("Why?"), and so may a question mark alone.
_REACTION = re.compile(r"\W*[a-z]{1,2}\W*", re.IGNORECASE | re.ASCII)
_LINK = re.compile(r"https?://\S+", re.IGNORECASE)


def wants_answer(text: str, sent: datetime, at: datetime) -> bool:
    """Whether a message still wants an answer now. One that names a day does
    until the last of them is over, question or not ("dinner on Friday
    then?"), counted from the day it was sent. Any other does for a week, if
    it asks something."""
    words = _LINK.sub(" ", text)
    days = moments.days_named(words, moments.local(sent).date())
    if days:
        return max(days) >= moments.local(at).date()
    asks = ("?" in words or "¿" in words) and not _REACTION.fullmatch(words)
    return asks and at - sent <= ASK_FRESH


def _often(usual_days: Optional[float]) -> int:
    """0 for people you're in touch with most days, and up from there. Too
    little history to say comes last."""
    if usual_days is None:
        return len(_OFTEN) + 1
    return sum(usual_days >= limit for limit in _OFTEN)


def _at(iso: Optional[str]) -> float:
    return moments.when(iso).timestamp() if iso else 0.0


def _day(item: Any, at: datetime) -> Optional[datetime]:
    """When a date or a call is, as the reader's clock has it. None for a date
    that has passed."""
    now = moments.local(at)
    if item.type == "call":
        return moments.local(moments.when(item.at)) if item.at else now
    day = weekly_note.next_time(item.date, bool(item.yearly), now.date())
    return datetime.combine(day, time(), now.tzinfo) if day else None


def _place(item: Any, at: datetime) -> tuple:
    """Which of the seven it belongs to, and where in it. Smaller is first, and
    0 is before them all."""
    if item.type == "safety":
        return 0, item.partner_name.casefold()
    if item.type == "call":
        when = moments.when(item.at) if item.at else at
        if item.stage == "live":
            return 1, 0, 0.0
        if at - CALL_LATE <= when <= at + CALL_SOON:
            return 1, 1, when.timestamp()
    if item.type == "open_thread" and item.today:
        return 1, 2, -_at(item.at)
    if item.type == "open_thread" and item.kind != "goal":
        asked = 0 if item.kind == "request" else 1 if item.asks else 2
        since = _at(item.at)
        return 3, asked, _often(item.usual_days), since if asked < 2 else -since
    if item.type in ("date", "call"):
        when = _day(item, at)
        if when is None:
            return 8, 0
        ahead = (when.date() - moments.local(at).date()).days
        # Tomorrow is too late for it, unless its time has already gone by.
        if ahead == 0 and (item.type == "date" or when >= at):
            return 1, 3, when.timestamp()
        return 2 if ahead == 1 else 4 if ahead <= DAYS_AHEAD else 7, when.timestamp()
    if item.type in ("unsettled", "drifting"):
        tense = 0 if item.status == "strained" else 1 if item.status else 2
        return 5, tense, _often(item.usual_days), -_at(item.at)
    if item.type == "insight":
        return 6, -_at(item.at)
    return 5, 3, -_at(item.at)


def in_order(items: Iterable[Any], at: Optional[datetime] = None) -> list[Any]:
    """The list as Home shows it."""
    at = at or moments.now()
    placed = sorted(
        ((_place(item, at), item.partner_id, item.id, item) for item in items),
        key=lambda found: found[:3],
    )
    came: Counter = Counter()
    turns = []
    for place, partner_id, _, item in placed:
        part = place[0]
        turn = 0 if part in _DAYS else came[part, partner_id]
        came[part, partner_id] += 1
        turns.append((part, turn, item))
    # Stable, so everyone's first keeps its place among the firsts.
    return [item for _, _, item in sorted(turns, key=lambda found: found[:2])]
