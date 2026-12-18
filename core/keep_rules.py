"""What may go in Keep in mind, whatever the model answered.

Two rules, checked here on the read's answer (core/chat_analysis.py):

- No health facts, until the legal question about analysing the other
  person's messages is answered (Kris, 2026-12-18). The model is told to
  leave them out and must say of each point that it isn't one; a point it
  doesn't clear is dropped. A list of words then checks the point and the
  messages it rests on. The list is English only and can't know every word,
  so it backs the model up rather than replacing it. It drops a harmless
  point now and then, which is the right way round.
- A date only when a message makes it plain. The model quotes the words that
  give it, and they must be in a message it cites. A date less than two days
  after that message is left out: message times are kept in UTC, so "today"
  and "tomorrow" can be a day off for the reader, and they are over too soon
  to be worth keeping. So is a weekday that doesn't match the date.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

# Days between the message and a date worth keeping.
SOONEST_DAYS = 2
# Further off than this is more likely misread than planned.
FURTHEST_DAYS = 730

_HEALTH = re.compile(
    r"\b("
    r"health\w*|unwell|ill|illness\w*|sick\w*|disease\w*|disorder\w*|syndrome|symptom\w*|"
    r"diagnos\w*|prognosis|condition|chronic\w*|infection\w*|virus|covid|flu|fever|migraine\w*|"
    r"headache\w*|pain|pains|painful|injur\w*|fracture\w*|surger\w*|surgeon\w*|operation|"
    r"hospital\w*|clinic\w*|doctor\w*|gp|nurse\w*|dentist\w*|dental|physio\w*|therap\w*|"
    r"counsell?ing|counsell?or\w*|psychiatr\w*|psycholog\w*|rehab\w*|medic\w*|meds|pill|pills|"
    r"tablets|prescri\w*|antibiotic\w*|antidepress\w*|insulin|inhaler|vaccin\w*|chemo\w*|"
    r"radiotherapy|dialysis|transplant\w*|scan|scans|mri|x-ray\w*|biops\w*|blood test\w*|"
    r"blood pressure|cancer\w*|tumou?r\w*|diabet\w*|asthma\w*|epilep\w*|seizure\w*|stroke|"
    r"dementia|alzheimer\w*|parkinson\w*|arthritis|hiv|aids|allerg\w*|intoleran\w*|coeliac|"
    r"celiac|anaphyla\w*|epipen|pregnan\w*|miscarr\w*|abortion\w*|fertility|infertil\w*|ivf|"
    r"menopaus\w*|contracepti\w*|depress\w*|anxiety|panic attack\w*|bipolar|schizo\w*|ptsd|"
    r"adhd|autis\w*|ocd|anorexi\w*|bulimi\w*|eating disorder\w*|self-harm\w*|suicid\w*|"
    r"addict\w*|alcoholi\w*|sober|sobriety|overdos\w*|disab\w*|wheelchair\w*|hearing aid\w*"
    r")\b",
    re.IGNORECASE,
)

_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def about_health(*texts: str) -> bool:
    return any(_HEALTH.search(text) for text in texts)


def _plain(text: str) -> str:
    return " ".join(text.casefold().split())


def _day(value: Any) -> Optional[date]:
    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _sent(message: dict[str, Any]) -> date:
    when = datetime.fromisoformat(message["sent_at"].replace("Z", "+00:00"))
    return (when if when.tzinfo is None else when.astimezone(timezone.utc)).date()


def _plain_date(point: dict[str, Any], cited: list[dict[str, Any]]) -> bool:
    """Whether a cited message really gives this date."""
    day, said = _day(point["date"]), _plain(point["said"])
    sources = [m for m in cited if said and said in _plain(m["text"])]
    if day is None or not sources:
        return False
    if point["yearly"]:
        return True
    ahead = (day - max(_sent(m) for m in sources)).days
    if not SOONEST_DAYS <= ahead <= FURTHEST_DAYS:
        return False
    named = {n for n, name in enumerate(_WEEKDAYS) if re.search(rf"\b{name}\b", said)}
    return not named or day.weekday() in named


def apply(result: dict[str, Any], window: list[dict[str, Any]]) -> None:
    """Drop what may not be kept from a new read's points and dates."""
    by_id = {m["message_id"]: m for m in window}

    def cited(point: dict[str, Any]) -> list[dict[str, Any]]:
        return [by_id[c] for c in point["cites"] if c in by_id]

    def healthy(point: dict[str, Any]) -> bool:
        words = point.get("text") or point.get("title") or ""
        return not about_health(words, *(m["text"] for m in cited(point)))

    result["keep_in_mind"] = [p for p in result["keep_in_mind"] if healthy(p)]
    dates = [p for p in result["dates"] if healthy(p) and _plain_date(p, cited(p))]
    # The words were only needed for the check.
    result["dates"] = [{k: v for k, v in p.items() if k != "said"} for p in dates]


def still_ahead(point: dict[str, Any], today: Optional[date] = None) -> bool:
    """Whether a date may still be ahead somewhere in the world. The page
    drops the rest by the reader's own calendar."""
    if point["yearly"]:
        return True
    day = _day(point["date"])
    today = today or datetime.now(timezone.utc).date()
    return day is not None and day >= today - timedelta(days=1)
