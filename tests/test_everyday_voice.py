"""Everyday drafts sound like the reader: their slang gets through while real
illness doesn't (core/slang.py), and dashes, capitals and exclamation marks are
as they type them to this person (core/personal.py). Everyone and every message
here is made up, and a stand-in answers for the model."""

import asyncio
import json
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import (
    chat_analysis,
    claims,
    figures,
    greetings,
    holiday_messages,
    keep_rules,
    message_drafts,
    moments,
    personal,
    slang,
    talk_coach,
)

NOW = datetime(2026, 12, 10, 17, tzinfo=timezone.utc)
CASES = json.loads((Path(__file__).parent / "data" / "slang.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def today(monkeypatch):
    monkeypatch.setattr(moments, "now", lambda: NOW)


def chat(*lines):
    """("me" or "them", text), a day apart, the last one yesterday."""
    return [
        {
            "message_id": f"x{n}",
            "from_me": who == "me",
            "sent_at": (NOW - timedelta(days=len(lines) + 1 - n)).isoformat(),
            "text": text,
        }
        for n, (who, text) in enumerate(lines, start=1)
    ]


# --- slang --------------------------------------------------------------------


def test_slang_gets_through_and_real_illness_never_more_than_before():
    """620 messages by other hands, 370 of them touching on real illness, most
    worded close to slang. The lists of illness never saw every one; slang may
    not hide another. When first measured, 6 of the 130 whose ids start with U
    slipped by, each hurt in words the lists don't have ("the sight of that
    drip"). A reviewer who had read the rules then got 140 more by them; the
    rules were cut to a short list, which holds back more slang than the first."""
    count: Counter = Counter()
    for case in CASES:
        words = [case["text"], *case["rests_on"]]
        before, now = keep_rules.about_health(*words), slang.about_health(*words)
        assert now or not before or not case["real"], words
        assert before or not now, words
        if not case["real"]:
            count["held before"] += before
            count["held now"] += now
    assert count["held before"] == 167 and count["held now"] <= 85, count


@pytest.mark.parametrize(
    ("text", "rests_on", "held"),
    [
        ("that set was sick", [], False),
        ("Glad you made it!", ["that set was sick"], False),
        ("sick jacket, where's it from", [], False),
        ("sick jacket", [], False),
        ("you had us in stitches", [], False),
        ("can you scan the lease for me", [], False),
        ("what a pain, sorry", [], False),
        # Ill, hurt or treated, however close it sounds.
        ("everyone at the show was sick", [], True),
        ("the drummer was sick so no gig", [], True),
        ("the set was sick but I'm still sick in bed", [], True),
        ("that set was sick", ["been sick all week, missed the gig"], True),
        ("that set was sick, how's your wrist", ["six weeks in plaster lol"], True),
        ("she needed stitches", [], True),
        ("the scan is on tuesday", [], True),
        ("such a pain in my side", [], True),
        ("nan's in good condition after the op", [], True),
        ("it was sick on the carpet again", [], True),
        # The people in a place, not the place.
        ("the whole house was sick last week", [], True),
        ("our flat was sick, all four of us", [], True),
        ("the party was sick after the oysters", [], True),
        ("that place was sick", ["whole table got food poisoning"], True),
        ("your new track is sick", [], False),
        # Fed up with the weather, or with everything: not told apart.
        ("Sick of the rain. Can't do this any more", [], True),
        ("sick of the dark evenings, I don't want to be around for another one", [], True),
        ("I'm sick of living", [], True),
        ("sick of it all, don't want to be here anymore", [], True),
        ("so sick of my own head", [], True),
        ("sick of him hitting me", [], True),
        ("sick of pretending I'm ok", [], True),
        # Each the start of an idiom, and none.
        ("she's got a little rash, watching it overnight", [], True),
        ("in stitches after the dog bite, six of them", [], True),
        ("they want to scan it again", [], True),
        ("can you scan the form for me", [], False),
        ("he starts the special treatment monday", [], True),
        ("this week was mental, he was sectioned", [], True),
        ("such a pain, can't lift the arm", [], True),
        ("mum's in good condition considering", [], True),
        ("he's addicted to that game, sold the car", [], True),
        ("fever dream all night, 39.5", [], True),
        ("bring the sick bowl", [], True),
        ("sick puppy photos", [], True),
        # Found by a reviewer who had read the first rules.
        ("How sick is your mum?", [], True),
        ("I got really sick eating tacos on Saturday", [], True),
        ("kids are sick trip is off", [], True),
        ("Wash the sick jacket at 60", [], True),
        ("Sick bike crash, he's not woken up", [], True),
        ("Sick! Not coming tonight, sorry", [], True),
        ("that looks sick, get it seen", [], True),
        ("the club is sick so no match this weekend", [], True),
        ("Kid's got his chin in stitches", [], True),
        ("I'm in stitches, the glass went right through", [], True),
        ("Woke up with a pain in the neck, can't turn to the left", [], True),
        ("periods are such a pain, I was on the floor again", [], True),
        ("It's not physical, it's mental", [], True),
        ("Estou com a gripe", [], True),
        ("she was addicted to codeine and chocolate", [], True),
        ("They say Tom is in good condition, he can come home Monday", [], True),
        ("I can scan it tomorrow at 20 weeks", [], True),
        ("Hair appointment Friday, going short before it starts coming out", [], True),
        ("a sick game he plays, locks me out at night", [], True),
        ("that week was mental, I was hearing things", [], True),
    ],
)
def test_what_makes_it_slang(text, rests_on, held):
    assert slang.about_health(text, *rests_on) is held


def test_what_is_kept_in_mind_is_read_as_strictly_as_ever():
    assert keep_rules.about_health("that set was sick")
    assert keep_rules.sensitive({"text": "that set was sick", "cites": []}, {})
    # Nor does slang open the door to anything else that stays private.
    assert slang.sensitive("that set was sick", "don't tell anyone but she's pregnant")
    assert slang.sensitive("that set was sick", "I voted for them")
    assert slang.sensitive("that set was sick", "my visa appointment is Monday")
    assert slang.sensitive("Gave up wine for lent the whole family did")
    assert not slang.sensitive("that set was sick", "the ladder you lent me")


# --- as they type it -------------------------------------------------------------

LOWER = chat(
    ("me", "yo you up"),
    ("me", "that set was sick"),
    ("them", "So I'm seeing Priya on Thursday"),
    ("me", "cant wait!!!"),
    ("me", "i'm in!!!"),
    ("me", "omw"),
    ("me", "ok lets do it!!!"),
)
PLAIN = chat(
    ("me", "On my way."),
    ("me", "Yes, seven is fine."),
    ("them", "omg yes!!! — so good!!!"),
    ("me", "I have the keys."),
    ("me", "See you there."),
    ("me", "Thanks, that works."),
)
HYPHENS = chat(
    ("me", "yes - see you there"),
    ("me", "ok no worries"),
    ("me", "late - sorry"),
    ("me", "sounds good"),
    ("me", "all sorted"),
)
DASHES = chat(*(("me", f"Right \u2014 number {n}, done!") for n in range(5)))
ONCE = chat(("me", "WHAT!!!!!"), *(("me", f"ok {n}") for n in range(6)))
FEW = chat(("me", "hi"), ("them", "Hello"))


@pytest.mark.parametrize(
    ("written", "messages", "typed"),
    [
        (
            "That set was sick! I'd love to go again \u2014 Thursday works and I'm free.",
            LOWER,
            "that set was sick!!! i'd love to go again, Thursday works and i'm free",
        ),
        ("Priya said yes! See you on [day]!", LOWER, "Priya said yes!!! see you on [day]!"),
        ("Great! \u2014 are you coming?! can't wait!!!", PLAIN, "Great. Are you coming? Can't wait."),
        ("Yes \u2014 I'll bring it", HYPHENS, "yes - i'll bring it"),
        ("Yes \u2014 I'll bring it", DASHES, "Yes \u2014 I'll bring it"),
        ("Open Mon\u2013Fri, 9\u20135", PLAIN, "Open Mon-Fri, 9-5"),
        # Nothing of a name, a link or an address changes.
        ("P!nk is on! iPhone or eBay?", PLAIN, "P!nk is on. iPhone or eBay?"),
        ("iPhone tickets, Yahoo! has them!", LOWER, "iPhone tickets, Yahoo! has them!!!"),
        ("It's at www.Site.com/A!b!", LOWER, "it's at www.Site.com/A!b!!!"),
        ("Ask J. Smith at St. Pauls. Priya knows", LOWER, "ask J. Smith at St. Pauls. Priya knows"),
        ("Part I will be long", LOWER, "part I will be long"),
        ("It's here, e.g. on Friday. so... maybe", PLAIN, "It's here, e.g. on Friday. So... maybe"),
        ("\u00a320 \u2013 \u00a330, Mon \u2013 Fri, [day]\u2013[day]", PLAIN, "\u00a320-\u00a330, Mon-Fri, [day]-[day]"),
        ("Paris - London on Friday", PLAIN, "Paris - London on Friday"),
        ("What!? Wow!, really", PLAIN, "What? Wow, really"),
        ("Am 3. und 4. ca. zwei Stunden", PLAIN, "Am 3. und 4. ca. zwei Stunden"),
        ("Two things:\n- milk\n- eggs", PLAIN, "Two things:\n- milk\n- eggs"),
        ("I'll bring wine. Can I get you anything?", HYPHENS, "i'll bring wine. can i get you anything?"),
        ("I can't believe he's gone! What a man!", LOWER, "i can't believe he's gone! what a man!"),
        # Not "!.", nor half of a Spanish pair, nor every mark as loud.
        ("Great!! See you!", ONCE, "great! see you"),
        ("\u00a1Hola! \u00bfVienes?", PLAIN, "Hola. \u00bfVienes?"),
        ("Yes! Friday! Wow!", LOWER, "yes!!! friday! wow!"),
        ("So sorry to hear that!", LOWER, "so sorry to hear that!"),
        # Too little to tell by: only the long dash goes.
        ("Yes \u2014 see you there!!", FEW, "Yes, see you there!!"),
    ],
)
def test_a_draft_is_typed_as_they_type(written, messages, typed):
    assert personal.as_written(written, messages, "Ana") == typed
    # Doing it again changes nothing.
    assert personal.as_written(typed, messages, "Ana") == typed


def test_the_model_is_told_too():
    said = personal.voice(LOWER, "Ana")
    assert "- Exclamation marks: in 3 of 6 messages, mostly !!!." in said and "- Dashes: never." in said
    # The other person's are nothing of the reader's.
    assert "- Exclamation marks: never." in personal.voice(PLAIN, "Ana")
    assert "Dashes" not in personal.voice(HYPHENS, "Ana")


# --- through Write, its ideas and the read's suggestions ----------------------------------


class Model:
    def __init__(self, answer):
        self.answer, self.asked = answer, []
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **body):
        self.asked.append(body["messages"][1]["content"])
        said = SimpleNamespace(content=json.dumps(self.answer))
        return SimpleNamespace(choices=[SimpleNamespace(message=said)])


SET = [
    ("me", "you going saturday"),
    ("me", "warehouse again"),
    ("them", "Obviously!"),
    ("me", "that set was sick"),
    ("me", "my ears are gone"),
    ("me", "best night"),
    ("them", "Shall we go to the next one? That set was sick"),
]
ILL = [*SET[:-1], ("them", "I was sick all week so I missed the set, want to go to the next one?")]
WROTE = "Yes \u2014 that set was sick! Let's go to the next one."
TYPED = "yes, that set was sick. let's go to the next one"


def write(monkeypatch, lines, text):
    item = {"text": text, "why": "Plain", "uses": ["m4", "m7"]}
    monkeypatch.setattr(talk_coach, "client", Model({"vague": False, "drafts": [item], "safety": False}))
    made = message_drafts.draft(about="yes to the next one", other="Ana", messages=chat(*lines))
    return [d["text"] for d in asyncio.run(made)["drafts"]]


def ideas(monkeypatch, lines, text):
    item = {
        "kind": "reply", "title": "The next set", "opener": text, "why": "Ana asked about the next one",
        "uses": ["m4", "m7"],
    }
    monkeypatch.setattr(talk_coach, "client", Model({"ideas": [item], "safety": False}))
    message_drafts._ideas_kept.clear()
    made = message_drafts.ideas(partner_id="p", other="Ana", messages=chat(*lines))
    return [i["opener"] for i in asyncio.run(made)["ideas"]]


def suggestions(monkeypatch, lines, text, kind="reach_out"):
    item = {"kind": kind, "reason": "Ana asked.", "draft": text, "cites": ["m4", "m7"]}
    read = {
        "insight": {"text": "You two go out.", "cites": ["m1"]},
        "heated": False, "safety": False, "suggestions": [item],
    }
    result = chat_analysis.parse(json.dumps(read), {f"m{n}": f"x{n}" for n in range(1, 8)})
    made = asyncio.run(chat_analysis.finish(result, chat(*lines), "Ana"))
    return [s["draft"] for s in made["suggestions"]]


@pytest.mark.parametrize("ways", [write, ideas, suggestions])
def test_every_way_to_a_draft(monkeypatch, ways):
    assert ways(monkeypatch, SET, WROTE) == [TYPED]
    # The same words in answer to someone who really was ill.
    assert ways(monkeypatch, ILL, WROTE) == []


def test_nothing_of_one_chat_reaches_another(monkeypatch):
    """How the reader types is taken from the chat at hand alone."""
    loud = chat(*(("me", f"NO WAY!!! Zebedee did it again {n}") for n in range(8)))
    for messages in (loud, chat(*SET)):
        model = Model({"vague": False, "drafts": [{"text": WROTE, "why": "Plain", "uses": []}], "safety": False})
        monkeypatch.setattr(talk_coach, "client", model)
        made = asyncio.run(
            message_drafts.draft(about="yes to the warehouse", other="Ana", messages=messages)
        )
    assert [d["text"] for d in made["drafts"]] == [TYPED]
    assert "Zebedee" not in model.asked[-1] and "!!!" not in model.asked[-1].split("Asked:")[-1]


def test_no_message_takes_long_to_look_through():
    """A laugh of 72 letters took seconds, and every one longer half as much
    again: the whole server stood still meanwhile. Each of these is looked
    through at once, and slang is still seen after a laugh."""
    began = time.perf_counter()
    for text in ("ha" * 300, "Ha" * 80 + " \U0001f602", "yes " * 200, "wow, " * 200, "omg yes " * 100):
        assert slang.without(text) == text
        holiday_messages._hard(text)
    assert time.perf_counter() - began < 2
    for text in ("haha sick!", "omg, yes sick", "yooo sick", "hahahaha, wow sick"):
        assert "sick" not in slang.without(text), text


BLANKS = ("\n", " \n", "\n\n", " ", "\t", "\r\n", "\u2028")


def test_many_blank_lines_are_looked_through_at_once():
    """Each blank line of a long run used to start over on all that follow, so
    a message of a few thousand of them held up the whole server."""
    began = time.perf_counter()
    for blank in BLANKS:
        text = "ok" + blank * 4_000 + "ok"
        assert not slang.about_health(text, "see you")
        slang.without("ok" + blank * 900 + "ok")
        holiday_messages._hard("see you", text)
        cited = [{"message_id": "m1", "from_me": True, "text": text, "sent_at": NOW.isoformat()}]
        holiday_messages._wrong_way_round("Thank you for the cake", cited)
        greetings.says(text, greetings.CHRISTMAS)
        figures.known([text], NOW.date())
    assert time.perf_counter() - began < 5


def test_a_long_message_is_looked_through_once_a_day_for_time_words():
    began = time.perf_counter()
    assert moments.ends("monday " * 5_000, NOW) and moments.ends("ok " * 5_000, NOW) is None
    assert moments.today_ends("tonight " * 5_000, NOW, NOW)
    assert time.perf_counter() - began < 2


def test_what_comes_after_blank_lines_is_still_read():
    for blank in ("\n", "\n\n\n", " \n \n  ", ". ", "\r\n\r\n"):
        assert "sick" not in slang.without(f"Home now{blank}set was sick")
        assert "sick" in slang.without(f"Home now{blank}mum was sick")
        assert holiday_messages._GAVE.search(f"Home now{blank}baked a cake")
        assert holiday_messages._CREDITS.search(f"Home now{blank}you saved the day")
        assert (figures.WEEKDAY, 5) in figures.known([f"Home now{blank}sat works"], NOW.date()).named
        assert greetings.says(f"Home now{blank}merry Christmas!", greetings.CHRISTMAS)
        if not blank.strip():
            # Somebody else's words, quoted.
            quoted = f"Home now\n{blank}> merry Christmas!\nthanks"
            assert not greetings.says(quoted, greetings.CHRISTMAS)


def test_a_long_message_keeps_its_words_for_illness():
    """No slang is taken out of one: its "sick" counts, and what is found in it
    anywhere still holds a message back."""
    long = "We walked along the river and talked. " * 60
    assert slang.about_health(long + "That set was sick")
    assert slang.about_health(long + "Mum is in hospital")
    assert not slang.about_health(long)


def test_a_number_of_thousands_of_digits_is_read():
    """Python won't turn one into a number, and the read failed on it."""
    long = "7" * 5_000
    assert figures.numbers(long)[0].value == int("7" * figures.LONGEST_NUMBER)
    assert figures.known([f"{long} and 12 of us"], NOW.date()).counts
    window = chat(*[("me", "ok")] * 8, ("them", f"call {long}"))
    claims.Basis("", window, [], "Ana", [window[-1]["message_id"]])


def test_a_long_laugh_doesnt_hold_up_a_read():
    window = chat(*[("me", "ok")] * 8, ("them", "ha" * 60))
    draft = {
        "kind": "reply", "reason": "Ana laughed.", "draft": "Glad you liked it!",
        "goal": None, "until": None, "id": "s1", "cites": [window[-1]["message_id"]],
    }
    began = time.perf_counter()
    chat_analysis._draft_rules({"suggestions": [draft], "safety": False}, window, "Ana")
    assert time.perf_counter() - began < 2


def test_a_chat_of_very_long_messages_is_looked_through_quickly():
    """One long message was quick; sixty of them held the server for up to 45
    seconds. Checked is what a model is shown of each, and some more."""
    for said in ("hope ", "a\n", "7/7 ", "I sent it. "):
        long = "The boxes " + said * (10_000 // len(said))
        messages = chat(*[("me" if n % 2 else "them", f"{long}{n}") for n in range(60)])
        began = time.perf_counter()
        window = chat_analysis._window(messages)
        claims.Basis("", window, [], "Ana", [window[-1]["message_id"]])
        holiday_messages._without_card(
            "Wishing you a season filled with joy!", "Merry Christmas", window, "", []
        )
        assert time.perf_counter() - began < 4, said


def test_what_is_checked_of_a_long_message_holds_all_a_model_is_shown():
    for gap in (" " * 900, "\n" * 3_000, " \n\t" * 700):
        (message,) = chat(("them", "one" + gap + "two " * 400))
        (kept,) = chat_analysis._window([message])
        shown = " ".join(message["text"].split())[: chat_analysis.MAX_MESSAGE_CHARS]
        assert " ".join(kept["text"].split()).startswith(shown)
        assert len(kept["text"]) <= chat_analysis.MAX_CHECKED_CHARS
        # A line that ends is still seen to end, and the message kept is untouched.
        assert ("\n" in kept["text"]) is ("\n" in gap)
        assert len(message["text"]) > 2_000
    (short,) = chat(("them", "one\n\n\n  two"))
    assert chat_analysis._window([short]) == [short]
