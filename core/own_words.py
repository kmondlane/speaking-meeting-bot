"""When the reader has already written the message, and asks for help wording it.

Kris, 2026-12-31: a longer, warmer message with a few typos came back as three
shorter and plainer ones. The model was only ever told that it was something
to write about. So what is in the message box is now told apart from a note
about what to say, and for a message of the reader's own:

- the first option is that message with its mistakes put right (corrected()).
  The model proposes the corrections; only what is one is taken over, word by
  word, onto the reader's own text. Whatever the model dropped, added or said
  its own way is left out, so nothing they wrote can go missing;
- another way of saying it has to keep what they wrote (keeps()): every
  feeling, and nearly every point;
- what they say in it is theirs to say (says_too()), and never a claim that
  a message in the chat has to show.

Used by Write (core/message_drafts.py) and by a holiday's page
(core/holiday_messages.py). The lists of words are mostly English; elsewhere
the model's own answer does more of it.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, Iterable, NamedTuple, Optional

from core import claims, figures, personal
from core.figures import folded

MESSAGE, NOTE, UNKIND = "message", "note", "unkind"
# Fewer words than this are something to build on, but for those one sends as
# they are ("love you") and those said to them.
MIN_WORDS = 3
# A longer one is a laugh or a cry, and never misspelled.
LONGEST_WORD = 40
SHORT_NAME = 6
# As many that speak of "you" are a message, whatever the model says.
SURE_WORDS = 8

LABEL = "Your words, corrected"

PROMPT_RULES = (
    "- The reader has typed something in the message box. First say in \"wrote\" what it is: "
    '"message" when it is written to the other person, to be sent, finished or not; "note" when '
    "it only says what the message should be about or do; \"unkind\" when it is a message meant "
    "to attack, threaten, guilt, test or manage the other person.\n"
    "- A message of the reader's is theirs, and it is no request for a shorter one. "
    '"corrected" is that same message with only its spelling, grammar and punctuation put '
    "right: every sentence, feeling, name and joke stays, in their words, their order and "
    "their tone, at the same length. Add nothing, leave nothing out and smooth nothing over. "
    "Slang, laughs and emoji stay as typed. With no mistakes in it, give it back as it is. "
    "Give null for a note or an unkind message.\n"
    "- For a message, the drafts are other ways to send that same message, never a new one: "
    "each keeps every point, every feeling and every personal line in it, said in other "
    'words, and is about as long unless it is the shorter one. A feeling like "I love you" or '
    '"you\'re like family to me" is never left out, toned down or swapped for small talk. '
    "What the reader says of themselves, of the other person or of the two of them is so: "
    "keep it even if nothing in the chat shows it. How long they usually write doesn't matter "
    "then, and a message is never too general.\n"
    "- For a note, write the drafts as for any request. For an unkind message, write the "
    "honest version of what they need to say.\n"
    "- Never ask for a detail that the reader's words, what they started from or the chat "
    "already gives. Where the message leaves one out that the other person may need, a draft "
    "can say it.\n"
)
SHAPE = (
    '  "wrote": "message", "note" or "unkind", as above,\n'
    '  "corrected": the reader\'s own message, corrected as above, or null,\n'
)


# ---------------------------------------------------------------------------
# A message, or a note about one
# ---------------------------------------------------------------------------

# Whoever writes "I" or "you" where a sentence starts is talking to them.
_SPEAKS = re.compile(
    r"(?:^|[.!?,;:\n]\s*|\b(?:and|but|so|yes|no|ok|okay|hey|hi|sorry|thanks|yeah|yep|nope|haha|lol)\s+)"
    r"(?:i|we|you|u)(?:'?(?:m|ve|ll|d|re))?\s",
    re.IGNORECASE,
)
_THANKS_THEM = re.compile(r"^\W*(?:thank you|thanks|thx|sorry|congrat\w*|love you|miss you)\b", re.IGNORECASE)
_TO_THEM = re.compile(r"\b(?:you|u|ur|your|yours|yourself|you'?(?:re|ve|ll|d)|ya|y'?all)\b", re.IGNORECASE)
# All there is to some messages, with a name or an emoji at most.
_WHOLE = re.compile(
    r"^\W*(?:(?:i )?(?:love|luv|miss) (?:you|u|ya)|thank (?:you|u)|thanks|thx|ty|sorry|congrat\w*|well done|good luck|"
    r"good ?(?:night|morning)|night night|happy (?:birthday|new year|christmas|easter|anniversary)|merry christmas|happy bday|"
    r"see (?:you|ya)(?: soon| later| then)?|on my way|omw|get home safe|sleep well|take care|"
    r"te (?:amo|quiero|extra\u00f1o)|gracias|perd[o\u00f3]n|feliz (?:cumplea\u00f1os|anivers[a\u00e1]rio|a\u00f1o|ano novo|natal|navidad)|"
    r"amo-te|obrigad[oa]|desculpa|saudades|je t['\u2019]aime|merci|pardon|d[e\u00e9]sol[e\u00e9]e?|bon anniversaire|"
    r"danke|sorry|vermisse dich|ti amo|ti voglio bene|grazie|scusa|auguri|bedankt|dank je|hou van je)(?:,? \w+)?\W*$",
    re.IGNORECASE,
)
_OF_THEM = re.compile(r"\b(?:he|she|him|her|his|hers|they|them|their)\b", re.IGNORECASE)
# "Tell her I'm late", "something about the trip", "want to say sorry".
_NOTES = re.compile(
    r"^\W*(?:please |pls |maybe |can you |could you |help me )*(?:to )?(?:"
    r"(?:tell|ask|let|remind|thank|wish|invite|congratulate|text|message|show|give) (?!me\b|us\b|you\b)\w+|"
    r"say(?:ing)?|reply|respond|answer|write|apologi[sz]e|something|anything|a (?:message|note|reply|text|line)|"
    r"about|how (?:to|do i)|what (?:to|do i|should i)|"
    r"(?:i(?:'?d)? )?(?:want|need|would like|like|wanna) (?:to|2)\b|"
    r"(?:that )?(?:he|she|they)\b)",
    re.IGNORECASE,
)


# "I want to spend more time together" is a wish of theirs, or the message.
_WANTS = re.compile(r"^\W*(?:i(?:'?d)? )?(?:want|need|would like|like|wanna) (?:to|2) (?!(?:say|tell|ask|thank|wish|apologi[sz]e|let)\b)", re.IGNORECASE)


def reads_as(text: str) -> Optional[str]:
    """MESSAGE or NOTE when the words themselves say so, or None."""
    text = text.replace("\u2019", "'")
    count = len(text.split())
    to_them, note = bool(_TO_THEM.search(text)), bool(_NOTES.match(text))
    if _WHOLE.match(text):
        return MESSAGE
    if count < MIN_WORDS and to_them and not note:
        return None
    if count < MIN_WORDS or (note and not to_them and not _WANTS.match(text)):
        return NOTE
    if note:
        return None
    if (to_them and count >= SURE_WORDS) or _SPEAKS.search(text) or _THANKS_THEM.match(text):
        return MESSAGE
    return None


def may_be_message(text: str) -> bool:
    """Whether to ask the model about it at all."""
    return bool(text.strip()) and reads_as(text) != NOTE


def is_message(text: str, wrote: Any) -> bool:
    """Whether the reader has written the message: by the words themselves when
    they are plain, else by the model's word. One it calls unkind isn't put
    right for them to send."""
    if wrote == UNKIND:
        return False
    return (reads_as(text) or wrote) == MESSAGE


def may_be_note(text: str, wrote: Any) -> bool:
    """Whether a message by its words can still be a note, as the model says:
    "I feel bad that I forgot her birthday" is to them, or about them. Then
    what is written from it need not keep to it."""
    return wrote == NOTE and bool(_OF_THEM.search(text)) and not _TO_THEM.search(text)


# ---------------------------------------------------------------------------
# The same message, with its mistakes put right
# ---------------------------------------------------------------------------

# Told from a word, for no letter of one is a mistake: a link, an address, a
# @name, a #tag, a file, and a figure with marks in it ("10:30", "1,500").
_FIXED = (
    r"(?:https?://|www\.)[^\s]{0,1500}[^\s.,!?;:)\]'\"\u2019\u201d]|[\w.+-]{1,64}@[\w-]{1,64}(?:\.[\w-]{1,64}){1,4}|[@#]\w+|"
    r"(?<![\w.])[\w-]{1,64}(?:\.[\w-]{1,64}){0,3}\.(?:com|org|net|edu|gov|io|app|dev|ai|co|uk|eu|tv|ly|be|pdf|docx?|xlsx?|jpe?g|png|mp[34])\b(?:/[^\s]{0,1500}[^\s.,!?;:)])?|"
    r"\d+(?:[.,:/]\d+)+[^\W\d_]*"
)
_IS_FIXED = re.compile(_FIXED)
_WORD = re.compile(_FIXED + r"|[^\W_]+(?:['\u2019][^\W_]+)*")
# Written without spaces: a "word" is a whole sentence, with a "not" in it.
_NO_SPACES = re.compile(r"[\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]")
# Little words that grammar adds or takes away. None that says no, nor whose.
_SMALL = frozenset(
    "a an the to of at in on for is are was were am be been being has have had do does did that with as "
    "el la los las un una unos unas de del al en que y es son lo se por "
    "o os as um uma do da dos das no na nos nas e ao "
    "le les des du et est sont au aux "
    "der die das den dem ein eine einen und ist sind zu "
    "il gli i uno di che ed "
    "het een en van te er".split()
    # Little in one language, and a word that counts in another: "no", "my son", "I would die for you".
) - frozenset("no son die van den dos per te er i".split())
# Never changed for one another: they turn what is said around.
_NO = frozenset(
    "not no never none nothing nobody nowhere neither nor without cannot cant dont wont didnt doesnt isnt arent "
    "wasnt werent havent hasnt hadnt couldnt wouldnt shouldnt mustnt aint "
    "nunca nada nadie ni sin nao nem sem jamais pas rien sans nicht nie kein keine nichts ohne "
    "non mai niente senza niet nooit geen niets zonder ne \u043d\u0435 \u043d\u0438 \u043d\u0435\u0442 \u043d\u0456 nie yok degil".split()
)
_YES = frozenset(
    "can could would should did does do is are was were has have had must will now know want went note "
    "ever one either or nor any here where thing body".split()
)
_WHO = frozenset("i me my mine you he she him her his hers we us our they them".split())
# "He's", "she'll": who it is about, with a verb on it. English.
_WHO_DOES = re.compile(r"(i|you|he|she|it|we|they)(?:['\u2019](?:m|re|s|ve|ll|d))", re.IGNORECASE)
# Now, or then.
_NOW, _THEN = frozenset("am is are have has do does".split()), frozenset("was were had did".split())
# Forms of one word, and words often typed for each other.
_FORMS = [
    frozenset(group.split())
    for group in (
        "see saw seen sees", "do does did done", "go goes went gone going", "run runs ran", "come comes came",
        "eat ate eaten", "write wrote written", "take took taken", "give gave given", "break broke broken",
        "bring brought", "buy bought", "begin began begun", "know knew known", "speak spoke spoken",
        "drive drove driven", "fall fell fallen", "feel felt", "think thought", "get got gotten", "make made",
        "have has had", "be is are was were been am", "teach taught", "catch caught", "good well", "less fewer",
        "them those", "who whom", "this these", "that those", "a an",
        "to too two", "of off", "the they", "then than", "your youre", "their there theyre", "were where",
        "weather whether", "loose lose", "quite quiet", "here hear", "whose whos", "by buy bye", "passed past",
        "piece peace", "new knew", "write right", "accept except", "affect effect", "advice advise", "alot lot",
    )
]
# "Youve" without its mark, where no other word is spelled so. English.
_UNMARKED = {
    word.replace("'", ""): word
    for word in (
        "you've you're you'll you'd i've i'm can't don't won't doesn't didn't isn't aren't wasn't weren't haven't "
        "hasn't hadn't couldn't wouldn't shouldn't that's what's there's they're they've we've he's she's "
        "could've should've would've"
    ).split()
}
# What the reader put between words and means: nothing takes it away.
_PLAIN_GAP = re.compile(r"[\s.,:;]")


class _Op(NamedTuple):
    """Words `i` to `i2` of the reader's against `j` to `j2` of the model's."""

    kind: str
    i: int
    i2: int
    j: int
    j2: int


@lru_cache(maxsize=4096)
def _key(word: str) -> str:
    return re.sub(r"['\u2019]", "", folded(word))


@lru_cache(maxsize=4096)
def _fact(key: str) -> Any:
    """The day, the time of day or the amount a word names, or None. Another is
    another plan: "Tuesday" is no misspelling of "Thursday"."""
    for kind, names in (("day", figures._WEEKDAYS), ("month", figures._EACH_MONTH)):
        for n, name in enumerate(names):
            if re.fullmatch(name, key):
                return kind, n
    if key in ("am", "pm", "today", "tonight", "tomorrow", "yesterday"):
        return key
    return figures._SHORT_DAYS.get(key, figures._NUMBER_WORDS.get(key))


def _who(word: str) -> Optional[str]:
    """Who it is about in "he's", or "hes"."""
    found = _WHO_DOES.fullmatch(_UNMARKED.get(_key(word), word))
    return found[1].casefold() if found else None


def _split(text: str) -> tuple[list[str], list[str]]:
    """The words, and what stands before each and after the last."""
    words, gaps, at = [], [], 0
    for found in _WORD.finditer(text):
        gaps.append(text[at : found.start()])
        words.append(found[0])
        at = found.end()
    return words, [*gaps, text[at:]]


def _apart(a: str, b: str, most: int) -> int:
    """How many letters apart: one missing, added, wrong, or two swapped."""
    if abs(len(a) - len(b)) > most:
        return most + 1
    before: list[int] = []
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, before, row = before, row, [i]
        for j, y in enumerate(b, 1):
            best = min(before[j] + 1, row[j - 1] + 1, before[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                best = min(best, last[j - 2] + 1)
            row.append(best)
        # Two rows, for a swap looks two back.
        if min(row) > most and min(before) > most:
            return most + 1
    return row[-1]


_COMMON = frozenset().union(*claims._COMMON_WORDS.values())
_SAID_DEARLY = frozenset("love loved like liked miss missed hate need care proud sorry thank thanks".split())


@lru_cache(maxsize=8192)
def _mistyped(was: str, now: str) -> bool:
    """Whether `now` is `was` spelled right, or in the form its sentence needs."""
    if _IS_FIXED.fullmatch(was) or _IS_FIXED.fullmatch(now):
        return was.casefold() == now.casefold()
    a, b = _key(was), _key(now)
    if a == b:
        return True
    if any(c.isdigit() for c in a + b) or (a in _WHO and b in _WHO) or _NO_SPACES.search(was + now):
        return False
    if (a in _NOW and b in _THEN) or (a in _THEN and b in _NOW):
        return False
    if (_fact(a) and _fact(b) != _fact(a) and a not in _SMALL) or (_who(was) and _who(now) not in (None, _who(was))):
        return False
    if any(a in group and b in group for group in _FORMS) or (a in _SMALL and b in _SMALL):
        return (a in _NO) == (b in _NO)
    # "We good", "I been": the little verb left out, never a "will" or a "would".
    if a in _WHO and re.fullmatch(re.escape(a) + r"['\u2019](?:m|re|s|ve)", now, re.IGNORECASE):
        return True
    if a in _NO or (b in _NO and a in _YES) or a in _WHO or a in _SAID_DEARLY:
        return False
    if a in _COMMON or min(len(a), len(b)) < 2:
        return False
    short, long = sorted((a, b), key=len)
    if len(short) >= 3 and long.startswith(short) and len(long) - len(short) <= 3:
        return True
    size = max(len(a), len(b))
    if size > LONGEST_WORD:
        return False
    most = 1 if size <= 4 else 2 if size <= 9 else 3
    if len(set(a) - set(b)) > most:
        return False
    apart = _apart(a, b, most)
    return apart == 1 or (apart <= most and a[0] == b[0])


def _ops(was: list[str], now: list[str]) -> list[_Op]:
    """The cheapest way from the reader's words to the model's."""
    n, m = len(was), len(now)
    a, b = [_key(w) for w in was], [_key(w) for w in now]
    cost = [[0.0] * (m + 1) for _ in range(n + 1)]
    step: list[list[str]] = [[""] * (m + 1) for _ in range(n + 1)]
    for i in range(n, -1, -1):
        for j in range(m, -1, -1):
            if i == n and j == m:
                continue
            ways = []
            if i < n and j < m:
                if a[i] == b[j]:
                    ways.append((cost[i + 1][j + 1], "same"))
                elif _mistyped(was[i], now[j]):
                    ways.append((cost[i + 1][j + 1] + 0.5, "same"))
                if i + 1 < n and a[i] + a[i + 1] == b[j] and not _IS_FIXED.fullmatch(was[i]) and (b[j] in _NO) == bool({a[i], a[i + 1]} & _NO):
                    ways.append((cost[i + 2][j + 1] + 0.3, "joined"))
                if j + 1 < m and a[i] == b[j] + b[j + 1] and (a[i] in _NO) == bool({b[j], b[j + 1]} & _NO):
                    ways.append((cost[i + 1][j + 2] + 0.3, "parted"))
            if i < n:
                ways.append((cost[i + 1][j] + 1, "gone"))
            if j < m:
                ways.append((cost[i][j + 1] + 1, "new"))
            cost[i][j], step[i][j] = min(ways, key=lambda way: way[0])
    out, i, j = [], 0, 0
    size = {"same": (1, 1), "joined": (2, 1), "parted": (1, 2), "gone": (1, 0), "new": (0, 1)}
    while i < n or j < m:
        kind = step[i][j]
        i2, j2 = i + size[kind][0], j + size[kind][1]
        out.append(_Op(kind, i, i2, j, j2))
        i, j = i2, j2
    return out


def _between(was: str, now: str) -> str:
    """What goes between two words: the model's commas and stops, and never less
    than the reader meant by theirs (an emoji, "!!", "...", a new line)."""
    now = now.replace(";", ",")
    if was == now:
        return was
    kept, given = _PLAIN_GAP.sub("", was), _PLAIN_GAP.sub("", now)
    asks = given == "?" and not was.strip()
    if (kept != given and not asks) or was.count(".") > 1 or now.count(".") > 1:
        return was
    if "\n" in was:
        # A line ends with the model's mark, and the next starts as it did ("- ").
        ends = re.match(r"[.,:?]*", now)[0]
        return re.sub(r"^[.,:;]*", ends, was) if ends else was
    return re.sub(r"\s+", " ", now)


def _named(words: list[str], gaps: list[str]) -> set[int]:
    """Which words have a capital that no sentence gives them: likely names."""
    return {
        n
        for n, word in enumerate(words)
        if n and word[0].isupper() and _key(word)[:1] != "i" and not re.search(r"[.!?\n\u2026]", gaps[n])
        and gaps[n].strip(" ,'\"") == ""
    }


def corrected(text: str, proposed: Any, known: Iterable[str] = (), low: bool = False) -> str:
    """The reader's message with its mistakes put right, and nothing else done
    to it. `proposed` is the model's: spelling, the form of a word, a little
    word, commas and capitals are taken from it, onto the reader's own text.
    `known`: the words of the chat, whose names are spelled right there. `low`:
    they write to this person without capitals, which is no mistake."""
    text = text.strip()
    if not isinstance(proposed, str) or not proposed.strip():
        return _marked(text)
    was, gaps = _split(text)
    now, theirs = _split(proposed.strip().replace("\u2019", "'") if "\u2019" not in text else proposed.strip())
    # Mostly its own words: a rewriting, or an answer that ran on, with little in it to go by.
    if len(now) > 1.5 * len(was) + 10:
        return _marked(text)
    ops = _ops(was, now)
    held = sum(op.i2 - op.i for op in ops if op.kind in ("same", "joined", "parted"))
    if not was or held < 0.6 * len(was):
        return _marked(text)
    # Little words are only taken from an answer that kept to the rest.
    astray = sum(op.kind in ("gone", "new") and not _only_grammar(op, was, now) for op in ops)
    faithful = astray <= max(2, 0.1 * len(was))
    known = {_key(word) for word in known}
    # Where every noun has a capital.
    german = claims._language(text) == "de"
    names, theirs_named = _named(was, gaps), _named(now, theirs)
    out: list[str] = []
    # Whether what stands before the next word is the same place in both.
    side_by_side = True
    # What stood around a word taken away.
    left_over: list[str] = []
    n = 0
    while n < len(ops):
        op = ops[n]
        if op.kind in ("gone", "new"):
            end = n
            while end < len(ops) and ops[end].kind in ("gone", "new"):
                end += 1
            run = ops[n:end]
            # One for another is only right where _mistyped() says so.
            swapped = len({o.kind for o in run}) > 1
            if (
                faithful and side_by_side and not swapped and len(run) <= 2
                and all(_only_grammar(o, was, now) for o in run)
                # Where an emoji or a new line stands, nothing goes in between.
                and all(o.kind == "gone" or not (_PLAIN_GAP.sub("", gaps[o.i] + theirs[o.j]) or "\n" in gaps[o.i]) for o in run)
            ):
                for o in run:
                    if o.kind == "gone":
                        left_over.append(gaps[o.i])
                    else:
                        out += [_between(gaps[o.i], theirs[o.j]) if not left_over and o.i else theirs[o.j], now[o.j]]
                        left_over.append(" ")
            else:
                for o in run:
                    if o.kind == "gone":
                        out += [gaps[o.i], was[o.i]]
                side_by_side = False
            n = end
            continue
        before = gaps[op.i]
        if left_over:
            # Around a word added or taken away, whichever says more.
            before = max([*(g for g in left_over if g.strip()), before], key=lambda g: len(g.strip()))
        between = _between(before, theirs[op.j]) if side_by_side else before
        agrees = between.strip() == theirs[op.j].strip() and side_by_side
        said, meant = was[op.i : op.i2], now[op.j : op.j2]
        if op.kind == "same" and _key(said[0]) != _key(meant[0]) and meant[0][0].isupper():
            # Someone's name is spelled as the reader spells it, unless the chat knows
            # better. In small letters, or where a sentence starts, it is likely one
            # when it is short, begins otherwise, or is in the chat as they have it.
            name = (
                op.i in names
                or (op.j in theirs_named and len(said[0]) <= SHORT_NAME and not german)
                or _key(said[0])[0] != _key(meant[0])[0]
                or _key(said[0]) in known
            )
            if name and _key(meant[0]) not in known and not figures.days(meant[0]):
                meant = said if low or op.i in names else [said[0][0].upper() + said[0][1:]]
        elif (
            op.i in names and op.kind == "same" and said[0].casefold() != meant[0].casefold()
            and _key(meant[0]) not in known and not figures.days(meant[0])
        ):
            # Nor are its accents touched.
            meant = said
        if op.kind == "same" and not faithful and _key(said[0]) != _key(meant[0]) and _key(said[0]) in _SMALL:
            meant = said
        if op.kind == "same":
            fixed = _IS_FIXED.fullmatch(said[0])
            meant = [said[0] if fixed else _cased(said[0], meant[0], low, agrees)]
        out += [between, meant[0]]
        if op.kind == "parted":
            out += [theirs[op.j + 1] or " ", meant[1]]
        side_by_side, left_over = True, []
        n += 1
    end = gaps[-1]
    if side_by_side and not left_over:
        after = _between(end, theirs[-1])
        # Few end a message with a full stop, and none is missing.
        end = after if end.strip() or after.strip() != "." else end
    return _marked("".join(out) + end)


def _only_grammar(op: _Op, was: list[str], now: list[str]) -> bool:
    """A little word added or taken away, or one typed twice."""
    if op.kind == "new":
        return _key(now[op.j]) in _SMALL
    word = _key(was[op.i])
    return word in _SMALL or (op.i > 0 and word == _key(was[op.i - 1]))


def _cased(said: str, meant: str, low: bool, agrees: bool) -> str:
    """The corrected word with its capitals: the model's, but for someone who
    writes without, for WORDS SAID LOUD, and where the two part ways."""
    if _key(said) != _key(meant):
        # Misspelled, and written low or loud.
        if len(said) > 2 and said.isupper():
            return meant.upper()
        if low and said[0].islower():
            return meant[0].lower() + meant[1:]
        return meant
    same_letters = said.casefold().replace("\u2019", "'") == meant.casefold().replace("\u2019", "'")
    loud = (len(said) > 1 and said.isupper()) or (len(meant) > 3 and meant.isupper())
    if same_letters and (low or loud or (not agrees and said != "i")):
        return said
    if low and said[0].islower():
        return meant[0].lower() + meant[1:]
    return meant.upper() if loud and said.isupper() else meant


def _marked(text: str) -> str:
    """English words left without their mark: "youve" is never right."""
    if claims._language(text) != "en":
        return text

    def mark(found: re.Match[str]) -> str:
        if _IS_FIXED.fullmatch(found[0]):
            return found[0]
        word = _UNMARKED.get(found[0].casefold())
        if not word:
            return found[0]
        if found[0].isupper() and len(found[0]) > 2:
            return word.upper()
        return word[0].upper() + word[1:] if found[0][0].isupper() else word

    return re.sub(_FIXED + r"|(?<![\w'\u2019@#/.])[^\W\d_]+(?![\w'\u2019]|\.\w)", mark, text)


# ---------------------------------------------------------------------------
# Another way of saying it, that still says it
# ---------------------------------------------------------------------------

# What is felt, as a kind each: said in one way or another, but said.
_FEELINGS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"(?<!would )(?<!'d )(?<!d )\b(?:love|luv|adore|amo|adoro|te quiero|t'aime|liebe|ti voglio bene|hou van)\b(?! to\b)|\u2764|\U0001f970",
        r"\b(?:thank\w*|thx|cheers|grateful|appreciat\w*|gracias|agradec\w*|obrigad\w*|merci|danke|dankbar|grazie|bedankt|dank)\b",
        r"\b(?:sorry|apolog\w*|forgive|perd[o\u00f3]n\w*|lo siento|desculp\w*|d[e\u00e9]sol\w*|tut mir leid|entschuldig\w*|scusa\w*|spijt)\b",
        r"\bmiss(?:ed|ing)? (?:you|u|ya|this|us|our|your)\b|\b(?:te extra\w+|te echo de menos|saudades?|me manques|vermiss\w*|mi manchi|mis je)\b",
        r"\b(?:proud|orgullos\w*|orgulhos\w*|fi[e\u00e8]re?|stolz|orgoglios\w*|trots)\b",
        r"\b(?:family|brother|sister|bestie|best friend|familia|fam[i\u00ed]lia|hermano|hermana|irm[a\u00e3]o?|famille|fr[e\u00e8]re|familie|famiglia|fratello)\b",
    )
]
_POINTS = re.compile(r"[.!?,;:\n\u2026()]+|\s[-\u2013\u2014]\s|\s(?:and|but|because|so|y|e|et|und|en|pero|mas|mais|aber|ma|maar)\s", re.IGNORECASE)


# As long as the reader's own, or nearly: nothing much was left out.
REWORDED = 0.75


def _telling(text: str, name: str) -> set[str]:
    words = personal.telling_words(text, name) - _COMMON
    return {re.sub(r"ies$", "y", word) for word in words}


def _feelings(text: str) -> set[int]:
    text = text.replace("\u2019", "'")
    return {n for n, feeling in enumerate(_FEELINGS) if feeling.search(text)}


# "A bit wonky", "looks crooked": how something is, which has many words.
_DEGREE = frozenset(
    "so very really pretty quite too super bit little rather totally completely look looks feel feels seem seems".split()
)
# What stands before a thing or a place: "the hospital", "at school".
_BEFORE_THINGS = frozenset(
    "a an the my your his her our their this that these those some any at in on from for with to into of by".split()
)


def _same_said_otherwise(part: str, name: str, told: bool) -> bool:
    """Whether a point may have been said in another word: one with a single
    word to know it by, that says how something is ("a bit wonky"). Once the
    model was told that it is missing (`told`), "I can't move it" too, and still
    never one that names a thing or a place."""
    telling = _telling(part, name)
    if len(telling) > 1:
        return False
    keys = [_key(word) for word in _WORD.findall(part)]
    at = next((n for n, key in enumerate(keys) if key in telling), 0)
    if not at:
        return False
    if keys[at - 1] in _DEGREE:
        return True
    return told and keys[at - 1] not in _BEFORE_THINGS and not (at == 1 and keys[0] not in _WHO)


def left_out(text: str, written: str, name: str = "", every: bool = False, told: bool = False) -> list[str]:
    """What another way of saying it doesn't say of what the reader wrote: any
    feeling, and points once there are more than a few, a point being a stretch
    between two commas or stops that says something of its own. Empty when it
    says enough. `every`: no point may be missing, for where the model is asked
    to put it back. `told`: it was."""
    parts = [part.strip() for part in _POINTS.split(written) if part.strip()]
    unfelt = _feelings(written) - _feelings(text)
    said = _telling(text, name)
    points = [(part, words) for part in parts if (words := _telling(part, name))]
    lost = [
        part for part, words in points if not any(personal.same_word(a, b) for a in words for b in said)
    ]
    few = every or len(points) <= 2
    if len(points) - len(lost) >= (len(points) if few else 0.7 * len(points)):
        lost = []
    elif len(text.split()) >= REWORDED * len(written.split()) and 2 * len(lost) <= len(points):
        # About as long, with most of it there.
        lost = [part for part in lost if not _same_said_otherwise(part, name, told)]
    felt = [part for part in parts if _feelings(part) & unfelt]
    if unfelt and not felt:
        felt = [written]
    return list(dict.fromkeys([*felt, *lost]))


def keeps(text: str, written: str, name: str = "") -> bool:
    """Whether another way of saying what the reader wrote still says it."""
    return not left_out(text, written, name)


def _flat(text: str) -> str:
    return " ".join(_key(word) for word in _WORD.findall(text))


def says_too(written: str, words: str) -> bool:
    """Whether the reader's own message says these very words to be so, and
    nowhere asks, wishes, promises or denies them: "if she sold the car"."""
    words = f" {_flat(words)} "
    so = sum(words in f" {_flat(part)} " for part in claims._so(written, asked=False))
    said = sum(words in f" {_flat(written[a:b])} " for a, b, *_ in claims._clauses(written))
    return bool(words.strip()) and 0 < said == so


def repeats(text: str, words: str) -> bool:
    """Whether a text has these very words in it, one after the other."""
    return f" {_flat(words)} " in f" {_flat(text)} "


# ---------------------------------------------------------------------------
# What is so, and stays so
# ---------------------------------------------------------------------------


class Altered(NamedTuple):
    """Something the reader wrote that another text of it has otherwise.
    `turned`: a yes made a no, or a no a yes, or what one of the two does given
    to the other. Else it is gone. `sure`: no way of saying the same would do
    that."""

    words: str
    turned: bool
    sure: bool


# With a "not" in it, and saying no to nothing.
_NO_ONLY_IN_WORDS = re.compile(
    r"\b(?:can'?t|cannot|can not|could ?n'?t) (?:wait|thank|agree more)\b|\bno (?:worries|problem|doubt|rush|need to thank)\b|"
    # "I shouldn't have snapped": they did, and are sorry.
    r"\bshould(?:n'?t| not) (?:have|ve)\b|"
    r"\bnot only\b|\bwhy not\b|\bnever ?mind\b|\bdon'?t worry\b|\bnot to worry\b",
    re.IGNORECASE,
)
# Said without a "not": "I wish I could come", "unable to come".
_NOT_SO = frozenset("wish unable hardly barely if fail failed instead".split())
_MARKS = re.compile(r"[.,!?;:\n\u2026]")
_CUTS = re.compile(
    r"\b(?:cut|drop|remove|delete|lose|skip|trim|without|leave out|take out|leave off|take off|only|just|no mention|"
    r"(?:don'?t|do not|not) (?:mention|say|include|name|give)|sin|quita|sem|tira|sans|enl[e\u00e8]ve|ohne|senza|togli|zonder)\b",
    re.IGNORECASE,
)
_SHORTENS = re.compile(
    r"\b(?:short\w*|brief\w*|concise|summar\w*|simpl\w*|m[a\u00e1]s cort\w*|mais curt\w*|court\w*|k\u00fcrzer|corto|korter)\b", re.IGNORECASE
)
_ADDS = re.compile(r"^\W*(?:please |pls |also |and )*(?:mention|add|include|also|say|tell|ask)\b", re.IGNORECASE)
_SWAPS = re.compile(r"\b(?:instead|rather|change|replace|swap|make it|move|not)\b", re.IGNORECASE)
_MOVES = re.compile(
    r"\b(?:later|earlier|sooner|move|push|postpone|reschedul\w*|(?:an)?other (?:day|time)|any ?time|different (?:day|time)|when(?:ever)?)\b",
    re.IGNORECASE,
)
_RENAMES = re.compile(r"\b(?:nick ?name|names?|call (?:her|him|them|me|us))\b", re.IGNORECASE)
# "Say it in Spanish": Lisbon is Lisboa there.
_TRANSLATES = re.compile(
    r"\btranslat\w*|\btraduc\w*|\b(?:in|into|to) (?:english|spanish|portuguese|french|german|italian|dutch|\w+ish|\w+ese)\b|"
    r"\b(?:en|em|auf|in) (?:espa\u00f1ol|ingl[e\u00e9]s|portugu[e\u00e9\u00ea]s|fran\u00e7ais|anglais|deutsch|englisch|italiano|inglese)\b",
    re.IGNORECASE,
)
# "Swap who drives": then the other of the two does it.
_OTHER_ONE = re.compile(r"\b(?:swap|switch|reverse|who|other way (?:a)?round|instead of (?:me|you|him|her|them))\b", re.IGNORECASE)
_ANSWERS = re.compile(
    r"\b(?:say (?:yes|no)|a (?:yes|no)|declin\w*|refus\w*|accept\w*|agree\w*|turn \w+ down|opposite|cancel\w*|call (?:it )?off|"
    r"back out|after all|positive|negative)\b",
    re.IGNORECASE,
)


def _days_in(text: str) -> dict[Any, str]:
    return {(day.kind, day.which): text[day.start : day.end] for day in figures.days(text)}


def _numbers_in(text: str) -> dict[Any, str]:
    """By what they come to: "7pm" is "19:00", and "three" is 3."""
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    return {
        (n.value % 12 if n.clock else n.value, n.minutes): text[n.start : n.end] for n in figures.numbers(text)
    }


def _links_in(text: str) -> dict[Any, str]:
    return {w.casefold(): w for w in _WORD.findall(text) if _IS_FIXED.fullmatch(w) and re.search(r"[^\W\d_]", w)}


def _names_in(text: str, name: str) -> dict[Any, str]:
    if claims._language(text) == "de":
        # Every noun has a capital there.
        return {}
    skip = {_key(word) for word in _WORD.findall(name)} | {"i", "im", "ive", "ill", "id"}
    words, gaps = _split(text)
    found = {}
    for n in range(1, len(words)):
        word = re.sub(r"['\u2019]s$", "", words[n])
        if word[0].isupper() and not (word.isupper() and len(word) > 1) and gaps[n].strip(" ,'\"") == "":
            if _key(word) not in skip and _fact(_key(word)) is None and _key(word) not in _COMMON:
                found[_key(word)] = word
    return found


def _denied(text: str) -> tuple[dict[str, str], set[str], int]:
    """The words a "not" stands before, with it; those said without one; and
    how many times it is said."""
    text = _NO_ONLY_IN_WORDS.sub(" , ", text.replace("\u2019", "'"))
    words, gaps = _split(text)
    keys = [_key(word) for word in words]
    noes = _NO - {"no", "nos"} if claims._language(text) == "pt" else _NO
    denied: dict[str, str] = {}
    at: set[int] = set()
    for n, key in enumerate(keys):
        if key not in noes:
            continue
        for m in range(n + 1, min(n + 4, len(keys))):
            if _MARKS.search(gaps[m]):
                break
            if keys[m] in _SMALL or keys[m] in _WHO or keys[m] in noes or len(keys[m]) < 3:
                continue
            denied.setdefault(keys[m], " ".join(words[n : m + 1]))
            at.add(m)
            break
    plain = {
        key for n, key in enumerate(keys)
        if n not in at and key not in noes and not (set(keys[max(0, n - 4) : n]) & (noes | _NOT_SO))
    }
    return denied, plain, sum(key in noes for key in keys)


# What may stand between "I" and what I do.
_BETWEEN = frozenset(
    "will ll would d can could should shall may might must do does did have has had ve going gonna just still also never "
    "not always already really cant dont wont didnt wouldnt couldnt shouldnt havent hasnt to".split()
)
# "I was hurt", "you got paid": done to them, not by them.
_DONE_TO = frozenset("am m are re is was were be been being get got getting feel felt".split())
_PASTS = {
    past: base
    for base, pasts in (
        pair.split(":")
        for pair in (
            "send:sent pay:paid tell:told leave:left find:found lose:lost meet:met sell:sold spend:spent build:built "
            "bring:brought buy:bought make:made take:took,taken do:did,done give:gave,given see:saw,seen "
            "write:wrote,written speak:spoke,spoken break:broke,broken get:got,gotten"
        ).split()
    )
    for past in pasts.split(",")
}
_WILL_DO = re.compile(
    r"\b(?:i|we)(?:'ll| will| shall| need to| have to| must| should|(?:'m| am|'re| are)? (?:going to|gonna)) "
    r"(?:(?:just|also|still|then|soon) )?([a-z]{2,40})",
    re.IGNORECASE,
)


def _who_does(text: str) -> dict[str, tuple[set[str], str]]:
    """What "I" do and "you" do, with the words that say it."""
    words, gaps = _split(text.replace("\u2019", "'"))
    keys = [_key(word) for word in words]
    out: dict[str, tuple[set[str], str]] = {}
    for n, word in enumerate(words):
        who = {"u": "you"}.get(_who(word) or keys[n], _who(word) or keys[n])
        if who not in ("i", "you") or word.casefold().endswith(("'m", "'re")):
            continue
        for m in range(n + 1, min(n + 5, len(keys))):
            if _MARKS.search(gaps[m]) or keys[m] in _DONE_TO:
                break
            if keys[m] in _BETWEEN:
                continue
            if len(keys[m]) >= 3 and keys[m] not in _SMALL and keys[m] not in _WHO:
                out.setdefault(keys[m], (set(), " ".join(words[n : m + 1])))[0].add(who)
            break
    return out


def _one_verb(a: str, b: str) -> bool:
    return personal.same_word(a, b) or _PASTS.get(a, a) == _PASTS.get(b, b)


def _swapped_round(text: str, written: str) -> list[tuple[str, str]]:
    """What the reader does and the other person does in another text, or the
    other way round ("I'll pay you", "you'll pay me"), and what they have done
    that is still to do there: the verb, and the reader's words for it."""
    had, has = _who_does(written), _who_does(text)
    out = [
        (verb, words)
        for verb, (who, words) in had.items()
        for other, (by, _) in has.items()
        if _one_verb(verb, other) and not who & by
    ]
    ahead = {verb.casefold() for verb in _WILL_DO.findall(written.replace("\u2019", "'"))}
    now_ahead = {verb.casefold() for verb in _WILL_DO.findall(text.replace("\u2019", "'"))} - ahead
    for verb, (who, words) in had.items():
        was = _PASTS.get(verb) or (verb if verb.endswith("ed") and len(verb) > 4 else None)
        if not was or "i" not in who or _WILL_DO.search(words):
            continue
        if any(
            was in (will, f"{will}ed", f"{will}d", f"{will}{will[-1]}ed", f"{will[:-1]}ied") for will in now_ahead
        ):
            out.append((verb, words))
    return out


def _things(text: str, name: str) -> dict[str, tuple[str, bool]]:
    """What stands after "my", "the" or "at": things and places, as said, and
    whether the word says something of its own."""
    words, gaps = _split(text)
    telling = _telling(text, name)
    out = {}
    for n in range(1, len(words)):
        key = _key(re.sub(r"['\u2019]s$", "", words[n]))
        if (
            _key(words[n - 1]) in _BEFORE_THINGS and not _MARKS.search(gaps[n])
            and len(key) >= 3 and key not in _SMALL and key not in _WHO and not key.endswith("ing")
            # A day, a number or a link is held to by itself (altered()).
            and _fact(key) is None and not key[0].isdigit() and not _IS_FIXED.fullmatch(words[n])
        ):
            out[key] = f"{words[n - 1]} {words[n]}", key in telling
    return out


def another_thing(text: str, written: str, name: str = "") -> list[str]:
    """The things and places of the reader's message that another text of it
    doesn't name, where it names one they didn't: "my wallet" for "my
    passport". It can be another word for the same, so it is only asked about."""
    said, had = _telling(text, name), _telling(written, name)
    gone = [
        words for key, (words, telling) in _things(written, name).items()
        if telling and not any(personal.same_word(key, word) for word in said)
    ]
    new = any(
        telling and not any(personal.same_word(key, word) for word in had)
        for key, (_, telling) in _things(text, name).items()
    )
    return gone if new else []


def altered(text: str, written: str, how: str = "", name: str = "") -> list[Altered]:
    """The links, numbers, days, names and noes of the reader's message that
    another text of it lost or turned around, but for those that `how`, what
    they asked to be changed, is about. A new one is for core/claims.py."""
    out: list[Altered] = []
    adds = bool(_ADDS.match(how)) and not _SWAPS.search(how)
    if not _CUTS.search(how):
        moves = bool(_MOVES.search(how)) and not adds
        spelled = {figures._NUMBER_WORDS.get(key) for key in map(_key, _WORD.findall(text))}
        text_words = {re.sub(r"['\u2019]s$", "", w) for w in _WORD.findall(text)}
        kept_names = {_key(w): w for w in text_words}
        # "The March trip", "Friday's": named, though no day by itself.
        facts = [fact for word in kept_names if isinstance(fact := _fact(word), tuple)]
        named_days = {(figures.WEEKDAY if kind == "day" else figures.MONTH, (n,)): "" for kind, n in facts}
        for had, has, asked, freed in (
            (_links_in(written), _links_in(text), _links_in(how), bool(re.search(r"\blink\b", how, re.IGNORECASE))),
            (_days_in(written), {**_days_in(text), **named_days}, _days_in(how), moves),
            (
                _numbers_in(written),
                {**_numbers_in(text), **{(n, 0): "" for n in spelled if n}},
                _numbers_in(how),
                moves,
            ),
            (_names_in(written, name), kept_names, _names_in(f"x {how}", name), bool(_RENAMES.search(how) or _TRANSLATES.search(how))),
        ):
            for key, words in had.items():
                if key in has or key in asked or freed or (asked and not adds):
                    continue
                if _key(words) in _flat(how).split():
                    continue
                out.append(Altered(words, False, not _SHORTENS.search(how)))
    denied, plain, noes = _denied(written)
    now_denied, now_plain, now_noes = _denied(text)
    about = set(_flat(how).split())
    if _ANSWERS.search(how):
        return out
    for word, words in denied.items():
        if word in now_plain and word not in now_denied and word not in plain and word not in about:
            out.append(Altered(words, True, True))
    for word, words in now_denied.items():
        if word in plain and word not in denied and word not in now_plain and word not in about:
            out.append(Altered(words, True, True))
    for verb, words in [] if _OTHER_ONE.search(how) else _swapped_round(text, written):
        if not any(_one_verb(verb, word) for word in about):
            out.append(Altered(words, True, True))
    if noes and not now_noes and not any(one.turned for one in out) and denied and not _CUTS.search(how):
        out.append(Altered(next(iter(denied.values())), False, False))
    return out


def left_out_unasked(text: str, written: str, how: str, name: str = "", told: bool = False) -> list[str]:
    """left_out(), but for a point that went with the day, the name or the
    answer they asked to have changed: "Friday" for "make it Saturday"."""
    if _ANSWERS.search(how) or _CUTS.search(how) or _SHORTENS.search(how):
        return []
    wrong = {one.words for one in altered(text, written, how, name)}

    def asked(part: str) -> bool:
        facts = [*altered("", part, "", name)]
        return any(not one.turned and one.words not in wrong and not repeats(text, one.words) for one in facts)

    return [part for part in left_out(text, written, name, told=told) if not asked(part)]


# "Mention I'm free after 3", "make it warmer": how one tells Diadi, not them.
_ORDERS = re.compile(
    r"^\W*(?:please |pls |can you |could you )*(?:mention|say|add|make|tell|ask|include|write|put|change|sound|be|use|"
    r"remove|drop|cut|shorten|swap|replace|fix|turn|rewrite|keep|start|end|open|close|thank|apologi[sz]e|invite)\b",
    re.IGNORECASE,
)


def speaks_of(how: str, words: str) -> bool:
    """Whether what they ask names one of these words."""
    return bool({_key(w) for w in _WORD.findall(how)} & {_key(w) for w in _WORD.findall(words)} - _BEFORE_THINGS)


def is_order(how: str) -> bool:
    """Whether what the reader asks begins as an order to Diadi."""
    return bool(_ORDERS.match(how))


# So many of all their words in both: a word or two apart.
SAME, ALIKE = 0.9, 0.75


def same(a: str, b: str, much: float = SAME) -> bool:
    """Whether two messages are one, but for a word or two. With ALIKE, whether
    someone choosing between them would hardly see a difference."""
    if _flat(a) == _flat(b):
        return True
    one, other = set(_flat(a).split()), set(_flat(b).split())
    return bool(one and other) and len(one & other) >= much * len(one | other)


# ---------------------------------------------------------------------------
# A label that is true
# ---------------------------------------------------------------------------

_SHORTER = re.compile(r"\b(?:short\w*|brief\w*|concise|quicker)\b", re.IGNORECASE)
_LONGER = re.compile(r"\b(?:long|longer|fuller|more detail\w*)\b", re.IGNORECASE)
_OF_A_DAY = re.compile(
    r"\b(?:suggest\w*|propos\w*|offer\w*|names?|naming|gives?|sets?|adds?|picks?|mentions?|asks? for)\b.*\b(?:day|date|time)\b",
    re.IGNORECASE,
)
_A_DAY = re.compile(r"\[|\b(?:today|tonight|tomorrow|weekend|this week|next (?:week|month))\b", re.IGNORECASE)
_A_TIME = re.compile(r"\b(?:time|when|minutes?|hour|o'clock|noon|\d+ ?[ap]m)\b|\d:\d\d", re.IGNORECASE)
_MENTIONS = re.compile(r"^\W*(?:mentions?|mentioning|names?|naming|brings? up|recalls?|adds?|refers? to)\b(.*)", re.IGNORECASE)


def true_label(label: str, text: str, others: Iterable[str]) -> str:
    """How an option is said to differ, or nothing when the option doesn't:
    "Suggests a day" on one that names none."""
    size, sizes = len(text.split()), [len(other.split()) for other in others if other != text]
    if _SHORTER.search(label) and not any(size < 0.9 * other for other in sizes):
        return ""
    if _LONGER.search(label) and not any(size > 1.1 * other for other in sizes):
        return ""
    if _OF_A_DAY.search(label) and not (
        _A_DAY.search(text)
        or figures.days(text)
        or (re.search(r"\btime\b", label, re.IGNORECASE) and _A_TIME.search(text))
    ):
        return ""
    if re.search(r"\bquestion\b", label, re.IGNORECASE) and "?" not in text:
        return ""
    if re.search(r"\bemojis?\b", label, re.IGNORECASE) and not personal._EMOJI.search(text):
        return ""
    named = _MENTIONS.match(label)
    if named and not _OF_A_DAY.search(label):
        of = _telling(named[1], "")
        if of and not any(personal.same_word(a, b) for a in of for b in _telling(text, "")):
            return ""
    return label
