"""Changing what you call someone: it shows everywhere you see them, only to
you, and nothing from WhatsApp writes over it."""

# ruff: noqa: F811  (pytest fixtures imported from the other tests)

import base64

import pytest

from core import chat_analysis, database
from core.whatsapp_gateway import ChatSummary
from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    _another_browser,
    _create_talk,
    _sign_in,
    client,
)
from tests.test_whatsapp_import import OWNER, _wait_done, phone  # noqa: F401

ANA = "447700900001@c.us"
YOURS = "Ana from the choir"


def _rename(client, partner_id: str, name: str = YOURS):
    return client.put(f"/partners/{partner_id}/name", json={"name": name})


def _bring_in_ana(client) -> str:
    _sign_in(client, OWNER)
    made = client.post("/whatsapp/import", json={"chat_ids": [ANA]})
    assert made.status_code == 202, made.text
    _wait_done(client)
    return made.json()["picked"][0]


def _accept(client, talk_id: str, name: str = "Ana Lima") -> str:
    token = client.get(f"/talks/{talk_id}").json()["invite_token"]
    accepted = _another_browser(client).post(
        f"/talks/{talk_id}/consent",
        json={"invite_token": token, "invitee_name": name, "consented": True, "recording_agreed": True, "agreed_to": "transcript:30:1"},
    )
    assert accepted.status_code == 200, accepted.text
    return token


def test_the_new_name_shows_everywhere_you_see_them(client):
    ana = client.post("/partners", json={"name": "Ana"}).json()["id"]
    talk = _create_talk(client, partner_name="Ana", partner_id=ana)
    _accept(client, talk)
    kept = client.post("/goals/saved", json={"partner_id": ana, "goal": "Sing together"})
    assert kept.status_code == 204, kept.text
    before = client.get("/people/changes").json()

    renamed = _rename(client, ana, f"  {YOURS.replace(' ', '  ')} ")
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == YOURS
    assert [t["title"] for t in renamed.json()["talks"]] == [f"Call with {YOURS}"]

    assert [p["name"] for p in client.get("/partners").json()["partners"]] == [YOURS]
    goals = client.get("/goals").json()["goals"]
    assert len(goals) == 2 and {g["partner_name"] for g in goals} == {YOURS}
    assert client.get(f"/partners/{ana}/journey").json()["name"] == YOURS
    assert client.get(f"/partners/{ana}/artifacts").json()["name"] == YOURS
    assert client.get("/me/profile").json()["active"][0]["other_name"] == YOURS
    for call in (
        client.get(f"/talks/{talk}").json(),
        client.get("/talks").json()["talks"][0],
    ):
        assert call["partner_name"] == YOURS and call["title"] == f"Call with {YOURS}"
        names = {p["role"]: p["name"] for p in call["participants"]}
        assert names["invitee"] == YOURS and names["creator"] != YOURS
    # Other open screens hear about it.
    assert client.get("/people/changes").json() != before


def test_only_you_see_it(client):
    ana = client.post("/partners", json={"name": "Ana"}).json()["id"]
    first = _create_talk(client, partner_name="Ana", partner_id=ana)
    token = _accept(client, first)
    assert _rename(client, ana).status_code == 200
    # Reading things that also save the call doesn't write the name into it.
    client.get("/goals"), client.get(f"/talks/{first}"), client.get("/me/profile")

    # A call planned after it goes out with the name from before.
    later = _create_talk(client, partner_name=YOURS.upper(), partner_id=ana)
    assert client.get(f"/talks/{later}").json()["partner_name"] == YOURS
    second = client.get(f"/talks/{later}").json()["invite_token"]
    guest = _another_browser(client)
    for invite, name in ((token, "Ana Lima"), (second, None)):
        seen = guest.get(f"/talks/invite/{invite}")
        assert seen.status_code == 200 and YOURS not in seen.text
        assert seen.json()["partner_name"] == "Ana"
        assert name is None or name in seen.text

    async def stored_calls():
        cursor = await database.get_db().execute("SELECT data FROM talks")
        return [row[0] for row in await cursor.fetchall()]

    assert all(YOURS not in data for data in client.portal.call(stored_calls))

    # Nobody else can change it, or finds out they're there.
    assert _rename(guest, ana, "Someone").status_code == 404
    assert client.get(f"/partners/{ana}").json()["name"] == YOURS


@pytest.mark.parametrize("name", ["", "   ", "x" * 81])
def test_a_name_is_needed(client, name):
    ana = client.post("/partners", json={"name": "Ana"}).json()["id"]
    assert _rename(client, ana, name).status_code == 422
    assert client.get(f"/partners/{ana}").json()["name"] == "Ana"


def test_someone_not_yours_or_not_there(client):
    assert _rename(client, "p_nobody").status_code == 404


def test_typing_the_new_name_finds_them(client):
    ana = client.post("/partners", json={"name": "Ana"}).json()["id"]
    _rename(client, ana)
    _create_talk(client, partner_name=YOURS.lower())
    assert [p["id"] for p in client.get("/partners").json()["partners"]] == [ana]


def test_whatsapp_never_writes_over_it(client, phone):
    ana = _bring_in_ana(client)
    assert client.get(f"/partners/{ana}").json()["name"] == "Ana"
    assert _rename(client, ana).status_code == 200

    # The contact changes on the phone, and the chat is brought in again.
    phone.chats[0] = ChatSummary(ANA, "Ana L", "2026-12-16T20:00:00+00:00")
    again = client.post("/whatsapp/import", json={"chat_ids": [ANA]})
    assert again.json()["already_in"] == [ana]
    assert [p["name"] for p in _wait_done(client)] == [YOURS]
    assert [p["name"] for p in client.get("/whatsapp/manage").json()["people"]] == [YOURS]

    async def sync_save_and_restart():
        from core import live_sync

        await live_sync.sweep()
        # Even a save of the whole row with the phone's name leaves it.
        rows = await database.partners_for(None, None) or []
        assert rows == []
        cursor = await database.get_db().execute("SELECT * FROM partners WHERE id = ?", (ana,))
        row = dict(await cursor.fetchone())
        await database.save_partner({**row, "name": "Ana L", "tags": []})
        await database.close_db()
        await database.init_db()

    client.portal.call(sync_save_and_restart)
    assert client.get(f"/partners/{ana}").json()["name"] == YOURS


def test_an_export_still_knows_which_sender_is_them(client, phone):
    """The file has the phone's name for them, not yours."""
    ana = _bring_in_ana(client)
    _rename(client, ana)
    text = "15/12/2026, 09:00 - Ana: Hello\n15/12/2026, 09:01 - Kris: Hi Ana\n"
    sent = client.post(
        f"/partners/{ana}/history/export",
        json={"name": "chat.txt", "data_base64": base64.b64encode(text.encode()).decode()},
    )
    assert sent.status_code == 200, sent.text
    assert sent.json()["added"] == 2


def test_the_read_of_the_chat_is_made_again_with_the_new_name(client, phone, monkeypatch):
    ana = _bring_in_ana(client)
    asked = []

    async def start(partner_id):
        asked.append(partner_id)

    monkeypatch.setattr(chat_analysis, "start", start)
    _rename(client, ana)
    _rename(client, ana)  # nothing changed
    assert asked == [ana]
