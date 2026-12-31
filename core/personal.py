"""What makes a suggestion personal, and the checks that keep it honest.

Kris, 2026-12-19: a suggested message said "it would be great to spend more
time on our shared interests" and named no interest. Suggested messages
(core/chat_analysis.py, core/message_drafts.py) and proposed goals are held to
three things here, whatever the model answered:

- specific: words that could be sent to anyone aren't enough. A goal, a hello
  or a thank-you names something from the messages it rests on.
- honest: a number (a time, a date, a price) the reader never gave and the
  chat never mentions is made up. What else a message may not say of its own
  is in core/claims.py.
- in the reader's voice: how they write to this person is counted from their
  own messages and handed to the model. Someone who never uses emoji here
  gets none.

The list of words that say nothing is English only. In other languages the
model's own answer ("vague") and the prompt do that part.
"""

from __future__ import annotations

import re
from datetime import datetime
from statistics import median
from typing import Any, Callable, Iterable, Optional

from core import figures, moments

# Fewer of the reader's own messages than this say little about their voice.
MIN_OWN_MESSAGES = 5
# A model often cites the answer ("any Thursday works") and not the message
# that named the thing just before it: look this many messages either way.
NEARBY = 3
# A message this long after the last one opens a new conversation.
OPENS_AFTER_HOURS = 8

# Words that fit any two people. One of them in common proves nothing.
_ANYONE = frozenset(
    """
    the and you your yours for are was were not but can could how our ours her his him she
    they them their let get got see any all out yes yet now who why when what where which
    with that this these those there here have has had having been being will would should
    might must may does did done doing don isn won didn doesn couldn wouldn shouldn wasn
    aren haven hasn one two some more most much many less very really just also too than
    then from into onto over about each other another every both own same such only even
    still again always never ever often soon later today tomorrow tonight
    maybe perhaps sometime sometimes someday something anything everything nothing thing
    things someone anyone everyone lot lots bit way ways
    hey hello dear
    time times spend spending spent share shared sharing interest interests common
    together mutual enjoy enjoying enjoyed hobby hobbies activity activities passion
    passions plan plans planning planned talk talks talking talked chat chats chatting
    chatted call calls speak speaking conversation conversations message messages
    messaging text texting communicate communicating communication connect connecting
    connected connection touch reach reaching catch catching check checking meet meeting
    meetup hang hanging hangout
    stay staying keep keeping keeps make making makes made find finding take taking give
    giving try trying work works working want wanting need needing like love think thinking
    thought know knowing feel feeling feelings hope hoping wish help helping support
    supporting supportive show showing look looking come coming going gone
    better best good great nice lovely fun amazing wonderful happy glad close closer
    strong stronger strengthen deepen improve improving build building grow growing
    relationship relationships friendship bond quality regular regularly present
    important meaningful special new next week weekend month day days moment moments
    morning mornings afternoon afternoons evening evenings night nights
    explore exploring discover arrange organise organize set schedule idea ideas
    """.split()
)
_WORD = re.compile(r"[^\W_]+")
# Scripts written without spaces: compared two characters at a time.
_UNSPACED = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]{2,}")
_EMOJI = re.compile(
    "[\U0001f000-\U0001faff\u2600-\u27bf\u2b00-\u2bff]"
    "[\U0001f3fb-\U0001f3ff\ufe0f]*"
    "(?:\u200d[\U0001f000-\U0001faff\u2600-\u27bf][\U0001f3fb-\U0001f3ff\ufe0f]*)*"
)


# ---------------------------------------------------------------------------
# Specific
# ---------------------------------------------------------------------------


def telling_words(text: str, name: str = "") -> set[str]:
    """The words that could only be about these two: not the ones that fit
    anyone, and not the other person's name."""
    skip = _ANYONE | set(_WORD.findall(name.casefold()))
    out = set()
    for word in _WORD.findall(text.casefold()):
        runs = _UNSPACED.findall(word)
        if runs:
            out.update(run[i : i + 2] for run in runs for i in range(len(run) - 1))
        elif word not in skip and (len(word) >= 3 or word.isdigit()):
            out.add(word)
    return out


def words_in(text: str) -> set[str]:
    return set(_WORD.findall(text.casefold()))


def same_word(a: str, b: str) -> bool:
    return _same(a, b)


def _same(a: str, b: str) -> bool:
    """The same word, or two forms of it ("climb", "climbing")."""
    short, long = sorted((a, b), key=len)
    if a == b or len(short) < 4:
        return a == b
    return long.startswith(short) or (len(short) >= 5 and short[:5] == long[:5])


def names_something(text: str, sources: Iterable[str], name: str = "") -> bool:
    """Whether a text names something its sources really mention."""
    said = telling_words(" ".join(sources), name)
    return any(_same(a, b) for a in telling_words(text, name) for b in said)


def sources_for(
    text: str,
    cites: list[str],
    messages: list[dict[str, Any]],
    name: str = "",
    words: Iterable[str] = (),
) -> Optional[list[str]]:
    """The messages a text really rests on: the cited ones, with the nearest
    message that names its subject when none of those does. None when nothing
    at or near them does. `words`: what else it was made from, such as a thing
    to keep in mind."""
    at = {m["message_id"]: n for n, m in enumerate(messages)}
    cited = [at[c] for c in cites if c in at]
    if names_something(text, [*words, *(messages[n]["text"] for n in cited)], name):
        return cites
    near = sorted(
        (abs(n - c), -n)
        for c in cited
        for n in range(max(0, c - NEARBY), min(len(messages), c + NEARBY + 1))
    )
    for _, n in near:
        if names_something(text, [messages[-n]["text"]], name):
            return [*cites, messages[-n]["message_id"]]
    return None


# ---------------------------------------------------------------------------
# Honest
# ---------------------------------------------------------------------------


def made_up_number(text: str, material: Iterable[str]) -> bool:
    """Whether a text gives a number that nothing it was written from has.
    "5pm" for "17:00" is the same number, and "the 8th" isn't "20:00"."""
    known = figures.known(material, moments.today())
    return any(not known.has_number(n, text) for n in figures.numbers(text)) or any(
        day.kind == figures.DATE and not known.has_day(day, text) for day in figures.days(text)
    )


# ---------------------------------------------------------------------------
# In the reader's voice
# ---------------------------------------------------------------------------


def _own(messages: list[dict[str, Any]]) -> list[str]:
    return [" ".join(m["text"].split()) for m in messages if m["from_me"] and m["text"].strip()]


def _openings(messages: list[dict[str, Any]]) -> list[str]:
    """The reader's own messages that opened a conversation, oldest first."""
    out, last = [], None
    for message in messages:
        when = datetime.fromisoformat(message["sent_at"].replace("Z", "+00:00"))
        opens = last is None or (when - last).total_seconds() >= OPENS_AFTER_HOURS * 3600
        if opens and message["from_me"] and message["text"].strip():
            out.append(" ".join(message["text"].split())[:120])
        last = when
    return out


def starts_low(messages: list[dict[str, Any]]) -> bool:
    """Whether the reader mostly begins without a capital here."""
    own = _own(messages)
    return len(own) >= MIN_OWN_MESSAGES and sum(text[0].islower() for text in own) * 2 > len(own)


def voice(messages: list[dict[str, Any]], name: str) -> str:
    """How the reader writes to this person, in lines for the model. Empty
    when they wrote too little to tell."""
    own = _own(messages)
    if len(own) < MIN_OWN_MESSAGES:
        return ""
    lengths = sorted(len(text.split()) for text in own)
    lines = [
        f"How the reader writes to {name}, counted from {len(own)} of their own messages:",
        f"- Length: usually about {round(median(lengths))} words, "
        f"rarely over {lengths[int(len(lengths) * 0.9)]}.",
    ]
    emoji = [found for text in own for found in _EMOJI.findall(text)]
    if emoji:
        with_any = sum(1 for text in own if _EMOJI.search(text))
        common = sorted(set(emoji), key=lambda e: (-emoji.count(e), e))[:4]
        lines.append(f"- Emoji: in {with_any} of {len(own)} messages, mostly {' '.join(common)}")
    else:
        lines.append("- Emoji: never.")
    if name.split():
        first = name.split()[0]
        named = sum(1 for text in own if first.casefold() in _WORD.findall(text.casefold()))
        lines.append(f"- Writes {first}'s name in {named} of {len(own)} messages.")
    if sum(1 for text in own if text[0].islower()) * 2 > len(own):
        lines.append("- Usually starts in lower case.")
    if sum(1 for text in own if text.endswith(".")) * 4 < len(own):
        lines.append("- Rarely ends with a full stop.")
    lines += _marks(own)
    openings = _openings(messages)[-4:]
    if openings:
        said = "; ".join(f'"{text}"' for text in openings)
        lines.append(f"- How they opened recent conversations: {said}")
    return "\n".join(lines)


def _marks(own: list[str]) -> list[str]:
    """What they do with exclamation marks and dashes, for the model."""
    loud = [text for text in own if "!" in text]
    lines = ["- Exclamation marks: never."]
    if loud:
        usual = "!" * _usual_run(own)
        often = f", mostly {usual}" if len(usual) > 1 else ""
        lines = [f"- Exclamation marks: in {len(loud)} of {len(own)} messages{often}."]
    if not any(_DASH.search(text) or _SPACED.search(text) for text in own):
        lines.append("- Dashes: never.")
    return lines


def _usual_run(own: list[str]) -> int:
    """How many exclamation marks they put in a row, as a rule."""
    runs = sorted(len(run) for text in own for run in re.findall("!+", text))
    return min(runs[len(runs) // 2], 4) if runs else 0


def in_voice(draft: str, messages: list[dict[str, Any]]) -> str:
    """The draft without emoji, for someone who never uses any here."""
    own = _own(messages)
    if (
        len(own) < MIN_OWN_MESSAGES
        or not _EMOJI.search(draft)
        or any(_EMOJI.search(text) for text in own)
    ):
        return draft
    plain = re.sub(r"\s+([,.!?])", r"\1", _EMOJI.sub("", draft))
    return " ".join(plain.split()) or draft


_DASH = re.compile(r"\s*[\u2013\u2014]\s*(?![\d\s])")
_SENTENCE_START = re.compile(r"(^|[.!?\u2026]\s+)([^\W\d_][\w'\u2019]*)")


# "St. Pauls", "e.g. this one": no sentence starts there.
_SHORT_FOR = re.compile(
    r"\b(?:[a-z]|\d+|st|dr|mrs?|ms|prof|sr|sra|srta|dra|vs|etc|approx|no|min|mins|hrs?|ave|rd|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec|"
    r"uds?|aprox|env|ca|bzw|inkl|evtl|usw|ggf|mo|di|mi|do|fr|sa|so|\w+str)\.\s+$",
    re.IGNORECASE,
)
# What typing habits may not touch: an address, "P!nk", "Yahoo! for", and a name
# with a capital of its own inside ("iPhone", "McDonald's").
_AS_IT_IS = re.compile(
    r"(?:https?://|www\.)\S*[^\s.,!?;:)]|[\w.!+-]+@[\w-]+(?:\.[\w-]+)+|\w[\w.-]*\.[a-z]{2,}/\S*[^\s.,!?;:)]|\b[^\W\d_]\w*!\w+|"
    r"\b(?:Yahoo|Wham|Jeopardy|Mamma Mia|Moulin Rouge)!(?= [a-z])|"
    r"\b(?:[A-Z]\.){2,}|\b[A-Za-z]['\u2019][A-Z]\w+|"
    r"\b(?:[a-z]{1,2}[A-Z]|[A-Z][a-z]+[A-Z])\w*(?:['\u2019]\w+)?"
)


# "£20 – £30", "Mon – Fri", "[day]–[day]": from one to the other, no pause.
_A_POINT = (
    r"(?:[\u00a3$\u20ac]?\d[\d.,:]*(?:am|pm|h|k|\u20ac)?|\[\w+\]|(?:mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:day)?|"
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
    r"lunes|martes|mi\u00e9rcoles|jueves|viernes|s\u00e1bado|domingo)"
)
_FROM_TO = re.compile(rf"((?<![\w]){_A_POINT})\s*[\u2013\u2014]\s*(?=(?:{_A_POINT}|late|noon|midnight)(?!\w))", re.IGNORECASE)


def _leaving_names(change: Callable[[str], str], draft: str) -> str:
    """The draft, changed everywhere but in _AS_IT_IS."""
    held: list[str] = []

    def hold(found: re.Match[str]) -> str:
        held.append(found[0])
        return chr(0xE000 + len(held) - 1)

    draft = change(_AS_IT_IS.sub(hold, _FROM_TO.sub(r"\1-", draft)))
    return re.sub("[\ue000-\uf8ff]", lambda m: held[ord(m[0]) - 0xE000] if ord(m[0]) - 0xE000 < len(held) else m[0], draft)


def as_typed(draft: str, messages: list[dict[str, Any]], name: str = "", phrase: str = "") -> str:
    """The draft with capitals, dashes, exclamation marks and the last full
    stop as the reader types them to this person. A long dash is left only to
    someone who uses it: hardly anyone does on a phone. `phrase` ("Merry
    Christmas") goes into lower case with the rest, for someone who writes so."""
    return _leaving_names(lambda text: _as_typed(text, messages, name, phrase), draft)


def _as_typed(draft: str, messages: list[dict[str, Any]], name: str, phrase: str) -> str:
    own = _own(messages)
    if not any(_DASH.search(text) for text in own):
        draft = _DASH.sub(", ", draft)
    if len(own) < MIN_OWN_MESSAGES:
        return draft
    loud = sum(1 for text in own if "!" in text)
    if loud * 5 < len(own):
        draft = re.sub(r"(?<=\?)!+", "", draft)
        # One stays: a holiday gets it from people who hardly use it otherwise.
        first = re.search("!+", draft)
        if first:
            draft = draft[: first.start()] + "!" + _quiet(draft[first.end() :])
    if sum(1 for text in own if text[0].islower()) * 2 > len(own):
        if phrase:
            draft = re.sub(re.escape(phrase), phrase.lower(), draft, flags=re.IGNORECASE)
        # Not names, nor "I" for someone who writes it so.
        said = "\n".join(m["text"] for m in messages)
        kept = set(re.findall(r"(?<=[\w,] )[A-Z][\w'\u2019]*", said)) | set(name.split())
        if any(re.search(r"\bI\b", text) for text in own):
            kept |= set(re.findall(r"\bI(?:['\u2019]\w+)?\b", draft))
        draft = _SENTENCE_START.sub(
            lambda found: found[0]
            if re.split("['\u2019]", found[2])[0] in kept or found[2] in kept
            or (found[2].isupper() and len(found[2]) > 1)
            or _SHORT_FOR.search(found.string[: found.start(2)])
            else found[1] + found[2].lower(),
            draft,
        )
    if sum(1 for text in own if text.endswith(".")) * 4 < len(own):
        draft = re.sub(r"(?<!\.)\.$", "", draft)
    return draft


def _quiet(draft: str) -> str:
    """The draft without exclamation marks, nor the "¡" that opens for one."""
    draft = re.sub(r"\u00a1(?=[^!]*!)", "", draft)
    # "What!?" and "wow!, ok" have a mark that stays.
    return re.sub(r"\s*!+", ".", re.sub(r"!+(?=[?.,;:\u2026)])", "", draft))


# "Mon–Fri" is no pause.
_RANGE = re.compile(r"(?<=\w)\u2013(?=\w)")
# A hyphen with room around it does for a dash: "yes - see you there".
_SPACED = re.compile(r"(?<=[^\W\d]) - (?=[^\W\d])")
_AFTER_A_STOP = re.compile(r"(?<=[.!?,;:])\s*[\u2013\u2014]\s*")
# "i" for "I", which other languages have as a word of its own.
_LONE_I = r"(?:['\u2019]?(?:m|ll|ve|d)\b| (?:am|have|will|can|was|think|know|love|need|want|got|just|did|do|don|had|hope|should|could|would)\b)"


# "Part I will", "World War I was".
_NUMBERED = re.compile(r"(?:\b(?i:part|war|act|chapter|volume|phase|stage|level|type|grade|book)|(?<=[a-z] )[A-Z][a-z]+) $")
# Nobody types these as loud as good news.
_SOLEMN = re.compile(r"\b(?:sorry|thinking of you|here if you|(?:he|she|they)(?:'?s|'?re| is| are) (?:really )?gone|loss|rest in peace|rip|condolences|funeral|passed away|apolog\w*|forgive|lo siento|perd[o\u00f3]n\w*|desculp\w*|d[e\u00e9]sol\w*)\b", re.IGNORECASE)


def as_written(draft: str, messages: list[dict[str, Any]], name: str = "") -> str:
    """An everyday draft with its emoji, capitals, dashes, exclamation marks and
    last full stop as the reader types them to this person: as_typed(), and what
    a holiday greeting doesn't need. Only from their messages to this person."""
    draft = in_voice(draft, messages)
    return _leaving_names(lambda text: _as_written(text, messages, name), draft)


def _as_written(draft: str, messages: list[dict[str, Any]], name: str) -> str:
    own = _own(messages)
    draft = _AFTER_A_STOP.sub(" ", draft)
    if not any(_RANGE.search(text) for text in own):
        draft = _RANGE.sub("-", draft)
    if any(_SPACED.search(text) for text in own):
        if not any(_DASH.search(text) for text in own):
            draft = _DASH.sub(" - ", draft)
    elif own:
        # "Paris - London" stays.
        draft = _SPACED.sub(
            lambda found: found[0]
            if re.search(r"\b[A-Z]\w+$", draft[: found.start()]) and re.match(r"(?!I\b)[A-Z]", draft[found.end() :])
            else ", ",
            draft,
        )
    if len(own) < MIN_OWN_MESSAGES:
        return _as_typed(draft, messages, name, "")
    draft = _as_loud(draft, own)
    draft = _as_typed(draft, messages, name, "")
    said, starts_low = "\n".join(own), sum(text[0].islower() for text in own) * 2 > len(own)
    english = re.search(rf"\bI{_LONE_I}|\b(?:can|shall|should|do|did|am|will|if|when|and) I\b", draft)
    if english and (starts_low or re.search(rf"\bi{_LONE_I}", said)) and not re.search(r"\bI\b", said):
        draft = re.sub(
            r"\bI\b(?!\.)",
            lambda found: "I" if _NUMBERED.search(found.string[: found.start()]) else "i",
            draft,
        )
    letters = [text for text in own if text[0].isalpha()]
    if letters and sum(text[0].isupper() for text in letters) * 5 >= len(letters) * 4:
        draft = _SENTENCE_START.sub(
            lambda found: found[0]
            if _SHORT_FOR.search(found.string[: found.start(2)])
            or re.fullmatch("x+", found[2])
            or found[1].startswith("\u2026")
            or found.string[: found.start() + 1].endswith("..")
            else found[1] + found[2][0].upper() + found[2][1:],
            draft,
        )
    return draft


def _as_loud(draft: str, own: list[str]) -> str:
    """The draft with its exclamation marks as they put them: as many in a row,
    and in no more places of one message. Never loud where it is sorry."""
    run = _usual_run(own)
    if not run:
        return _quiet(re.sub(r"(?<=\?)!+", "", draft))
    if not any("\u00a1" in text for text in own):
        draft = re.sub(r"\u00a1(?=[^!]*!)", "", draft)
    places = sorted(len(re.findall(r"!+", text)) for text in own if "!" in text)
    left = 0 if _SOLEMN.search(draft) else places[len(places) // 2]

    def put(found: re.Match[str]) -> str:
        nonlocal left
        left -= 1
        return "!" * run if left >= 0 else "!"

    return re.sub(r"(?<!\?)!+(?!\?)", put, draft)
