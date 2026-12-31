"""What Diadi writes about someone speaks to them: "You promised to call Ana".

Its prompts call them "the reader", and a model sometimes says so back. What
is shown goes through said(), when it is made and when it is read back from
what was kept. Never a message to send, nor a quote, nor what stands between
quotation marks in it: names_reader() tells a message that has the word in it.
"""

from __future__ import annotations

import re
from typing import Any

# Kept as they are: what someone wrote or would send, and what isn't read.
_AS_THEY_ARE = frozenset(
    "id cites around kind draft opener quote said date until uses reply_to says_done shown_by read_until read_by tag".split()
)
_READER = re.compile(r"\bthe reader(?:['\u2019]s)?\b", re.IGNORECASE)
_THEIRS = re.compile(r"\b(the) reader(['\u2019])s\b", re.IGNORECASE)
# Where it does something, and isn't who something is done to.
_WHO = re.compile(
    r"(?P<before>^|[.!?:;,\u2026(\u2013\u2014-]\s*|\b(?:and|but|or|nor|than|that|because|so|when|whenever|if|while|as|since|where|after|before|"
    r"whether|until|once|though|although|which|what|how|why|who|then|also|now|thinks?|says?|said|knows?|feels?|hopes?|believes?|did|does|has|is|was|will|would|could|can)\s+)"
    r"(?P<the>the) reader(?P<between>(?:\s+(?:still|also|just|now|then|never|always|often|usually|sometimes|once|recently|already|"
    r"only|really|even|later|both|either|not))*)(?P<verb>\s+[a-z]+(?:['\u2019][a-z]+)?)?",
    re.IGNORECASE,
)
# "The reader's been", "the reader's not": no belonging.
_HAS = re.compile(r"\b(the) reader(['\u2019])s(?=\s+(?:been|got|gone|done|had|made|said|asked|promised)\b)", re.IGNORECASE)
_IS = re.compile(r"\b(the) reader(['\u2019])s(?=\s+(?:not|going|still|always|planning|looking|waiting|trying|hoping|happy|sorry)\b)", re.IGNORECASE)
# What someone said, as they said it.
_QUOTED = re.compile(r"(\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d)")
# "Ana lent you the reader": a thing of that name.
_A_THING = re.compile(r"\byou the reader\b", re.IGNORECASE)
# The label alone ("Reader promised"), as the messages are shown to a model.
_LABEL = re.compile(r"(?:^|(?<=[.!?] ))Reader(?!['\u2019]s Digest)(?=['\u2019]s? |\s+[a-z])")
_IRREGULAR = {
    "is": "are", "was": "were", "has": "have", "does": "do", "goes": "go", "isn't": "aren't", "wasn't": "weren't",
    "hasn't": "haven't", "doesn't": "don't",
}
# End in an "s" and are no verbs, or are the same either way.
_NO_VERBS = frozenset(
    "this his its as us yes less perhaps besides unless always sometimes afterwards thus is was has does goes days weeks "
    "months years hours times things plans towards needless across focus discuss miss pass guess express address process "
    "stress press dress kiss bless".split()
)
# "You said they would": the same person.
_THEY = re.compile(
    r"\b((?:you|You) (?:(?:promised|agreed|offered|said|think|thought|hoped|hope|told \w+|asked \w+ if|asked if)(?: that)?)) (they)(?:(['\u2019])(d|ll|re|ve))?\b"
)


def _verb(word: str) -> str:
    low = word.casefold().replace("\u2019", "'")
    if low in _IRREGULAR:
        return _IRREGULAR[low]
    if low in _NO_VERBS or not low.endswith("s") or len(low) < 4 or low.endswith("ss"):
        return word
    if low.endswith("ies"):
        return word[:-3] + "y"
    if re.search(r"(?:ch|sh|ss|x|zz)es$", low):
        return word[:-2]
    return word[:-1]


def _you(the: str, starts: bool) -> str:
    return "You" if starts or the[0].isupper() else "you"


def said(text: str) -> str:
    """A text of Diadi's own, said to the person it is for."""
    if "reader" not in text.casefold():
        return text
    parts = _QUOTED.split(text)
    return "".join(part if n % 2 else _said(part, first=not n) for n, part in enumerate(parts))


def _said(text: str, first: bool) -> str:
    """The same for what stands between two quotes. `first`: the text starts with it."""
    if first:
        text = _LABEL.sub("The reader", text)
    if not _READER.search(text) or _A_THING.search(text):
        return text

    def starts(at: int) -> bool:
        return (first and not text[:at].strip()) or text[:at].rstrip().endswith((".", "!", "?", "\u2026"))

    def does(found: re.Match[str]) -> str:
        verb = found["verb"] or ""
        word = verb.strip()
        # "Did the reader promise", "what the reader has": as it is after "did".
        return found["before"] + _you(found["the"], starts(found.start("the"))) + found["between"] + (
            verb.replace(word, _verb(word)) if word else ""
        )

    for shape, end in ((_HAS, "ve"), (_IS, "re")):
        text = shape.sub(lambda m, end=end: _you(m[1], False) + m[2] + end, text)
    text = _THEIRS.sub(lambda m: ("Y" if m[1][0].isupper() else "y") + "our", text)
    text = _WHO.sub(does, text)
    text = re.sub(r"\b(the) reader\b", lambda m: _you(m[1], False), text, flags=re.IGNORECASE)

    def same_one(found: re.Match[str]) -> str:
        return f"{found[1]} you" + (f"{found[3]}{found[4]}" if found[4] else "")

    return _THEY.sub(same_one, text)


def names_reader(text: Any) -> bool:
    """Whether a message to send speaks of "the reader"."""
    return isinstance(text, str) and bool(_READER.search(text))


def whole(value: Any) -> Any:
    """Everything in a read of a chat, said to the person it is for, without
    the suggested messages that speak of "the reader"."""
    if isinstance(value, str):
        return said(value)
    if isinstance(value, list):
        return [whole(v) for v in value if not (isinstance(v, dict) and names_reader(v.get("draft")))]
    if isinstance(value, dict):
        return {k: v if k in _AS_THEY_ARE else whole(v) for k, v in value.items()}
    return value
