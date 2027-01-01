"""What may go in Keep in mind, whatever the model answered.

Checked here on the read's answer (core/chat_analysis.py):

- No health facts, until the legal question about analysing the other
  person's messages is answered (Kris, 2026-12-18). The model is told to
  leave them out and must say of each point that it isn't one; a point it
  doesn't clear is dropped. A list of words then checks the point and the
  messages it rests on. The list is English, with the commonest words in
  Spanish, Portuguese, French, German, Italian and Dutch, and can't know every
  word, so it backs the model up rather than replacing it. It drops a harmless
  point now and then, which is the right way round. A message in a script the
  lists don't cover (Arabic, Cyrillic, Chinese and so on) can't be checked, so
  nothing rests on it.
- A date only when a message makes it plain. The model quotes the words that
  give it, and they must be in a message it cites. A date less than two days
  after that message is left out: message times are kept in UTC, so "today"
  and "tomorrow" can be a day off for the reader, and they are over too soon
  to be worth keeping. So is a weekday that doesn't match the date. A plan
  for "4 January", said in December and dated the January before, is given
  the year to come when the message speaks of it as ahead (coming_years, in
  English only).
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

Not held to it: the messages that suggest someone may not be safe, shown as they
were written on that person's own page and nowhere else (chat_analysis._raised;
Kris, 2026-12-31). Diadi says nothing of its own about them.

These lists too are English with a few words in the same languages, and
likewise back up the prompt. The ones for labels and feelings are English:
they check the model's own sentences, which are.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

from core import personal

# Days between the message and a date worth keeping.
SOONEST_DAYS = 2
# Further off than this is more likely misread than planned.
FURTHEST_DAYS = 730
# Nearer ahead than behind: "4 January", said in December.
HALF_A_YEAR = 183

_HEALTH = re.compile(
    r"\b("
    # "ill call you" is someone typing "I'll".
    r"health\w*|unwell|poorly|illness\w*|"
    r"ill(?!\s+(?:be|get|go|come|call|ring|phone|text|message|msg|let|see|send|do|have|make|"
    r"take|bring|pick|check|ask|tell|give|pay|book|buy|meet|find|look|just|probably|"
    r"definitely|try|start|leave|head|wait|never|always|also|sort|drop|put|need|keep|cook)\b)|"
    r"sick\w*|disease\w*|disorder\w*|syndrome|symptom\w*|"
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
    r"hearing aid\w*|hearing loss|deaf\w*|impair\w*|amput\w*|paraly\w*|prosthe\w*|"
    # Said sideways: without naming anything.
    r"not (?:been |feeling |doing )?(?:very |too |so |at all )?well|under the weather|"
    r"feeling (?:any |a bit |a little |much |so |really |very )?"
    r"(?:better|rough|worse|awful|rubbish)(?! about)|(?:feel|get|getting) better soon|"
    r"hope (?:you|he|she|they) (?:feel|feels|get|gets) better|feel(?:s)? (?:really |so )?rough|"
    r"get well|well soon|on the mend|laid up|bed ?rest|"
    r"bedridden|off sick|signed off|passed out|collapsed|throw(?:ing|n)? up|threw up|puk\w+|"
    r"recover\w*|heal|heals|healed|healing|(?<!silent )treatment\w*|check[- ]?ups?|"
    r"appointments?|appt|tests? came|(?:get|got|getting|have|waiting (?:for|on)) "
    r"(?:my|his|her|your|the|their) results|"
    r"broke(?:n)? (?:my|his|her|their|an?|your) (?:arm|leg|wrist|ankle|foot|toe|nose|hip|rib|"
    r"finger|collarbone|hand|elbow|shoulder|back|neck)|broken (?:arm|leg|wrist|ankle|foot|toe|"
    r"nose|hip|ribs?|finger|collarbone|hand|elbow|shoulder|bones?)|"
    # Not "my heart" or "my back": those are mostly said in warmth.
    r"(?:bad|dodgy) (?:back|knee|hip|heart|chest|leg|foot|shoulder|neck|throat)|"
    r"(?:my|his|her|your) (?:knee|hip|throat|liver|bladder|bowels?|womb|prostate|joints|sinuses)|"
    r"tummy|stomach|tonsil\w*|appendi(?:x|citis)|kidneys?|lungs?|lump(?! sum)|cyst|polyps?|"
    r"cramps?|norovirus|blood|hormon\w*|low mood|meltdown\w*|"
    r"can'?t sleep|not sleeping|sleepless|weight loss|los(?:t|ing|e) weight|"
    r"drinking (?:again|problem|too much)|"
    r"baby(?:'s| is)? due|expecting a (?:baby|boy|girl|child)|carer|care home|nursing home|"
    r"(?:rheumat|radi|ha?emat|endocrin|gastroenter|audi|pulmon|nephr)olog\w*|podiatr\w*|"
    r"\w{3,}(?:itis|ectomy|oscopy)"
    r")\b"
    # Signs that say it without a word.
    r"|[\U0001F912\U0001F915\U0001F922\U0001F92E\U0001F927\U0001F637\U0001F3E5"
    r"\U0001F48A\U0001F489\U0001FA7A\U0001FA79\U0001FA78\U0001F691\U0001F930"
    r"\U0001F9BD\U0001F9BC\u267F]",
    re.IGNORECASE,
)

# The commonest words elsewhere, matched without accents.
_HEALTH_ELSEWHERE = re.compile(
    r"\b("
    # Spanish and Portuguese
    r"salud|saude|enferm\w*|doente\w*|doenca\w*|adoec\w*|medico|medica|medicos|medicina\w*|"
    r"medicament\w*|remedio\w*|pastilla\w*|comprimido\w*|farmacia\w*|cirugia\w*|cirurgia\w*|"
    r"operacion|operacao|operaron|operar\w*|dolor\w*|dores|fiebre|febre|gripe|resfri\w*|"
    r"embaraz\w*|gravida|gravidez|parto|urgencias|consulta\w*|tratamiento\w*|tratamento\w*|"
    r"depresion|depressao|ansiedad\w*|terapia\w*|psicolog\w*|vacuna\w*|vacina\w*|cancer|"
    r"tumor\w*|alergi\w*|lesion\w*|herid\w*|ferid\w*|discapacidad|deficiencia|"
    r"hospitaliz\w*|internad[oa]|ingresad[oa]|me siento mal|passando mal|"
    # French
    r"sante|malad\w*|medecin\w*|hopita\w*|medicament\w*|ordonnance|pharmacie|chirurgi\w*|"
    r"douleur\w*|fievre|grippe|enceinte|grossesse|accouche\w*|traitement\w*|blesse\w*|"
    r"blessure\w*|soigne\w*|guerir|gueri\w*|handicap\w*|allergi\w*|rendez-vous medical|"
    # German
    r"gesundheit\w*|krank\w*|erkrank\w*|arzt\w*|arzte\w*|arztin\w*|aerzt\w*|schmerz\w*|"
    r"kopfschmerz\w*|fieber|schwanger\w*|krebs|behandlung\w*|tabletten|medikament\w*|"
    r"verletz\w*|notaufnahme|klinik\w*|impfung\w*|geimpft|gute besserung|apotheke|"
    # Italian
    r"salute|malat\w*|malattia|ospedale|dolore|dolori|febbre|influenza|incinta|gravidanza|"
    r"medicine|farmaci|ricovera\w*|intervento|guarit\w*|guarigione|cura|cure|"
    # Dutch
    r"gezondheid|ziek\w*|dokter\w*|huisarts|pijn\w*|hoofdpijn|koorts|zwanger\w*|griep|"
    r"kanker|medicijn\w*|behandeling\w*|beterschap|gewond"
    r")\b",
    re.IGNORECASE,
)

_PRIVATE_ELSEWHERE = re.compile(
    r"\b("
    r"iglesia|igreja|eglise|kirche|chiesa|kerk|mezquita|mesquita|mosquee|moschee|moschea|"
    r"rezar|rezo|orar|oracion|oracao|priere|prier|gebet|beten|preghiera|bidden|"
    r"eleccion(?:es)?|eleicao|eleicoes|elections?|wahlen|elezioni|verkiezingen|"
    r"partido politico|carcel|prisao|cadeia|gefangnis|prigione|gevangenis|polizei|"
    r"deuda\w*|divida\w*|dettes?|schulden|debiti|visado|aufenthaltstitel|permiso de residencia|"
    r"homosexual\w*|homosexuel\w*|schwul|lesbiana|lesbica|lesbisch|infidel\w*"
    r")\b",
    re.IGNORECASE,
)

_SECRET_ELSEWHERE = re.compile(
    r"\b(no (?:se )?(?:lo|le) (?:digas|cuentes)|no digas nada|entre (?:nosotros|tu y yo)|"
    r"nao (?:conta|contes|conte|digas|diga) (?:a|para|pra|nada)|entre nos|segredo|secreto|"
    r"(?:ne )?(?:le )?dis (?:rien|pas)|entre nous|unter uns|sag(?:'s| es)? (?:niemandem|keinem)|"
    r"geheimnis|geheim|non dirlo|tra (?:di )?noi|segreto|niet (?:verder )?vertellen|onder ons)\b",
    re.IGNORECASE,
)

# Someone laughing. Beside a "tense" moment it was most likely teasing.
_LAUGH = re.compile(
    r"[\U0001F602\U0001F923\U0001F606\U0001F61C\U0001F61D\U0001F92A\U0001F639]"
    r"|\b(?:a?(?:ha){2,}h?|haha\w*|(?:he){2,}h?|(?:hi){2,}|l+o+l+(?:ol)*|lmf?ao+|rofl|"
    r"jk|just kidding|only joking|just joking|(?:ja){2,}j?|k{4,}|(?:rs){2,}|mdr+|ptdr)\b",
    re.IGNORECASE,
)
# How soon after a tense moment a laugh still belongs to it.
LAUGH_MINUTES = 30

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


def _bare(text: str) -> str:
    """Without accents, as the lists for other languages are."""
    split = unicodedata.normalize("NFD", text)
    return "".join(c for c in split if not unicodedata.combining(c))


def about_health(*texts: str) -> bool:
    return any(
        _HEALTH.search(text) or _HEALTH_ELSEWHERE.search(_bare(text))
        for text in map(_apostrophes, texts)
    )


def _private(*texts: str) -> bool:
    """Anything else the law treats as sensitive, or told in confidence."""
    return any(
        _PRIVATE.search(text)
        or _SECRET.search(text)
        or _PRIVATE_ELSEWHERE.search(_bare(text))
        or _SECRET_ELSEWHERE.search(_bare(text))
        for text in map(_apostrophes, texts)
    )


def unreadable(*texts: str) -> bool:
    """Whether a message has words in a script no list here covers, so that
    what it touches on can't be checked."""
    return any(
        sum(1 for c in text if c.isalpha() and not unicodedata.name(c, "").startswith("LATIN")) >= 2
        for text in texts
    )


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


# A year someone wrote: "2026", "'26", "9/1/26".
_YEAR = re.compile(r"\b(?:19|20)\d\d\b|['\u2019]\d\d\b|\b\d{1,2}([/.-])\d{1,2}\1\d{2}\b")
# A plan, in the words English has for one. "Grandpa died on 4 January" and "we
# moved in on 4 January", said in December, are the January gone by.
_TO_COME = re.compile(
    r"\b(?:is|are|will|won'?t|going to|gonna|see you|can'?t wait|until|shall we|are you|can you|do you|fancy|"
    r"starts?|opens?|leaves?|flies|lands?|begins?|(?:mov|fly|leav|start|travell?|visit|arriv|com|return|driv|head|open|perform|play|host|marry|gett)ing)\b|"
    r"\b(?:i|we|he|she|they|it|that)'(?:ll|re|s|m)\b|\?",
    re.IGNORECASE,
)
_GONE_BY = re.compile(
    r"\b(?:was|were|wasn'?t|weren'?t|had|went|did|didn'?t|got|saw|came|met|been|ago|last|yesterday|since|back in|remember\w*|"
    r"died|dead|passed|lost|left|fell|born|bought|sold|gave|said|began|took|broke|wrote|told|sent|made|ran|won|split|"
    r"[a-z]{2,}ed)\b",
    re.IGNORECASE,
)


def coming_years(
    points: list[dict[str, Any]], window: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """The dates a read found, with the year put right where the model gave a
    plan early in the coming year the year just gone: around New Year it does
    (core/moments.py). It was asked only for dates still ahead, and a day
    before the message that gives it can't be one."""
    by_id = {m["message_id"]: m for m in window}
    out: list[dict[str, Any]] = []
    for point in points:
        point = _coming_year(point, [by_id[c] for c in point["cites"] if c in by_id])
        # The same day given in both years is now there twice.
        if all({**point, "id": 0} != {**other, "id": 0} for other in out):
            out.append(point)
    return out


def _coming_year(point: dict[str, Any], cited: list[dict[str, Any]]) -> dict[str, Any]:
    day, said = _day(point["date"]), _plain(point["said"])
    sources = [m for m in cited if said and said in _plain(m["text"])]
    # A yearly one comes round whatever its year.
    if point["yearly"] or day is None or not sources:
        return point
    sent = max(_sent(m) for m in sources)
    if day >= sent or any(_YEAR.search(m["text"]) for m in sources):
        return point
    texts = [_apostrophes(m["text"]) for m in sources]
    if any(_GONE_BY.search(text) or not _TO_COME.search(text) for text in texts):
        return point
    try:
        coming = day.replace(year=day.year + 1)
    except ValueError:  # 29 February
        return point
    # Not a day of the days just gone, and with its weekday it is checked again.
    return {**point, "date": coming.isoformat()} if 0 <= (coming - sent).days <= HALF_A_YEAR else point


def _apostrophes(text: str) -> str:
    """Phones write ’ where the lists below have '."""
    return text.replace("\u2019", "'")


def _calendar(sent_at: str) -> set[str]:
    """The day's name and the month's that a message was sent on, which a
    sentence about it may give though nobody wrote them."""
    when = datetime.fromisoformat(sent_at.replace("Z", "+00:00"))
    return {f"{when:%A}".casefold(), f"{when:%B}".casefold()}


def made_up_name(
    text: str, cites: list[str], window: list[dict[str, Any]], name: str = ""
) -> bool:
    """Whether the model's sentence names someone, somewhere or some day that
    the messages it cites, and the few either side of them, don't: a detail it
    added. The first word of a sentence is no sign of a name."""
    at = {m["message_id"]: n for n, m in enumerate(window)}
    near = {
        n
        for c in cites
        if c in at
        for n in range(max(0, at[c] - personal.NEARBY), min(len(window), at[c] + personal.NEARBY + 1))
    }
    known = personal.words_in(" ".join([name, *(window[n]["text"] for n in sorted(near))]))
    days = {word for n in near for word in _calendar(window[n]["sent_at"])}
    words = re.findall(r"(?<![.!?:]\s)(?<!^)(?<![\w'\"])([A-Z][^\W\d_]{2,})", _apostrophes(text))
    # In German every noun has a capital, so there it says nothing.
    if len(words) * 3 > len(text.split()):
        return False
    return any(
        word not in days
        and word not in _CAPITALS
        and not any(personal.same_word(word, other) for other in known)
        for word in map(str.casefold, words)
    )


# A day in any case; a month only with its capital ("may", "march").
_DAY_WORDS = re.compile(
    r"\b(?:(?i:(?:mon|tues|wednes|thurs|fri|satur|sun)day|today|tonight|tomorrow|weekend)"
    r"|January|February|March|April|May|June|July|August|September|October|November|December)"
)


def made_up_day(text: str, cites: list[str], window: list[dict[str, Any]]) -> bool:
    """Whether words to send name a day that the messages they rest on, and
    the few either side, don't say. Stricter than made_up_name, which lets a
    sentence about a message give the day it was sent on: a plan for Friday
    isn't in a chat because someone wrote on a Friday."""
    at = {m["message_id"]: n for n, m in enumerate(window)}
    said = " ".join(
        window[n]["text"]
        for c in cites
        if c in at
        for n in range(max(0, at[c] - personal.NEARBY), min(len(window), at[c] + personal.NEARBY + 1))
    ).casefold()
    return any(day.casefold() not in said for day in _DAY_WORDS.findall(text))


# Words English always writes with a capital, that aren't names of anything new.
_CAPITALS = frozenset({"whatsapp", "diadi", "english"})


def may_show(point: dict[str, Any], by_id: dict[str, Any]) -> bool:
    """Whether a point may be kept: its words and the messages it rests on
    (those among by_id), against every rule but the date's own. Checked when a
    read is made, again when an older point is carried into a newer read, and
    again when it is shown, so a word added to a list later also covers what
    was kept before."""
    words = _apostrophes(point.get("text") or point.get("title") or "")
    cited = [by_id[c] for c in point["cites"] if c in by_id]
    said = [_apostrophes(m["text"]) for m in cited]
    if unreadable(*said) or about_health(words, *said) or _LABEL.search(words) or _LINK.search(words):
        return False
    if _private(words, *said):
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
        result[key] = [
            p
            for p in result.get(key) or []
            if may_show(p, by_id) and not made_up_name(p["text"], p["cites"], window, name)
        ]
    insight = result.get("insight")
    if insight and made_up_name(insight["text"], insight["cites"], window, name):
        result["insight"] = None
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
    return unreadable(*said) or about_health(words, *said) or _private(words, *said)


def _teasing(point: dict[str, Any], window: list[dict[str, Any]]) -> bool:
    """Whether someone laughed in a moment the read calls tense, or just
    after it. Sharp words said in fun aren't tension."""
    at = [n for n, m in enumerate(window) if m["message_id"] in point["cites"]]
    if any(_LAUGH.search(window[n]["text"]) for n in at):
        return True
    last = max(at)
    until = datetime.fromisoformat(window[last]["sent_at"].replace("Z", "+00:00"))
    until += timedelta(minutes=LAUGH_MINUTES)
    return any(
        datetime.fromisoformat(m["sent_at"].replace("Z", "+00:00")) <= until
        and _LAUGH.search(m["text"])
        for m in window[last + 1 : last + 3]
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
    left_out = bool(found.get("left_out"))
    for point in found.get("tense") or []:
        kept = checked(point, "text")
        # Left out for what it touches on, not because it wasn't tense.
        left_out = left_out or kept is None
        # In an argument still going, a laugh can be part of it.
        if kept and (result.get("heated") or not _teasing(point, window)):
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
    result["standing"] = {"warm": warm, "tense": tense, "plans": plans, "left_out": left_out}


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
