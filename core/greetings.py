"""Whether a message wishes someone well for a holiday, by its words alone.

A list of ways people say it, in the languages people here write in, read in
memory: no model is asked and nothing is kept. A greeting it misses can be
marked by hand on the holiday's page (core/occasions.py), and one it gets
wrong can be taken back there.
"""

from __future__ import annotations

import re
import unicodedata

# Lines WhatsApp quotes, as Diadi's own replies carry them (withQuote in
# web/src/components/write/reply.tsx): somebody else's words.
_QUOTED = re.compile(r"^\s*>.*$", re.MULTILINE)
_LONG = re.compile(r"(.)\1{2,}")

_NICE = (
    r"(?:(?:a|an|the|very|really|lovely|great|good|nice|wonderful|merry|happy|beautiful|"
    r"amazing|fantastic|fab|brilliant|blessed|peaceful|relaxing|restful|cosy|cozy|magical|"
    r"fun|joyful|jolly|special|and) ){1,5}"
)


def _wishes(day: str) -> str:
    """"Have a lovely ...", "hope you had a great ...", "enjoy your ..."; not
    "did you have a good ...?" nor "I had a great ..."."""
    return (
        rf"(?<!did you )(?<!do you )(?<!did u )have {_NICE}{day}|"
        rf"hope (?:youre|youve|you|u|ya|yall|your family|everyone)(?: \w+){{0,3}} (?:had|having|have|has) {_NICE}{day}|"
        rf"hope your {day}|"
        rf"wish(?:ing)? (?:you|u|yall)(?: \w+){{0,4}} {_NICE}{day}|"
        rf"enjoy (?:your |the )?{day}"
    )


_XMAS = r"(?:christmas|xmas|x mas|chrimbo|crimbo|chrissy|noel)"
CHRISTMAS = re.compile(
    r"\b(?:"
    rf"(?:mer+y|happy|blessed|jolly) ?(?:(?:little|belated|early|very|white) )?{_XMAS}|"
    r"(?:mer+y|happy) (?:(?:belated|early) )?(?:holidays|hols|everything)|"
    r"seasons greetings|compliments of the season|"
    rf"{_wishes(_XMAS)}|"
    r"feliz navidad|felices fiestas|feliz natal|boas festas|joyeux noel|joyeuses fetes|"
    r"bonnes fetes|buon natale|buone feste|(?:frohe|schone|frohliche) weihnachten|"
    r"frohes fest|vrolijk kerst(?:feest)?|(?:fijne|prettige) kerst(?:dagen)?|"
    r"geseende kersfees|god jul|gladelig jul|glædelig jul|hyvaa joulua|"
    r"weso[lł]ych swiat|krismasi njema|selamat (?:hari )?natal|maligayang pasko|"
    r"nollaig shona|nadolig llawen|mele kalikimaka|bon nadal|craciun fericit|"
    r"с рождеством|καλα χριστουγεννα"
    r")\b|メリークリスマス|圣诞快乐|聖誕快樂|聖誕節快樂|메리 ?크리스마스"
)

_NEW_YEAR = r"(?:new years?|ny|20\d\d)"
NEW_YEAR = re.compile(
    r"\b(?:"
    rf"happy (?:(?:belated|early) )?{_NEW_YEAR}|"
    rf"{_wishes(r'(?:new years?(?: eve)?|start to (?:the|your) (?:new )?year)')}|"
    r"feliz ano(?: nuevo| novo)?|prospero ano|bonne annee|buon anno|felice anno|"
    r"(?:frohes|gutes) neues|guten rutsch|gelukkig nieuwjaar|gelukkige nuwejaar|"
    r"godt nytt ar|gott nytt ar|godt nytar|szczesliwego nowego|heri ya mwaka|"
    r"selamat tahun baru|manigong bagong|с новым годом|καλη χρονια"
    r")\b|新年快乐|新年快樂|あけましておめでと|明けましておめでと|새해 ?복"
)

# An answer to someone's greeting that gives it back without naming it.
_RETURNED = re.compile(
    r"\b(?:(?:you|u|ya|yours|yourself|yourselves|family) (?:too|2|as well|also)|"
    r"(?:same|and|likewise) to (?:you|u|yours|your)|back at (?:you|u|ya)|right back at|"
    r"likewise|igualmente|a ti tambien|tambien para ti|anche a te|altrettanto|"
    r"gleichfalls|ebenso|pareillement|a toi aussi|jy ook|jij ook)\b"
)


def _plain(text: str) -> str:
    """The words, in one form: lower case, no accents, emoji or punctuation
    ("Merry 🎄 Chrístmas!!" is "merry christmas ."), and stretched letters
    ("Merryyyy") as one."""
    text = _QUOTED.sub(" ", text).casefold()
    text = "".join(
        c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)
    )
    text = unicodedata.normalize("NFC", re.sub(r"['\u2019`]", "", text))
    # A full stop stays: "so happy. Holidays start today" is no greeting.
    text = re.sub(r"[.!?]+", " . ", text)
    text = re.sub(r"[^\w.]+|_+", " ", text)
    return " ".join(_LONG.sub(r"\1", text).split())


def says(text: str, pattern: re.Pattern[str]) -> bool:
    """Whether a message gives this greeting."""
    return bool(pattern.search(_plain(text)))


def returns(text: str) -> bool:
    """Whether a message, right after a greeting, gives it back ("you too!")."""
    return bool(_RETURNED.search(_plain(text)))
