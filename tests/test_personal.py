"""Suggestions that could only be about these two people (core/personal.py)."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import pytest

from core import chat_analysis, message_drafts, personal
from core.whatsapp_gateway import ChatMessage
from tests.personal_chat import MARA, SLIGHT
from tests.test_chat_analysis import _ready
from tests.test_diadi_flow import client  # noqa: F401  (fixtures)
from tests.test_message_drafts import ANA, _ana, model, writer  # noqa: F401
from tests.test_whatsapp_import import phone  # noqa: F401

GOAL = "Spend more time on shared interests"
GENERIC = "Hey Mara, it would be great to spend more time on our shared interests. Plan something soon?"
POTTERY = "ok lets actually book the pottery evening, any thursday in [month] good for you"


def _window(chat: list[ChatMessage]) -> list[dict]:
    return [
        {"message_id": m.message_id, "from_me": m.from_me, "sent_at": m.sent_at, "text": m.text}
        for m in chat
    ]


async def _draft(writer, drafts, chat=MARA, about=GOAL, vague=True, **kwargs):
    writer.answer = {
        "vague": vague,
        "drafts": [{"why": "Plain", **d} for d in drafts],
        "missing": kwargs.pop("missing", None),
        "live": kwargs.pop("live", None),
        "safety": False,
    }
    return await message_drafts.draft(
        about=about, other="Mara", messages=_window(chat), **kwargs
    )


# --- What counts as specific ---


@pytest.mark.parametrize(
    "goal",
    [GOAL, "Communicate better with Mara", "Stay in touch more regularly", "Plan something fun together"],
)
def test_words_that_fit_anyone_name_nothing(goal):
    everything = [m.text for m in MARA] + [GENERIC, "We should plan something fun together"]
    assert not personal.names_something(goal, everything, "Mara")


def test_a_thing_from_the_chat_is_named():
    chat = [m.text for m in MARA]
    assert personal.names_something("Book the pottery evening", chat, "Mara")
    assert not personal.names_something("Go to the opera", chat, "Mara")
    # Another form of the word, and other languages.
    assert personal.names_something("Go climbing", ["I miss the climbs we did"])
    assert personal.names_something("Endlich den Töpferkurs buchen", ["Der Töpferkurs war schön"])
    assert personal.names_something("陶芸教室を予約する", ["陶芸教室に行きたい"])


def test_a_number_nobody_gave_is_made_up():
    assert personal.made_up_number("See you at 7?", ["Yes, at ten", "on the 22nd"])
    assert not personal.made_up_number("See you at 5pm on the 22nd", ["17:00", "22 January"])


# --- The reader's voice ---


def test_the_voice_is_counted_from_the_readers_own_messages():
    said = personal.voice(_window(MARA), "Mara")
    assert "counted from 8 of their own messages" in said
    assert "Emoji: in 2 of 8 messages" in said
    assert "Writes Mara's name in 0 of 8" in said
    assert "starts in lower case" in said and "Rarely ends with a full stop" in said
    assert '"did you finish the le guin book"' in said
    # Nothing Mara wrote is taken for how the reader writes.
    assert "wheel" not in said
    assert personal.voice(_window(MARA[:5]), "Mara") == ""


def test_no_emoji_for_someone_who_uses_none():
    plain = [m for m in _window(MARA) if "😄" not in m["text"] and "🙈" not in m["text"]]
    plain += [{**plain[0], "message_id": "x"}]
    assert personal.in_voice("book it then 🎉!", plain) == "book it then!"
    assert personal.in_voice("book it then 🎉", _window(MARA)) == "book it then 🎉"


# --- Help wording a message, from a general goal ---


@pytest.mark.asyncio
async def test_a_general_goal_becomes_something_from_the_chat(writer):
    made = await _draft(
        writer,
        [{"text": GENERIC, "uses": ["m12"]}, {"text": POTTERY, "uses": ["m12", "m4", "m99"]}],
        facts=[{"text": "Jonas's first concert: Fri 2027-01-22", "cites": ["p10"]}],
    )
    # The words that fit anyone are dropped, though they claimed a source.
    (only,) = made["drafts"]
    assert only["text"] == POTTERY and only["cites"] == ["p12", "p4"]
    assert made["quotes"]["p4"]["text"].startswith("Yes!! Any Thursday")
    assert made["missing"] is None
    system, asked = (m["content"] for m in writer.calls[0]["messages"])
    assert "Never repeat it back as a message" in system
    assert "k1 Jonas's first concert: Fri 2027-01-22" in asked
    assert "How the reader writes to Mara" in asked and "Today is " in asked


@pytest.mark.asyncio
async def test_the_message_that_names_the_thing_is_found_next_to_the_cited_one(writer):
    # m4 is "Any Thursday works for me"; m1, just before, says what for.
    text = "we havent tried pottery yet, what night works"
    made = await _draft(writer, [{"text": text, "uses": ["m4"]}])
    assert made["drafts"][0]["cites"] == ["p4", "p1"]
    # Not from across the chat, where the same word may be chance.
    assert (await _draft(writer, [{"text": text, "uses": ["m7"]}]))["drafts"] == []


@pytest.mark.asyncio
async def test_it_can_come_from_something_to_keep_in_mind(writer):
    fact = {"text": "Jonas plays the cello.", "cites": ["p10"]}
    made = await _draft(
        writer, [{"text": "can i come and hear the cello in january", "uses": ["k1"]}], facts=[fact]
    )
    assert made["drafts"][0]["cites"] == ["p10"]


@pytest.mark.asyncio
async def test_too_little_to_go_on_is_said_instead_of_padded(writer):
    asked = "Which interest do you mean?"
    made = await _draft(writer, [{"text": GENERIC, "uses": ["m1"]}], chat=SLIGHT, missing=asked)
    assert (made["drafts"], made["missing"]) == ([], asked)
    # Without a question from the model, Diadi has its own.
    made = await _draft(writer, [], chat=SLIGHT)
    assert made["missing"] == message_drafts.MISSING
    # The model calling a general goal specific doesn't get it through.
    made = await _draft(writer, [{"text": GENERIC, "uses": []}], vague=False)
    assert made["drafts"] == [] and made["missing"]
    # Nor does calling it one for a call.
    live = {"reason": "Better out loud.", "goal": "Talk about shared interests"}
    made = await _draft(writer, [{"text": GENERIC, "uses": []}], live=live)
    assert (made["drafts"], made["live"]) == ([], None) and made["missing"]
    # With the reader's own detail it needs nothing from the chat.
    made = await _draft(
        writer, [{"text": "fancy the opera in may", "uses": []}], about="ask her to the opera in May", vague=False
    )
    assert made["drafts"][0]["cites"] == [] and made["missing"] is None


@pytest.mark.asyncio
async def test_made_up_details_and_health_stay_out_of_drafts(writer):
    made = await _draft(
        writer,
        [
            {"text": "hows the migraine, still up for pottery", "uses": ["m12"]},
            {"text": "thursday pottery when youre better", "uses": ["m4", "m8"]},
        ],
    )
    assert made["drafts"] == []
    # A time nobody gave is left open.
    made = await _draft(writer, [{"text": "pottery on thursday at 7?", "uses": ["m1"]}])
    assert [d["text"] for d in made["drafts"]] == ["pottery on thursday at [time]?"]
    # Unless the reader brings it up.
    made = await _draft(
        writer,
        [{"text": "hows the migraine today", "uses": ["m8"]}],
        about="Ask how the migraine is",
        vague=False,
    )
    assert len(made["drafts"]) == 1


def test_a_draft_gets_what_is_shown_under_keep_in_mind_and_no_notes(
    client, phone, model, writer, monkeypatch
):
    ana = _ana(client)
    _ready(client, ana)
    facts = [
        {"text": "Ana bakes.", "cites": ["a6"]},
        {"text": "Ana put this away.", "cites": ["a2"]},
        {"text": "Ana is seeing a doctor.", "cites": ["a3"]},
    ]
    stored = chat_analysis._stored
    points = chat_analysis._with_ids(facts)

    async def with_facts(partner_id):
        kept = await stored(partner_id)
        kept["result"]["keep_in_mind"] = points
        return kept

    monkeypatch.setattr(chat_analysis, "_stored", with_facts)
    client.post(f"/partners/{ana}/keep-in-mind/{points[1]['id']}/hide")
    client.post(f"/partners/{ana}/notes", json={"text": "Secret note about Ana"})
    client.post(f"/partners/{ana}/write/draft", json={"about": "Do more together"})
    asked = writer.calls[-1]["messages"][1]["content"]
    assert "k1 Ana bakes." in asked and "k2" not in asked
    assert "put this away" not in asked and "doctor" not in asked
    assert "Secret note" not in asked


# --- The read: goals and suggestions ---


def test_only_goals_about_something_in_the_chat_are_kept():
    def step(title, goal, *cites):
        return {"title": title, "why": "w", "goal": goal, "way": None, "cites": list(cites)}

    def left(goal, *cites):
        result = {"proposed_goal": {"goal": goal, "why": "w", "cites": list(cites)}}
        chat_analysis._goal_rules(result, _window(MARA), "Mara")
        return result["proposed_goal"]

    assert left("Book the pottery evening we keep forgetting", "p12")
    assert left(GOAL, "p1", "p2") is None
    # It must be about the messages it cites, and never about health.
    assert left("Go to the pottery evening", "p7") is None
    assert left("Help with the migraine", "p8") is None

    result = {
        "next_steps": [
            step("Book the pottery evening", GOAL, "p12"),
            step("Spend time together", GOAL, "p12"),
        ]
    }
    chat_analysis._goal_rules(result, _window(MARA), "Mara")
    assert [(s["title"], s["goal"]) for s in result["next_steps"]] == [
        ("Book the pottery evening", None)
    ]


def test_a_hello_names_something_and_leaves_health_out():
    def one(kind, draft, *cites):
        return {"kind": kind, "reason": "r", "draft": draft, "goal": None, "cites": list(cites)}

    result = {
        "suggestions": [
            one("reach_out", "hey mara how are you, its been a while", "p12"),
            one("reach_out", "still up for that pottery evening", "p12"),
            one("reach_out", "hows the migraine", "p8"),
            one("reply", "loved the ending, coffee at 4 to discuss", "p15"),
            one("reply", "loved it, need to hear your take on the ending", "p15"),
        ],
        "heated": False,
        "safety": False,
    }
    chat_analysis._draft_rules(result, _window(MARA), "Mara")
    # "4" is in the chat (chapter 4), so a number alone can't catch that one.
    assert [s["draft"] for s in result["suggestions"]] == [
        "still up for that pottery evening",
        "loved the ending, coffee at 4 to discuss",
        "loved it, need to hear your take on the ending",
    ]


def test_the_read_is_told_how_the_reader_writes(client, phone, model):
    phone.messages[ANA] = list(MARA)
    _ready(client, _ana(client))
    asked = model.calls[0]["messages"][1]["content"]
    assert "How the reader writes to Ana, counted from 8" in asked
    assert "Never a goal that fits anyone" in asked
