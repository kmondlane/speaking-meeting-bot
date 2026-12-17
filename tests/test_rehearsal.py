"""Rehearsal: Diadi plays the other person (core/rehearsal.py)."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import json
from types import SimpleNamespace

import pytest

from core import talk_coach
from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    _another_browser,
    _create_talk,
    client,
)
from tests.test_talk_coach import _talk_with_ana
from tests.test_whatsapp_import import phone  # noqa: F401


class FakePartner:
    def __init__(self):
        self.calls = []
        self.answer = {"reply": "I'm 100% sure the date works.", "note": "That sounded warm."}
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        content = json.dumps(self.answer)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


@pytest.fixture
def partner(monkeypatch):
    fake = FakePartner()
    monkeypatch.setattr(talk_coach, "client", fake)
    monkeypatch.delenv("DIADI_CHAT_ANALYSIS", raising=False)
    return fake


def _user(fake) -> str:
    return fake.calls[-1]["messages"][1]["content"]


def test_they_open_then_reply_with_a_note_on_yours(client, partner):
    talk_id = _create_talk(client)
    opened = client.post(f"/talks/{talk_id}/rehearse", json={"style": "pushes_back"}).json()
    assert opened["status"] == "ready" and opened["reply"], opened
    # Nothing of yours yet, so no note.
    assert opened["note"] is None
    assert "You are NOT that person" in partner.calls[0]["messages"][0]["content"]
    assert "Play Bob as pushes back" in _user(partner)
    assert "hasn't started" in _user(partner)

    turns = [{"from": "them", "text": opened["reply"]}, {"from": "you", "text": "Can we pick a date?"}]
    body = client.post(
        f"/talks/{talk_id}/rehearse", json={"style": "pushes_back", "mode": "agreement", "turns": turns}
    ).json()
    # A reply may say "100%"; the coaching note never scores.
    assert body["reply"] == "I'm 100% sure the date works."
    assert body["note"] == "That sounded warm."
    assert "The reader: Can we pick a date?" in _user(partner)
    assert "reaching an agreement" in _user(partner)


def test_coaching_off_and_scored_notes_dropped(client, partner):
    talk_id = _create_talk(client)
    turns = [{"from": "you", "text": "Hi Bob."}]
    off = client.post(f"/talks/{talk_id}/rehearse", json={"guidance": "off", "turns": turns}).json()
    assert off["note"] is None and '"note"' not in _user(partner)
    partner.answer = {"reply": "Hi.", "note": "That was 8/10."}
    scored = client.post(f"/talks/{talk_id}/rehearse", json={"turns": turns}).json()
    assert scored["reply"] == "Hi." and scored["note"] is None


def test_only_the_importer_rehearses_with_the_chat(client, phone, partner):
    talk_id = _talk_with_ana(client)
    mine = client.post(f"/talks/{talk_id}/rehearse", json={}).json()
    assert mine["uses_chat"] is True
    assert "Ana: Can we talk about the move?" in _user(partner)

    token = client.get(f"/talks/{talk_id}").json()["invite_token"]
    theirs = _another_browser(client).post(f"/talks/{talk_id}/rehearse", json={"invite_token": token}).json()
    assert theirs["uses_chat"] is False
    assert "Can we talk about the move?" not in _user(partner)


def test_the_chat_is_not_used_with_analysis_switched_off(
    client, phone, partner, monkeypatch
):
    talk_id = _talk_with_ana(client)
    monkeypatch.setenv("DIADI_CHAT_ANALYSIS", "off")
    body = client.post(f"/talks/{talk_id}/rehearse", json={}).json()
    assert body["uses_chat"] is False
    assert "Can we talk about the move?" not in _user(partner)


def test_strangers_and_bad_input_are_refused(client, partner):
    talk_id = _create_talk(client)
    assert _another_browser(client).post(f"/talks/{talk_id}/rehearse", json={}).status_code == 403
    bad = client.post(f"/talks/{talk_id}/rehearse", json={"style": "cruel"})
    assert bad.status_code == 422
    assert partner.calls == []
