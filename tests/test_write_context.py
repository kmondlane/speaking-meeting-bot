"""What helps beside the message when writing to someone (app/write_routes.py,
core/message_drafts.py): the last messages, what is coming up, open goals,
and a few things to say, each from messages it cites. Only for the person who
added them; nothing where someone may be at risk; nothing made up."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import json
from types import SimpleNamespace

import pytest

from core import message_drafts, talk_coach
from tests.test_chat_analysis import _ready
from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    _another_browser,
    _sign_in,
    client,
)
from tests.test_live_sync import _event, _kept, live  # noqa: F401
from tests.test_message_drafts import CHAT, _ana, model  # noqa: F401
from tests.test_whatsapp_import import OWNER, _wait_done, phone  # noqa: F401


class Ideas:
    """Stands in for the model that suggests what to say. `ideas` maps the
    prompt's short ids to the answer's ideas."""

    def __init__(self):
        self.calls = []
        self.safety = False
        self.ideas = lambda ids: [
            {
                "kind": "reply",
                "title": "Sunday and the cake",
                "opener": "Yes, still on for Sunday! I'll bring the cake.",
                "why": "Ana asked if Sunday is still on and about the cake.",
                "uses": ids[-2:],
            },
            {
                "kind": "thanks",
                "title": "The keys she dropped off",
                "opener": "Thanks for dropping the keys round.",
                "why": "Ana dropped your keys off.",
                "uses": ids[2:3],
            },
        ]
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        user = kwargs["messages"][1]["content"]
        ids = [line.split(" ", 1)[0] for line in user.splitlines() if line[:1] == "m" and line[1:2].isdigit()]
        content = json.dumps({"ideas": self.ideas(ids), "safety": self.safety})
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


@pytest.fixture
def ideas(monkeypatch):
    fake = Ideas()
    monkeypatch.setattr(talk_coach, "client", fake)
    message_drafts._ideas_kept.clear()
    yield fake
    message_drafts._ideas_kept.clear()


def _ideas(client, partner_id):
    response = client.post(f"/partners/{partner_id}/write/ideas")
    assert response.status_code == 200, response.text
    return response.json()


def test_ideas_are_concrete_and_cite_real_messages(client, phone, model, ideas):
    ana = _ana(client)
    _ready(client, ana)
    body = _ideas(client, ana)
    assert body["status"] == "ready", body
    assert [i["title"] for i in body["ideas"]] == ["Sunday and the cake", "The keys she dropped off"]
    first, second = body["ideas"]
    assert first["cites"] == ["a5", "a6"]
    assert first["reply_to"] == "a6"
    assert second["cites"] == ["a3"]
    assert body["quotes"]["a5"]["text"] == "Are we still on for Sunday?"
    assert body["quotes"]["a3"]["text"] == "I dropped the keys at yours"
    # The prompt carries the chat, and the reader's voice with Ana.
    (call,) = ideas.calls
    prompt = call["messages"][1]["content"]
    assert "Can you bring the cake?" in prompt
    assert "How things stand lately:" in prompt


def test_opening_the_page_again_does_not_ask_again(client, phone, model, ideas):
    ana = _ana(client)
    _ready(client, ana)
    _ideas(client, ana)
    _ideas(client, ana)
    assert len(ideas.calls) == 1


def test_an_idea_that_invents_a_person_a_place_or_a_day_is_dropped(client, phone, model, ideas):
    ana = _ana(client)
    _ready(client, ana)
    ideas.ideas = lambda ids: [
        {
            "kind": "reach_out",
            "title": "Dinner with Tom about the cake",
            "opener": "Fancy the cake with Tom?",
            "why": "You talked about the cake.",
            "uses": ids[-1:],
        },
        {
            "kind": "reach_out",
            "title": "The cake at Nando's",
            "opener": "Cake at Nando's?",
            "why": "You talked about the cake.",
            "uses": ids[-1:],
        },
        # A message near it was sent on a Friday, but nobody said Friday.
        {
            "kind": "reach_out",
            "title": "The cake on Friday",
            "opener": "Cake on Friday?",
            "why": "You talked about the cake.",
            "uses": ids[-1:],
        },
        {
            "kind": "reply",
            "title": "The cake",
            "opener": "I'll bring the cake.",
            "why": "Ana asked about the cake.",
            "uses": ids[-1:],
        },
    ]
    body = _ideas(client, ana)
    assert [i["title"] for i in body["ideas"]] == ["The cake"]


def test_two_ideas_from_one_message_are_both_kept(client, phone, model, ideas):
    ana = _ana(client)
    _ready(client, ana)
    ideas.ideas = lambda ids: [
        {"kind": "reply", "title": "The cake", "opener": "I'll bring the cake.",
         "why": "Ana asked about the cake.", "uses": ids[-1:]},
        {"kind": "follow_through", "title": "Baking the cake", "opener": "I'll bake the cake.",
         "why": "Ana asked you to bring the cake.", "uses": ids[-1:]},
        # The same kind from the same message is the same idea.
        {"kind": "reply", "title": "Cake", "opener": "Bringing the cake!",
         "why": "Ana asked about the cake.", "uses": ids[-1:]},
    ]
    assert [i["title"] for i in _ideas(client, ana)["ideas"]] == ["The cake", "Baking the cake"]


def test_an_idea_must_cite_a_message_and_name_what_it_says(client, phone, model, ideas):
    ana = _ana(client)
    _ready(client, ana)
    ideas.ideas = lambda ids: [
        # Nothing cited.
        {"kind": "reach_out", "title": "The cake", "opener": "Cake?", "why": "Cake.", "uses": []},
        # Cites a message that says nothing about it.
        {"kind": "reach_out", "title": "Climbing again", "opener": "Climbing soon?",
         "why": "You both like it.", "uses": ids[:1]},
        # Not a kind Diadi allows.
        {"kind": "win", "title": "The cake", "opener": "Cake.", "why": "Ana asked.", "uses": ids[-1:]},
        # Health is never brought up.
        {"kind": "reply", "title": "The cake and your flu", "opener": "Cake, if your flu is better?",
         "why": "Ana asked about the cake.", "uses": ids[-1:]},
    ]
    body = _ideas(client, ana)
    assert body["status"] == "ready"
    assert body["ideas"] == []


def test_a_tense_chat_gets_only_ways_to_mend_or_talk(client, phone, model, ideas):
    model.heated = True
    ana = _ana(client)
    _ready(client, ana)
    ideas.ideas = lambda ids: [
        {"kind": "reply", "title": "The cake", "opener": "I'll bring the cake.",
         "why": "Ana asked about the cake.", "uses": ids[-1:]},
        {"kind": "ask_talk", "title": "Sorting out Sunday", "opener": "Could we talk about Sunday?",
         "why": "Sunday keeps coming up.", "uses": ids[-2:-1]},
    ]
    body = _ideas(client, ana)
    assert body["heated"] is True
    assert [i["kind"] for i in body["ideas"]] == ["ask_talk"]
    assert "tense" in ideas.calls[0]["messages"][1]["content"]


def test_no_ideas_and_no_status_where_someone_may_be_at_risk(client, phone, model, ideas):
    model.safety = True
    ana = _ana(client)
    _ready(client, ana)
    assert _ideas(client, ana) == {"status": "not_shown", "heated": False, "ideas": [], "quotes": {}}
    assert ideas.calls == []
    context = client.get(f"/partners/{ana}/write/context").json()
    assert context["at_risk"] is True
    assert context["coming_up"] == []
    assert client.get(f"/partners/{ana}").json()["health"]["label"] == "Needs a look"


def test_the_model_saying_someone_may_be_at_risk_stops_the_ideas(client, phone, model, ideas):
    ana = _ana(client)
    _ready(client, ana)
    ideas.safety = True
    assert _ideas(client, ana)["status"] == "not_shown"


def test_no_ideas_while_suggestions_are_muted(client, phone, model, ideas):
    ana = _ana(client)
    _ready(client, ana)
    client.put(f"/partners/{ana}/suggestions/muted", json={"muted": True})
    assert _ideas(client, ana)["status"] == "muted"
    assert ideas.calls == []


def test_no_ideas_without_a_kept_chat(client, ideas):
    _sign_in(client, OWNER)
    added = client.post("/partners", json={"name": "Sam"}).json()
    assert _ideas(client, added["id"])["status"] == "no_chat"
    context = client.get(f"/partners/{added['id']}/write/context").json()
    assert context["chat"] == "none"
    assert context["messages"] == []
    assert ideas.calls == []


def test_the_context_shows_the_last_messages_and_nobody_else_sees_it(client, phone, model, ideas):
    ana = _ana(client)
    _ready(client, ana)
    context = client.get(f"/partners/{ana}/write/context").json()
    assert context["chat"] == "kept"
    assert context["at_risk"] is False
    assert [m["message_id"] for m in context["messages"]] == ["a1", "a2", "a3", "a4", "a5", "a6"]
    assert context["messages"][-1] == {
        "message_id": "a6",
        "from_me": False,
        "sent_at": "2026-12-16T08:00:00+00:00",
        "text": "Can you bring the cake?",
    }
    assert context["goals"] == []
    other = _another_browser(client)
    assert other.get(f"/partners/{ana}/write/context").status_code == 404
    assert other.post(f"/partners/{ana}/write/ideas").status_code == 404


def test_the_number_opens_your_chat_with_them(client, phone, model, ideas):
    ana = _ana(client)
    context = client.get(f"/partners/{ana}/write/context").json()
    assert context["whatsapp_number"] == "447700900001"
    # Diadi only hands over the number: nothing is sent.
    assert not [c for c in phone.calls if c["op"] == "send_text"]


def test_a_private_id_is_looked_up_and_never_used_as_a_number(client, phone, model, ideas, monkeypatch):
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": ["29384756@lid"]})
    (ben,) = _wait_done(client)
    url = f"/partners/{ben['partner_id']}/write/context"
    assert client.get(url).json()["whatsapp_number"] is None
    phone.lids["29384756"] = "447700900002"
    assert client.get(url).json()["whatsapp_number"] == "447700900002"

    async def broken(sender_id):
        raise RuntimeError("gateway down")

    monkeypatch.setattr(phone, "phone_for", broken)
    response = client.get(url)
    assert response.status_code == 200
    assert response.json()["whatsapp_number"] is None


def test_someone_added_by_hand_has_no_number(client, ideas):
    _sign_in(client, OWNER)
    added = client.post("/partners", json={"name": "Sam"}).json()
    context = client.get(f"/partners/{added['id']}/write/context").json()
    assert context["whatsapp_number"] is None


def test_health_is_left_out_of_the_last_messages():
    messages = [
        {"message_id": "b1", "from_me": False, "sent_at": "2026-12-01T09:00:00+00:00",
         "text": "Still off sick with the flu"},
        {"message_id": "b2", "from_me": True, "sent_at": "2026-12-01T10:00:00+00:00",
         "text": "Coffee on Sunday?"},
    ]
    shown = message_drafts.latest(messages)
    assert [m["text"] for m in shown] == [None, "Coffee on Sunday?"]
    assert [m["message_id"] for m in shown] == ["b1", "b2"]


@pytest.mark.parametrize(
    "opener",
    ["Cake, Tom?", "Cake with Tom and Joanna?", "I've baked the cake!"],
)
def test_an_invented_name_or_deed_is_dropped_when_it_cannot_be_put_right(
    client, phone, model, ideas, opener
):
    ana = _ana(client)
    _ready(client, ana)
    ideas.ideas = lambda ids: [
        {"kind": "reach_out", "title": "The cake", "opener": opener,
         "why": "Ana asked about the cake.", "uses": ids[-1:]},
        {"kind": "reply", "title": "Cake on Sunday", "opener": "I'll bring the cake on Sunday.",
         "why": "Ana asked about the cake.", "uses": ids[-1:]},
    ]
    assert [i["title"] for i in _ideas(client, ana)["ideas"]] == ["Cake on Sunday"]


@pytest.mark.parametrize(
    ("opener", "shown"),
    [
        ("Friday for cake?", "[day] for cake?"),
        ("cake on friday?", "cake on [day]?"),
        ("Cake tomorrow?", "Cake [day]?"),
        ("Cake in May?", "Cake in [month]?"),
        ("Cake at 7?", "Cake at [time]?"),
        ("Cake at Nando's?", "Cake at [place]?"),
    ],
)
def test_an_invented_day_or_time_is_left_open(client, phone, model, ideas, opener, shown):
    ana = _ana(client)
    _ready(client, ana)
    ideas.ideas = lambda ids: [
        {"kind": "reply", "title": "The cake", "opener": opener,
         "why": "Ana asked about the cake.", "uses": ids[-1:]},
    ]
    assert [i["opener"] for i in _ideas(client, ana)["ideas"]] == [shown]
    # Nothing to ask the model about.
    assert len(ideas.calls) == 1


# --- "Give them a ring": an ordinary phone call, beside Open in WhatsApp -------


def _standing(signs, status="needs_care"):
    from core import health
    from core.relationship_health import HealthStatus

    return health.Standing(HealthStatus(status), "", [], signs=signs)


@pytest.fixture
def standing(monkeypatch):
    """Sets the status the person's page works out, whatever the chat."""
    from core import health

    found = {"standing": _standing({})}
    monkeypatch.setattr(health, "assess", lambda evidence, now=None: found["standing"])
    return found


def _ring(client, partner_id):
    return client.get(f"/partners/{partner_id}/write/context").json()["ring"]


def test_a_ring_is_offered_when_quiet_or_tense(client, phone, model, ideas, standing):
    ana = _ana(client)
    assert _ring(client, ana) is None
    standing["standing"] = _standing({"rhythm": "drifting", "tone": "warm"})
    assert _ring(client, ana) == "quiet"
    standing["standing"] = _standing({"rhythm": "regular", "tone": "tense"})
    assert _ring(client, ana) == "tense"
    standing["standing"] = _standing({"rhythm": "regular", "tone": "warm"}, "flourishing")
    assert _ring(client, ana) is None
    # Diadi rings nobody: nothing goes through WhatsApp.
    assert not [c for c in phone.calls if c["op"] == "send_text"]


def test_no_ring_without_their_number(client, ideas, standing):
    _sign_in(client, OWNER)
    added = client.post("/partners", json={"name": "Sam"}).json()
    standing["standing"] = _standing({"rhythm": "drifting", "tone": "tense"})
    assert _ring(client, added["id"]) is None


def test_no_ring_while_suggestions_are_muted(client, phone, model, ideas, standing):
    ana = _ana(client)
    standing["standing"] = _standing({"rhythm": "drifting", "tone": "tense"})
    assert _ring(client, ana) == "tense"
    client.put(f"/partners/{ana}/suggestions/muted", json={"muted": True})
    assert _ring(client, ana) is None
    client.put(f"/partners/{ana}/suggestions/muted", json={"muted": False})
    assert _ring(client, ana) == "tense"


def test_no_ring_where_someone_may_be_at_risk(client, phone, model, ideas):
    model.safety = True
    ana = _ana(client)
    _ready(client, ana)
    context = client.get(f"/partners/{ana}/write/context").json()
    assert context["at_risk"] is True and context["ring"] is None
