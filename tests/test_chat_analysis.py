"""What Diadi makes of a chat, for the importer only (core/chat_analysis.py)."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import json
import re
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from core import chat_analysis, health
from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    MEETING_URL,
    _another_browser,
    _create_talk,
    _sign_in,
    client,
)
from tests.test_whatsapp_import import OWNER, _wait_done, phone  # noqa: F401


class FakeModel:
    """Answers from the prompt, citing the short ids it was given."""

    def __init__(self):
        self.calls = []
        self.fail = False
        self.relationship = {"tag": "Family", "context": "My sister. We plan around the move."}
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("down")
        user = kwargs["messages"][1]["content"]
        ids = re.findall(r"^(m\d+) ", user, re.MULTILINE)
        answer = {
            "insight": {"text": "You two plan things together.", "cites": ids[:2]},
            "focus": {"title": "The move", "text": "Ana asked to talk about it.", "cites": ids[1:2]},
            "next_steps": [
                {"title": "Talk about the move", "why": "Ana asked.", "goal": "Decide on the move", "way": "call", "cites": ids[1:2]},
                {"title": "Made up", "why": "No source.", "goal": "x", "cites": ["m99"]},
                {"title": "Scored", "why": "You're 85% in sync.", "goal": "y", "cites": ids[:1]},
            ],
            "summary": {"text": "Short, friendly messages.", "cites": ids},
            "proposed_goal": {"goal": "Decide on the move together", "why": "It keeps coming up.", "cites": ids[1:2]},
            "moments": [{"title": "Ana asks", "text": "Ana asked to talk about the move.", "cites": ids[1:2]}],
            "relationship": self.relationship and {**self.relationship, "cites": ids[:1]},
            "safety": False,
        }
        content = json.dumps(answer)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def few_messages_will_do(monkeypatch):
    """Most tests are about the read, on chats of a handful of messages. The
    bar for showing it has its own tests."""
    monkeypatch.setattr(health, "MIN_MESSAGES", 3)
    monkeypatch.setattr(health, "MIN_DAYS", 1)


def _the_real_bar(monkeypatch):
    monkeypatch.setattr(health, "MIN_MESSAGES", 12)
    monkeypatch.setattr(health, "MIN_DAYS", 3)


@pytest.fixture
def model(monkeypatch):
    fake = FakeModel()
    monkeypatch.setattr(chat_analysis, "client", fake)
    monkeypatch.delenv("DIADI_CHAT_ANALYSIS", raising=False)
    few_messages_will_do(monkeypatch)
    yield fake
    chat_analysis._tasks.clear()


def _ana(client):
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": ["447700900001@c.us"]})
    (ana,) = _wait_done(client)
    return ana["partner_id"]


def _ready(client, partner_id, timeout=10.0) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        body = client.get(f"/partners/{partner_id}/analysis").json()
        if body["status"] in ("ready", "failed") and not body.get("updating"):
            return body
        time.sleep(0.05)
    raise AssertionError(f"the read didn't finish: {body}")


def test_the_read_cites_real_messages_and_only_those(client, phone, model):
    ana = _ana(client)
    body = _ready(client, ana)
    assert body["status"] == "ready", body
    assert body["insight"]["text"] == "You two plan things together."
    assert body["insight"]["cites"] == ["m1", "m2"]
    # A step citing a message that isn't there, or with a score, is dropped.
    assert [s["title"] for s in body["next_steps"]] == ["Talk about the move"]
    assert body["proposed_goal"]["goal"] == "Decide on the move together"
    assert body["quotes"]["m2"] == {
        "from_me": False,
        "sent_at": "2026-03-02T10:00:00+00:00",
        "text": "Can we talk about the move?",
    }
    counts = body["counts"]
    assert (counts["messages"], counts["from_you"], counts["from_them"]) == (3, 2, 1)
    # A day apart each: three conversations, two of them yours.
    assert (counts["you_started"], counts["they_started"]) == (2, 1)
    # The model was told the rules and given the messages as data.
    (call,) = model.calls
    assert "No diagnoses or labels" in call["messages"][0]["content"]
    assert "Ana: Can we talk about the move?" in call["messages"][1]["content"]


def test_a_read_is_kept_and_not_made_again_for_the_same_chat(client, phone, model):
    ana = _ana(client)
    _ready(client, ana)
    for _ in range(3):
        assert client.get(f"/partners/{ana}/analysis").json()["status"] == "ready"
    assert len(model.calls) == 1


def test_only_the_importer_sees_it(client, phone, model):
    ana = _ana(client)
    _ready(client, ana)
    stranger = _another_browser(client)
    assert stranger.get(f"/partners/{ana}/analysis").status_code == 404
    assert stranger.post(f"/partners/{ana}/analysis/read").status_code == 404
    assert stranger.get(f"/partners/{ana}/journey").status_code == 404


@pytest.mark.parametrize("switch", ["DIADI_CHAT_ANALYSIS", "DIADI_CHAT_IMPORT"])
def test_either_switch_turns_it_off(client, phone, model, monkeypatch, switch):
    ana = _ana(client)
    _ready(client, ana)
    monkeypatch.setenv(switch, "off")
    body = client.get(f"/partners/{ana}/analysis").json()
    assert body["status"] == "off"
    assert body["insight"] is None and body["quotes"] == {}
    # Nothing new is read while it's off, even when asked.
    client.post(f"/partners/{ana}/analysis/read")
    assert len(model.calls) == 1


def test_a_chat_is_read_as_soon_as_it_is_brought_in(client, phone, model):
    """Kris, 2026-12-18: the read used to start only when the person's
    profile was opened. Now bringing the chat in starts it."""
    _sign_in(client, OWNER)
    sent = client.post("/whatsapp/import", json={"chat_ids": ["447700900001@c.us", "29384756@lid"]})
    assert sent.status_code == 202, sent.text
    end = time.time() + 10
    while time.time() < end:
        people = {p["name"]: p for p in client.get("/whatsapp/import").json()["people"]}
        if people["Ana"]["read"] == "ready":
            break
        # While the chat is still coming in there is nothing to read yet.
        assert people["Ana"]["read"] in (None, "reading"), people
        time.sleep(0.05)
    assert people["Ana"]["read"] == "ready", people
    # Ben's chat has one message: too few to say anything, and never sent.
    assert people["Ben"]["read"] == "too_few"
    assert len(model.calls) == 1
    # Opening Ana's profile finds the read there; it doesn't start another.
    body = client.get(f"/partners/{people['Ana']['partner_id']}/analysis").json()
    assert body["status"] == "ready" and not body["updating"]
    assert body["insight"]["text"] == "You two plan things together."
    assert len(model.calls) == 1


def test_nothing_is_read_by_itself_when_the_read_is_off(client, phone, model, monkeypatch):
    monkeypatch.setenv("DIADI_CHAT_ANALYSIS", "off")
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": ["447700900001@c.us"]})
    (ana,) = _wait_done(client)
    assert ana["read"] == "off"
    assert model.calls == []


def test_a_synced_chat_with_new_messages_is_read_again_at_once(client, phone, model):
    from core.whatsapp_gateway import ChatMessage

    ana = _ana(client)
    _ready(client, ana)
    # Nothing new: syncing again doesn't ask the model again.
    client.post(f"/partners/{ana}/history/sync")
    _wait_done(client)
    assert _ready(client, ana)["status"] == "ready"
    assert len(model.calls) == 1
    phone.messages["447700900001@c.us"].append(
        ChatMessage("m9", False, "2026-03-09T10:00:00+00:00", "Friday works for me")
    )
    client.post(f"/partners/{ana}/history/sync")
    _wait_done(client)
    end = time.time() + 10
    while len(model.calls) < 2 and time.time() < end:
        time.sleep(0.05)
    assert len(model.calls) == 2
    assert "Friday works for me" in model.calls[1]["messages"][1]["content"]


def test_too_few_messages_say_so(client, phone, model):
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": ["29384756@lid"]})
    (ben,) = _wait_done(client)
    body = client.get(f"/partners/{ben['partner_id']}/analysis").json()
    assert body["status"] == "too_few"
    assert model.calls == []


def test_the_bar_is_twelve_messages_on_three_days():
    start = datetime(2026, 3, 1, tzinfo=timezone.utc)

    def times(count, days):
        return [start + timedelta(days=i % days, minutes=i) for i in range(count)]

    assert health.enough_to_say(times(12, 3))
    assert not health.enough_to_say(times(11, 3))
    assert not health.enough_to_say(times(40, 2))


def _partner(client, partner_id) -> dict:
    return client.get(f"/partners/{partner_id}").json()


def test_below_the_bar_the_read_is_made_and_kept_but_not_shown_or_used(
    client, phone, model, monkeypatch
):
    _the_real_bar(monkeypatch)
    ana = _ana(client)
    body = _ready(client, ana)
    assert len(model.calls) == 1  # still read: only the read sees someone at risk
    assert body["status"] == "ready" and body["early"] and not body["safety"]
    for key in ("insight", "focus", "summary", "proposed_goal"):
        assert body[key] is None, key
    assert body["next_steps"] == [] and body["moments"] == []
    assert body["quotes"] == {} and body["counts"]["messages"] == 3
    (line,) = client.get("/chats/glances").json()["people"]
    assert line["insight"] is None and line["next_step"] is None
    assert client.get("/goals").json()["proposals"] == []
    assert "You two plan" not in client.get("/coming-up").text
    person = _partner(client, ana)
    assert person["relationship_context"] == "" and person["tags"] == []
    assert not person["relationship_suggested"]

    # Nothing was thrown away: with enough, the same read shows.
    monkeypatch.setattr(health, "MIN_MESSAGES", 3)
    body = client.get(f"/partners/{ana}/analysis").json()
    assert not body["early"] and body["insight"] and body["moments"]
    assert client.get("/goals").json()["proposals"]
    assert len(model.calls) == 1


def test_a_guess_kept_earlier_waits_for_the_bar(client, phone, model, monkeypatch):
    ana = _ana(client)
    _ready(client, ana)
    assert _partner(client, ana)["relationship_suggested"]
    _the_real_bar(monkeypatch)
    person = _partner(client, ana)
    assert person["relationship_context"] == "" and person["tags"] == []
    (listed,) = client.get("/partners").json()["partners"]
    assert listed["relationship_context"] == "" and not listed["relationship_suggested"]
    # What you wrote yourself is never held back.
    client.put(
        f"/partners/{ana}/relationship",
        json={"relationship_context": "My sister.", "tags": ["Family"]},
    )
    assert _partner(client, ana)["relationship_context"] == "My sister."


def test_someone_at_risk_is_still_noticed_below_the_bar(
    client, phone, model, monkeypatch
):
    _the_real_bar(monkeypatch)
    create = model.create

    async def risky(**kwargs):
        answer = await create(**kwargs)
        message = answer.choices[0].message
        message.content = json.dumps({**json.loads(message.content), "safety": True})
        return answer

    model.create = risky
    ana = _ana(client)
    assert _ready(client, ana)["safety"] is True
    (one,) = client.get("/chats/glances").json()["people"]
    assert one["safety"] is True
    assert _partner(client, ana)["health"]["status"] == "not_shown"


def test_a_failed_read_says_so_and_can_be_tried_again(client, phone, model, monkeypatch):
    model.fail = True
    ana = _ana(client)
    assert _ready(client, ana)["status"] == "failed"
    model.fail = False
    monkeypatch.setattr(chat_analysis, "REREAD_SECONDS", 0)
    client.post(f"/partners/{ana}/analysis/read")
    assert _ready(client, ana)["status"] == "ready"


def test_past_the_hours_reads_a_read_waits_its_turn(client, phone, model, monkeypatch):
    from core import rate_limit

    monkeypatch.setenv("DIADI_LIMIT_CHAT_READS_TOTAL", "1")
    monkeypatch.setattr(chat_analysis, "WAIT_FOR_READ_SECS", 0.05)
    assert rate_limit.under_total("chat_reads_total", 1)  # the hour's one
    ana = _ana(client)
    time.sleep(0.3)
    assert client.get(f"/partners/{ana}/analysis").json()["status"] == "reading"
    assert model.calls == []
    rate_limit.reset()
    assert _ready(client, ana)["status"] == "ready"
    assert len(model.calls) == 1


def test_a_changed_chat_is_read_again(client, phone, model, monkeypatch):
    import base64

    monkeypatch.setattr(chat_analysis, "REREAD_SECONDS", 0)
    ana = _ana(client)
    _ready(client, ana)
    export = (
        "02/03/2026, 12:00 - Ana: Also, the boxes arrive Friday.\n"
        "02/03/2026, 12:05 - Kris: Great, thanks!\n"
    )
    added = client.post(
        f"/partners/{ana}/history/export",
        json={
            "name": "chat.txt",
            "data_base64": base64.b64encode(export.encode()).decode(),
            "utc_offset_minutes": 0,
        },
    )
    assert added.status_code == 200, added.text
    body = _ready(client, ana)
    assert len(model.calls) == 2
    assert body["current"] is True


def test_removing_the_person_deletes_the_read(client, phone, model):
    ana = _ana(client)
    _ready(client, ana)
    assert client.delete(f"/partners/{ana}").status_code == 204

    import sqlite3

    from core import database

    with sqlite3.connect(database.DB_PATH) as db:
        left = db.execute("SELECT COUNT(*) FROM chat_analyses").fetchone()[0]
    assert left == 0


def test_points_whose_messages_are_gone_are_dropped():
    result = {
        "insight": {"text": "a", "cites": ["m1"]},
        "focus": None,
        "summary": {"text": "b", "cites": ["m1", "gone"]},
        "proposed_goal": None,
        "next_steps": [{"title": "c", "cites": ["gone"]}],
        "moments": [{"title": "d", "cites": ["m1"]}],
    }
    kept = chat_analysis._still_true(result, {"m1": {}})
    assert kept["insight"] and kept["summary"] is None
    assert kept["next_steps"] == [] and len(kept["moments"]) == 1


def test_counts_need_no_model():
    messages = [
        {"from_me": False, "sent_at": "2026-01-01T09:00:00+00:00"},
        {"from_me": True, "sent_at": "2026-01-01T09:30:00+00:00"},
        {"from_me": False, "sent_at": "2026-01-01T09:40:00+00:00"},
        {"from_me": True, "sent_at": "2026-01-02T20:00:00+00:00"},
    ]
    out = chat_analysis.counts(messages)
    assert out["they_started"] == 1 and out["you_started"] == 1
    assert out["your_reply_minutes"] == 30 and out["their_reply_minutes"] == 10


def test_the_answer_must_cite():
    ids = {"m1": "real-1"}
    parsed = chat_analysis.parse(
        '```json\n{"insight": {"text": "x", "cites": ["m1", "m7"]}, "summary": {"text": "y"}, '
        '"safety": false}\n```',
        ids,
    )
    assert parsed["insight"]["cites"] == ["real-1"]
    assert parsed["summary"] is None
    assert parsed["next_steps"] == [] and parsed["moments"] == []


def test_each_step_says_if_a_message_or_a_call_suits_it():
    def ways(heated=False, safety=False):
        steps = [
            {"title": "a", "why": "b", "goal": "c", "way": way, "cites": ["m1"]}
            for way in ("message", "shout")
        ]
        answer = json.dumps({"next_steps": steps, "heated": heated, "safety": safety})
        parsed = chat_analysis.parse(answer, {"m1": "real-1"})
        return [step["way"] for step in parsed["next_steps"]]

    # Anything else than the two leaves it open: the screens offer a message.
    assert ways() == ["message", None]
    # An argument still going isn't settled by text, whatever the model said.
    assert ways(heated=True) == ["call", "call"]
    # Nobody is nudged towards either with someone they may not be safe with.
    assert ways(heated=True, safety=True) == ways(safety=True) == [None, None]


def test_a_goal_asks_for_a_call_only_when_the_read_says_so():
    def way(said=None, **flags):
        goal = {"goal": "a", "why": "b", "cites": ["m1"], **({"way": said} if said else {})}
        answer = json.dumps({"proposed_goal": goal, "safety": False, **flags})
        return chat_analysis.parse(answer, {"m1": "real-1"})["proposed_goal"]["way"]

    assert way() is None and way("message") == "message" and way("call") == "call"
    assert way("message", heated=True) == "call"
    assert way("call", safety=True) is None


@patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True)
@patch("core.process.terminate_process_gracefully", return_value=True)
@patch("app.routes.start_pipecat_process")
@patch("app.routes.create_meeting_bot", return_value="mock-bot-id")
def test_the_journey_is_the_status_after_each_linked_talk(
    _create_bot, start_process, _terminate, _leave_bot, client
):
    start_process.return_value = MagicMock()
    answers = {"felt_heard": 5, "understood": 5, "progress": 4}
    for _ in range(2):
        talk_id = _create_talk(client)
        token = client.get(f"/talks/{talk_id}").json()["invite_token"]
        client.post(f"/talks/{talk_id}/start", json={"meeting_url": MEETING_URL})
        assert client.post(f"/talks/{talk_id}/end").status_code == 200
        client.post(f"/talks/{talk_id}/remember", json={"remember": True})
        client.post(f"/talks/{talk_id}/remember", json={"remember": True, "invite_token": token})
        client.post(f"/talks/{talk_id}/check-in", json=answers)
        client.post(f"/talks/{talk_id}/check-in", json={**answers, "invite_token": token})
    _create_talk(client)  # not finished: not on the journey

    (partner,) = client.get("/partners").json()["partners"]
    journey = client.get(f"/partners/{partner['id']}/journey").json()
    assert [p["label"] for p in journey["points"]] == ["Too early to tell", "Steady"]
    assert journey["points"][-1]["status"] == partner["health"]["status"]
    assert all("%" not in p["label"] for p in journey["points"])


# --- The relationship, filled in for the person to edit ---


def test_the_relationship_is_filled_in_from_the_chat_for_the_person_to_edit(client, phone, model):
    ana = _ana(client)
    _ready(client, ana)
    partner = client.get(f"/partners/{ana}").json()
    assert partner["relationship_context"] == "My sister. We plan around the move."
    assert partner["tags"] == ["Family"]
    assert partner["relationship_suggested"] is True
    # The list on the home screen says the same.
    (listed,) = [p for p in client.get("/partners").json()["partners"] if p["id"] == ana]
    assert listed["tags"] == ["Family"] and listed["relationship_suggested"] is True

    # Their own words replace the guess, and it stops being called one.
    saved = client.put(
        f"/partners/{ana}/relationship",
        json={"relationship_context": " My older sister. ", "tags": ["Family", "Co-Parent", "Family"]},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["relationship_context"] == "My older sister."
    assert saved.json()["tags"] == ["Family", "Co-Parent"]
    assert saved.json()["relationship_suggested"] is False


def test_a_guess_never_replaces_what_the_person_wrote(client, phone, model, monkeypatch):
    import base64

    monkeypatch.setattr(chat_analysis, "REREAD_SECONDS", 0)
    ana = _ana(client)
    _ready(client, ana)
    client.put(f"/partners/{ana}/relationship", json={"relationship_context": "", "tags": []})
    # Even emptied on purpose, a later read leaves it alone.
    model.relationship = {"tag": "Friend", "context": "An old friend."}
    export = (
        "02/03/2026, 12:00 - Ana: Also, the boxes arrive Friday.\n"
        "02/03/2026, 12:05 - Kris: Great, thanks!\n"
    )
    added = client.post(
        f"/partners/{ana}/history/export",
        json={
            "name": "chat.txt",
            "data_base64": base64.b64encode(export.encode()).decode(),
            "utc_offset_minutes": 0,
        },
    )
    assert added.status_code == 200, added.text
    _ready(client, ana)
    assert len(model.calls) == 2
    partner = client.get(f"/partners/{ana}").json()
    assert partner["relationship_context"] == "" and partner["tags"] == []
    assert partner["relationship_suggested"] is False


def test_a_relationship_needs_a_real_message_and_a_tag_from_the_list():
    ids = {"m1": "real-1"}
    ok = chat_analysis._relationship(
        {"tag": "Soulmate", "context": "We talk every day.", "cites": ["m1"]}, ids
    )
    assert ok["context"] == "We talk every day." and ok["tag"] is None
    assert chat_analysis._relationship({"tag": "Family", "context": "x", "cites": ["m9"]}, ids) is None
    assert chat_analysis._relationship(None, ids) is None
    # A score is still never shown, here as anywhere.
    scored = {"tag": "Friend", "context": "You are 90% close.", "cites": ["m1"]}
    assert chat_analysis._relationship(scored, ids) is None


def test_no_guess_when_the_chat_does_not_say(client, phone, model):
    model.relationship = None
    ana = _ana(client)
    _ready(client, ana)
    partner = client.get(f"/partners/{ana}").json()
    assert partner["relationship_context"] == "" and partner["tags"] == []
    assert partner["relationship_suggested"] is False


def test_forgetting_the_chat_takes_an_unchecked_guess_with_it(client, phone, model):
    ana = _ana(client)
    _ready(client, ana)
    assert client.get(f"/partners/{ana}").json()["relationship_suggested"] is True
    assert client.delete(f"/partners/{ana}/history").status_code == 204
    partner = client.get(f"/partners/{ana}").json()
    assert partner["relationship_context"] == "" and partner["tags"] == []
    assert partner["relationship_suggested"] is False


def test_only_the_person_who_added_them_can_describe_them(client, phone, model):
    ana = _ana(client)
    _ready(client, ana)
    other = _another_browser(client)
    _sign_in(other, "stranger@example.com")
    refused = other.put(f"/partners/{ana}/relationship", json={"relationship_context": "Mine", "tags": []})
    assert refused.status_code == 404


# --- The home screen's line per person ---


def test_the_home_screen_gets_each_kept_read_in_a_line(client, phone, model):
    ana = _ana(client)
    _ready(client, ana)
    calls = len(model.calls)
    body = client.get("/chats/glances")
    assert body.status_code == 200, body.text
    (line,) = body.json()["people"]
    assert line["partner_id"] == ana
    assert line["read"] == "ready"
    assert line["insight"] == "You two plan things together."
    assert line["next_step"] == {
        "title": "Talk about the move",
        "goal": "Decide on the move",
        "way": "call",
    }
    assert line["messages"] >= 3 and line["newest_at"]
    # Looking at the home screen never asks the model.
    assert len(model.calls) == calls
    assert "%" not in body.text

    # Only the person who brought the chat in gets a line about it.
    other = _another_browser(client)
    _sign_in(other, "stranger@example.com")
    assert other.get("/chats/glances").json() == {"people": []}


def test_the_home_line_says_when_a_chat_is_still_being_read(client, phone, model, monkeypatch):
    import asyncio

    gate = asyncio.Event()
    asked = model.create

    async def slow(**kwargs):
        await gate.wait()
        return await asked(**kwargs)

    monkeypatch.setattr(model, "create", slow)
    ana = _ana(client)
    (line,) = client.get("/chats/glances").json()["people"]
    assert line["read"] == "reading" and line["insight"] is None
    client.portal.call(gate.set)
    _ready(client, ana)
    (line,) = client.get("/chats/glances").json()["people"]
    assert line["read"] == "ready" and line["insight"]


def test_the_home_line_is_empty_when_the_read_is_off(client, phone, model, monkeypatch):
    ana = _ana(client)
    _ready(client, ana)
    monkeypatch.setenv("DIADI_CHAT_ANALYSIS", "off")
    (line,) = client.get("/chats/glances").json()["people"]
    assert line["read"] == "off" and line["insight"] is None and line["next_step"] is None


def test_the_home_screen_holds_the_insight_to_the_same_rules(client, phone, model, monkeypatch):
    ana = _ana(client)
    _ready(client, ana)

    def line():
        (one,) = client.get("/chats/glances").json()["people"]
        return one

    assert line()["insight"] == "You two plan things together."
    # What the person's page wouldn't show, the home screen doesn't either.
    monkeypatch.setattr(chat_analysis.keep_rules, "may_show", lambda point, by_id: False)
    assert line()["insight"] is None


def test_the_home_screen_says_nothing_about_someone_who_may_be_at_risk(client, phone, model):
    create = model.create

    async def risky(**kwargs):
        answer = await create(**kwargs)
        message = answer.choices[0].message
        message.content = json.dumps({**json.loads(message.content), "safety": True})
        return answer

    model.create = risky
    ana = _ana(client)
    _ready(client, ana)
    (one,) = client.get("/chats/glances").json()["people"]
    assert one["safety"] is True
    assert one["insight"] is None and one["next_step"] is None and one["suggestion"] is None


@pytest.mark.parametrize("screen", ["/partners", "/chats/glances"])
def test_a_read_from_before_the_questions_changed_is_made_again_once(
    client, phone, model, monkeypatch, screen
):
    ana = _ana(client)
    _ready(client, ana)
    client.get(screen)
    assert len(model.calls) == 1  # up to date: nothing to do
    monkeypatch.setattr(chat_analysis, "VERSION", chat_analysis.VERSION + 1)
    client.get(screen)
    assert len(model.calls) == 1  # tried a moment ago
    monkeypatch.setattr(chat_analysis, "REREAD_SECONDS", 0)
    client.get(screen)
    _ready(client, ana)
    assert len(model.calls) == 2
    client.get(screen)
    client.get(f"/partners/{ana}/analysis")
    assert len(model.calls) == 2
