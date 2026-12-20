"""What may go in Keep in mind, whatever the model answered.

Checked here on the read's answer (core/chat_analysis.py):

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
- Nothing else the law treats as sensitive (sexuality, religion, politics,
  crime) nor immigration or money trouble, and nothing told in confidence.
- What was said, not what someone is or feels: no labels, and a feeling only
  in the person's own word. A fact about them rests on a message of theirs.
- No number the messages don't give and no link: a message could be written
  to put one here.
- "Still open" is dropped once anyone has written since the read, or after
  OPEN_DAYS: it may well have been settled.

- What the read found on how things stand (core/health.py) is held to the
  same lists: a moment or a plan that touches any of them is not evidence.

These lists are English, like the health one, and likewise back up the prompt.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

from core import personal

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

_PRIVATE = re.compile(
    r"\b("
    r"gay|lesbian|bisexual|bi|queer|trans|transgender|nonbinary|non-binary|closeted|"
    r"sexual\w*|sex|porn\w*|affair|"
    r"religio\w*|muslim\w*|islam\w*|christian\w*|catholic\w*|jewish|judaism|hindu\w*|sikh\w*|"
    r"atheis\w*|ramadan|lent|mosque|synagogue|church|pray\w*|"
    r"vot(?:e|es|ed|ing)|politic\w*|tory|tories|labour party|republican\w*|democrats?|brexit|"
    r"visa|visas|immigra\w*|asylum|deport\w*|undocumented|"
    r"arrest\w*|convict\w*|prison|jail|shoplift\w*|criminal\w*|probation|"
    r"broke|debt\w*|bankrupt\w*|overdraft|redundan\w*|payday"
    r")\b",
    re.IGNORECASE,
)

_SECRET = re.compile(
    r"\b(don'?t (?:tell|say anything|mention)|do not tell|between (?:us|you and me)|"
    r"keep (?:it|this|that) (?:to yourself|quiet|secret|between)|(?:it'?s|is) a secret|"
    r"not out (?:at|to)|haven'?t told|nobody knows|no one knows)\b",
    re.IGNORECASE,
)

# What someone is, rather than what they said or did.
_LABEL = re.compile(
    r"\b(avoidant|toxic|narciss\w*|insecur\w*|needy|clingy|manipulat\w*|controlling|jealous\w*|"
    r"possessive|passive[- ]aggressive|gasl\w*|abusive|selfish|lazy|immature|dramatic|"
    r"oversensitive|too sensitive|codependent|stubborn|unreliable|dishonest|weakness\w*|"
    r"vulnerab\w*|trauma\w*)\b",
    re.IGNORECASE,
)

_FEELING = re.compile(
    r"\b(feel(?:s|ing|ings)?|felt|upset\w*|hurt\w*|ang(?:er|ry)|annoy\w*|irritat\w*|frustrat\w*|"
    r"sad|sadness|lonely|stress\w*|overwhelm\w*|worr\w*|afraid|scared|ashamed|embarrass\w*|"
    r"guilt\w*|disappoint\w*|resent\w*|trusts?|trusting)\b",
    re.IGNORECASE,
)

_LINK = re.compile(r"https?:|www\.|\b[\w-]+\.(?:com|net|org|io|co|app|me|example)\b", re.IGNORECASE)

# A message this long after a plan was made doesn't show how it turned out.
OUTCOME_DAYS = 30
# How long something raised and not settled is worth calling open.
OPEN_DAYS = 45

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


def _apostrophes(text: str) -> str:
    """Phones write ’ where the lists below have '."""
    return text.replace("\u2019", "'")


def may_show(point: dict[str, Any], by_id: dict[str, Any]) -> bool:
    """Whether a point may be kept: its words and the messages it rests on
    (those among by_id), against every rule but the date's own. Checked when a
    read is made, again when an older point is carried into a newer read, and
    again when it is shown, so a word added to a list later also covers what
    was kept before."""
    words = _apostrophes(point.get("text") or point.get("title") or "")
    cited = [by_id[c] for c in point["cites"] if c in by_id]
    said = [_apostrophes(m["text"]) for m in cited]
    if about_health(words, *said) or _LABEL.search(words) or _LINK.search(words):
        return False
    if any(_PRIVATE.search(t) or _SECRET.search(t) for t in (words, *said)):
        return False
    if "date" in point:
        return True
    if said and personal.made_up_number(words, said):
        return False
    theirs = [t for m, t in zip(cited, said, strict=True) if not m.get("from_me")]
    if cited and not theirs and point.get("kind") != "open":
        return False
    own_words = " ".join(theirs).casefold()
    return all(m.group(0).casefold()[:4] in own_words for m in _FEELING.finditer(words))


def apply(result: dict[str, Any], window: list[dict[str, Any]], name: str = "") -> None:
    """Drop what may not be kept from a new read's points and dates."""
    by_id = {m["message_id"]: m for m in window}

    def cited(point: dict[str, Any]) -> list[dict[str, Any]]:
        return [by_id[c] for c in point["cites"] if c in by_id]

    for key in ("getting_on", "keep_in_mind"):
        result[key] = [p for p in result.get(key) or [] if may_show(p, by_id)]
    # The same thing under two headings is shown once.
    result["keep_in_mind"] = [
        fact
        for fact in result["keep_in_mind"]
        if not any(
            set(fact["cites"]) & set(p["cites"])
            and personal.names_something(fact["text"], [p["text"]], name)
            for p in result["getting_on"]
        )
    ]
    dates = [p for p in result["dates"] if may_show(p, by_id) and _plain_date(p, cited(p))]
    # The words were only needed for the check.
    result["dates"] = [{k: v for k, v in p.items() if k != "said"} for p in dates]


def sensitive(point: dict[str, Any], by_id: dict[str, Any]) -> bool:
    """Whether a point's words or the messages it rests on (those among
    by_id) touch on health or anything else kept out above."""
    words = _apostrophes(point.get("text") or point.get("what") or point.get("title") or "")
    cites = [*point["cites"], *(point.get("after") or [])]
    said = [_apostrophes(by_id[c]["text"]) for c in cites if c in by_id]
    return about_health(words, *said) or any(
        _PRIVATE.search(t) or _SECRET.search(t) for t in (words, *said)
    )


def _plain_words(words: Optional[str], cited: list[dict[str, Any]]) -> Optional[str]:
    """The model's sentence, or None when it labels someone, names a feeling
    they didn't, or carries a link or a number the messages don't."""
    if not words:
        return None
    words = _apostrophes(words)
    said = [_apostrophes(m["text"]) for m in cited]
    if _LABEL.search(words) or _LINK.search(words) or personal.made_up_number(words, said):
        return None
    own = " ".join(said).casefold()
    if not all(m.group(0).casefold()[:4] in own for m in _FEELING.finditer(words)):
        return None
    return words


def standing(result: dict[str, Any], window: list[dict[str, Any]]) -> None:
    """Check what the read found on how things stand (core/health.py) against
    the messages. Nothing that touches on health or the rest kept out above
    is evidence. A moment is settled, and a plan kept or dropped, only when a
    later message is cited for it. The model's sentence is kept only when it
    says what was said; the evidence counts without it."""
    by_id = {m["message_id"]: m for m in window}
    found = result.get("standing") or {}

    def checked(point: dict[str, Any], words: str) -> Optional[dict[str, Any]]:
        if sensitive(point, by_id):
            return None
        cited = [by_id[c] for c in point["cites"] if c in by_id]
        if not cited:
            return None
        latest = max(m["sent_at"] for m in cited)
        after = [c for c in point.get("after") or [] if c in by_id and by_id[c]["sent_at"] > latest]
        return {**point, words: _plain_words(point.get(words), cited), "after": after}

    warm = []
    for point in found.get("warm") or []:
        kept = checked(point, "text")
        if kept:
            kept.pop("after")
            warm.append(kept)
    tense = []
    for point in found.get("tense") or []:
        kept = checked(point, "text")
        if kept:
            tense.append({**kept, "settled": bool(point.get("settled")) and bool(kept["after"])})
    plans = []
    for point in found.get("plans") or []:
        kept = checked(point, "what")
        if kept:
            made = max(_sent(by_id[c]) for c in kept["cites"])
            # Weeks later it is more likely another plan than this one's outcome.
            kept["after"] = [
                c for c in kept["after"] if (_sent(by_id[c]) - made).days <= OUTCOME_DAYS
            ]
            if kept["outcome"] in ("kept", "dropped") and not kept["after"]:
                kept["outcome"] = "unknown"
            plans.append(kept)
    result["standing"] = {"warm": warm, "tense": tense, "plans": plans}


def still_open(
    point: dict[str, Any],
    by_id: dict[str, Any],
    read_until: Optional[str],
    today: Optional[date] = None,
) -> bool:
    """Whether something left open may still be: raised lately, and nobody has
    written since the read that found it."""
    if read_until and any(m["sent_at"] > read_until for m in by_id.values()):
        return False
    cited = [_sent(by_id[c]) for c in point["cites"] if c in by_id]
    today = today or datetime.now(timezone.utc).date()
    return bool(cited) and (today - max(cited)).days <= OPEN_DAYS


def still_ahead(point: dict[str, Any], today: Optional[date] = None) -> bool:
    """Whether a date may still be ahead somewhere in the world. The page
    drops the rest by the reader's own calendar."""
    if point["yearly"]:
        return True
    day = _day(point["date"])
    today = today or datetime.now(timezone.utc).date()
    return day is not None and day >= today - timedelta(days=1)
