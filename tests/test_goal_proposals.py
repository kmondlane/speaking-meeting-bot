"""Goals proposed for people with none (core/goal_proposals.py, app/goals_routes.py)."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import json
from unittest.mock import MagicMock, patch

import pytest

from tests.test_chat_analysis import FakeModel, _ana, _ready, model  # noqa: F401
from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    MEETING_URL,
    _another_browser,
    _create_talk,
    _sign_in,
    client,
)
from tests.test_goals import _summarise
from tests.test_whatsapp_import import phone  # noqa: F401


def _goals(client) -> dict:
    res = client.get("/goals")
    assert res.status_code == 200, res.text
    return res.json()


def _accept(client, proposal, goal=None):
    return client.post(
        f"/goals/proposals/{proposal['id']}/accept",
        json={"partner_id": proposal["partner_id"], "goal": goal or proposal["goal"]},
    )


def _dismiss(client, proposal):
    return client.post(
        f"/goals/proposals/{proposal['id']}/dismiss", json={"partner_id": proposal["partner_id"]}
    )


@pytest.fixture
def ended_talk():
    """Makes a finished talk between Alice and Bob, with no summary yet."""
    with (
        patch("app.routes.create_meeting_bot", return_value="mock-bot-id"),
        patch("app.routes.start_pipecat_process", return_value=MagicMock()),
        patch("core.process.terminate_process_gracefully", return_value=True),
        patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True),
    ):

        def make(client, **fields) -> str:
            talk_id = _create_talk(client, **fields)
            client.post(f"/talks/{talk_id}/start", json={"meeting_url": MEETING_URL})
            client.post(f"/talks/{talk_id}/end")
            return talk_id

        yield make


def _summary(talk_id, **changes):
    from core.talk_store import TALK_SUMMARIES

    _summarise(talk_id)
    TALK_SUMMARIES[talk_id] = TALK_SUMMARIES[talk_id].model_copy(update=changes)


def test_nothing_is_proposed_without_a_chat_or_a_talk(client):
    made = client.post("/partners", json={"name": "Carol"})
    assert made.status_code == 201, made.text
    assert _goals(client) == {"goals": [], "proposals": []}


def test_a_chat_proposes_its_cited_goal_with_the_real_messages(client, phone, model):
    ana = _ana(client)
    _ready(client, ana)
    body = _goals(client)
    assert body["goals"] == []
    # The read's goal and its next step rest on the same message: one proposal.
    (proposal,) = body["proposals"]
    assert proposal["goal"] == "Decide on the move together"
    assert (proposal["partner_id"], proposal["source"]) == (ana, "chat")
    assert [q["text"] for q in proposal["quotes"]] == ["Can we talk about the move?"]
    assert len(model.calls) == 1  # proposing asks no model

    stranger = _another_browser(client)
    assert _goals(stranger)["proposals"] == []
    assert _accept(stranger, proposal).status_code == 404
    assert _dismiss(stranger, proposal).status_code == 404


def test_accepting_keeps_the_goal_in_your_words_until_a_talk_has_it(client, phone, model):
    ana = _ana(client)
    _ready(client, ana)
    (proposal,) = _goals(client)["proposals"]
    assert _accept(client, proposal, "   ").status_code == 422
    assert _accept(client, proposal, "x" * 201).status_code == 422
    # Only a proposal's id, and only someone you know.
    assert _accept(client, {**proposal, "id": "anything"}).status_code == 404
    assert _accept(client, {**proposal, "partner_id": "p_nobody"}).status_code == 404
    assert _accept(client, proposal, "Pick a  moving date").status_code == 204

    body = _goals(client)
    (saved,) = body["goals"]
    assert (saved["goal"], saved["stage"]) == ("Pick a moving date", "saved")
    assert body["proposals"] == []
    assert _goals(_another_browser(client))["goals"] == []

    talk = client.post(
        "/talks",
        json={
            "goal": "Pick a moving date",
            "relationship_context": "",
            "partner_name": "Ana",
            "partner_id": ana,
            "from_goal_id": saved["id"],
            "platform": "meet",
            "meeting_url": MEETING_URL,
        },
    )
    assert talk.status_code == 201, talk.text
    # One goal, the talk's: not listed twice.
    (goal,) = _goals(client)["goals"]
    assert (goal["id"], goal["stage"]) == (talk.json()["id"], "setting_up")


def test_a_goal_of_your_own_is_kept_without_a_call(client):
    carol = client.post("/partners", json={"name": "Carol"}).json()["id"]

    def add(who, goal, partner_id=carol):
        return who.post("/goals/saved", json={"partner_id": partner_id, "goal": goal})

    assert add(client, "  Talk  every Sunday ").status_code == 204
    (goal,) = _goals(client)["goals"]
    assert (goal["goal"], goal["stage"]) == ("Talk every Sunday", "saved")
    assert (goal["partner_id"], goal["talk_id"]) == (carol, None)
    assert client.get("/talks").json()["talks"] == []  # no call was planned

    assert add(client, "   ").status_code == 422
    assert add(client, "x" * 201).status_code == 422
    assert add(client, "Something", "p_nobody").status_code == 404
    stranger = _another_browser(client)
    assert add(stranger, "Something").status_code == 404
    assert _goals(stranger)["goals"] == []

    assert client.delete(f"/goals/saved/{goal['id']}").status_code == 204
    assert _goals(client)["goals"] == []


def test_goals_of_your_own_have_a_limit(client, monkeypatch):
    from app import goals_routes

    monkeypatch.setattr(goals_routes, "MAX_SAVED_GOALS", 2)
    carol = client.post("/partners", json={"name": "Carol"}).json()["id"]
    codes = [
        client.post("/goals/saved", json={"partner_id": carol, "goal": f"Goal {n}"}).status_code
        for n in range(3)
    ]
    assert codes == [204, 204, 409]
    assert len(_goals(client)["goals"]) == 2


def test_a_dismissed_goal_stays_away_everywhere(client, phone, model):
    ana = _ana(client)
    read = _ready(client, ana)
    assert read["proposed_goal"] and read["next_steps"][0]["goal"]
    (proposal,) = _goals(client)["proposals"]
    assert _dismiss(client, proposal).status_code == 204
    assert _goals(client) == {"goals": [], "proposals": []}
    read = client.get(f"/partners/{ana}/analysis").json()
    assert read["proposed_goal"] is None
    assert [(s["title"], s["goal"]) for s in read["next_steps"]] == [("Talk about the move", None)]
    (glance,) = client.get("/chats/glances").json()["people"]
    assert glance["next_step"] == {"title": "Talk about the move", "goal": None, "way": "call"}


def test_removing_a_kept_goal_does_not_propose_it_again(client, phone, model):
    _ready(client, _ana(client))
    (proposal,) = _goals(client)["proposals"]
    _accept(client, proposal)
    (saved,) = _goals(client)["goals"]
    assert _another_browser(client).delete(f"/goals/saved/{saved['id']}").status_code == 404
    assert client.delete(f"/goals/saved/{saved['id']}").status_code == 204
    assert client.delete(f"/goals/saved/{saved['id']}").status_code == 404
    assert _goals(client) == {"goals": [], "proposals": []}


def test_a_goal_can_be_accepted_though_a_newer_read_replaced_it(client, phone, model):
    _ready(client, _ana(client))
    (proposal,) = _goals(client)["proposals"]
    seen_before = {**proposal, "id": "c" + "0" * 12}
    assert _accept(client, seen_before, "Talk about the move").status_code == 204
    body = _goals(client)
    assert [g["goal"] for g in body["goals"]] == ["Talk about the move"]
    assert body["proposals"] == []


def test_goals_follow_you_when_you_sign_in_and_go_with_the_account(client, ended_talk):
    talk_id = ended_talk(client)
    _summary(talk_id, key_agreements=[], action_items=[])
    (proposal,) = _goals(client)["proposals"]
    _accept(client, proposal)
    _sign_in(client, "alice@example.com")
    assert "saved" in {g["stage"] for g in _goals(client)["goals"]}
    assert client.delete("/auth/me").status_code == 204
    assert _goals(client) == {"goals": [], "proposals": []}


def test_no_proposal_when_someone_may_be_at_risk(
    client, phone, model, monkeypatch, ended_talk
):
    answer = FakeModel.create

    async def risky(self, **kwargs):
        response = await answer(self, **kwargs)
        message = response.choices[0].message
        message.content = json.dumps({**json.loads(message.content), "safety": True})
        return response

    monkeypatch.setattr(FakeModel, "create", risky)
    ana = _ana(client)
    _ready(client, ana)
    assert _goals(client)["proposals"] == []
    # Nor from a call with them that ended without an agreement.
    talk_id = ended_talk(client, partner_id=ana)
    _summary(talk_id, key_agreements=[], action_items=[])
    assert _goals(client)["proposals"] == []
    monkeypatch.setattr(FakeModel, "create", answer)


def test_goals_kept_for_someone_stay_until_they_are_removed(
    client, ended_talk
):
    import sqlite3

    from core import database

    talk_id = ended_talk(client)
    _summary(talk_id, key_agreements=[], action_items=[])
    (proposal,) = _goals(client)["proposals"]
    _accept(client, proposal, "Something private")
    # They stay one of your people without the talk, so the goal does too.
    assert client.delete(f"/talks/{talk_id}").json() == {"recording": "deleted"}
    (goal,) = _goals(client)["goals"]
    assert (goal["goal"], goal["stage"]) == ("Something private", "saved")
    assert client.delete(f"/partners/{goal['partner_id']}").status_code == 204
    assert _goals(client) == {"goals": [], "proposals": []}
    with sqlite3.connect(database.DB_PATH) as db:
        assert db.execute("SELECT COUNT(*) FROM partner_goals").fetchone() == (0,)


def test_switching_the_read_off_or_removing_them_ends_the_proposal(
    client, phone, model, monkeypatch
):
    ana = _ana(client)
    _ready(client, ana)
    monkeypatch.setenv("DIADI_CHAT_ANALYSIS", "off")
    assert _goals(client)["proposals"] == []
    monkeypatch.delenv("DIADI_CHAT_ANALYSIS")
    (proposal,) = _goals(client)["proposals"]
    _accept(client, proposal)
    assert client.delete(f"/partners/{ana}").status_code == 204
    assert _goals(client) == {"goals": [], "proposals": []}


def test_a_talk_with_no_agreement_proposes_its_goal_again(client, ended_talk):
    talk_id = ended_talk(client)
    # Nothing is said about agreements until there's a real summary.
    _summary(talk_id, key_agreements=[], action_items=[], fallback=True)
    assert _goals(client)["proposals"] == []
    _summary(talk_id, key_agreements=[], action_items=[])
    (proposal,) = _goals(client)["proposals"]
    talk = client.get(f"/talks/{talk_id}").json()
    assert (proposal["source"], proposal["goal"]) == ("talk", talk["goal"])
    assert (proposal["partner_name"], proposal["talk_path"]) == ("Bob", f"/talks/{talk_id}")
    assert proposal["quotes"] == []

    assert _accept(client, proposal).status_code == 204
    body = _goals(client)
    assert {g["stage"] for g in body["goals"]} == {"done", "saved"}
    assert body["proposals"] == []


def test_no_proposal_while_there_is_an_open_goal_or_an_agreement(client, ended_talk):
    talk_id = ended_talk(client)
    _summary(talk_id)  # an agreement and an action, not done yet
    assert _goals(client)["proposals"] == []
    for step in ("a1", "t1"):
        client.post(f"/talks/{talk_id}/follow-ups/{step}", json={"status": "done"})
    body = _goals(client)
    assert [g["stage"] for g in body["goals"]] == ["done"]
    assert body["proposals"] == []


def test_the_other_person_sees_a_goal_only_once_a_call_is_planned_about_it(client, ended_talk):
    talk_id = ended_talk(client)
    _summary(talk_id, key_agreements=[], action_items=[])
    token = client.get(f"/talks/{talk_id}").json()["invite_token"]
    bob = _another_browser(client)
    _sign_in(bob, "bob@example.com")
    claimed = bob.post(f"/talks/{talk_id}/claim", json={"invite_token": token})
    assert claimed.status_code == 200, claimed.text

    secret = "Say what I need from this launch"
    (proposal,) = _goals(client)["proposals"]
    _accept(client, proposal, secret)
    (saved,) = [g for g in _goals(client)["goals"] if g["stage"] == "saved"]

    # Bob shares the call, not the goal: nowhere he can look shows it, and
    # his own proposal from that call is untouched by what Alice did.
    (alice,) = bob.get("/partners").json()["partners"]
    seen = [
        bob.get(path).text
        for path in (
            "/goals",
            "/talks",
            f"/talks/{talk_id}",
            f"/talks/invite/{token}",
            f"/talks/{talk_id}/follow-ups",
            f"/partners/{alice['id']}",
        )
    ]
    assert all(secret not in text for text in seen)
    assert [p["goal"] for p in _goals(bob)["proposals"]] == [proposal["goal"]]
    assert bob.delete(f"/goals/saved/{saved['id']}").status_code == 404

    # Planning a call about it is what shares it.
    planned = _create_talk(
        client, goal=secret, partner_id=proposal["partner_id"], from_goal_id=saved["id"]
    )
    invite = client.get(f"/talks/{planned}").json()["invite_token"]
    assert bob.get(f"/talks/invite/{invite}").json()["goal"] == secret
