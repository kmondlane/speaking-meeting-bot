"""When Diadi may step in on a call without being asked.

Each of the two people answers the same question on their own page ("When may
Diadi step in without being asked?"), and Diadi uses only what both picked.
Safety is not a choice: a mention of violence, abuse or self-harm always stops
the mediating (core/referee.py). Being called on by name is not a choice
either: it always answers.

A person who hasn't answered counts as the defaults. A call where neither has
answered was set up before there was a choice and keeps working as it did
(FacilitatorConfig.activity and silence_detection).
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Iterable, List, Optional, Set

# What each person can tick, in the order the pages show them.
INSULTS = "insults"  # a put-down, insult or threat: called out
TIME = "time"  # five minutes left: one line
SILENCE = "silence"  # nobody has spoken for over 30 seconds: one line
BALANCE = "balance"  # one person doing most of the talking: one question
DRIFT = "drift"  # off the goal: one question
LEAD = "lead"  # opens the call by asking each person in turn
CHOICES = (INSULTS, TIME, SILENCE, BALANCE, DRIFT, LEAD)

# Ticked to start with. Everything else is off until both tick it.
DEFAULTS = (INSULTS, TIME)

# Short lines for what was ticked, other than insults, safety and the opening:
# at most this many in this long, so it doesn't take the call over.
MOST_PROMPTS = 2
PROMPTS_PER = timedelta(minutes=30)

# Said in the opening, for each thing both people ticked.
_SAID = {
    INSULTS: "if it gets insulting",
    TIME: "when five minutes are left",
    SILENCE: "after a long silence",
    BALANCE: "if one of you is doing most of the talking",
    DRIFT: "if you drift from the goal",
}


def clean(choices: Optional[Iterable[Any]]) -> Optional[List[str]]:
    """The known choices, once each and in order; None stays None."""
    if choices is None:
        return None
    picked = {str(choice).strip().lower() for choice in choices}
    return [choice for choice in CHOICES if choice in picked]


def _picks(person: Any) -> Optional[List[str]]:
    return clean(getattr(person, "step_in", None))


def chosen(talk: Any) -> bool:
    """Whether this call asks its people when Diadi may step in. Calls set up
    before there was a choice have no answer from either of them."""
    return any(_picks(p) is not None for p in getattr(talk, "participants", []))


def agreed(talk: Any) -> Optional[Set[str]]:
    """What both people picked, or None for a call set up before the choice.

    Someone who hasn't answered yet counts as the defaults, so one person can
    never turn on more than the other has agreed to."""
    if not chosen(talk):
        return None
    both: Set[str] = set(CHOICES)
    people = list(getattr(talk, "participants", []))
    roles = {getattr(p, "role", "") for p in people}
    for person in people:
        picks = _picks(person)
        both &= set(DEFAULTS if picks is None else picks)
    if "invitee" not in roles:
        both &= set(DEFAULTS)
    return both


def mine(talk: Any, role: Optional[str]) -> Optional[List[str]]:
    """What this person picked, or None if they haven't answered."""
    for person in getattr(talk, "participants", []):
        if getattr(person, "role", None) == role:
            return _picks(person)
    return None


def both_answered(talk: Any) -> bool:
    """Whether both people have answered for themselves."""
    roles = {
        getattr(p, "role", None)
        for p in getattr(talk, "participants", [])
        if _picks(p) is not None
    }
    return {"creator", "invitee"} <= roles


def in_order(choices: Iterable[str]) -> List[str]:
    """Choices in the order the pages show them."""
    picked = set(choices)
    return [choice for choice in CHOICES if choice in picked]


def agreement_sentence(both: Set[str]) -> str:
    """What the opening says they agreed: one sentence, or two when it stays
    out of the way otherwise. Nothing when they only let it open the call: the
    question it then asks says so."""
    said = [_SAID[choice] for choice in in_order(both) if choice in _SAID]
    if not said:
        if LEAD in both:
            return ""
        return "You've both asked me to stay quiet unless you call on me."
    if len(said) == 1:
        joined = said[0]
    else:
        joined = ", ".join(said[:-1]) + f" and {said[-1]}"
    return f"You've both said I can step in {joined}. Otherwise I'll stay quiet."
