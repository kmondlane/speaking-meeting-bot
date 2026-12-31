"""Whether a message wishes someone well for a holiday, by its words alone.

Ways people say it, in the languages people here write in, looked for in
memory: no model is asked and nothing is kept. Talking about a holiday isn't
wishing one ("did you have a good Christmas?"), and where the words could be
either, this says no: a greeting it misses is one tap to mark on the holiday's
page (core/occasions.py), while one it makes up hides someone who was never
wished.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# Lines WhatsApp quotes, as Diadi's own replies carry them (withQuote in
# web/src/components/write/reply.tsx): somebody else's words.
_QUOTED = re.compile(r"^[^\S\n]*>.*$", re.MULTILINE)
_LONG = re.compile(r"(.)\1{2,}")
_SENTENCE = re.compile(r"([^.,;:!?\n]+)([.,;:!?\n]*)")

_NICE = (
    r"(?:(?:a|an|the|your|very|really|truly|most|lovely|great|good|nice|wonderful|merry|happy|"
    r"beautiful|amazing|awesome|best|fantastic|fab|fabulous|brilliant|blessed|peaceful|"
    r"relaxing|restful|cosy|cozy|magical|special|fun|joyful|jolly|safe|perfect|and) ){1,6}"
)
# What makes the holiday's name part of something else ("a great Christmas
# tree"), or the sentence about it ("so happy Christmas is here").
_NOT_THE_DAY = re.compile(
    r"^ (?:trees?|gifts?|presents?|part(?:y|ies)|dinner|lunch|breakfast|meal|shopping|plans?|"
    r"planned|leftovers|cards?|lights?|jumpers?|sweaters?|movies?|films?|songs?|music|playlist|"
    r"cookies|cake|break|holidays? plans|markets?|play|show|do|bonus|list|resolutions?|is|was|"
    r"isnt|wasnt|are|has|finally|comes|came|starts|started|off|to me|pudding|chocolates?|"
    r"concert|surprise|story|idea)\b"
)
# "Have a great Christmas" is a wish; with one of these before it, it tells or
# asks ("we always have", "did the kids have").
_TELLS = re.compile(
    r"\b(?:i|we|you|u|they|he|she|it|who|did|didnt|do|dont|does|doesnt|to|will|wont|ill|well|"
    r"always|never|can|cant|could|would|used|kids|everyone|people)\b"
)
_JOINS = re.compile(r"\b(?:and|please|pls|plz|x|xx|love|soon|now|then|so) $")
# "I'm so happy | Christmas is here", and saying it to somebody else.
_FEELS = re.compile(r"\b(?:so|really|super|not|too|im|am|are|is|was|were|be|feel|make|makes|made) $")
_REPORTS = re.compile(
    r"\b(?:said|says|saying|wished|told|did|didnt|havent|hasnt|should|shouldnt|dont|never|"
    r"wouldnt|who|whether|tell(?! you\b)|wish (?:him|her|them|your|my|the))\b|"
    r"(?:^|\b(?:please|pls) )say $|\b(?:not a|not a very|much of a) $"
)
# "Sorry I didn't write, but merry Christmas".
_ANYWAY = re.compile(r"\b(?:but|so|anyway) $")


@dataclass(frozen=True)
class Greeting:
    """How one holiday is wished."""

    said: re.Pattern[str]
    have: re.Pattern[str]
    hope: re.Pattern[str]
    elsewhere: re.Pattern[str]


def _greeting(said: str, day: str, elsewhere: str) -> Greeting:
    return Greeting(
        said=re.compile(rf"\b(?:{said})\b"),
        have=re.compile(rf"\b(?:have {_NICE}|enjoy (?:your |the )?){day}\b"),
        hope=re.compile(
            rf"\b(?:hope (?!i |we |my )\w+(?: \w+){{0,5}} (?:had|having|have|has) {_NICE}{day}|"
            rf"hope (?!i |we |my )\w+(?: \w+){{0,3}} (?:enjoy|enjoyed|enjoying) (?:your |the )?{day}|"
            rf"hope your {day}|hope {day} (?:was|went|is|treated|treats)|"
            rf"(?:wish(?:ing)? (?:you|u|yall)|wishing your)(?: \w+){{0,6}} {_NICE}{day})\b"
        ),
        elsewhere=re.compile(elsewhere),
    )


_XMAS = r"(?:christmas+|xmas+|x mas|chrimbo|crimbo|chrissy|noel)"
CHRISTMAS = _greeting(
    said=(
        rf"(?:mer+y+|hap+y+|blessed|jolly) ?(?:(?:little|belated|early|very|white) )?{_XMAS}|"
        r"(?:mer+y+|hap+y+) (?:(?:belated|early) )?(?:holidays?|hols)|mer+y+ everything|"
        r"seasons greetings|compliments of the season"
    ),
    day=_XMAS,
    elsewhere=(
        r"\b(?:feliz navidad|felices fiestas|feliz natal|boas festas|joyeux noel|"
        r"joyeuses fetes|bonnes fetes|buon natale|buone feste|"
        r"(?:frohe|schone|frohliche) weihnachten|frohes fest|vrolijk kerst(?:feest)?|"
        r"(?:fijne|prettige) kerst(?:dagen)?|geseende kersfees|god jul|"
        r"(?:gledelig|glædelig) jul|hyvaa joulua|weso[lł]ych swiat|krismasi njema|"
        r"selamat (?:hari )?natal|maligayang pasko|nollaig shona|nadolig llawen|"
        r"mele kalikimaka|bon nadal|craciun fericit|с рождеством|καλα χριστουγεννα)\b|"
        r"メリークリスマス|圣诞快乐|聖誕快樂|聖誕節快樂|메리 ?크리스마스"
    ),
)
NEW_YEAR = _greeting(
    said=r"hap+y+ (?:(?:belated|early) )?(?:new years?|ny|nye|20\d\d)|hny",
    day=r"(?:new years?(?: eve)?|start to (?:the|your) (?:new )?year)",
    elsewhere=(
        r"\b(?:feliz ano(?: nuevo| novo)?|prospero ano|bonne annee|buon anno|felice anno|"
        r"(?:frohes|gutes) neues|guten rutsch|gelukkig nieuwjaar|gelukkige nuwejaar|"
        r"godt nytt ar|gott nytt ar|godt nytar|szczesliwego nowego|heri ya mwaka|"
        r"selamat tahun baru|manigong bagong|с новым годом|καλη χρονια)\b|"
        # In _plain's form, で is て.
        r"新年快乐|新年快樂|(?:あ|明)けましておめてと|새해 ?복"
    ),
)

# An answer to someone's greeting that gives it back without naming it.
_RETURNED = re.compile(
    r"(?<!love )(?<!loves )(?<!miss )(?<!see )(?<!hate )(?<!hug )(?<!thank )(?<!are )"
    r"(?<!from )(?<!seeing )(?<!missing )"
    r"\b(?:you|u|ya|yours|yourself|yourselves|(?:you|u) and (?:the|your) family) "
    r"(?:too|2|as well|also$)|"
    r"\b(?:(?:same|and|likewise) to (?:you|u|yours|your)|back at (?:you|u|ya)|right back at|"
    r"likewise|igualmente|(?:a|para) ti tambien|tambien para ti|(?:para )?voce tambem|"
    r"(?:anche|e) a (?:te|voi)|altrettanto|gleichfalls|ebenfalls|ebenso|(?:dir|euch) auch|"
    r"pareillement|(?:toi|vous) aussi|jy ook|jij ook)\b"
)
# "Thanks, and you!", but not "I'm well, and you?".
_AND_YOU = re.compile(
    r"^(?:(?:thanks|thank you|thankyou|thx|ty|cheers|aw|aww)(?: \w+)? )?and (?:you|u)"
    r"(?: all| both| guys| lot| x+)*$"
)


def _plain(text: str, stretched: str) -> list[tuple[str, bool]]:
    """The sentences in one form, each with whether it's a question: lower
    case, no accents, emoji or punctuation ("Merry 🎄 Chrístmas!!" is "merry
    christmas"), and stretched letters ("Merryyyy") as `stretched` says."""
    text = _QUOTED.sub("\n", text).casefold()
    text = "".join(
        c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)
    )
    text = unicodedata.normalize("NFC", re.sub(r"['\u2019`]", "", text))
    out = []
    for words, end in _SENTENCE.findall(text):
        words = " ".join(_LONG.sub(stretched, re.sub(r"[\W_]+", " ", words)).split())
        if words:
            out.append((words, "?" in end))
    return out


def _forms(text: str) -> list[list[tuple[str, bool]]]:
    """Stretched letters may stand for one ("Merryyyy") or two ("tooo")."""
    forms = [_plain(text, r"\1")]
    return [*forms, _plain(text, r"\1\1")] if _LONG.search(text) else forms


def _wishes(words: str, asks: bool, greeting: Greeting) -> bool:
    if greeting.elsewhere.search(words):
        return True
    for found in greeting.said.finditer(words):
        before = words[: found.start()]
        if (
            not _NOT_THE_DAY.match(words[found.end() :])
            and not (found.group().startswith("hap") and _FEELS.search(before))
            and (_ANYWAY.search(before) or not _REPORTS.search(before))
        ):
            return True
    if asks:
        return False
    for found in greeting.hope.finditer(words):
        after = words[found.end() :]
        # "Hope your Christmas was lovely" goes on about the day itself.
        if re.match(r" (?:is|was|has)\b", after) or not _NOT_THE_DAY.match(after):
            return True
    for found in greeting.have.finditer(words):
        before = words[: found.start()]
        if not _NOT_THE_DAY.match(words[found.end() :]) and (
            not _TELLS.search(before) or _JOINS.search(before)
        ):
            return True
    return False


def says(text: str, greeting: Greeting) -> bool:
    """Whether a message gives this greeting."""
    return any(
        _wishes(words, asks, greeting) for form in _forms(text) for words, asks in form
    )


def returns(text: str) -> bool:
    """Whether a message, right after a greeting, gives it back ("you too!")."""
    return any(
        not asks and (_RETURNED.search(words) or _AND_YOU.match(words))
        for form in _forms(text)
        for words, asks in form
    )


def elsewhere(text: str, greeting: Greeting) -> str:
    """The greeting as given in another language, in plain letters ("feliz
    navidad"), or nothing."""
    for form in _forms(text):
        for words, _ in form:
            found = greeting.elsewhere.search(words)
            if found:
                return found.group()
    return ""


def without_elsewhere(text: str, greeting: Greeting) -> str:
    """The text without the words of such a greeting."""
    said = set(elsewhere(text, greeting).split())
    if not said:
        return text
    return re.sub(
        r"[^\W\d_]+",
        lambda word: " " if {w for w, _ in _plain(word.group(), r"\1")} & said else word.group(),
        text,
    )
