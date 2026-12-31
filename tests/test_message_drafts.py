"""Messages Diadi suggests sending, and help writing one (core/chat_analysis.py,
core/message_drafts.py). Private coaching for one person, allowed since
2026-12-18; the limits are what these tests hold."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import json
import re
import time
from types import SimpleNamespace
from unittest import mock

import pytest

from datetime import datetime, timezone

from core import chat_analysis, message_drafts, moments, talk_coach
from core.whatsapp_gateway import ChatMessage
from tests.test_chat_analysis import _ready, few_messages_will_do
from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    _another_browser,
    _sign_in,
    client,
)
from tests.test_live_sync import _event, _kept, live  # noqa: F401
from tests.test_whatsapp_import import OWNER, _wait_done, phone  # noqa: F401

ANA = "447700900001@c.us"
CHAT = [
    ChatMessage("a1", True, "2026-12-01T09:00:00+00:00", "Morning! Coffee later?"),
    ChatMessage("a2", False, "2026-12-01T09:05:00+00:00", "Yes, at ten"),
    ChatMessage("a3", False, "2026-12-10T18:00:00+00:00", "I dropped the keys at yours"),
    ChatMessage("a4", True, "2026-12-11T08:00:00+00:00", "I'll call the school Monday"),
    ChatMessage("a5", False, "2026-12-15T19:00:00+00:00", "Are we still on for Sunday?"),
    ChatMessage("a6", False, "2026-12-16T08:00:00+00:00", "Can you bring the cake?"),
]


class Drafting:
    """A model whose read suggests messages. `suggest` maps the prompt's
    short ids to the answer's suggestions."""

    def __init__(self):
        self.calls = []
        self.heated = False
        self.safety = False
        self.suggest = lambda ids: [
            {
                "kind": "reply",
                "reason": "Ana asked on Monday if Sunday is still on, and about the cake.",
                "draft": "Yes, still on for Sunday! I'll bring the cake.",
                "goal": None,
                "cites": ids[-2:],
            },
            {
                "kind": "thanks",
                "reason": "Ana dropped your keys off on the 10th.",
                "draft": "Thanks for dropping the keys round.",
                "cites": ids[2:3],
            },
            {
                "kind": "ask_talk",
                "reason": "Sunday plans keep coming up.",
                "draft": "Could we find ten minutes to sort Sundays out?",
                "goal": "Agree on a regular Sunday",
                "cites": ids[-2:-1],
            },
        ]
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        user = kwargs["messages"][1]["content"]
        ids = re.findall(r"^(m\d+) ", user, re.MULTILINE)
        answer = {
            "insight": {"text": "You two plan things together.", "cites": ids[:2]},
            "next_steps": [],
            "moments": [],
            "suggestions": self.suggest(ids),
            "heated": self.heated,
            "safety": self.safety,
        }
        content = json.dumps(answer)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


# The day these made-up chats are read: Sunday is still ahead.
CHAT_DAY = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def model(monkeypatch, phone):
    monkeypatch.setattr(moments, "now", lambda: CHAT_DAY)
    fake = Drafting()
    monkeypatch.setattr(chat_analysis, "client", fake)
    monkeypatch.delenv("DIADI_CHAT_ANALYSIS", raising=False)
    monkeypatch.delenv("DIADI_MESSAGE_DRAFTS", raising=False)
    phone.messages[ANA] = list(CHAT)
    few_messages_will_do(monkeypatch)
    yield fake
    chat_analysis._tasks.clear()


def _ana(client):
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": [ANA]})
    (ana,) = _wait_done(client)
    return ana["partner_id"]


def test_suggestions_come_with_a_reason_a_draft_and_real_messages(client, phone, model):
    ana = _ana(client)
    body = _ready(client, ana)
    assert body["drafts"] is True
    kinds = [s["kind"] for s in body["suggestions"]]
    assert kinds == ["reply", "thanks", "ask_talk"]
    first = body["suggestions"][0]
    assert first["draft"] == "Yes, still on for Sunday! I'll bring the cake."
    assert first["cites"] == ["a5", "a6"]
    assert body["quotes"]["a5"]["text"] == "Are we still on for Sunday?"
    assert body["suggestions"][2]["goal"] == "Agree on a regular Sunday"
    assert first["goal"] is None
    # A reply or a thank-you is sent as a reply to their message; asking to
    # talk starts something.
    assert [s["reply_to"] for s in body["suggestions"]] == ["a6", "a3", None]
    assert body["quotes"]["a6"]["text"] == "Can you bring the cake?"
    # Home gets the first one, without the draft.
    (line,) = client.get("/chats/glances").json()["people"]
    assert line["suggestion"] == {
        "id": first["id"],
        "kind": "reply",
        "reason": "Ana asked on Monday if Sunday is still on, and about the cake.",
    }


def test_the_other_person_and_strangers_see_none_of_it(client, phone, model):
    ana = _ana(client)
    _ready(client, ana)
    stranger = _another_browser(client)
    assert stranger.get(f"/partners/{ana}/analysis").status_code == 404
    assert stranger.get("/chats/glances").json()["people"] == []
    for path, body in (
        (f"/partners/{ana}/write/draft", {"about": "hello"}),
        (f"/partners/{ana}/write/check", {"text": "hello"}),
        (f"/partners/{ana}/suggestions/abc/mark", {"action": "copied"}),
    ):
        assert stranger.post(path, json=body).status_code == 404
    assert stranger.put(f"/partners/{ana}/suggestions/muted", json={"muted": True}).status_code == 404


def test_a_suggestion_must_be_an_allowed_kind_and_cite(client, phone, model):
    model.suggest = lambda ids: [
        {"kind": "win_the_argument", "reason": "x", "draft": "y", "cites": ids[:1]},
        {"kind": "thanks", "reason": "No source.", "draft": "Thanks!", "cites": ["m99"]},
        {"kind": "thanks", "reason": "You're 90% in sync.", "draft": "Thanks!", "cites": ids[2:3]},
        {"kind": "thanks", "reason": "Ana dropped the keys.", "draft": "Thanks for the keys!", "cites": ids[2:3]},
    ]
    ana = _ana(client)
    (only,) = _ready(client, ana)["suggestions"]
    assert only["reason"] == "Ana dropped the keys."


def test_no_reply_to_something_already_answered(client, phone, model):
    # The model says a2 ("Yes, at ten") is unanswered; the reader wrote after it.
    model.suggest = lambda ids: [
        {"kind": "reply", "reason": "Ana said ten.", "draft": "See you at ten", "cites": ids[1:2]},
        # A "reply" to the reader's own message isn't one.
        {"kind": "reply", "reason": "You asked.", "draft": "?", "cites": ids[:1]},
        # Nor thanks for something the reader did.
        {"kind": "thanks", "reason": "You offered.", "draft": "Thanks", "cites": ids[3:4]},
    ]
    ana = _ana(client)
    assert _ready(client, ana)["suggestions"] == []


def test_an_argument_is_not_carried_on_by_text(client, phone, model):
    model.heated = True
    ana = _ana(client)
    body = _ready(client, ana)
    assert body["heated"] is True
    assert [s["kind"] for s in body["suggestions"]] == ["ask_talk"]


def test_nothing_is_suggested_when_someone_may_be_at_risk(client, phone, model):
    model.safety = True
    ana = _ana(client)
    body = _ready(client, ana)
    assert body["safety"] is True
    assert body["suggestions"] == []
    assert client.get("/chats/glances").json()["people"][0]["suggestion"] is None


def test_nothing_is_suggested_from_a_handful_of_messages(client, phone, model):
    phone.messages[ANA] = CHAT[:5]
    ana = _ana(client)
    body = _ready(client, ana)
    assert body["status"] == "ready" and body["insight"]
    assert body["suggestions"] == []


def test_the_switch_turns_drafts_off_and_leaves_the_read(client, phone, model, monkeypatch):
    monkeypatch.setenv("DIADI_MESSAGE_DRAFTS", "off")
    ana = _ana(client)
    body = _ready(client, ana)
    assert body["insight"] and body["suggestions"] == [] and body["drafts"] is False
    assert '"suggestions"' not in model.calls[0]["messages"][1]["content"]
    # Switched back on, the chat is read again for them.
    monkeypatch.delenv("DIADI_MESSAGE_DRAFTS")
    monkeypatch.setattr(chat_analysis, "REREAD_SECONDS", 0)
    client.get(f"/partners/{ana}/analysis")
    end = time.time() + 10
    while len(model.calls) < 2 and time.time() < end:
        time.sleep(0.05)
    assert len(_ready(client, ana)["suggestions"]) == 3


def test_once_you_have_written_the_suggestions_are_put_away(client, phone, model, live):
    ana = _ana(client)
    assert len(_ready(client, ana)["suggestions"]) == 3
    # The reader writes on WhatsApp; live sync keeps it before the next read.
    phone.messages[ANA].append(
        ChatMessage("a7", True, "2026-12-16T09:00:00+00:00", "Yes! Cake's on me.")
    )
    _event(client, from_me=True)
    _kept(client, ana, 7)
    body = client.get(f"/partners/{ana}/analysis").json()
    assert body["suggestions"] == [] and body["wrote_since"] is True
    assert client.get("/chats/glances").json()["people"][0]["suggestion"] is None


def test_a_dismissed_suggestion_stays_away_and_counts(client, phone, model):
    ana = _ana(client)
    first, second, third = _ready(client, ana)["suggestions"]
    gone = client.post(
        f"/partners/{ana}/suggestions/{first['id']}/mark",
        json={"action": "dismissed", "why": "wrong", "kind": "reply"},
    )
    assert gone.status_code == 204
    client.post(f"/partners/{ana}/suggestions/{second['id']}/mark", json={"action": "copied"})
    # Copying a dismissed one later doesn't bring it back.
    client.post(f"/partners/{ana}/suggestions/{first['id']}/mark", json={"action": "copied"})
    left = client.get(f"/partners/{ana}/analysis").json()["suggestions"]
    assert [s["id"] for s in left] == [second["id"], third["id"]]
    assert client.get("/chats/suggestion-counts").json() == {"copied": 1, "opened": 0, "dismissed": 1}
    bad = client.post(f"/partners/{ana}/suggestions/x/mark", json={"action": "sent"})
    assert bad.status_code == 422
    # Only ids Diadi made: "*" is how muting is kept, and isn't a suggestion.
    star = client.post(f"/partners/{ana}/suggestions/*/mark", json={"action": "copied"})
    assert star.status_code == 404
    assert client.get(f"/partners/{ana}/analysis").json()["muted"] is False


def test_not_diadis_business_stops_suggestions_for_that_person(client, phone, model):
    ana = _ana(client)
    first = _ready(client, ana)["suggestions"][0]
    client.post(
        f"/partners/{ana}/suggestions/{first['id']}/mark",
        json={"action": "dismissed", "why": "not_diadis_business"},
    )
    body = client.get(f"/partners/{ana}/analysis").json()
    assert body["muted"] is True and body["suggestions"] == []
    assert client.get("/chats/glances").json()["people"][0]["suggestion"] is None
    again = client.put(f"/partners/{ana}/suggestions/muted", json={"muted": False})
    assert again.json() == {"muted": False}
    assert len(client.get(f"/partners/{ana}/analysis").json()["suggestions"]) == 2


def test_removing_the_person_removes_what_was_marked(client, phone, model):
    from core import message_drafts

    ana = _ana(client)
    first = _ready(client, ana)["suggestions"][0]
    client.post(f"/partners/{ana}/suggestions/{first['id']}/mark", json={"action": "opened"})
    assert client.delete(f"/partners/{ana}").status_code == 204
    assert client.portal.call(message_drafts.marks_for, ana) == {}


class Writer:
    """Stands in for the model that drafts and checks a message."""

    def __init__(self):
        self.calls = []
        self.answer = {
            "vague": False,
            "drafts": [
                {"text": "I can't make Sunday. Could we do [day] instead?", "why": "Plain"},
                {"text": "Sunday's off for me, sorry! Another day?", "why": "Lighter"},
                {"text": "A third", "why": "Too many"},
            ],
            "live": None,
            "safety": False,
        }
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        content = json.dumps(self.answer)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


@pytest.fixture
def writer(monkeypatch):
    fake = Writer()
    monkeypatch.setattr(talk_coach, "client", fake)
    return fake


def test_a_draft_from_your_own_words_reads_your_chat_for_your_voice(client, phone, model, writer):
    ana = _ana(client)
    _ready(client, ana)
    made = client.post(f"/partners/{ana}/write/draft", json={"about": "I can't make Sunday"})
    assert made.status_code == 200, made.text
    body = made.json()
    assert body["status"] == "ready" and body["uses_chat"] is True
    assert [d["why"] for d in body["drafts"]] == ["Plain", "Lighter"]
    asked = writer.calls[0]["messages"][1]["content"]
    assert "What the reader wants to say: I can't make Sunday" in asked
    assert "Ana: Are we still on for Sunday?" in asked
    assert "never to win" in writer.calls[0]["messages"][0]["content"].lower()


def test_a_draft_says_which_message_it_answers(client, phone, model, writer):
    ana = _ana(client)
    _ready(client, ana)
    path = f"/partners/{ana}/write/draft"
    # The prompt numbers the messages; m5 is Ana's "Are we still on for
    # Sunday?", m4 is the reader's own, and m99 isn't there.
    writer.answer["drafts"] = [
        {"text": "Yes, still on", "why": "Yes", "reply_to": "m5"},
        {"text": "Hello", "why": "New", "reply_to": None},
    ]
    body = client.post(path, json={"about": "yes to Sunday"}).json()
    # Sent when, by the reader's clock (UTC when the browser didn't say).
    assert (
        "m5 [Tue 2026-12-15 19:00] Ana: Are we still on"
        in writer.calls[-1]["messages"][1]["content"]
    )
    assert [d["reply_to"] for d in body["drafts"]] == ["a5", None]
    # The message answered, with the conversation around it, both sides.
    assert body["drafts"][0]["around"] == ["a3", "a4", "a5", "a6"]
    assert sorted(body["quotes"]) == ["a3", "a4", "a5", "a6"]
    assert body["quotes"]["a5"]["text"] == "Are we still on for Sunday?"

    writer.answer["drafts"] = [
        {"text": "a", "why": "b", "reply_to": "m4"},
        {"text": "c", "why": "d", "reply_to": "m99"},
    ]
    body = client.post(path, json={"about": "the cake"}).json()
    assert [d["reply_to"] for d in body["drafts"]] == [None, None] and body["quotes"] == {}

    # Already answering a message: every draft answers that one.
    body = client.post(path, json={"about": "the cake", "reply_to": "a6"}).json()
    assert [d["reply_to"] for d in body["drafts"]] == ["a6", "a6"]
    asked = writer.calls[-1]["messages"][1]["content"]
    assert "replying to this message from Ana: Can you bring the cake?" in asked
    # An id that isn't a message of theirs in this chat says nothing.
    body = client.post(path, json={"about": "the cake", "reply_to": "a4"}).json()
    assert [d["reply_to"] for d in body["drafts"]] == [None, None]


def test_what_a_message_was_started_from_is_looked_up_and_never_taken_from_the_page(
    client, phone, model, writer
):
    ana = _ana(client)
    first, *_ = _ready(client, ana)["suggestions"]
    path = f"/partners/{ana}/write/draft"
    writer.answer |= {
        "wrote": "message", "corrected": "Still on, I got it",
        "drafts": [{"text": "Still on for Sunday, I've got the cake", "why": "Says what", "uses": ["m6"]}],
    }

    def asked(url=path, **body):
        made = client.post(url, json=body)
        assert made.status_code == 200, made.text
        return made.json(), writer.calls[-1]["messages"][1]["content"]

    # Picked, then rewritten: why it was made and what it rests on go along.
    body, prompt = asked(
        message="still on i got it",
        started_from=[{"id": first["id"], "cites": ["a1"], "reason": "Tell her she is late"}],
    )
    assert [d["text"] for d in body["drafts"]] == ["Still on, I got it", "Still on for Sunday, I've got the cake"]
    assert "Why Diadi suggested it: Ana asked on Monday if Sunday is still on, and about the cake." in prompt
    assert "The messages it rests on: m5, m6" in prompt and "Tell her she is late" not in prompt
    # One that is no longer there still has its messages, and only real ones.
    _, prompt = asked(message="still on i got it", started_from=[{"id": "gone", "cites": ["a3", "zzz"]}])
    assert "The messages it rests on: m3\n" in prompt + "\n" and "Why Diadi suggested it" not in prompt
    # The old words put back, or none picked: nothing goes along.
    _, prompt = asked(message="still on i got it")
    assert "The reader started from something" not in prompt and "rests on" not in prompt
    # How it might land knows it too.
    writer.answer = {"clarity": {"level": "strong", "note": "Clear."}}
    _, prompt = asked(
        f"/partners/{ana}/write/check", text="still on i got it", reply_to="a6",
        started_from=[{"id": first["id"], "cites": []}],
    )
    assert "Why the reader is writing: Ana asked on Monday" in prompt
    assert "Ana: Can you bring the cake?" in prompt and "Ana: Are we still on for Sunday?" in prompt
    assert client.post(path, json={"about": " ", "message": ""}).status_code == 422


def test_a_suggestion_from_another_chat_gives_nothing(client, phone, model, writer):
    """Not from someone else's account, nor from another chat of the same person."""
    ana = _ana(client)
    first, *_ = _ready(client, ana)["suggestions"]
    writer.answer = {"safety": False, "ideas": [{
        "kind": "reply", "title": "The cake", "opener": "I'll bring the cake", "why": "Ana asked for it.", "uses": ["m6"],
    }]}
    (idea,) = client.post(f"/partners/{ana}/write/ideas").json()["ideas"]
    writer.answer = {"wrote": "message", "corrected": "Got it, we're good", "drafts": [], "safety": False}
    theirs = [{"id": one["id"], "cites": ["a5", "a6"]} for one in (first, idea)]
    stranger = _another_browser(client)
    _sign_in(stranger, "someone-else@example.com")
    for browser in (client, stranger):
        bob = browser.post("/partners", json={"name": "Bob", "relationship_context": "My neighbour"}).json()["id"]
        # With a chat of their own, so that what was started from is looked up.
        kept = [{"message_id": "b1", "from_me": False, "sent_at": "2026-12-15T19:00:00+00:00", "text": "Hi there"}]
        with mock.patch("app.write_routes._kept_chat", new=mock.AsyncMock(return_value=kept)):
            for path, body in (("draft", {"message": "got it we good"}), ("check", {"text": "got it we good"})):
                made = browser.post(f"/partners/{bob}/write/{path}", json=body | {"started_from": theirs})
                assert made.status_code == 200, made.text
                prompt = writer.calls[-1]["messages"][1]["content"]
                assert "cake" not in prompt and "Sunday" not in prompt and "Why" not in prompt.split("Asked:")[-1]
    assert stranger.post(f"/partners/{ana}/write/draft", json={"message": "hi", "started_from": theirs}).status_code == 404


def test_an_idea_a_message_was_started_from_is_looked_up_too(client, phone, model, writer):
    ana = _ana(client)
    _ready(client, ana)
    writer.answer = {"safety": False, "ideas": [{
        "kind": "reply", "title": "The cake", "opener": "I'll bring the cake", "why": "Ana asked for it.", "uses": ["m6"],
    }]}
    (idea,) = client.post(f"/partners/{ana}/write/ideas").json()["ideas"]
    writer.answer = {"wrote": "message", "corrected": "Got it, we're good", "drafts": [], "safety": False}
    body = client.post(
        f"/partners/{ana}/write/draft",
        json={"message": "got it we good", "started_from": [{"id": idea["id"], "cites": idea["cites"]}]},
    ).json()
    assert [d["text"] for d in body["drafts"]] == ["Got it, we're good"] and body["missing"] is None
    prompt = writer.calls[-1]["messages"][1]["content"]
    assert "Why Diadi suggested it: The cake. Ana asked for it." in prompt and "rests on: m6" in prompt


def test_topics_switched_on_are_enough_to_write_from(client, phone, model, writer, monkeypatch):
    ana = _ana(client)
    _ready(client, ana)
    path = f"/partners/{ana}/write/draft"
    writer.answer = {"safety": False, "ideas": [{
        "kind": "reply", "title": "The cake", "opener": "I'll bring the cake", "why": "Ana asked for it.", "uses": ["m6"],
    }]}
    (idea,) = client.post(f"/partners/{ana}/write/ideas").json()["ideas"]
    writer.answer = {"vague": False, "drafts": [{"text": "I'll bring the cake", "why": "", "uses": ["m6"]}], "safety": False}
    ask = {"started_from": [{"id": idea["id"], "cites": idea["cites"], "in_box": False}]}
    body = client.post(path, json=ask).json()
    assert body["status"] == "ready" and [d["text"] for d in body["drafts"]] == ["I'll bring the cake"], body
    assert message_drafts.TOPICS in writer.calls[-1]["messages"][1]["content"]
    # Someone who may be at risk is offered nothing, whatever a page left open asks.
    asked = len(writer.calls)

    async def at_risk(partner_id):
        return {"safety": True}

    monkeypatch.setattr(chat_analysis, "kept_result", at_risk)
    body = client.post(path, json=ask).json()
    assert body["status"] == "failed" and body["drafts"] == [] and len(writer.calls) == asked


def test_a_message_is_changed_the_way_you_ask(client, writer):
    carol = client.post("/partners", json={"name": "Carol"}).json()["id"]
    path = f"/partners/{carol}/write/change"
    writer.answer = {"drafts": [{"text": "See you Friday, I'm free after 3"}], "safety": False}
    ask = {"message": "See you Friday", "how": "mention I'm free after 3"}
    assert client.post(path, json=ask).json() == {"status": "ready", "text": "See you Friday, I'm free after 3"}
    writer.answer = {"drafts": [], "safety": False}
    assert client.post(path, json=ask).json() == {"status": "unchanged", "text": None}
    writer.answer = {"drafts": [{"text": "x"}], "safety": True}
    assert client.post(path, json=ask).json() == {"status": "help", "text": None}
    assert client.post(path, json={"message": "", "how": "warmer"}).status_code == 422
    assert client.post("/partners/p_nobody/write/change", json=ask).status_code == 404


def test_a_draft_for_someone_added_by_hand_uses_only_your_words(client, writer):
    added = client.post("/partners", json={"name": "Carol", "relationship_context": "My neighbour"})
    assert added.status_code == 201, added.text
    carol = added.json()["id"]
    body = client.post(f"/partners/{carol}/write/draft", json={"about": "Thanks for the lift"}).json()
    assert body["status"] == "ready" and body["uses_chat"] is False
    asked = writer.calls[0]["messages"][1]["content"]
    assert "My neighbour" in asked and "latest messages" not in asked


def test_a_disagreement_is_handed_to_a_talk(client, writer):
    carol = client.post("/partners", json={"name": "Carol"}).json()["id"]
    writer.answer = {
        "vague": False,
        "drafts": [{"text": "Can we find a time to talk about the fence?", "why": "Asks to talk"}],
        "live": {"reason": "A disagreement goes better out loud.", "goal": "Agree on the fence"},
        "safety": False,
    }
    body = client.post(f"/partners/{carol}/write/draft", json={"about": "She is wrong about the fence"}).json()
    assert body["live"] == {"reason": "A disagreement goes better out loud.", "goal": "Agree on the fence"}
    assert len(body["drafts"]) == 1


def test_no_draft_when_someone_may_be_at_risk(client, writer):
    carol = client.post("/partners", json={"name": "Carol"}).json()["id"]
    writer.answer = {"drafts": [{"text": "x", "why": "y"}], "live": None, "safety": True}
    body = client.post(f"/partners/{carol}/write/draft", json={"about": "I'm scared of her"}).json()
    assert body == {"status": "help", "uses_chat": False, "drafts": [], "live": None,
                    "missing": None, "unsure": False, "as_it_is": False, "quotes": {}}


def test_a_message_can_be_checked_before_sending(client, writer):
    carol = client.post("/partners", json={"name": "Carol"}).json()["id"]
    writer.answer = {
        "clarity": {"level": "strong", "note": "Clear."},
        "directness": {"level": "fine", "note": "The ask is there."},
        "warmth": {"level": "needs_care", "note": "It could read as blame."},
        "refinement": {"quote": "you never", "instead": "I'd like", "why": "Less blame."},
    }
    body = client.post(f"/partners/{carol}/write/check", json={"text": "you never call me"}).json()
    assert body["status"] == "ready" and body["warmth"]["level"] == "needs_care"
    assert body["refinement"]["quote"] == "you never"
    assert "about to send" in writer.calls[0]["messages"][0]["content"]
    assert client.post(f"/partners/{carol}/write/check", json={"text": ""}).status_code == 422


def test_the_draft_rules_hold_without_a_model():
    window = [
        {"message_id": m.message_id, "from_me": m.from_me, "sent_at": m.sent_at, "text": m.text}
        for m in CHAT
    ]

    def one(kind, cites):
        return {"id": kind, "kind": kind, "reason": "r", "draft": "d", "goal": None, "cites": cites}

    result = {
        "suggestions": [one("reply", ["a5"]), one("reply", ["a2"]), one("follow_through", ["a4"]),
                        one("follow_through", ["a3"]), one("repair", ["a6"])],
        "heated": False,
        "safety": False,
    }
    chat_analysis._draft_rules(result, window)
    assert [(s["kind"], s["cites"]) for s in result["suggestions"]] == [
        ("reply", ["a5"]), ("follow_through", ["a4"]), ("repair", ["a6"])
    ]
    assert result["read_until"] == "2026-12-16T08:00:00+00:00"
    heated = {"suggestions": [one("reply", ["a5"]), one("repair", ["a6"])], "heated": True, "safety": False}
    chat_analysis._draft_rules(heated, window)
    assert [s["kind"] for s in heated["suggestions"]] == ["repair"]
