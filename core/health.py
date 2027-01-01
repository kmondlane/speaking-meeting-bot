"""How things stand with one person: Diadi's one health model.

One status per person, for the person who added them and nobody else:
Flourishing, Steady, Needs care, Strained, or Too early to tell. Words only,
never a percentage. Each comes with one plain reason and the signs behind it.
The spec is docs/diadi-health-model.md.

It rests on messages first. Five things are weighed:

- Warmth and tone: what the read of the chat found, each moment citing the
  messages it rests on (core/chat_analysis.py, "standing").
- Two-way contact: who writes and who starts, counted here.
- Rhythm: how often the two are in touch against their own usual pattern,
  never a number of days that fits everyone (`rhythm`).
- Plans made and kept: from the read, an outcome only when a later message
  shows it.
- Things left unresolved: a tense exchange not put right, something raised
  and not settled, a message of theirs still waiting.

A photo, a voice note or any other file is a message like the rest. An emoji
reaction is contact, and an answer to the message it's on, so it can end a
silence or a wait; it is never taken as warm, tense or as writing.

Calls add evidence when they happen (core/relationship_health.py reads the
finished calls both people agreed Diadi may remember) and are never needed.

The chat is read once by the model, when it changes. Everything here is
worked out again from that kept read and from who wrote when, so a silence
shows up without asking the model anything.

Where the read shows someone may be at risk there is no status at all: the
rule from core/keep_rules.py and the suggestions, kept here too. What touches
on health or anything else that module keeps out is never evidence.

The other person never sees any of this. What they see is the calls' own
status on their invite link, which rests only on what the two share.

The thresholds are reasoned defaults, not validated cut-offs.
"""

from __future__ import annotations

import hashlib
import re
from bisect import bisect_right
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from statistics import median, quantiles
from typing import Any, Iterable, Optional

from core.relationship_health import STATUS_LABELS, HealthResult, HealthStatus

# Fewer messages or fewer days in touch than this is barely any chat.
MIN_MESSAGES = 12
# In place of a status, where someone may not be safe. It fits whichever of the
# two that is, blames nobody and says little to someone else glancing at the page.
NEEDS_A_LOOK = "Needs a look"
# In place of a status, for a chat in a language Diadi can't check.
UNCHECKED = "Can't check yet"
UNCOVERED = "Most of this chat is in a language Diadi can't check yet, so it gives no status."
MIN_DAYS = 3
# "Lately": this long before the last contact, and at least this many messages.
RECENT_DAYS = 90
RECENT_MESSAGES = 40
# A gap this long and the next message starts a new conversation.
NEW_CONVERSATION_HOURS = 8

# Rhythm. Fewer gaps between days in touch than this, and there is none yet.
MIN_GAPS = 5
# Only the latest gaps count: how the two are now, not years ago.
GAPS = 40
# Drifting is this many times the usual gap, and also past the longer gaps
# the two normally have (nine in ten are shorter than `quantiles` gives).
TIMES_USUAL = 2.0
PAST_LONG_GAPS = 1.25
# Slowing: the latest gaps against the ones before them.
SLOWING_LATEST = 4
SLOWING_TIMES = 2.0
SLOWING_DAYS = 3.0

# Two-way. Below these shares of the writing or the starting it is one-sided;
# at or above the second pair it counts as two-way.
ONE_SIDED_WRITING = 0.2
ONE_SIDED_STARTING = 0.15
TWO_WAY_WRITING = 0.3
TWO_WAY_STARTING = 0.2
MIN_CONVERSATIONS = 6

# Unresolved. A message of theirs counts as waiting after this long, until
# drifting takes over; your own unanswered run likewise.
WAITING_DAYS = 3
MAX_WAIT_DAYS = 30
# Something raised and not settled is a concern once it is this old.
OPEN_CONCERN_DAYS = 14
# Tense moments closer together than this are one exchange, not two.
SAME_EXCHANGE_HOURS = 24
# "An argument still going" is only said this soon after it.
HEATED_DAYS = 3
# A tense exchange stops counting once this much contact has followed it.
TENSE_PASSED_DAYS = 30
TENSE_PASSED_MESSAGES = 15
# Plans that fell through, with none kept, before it is a concern.
DROPPED_PLANS = 2

# Messages that close a conversation rather than ask for anything. English
# only, and only when they're the whole message.
_CLOSING = (
    r"(ok(ay)?|k|kk|yes|yep|yeah|yup|no|nope|sure|cool|great|perfect|lovely|nice|fine|"
    r"(thanks?( you)?|thx|ty|cheers)( (so|very) much| a lot)?|will do|sounds good|got it|"
    r"no problem|no worries|np|you too|same|bye|good ?night|night|see you( then| soon| there)?|"
    r"(ha)+h?|lol)"
)
_SIGN_OFF = re.compile(rf"{_CLOSING}( {_CLOSING})*")


def is_sign_off(text: str) -> bool:
    words = " ".join(re.findall(r"\w+", text.casefold()))
    return not words or _SIGN_OFF.fullmatch(words) is not None


def asks_for_answer(message: Optional[dict[str, Any]]) -> bool:
    """Whether an opened message (chat_analysis.open_messages) may be waiting
    for an answer: not a sign-off, and not a sticker, which closes a
    conversation as an emoji does."""
    if message is None or message.get("media") == "sticker":
        return False
    return not is_sign_off(message["text"])


def answered_by_reaction(message: dict[str, Any], reactions: list[dict[str, Any]]) -> bool:
    """Whether the owner reacted to this message of theirs."""
    return any(r["from_me"] and r["message_id"] == message["message_id"] for r in reactions)


# ---------------------------------------------------------------------------
# Rhythm
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Rhythm:
    usual_days: float
    quiet_after_days: float
    # The latest gaps against the earlier ones, when both are known.
    lately_days: Optional[float] = None
    before_days: Optional[float] = None

    @property
    def slowing(self) -> bool:
        if self.lately_days is None or self.before_days is None:
            return False
        return (
            self.lately_days >= SLOWING_TIMES * self.before_days
            and self.lately_days - self.before_days >= SLOWING_DAYS
        )


def rhythm(moments: Iterable[datetime]) -> Optional[Rhythm]:
    """How often two people are usually in touch, from the days they were.
    Days, not messages: forty messages in an evening are one time in touch."""
    days = sorted({m.date() for m in moments})
    gaps = [(b - a).days for a, b in zip(days, days[1:])][-GAPS:]
    if len(gaps) < MIN_GAPS:
        return None
    usual = float(median(gaps))
    longer = quantiles(gaps, n=10, method="inclusive")[-1]
    lately = before = None
    if len(gaps) >= MIN_GAPS + SLOWING_LATEST:
        lately = float(median(gaps[-SLOWING_LATEST:]))
        before = float(median(gaps[:-SLOWING_LATEST]))
    return Rhythm(usual, max(TIMES_USUAL * usual, PAST_LONG_GAPS * longer), lately, before)


def drifting(moments: list[datetime], now: datetime) -> Optional[dict[str, Any]]:
    """Longer without contact than is usual for these two, or None. `since`
    is when the silence became unusual, not when it began."""
    found = rhythm(moments)
    if found is None:
        return None
    last = max(moments)
    crossed = last + timedelta(days=found.quiet_after_days)
    if now <= crossed:
        return None
    return {
        "since": crossed.isoformat(),
        "last_at": last.isoformat(),
        "usual_days": found.usual_days,
    }


# ---------------------------------------------------------------------------
# Evidence
# ---------------------------------------------------------------------------


@dataclass
class Moment:
    """A warm or tense moment the read found, with the messages it cites."""

    at: datetime
    cites: list[str]
    from_you: bool = False
    from_them: bool = False
    settled: bool = False
    text: Optional[str] = None
    # When the later message that settled it was sent.
    settled_at: Optional[datetime] = None


@dataclass
class Plan:
    made_at: datetime
    cites: list[str]
    outcome: str = "unknown"  # kept | dropped | ahead | unknown
    what: Optional[str] = None
    # When the later message that shows the outcome was sent.
    outcome_at: Optional[datetime] = None


@dataclass
class Evidence:
    name: str = ""
    # Every kept message: when, and whether the owner wrote it. Oldest first.
    times: list[tuple[datetime, bool]] = field(default_factory=list)
    # Other times in touch: WhatsApp calls received and Diadi calls held.
    also_in_touch: list[datetime] = field(default_factory=list)
    # Every reaction to a kept message: when, and whether it was the owner's.
    reactions: list[tuple[datetime, bool]] = field(default_factory=list)
    # Whether the kept chat is the chat as it stands, near enough. Claims
    # about now ("you haven't written") are only made of a current chat.
    current: bool = False
    # Whether the model has read the chat. Without it nobody has looked for
    # tone, plans or signs that someone is at risk, so there is no status.
    read: bool = False
    # The oldest message that read saw: nobody looked for tone before it.
    read_from: Optional[datetime] = None
    warm: list[Moment] = field(default_factory=list)
    tense: list[Moment] = field(default_factory=list)
    plans: list[Plan] = field(default_factory=list)
    # When each thing raised and not settled was raised.
    open: list[datetime] = field(default_factory=list)
    # Their last message, when it asks for something and has no answer.
    waiting_since: Optional[datetime] = None
    # The read says the latest exchange is an argument. It cites nothing, so
    # it counts only beside a cited tense moment that bears it out.
    heated: bool = False
    # The read found tension that core/keep_rules.py keeps out. It is never
    # shown or weighed, but then nobody can say that nothing is open.
    left_out: bool = False
    safety: bool = False
    # Most of the chat is in a language the filters don't cover
    # (chat_analysis.uncovered).
    uncovered: bool = False
    # What the finished calls show, when there are enough of them.
    calls: Optional[HealthResult] = None


@dataclass
class Reason:
    # tone | settled | two_way | rhythm | plans | unresolved | calls | chat, or a
    # call signal. "settled" is a tense exchange put right: a good sign that
    # rests on the read's tense moments.
    signal: str
    tone: str  # concern | positive | info
    message: str
    cites: list[str] = field(default_factory=list)

    @property
    def evidence(self) -> Optional[str]:
        """Which of the read's lists this rests on, when it cites messages."""
        if not self.cites:
            return None
        if self.signal == "plans":
            return "plans"
        if self.signal == "settled":
            return "tense"
        return "warm" if self.tone == "positive" else "tense"

    @property
    def id(self) -> str:
        """Names this reason when its owner says it doesn't look right: by the
        messages it cites, or by its words when it cites none."""
        said = "\n".join(sorted(self.cites)) if self.cites else self.message
        mark = hashlib.sha256(f"{self.signal}\n{self.tone}\n{said}".encode()).hexdigest()
        return ("c" if self.cites else "n") + mark[:23]


@dataclass
class Standing:
    # None when Diadi gives no status because someone may be at risk.
    status: Optional[HealthStatus]
    reason: str
    reasons: list[Reason]
    drifting: Optional[dict[str, Any]] = None
    basis: str = "none"  # chat | calls | chat_and_calls | none
    # Each of the five things in a word, for showing how it was worked out.
    signs: dict[str, str] = field(default_factory=dict)
    # No status because of the chat's language. It keeps the too-early status,
    # so that only safety ever has none.
    uncovered: bool = False

    @property
    def label(self) -> str:
        if self.status is None:
            return NEEDS_A_LOOK
        if self.uncovered:
            return UNCHECKED
        return STATUS_LABELS[self.status]


# ---------------------------------------------------------------------------
# Words
# ---------------------------------------------------------------------------


def _day(when: datetime, now: datetime) -> str:
    said = f"{when.day} {when:%b}"
    return said if when.year == now.year else f"{said} {when.year}"


def _ago(days: float) -> str:
    days = int(days)
    if days < 2:
        return "a day"
    if days < 14:
        return f"{days} days"
    if days < 60:
        return f"{days // 7} weeks"
    if days < 365:
        return f"{days // 30} months"
    years = days // 365
    return "over a year" if years == 1 else f"over {years} years"


def _every(days: float) -> str:
    if days <= 1.5:
        return "most days"
    if days <= 4:
        return "every few days"
    if days <= 10:
        return "about weekly"
    if days <= 21:
        return "every couple of weeks"
    if days <= 45:
        return "about monthly"
    if days <= 100:
        return "every couple of months"
    return "a few times a year"


def _sentence(parts: list[str]) -> str:
    if not parts:
        return ""
    joined = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
    return joined[0].upper() + joined[1:] + "."


# ---------------------------------------------------------------------------
# The rules
# ---------------------------------------------------------------------------


def _lately(times: list[tuple[datetime, bool]]) -> list[tuple[datetime, bool]]:
    start = times[-1][0] - timedelta(days=RECENT_DAYS)
    recent = [t for t in times if t[0] >= start]
    return recent if len(recent) >= RECENT_MESSAGES else times[-RECENT_MESSAGES:]


def _starts(times: list[tuple[datetime, bool]]) -> tuple[int, int]:
    """Conversations each started: the owner's, then the other person's."""
    yours = theirs = 0
    previous: Optional[datetime] = None
    for when, from_me in times:
        new = previous is None or when - previous >= timedelta(hours=NEW_CONVERSATION_HOURS)
        if new and from_me:
            yours += 1
        elif new:
            theirs += 1
        previous = when
    return yours, theirs


def _exchanges(tense: list[Moment]) -> list[list[Moment]]:
    """Tense moments, oldest first, gathered into exchanges: one argument the
    read cites three times is one argument."""
    out: list[list[Moment]] = []
    for moment in tense:
        apart = moment.at - out[-1][-1].at if out else None
        if apart is not None and apart <= timedelta(hours=SAME_EXCHANGE_HOURS):
            out[-1].append(moment)
        else:
            out.append([moment])
    return out


def _calls_only(e: Evidence, why: str) -> Standing:
    """With no chat to go on, what the calls show, or that it's too early."""
    calls = e.calls
    if calls is not None and calls.status != HealthStatus.TOO_EARLY:
        reasons = [Reason(r.signal, r.tone, r.message) for r in calls.reasons]
        lead = next((r for r in reasons if r.tone == "concern"), reasons[0] if reasons else None)
        return Standing(
            calls.status,
            lead.message if lead else "From your finished calls.",
            reasons,
            basis="calls",
        )
    # What the calls say about why (memory off, one call so far) is the more
    # useful line, so it leads, under its own signal; the chat's follows.
    reasons = [Reason(r.signal, r.tone, r.message) for r in calls.reasons] if calls else []
    lead = reasons[0].message if reasons else why
    return Standing(HealthStatus.TOO_EARLY, lead, reasons + [Reason("chat", "info", why)])


def enough_to_say(times: Iterable[datetime]) -> bool:
    """Whether there is enough chat to say anything about the two from it: the
    one bar, for the status and for what the read found
    (core/chat_analysis.py). `times` is when each message was, counted once."""
    times = list(times)
    days = {when.date() for when in times}
    return len(times) >= MIN_MESSAGES and len(days) >= MIN_DAYS


def assess(e: Evidence, now: Optional[datetime] = None) -> Standing:
    """The status, its one-line reason and the signs behind it."""
    now = now or datetime.now(timezone.utc)
    name = e.name or "They"
    if e.safety:
        why = (
            "Something in this chat suggests someone may not be safe. That could be you, "
            f"{e.name or 'them'} or someone else, and Diadi can be wrong. It gives no status "
            "and suggests nothing here."
        )
        return Standing(None, why, [Reason("chat", "info", why)], basis="chat")
    if e.uncovered:
        reasons = [Reason("chat", "info", UNCOVERED)]
        return Standing(HealthStatus.TOO_EARLY, UNCOVERED, reasons, uncovered=True)
    if not e.times:
        return _calls_only(
            e, "No chat brought in and fewer than two finished calls, so nothing to go on yet."
        )
    if not enough_to_say(when for when, _ in e.times):
        count = len(e.times)
        said = "1 message" if count == 1 else f"{count} messages"
        return _calls_only(e, f"Only {said} so far, which is too little to say.")
    if not e.read:
        # Counting alone would call a chat steady, or say it needs care, where
        # someone may be at risk: only the read looks for that.
        return _calls_only(e, "Diadi hasn't read this chat yet.")

    last = e.times[-1][0]
    lately = _lately(e.times)
    since = lately[0][0]
    moments = [when for when, _ in [*e.times, *e.reactions]] + list(e.also_in_touch)
    last_contact = max(moments)

    strained: list[Reason] = []
    care: list[Reason] = []
    good: list[Reason] = []
    notes: list[Reason] = []
    signs: dict[str, str] = {}

    # Rhythm, against their own usual pattern.
    found = rhythm(moments)
    drift = drifting(moments, now) if e.current else None
    regular = False
    if found is None:
        signs["rhythm"] = "not known yet"
    elif drift:
        signs["rhythm"] = "drifting"
        care.append(
            Reason(
                "rhythm",
                "concern",
                f"It's been {_ago((now - last_contact).days)} since you were in touch; "
                f"you usually are {_every(found.usual_days)}.",
            )
        )
    elif found.slowing:
        # Worth knowing, and it rules out Flourishing, but a few longer gaps
        # are not by themselves a relationship that needs care.
        signs["rhythm"] = "slowing"
        notes.append(
            Reason(
                "rhythm",
                "info",
                "You're in touch a little less often than you were: "
                f"{_every(found.lately_days or 0)} lately, {_every(found.before_days or 0)} before.",
            )
        )
    else:
        regular = True
        signs["rhythm"] = "regular"
        good.append(Reason("rhythm", "positive", f"In touch {_every(found.usual_days)}, as usual."))
    if not e.current:
        notes.append(
            Reason(
                "rhythm",
                "info",
                f"This chat isn't kept up to date, so this is how things stood on {_day(last, now)}.",
            )
        )

    # Two-way contact.
    yours = sum(1 for _, from_me in lately if from_me)
    theirs = len(lately) - yours
    you_started, they_started = _starts(lately)
    conversations = you_started + they_started
    writing = min(yours, theirs) / len(lately)
    starting = min(you_started, they_started) / conversations if conversations else 0.0
    two_way = False
    if len(lately) >= MIN_MESSAGES and writing < ONE_SIDED_WRITING:
        signs["two_way"] = "one-sided"
        whose = "yours" if yours > theirs else f"{name}'s"
        care.append(Reason("two_way", "concern", f"Lately most of the writing is {whose}."))
    elif conversations >= MIN_CONVERSATIONS and starting < ONE_SIDED_STARTING:
        signs["two_way"] = "one-sided"
        who = "you start" if you_started > they_started else f"{name} starts"
        care.append(Reason("two_way", "concern", f"Lately {who} nearly every conversation."))
    elif writing >= TWO_WAY_WRITING and (
        conversations < MIN_CONVERSATIONS or starting >= TWO_WAY_STARTING
    ):
        two_way = True
        signs["two_way"] = "two-way"
        good.append(Reason("two_way", "positive", "You both write and both start conversations."))
    else:
        signs["two_way"] = "uneven"

    # Unresolved: a message of theirs waiting, or yours going unanswered.
    unresolved = False
    if e.current and e.waiting_since and not drift:
        waited = (now - e.waiting_since).days
        if WAITING_DAYS <= waited <= MAX_WAIT_DAYS:
            unresolved = True
            care.append(
                Reason(
                    "unresolved",
                    "concern",
                    f"{name}'s message from {_day(e.waiting_since, now)} is still waiting "
                    "for an answer.",
                )
            )
    spoken_since = any(when > last for when in e.also_in_touch)
    # A reaction of theirs answers what you had sent by then.
    answered = max((when for when, from_me in e.reactions if not from_me), default=None)
    run = []
    for when, from_me in reversed(e.times):
        if not from_me or (answered and when <= answered):
            break
        run.append(when)
    if (
        e.current
        and not drift
        and not spoken_since
        and len(run) >= 3
        and len({when.date() for when in run}) >= 2
        and WAITING_DAYS <= (now - last).days <= MAX_WAIT_DAYS
    ):
        unresolved = True
        care.append(
            Reason(
                "unresolved",
                "concern",
                f"Your messages since {_day(run[-1], now)} haven't had a reply.",
            )
        )
    old_open = [at for at in e.open if (now - at).days >= OPEN_CONCERN_DAYS]
    if e.open:
        unresolved = True
    if old_open:
        care.append(
            Reason(
                "unresolved",
                "concern",
                f"Something raised on {_day(min(old_open), now)} is still open.",
            )
        )

    # Warmth and tone.
    def passed(moment: Moment) -> bool:
        after = [when for when, _ in e.times if when > moment.at]
        return bool(after) and (
            len(after) >= TENSE_PASSED_MESSAGES
            and (after[-1] - moment.at).days >= TENSE_PASSED_DAYS
        )

    tense = sorted(
        (m for m in e.tense if not m.settled and not passed(m)), key=lambda m: m.at
    )
    exchanges = _exchanges(tense)
    # The read's word for an argument still going, borne out by a tense
    # moment it cites at the very end of the chat, and only while it's fresh.
    arguing = (
        e.heated
        and bool(tense)
        and last - tense[-1].at <= timedelta(hours=SAME_EXCHANGE_HOURS)
        and (not e.current or (now - last).days <= HEATED_DAYS)
    )
    # Something was seen that can't be shown or checked: no claim that all is
    # well, and no concern made of it either.
    unsure = e.left_out or (e.heated and not tense)
    warm = [m for m in e.warm if m.at >= since]
    warm_both = any(m.from_you for m in warm) and any(m.from_them for m in warm)
    tense_cites = [c for m in tense for c in m.cites]
    if arguing:
        strained.append(
            Reason(
                "tone",
                "concern",
                "The latest exchange is an argument that's still going.",
                tense_cites,
            )
        )
    elif len(exchanges) >= 2:
        strained.append(
            Reason(
                "tone",
                "concern",
                f"{len(exchanges)} tense exchanges since {_day(tense[0].at, now)} "
                "weren't settled in the chat.",
                tense_cites,
            )
        )
    elif tense:
        unsettled = Reason(
            "tone",
            "concern",
            f"A tense exchange on {_day(tense[0].at, now)} wasn't settled in the chat.",
            tense_cites,
        )
        # Tension followed by silence or by one person doing all the writing
        # is more than one sign that's off.
        worse = signs.get("rhythm") == "drifting" or signs.get("two_way") == "one-sided"
        (strained if worse else care).insert(0, unsettled)
    if tense:
        unresolved = True
        signs["tone"] = "tense"
    elif warm_both:
        signs["tone"] = "warm"
    else:
        signs["tone"] = "plain"
    # What went well is worked out whatever else there is: an unsettled
    # exchange doesn't undo the warm words, which are listed after it.
    if warm_both:
        good.append(
            Reason(
                "tone", "positive", "Warm words both ways lately.", [c for m in warm for c in m.cites]
            )
        )
    # A disagreement the read saw put right later in the chat. Credit only:
    # Flourishing never asks for one. All of the exchange was put right: not
    # one with a part left unsettled, or that the read says is still going.
    settled = [
        m
        for exchange in _exchanges(sorted(e.tense, key=lambda m: m.at))
        if all(m.settled for m in exchange)
        and not (e.heated and last - exchange[-1].at <= timedelta(hours=SAME_EXCHANGE_HOURS))
        for m in exchange
        if m.at >= since
    ]
    if settled:
        good.append(
            Reason(
                "settled",
                "positive",
                "You disagreed, then sorted it out.",
                [c for m in settled for c in m.cites],
            )
        )

    # Plans made and kept.
    plans = [p for p in e.plans if p.made_at >= since]
    kept = [p for p in plans if p.outcome == "kept"]
    dropped = [p for p in plans if p.outcome == "dropped"]
    plans_kept = bool(kept) and not dropped
    if plans_kept:
        signs["plans"] = "kept"
        said = "The plan you made happened." if len(kept) == 1 else "The plans you made happened."
        good.append(Reason("plans", "positive", said, [c for p in kept for c in p.cites]))
    elif len(dropped) >= DROPPED_PLANS and not kept:
        signs["plans"] = "fell through"
        care.append(
            Reason(
                "plans",
                "concern",
                f"{len(dropped)} plans fell through lately and none happened.",
                [c for p in dropped for c in p.cites],
            )
        )
    elif dropped:
        signs["plans"] = "some fell through"
    else:
        signs["plans"] = "none seen"
    signs["unresolved"] = (
        "something open" if unresolved else "not known" if unsure else "nothing open"
    )

    # Calls add evidence; they are never needed.
    basis = "chat"
    if e.calls is not None and e.calls.status != HealthStatus.TOO_EARLY:
        basis = "chat_and_calls"
        concerns = [Reason("calls", r.tone, r.message) for r in e.calls.reasons if r.tone == "concern"]
        if e.calls.status == HealthStatus.STRAINED:
            strained += concerns
        elif e.calls.status == HealthStatus.NEEDS_CARE:
            care += concerns
        else:
            good += [
                Reason("calls", r.tone, r.message) for r in e.calls.reasons if r.tone == "positive"
            ]

    # What's going well is listed after what's off, whatever the status.
    if strained:
        status, reasons = HealthStatus.STRAINED, strained + care + good
        lead = strained[0].message
        if len(exchanges) == 1 and not arguing and drift:
            lead = (
                f"A tense exchange on {_day(tense[0].at, now)} wasn't settled, and you haven't "
                f"been in touch for {_ago((now - last_contact).days)}."
            )
    elif care:
        status, reasons, lead = HealthStatus.NEEDS_CARE, care + good, care[0].message
    elif warm_both and two_way and regular and plans_kept and not (unresolved or unsure):
        status, reasons = HealthStatus.FLOURISHING, good
        plural = "plan" if len(kept) == 1 else "plans"
        lead = (
            f"Warm both ways, in touch {_every(found.usual_days if found else 0)}, "
            f"and the {plural} you made happened."
        )
    else:
        status, reasons = HealthStatus.STEADY, good
        parts = []
        if regular and found:
            parts.append(f"in touch {_every(found.usual_days)} as usual")
        elif found and found.slowing:
            parts.append("in touch a little less often than before")
        if two_way:
            parts.append("you both write")
        if unresolved:
            parts.append("one thing is still open")
        # Nor while their last message waits, however short a time.
        elif not unsure and not (e.current and e.waiting_since):
            parts.append("nothing is left hanging")
        lead = _sentence(parts) or "Nothing stands out either way."
    return Standing(status, lead, reasons + notes, drift, basis, signs)


def ring(found: Standing) -> Optional[str]:
    """Why a phone call might do more than a message now, or None: "tense"
    after a tense exchange not settled, "quiet" when it's been quieter than
    usual for these two. Never where Diadi gives no status, and only from the
    chat's own signs. The caller still needs their number, and says nothing
    for someone at risk or whose suggestions are muted."""
    if found.status is None or found.uncovered:
        return None
    if found.signs.get("tone") == "tense":
        return "tense"
    if found.signs.get("rhythm") == "drifting":
        return "quiet"
    return None


# ---------------------------------------------------------------------------
# How things stood on an earlier day
# ---------------------------------------------------------------------------


def _enough(times: list[tuple[datetime, bool]]) -> list[tuple[datetime, bool]]:
    """The latest messages, as many as the rules above can tell apart: they
    never look past the last GAPS gaps, RECENT_DAYS or RECENT_MESSAGES."""
    days: set[Any] = set()
    start = times[-1][0] - timedelta(days=RECENT_DAYS)
    for back, (when, _) in enumerate(reversed(times), 1):
        days.add(when.date())
        if back > RECENT_MESSAGES and len(days) > GAPS + 1 and when < start:
            return times[-back:]
    return times


def as_of(e: Evidence, when: datetime) -> Optional[HealthStatus]:
    """The status by the same rules, from only what had happened by `when`, a
    moment the two were in touch. None when there is none to give: someone may
    be at risk, too early to tell, or before anything the read looked at.

    An argument settled later was not settled yet, and a plan kept later was
    not kept yet. What the read didn't cite can't be known: something raised
    and since settled leaves no mark. `e.calls` is what the calls had shown by
    then, for the caller to say."""
    if e.safety or (e.times and e.read_from and when < e.read_from):
        return None
    times = e.times[: bisect_right(e.times, when, key=lambda t: t[0])]
    then = replace(
        e,
        times=_enough(times) if times else [],
        also_in_touch=[at for at in e.also_in_touch if at <= when],
        reactions=[r for r in e.reactions if r[0] <= when],
        # In touch at that moment, so there's no silence to speak of.
        current=False,
        waiting_since=None,
        warm=[m for m in e.warm if m.at <= when],
        tense=[
            replace(m, settled=m.settled and (m.settled_at is None or m.settled_at <= when))
            for m in e.tense
            if m.at <= when
        ],
        plans=[
            p if p.outcome_at is None or p.outcome_at <= when else replace(p, outcome="unknown")
            for p in e.plans
            if p.made_at <= when
        ],
        open=[at for at in e.open if at <= when],
        # Said of the latest exchange only.
        heated=e.heated and len(times) == len(e.times),
    )
    status = assess(then, when).status
    return None if status == HealthStatus.TOO_EARLY else status


# ---------------------------------------------------------------------------
# Gathering the evidence
# ---------------------------------------------------------------------------


def _when(iso: str) -> datetime:
    when = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def is_current(row: dict[str, Any], imported: dict[str, Any], now: datetime) -> bool:
    """Whether the kept chat is the chat as it stands, near enough: kept up
    to date live, and the phone read within the last few sweeps. A chat from
    an export, or one whose phone hasn't answered for a while, is not."""
    from core import chat_store, live_sync

    if not live_sync.enabled() or chat_store.partner_chat_id(row) is None:
        return False
    if imported["status"] != "done":
        return False
    seen = [t for t in (imported["finished_at"], live_sync.checked_at()) if t]
    if not seen:
        return False
    age = now - max(_when(t) for t in seen)
    return age.total_seconds() <= CURRENT_SWEEPS * live_sync.sweep_seconds()


# A chat is current if the phone was read within this many sweeps.
CURRENT_SWEEPS = 3


# Chats that also came from an export, each message once: who wrote and when,
# never the words. Kept by what the rows hold, so a change is worked out again.
_once: dict[str, tuple[bytes, list[dict[str, Any]]]] = {}
MAX_ONCE = 500


async def message_times(partner_id: str) -> list[dict[str, Any]]:
    """Who wrote and when, oldest first, each message once: as many as the
    chat page says are kept (chat_store.messages_for).

    Opens no message, except where some came from an export: the phone's copy
    of one of those is only known by its words. They are opened again only when
    the kept rows change."""
    from core import chat_store, database

    cursor = await database.get_db().execute(
        "SELECT message_id, from_me, sent_at FROM chat_messages "
        "WHERE partner_id = ? ORDER BY sent_at",
        (partner_id,),
    )
    rows = await cursor.fetchall()
    if not any(row[0].startswith("x_") for row in rows):
        return [
            {"message_id": row[0], "from_me": bool(row[1]), "sent_at": row[2]}
            for row in rows
        ]
    cursor = await database.get_db().execute(
        "SELECT message_id, body, media FROM chat_messages "
        "WHERE partner_id = ? ORDER BY message_id",
        (partner_id,),
    )
    mark = hashlib.sha256()
    for message_id, body, media in await cursor.fetchall():
        mark.update(f"{message_id}\n{media}\n".encode() + bytes(body))
    kept = _once.get(partner_id)
    if kept is None or kept[0] != mark.digest():
        kept = mark.digest(), [
            {key: m[key] for key in ("message_id", "from_me", "sent_at")}
            for m in await chat_store.messages_for(partner_id)
        ]
        _once[partner_id] = kept
        while len(_once) > MAX_ONCE:
            del _once[next(iter(_once))]
    return list(kept[1])


async def gather(
    row: dict[str, Any],
    imported: Optional[dict[str, Any]],
    calls: Optional[HealthResult] = None,
    held: Iterable[datetime] = (),
    now: Optional[datetime] = None,
) -> tuple[Evidence, dict[str, dict[str, Any]]]:
    """The evidence for someone the owner added, and the messages behind it
    (shortened, for showing beside a reason). `row` is their row in partners,
    `imported` their row in chat_imports, `calls` what their finished calls
    show and `held` when calls were held.

    With the read of chats switched off (DIADI_CHAT_ANALYSIS or
    DIADI_CHAT_IMPORT), nothing from the chat is used: the legal question
    about analysing the other person's messages covers this status too."""
    from core import chat_analysis, chat_reactions, chat_store, whatsapp_calls

    now = now or datetime.now(timezone.utc)
    held = list(held)
    evidence = Evidence(name=row["name"], calls=calls)
    if imported is None or not chat_analysis.analysis_enabled() or not chat_store.ready():
        return evidence, {}
    partner_id = row["id"]
    times = await message_times(partner_id)
    evidence.times = [(_when(m["sent_at"]), m["from_me"]) for m in times]
    received = [_when(c["at"]) for c in await whatsapp_calls.calls_for(partner_id)]
    evidence.also_in_touch = [*received, *held]
    reactions = await chat_reactions.times_for(partner_id, [m["message_id"] for m in times])
    evidence.reactions = [(_when(r["at"]), r["from_me"]) for r in reactions]
    evidence.current = is_current(row, imported, now)
    evidence.uncovered = bool(times) and await chat_analysis.uncovered(partner_id)
    found = await chat_analysis.standing_for(partner_id, times)
    at = {m["message_id"]: _when(m["sent_at"]) for m in times}
    mine = {m["message_id"]: m["from_me"] for m in times}
    quotes: dict[str, dict[str, Any]] = {}
    if found is not None:
        evidence.safety = found["safety"]
        evidence.read = found["looked"]
        evidence.heated, evidence.left_out = found["heated"], found["left_out"]
        if found.get("read_from"):
            evidence.read_from = _when(found["read_from"])
        quotes = found["quotes"]

        def later(point: dict[str, Any]) -> Optional[datetime]:
            return max((at[c] for c in point.get("after") or [] if c in at), default=None)

        for key, into in (("warm", evidence.warm), ("tense", evidence.tense)):
            for point in found[key]:
                into.append(
                    Moment(
                        at=max(at[c] for c in point["cites"]),
                        cites=point["cites"],
                        from_you=any(mine[c] for c in point["cites"]),
                        from_them=any(not mine[c] for c in point["cites"]),
                        settled=bool(point.get("settled")),
                        text=point.get("text"),
                        settled_at=later(point),
                    )
                )
        for point in found["plans"]:
            evidence.plans.append(
                Plan(
                    made_at=max(at[c] for c in point["cites"]),
                    cites=point["cites"],
                    outcome=point["outcome"],
                    what=point.get("what"),
                    outcome_at=later(point),
                )
            )
        evidence.open = [max(at[c] for c in p["cites"]) for p in found["open"]]
    if times and not times[-1]["from_me"] and not evidence.safety:
        last = times[-1]
        # A call held since: whatever it was, the two have spoken.
        spoken = any(at > _when(last["sent_at"]) for at in held)
        spoken = spoken or answered_by_reaction(last, reactions)
        opened = await chat_analysis.open_messages(partner_id, {last["message_id"]})
        if not spoken and asks_for_answer(opened.get(last["message_id"])):
            evidence.waiting_since = _when(last["sent_at"])
    return evidence, quotes
