"""Kept chats stay current by themselves (core/live_sync.py)."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import hashlib
import hmac
import json
import time

import pytest

from core import chat_analysis, live_sync
from core.whatsapp_gateway import ChatMessage, ChatSummary
from tests.test_chat_analysis import _ana, _ready, model  # noqa: F401
from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    _another_browser,
    _sign_in,
    client,
)
from tests.test_whatsapp_import import OWNER, _wait_done, phone  # noqa: F401

HMAC_KEY = "test-webhook-key"
ANA = "447700900001@c.us"
OWN = "15550100009@c.us"


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setenv("WAHA_WEBHOOK_HMAC_KEY", HMAC_KEY)
    monkeypatch.delenv("DIADI_LIVE_SYNC", raising=False)
    monkeypatch.setattr(live_sync, "QUIET_SECONDS", 0.05)


def _event(client, chat=ANA, from_me=False, **payload):
    event = {
        "id": "evt_live",
        "event": "message.any" if from_me else "message",
        "session": "default",
        "me": {"id": OWN, "pushName": "Kris"},
        "payload": {
            "id": f"{'true' if from_me else 'false'}_{chat}_LIVE{time.time_ns()}",
            "from": OWN if from_me else chat,
            "to": chat if from_me else OWN,
            "fromMe": from_me,
            "body": "This text is never used",
            "hasMedia": False,
            **payload,
        },
        "engine": "GOWS",
    }
    body = json.dumps(event).encode()
    signature = hmac.new(HMAC_KEY.encode(), body, hashlib.sha512).hexdigest()
    answer = client.post(
        "/whatsapp/webhook",
        content=body,
        headers={
            "content-type": "application/json",
            "x-webhook-hmac": signature,
            "x-webhook-hmac-algorithm": "sha512",
        },
    )
    assert answer.status_code == 200, answer.text
    return answer.json()["outcome"]


def _kept(client, partner_id, count, timeout=10.0) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        history = client.get(f"/partners/{partner_id}/history").json()
        if history["messages"] == count:
            return history
        time.sleep(0.05)
    raise AssertionError(f"expected {count} messages kept: {history}")


def test_a_message_coming_in_is_kept_without_asking(client, phone, live):
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": [ANA]})
    (ana,) = _wait_done(client)
    before = client.get(f"/partners/{ana['partner_id']}/history").json()
    assert before["messages"] == 3 and before["live"] is True
    phone.messages[ANA].append(
        ChatMessage("m4", False, "2026-03-04T08:00:00+00:00", "Friday works for me")
    )
    assert _event(client) == "chat will be read"
    after = _kept(client, ana["partner_id"], 4)
    assert after["latest_text"] == "Friday works for me"
    # It stays "done" throughout: no syncing state for something nobody asked for.
    assert after["status"] == "done"


def test_a_message_the_owner_wrote_is_kept_too(client, phone, live):
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": [ANA]})
    (ana,) = _wait_done(client)
    phone.messages[ANA].append(
        ChatMessage("m4", True, "2026-03-04T08:00:00+00:00", "Yes, let's talk Friday")
    )
    assert _event(client, from_me=True) == "chat will be read"
    after = _kept(client, ana["partner_id"], 4)
    assert after["latest_from_me"] is True


def test_many_events_at_once_read_the_phone_once(client, phone, live):
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": [ANA]})
    (ana,) = _wait_done(client)
    reads = len(phone.ops("chat_messages"))
    phone.messages[ANA].append(ChatMessage("m4", False, "2026-03-04T08:00:00+00:00", "One"))
    phone.messages[ANA].append(ChatMessage("m5", False, "2026-03-04T08:00:05+00:00", "Two"))
    for _ in range(5):
        _event(client)
    _kept(client, ana["partner_id"], 5)
    assert len(phone.ops("chat_messages")) == reads + 1


def test_a_chat_nobody_brought_in_is_never_read(client, phone, live):
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": [ANA]})
    _wait_done(client)
    reads = len(phone.ops("chat_messages"))
    assert _event(client, chat="29384756@lid") == "not a group"
    assert _event(client, chat="447700900099@c.us") == "not a group"
    time.sleep(0.2)
    assert len(phone.ops("chat_messages")) == reads


def test_a_forgotten_chat_stays_forgotten(client, phone, live):
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": [ANA]})
    (ana,) = _wait_done(client)
    assert client.delete(f"/partners/{ana['partner_id']}/history").status_code == 204
    reads = len(phone.ops("chat_messages"))
    phone.messages[ANA].append(ChatMessage("m4", False, "2026-03-04T08:00:00+00:00", "Hello?"))
    assert _event(client) == "not a group"
    assert client.portal.call(live_sync.sweep) == 0
    time.sleep(0.2)
    assert len(phone.ops("chat_messages")) == reads
    history = client.get(f"/partners/{ana['partner_id']}/history").json()
    assert history["messages"] == 0 and history["live"] is False


def test_words_left_out_stay_out(client, phone, live):
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": [ANA]})
    (ana,) = _wait_done(client)
    client.put("/whatsapp/manage/words", json={"words": ["loan"]})
    phone.messages[ANA].append(
        ChatMessage("m4", False, "2026-03-04T08:00:00+00:00", "About the loan")
    )
    phone.messages[ANA].append(ChatMessage("m5", False, "2026-03-04T08:01:00+00:00", "Call me"))
    _event(client)
    after = _kept(client, ana["partner_id"], 4)
    assert after["latest_text"] == "Call me"


def test_an_unsigned_event_changes_nothing(client, phone, live):
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": [ANA]})
    _wait_done(client)
    reads = len(phone.ops("chat_messages"))
    answer = client.post("/whatsapp/webhook", json={"event": "message", "payload": {"from": ANA}})
    assert answer.status_code == 401
    time.sleep(0.2)
    assert len(phone.ops("chat_messages")) == reads


def test_the_switch_turns_it_off(client, phone, live, monkeypatch):
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": [ANA]})
    (ana,) = _wait_done(client)
    monkeypatch.setenv("DIADI_LIVE_SYNC", "off")
    reads = len(phone.ops("chat_messages"))
    assert _event(client) == "not a group"
    assert client.portal.call(live_sync.sweep) == 0
    assert len(phone.ops("chat_messages")) == reads
    assert client.get(f"/partners/{ana['partner_id']}/history").json()["live"] is False
    assert client.get("/whatsapp/manage").json()["live"] is False


def test_the_sweep_catches_what_the_webhook_missed(client, phone, live):
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": [ANA, "29384756@lid"]})
    people = {p["name"]: p["partner_id"] for p in _wait_done(client)}
    reads = len(phone.ops("chat_messages"))
    # Nothing newer on the phone than what is kept: nothing is read.
    phone.chats[0] = ChatSummary(ANA, "Ana", "2026-03-03T11:00:00+00:00")
    assert client.portal.call(live_sync.sweep) == 0
    # Ana's chat moved on; Ben's didn't.
    phone.messages[ANA].append(ChatMessage("m4", True, "2026-12-16T09:00:00+00:00", "On my way"))
    phone.chats[0] = ChatSummary(ANA, "Ana", "2026-12-16T09:00:00+00:00")
    assert client.portal.call(live_sync.sweep) == 1
    _kept(client, people["Ana"], 4)
    assert [c["chat_id"] for c in phone.ops("chat_messages")[reads:]] == [ANA]
    # The next sweep has nothing to do.
    assert client.portal.call(live_sync.sweep) == 0
    assert client.get("/whatsapp/manage").json()["live"] is True


def test_a_chat_that_changed_is_read_by_diadi_again(client, phone, model, live, monkeypatch):
    ana = _ana(client)
    _ready(client, ana)
    assert len(model.calls) == 1
    # Read a moment ago: the new read waits its turn instead of running per message.
    monkeypatch.setattr(chat_analysis, "REREAD_SECONDS", 0.4)
    async def just_read():
        await chat_analysis._save(ana, attempted_at=chat_analysis._now())

    client.portal.call(just_read)
    phone.messages[ANA].append(
        ChatMessage("m4", False, "2026-03-04T08:00:00+00:00", "Friday works for me")
    )
    _event(client)
    _kept(client, ana, 4)
    phone.messages[ANA].append(ChatMessage("m5", True, "2026-03-04T08:05:00+00:00", "Great"))
    _event(client)
    _kept(client, ana, 5)
    end = time.time() + 10
    while len(model.calls) < 2 and time.time() < end:
        time.sleep(0.05)
    time.sleep(0.3)
    assert len(model.calls) == 2
    assert "Great" in model.calls[1]["messages"][1]["content"]


def test_a_look_that_failed_is_tried_again_by_the_next_sweep(client, phone, live):
    """The sweep is what catches a missed look, so a look that failed must
    not count as done."""
    from core.whatsapp_gateway import WhatsAppError

    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": [ANA]})
    (ana,) = [p["partner_id"] for p in _wait_done(client)]
    phone.messages[ANA].append(ChatMessage("m4", True, "2026-12-16T09:00:00+00:00", "On my way"))
    phone.chats[0] = ChatSummary(ANA, "Ana", "2026-12-16T09:00:00+00:00")
    read = phone.chat_messages

    async def down(chat_id, limit):
        raise WhatsAppError("down")

    phone.chat_messages = down
    assert client.portal.call(live_sync.sweep) == 1
    client.portal.call(live_sync.wait)
    assert client.get(f"/partners/{ana}/history").json()["messages"] == 3
    phone.chat_messages = read
    assert client.portal.call(live_sync.sweep) == 1
    _kept(client, ana, 4)
