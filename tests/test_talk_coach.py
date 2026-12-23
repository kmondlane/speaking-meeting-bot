"""Getting ready for a talk (core/talk_coach.py, app/coach_routes.py)."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import json
import re
from types import SimpleNamespace

import pytest

from core import talk_coach
from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    _another_browser,
    _create_talk,
    _sign_in,
    client,
)
from tests.test_whatsapp_import import OWNER, _wait_done, phone  # noqa: F401


class FakeCoach:
    """Answers by task, citing the short ids it was given."""

    def __init__(self):
        self.calls = []
        self.fail = False
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("down")
        system, user = (
            kwargs["messages"][0]["content"],
            kwargs["messages"][1]["content"],
        )
        ids = re.findall(r"^(m\d+) ", user, re.MULTILINE)
        if "where it could get hard" in system:
            answer = {
                "points": [
                    {
                        "title": "Timing",
                        "text": "When to move.",
                        "try_saying": "Can we pick a month?",
                        "cites": ids[1:2],
                    },
                    {
                        "title": "Made up",
                        "text": "x",
                        "try_saying": "y",
                        "cites": ["m99"],
                    },
                    {
                        "title": "Scored",
                        "text": "85% likely.",
                        "try_saying": "z",
                        "cites": ids[:1],
                    },
                ],
                "motivators": [{"text": "Ana wants to plan early.", "cites": ids[1:2]}],
                "watch_for": [
                    {"text": "Plans get settled by message.", "cites": ids[:2]}
                ],
            }
        elif "first words" in system:
            answer = {
                "lines": [
                    {
                        "text": "I'd like us to find a way forward together.",
                        "why": "Shared aim",
                    },
                    {
                        "text": "Can I start with what matters to me?",
                        "why": "Opens gently",
                    },
                    {"text": "I've been thinking about this a lot.", "why": "Honest"},
                    {"text": "A fourth", "why": "Too many"},
                ]
            }
        else:
            answer = {
                "clarity": {"level": "strong", "note": "It says what happened."},
                "directness": {"level": "fine", "note": "Clear ask."},
                "warmth": {"level": "needs_care", "note": "It could sound like blame."},
                "refinement": {
                    "quote": "you don't care about my time",
                    "instead": "I feel stretched when plans change late",
                    "why": "It talks about you, not them.",
                },
            }
        content = json.dumps(answer)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
        )


@pytest.fixture
def coach(monkeypatch):
    fake = FakeCoach()
    monkeypatch.setattr(talk_coach, "client", fake)
    monkeypatch.delenv("DIADI_CHAT_ANALYSIS", raising=False)
    return fake


def _talk_with_ana(client):
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": ["447700900001@c.us"]})
    (ana,) = _wait_done(client)
    return _create_talk(client, partner_name="Ana", partner_id=ana["partner_id"])


def test_the_importer_gets_points_cited_from_the_chat(client, phone, coach):
    talk_id = _talk_with_ana(client)
    client.put(
        f"/talks/{talk_id}/prep", json={"text": "I want to talk about the move."}
    )
    body = client.post(f"/talks/{talk_id}/coach/friction", json={}).json()
    assert body["status"] == "ready" and body["uses_chat"] is True, body
    # Points citing nothing real, or with a score, are dropped.
    assert [p["title"] for p in body["points"]] == ["Timing"]
    assert body["points"][0]["cites"] == ["m2"]
    assert body["quotes"]["m2"]["text"] == "Can we talk about the move?"
    assert body["motivators"][0]["text"] == "Ana wants to plan early."
    assert body["messages_read"] == 3
    (call,) = coach.calls
    assert "No scores, percentages, probabilities" in call["messages"][0]["content"]
    user = call["messages"][1]["content"]
    assert "Ana: Can we talk about the move?" in user
    assert "I want to talk about the move." in user


def test_the_chat_is_not_read_with_analysis_switched_off(
    client, phone, coach, monkeypatch
):
    talk_id = _talk_with_ana(client)
    monkeypatch.setenv("DIADI_CHAT_ANALYSIS", "off")
    body = client.post(f"/talks/{talk_id}/coach/friction", json={}).json()
    assert (
        body["uses_chat"] is False and body["motivators"] == [] and body["quotes"] == {}
    )
    assert "Messages, oldest first" not in coach.calls[0]["messages"][1]["content"]


def test_the_partner_never_gets_the_creators_chat(client, phone, coach):
    talk_id = _talk_with_ana(client)
    token = client.get(f"/talks/{talk_id}").json()["invite_token"]
    partner = _another_browser(client)
    body = partner.post(
        f"/talks/{talk_id}/coach/friction", json={"invite_token": token}
    ).json()
    assert body["status"] == "ready" and body["uses_chat"] is False, body
    assert body["motivators"] == [] and body["quotes"] == {}
    user = coach.calls[0]["messages"][1]["content"]
    assert "Messages" not in user and "Can we talk about the move?" not in user
    # Without the chat, points carry no citations.
    assert body["points"][0]["cites"] == []


def test_the_creators_words_about_the_pair_stay_with_the_creator(client, coach):
    talk_id = _create_talk(client, relationship_context="Sisters since the feud")
    token = client.get(f"/talks/{talk_id}").json()["invite_token"]
    invited = _another_browser(client)

    def asked(who, path, **body):
        coach.calls.clear()
        who.post(f"/talks/{talk_id}/{path}", json=body)
        assert coach.calls, path
        return json.dumps([c["messages"] for c in coach.calls])

    rehearsal = {"style": "open", "mode": "opening", "turns": [{"from": "you", "text": "Hi"}]}
    for path, body in (("coach/friction", {}), ("coach/openers", {}), ("rehearse", rehearsal)):
        assert "since the feud" in asked(client, path, **body), path
        assert "since the feud" not in asked(invited, path, invite_token=token, **body), path


def test_a_stranger_gets_nothing(client, coach):
    talk_id = _create_talk(client)
    stranger = _another_browser(client)
    for path in ("friction", "openers"):
        assert (
            stranger.post(f"/talks/{talk_id}/coach/{path}", json={}).status_code == 403
        )
    assert (
        stranger.post(f"/talks/{talk_id}/coach/tone", json={"draft": "hi"}).status_code
        == 403
    )
    assert coach.calls == []


def test_three_openers_and_a_refinement(client, coach):
    talk_id = _create_talk(client)
    body = client.post(f"/talks/{talk_id}/coach/openers", json={}).json()
    assert body["status"] == "ready" and len(body["lines"]) == 3
    again = client.post(
        f"/talks/{talk_id}/coach/openers",
        json={
            "instruction": "warmer",
            "previous": [line["text"] for line in body["lines"]],
        },
    ).json()
    assert again["status"] == "ready"
    user = coach.calls[1]["messages"][1]["content"]
    assert "Agree on the launch date" in user and "warmer" in user
    assert "find a way forward together" in user


def test_the_tone_check_in_words_with_a_quoted_change(client, coach):
    talk_id = _create_talk(client)
    draft = "Bob, it feels like you don't care about my time when plans change."
    body = client.post(f"/talks/{talk_id}/coach/tone", json={"draft": draft}).json()
    assert body["status"] == "ready"
    assert (body["clarity"]["level"], body["warmth"]["level"]) == (
        "strong",
        "needs_care",
    )
    assert body["refinement"]["instead"] == "I feel stretched when plans change late"
    # A change to words that aren't in the draft is dropped.
    other = client.post(
        f"/talks/{talk_id}/coach/tone", json={"draft": "Bob, can we talk?"}
    ).json()
    assert other["refinement"] is None


def test_no_model_and_failures_say_so(client, coach, monkeypatch):
    talk_id = _create_talk(client)
    coach.fail = True
    assert (
        client.post(f"/talks/{talk_id}/coach/openers", json={}).json()["status"]
        == "failed"
    )
    monkeypatch.setattr(talk_coach, "client", None)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert (
        client.post(f"/talks/{talk_id}/coach/friction", json={}).json()["status"]
        == "no_model"
    )
