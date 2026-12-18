"""Calls someone made to the owner on WhatsApp (core/whatsapp_calls.py)."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import hashlib
import hmac
import json

from core import database
from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    _another_browser,
    _sign_in,
    client,
)
from tests.test_live_sync import ANA, HMAC_KEY, OWN, live  # noqa: F401
from tests.test_whatsapp_import import OWNER, _wait_done, phone  # noqa: F401

AT = 1772600000  # 2026-03-04T04:53:20Z


def _call(
    client,
    caller=ANA,
    call_id="CALL1",
    name="call.received",
    session="default",
    **payload,
):
    event = {
        "event": name,
        "session": session,
        "me": {"id": OWN},
        "payload": {
            "id": call_id,
            "from": caller,
            "timestamp": AT,
            "isVideo": False,
            "isGroup": False,
            **payload,
        },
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


def _bring_ana(client) -> str:
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": [ANA]})
    (ana,) = _wait_done(client)
    return ana["partner_id"]


def _calls(client, partner_id) -> list:
    return client.get(f"/partners/{partner_id}/journey").json()["whatsapp_calls"]


def _rows(client) -> int:
    async def count():
        cursor = await database.get_db().execute("SELECT COUNT(*) FROM whatsapp_calls")
        return (await cursor.fetchone())[0]

    return client.portal.call(count)


def test_a_call_goes_on_the_timeline_once(client, phone, live):
    ana = _bring_ana(client)
    assert _calls(client, ana) == []
    assert _call(client) == "call kept"
    assert _call(client) == "call kept"  # WAHA sent it again
    assert (
        _call(client, call_id="CALL2", timestamp=AT + 60, isVideo=True) == "call kept"
    )
    assert _calls(client, ana) == [
        {"at": "2026-03-04T04:54:20+00:00", "video": True},
        {"at": "2026-03-04T04:53:20+00:00", "video": False},
    ]


def test_the_caller_may_be_named_by_device_or_private_id(
    client, phone, live, monkeypatch
):
    ana = _bring_ana(client)
    device = ANA.replace("@c.us", ":7@s.whatsapp.net")
    assert _call(client, caller=device) == "call kept"

    async def phone_for(chat_id):
        return ANA.split("@")[0] if chat_id == "29384756@lid" else None

    monkeypatch.setattr(phone, "phone_for", phone_for)
    data = {"CallCreator": "29384756:3@lid"}
    assert (
        _call(client, caller="29384756@lid", call_id="CALL2", _data=data) == "call kept"
    )
    assert len(_calls(client, ana)) == 2


def test_other_calls_are_not_kept(client, phone, live, monkeypatch):
    _bring_ana(client)
    assert _call(client, caller="447700900099@c.us") == "not a kept chat"
    assert _call(client, caller=OWN) == "not a kept chat"
    assert _call(client, isGroup=True) == "a group call"
    assert _call(client, session="another") == "other session"
    assert _call(client, id=None) == "no call id"
    # These don't say who called or that it was answered, so they add nothing.
    assert _call(client, name="call.accepted") == "not a call coming in"
    assert _call(client, name="call.rejected") == "not a call coming in"
    monkeypatch.setenv("DIADI_LIVE_SYNC", "off")
    assert _call(client) == "off"
    assert _rows(client) == 0


def test_an_unsigned_call_is_refused(client, phone, live):
    _bring_ana(client)
    event = {
        "event": "call.received",
        "payload": {"id": "X", "from": ANA, "timestamp": AT},
    }
    assert client.post("/whatsapp/webhook", json=event).status_code == 401
    assert _rows(client) == 0


def test_nobody_else_sees_them(client, phone, live):
    ana = _bring_ana(client)
    _call(client)
    other = _another_browser(client)
    assert other.get(f"/partners/{ana}/journey").status_code == 404


def test_they_are_not_diadi_calls_or_contact(client, phone, live):
    ana = _bring_ana(client)
    before = client.get(f"/partners/{ana}").json()
    _call(client)
    assert client.get(f"/partners/{ana}").json() == before


def test_forgetting_the_chat_removes_them(client, phone, live):
    ana = _bring_ana(client)
    _call(client)
    assert client.delete(f"/partners/{ana}/history").status_code == 204
    assert _rows(client) == 0
    assert _call(client, call_id="CALL2") == "not a kept chat"
    assert _calls(client, ana) == []


def test_removing_the_person_or_the_account_removes_them(client, phone, live):
    ana = _bring_ana(client)
    _call(client)
    assert client.delete(f"/partners/{ana}").status_code == 204
    assert _rows(client) == 0
    client.post("/whatsapp/import", json={"chat_ids": [ANA]})
    _wait_done(client)
    _call(client)
    assert _rows(client) == 1
    assert client.delete("/auth/me").status_code in (200, 204)
    assert _rows(client) == 0
