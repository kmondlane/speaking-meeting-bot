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
    r"health\w*|unwell|poorly|ill|illness\w*|sick\w*|disease\w*|disorder\w*|syndrome|symptom\w*|"
    r"diagnos\w*|prognosis|condition|chronic\w*|infect\w*|contagious|virus|covid|corona|flu|"
    r"fever\w*|migraine\w*|headache\w*|pain|pains|painful|painkiller\w*|ache|aches|aching|"
    r"backache|sore|nause\w*|vomit\w*|diarrh\w*|dizzy|dizziness|faint\w*|cough\w*|rash|"
    r"swollen|swelling|inflam\w*|bleed\w*|wound\w*|stitches|injur\w*|concuss\w*|sprain\w*|"
    r"fracture\w*|crutch\w*|surger\w*|surgeon\w*|surgical|operation|an[a]?esthe\w*|"
    r"hospital\w*|hospice|palliative|clinic\w*|doctor\w*|gp|nurse\w*|paramedic\w*|"
    r"ambulance\w*|a&e|icu|dentist\w*|dental|orthodont\w*|optician\w*|optometr\w*|"
    r"physio\w*|chiropract\w*|osteopath\w*|therap\w*|counsell?ing|counsell?or\w*|"
    r"psychiatr\w*|psycholog\w*|oncolog\w*|cardiolog\w*|cardiac|neurolog\w*|"
    r"dermatolog\w*|gyna?ecolog\w*|urolog\w*|pa?ediatric\w*|specialist\w*|rehab\w*|"
    r"medic\w*|meds|pill|pills|tablets|dose|doses|dosage|prescri\w*|pharmac\w*|"
    r"antibiotic\w*|antidepress\w*|antihistamine\w*|ibuprofen|paracetamol|aspirin|"
    r"steroid\w*|ssris?|insulin|inhaler|injection\w*|vaccin\w*|jab|jabs|chemo\w*|"
    r"radiotherapy|radiation|dialysis|transplant\w*|scan|scans|mri|x-ray\w*|ultrasound\w*|"
    r"biops\w*|mammogram\w*|colonoscop\w*|endoscop\w*|blood test\w*|bloods|test results|"
    r"blood pressure|blood sugar|cholesterol|hypertension|cancer\w*|tumou?r\w*|leuka?emi\w*|"
    r"lymphoma|melanoma|remission|terminal|diabet\w*|asthma\w*|epilep\w*|seizure\w*|stroke|"
    r"heart attack\w*|heart condition|pacemaker|dementia|alzheimer\w*|parkinson\w*|"
    r"sclerosis|palsy|arthritis|lupus|crohn\w*|ibs|colitis|ulcer\w*|hernia|thyroid|eczema|"
    r"psoriasis|ana?emi\w*|pneumonia|bronchitis|hiv|aids|sti|stis|std|stds|herpes|allerg\w*|"
    r"intoleran\w*|coeliac|celiac|gluten\w*|lactose|anaphyla\w*|epipen|pregnan\w*|"
    r"trimester|antenatal|prenatal|postnatal|postpartum|midwi\w*|maternity|miscarr\w*|"
    r"abortion\w*|fertility|infertil\w*|ivf|menopaus\w*|contracepti\w*|endometri\w*|pcos|"
    r"depress\w*|anxiety|anxious|panic attack\w*|mental|breakdown\w*|burnout|burnt out|"
    r"burned out|trauma\w*|insomnia|bipolar|schizo\w*|ptsd|adhd|autis\w*|asperger\w*|ocd|"
    r"dyslex\w*|dysprax\w*|neurodiver\w*|tourette\w*|special needs|anorexi\w*|bulimi\w*|"
    r"eating disorder\w*|obes\w*|self[- ]harm\w*|suicid\w*|addict\w*|alcoholi\w*|sober|"
    r"sobriety|relaps\w*|detox\w*|withdrawal\w*|overdos\w*|disab\w*|wheelchair\w*|"
    r"hearing aid\w*|hearing loss|deaf\w*|impair\w*|amput\w*|paraly\w*|prosthe\w*"
    r")\b"
    # Signs that say it without a word.
    r"|[\U0001F912\U0001F915\U0001F922\U0001F92E\U0001F927\U0001F637\U0001F3E5"
    r"\U0001F48A\U0001F489\U0001FA7A\U0001FA79\U0001FA78\U0001F691\U0001F930"
    r"\U0001F9BD\U0001F9BC\u267F]",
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


def clear_of_health(point: dict[str, Any], by_id: dict[str, Any]) -> bool:
    """Whether neither a point's words nor the messages it rests on (those
    among by_id) touch on health. Checked when a read is made, again when an
    older point is carried into a newer read, and again when it is shown, so
    a word added to the list later also covers what was kept before."""
    words = point.get("text") or point.get("title") or ""
    return not about_health(words, *(by_id[c]["text"] for c in point["cites"] if c in by_id))


def apply(result: dict[str, Any], window: list[dict[str, Any]]) -> None:
    """Drop what may not be kept from a new read's points and dates."""
    by_id = {m["message_id"]: m for m in window}

    def cited(point: dict[str, Any]) -> list[dict[str, Any]]:
        return [by_id[c] for c in point["cites"] if c in by_id]

    def healthy(point: dict[str, Any]) -> bool:
        return clear_of_health(point, by_id)

    for key in ("getting_on", "keep_in_mind"):
        result[key] = [p for p in result.get(key) or [] if healthy(p)]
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
