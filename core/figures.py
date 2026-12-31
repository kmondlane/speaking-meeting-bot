"""The days, times and numbers a text names, in the seven languages Diadi's
checks cover (English, Spanish, Portuguese, French, German, Italian, Dutch).

A message Diadi writes may name only a day, a time or a number that the chat
or the reader gave (core/claims.py). The same digits aren't the same thing:
"the 8th" isn't in a chat because someone wrote "8 people" or "20:00". So each
is read as what it is, a day of the month, a time or a count, and a day is
worked out from when it was said: "tomorrow", written yesterday, is today.

What isn't read: days written as words ("the eighth"), "half six", and times
of day without a number ("at noon").
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Iterable, Optional

TODAY, TONIGHT, YESTERDAY, TOMORROW, AFTER = "today", "tonight", "yesterday", "tomorrow", "after"
WEEKEND, WEEKDAY, MONTH, DATE = "weekend", "weekday", "month", "date"
_AWAY = {TODAY: 0, TONIGHT: 0, YESTERDAY: -1, TOMORROW: 1, AFTER: 2}


def folded(text: str) -> str:
    """Lower case, without accents and with plain apostrophes, letter for
    letter, so that a place in it is the same place in the text."""
    if text.isascii():
        return text.lower()
    out = []
    for char in text:
        first = unicodedata.normalize("NFD", char.lower())[:1]
        out.append("'" if char in "\u2019\u2018" else first or char)
    return "".join(out)


@dataclass(frozen=True)
class Day:
    """A day a text names: what kind, which one, and where in the text."""

    kind: str
    which: Optional[tuple[int, ...]]
    start: int
    end: int


@dataclass(frozen=True)
class Number:
    """A number in a text. `clock`: a time, with its minutes."""

    value: int
    start: int
    end: int
    clock: bool = False
    minutes: int = 0
    money: bool = False


# ---------------------------------------------------------------------------
# Days
# ---------------------------------------------------------------------------

_FEIRA = (
    # "Segunda" is also "second": a day where nothing it could count follows.
    r"(?:(?<=\bna )|(?<=\bate )|(?<=[a-z][a-z][a-z]o de )|(?<=\bnesta )|(?<=\bdesta )|(?<=\bessa )){0}(?![- ]feira| (?:mao|classe|categoria|vez|opcao|parte|fase|"
    r"rodada|aula|casa|semana|reuniao|viagem|feira))|"
    r"(?<!\bla )(?<!\buna )\b{0}(?:[- ]feira|(?=\s*(?:[,.!?;:)]|$|as \d|a noite|a tarde|de manha|que vem|"
    r"ou|e (?:terca|quarta|quinta|sexta|sabado)|mesmo|eu|voce|te|ta|pode|da|serve|funciona)))"
)
_WEEKDAYS = (
    r"mondays?|lunes|lundis?|montags?|lunedi|maandag|" + _FEIRA.format("segunda"),
    r"tuesdays?|tues|martes|mardis?|dienstags?|martedi|dinsdag|" + _FEIRA.format("terca"),
    r"wednesdays?|weds|miercoles|mercredis?|mittwochs?|mercoledi|woensdag|" + _FEIRA.format("quarta"),
    r"thursdays?|thurs?|jueves|jeudis?|donnerstags?|giovedi|donderdag|" + _FEIRA.format("quinta"),
    r"fridays?|viernes|vendredis?|freitags?|venerdi|vrijdag|" + _FEIRA.format("sexta"),
    r"saturdays?|sabados?|samedis?|samstags?|sonnabends?|sabato|zaterdag",
    r"sundays?|domingos?|dimanches?|sonntags?|domenica|zondag",
)
# Months whose name is also a word or a name in one of the languages ("may",
# "mars", "marco", "mai") count only beside a number or after "in".
_MONTHS = (
    r"january|enero|janeiro|janvier|januar|gennaio|januari",
    r"february|febrero|fevereiro|fevrier|februar|febbraio|februari",
    r"marzo|marz|maart",
    r"april|abril|avril|aprile",
    r"mayo|maio|maggio",
    r"june|junio|junho|juin|juni|giugno",
    r"july|julio|julho|juillet|juli|luglio",
    r"august|agosto|aout|augustus",
    r"september|septiembre|setembro|septembre|settembre",
    r"october|octubre|outubro|octobre|oktober|ottobre",
    r"november|noviembre|novembro|novembre",
    r"december|diciembre|dezembro|decembre|dezember|dicembre",
)
_SHORT_MONTHS = [*"jan feb mar apr may jun jul aug sep oct nov dec".split()]
_SHORT_MONTHS[2], _SHORT_MONTHS[4] = "march|marco|mars|mar", "may|mai|mei"
_EACH_MONTH = [f"(?:{long}|{short})" for long, short in zip(_MONTHS, _SHORT_MONTHS, strict=True)]
_ANY_MONTH = "|".join(_EACH_MONTH)
_SAID = "|".join(
    (
        rf"(?P<{AFTER}>(?:the )?day after tomorrow|pasado manana|depois de amanha|apres[- ]demain|"
        r"ubermorgen|dopodomani|overmorgen)",
        rf"(?P<{TONIGHT}>tonight|tonite|2nite|this evening|esta noche|hoje a noite|(?:hoje|esta) noite|"
        r"ce soir|heute abend|stasera|stanotte|vanavond|vannacht)",
        rf"(?P<{TODAY}>today|this (?:morning|afternoon)|hoy|esta (?:manana|tarde)|hoje|aujourd'hui|"
        r"ce matin|cet apres[- ]midi|heute(?: (?:morgen|fruh|mittag|nachmittag))?|oggi|stamattina|"
        r"vandaag|vanochtend|vanmorgen|vanmiddag)",
        rf"(?P<{YESTERDAY}>yesterday|last night|ayer|anoche|ontem|hier soir|gestern|ieri|gisteren|gisteravond)",
        rf"(?P<{TOMORROW}>tomorrow|tmrw|tmr|tomoz|2moro|amanha|demain|domani|"
        # Also "morning" in Spanish, German and Dutch.
        r"(?<!\bla )(?<!\blas )(?<!\besta )(?<!\buna )(?<!\bcada )(?<!\bbuena )manana|"
        r"(?<!guten )(?<!\bam )(?<!jeden )(?<!diesen )(?<!goede )(?<!goeie )(?<!elke )(?<!\bde )(?<!'s )"
        r"morgen(?:ochtend|middag|avond)?)",
        rf"(?P<{WEEKEND}>weekend|wknd|week-end|fin(?:es)? de semana|(?:(?<=\bel )|(?<=\beste )|(?<=\bbuen )|(?<=\bdel )|(?<=\bal ))finde|fi(?:m|ns)[- ]de[- ]semana|"
        r"wochenende|fine settimana|weekeinde)",
        *(rf"(?P<d{n}>{names})" for n, names in enumerate(_WEEKDAYS)),
        *(rf"(?P<m{n}>{names})" for n, names in enumerate(_MONTHS)),
        *(rf"(?P<n{n}>(?<=\bin )(?:{_SHORT_MONTHS[n]})|(?<=\ben )mars|(?<=\ben )mai|(?<=\bim )mai)" for n in (2, 4)),
    )
)
_NAMED = re.compile(rf"(?<![\w])(?:{_SAID})(?![\w])")
# "Sat works", "te va el vie?". "Sat" and "sun" are words too, so only where a
# day would stand.
_SHORT_DAYS = {
    name: n
    for n, names in enumerate(
        ("mon lun", "tue tues", "wed mie", "thu jue", "fri vie", "sat sab", "sun dom")
    )
    for name in names.split()
}
_SHORT_DAY_STANDS = re.compile(
    rf"(?:^|[.!?,\n][^\S\n]*|\b(?:on|this|next|or|and|until|till|el|este|proximo|o|ou|y|e|na|no|for|about|how about) )"
    rf"(?P<day>{'|'.join(_SHORT_DAYS)})\b(?=\s*(?:[?!.,;)]|$|at \d|or |and |works?\b|night|morning|afternoon|eve|\d))"
)
_SHORT_DAY_NAMED = re.compile(
    r"(?:(?<=\bon )|(?<=\bnext )|(?<=\bhow about )|(?<=\bwhat about )|(?<=\buntil )|(?<=\btill )|(?<=\btil )|(?<=\byou )|(?<=\bor ))"
    r"(?P<day>mon|tue|wed|thu|fri|sat|sun)\b(?=\s*(?:[?!.,;)]|$|at |or |and |then|night|morning|afternoon|eve))"
)
# "20 February", "February 20", "el 8 de enero", "8. Januar", "le 1er mars".
_DATE = re.compile(
    rf"\b(?P<a>\d{{1,2}})(?:st|nd|rd|th|er|e|\.|º|°)?(?: of| de| d')? ?(?:{_ANY_MONTH})\b"
    rf"|\b(?:{_ANY_MONTH}),? (?:the )?(?P<b>\d{{1,2}})(?:st|nd|rd|th)?\b(?!:)"
    # "8/1" is day first for most of the world and month first for the rest.
    # "24/7" is always.
    r"|\b(?!24/7\b)(?P<c>\d{1,2})[/](?P<c2>\d{1,2})(?:/\d{2,4})?\b"
    # "the 8th", but not "the 1st one" or "my 2nd coffee".
    r"|\b(?P<d>\d{1,2})(?:st|nd|rd|th)\b(?=\s*(?:[^\w\s]|$|at|if|or|and|for|works?|is|then|instead|"
    r"we|i|you|from|until|onwards|in|to|with|though|still|suits?|sounds?|would|could)(?![\w]))"
    # "el 8", "dia 8", "le 8", "am 8.", "il 8", "de 8e".
    r"|\bdia (?P<f>\d{1,2})\b(?!:)"
    r"|\b(?:el|il|le|l'|am|zum|bis|den|vom|op|(?<!\d )de(?! \d{1,2} (?:a|as|ate) \d))\s?(?P<e>\d{1,2})(?:er|e|\.|o)?"
    r"(?=\s*(?:[^\w\s%$€£/]|$|(?:a las|as|a|alle|um|om|si|se|ob|ou|o|y|e|et|und|oder|en|of|me|te|nos|"
    r"va|passt|geht|esta|ist|is|para|pour|por|kan|de manha|de tarde|de noche|matin|soir|abends)(?![\w%])))"
)


# What may be a day of the month in what someone wrote ("il 6 suoniamo"), where
# taking a count for one does no harm.
_MAYBE_DATE = re.compile(
    r"\b(?:the|el|dia|il|le|am|zum|den|vom|op|de|on) (?P<e>\d{1,2})(?:st|nd|rd|th|er|e|\.)?(?![\w:%/])|\b(?P<d>\d{1,2})(?:st|nd|rd|th)\b"
)
_MONTH_END = re.compile(
    r"\b(?:end of (?:the |this )?month|month end|(?:fim|final) do mes|(?:fin|final|finales) de(?:l)? mes|fin du mois|"
    r"monatsende|ende des monats|fine (?:del )?mese|eind(?:e)? van de maand)\b"
)
# Days everyone calls by name.
_FESTIVE = (
    (12, 24, r"christmas eve|nochebuena|vespera de natal|veille de noel|heiligabend|vigilia|kerstavond"),
    (12, 25, r"christmas(?: day)?|xmas(?: day)?|navidad|natal|noel|weihnachten|natale|kerst|eerste kerstdag"),
    (12, 26, r"boxing day|santo stefano|tweede kerstdag"),
    (12, 31, r"new year'?s eve|nye|nochevieja|fin de ano|reveillon|saint[- ]sylvestre|silvester|capodanno|oud en nieuw|oudjaar"),
    (1, 1, r"new year'?s day|ano nuevo|ano novo|jour de l'an|nouvel an|neujahr\w*|capodanno|nieuwjaarsdag|primo dell'anno"),
    (1, 6, r"(?:dia de |los )?reyes|dia de reis|epiphanie|befana|epifania|dreikonig\w*|driekoningen"),
)
_FESTIVE_DAYS = [(month, day, re.compile(rf"\b(?:{names})\b")) for month, day, names in _FESTIVE]


def days(text: str) -> list[Day]:
    """Every day a text names, in order."""
    low = folded(text)
    found: list[Day] = []
    for match in _DATE.finditer(low):
        month = next(
            (n for n, names in enumerate(_EACH_MONTH) if re.search(rf"\b{names}\b", match[0])), None
        )
        if match["c"]:
            pair = int(match["c"]), int(match["c2"])
            if not (1 <= min(pair) and min(pair) <= 12 and max(pair) <= 31):
                continue
            which: tuple[int, ...] = pair
        else:
            which = (int(match["a"] or match["b"] or match["d"] or match["e"] or match["f"]),)
            if not 1 <= which[0] <= 31:
                continue
            # The month apart, so that "8 January" isn't given by "January".
            if month is not None:
                which = (*which, -month - 1)
        # Without its article: "el 8" is left "el [día]".
        start = next((match.start(k) for k in ("e", "f") if match[k]), match.start())
        found.append(Day(DATE, which, start, match.end()))
    for match in _NAMED.finditer(low):
        if any(d.start <= match.start() < d.end for d in found):
            continue
        kind = match.lastgroup or ""
        if kind[1:].isdigit():
            n = int(kind[1:])
            what = WEEKDAY if kind[0] == "d" else MONTH
            found.append(Day(what, (n,), match.start(), match.end()))
        else:
            found.append(Day(kind, None, match.start(), match.end()))
    for match in _SHORT_DAY_NAMED.finditer(low):
        found.append(Day(WEEKDAY, (_SHORT_DAYS[match["day"]],), match.start(), match.end()))
    return sorted(found, key=lambda d: d.start)


def without_days(low: str) -> str:
    """A folded text without the days it names."""
    return _NAMED.sub(" ", low)


# ---------------------------------------------------------------------------
# Numbers
# ---------------------------------------------------------------------------

_NUMBER_WORDS = {
    word: n
    for n, words in {
        2: "two couple both dos ambos ambas dois duas deux zwei beide due twee",
        3: "three tres trois drei tre drie",
        4: "four cuatro quatro quatre vier quattro",
        5: "five cinco cinq funf cinque vijf",
        6: "six seis sechs sei zes",
        7: "seven siete sete sept sieben sette zeven",
        8: "eight ocho oito huit acht otto",
        9: "nine nueve nove neuf neun negen",
        10: "ten diez dez dix zehn dieci tien",
        11: "eleven once onze elf undici",
        12: "twelve doce doze douze zwolf dodici twaalf dozen",
    }.items()
    for word in words.split()
}
# "The third time this month" gives a three as well.
_ORDINALS = {
    word: n
    for n, words in {
        2: "second twice segundo segunda",
        3: "third thrice tercer tercero tercera terceiro terceira",
        4: "fourth cuarto cuarta quarto quarta",
        5: "fifth quinto quinta",
        6: "sixth sexto sexta",
        7: "seventh septimo septima setimo setima",
        8: "eighth octavo octava oitavo oitava",
        9: "ninth noveno novena nono nona",
        10: "tenth decimo decima",
    }.items()
    for word in words.split()
}
_ORDINAL = re.compile(rf"\b(?:{'|'.join(_ORDINALS)})\b")
# Words above that mean something else in another of the languages ("once"
# in English, "sei" in German, "sept", "dix") only ever help a number in.
_WORD_NUMBER = re.compile(rf"\b(?:{'|'.join(_NUMBER_WORDS)})\b")
# The hours from two to twelve, and what comes before one when it is a time. Each
# language's own: "at once" isn't Spanish for eleven, nor "um dos" two o'clock.
_HOURS = {
    "at|around|by": "two three four five six seven eight nine ten eleven twelve",
    "a las|sobre las": "dos tres cuatro cinco seis siete ocho nueve diez once doce",
    "as": "duas tres quatro cinco seis sete oito nove dez onze doze",
    "um|gegen|ab": "zwei drei vier funf sechs sieben acht neun zehn elf zwolf",
    "alle|verso le": "due tre quattro cinque sei sette otto nove dieci undici dodici",
    "om|rond": "twee drie vier vijf zes zeven acht negen tien elf twaalf",
}
_CLOCK_WORDS = re.compile(
    r"\b(?:"
    + "|".join(rf"(?:{at}) (?:{'|'.join(hours.split())})" for at, hours in _HOURS.items())
    + r")\b(?! (?:of|people|personas|pessoas|personen|times|minutes))"
)
# "Half elf", 10:30, and "half eleven", 11:30.
_HALF_PAST = frozenset(_HOURS["at|around|by"].split())
_HALF = re.compile(
    rf"\b(?:half (?:{'|'.join([*_HALF_PAST, *_HOURS['om|rond'].split()])})"
    rf"|halb (?:{'|'.join(_HOURS['um|gegen|ab'].split())}))\b"
)
_CLOCK = re.compile(
    r"\b(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))? ?(?:am|pm|a\.m\.?|p\.m\.?|uhr|uur|o'clock|hrs|horas|heures|-?ish)(?![\w])"
    r"|\b(?P<h2>\d{1,2}):(?P<m2>\d{2})\b"
    r"|\b(?P<h3>\d{1,2}) ?h(?:s\b)? ?(?P<m3>\d{2})?\b"
    r"|(?<![$€£.\d])\b(?P<h5>\d{1,2})\.(?P<m5>00|15|30|45)\b(?!\s?(?:[$€£%.]|\d|euros?|quid|pounds|km|kg))"
    r"|\b(?:at|around|about|by|before|after|from|till|until|a las|a la|sobre las|as|a partir das|vers|"
    r"um|gegen|ab|alle|verso le|dalle|om|rond|vanaf) (?P<h4>\d{1,2})(?:[:.](?P<m4>\d{2}))?(?=\b|am\b|pm\b|ish\b)(?!:\d)"
    r"(?!\s?(?:%|[$€£]|euros?|quid|pounds|dollars|people|personas|pessoas|personnes|personen|persone|"
    r"min\w*|hours?|horas?|days?|dias?|weeks?|months?|years?|km|kg|of|/|-\d))"
)
_UNIT = re.compile(r" ?(?:am|pm|uhr|uur|o'clock|h)\b")
_DIGITS = re.compile(r"\d+")
# Digits of one number that are looked at: Python won't read one of thousands,
# and nobody counts that high.
LONGEST_NUMBER = 30
_MONEY = re.compile(r"[$€£]\s?$|^\s?(?:[$€£]|euros?|eur|quid|pounds|dollars|reais|bucks)")


def numbers(text: str) -> list[Number]:
    """Every number a text gives in digits, but those of a date, and the times
    it gives in words."""
    low = folded(text)
    taken = [(d.start, d.end) for d in days(text) if d.kind == DATE]
    taken += [m.span() for m in re.finditer(r"\b24/7\b", low)]
    found: list[Number] = []

    def free(at: int) -> bool:
        return not any(start <= at < end for start, end in taken)

    for match in _CLOCK.finditer(low):
        hour = next(match[k] for k in ("h", "h2", "h3", "h4", "h5") if match[k])
        minutes = next((match[k] for k in ("m", "m2", "m3", "m4", "m5") if match[k]), None)
        at = match.start("h4") if match["h4"] else match.start()
        if free(at) and int(hour) <= 24 and int(minutes or 0) < 60:
            unit = _UNIT.match(low, match.end())
            end = unit.end() if unit else match.end()
            found.append(Number(int(hour), at, end, True, int(minutes or 0)))
            taken.append((at, end))
    for match in _HALF.finditer(low):
        word = match[0].split()[-1]
        hour = _NUMBER_WORDS[word]
        if word not in _HALF_PAST:
            hour = (hour - 1) % 12
        found.append(Number(hour, *match.span(), True, 30))
        taken.append(match.span())
    for match in _CLOCK_WORDS.finditer(low):
        word = match[0].split()[-1]
        if free(match.end() - len(word)):
            at = match.end() - len(word)
            found.append(Number(_NUMBER_WORDS[word], at, match.end(), True))
    for match in _DIGITS.finditer(low):
        if free(match.start()):
            money = bool(
                _MONEY.search(low[: match.start()][-3:]) or _MONEY.search(low[match.end() :][:9])
            )
            found.append(Number(int(match[0][:LONGEST_NUMBER]), match.start(), match.end(), money=money))
    return sorted(found, key=lambda n: n.start)


# ---------------------------------------------------------------------------
# What is known
# ---------------------------------------------------------------------------


# How much of one text is looked through, in characters: more than any model is
# shown of a message.
LONGEST = 2_000


@dataclass
class Known:
    """The days and numbers some texts give, to hold a new one against."""

    today: date
    named: set[tuple[str, Optional[int]]] = field(default_factory=set)
    dates: set[date] = field(default_factory=set)
    month_days: set[int] = field(default_factory=set)
    sent: set[date] = field(default_factory=set)
    clocks: set[tuple[int, int]] = field(default_factory=set)
    counts: set[int] = field(default_factory=set)
    # Numbers standing alone ("8 works"), which could be a day or a time.
    alone: set[int] = field(default_factory=set)

    def add(self, text: str, said: Optional[date] = None, late: bool = False, dates: bool = True) -> None:
        """What `text` gives, said on that day (today, for the reader's own
        request). `late`: after midnight, when "tomorrow" may be today.
        `dates`: whether the days in it count, or only the numbers."""
        text = text[:LONGEST]
        on = said or self.today
        named = days(text) if dates else []
        if dates:
            low = folded(text)
            named += [
                Day(WEEKDAY, (_SHORT_DAYS[m["day"]],), *m.span("day"))
                for m in _SHORT_DAY_STANDS.finditer(low)
            ]
            for match in _MAYBE_DATE.finditer(low):
                if 1 <= int(match["e"] or match["d"]) <= 31:
                    self._add_date((int(match["e"] or match["d"]),), on)
            if _MONTH_END.search(low):
                last = (on.replace(day=1) + timedelta(days=32)).replace(day=1) - timedelta(days=1)
                self.dates.update((last, last - timedelta(days=1)))
            for month, number, names in _FESTIVE_DAYS:
                if names.search(low):
                    self._add_date((number, -month), on)
        dated = any(day.kind in (DATE, MONTH) for day in named)
        for day in named:
            if day.kind in _AWAY:
                self.dates.add(on + timedelta(days=_AWAY[day.kind]))
                if late:
                    self.dates.add(on + timedelta(days=_AWAY[day.kind] - 1))
                if said is None:
                    self.named.add((day.kind, None))
            elif day.kind == WEEKEND:
                self.named.add((WEEKEND, None))
            elif day.kind == DATE and day.which:
                self._add_date(day.which, on)
            elif day.which:
                # "On Saturday", weeks ago, was that Saturday.
                past = (self.today - on).days > STALE_DAYS and not (
                    dated or _ANY.search(folded(text))
                )
                if day.kind == MONTH or not past:
                    self.named.add((day.kind, day.which[0]))
                if day.kind == WEEKDAY:
                    ahead = (day.which[0] - on.weekday()) % 7
                    self.dates.update((on + timedelta(days=ahead), on + timedelta(days=ahead + 7)))
        given = numbers(text)
        for number in given:
            if number.clock:
                self.clocks.add((number.value % 12, number.minutes))
            else:
                self.counts.add(number.value)
        bare = [n for n in given if not n.clock and not n.money]
        if bare and len(text.split()) <= 3:
            self.alone.update(n.value for n in bare)
        self.counts.update(_NUMBER_WORDS[w] for w in _WORD_NUMBER.findall(folded(text)))
        self.counts.update(_ORDINALS[w] for w in _ORDINAL.findall(folded(text)))

    def _add_date(self, which: tuple[int, ...], on: date) -> None:
        pairs = [(n, -m) for n, m in (which,)] if len(which) == 2 and which[1] < 0 else []
        if len(which) == 2 and which[1] > 0:
            pairs = [(which[0], which[1]), (which[1], which[0])]
        self.month_days.update(n for n in which if n > 0)
        if len(which) == 1:
            # "The 4th", from when it was said: this month's, or the next one's.
            self.dates.update(
                day
                for day in (on + timedelta(days=n) for n in range(32))
                if day.day == which[0]
            )
        for number, month in pairs:
            if not 1 <= month <= 12:
                continue
            self.named.add((MONTH, month - 1))
            for year in (on.year, on.year + 1):
                try:
                    self.dates.add(date(year, month, number))
                except ValueError:
                    pass

    def has_day(self, day: Day, text: str = "") -> bool:
        """Whether this day, named now, is one they give."""
        if day.kind in _AWAY:
            when = self.today + timedelta(days=_AWAY[day.kind])
            return when in self.dates or (day.kind, None) in self.named or (
                when < self.today and when in self.sent
            )
        if day.kind == WEEKEND:
            return (WEEKEND, None) in self.named or any(
                (WEEKDAY, n) in self.named for n in (5, 6)
            ) or any(d.weekday() >= 5 and 0 <= (d - self.today).days < 8 for d in self.dates)
        if day.kind == WEEKDAY and day.which:
            n = day.which[0]
            if (WEEKDAY, n) in self.named or any(
                d.weekday() == n
                and (0 <= (d - self.today).days <= SOON_DAYS or d.day in _month_days(text))
                for d in self.dates
            ):
                return True
            # Looking back: "how was Saturday?", "I left it there on Sunday".
            sentence = re.split(r"[.!?\n]", folded(text[: day.start]))[-1]
            after = re.split(r"[.!?\n]", text[day.end :])[0]
            sentence += " " + folded(after)
            own = re.split(r"[.!?\n]", text[: day.start])[-1] + " " + after
            back = _GONE.search(folded(text[: day.start])[-40:]) or (
                (_PAST.search(sentence) or _ACCENTED.search(own)) and not _AHEAD.search(sentence)
            )
            return bool(back) and any(
                d.weekday() == n and 0 < (self.today - d).days <= 8 for d in self.sent | self.dates
            )
        if day.kind == MONTH and day.which:
            # The month it is, and the next one, are only "soon".
            if (day.which[0] + 1 - self.today.month) % 12 <= 1:
                return True
            return (MONTH, day.which[0]) in self.named or any(
                d.month == day.which[0] + 1 for d in self.dates
            )
        given = {n for n in day.which or () if n > 0}
        known = self.month_days | self.alone | {
            d.day for d in self.dates if -8 <= (d - self.today).days <= 60
        }
        return bool(given & known) if len(given) == 2 else given <= known

    def has_number(self, number: Number, text: str = "") -> bool:
        """Whether this number, given now, is one they give."""
        if number.clock:
            at = number.value % 12, number.minutes
            if at in self.clocks or (not number.minutes and number.value in self.counts):
                return True
            # "Around 7" for "7:30".
            return not number.minutes and any(h == at[0] for h, _ in self.clocks)
        if number.value in self.counts | self.month_days or (number.value <= 1 and not number.money):
            return True
        if number.value in {h for h, _ in self.clocks} | {h + 12 for h, _ in self.clocks}:
            return True
        if number.value in (self.today.year, self.today.year + 1):
            return True
        # "Six days till the 4th".
        if _DAYS_TO.match(folded(text[number.end :])) and any(
            abs((d - self.today).days - number.value) <= 1 for d in self.dates
        ):
            return True
        before = folded(text[: number.start])
        # A table for the two of them.
        return number.value == 2 and _FOR.search(before) is not None


_DAYS_TO = re.compile(r"\s(?:more )?(?:days|sleeps|dias|jours|tage|giorni|dagen|nachten)\b")
# A weekday named longer ago than this was that week's.
STALE_DAYS = 14
# A date further off than this isn't called by its weekday alone.
SOON_DAYS = 13
_ANY = re.compile(r"\b(?:any|every|each|most|cualquier|cada|todos|qualquer|todo|chaque|tous|jeden|immer|ogni|elke|iedere|\w+days|\w+tags)\b")
_GONE = re.compile(
    r"\b(?:last|that|on a|num|numa|since|how was|how did|how were|thanks for|thank you for|(?<!how )(?<!what )about|pasado|passado|dernier|letzten|"
    r"scorso|scorsa|vorige|afgelopen|desde|seit|depuis|como fue|como foi|gracias por|obrigad[oa] por|merci pour|"
    r"danke fur|grazie per|bedankt voor|wie war|hoe was|com'e andat[oa]|ese|aquel)\b[^.!?]*$"
)
# "Llamé", "comí", "llegó", but not "qué", "así" or "café".
_ACCENTED = re.compile(
    r"\b(?!(?:qu[eé]|porqué|aquí|ah[ií]|allí|así|café|josé|bebé|olé|você|até|pois|avó|só)\b)\w{2,}[éíó](?![\w])",
    re.IGNORECASE,
)
_AHEAD = re.compile(
    r"\b(?:will|'ll|ill|going to|gonna|by|shall|should|could|can|let's|want|thinking|voy|vamos|vou|puedo|posso|peux|vais|"
    r"werde|kann|konnen|soll|posso|vado|zal|kan|see (?:you|u|ya)|nos vemos|te veo|te vejo|(?:a gente )?se ve|"
    r"quedamos|on se voit|ci vediamo|sehen uns|zie je)\b"
)
# Something in a sentence that has happened. Rough: it only lets a day pass
# that a message was sent on.
_PAST = re.compile(
    r"\b(?:\w{3,}ed|wasn'?t|weren'?t|didn'?t|felt|was|were|did|got|put|left|sent|went|had|made|took|brought|found|told|said|gave|read|came|saw|"
    r"i'?ve|we'?ve|he|hemos|ha|han|(?:j|l|t|m)'ai|je (?:\w+ )?ai|on a|ho|abbiamo|hab|habe|haben|hat|war|heb|hebben|heeft|"
    r"sono \w+|siamo \w+|e stat[oa]|hast|bin|sind|ben|suis|sommes|era|fue|fui|foi|fiquei|(?!estou|\w+remos\b)\w{2,}(?:ei|aste|aron|aram|ou|iu))\b"
)
_FOR = re.compile(r"\b(?:for|para|pra|pour|fur|per|voor|a) $")


def _month_days(text: str) -> set[int]:
    return {n for day in days(text) if day.kind == DATE for n in day.which or () if n > 0}


def known(texts: Iterable[str], today: date) -> Known:
    """The days and numbers these texts give, all taken as said today."""
    out = Known(today)
    for text in texts:
        out.add(text)
    return out
