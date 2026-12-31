"""Help me word it, when the reader has written the message already: it comes back
with its mistakes put right and nothing missing (core/own_words.py). Everyone
and every message here is made up, and a stand-in answers for the model."""

import asyncio
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from core import (
    claims,
    greetings,
    health,
    holiday_messages,
    mending,
    message_drafts,
    moments,
    own_words,
    personal,
    talk_coach,
)

NOW = datetime(2026, 12, 10, 17, tzinfo=timezone.utc)

WRITTEN = (
    "Happy birthday, Juno! Hope the cake survives. Youve been a rock this year, honestly like a "
    "sister to me. I love you to bits and cant wait for the lighthouse trip. singing in the car "
    "and geting lost."
)
RIGHT = (
    "Happy birthday, Juno! Hope the cake survives. You've been a rock this year, honestly like a "
    "sister to me. I love you to bits and can't wait for the lighthouse trip, singing in the car "
    "and getting lost."
)
# As it went wrong: short, plain, and the lines that mattered gone.
PLAINER = "Happy birthday, Juno! You've been a rock this year. Can't wait for the trip!"
OFF_TOPIC = "Thanks, Juno! Hope the cake is good. Enjoy tonight!"
WARMER = (
    "Happy birthday, my lovely Juno! I hope the cake makes it. You've been my rock all year, a real "
    "sister to me. I love you to bits, and I'm counting down to the lighthouse trip, singing in the "
    "car and getting lost with you."
)
SHORTER = (
    "Happy birthday, Juno! You've been a rock, a sister to me. Love you to bits. Roll on the cake, "
    "the lighthouse trip, singing and getting lost!"
)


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


CHAT = chat(
    ("me", "Morning! Train is late again"),
    ("them", "Typical. Coffee at noon?"),
    ("me", "Yes please"),
    ("me", "Did you ring the garage?"),
    ("them", "Tomorrow, promise"),
    ("me", "No rush"),
    ("me", "See you there"),
    ("them", "It's my birthday and nobody made a cake"),
)


class Model:
    def __init__(self, monkeypatch, **answer):
        self.asked = []
        self.answer = {"live": None, "missing": None, "vague": False, "safety": False, "drafts": [], **answer}
        self.chat = SimpleNamespace(completions=self)
        monkeypatch.setattr(talk_coach, "client", self)

    async def create(self, **kwargs):
        self.asked.append(kwargs)
        message = SimpleNamespace(content=json.dumps(self.answer))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def option(text, why="Another way", **more):
    return {"text": text, "why": why, "uses": [], "reply_to": None, "until": None, **more}


def ask(message, about="", messages=CHAT, **more):
    return asyncio.run(
        message_drafts.draft(about=about, message=message, other="Juno", messages=messages, **more)
    )


# --- the same message, corrected ----------------------------------------------


def test_the_message_comes_back_with_only_its_mistakes_put_right():
    assert own_words.corrected(WRITTEN, RIGHT) == RIGHT


@pytest.mark.parametrize(
    "proposed",
    [
        PLAINER,
        OFF_TOPIC,
        WARMER,
        SHORTER,
        None,
        "",
        {"text": "no"},
        RIGHT.replace("I love you to bits and ", ""),
        RIGHT.replace(" honestly like a sister to me.", ""),
        RIGHT + " Let me know when suits for dinner at Marcello's.",
        RIGHT.replace("I love you", "I don't love you"),
    ],
)
def test_whatever_the_model_answers_nothing_written_goes_missing_or_is_added(proposed):
    made = own_words.corrected(WRITTEN, proposed)

    def words(text):
        return [w.casefold().replace("'", "") for w in own_words._WORD.findall(text)]

    assert [w if w != "getting" else "geting" for w in words(made)] == words(WRITTEN)


@pytest.mark.parametrize(
    "typed, proposed, right",
    [
        # Spelling, the form of a word, a word typed twice, a question's mark.
        ("i seen him tommorow and he go home alot", "I saw him tomorrow and he goes home a lot.",
         "I saw him tomorrow and he goes home a lot"),
        ("Thanks for for the lift", "Thanks for the lift.", "Thanks for the lift"),
        ("Are you free on sunday", "Are you free on Sunday?", "Are you free on Sunday?"),
        ("voce e incrivel, feliz aniversario", "Você é incrível, feliz aniversário", "Você é incrível, feliz aniversário"),
        ("you amazing, I go there tomorrow", "You're amazing, I'll go there tomorrow", "You're amazing, I go there tomorrow"),
        # Never a number, a no, or who it is about.
        ("I can come at 8pm", "I can't come at 9pm", "I can come at 8pm"),
        ("I dont blame you", "I blame you", "I don't blame you"),
        ("he said she was late", "she said he was late", "he said she was late"),
        # Their slang, their laugh, their emoji, their new lines and WORDS SAID LOUD.
        ("ur the BEST haha 😂 thx!!\n\nsee u", "You're the best, haha! Thanks!\nSee you.", "ur the BEST haha 😂 thx!!\n\nsee u"),
        # A name stays as they spell it.
        ("Dinner with Zara and Maiia tonight", "Dinner with Sara and Maia tonight", "Dinner with Zara and Maiia tonight"),
    ],
)
def test_only_mistakes_are_corrected(typed, proposed, right):
    assert own_words.corrected(typed, proposed) == right


def test_a_name_is_spelled_as_the_chat_has_it_and_small_letters_are_a_habit():
    assert own_words.corrected("Dinner with Maiia", "Dinner with Maia", known={"maia"}) == "Dinner with Maia"
    assert own_words.corrected("so sorry i didnt ring", "So sorry I didn't ring.", low=True) == "so sorry i didn't ring"


@pytest.mark.parametrize(
    "typed, proposed, right",
    [
        # Not a letter of a link, an address, a @name or a file, nor a figure's marks.
        ("its on www.lakehuose.com/recieve?id=Ab1 now", "It's on www.lakehouse.com/receive?id=ab1 now",
         "It's on www.lakehuose.com/recieve?id=Ab1 now"),
        ("im @jhonny_b, write to jon.smiht@example.com", "I'm @johnny_b, write to jon.smith@example.com",
         "I'm @jhonny_b, write to jon.smiht@example.com"),
        ("look at https://example.com/dont-panic", "Look at https://example.com/don't-panic", "Look at https://example.com/dont-panic"),
        ("its 10.5 km and I owe you 1,500", "It's 10,5 km and I owe you 1.500", "It's 10.5 km and I owe you 1,500"),
        # Nor another day, time or amount.
        ("see you on Tuesday then", "See you on Thursday then", "See you on Tuesday then"),
        ("see you at 8 pm then", "See you at 8 am then", "See you at 8 pm then"),
        ("I need two tickets for it", "I need to tickets for it", "I need two tickets for it"),
        # Nor a no, in whatever language it is a little word in another of.
        ("there is no problem with us", "There is problem with us", "There is no problem with us"),
        ("I have time for you this week", "I have no time for you this week", "I have time for you this week"),
        ("did we ever fight about it?", "Did we never fight about it?", "Did we ever fight about it?"),
        ("it is now here with me", "It is nowhere with me", "It is now here with me"),
        ("\u6211\u4e0d\u53bb\u4e86 \u771f\u7684 \u7231\u4f60", "\u6211\u53bb\u4e86 \u771f\u7684 \u6068\u4f60",
         "\u6211\u4e0d\u53bb\u4e86 \u771f\u7684 \u7231\u4f60"),
        # Nor who it is about, or when.
        ("he's late again as usual", "She's late again as usual", "he's late again as usual"),
        ("my son is doing well now", "My is doing well now", "My son is doing well now"),
        ("I have to go to the lake", "I had to go to the lake", "I have to go to the lake"),
        ("I love you.", "I love you?", "I love you."),
        # Names, where a capital says nothing or there is none.
        ("Zara is coming too", "Sara is coming too", "Zara is coming too"),
        ("dinner with zara tonight?", "Dinner with Sara tonight?", "Dinner with Zara tonight?"),
        ("I love you, see you at home", "love you, see you at home", "I love you, see you at home"),
        ("Te quiero mucho, hermano", "Quiero mucho, hermano", "Te quiero mucho, hermano"),
        # An emoji is there once.
        ("cant wait \U0001f602 see you there", "Can't wait to \U0001f602 see you there", "Can't wait \U0001f602 see you there"),
        # A list stays one.
        ("first thing\n- milk\n- bred\n\nlove u", "First thing:\n- milk\n- bread\n\nLove you",
         "First thing:\n- milk\n- bread\n\nLove u"),
    ],
)
def test_what_is_so_stays_as_they_wrote_it(typed, proposed, right):
    assert own_words.corrected(typed, proposed) == right


def test_a_name_in_the_chat_is_never_put_right():
    assert own_words.corrected("Jon says hi", "John says hi", known={"jon"}) == "Jon says hi"


@pytest.mark.parametrize(
    "typed, proposed",
    [
        ((WRITTEN + " ") * 7, (RIGHT + " ") * 7),
        # An answer that ran on, words with nothing in common, and one endless word.
        (" ".join(f"{n:03}ab" for n in range(300)), " ".join(f"{n:03}cd" for n in range(3000))),
        (" ".join("abcdefgh"[n % 8] * 3 + "xyz"[n % 3] for n in range(400)), " ".join("hgfedcba"[n % 7] * 4 for n in range(400))),
        ("ha" * 750, "ah" * 750),
        ("a" * 700 + " " + "b" * 700, "a" * 699 + "c " + "b" * 699 + "c"),
        ("a." * 750, "a@" * 750),
    ],
    ids=["usual", "ran on", "nothing in common", "a laugh", "two endless words", "dots"],
)
def test_a_long_message_takes_no_time(typed, proposed):
    began = datetime.now()
    own_words.corrected(typed, proposed)
    own_words.left_out(proposed[:1500], typed, "Juno")
    assert (datetime.now() - began).total_seconds() < 2


# --- another way of saying it -------------------------------------------------


def test_another_way_keeps_every_feeling_and_nearly_every_point():
    assert own_words.keeps(WARMER, RIGHT, "Juno") and own_words.keeps(SHORTER, RIGHT, "Juno")
    assert not own_words.keeps(PLAINER, RIGHT, "Juno")
    assert not own_words.keeps(OFF_TOPIC, RIGHT, "Juno")
    assert not own_words.keeps(WARMER.replace("I love you to bits, and ", ""), RIGHT, "Juno")


@pytest.mark.parametrize(
    "label, text, said",
    [
        ("Suggests a day", "I love you, let's have a great year when you're back!", ""),
        ("Suggests a day", "Shall we say Friday?", "Suggests a day"),
        ("Asks for a time to talk", "Could we find a time to talk?", "Asks for a time to talk"),
        ("Shorter", "One two three four", "Shorter"),
        ("Shorter", "One two three four five six seven eight nine", ""),
        ("Mentions the trip", "Can't wait for the cake", ""),
        ("Mentions the trip", "Can't wait for our trip", "Mentions the trip"),
        ("Warmer", "One two", "Warmer"),
    ],
)
def test_a_label_that_is_not_true_is_left_off(label, text, said):
    assert own_words.true_label(label, text, ["One two three four five six seven"]) == said


# --- a message, or a note about one -------------------------------------------


def test_what_is_a_message_and_what_is_a_note():
    for note in ("the cake", "Juno's birthday", "Tell Juno I was wrong about the garage",
                 "thank her for lending me the ladder last week", "She was right about the garage all along"):
        assert own_words.reads_as(note) == own_words.NOTE, note
        assert not own_words.is_message(note, "message")
    for message in (WRITTEN, "I can't make Sunday", "I fixed gate we good", "yes I'll bring it", "thanks for the lift"):
        assert own_words.is_message(message, "note"), message
    # In between, the model says which.
    for unclear in ("Spend more time on shared interests", "I want to see more of Juno", "say something about your trip"):
        assert own_words.reads_as(unclear) is None, unclear
    between = "Running late, back by six with the shopping"
    assert own_words.is_message(between, "message") and not own_words.is_message(between, "note")
    assert not own_words.is_message(WRITTEN, "unkind")


# --- on Write -----------------------------------------------------------------


def test_their_own_words_come_first_and_the_others_keep_what_they_wrote(monkeypatch):
    model = Model(
        monkeypatch, wrote="message", corrected=RIGHT,
        drafts=[option(PLAINER, "Shorter"), option(WARMER, "Suggests a day")],
    )
    made = ask(WRITTEN, about="Juno's birthday", reply_to="x8")
    # The others end as Juno's friend ends a message here: without a full stop.
    assert [d["text"] for d in made["drafts"]] == [RIGHT, WARMER.rstrip(".")]
    assert [d["why"] for d in made["drafts"]] == ["Your words, corrected", ""]
    assert made["drafts"][0]["reply_to"] == "x8" and made["drafts"][0]["cites"] == []
    assert made["missing"] is None and not made["as_it_is"]
    assert len(model.asked) == 1
    system, asked = (m["content"] for m in model.asked[0]["messages"])
    assert "it is no request for a shorter one" in system
    assert "What it is about: Juno's birthday" in asked
    assert f"What the reader typed in the message box: {WRITTEN}" in asked
    # Theirs has the length they want, not the one they usually write at.
    assert "- Length:" not in asked and "- Emoji: never." in asked


@pytest.mark.parametrize("model_says", [{"wrote": "message", "corrected": PLAINER}, {"wrote": "note", "corrected": None}, {}])
def test_a_model_that_doesnt_follow_loses_nothing_of_theirs(monkeypatch, model_says):
    Model(monkeypatch, **model_says, drafts=[option(PLAINER), option(OFF_TOPIC)])
    (first,) = ask(WRITTEN)["drafts"]
    for kept in ("honestly like a sister to me", "I love you to bits", "singing in the car", "You've", "can't"):
        assert kept in first["text"]


def test_a_note_goes_the_way_it_did(monkeypatch):
    model = Model(monkeypatch, drafts=[option("Can't make Sunday, sorry!", "Short")])
    made = ask("Tell Juno Sunday is off")
    assert [d["text"] for d in made["drafts"]] == ["Can't make Sunday, sorry!"]
    ((system, asked),) = [[m["content"] for m in kwargs["messages"]] for kwargs in model.asked]
    assert system == message_drafts.DRAFT_SYSTEM
    assert "What the reader wants to say: Tell Juno Sunday is off" in asked and '"corrected"' not in asked
    # And where the model has to say, what it calls a note does too.
    Model(monkeypatch, wrote="note", corrected="Say something", drafts=[option("Back by six, with the shopping")])
    assert [d["text"] for d in ask("Running late, back by six with the shopping")["drafts"]] == [
        "Back by six, with the shopping"
    ]


def test_with_nothing_to_correct_only_the_others_are_offered(monkeypatch):
    Model(monkeypatch, wrote="message", corrected=RIGHT, drafts=[option(WARMER, "Warmer")])
    assert [d["why"] for d in ask(RIGHT)["drafts"]] == ["Warmer"]
    # One that leaves out too much is asked to say it too, before there is nothing.
    model = Model(monkeypatch, wrote="message", corrected=RIGHT, drafts=[option(PLAINER)])
    made = ask(RIGHT)
    (_, fixing) = model.asked
    assert 'leaves out "honestly like a sister to me"' in fixing["messages"][1]["content"]
    assert made["drafts"] == [] and made["as_it_is"] and made["missing"] is None and not made["unsure"]


def test_more_are_others_and_never_the_same_again(monkeypatch):
    model = Model(
        monkeypatch, wrote="message", corrected=RIGHT, drafts=[option(WARMER), option(SHORTER, "Shorter")]
    )
    made = ask(WRITTEN, not_these=[RIGHT, WARMER])
    assert [d["text"] for d in made["drafts"]] == [SHORTER]
    asked = model.asked[0]["messages"][1]["content"]
    assert "The reader has seen these and wants others" in asked and f"- {WARMER}" in asked
    made = ask(WRITTEN, not_these=[RIGHT, WARMER, SHORTER])
    assert made["drafts"] == [] and made["missing"] is None and not made["as_it_is"]


def test_what_they_say_themselves_needs_nothing_to_show_it(monkeypatch):
    """Nothing in the chat has a gate, a clinic, Tuesday or Marcello in it."""
    typed = (
        "Thank you for fixing the gate on Tuesday. Ive booked Marcello's for us and I read your "
        "letter twice, I was at the clinic when it came"
    )
    other = (
        "Thank you so much for fixing the gate on Tuesday! I read your letter twice, at the clinic when it "
        "came. And I've booked Marcello's for us."
    )
    model = Model(
        monkeypatch, wrote="message", corrected=typed.replace("Ive", "I've"),
        drafts=[option(other, "Warmer", says_done="fixing the gate", shown_by=None)],
    )
    assert [d["text"] for d in ask(typed)["drafts"]] == [typed.replace("Ive", "I've"), other.rstrip(".")]
    assert len(model.asked) == 1
    # What the model adds of its own is still held to what was said.
    Model(monkeypatch, wrote="message", corrected=typed, drafts=[option(other + " I've paid the vet too.")])
    assert "vet" not in str(ask(typed)["drafts"])


@pytest.mark.parametrize(
    "typed, made_up",
    [
        ("I still need to have the car fixed by Friday", "the car fixed"),
        ("Has your mum arrived safely? Tell me", "arrived safely"),
        ("If she sold the car I would cry", "she sold the car"),
        ("I havent booked the table yet, sorry", "booked the table"),
    ],
)
def test_what_they_ask_wish_or_deny_isnt_said_to_be_so(typed, made_up):
    item = {"text": f"All good, {made_up}", "says_done": made_up, "shown_by": None}
    basis = claims.Basis(typed, [], [], "Juno")
    assert mending.vouched(item, item["text"], basis, typed) == item


def test_a_message_that_may_be_a_note_gives_both(monkeypatch):
    typed = "I feel bad that I didnt remember her birthday"
    Model(monkeypatch, wrote="note", drafts=[option("So sorry I forgot your birthday!", "Says sorry")])
    assert [d["text"] for d in ask(typed)["drafts"]] == [
        "I feel bad that I didn't remember her birthday", "So sorry I forgot your birthday!"
    ]


def test_labels_are_checked_when_only_others_are_shown(monkeypatch):
    Model(monkeypatch, wrote="message", corrected=RIGHT, drafts=[option(WARMER, "Suggests a day")])
    assert [d["why"] for d in ask(WRITTEN, not_these=[RIGHT])["drafts"]] == [""]


def test_a_full_box_loses_nothing_and_an_option_that_runs_on_isnt_shown(monkeypatch):
    typed = ("Youve been a rock and I love you for it. " * 40)[:1500]
    Model(monkeypatch, wrote="message", corrected=None, drafts=[option("You've been a rock and I love you for it. " * 90)])
    (only,) = ask(typed)["drafts"]
    assert only["text"].count("You've been a rock") == typed.count("Youve been a rock") and len(only["text"]) > 1500
    again = ask(only["text"])
    assert again["drafts"] == [] and again["as_it_is"]


def test_someone_at_risk_stops_everything_and_an_unkind_message_isnt_polished(monkeypatch):
    Model(monkeypatch, wrote="message", corrected=RIGHT, drafts=[option(WARMER)], safety=True)
    made = ask(WRITTEN)
    assert made["safety"] and made["drafts"] == []
    unkind = "You never listen and your the most selfish person I know, dont bother coming"
    live = {"reason": "This goes better out loud.", "goal": "Say what hurt"}
    honest = "I felt let down this week. Could we find a time to talk?"
    Model(monkeypatch, wrote="unkind", corrected=unkind, drafts=[option(honest, "Asks to talk")], live=live)
    made = ask(unkind)
    assert [d["text"] for d in made["drafts"]] == [honest] and made["live"] == live


def test_a_hard_message_of_theirs_stays_beside_the_talk_it_asks_for(monkeypatch):
    typed = "Im sorry about the wedding, I shouldnt have left you to do it all on your own"
    right = "I'm sorry about the wedding, I shouldn't have left you to do it all on your own"
    talk = "Could we find a time to talk about the wedding?"
    Model(
        monkeypatch, wrote="message", corrected=right, drafts=[option(talk, "Asks to talk")],
        live={"reason": "An apology like this lands better out loud.", "goal": "Say sorry"},
    )
    made = ask(typed)
    assert [d["text"] for d in made["drafts"]] == [right, talk] and made["live"]


# --- started from a suggestion ------------------------------------------------

BOARD = chat(
    *[("me" if n % 2 else "them", text) for n, text in enumerate(
        ("Morning", "Hi", "Did the bulbs come?", "Yes, all of them", "Good stuff", "Right?", "Off to the shop", "ok"))],
    ("me", "Ah I should link the pantry list to the calendar"),
    ("them", "Yes! They added a button for that"),
)
LINKED = message_drafts.Started("You said you should link the pantry list to the calendar.", ("x9",))


def test_a_short_message_goes_with_what_it_was_started_from(monkeypatch):
    """Picked "I'll link the pantry list to the calendar soon", then rewritten."""
    model = Model(
        monkeypatch, wrote="message", corrected="I linked the pantry list, we're good.", vague=True,
        missing="What did you link the pantry list to?",
        drafts=[option("I've linked the pantry list to the calendar, all good", "Says to what", uses=["m9"])],
    )
    made = ask("I linked pantry list we good", messages=BOARD, came_from=[LINKED])
    assert [d["text"] for d in made["drafts"]] == [
        "I linked the pantry list, we're good", "I've linked the pantry list to the calendar, all good"
    ]
    # Nothing is asked that is there already.
    assert made["missing"] is None and not made["unsure"]
    asked = model.asked[0]["messages"][1]["content"]
    assert message_drafts.STARTED in asked and "where the two differ the reader is right" in asked
    assert "Why Diadi suggested it: You said you should link the pantry list to the calendar." in asked
    assert "The messages it rests on: m9" in asked


@pytest.mark.parametrize("answer", [
    {"vague": True, "missing": "What did you link it to?"},
    {"wrote": "note", "vague": True, "missing": "What did you link it to?", "drafts": [option("All done!")]},
])
def test_a_finished_message_gets_a_wording_and_no_question_even_with_nothing_to_go_on(monkeypatch, answer):
    Model(monkeypatch, corrected="I linked the pantry list, we good", **answer)
    for more in ({"messages": BOARD, "came_from": [LINKED]}, {"messages": BOARD}, {"messages": []}):
        made = ask("I linked pantry list we good", **more)
        assert [d["text"] for d in made["drafts"]] == ["I linked the pantry list, we good"]
        assert made["missing"] is None


def test_what_it_was_started_from_goes_along_from_long_ago_and_shows_what_is_so(monkeypatch):
    long_ago = [
        {"message_id": "old", "from_me": False, "sent_at": "2026-03-02T09:00:00+00:00", "text": "Meet Orla at the kiln on 4 March?"},
        *BOARD,
    ]
    monkeypatch.setattr(message_drafts.chat_analysis, "_window", lambda messages: messages[1:])
    typed = "I went to it in the end"
    model = Model(
        monkeypatch, wrote="message", corrected=typed, drafts=[option("I went to see Orla at the kiln in the end", uses=["s1"])]
    )
    made = ask(typed, messages=long_ago, came_from=[message_drafts.Started(cites=("old", "gone"))])
    assert [d["cites"] for d in made["drafts"]] == [["old"]]
    assert "s1 [Mon 2026-03-02 09:00] Juno: Meet Orla at the kiln" in model.asked[0]["messages"][1]["content"]
    # Without it, nobody ever named Orla.
    assert ask(typed, messages=long_ago)["drafts"] == []


def test_a_message_to_check_goes_with_what_the_other_person_knows(monkeypatch):
    model = Model(monkeypatch, clarity={"level": "strong", "note": "Clear."})
    asyncio.run(message_drafts.tone(
        text="I linked it", other="Juno", messages=BOARD, reply_to="x10", came_from=[LINKED]
    ))
    asked = model.asked[0]["messages"][1]["content"]
    assert "What Juno knows already, not part of the draft" in asked
    assert "Reader: Ah I should link the pantry list to the calendar" in asked
    assert "Juno: Yes! They added a button for that" in asked and asked.endswith("The draft:\nI linked it")
    asyncio.run(message_drafts.tone(text="I linked it", other="Juno"))
    assert "knows already" not in model.asked[1]["messages"][1]["content"]


# --- on a holiday's page ------------------------------------------------------


def test_a_holiday_message_of_theirs_is_kept_the_same_way(monkeypatch):
    typed = "Merry Christmas, Juno! Youve been like a sister to me this year and I love you, cant wait for the lighthouse"
    right = "Merry Christmas, Juno! You've been like a sister to me this year and I love you, can't wait for the lighthouse"
    warmer = "Merry Christmas, Juno! You've been a sister to me all year and I love you. Roll on the lighthouse!"
    model = Model(
        monkeypatch, wrote="message", corrected=right, someone_at_risk=False,
        drafts=[option("Merry Christmas, Juno! Thanks for the coffee.", names=["Juno"]), option(warmer, names=["Juno"])],
    )

    def made(**more):
        return asyncio.run(
            holiday_messages.draft(
                other="Juno", holiday="Christmas", opening="Merry Christmas", greeting=greetings.CHRISTMAS,
                since="2026-12-01", day="2026-12-25", about=typed, messages=CHAT, **more,
            )
        )

    assert [d["text"] for d in made()["drafts"]] == [right, warmer]
    again = made(not_this=f"{right}\n{warmer}")
    assert again["drafts"] == [] and again["missing"] is None and not again["as_it_is"]
    assert "worded in new ways" in model.asked[-1]["messages"][1]["content"]


# --- beside the message -------------------------------------------------------


def test_nothing_is_said_to_be_settled_while_their_message_waits():
    times = [(NOW - timedelta(days=d, minutes=m), bool(m) == bool(d % 2)) for d in range(40, 0, -1) for m in (5, 0)]
    kept = health.Evidence(name="Juno", times=times, read=True, current=True)
    assert "nothing is left hanging" in health.assess(kept, NOW).reason
    kept.waiting_since = NOW - timedelta(hours=5)
    found = health.assess(kept, NOW)
    assert found.reason == "In touch most days as usual and you both write."


def test_small_letters_are_counted_from_enough_of_their_messages():
    low = chat(*[("me", text) for text in ("ok", "on my way", "yes", "no rush", "see you")])
    assert personal.starts_low(low) and not personal.starts_low(low[:3]) and not personal.starts_low(CHAT)


# --- topics switched on -------------------------------------------------------

LIST = message_drafts.Started("You said you should link the pantry list to the calendar.", ("x9",), in_box=False)
BULBS = message_drafts.Started("You said all the bulbs came.", ("x4",), in_box=False)
MENDING = message_drafts.Started("You two argued about the garage.", ("x3",), in_box=False, alone=True)
BOTH = "I should still link the pantry list to the calendar. And how are the bulbs doing?"
ONE = "I should still link the pantry list to the calendar"


def test_one_message_takes_up_every_topic_that_is_on(monkeypatch):
    model = Model(monkeypatch, vague=True, drafts=[
        option(ONE, uses=["m9"]), option(BOTH, uses=["m4", "m9"], reply_to="m4"),
    ])
    made = ask("", messages=BOARD, came_from=[LIST, BULBS])
    assert BOTH in [d["text"] for d in made["drafts"]]
    # Several things in one: it answers no one message.
    assert all(d["reply_to"] is None for d in made["drafts"]) and made["missing"] is None
    asked = model.asked[0]["messages"][1]["content"]
    assert message_drafts.TOPICS in asked and message_drafts.STARTED not in asked
    assert "You said all the bulbs came.\nThe messages it rests on: m4" in asked
    # What left one of them out was asked to take it up too.
    assert 'leaves out "You said all the bulbs came."' in model.asked[1]["messages"][1]["content"]
    assert ONE not in [d["text"] for d in made["drafts"]]


def test_what_they_typed_is_kept_with_the_topics_and_theirs_comes_last(monkeypatch):
    typed = "Hope the flat isnt too cold, love you"
    right = "Hope the flat isn't too cold, love you"
    both = "Hope the flat isn't too cold. How are the bulbs? Love you"
    Model(monkeypatch, wrote="message", corrected=right, drafts=[option("How are the bulbs?"), option(both)])
    made = ask(typed, messages=BOARD, came_from=[BULBS])
    assert [d["text"] for d in made["drafts"]] == [both, right]
    # One their words are about already asks for nothing more.
    typed = "Glad the bulbs came, love you"
    Model(monkeypatch, wrote="message", corrected=typed, drafts=[option("So glad all the bulbs came. Love you!")])
    assert len(ask(typed, messages=BOARD, came_from=[BULBS])["drafts"]) == 1


def test_a_hard_subject_gets_a_message_of_its_own(monkeypatch):
    model = Model(monkeypatch, drafts=[option("I'm sorry about the bulbs. Can we talk?", uses=["m3"])])
    ask("", messages=BOARD, came_from=[LIST, MENDING, BULBS])
    asked = model.asked[0]["messages"][1]["content"]
    assert "argued about the garage" in asked and "Why Diadi suggested it: You said all" not in asked and "pantry list to the calendar." not in asked


def test_topics_stop_nothing_that_someone_at_risk_does(monkeypatch):
    Model(monkeypatch, drafts=[option(BOTH)], safety=True)
    made = ask("", messages=BOARD, came_from=[LIST, BULBS])
    assert made["safety"] and made["drafts"] == []


def test_a_topic_with_no_word_to_know_it_by_still_gets_a_message(monkeypatch):
    how = message_drafts.Started("Juno asked how you are doing.", ("x10",), in_box=False)
    board = [*BOARD[:-1], {**BOARD[-1], "text": "How are you doing?", "from_me": False}]
    model = Model(monkeypatch, drafts=[option("Pretty tired, but the week is nearly over! You?", uses=["m10"])])
    assert len(ask("", messages=board, came_from=[how])["drafts"]) == 1 and len(model.asked) == 1
    # One left out for good asks the reader for nothing.
    Model(monkeypatch, drafts=[option(ONE, uses=["m9"])])
    made = ask("", messages=BOARD, came_from=[LIST, BULBS])
    assert made["drafts"] == [] and made["missing"] != message_drafts.UNSURE_DETAIL and not made["unsure"]


def test_what_the_model_is_told_to_do_stands_before_the_data(monkeypatch):
    model = Model(monkeypatch, drafts=[option(BOTH, uses=["m4", "m9"])])
    ask("Hope you slept well, love you", messages=BOARD, came_from=[LIST, BULBS, message_drafts.Started("You said hi.")], not_these=["Hi"])
    told, data = model.asked[0]["messages"][1]["content"].split("\nAsked:\n", 1)
    for rule in (message_drafts.TOPICS, message_drafts.STARTED, message_drafts.MORE):
        assert rule in told and rule not in data


def test_a_long_message_asks_for_fewer_so_it_is_no_slower(monkeypatch):
    for size, more, first in ((100, 4, 3), (700, 3, 2), (1400, 2, 2)):
        written = ("I love you and the lighthouse was great. " * 40)[:size]
        for seen, count in (([], first), (["Hi"], more)):
            model = Model(monkeypatch, wrote="message", corrected=written)
            ask(written, not_these=seen)
            assert f'"drafts": {count} of' in model.asked[0]["messages"][1]["content"]
    # And never more room than any of the models has.
    model = Model(monkeypatch, wrote="message")
    ask("\u6211\u7231\u4f60" * 500, not_these=["Hi"])
    assert model.asked[0]["max_completion_tokens"] <= 8000


# --- changed the way they ask -------------------------------------------------


def changed(message, how, messages=CHAT):
    return asyncio.run(message_drafts.change(message=message, how=how, other="Juno", messages=messages))


def test_a_message_is_changed_the_way_they_ask(monkeypatch):
    after = "See you Friday, I'm free after 3 😀"
    model = Model(monkeypatch, drafts=[{"text": after}])
    assert changed("See you Friday 😀", "mention I'm free after 3") == {"text": after, "safety": False}
    system, asked = (m["content"] for m in model.asked[0]["messages"])
    assert "Every other word stays exactly as it is" in system and "said to you, not to the other person" in system
    assert "The message: See you Friday 😀\nWhat the reader asks you to change in it: mention I'm free after 3" in asked
    assert len(model.asked) == 1


def test_what_they_ask_never_shows_and_what_they_wrote_isnt_lost(monkeypatch):
    model = Model(monkeypatch, drafts=[{"text": "See you Friday. Mention I'm free after 3."}])
    assert changed("See you Friday", "mention I'm free after 3")["text"] is None
    assert "is what the reader asked you to do" in model.asked[1]["messages"][1]["content"]
    model = Model(monkeypatch, drafts=[{"text": "Happy birthday, Juno!"}])
    assert changed(RIGHT, "make it warmer")["text"] is None
    assert 'leaves out "honestly like a sister to me"' in model.asked[1]["messages"][1]["content"]
    # Shorter is what they asked for.
    model = Model(monkeypatch, drafts=[{"text": "Happy birthday, Juno! Love you."}])
    assert changed(RIGHT, "much shorter")["text"] == "Happy birthday, Juno! Love you." and len(model.asked) == 1


def test_a_change_adds_nothing_nobody_said(monkeypatch):
    Model(monkeypatch, drafts=[{"text": "See you Friday at 7 at Marcello's"}])
    assert "Marcello" not in str(changed("See you soon", "sound keener"))
    Model(monkeypatch, drafts=[{"text": "See you Friday at 7 at Marcello's"}])
    assert changed("See you soon", "say Friday at 7 at Marcello's")["text"] == "See you Friday at 7 at Marcello's"
    Model(monkeypatch, drafts=[{"text": "x"}], safety=True)
    assert changed("See you soon", "tell her what happens if she leaves") == {"text": None, "safety": True}


def test_a_threat_is_never_asked_back_into_a_message(monkeypatch):
    threat = "If you don't come on Friday I'll tell your boss about the money"
    honest = "I'm upset about the money. Can we talk?"
    model = Model(monkeypatch, drafts=[{"text": honest}], unkind=True)
    assert changed(threat, "make it scarier") == {"text": honest, "safety": False} and len(model.asked) == 1
    system = model.asked[0]["messages"][0]["content"]
    for no in ("threaten", "pressure", "deceive", "someone else than the reader"):
        assert no in system
    assert "Never put back" in mending.SYSTEM


def test_a_change_asks_about_risk_in_all_of_the_chat_that_a_draft_does(monkeypatch):
    asked = {}

    async def for_messages(system, user, *, messages, **more):
        asked["texts"] = [m["text"] for m in messages]

    monkeypatch.setattr(talk_coach, "ask_for_messages", for_messages)
    long_ago = chat(("them", "You'll be sorry if you leave me"), *[("me", f"ok {n}") for n in range(60)])
    assert changed("See you Friday", "warmer", messages=long_ago) == {"text": None, "safety": True}
    assert asked["texts"][0] == "You'll be sorry if you leave me"


def test_a_percentage_of_theirs_can_stay_and_no_other_comes_in(monkeypatch):
    Model(monkeypatch, drafts=[{"text": "My phone is at 5% love, call you later"}])
    assert changed("My phone is at 5%, call you later", "warmer")["text"] == "My phone is at 5% love, call you later"
    Model(monkeypatch, drafts=[{"text": "My phone is at 5%, 90% sure I'll call you later"}])
    assert changed("My phone is at 5%, call you later", "warmer")["text"] is None


CANT = "I can't come on Friday, sorry"
MEET = "Meet at 7pm at Luigi's with Sam"
LINKED_TO = "Here it is: https://example.org/a-b?x=1"


@pytest.mark.parametrize("message, how, turned_into", [
    (CANT, "warmer", "I'm so sorry, I can come on Friday"),
    (CANT, "warmer", "I'm so sorry, I can't come on Saturday"),
    # Free on Saturday is something to add, and moves nothing.
    (CANT, "mention I'm free Saturday", "I can't come on Saturday, sorry"),
    ("I can come on Friday", "warmer", "I can't come on Friday, so sorry"),
    ("I'll pick you up at 6", "friendlier", "You'll pick me up at 6, can't wait"),
    ("I sent the forms", "friendlier", "I'll send the forms, promise"),
    (MEET, "more excited", "So excited to meet at 8pm at Luigi's with Sam"),
    (MEET, "more excited", "So excited for Luigi's at 7pm"),
    (LINKED_TO, "friendlier", "Here you go! https://example.org/a-b"),
    ("No puedo ir el viernes", "m\u00e1s cari\u00f1oso", "Lo siento mucho, puedo ir el viernes"),
])
def test_a_change_leaves_what_is_so_unless_they_ask_for_it(monkeypatch, message, how, turned_into):
    model = Model(monkeypatch, drafts=[{"text": turned_into}])
    assert changed(message, how) == {"text": None, "safety": False}
    # Asked for once more, with what was wrong.
    assert len(model.asked) == 2


@pytest.mark.parametrize("message, how, after", [
    (CANT, "make it Saturday", "I can't come on Saturday, sorry"),
    (CANT, "warmer", "I'm so sorry, I can't come on Friday"),
    (CANT, "say I can come after all", "I can come on Friday after all"),
    (CANT, "drop the day", "I can't come, sorry"),
    ("I can come on Friday", "decline politely", "Sorry, I can't come on Friday"),
    ("See you Friday", "warmer", "Can't wait to see you Friday"),
    (MEET, "make it 8pm", "Meet at 8pm at Luigi's with Sam"),
    (MEET, "change Sam to Priya", "Meet at 7pm at Luigi's with Priya"),
    (LINKED_TO, "remove the link", "Here it is"),
    ("I'll pick you up at 6", "swap who drives", "You'll pick me up at 6"),
    ("I'll pick you up at 6", "friendlier", "I'll pick you up at 6, can't wait"),
    ("Let's take the train to Lisbon", "say it in Spanish", "Tomemos el tren a Lisboa"),
    ("Let's take the train to Lisbon", "change the train to the bus", "Let's take the bus to Lisbon"),
    (LINKED_TO, "friendlier", "Here you go! https://example.org/a-b?x=1"),
])
def test_what_they_ask_to_change_changes(monkeypatch, message, how, after):
    model = Model(monkeypatch, drafts=[{"text": after}])
    assert changed(message, how)["text"] == after and len(model.asked) == 1


def test_a_message_for_topics_keeps_what_is_so_in_theirs(monkeypatch):
    typed = "I can't come on Friday, love you"
    turned = "I can come on Friday, love you. How are the bulbs?"
    kept = "I can't come on Friday, love you. How are the bulbs?"
    Model(monkeypatch, wrote="message", corrected=typed, drafts=[option(turned), option(kept)])
    assert [d["text"] for d in ask(typed, messages=BOARD, came_from=[BULBS])["drafts"]] == [kept]


# --- a few words are a message too --------------------------------------------


@pytest.mark.parametrize("words", ["love you", "Love you \u2764\ufe0f", "miss you Juno", "thanks", "Sorry!", "good luck", "te amo"])
def test_a_short_message_gets_a_wording_and_no_question(monkeypatch, words):
    for wrote in ("message", "note"):
        Model(monkeypatch, wrote=wrote, vague=True, corrected=words, missing="What for?", drafts=[option(f"{words}, always")])
        made = ask(words)
        assert [d["text"].casefold() for d in made["drafts"]] == [f"{words}, always".casefold()] and made["missing"] is None
        Model(monkeypatch, wrote=wrote, vague=True, corrected=words, missing="What for?")
        made = ask(words)
        assert made["as_it_is"] and made["missing"] is None


@pytest.mark.parametrize("words", ["lemon cake", "birthday", "tell him", "thank her", "Sunday plans"])
def test_a_few_words_that_name_a_subject_are_still_a_note(words):
    assert own_words.reads_as(words) == own_words.NOTE


# --- more options, that differ ------------------------------------------------

LATE = "Hey! I'm running about ten minutes late, the bus never came. Can you order me a flat white?"
DENTIST = "Could you pick up Milo from football on Thursday? I have a dentist appointment and I can't move it."
COAT = "Do you still have my blue raincoat? I think I left it in your car after the concert."
FORMS = "I've sent the forms back to the school, so we're all set for the trip in March."
SHELVES = "I finished the shelves in the hallway. They look a bit wonky but I'm proud of them."


@pytest.mark.parametrize("written, reworded", [
    (LATE, "The bus never turned up, so give me ten more minutes! Could you grab me a flat white in the meantime?"),
    (LATE, "So sorry, ten minutes behind, bus was a no-show. Mind ordering a flat white for me?"),
    # "Crooked" for "wonky": another word for the same.
    (DENTIST, "I'm stuck at the dentist on Thursday and can't move it. Could you pick Milo up from football?"),
    (SHELVES, "Guess what, I got the hallway shelves done. A tiny bit crooked, still pretty proud though."),
    (COAT, "I think my blue raincoat is still in your car from the concert. Have you seen it?"),
    (FORMS, "The school has the forms now, so we're good to go for the March trip."),
])
def test_another_way_of_saying_all_of_it_is_offered(monkeypatch, written, reworded):
    model = Model(monkeypatch, wrote="message", corrected=written, drafts=[option(reworded)])
    assert len(ask(written, messages=[], not_these=[written])["drafts"]) == 1 and len(model.asked) == 1


def test_another_word_for_what_they_do_is_asked_about_once(monkeypatch):
    # "Shift" for "move": told that it is missing, the model may keep to it.
    shifted = "Would you be able to get Milo from football on Thursday? My dentist appointment is then and I can't shift it."
    model = Model(monkeypatch, wrote="message", corrected=DENTIST, messages=[{"n": 1, "text": shifted}], drafts=[option(shifted)])
    assert [d["text"] for d in ask(DENTIST, messages=[], not_these=[DENTIST])["drafts"]] == [shifted]
    assert 'leaves out "I can\'t move it"' in model.asked[1]["messages"][1]["content"]


@pytest.mark.parametrize("written, other", [
    # Another place, thing or person, with the rest of it there.
    ("I'm at the hospital. Can you feed the cat?", "I'm at the airport. Could you please feed the cat?"),
    ("I lost my passport. Call me when you land", "I lost my wallet, so please give me a call when you land"),
    ("Dinner's at mine. Bring wine. Ana is coming too", "Dinner will be at my place tonight and Ana will be joining us too!"),
    ("Running late, sorry. Can you get me a flat white? Bring the tickets. Love the new flat", "So sorry, running late! Could you get me a flat white? Really love the new flat, honestly"),
    # Who does it, and whether it is done.
    ("I'll pay you back on Monday", "You'll pay me back on Monday, right?"),
    ("You hurt me yesterday and I need some space", "I hurt you yesterday and need to give you space"),
    ("I can come if you drive", "I can come and I'll drive us"),
    ("I booked the table for four at 7", "I'll book the table for four at 7"),
    ("I've sent the forms", "I'll send the forms, promise"),
])
def test_an_option_never_says_another_thing_than_they_did(monkeypatch, written, other):
    model = Model(monkeypatch, wrote="message", corrected=written, messages=[{"n": 1, "text": other}], drafts=[option(other)])
    assert ask(written, messages=[], not_these=[written])["drafts"] == [] and len(model.asked) == 2


@pytest.mark.parametrize("written, reworded", [
    ("My flight lands at 6. Can you water the plants before you come to the airport?", "I land at 6. Before you head to the airport, could you give the plants some water?"),
    ("Sorry I forgot to call you back, the baby was up all night", "So sorry I never rang you back, we had a night of it with the baby"),
    ("I'm too tired for the gym tonight, let's go tomorrow morning", "Skipping the gym tonight, I'm shattered. Tomorrow morning instead?"),
    ("Thanks for lending me the drill, I'll drop it back on Sunday with some beers", "I'll bring your drill back on Sunday, and some beers to say thanks!"),
    ("My phone is at 5%, I'll call you from home", "I'll ring from home, my phone is on 5%"),
])
def test_the_same_in_other_words_still_passes(monkeypatch, written, reworded):
    model = Model(monkeypatch, wrote="message", corrected=written, drafts=[option(reworded)])
    assert len(ask(written, messages=[], not_these=[written])["drafts"]) == 1 and len(model.asked) == 1


@pytest.mark.parametrize("written, less", [
    (LATE, "Running late, sorry!"),
    (LATE, "I'm running ten minutes late, bus never came."),
    (DENTIST, "Could you pick up Milo?"),
    (DENTIST, "Could you pick up Milo from football on Tuesday? I have the dentist and can't move it."),
    (DENTIST, "Could you pick up Milo from football on Thursday? I have the dentist but I can move it."),
    (SHELVES, "The hallway shelves are done and look great."),
    (FORMS, "I've sent the forms back so we're set for the trip in May."),
    # A word or two apart: nobody would see the difference.
    (COAT, "Do you still have my blue raincoat? I think I left it in your car after that concert."),
])
def test_less_than_all_of_it_or_nearly_the_same_is_not(monkeypatch, written, less):
    Model(monkeypatch, wrote="message", corrected=written, drafts=[option(less)])
    assert ask(written, messages=[], not_these=[written])["drafts"] == []


def test_more_options_asks_for_enough_that_two_are_left(monkeypatch):
    first, second = (
        "The bus never turned up, so give me ten more minutes! Could you grab me a flat white in the meantime?",
        "So sorry, ten minutes behind, bus was a no-show. Mind ordering a flat white for me?",
    )
    model = Model(monkeypatch, wrote="message", corrected=LATE, drafts=[
        option(LATE), option("Running late, sorry!"), option(first), option(second),
    ])
    made = ask(LATE, messages=[], not_these=[LATE])
    assert [d["text"] for d in made["drafts"]] == [first, second]
    # In one call, and with more room to vary.
    assert len(model.asked) == 1 and model.asked[0]["temperature"] == message_drafts.MORE_TEMPERATURE
    asked = model.asked[0]["messages"][1]["content"]
    assert '"drafts": 4 of' in asked and message_drafts.MORE in asked
    # And the first time as before.
    ask(LATE, messages=[])
    assert model.asked[-1]["temperature"] == 0.5 and message_drafts.MORE not in model.asked[-1]["messages"][1]["content"]


def test_a_message_that_speaks_of_the_reader_is_never_offered(monkeypatch):
    Model(monkeypatch, wrote="message", corrected=LATE, drafts=[option("The reader is ten minutes late, bus never came. Flat white?")])
    assert ask(LATE, messages=[], not_these=[LATE])["drafts"] == []
    Model(monkeypatch, drafts=[{"text": "The reader will see you Friday"}])
    assert changed("See you Friday", "warmer")["text"] is None
