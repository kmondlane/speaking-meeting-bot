"""Bringing your people in from WhatsApp (docs/diadi-first-run.md, step 3)."""

# ruff: noqa: F811  (pytest fixtures imported from the flow tests)

import asyncio
import time

import httpx
import pytest

from core.whatsapp_gateway import (
    ChatMessage,
    ChatSummary,
    Contact,
    FakeWhatsAppGateway,
    WahaGateway,
    set_gateway,
)
from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    _another_browser,
    _create_talk,
    _sign_in,
    client,
)

OWNER = "kris@example.com"


def _chats(n: int) -> list:
    return [
        ChatSummary(
            f"4477009000{i:02d}@c.us",
            f"Person {i}",
            f"2026-12-{10 + i % 5:02d}T09:00:00+00:00",
        )
        for i in range(n)
    ]


@pytest.fixture
def phone(monkeypatch):
    monkeypatch.setenv("DIADI_WHATSAPP_OWNERS", OWNER)
    monkeypatch.delenv("DIADI_CHAT_IMPORT", raising=False)
    gateway = FakeWhatsAppGateway(status="linked")
    gateway.chats = [
        ChatSummary("447700900001@c.us", "Ana", "2026-12-15T20:00:00+00:00"),
        ChatSummary(
            "120363000000000001@g.us", "Family Group", "2026-12-15T19:00:00+00:00"
        ),
        ChatSummary("29384756@lid", "Ben", "2026-12-14T08:00:00+00:00"),
        ChatSummary("status@broadcast", "Status", None),
    ]
    gateway.messages = {
        "447700900001@c.us": [
            ChatMessage(
                "m2", False, "2026-03-02T10:00:00+00:00", "Can we talk about the move?"
            ),
            ChatMessage(
                "m1", True, "2026-03-01T09:00:00+00:00", "Morning! Coffee later?"
            ),
            ChatMessage("m3", True, "2026-03-03T11:00:00+00:00", "[photo]"),
        ],
        "29384756@lid": [
            ChatMessage("b1", False, "2026-12-14T08:00:00+00:00", "See you Friday")
        ],
    }
    set_gateway(gateway)
    yield gateway
    set_gateway(None)


def _wait_done(client, timeout=10.0) -> list:
    end = time.time() + timeout
    while time.time() < end:
        people = client.get("/whatsapp/import").json()["people"]
        if people and all(p["status"] in ("done", "failed") for p in people):
            return people
        time.sleep(0.05)
    raise AssertionError(f"imports didn't finish: {people}")


def test_the_owner_sees_one_to_one_chats_and_nothing_is_read_yet(client, phone):
    _sign_in(client, OWNER)
    listed = client.get("/whatsapp/chats")
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert [c["name"] for c in body["chats"]] == ["Ana", "Ben"]
    assert "max_people" not in body and "slots_left" not in body
    assert body["phone_ending"] == "0009"
    assert all(c["partner_id"] is None for c in body["chats"])
    assert phone.ops("chat_messages") == []


def test_only_the_owner_may_read_chats(client, phone):
    assert client.get("/whatsapp/chats").status_code == 403
    assert (
        client.post(
            "/whatsapp/import", json={"chat_ids": ["447700900001@c.us"]}
        ).status_code
        == 403
    )
    _sign_in(client, "someone@example.com")
    assert client.get("/whatsapp/chats").status_code == 403
    assert (
        client.post(
            "/whatsapp/import", json={"chat_ids": ["447700900001@c.us"]}
        ).status_code
        == 403
    )
    assert phone.ops("chat_messages") == []


def test_link_whatsapp_before_picking(client, phone):
    phone.status = "not_linked"
    _sign_in(client, OWNER)
    assert client.get("/whatsapp/chats").status_code == 409


def test_bringing_people_in_makes_partners_with_both_sides_kept_encrypted(
    client, phone
):
    _sign_in(client, OWNER)
    started = client.post(
        "/whatsapp/import", json={"chat_ids": ["447700900001@c.us", "29384756@lid"]}
    )
    assert started.status_code == 202, started.text
    people = {p["name"]: p for p in _wait_done(client)}
    assert people["Ana"]["status"] == "done"
    assert people["Ana"]["messages"] == 3
    assert people["Ana"]["oldest_at"].startswith("2026-03-01")
    assert people["Ben"]["messages"] == 1

    partners = {p["name"]: p for p in client.get("/partners").json()["partners"]}
    assert partners["Ana"]["source"] == "whatsapp_import"
    assert partners["Ben"]["source"] == "whatsapp_import"

    # The chat list now says who's already in.
    listed = {c["name"]: c for c in client.get("/whatsapp/chats").json()["chats"]}
    assert listed["Ana"]["partner_id"] == partners["Ana"]["id"]

    # Both sides, oldest first, readable by the server only through its key.
    from core import chat_store

    kept = client.portal.call(chat_store.messages_for, partners["Ana"]["id"])
    assert [(m["from_me"], m["text"]) for m in kept] == [
        (True, "Morning! Coffee later?"),
        (False, "Can we talk about the move?"),
        (True, "[photo]"),
    ]

    async def raw_bodies():
        from core import database

        cursor = await database.get_db().execute("SELECT body FROM chat_messages")
        return [bytes(r[0]) for r in await cursor.fetchall()]

    for body in client.portal.call(raw_bodies):
        assert b"move" not in body and b"Coffee" not in body

    # Picking someone again reads their chat again but makes no second partner.
    again = client.post("/whatsapp/import", json={"chat_ids": ["447700900001@c.us"]})
    assert again.status_code == 202
    _wait_done(client)
    names = [p["name"] for p in client.get("/partners").json()["partners"]]
    assert names.count("Ana") == 1


def test_removing_someone_deletes_what_was_brought_in(client, phone):
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": ["447700900001@c.us"]})
    _wait_done(client)
    ana = client.get("/partners").json()["partners"][0]
    assert client.delete(f"/partners/{ana['id']}").status_code == 204

    from core import chat_store

    assert client.portal.call(chat_store.messages_for, ana["id"]) == []
    assert client.get("/whatsapp/import").json()["people"] == []


def test_deleting_the_account_deletes_what_was_brought_in(client, phone):
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": ["447700900001@c.us"]})
    _wait_done(client)
    ana_id = client.get("/partners").json()["partners"][0]["id"]
    assert client.delete("/auth/me").status_code == 204

    from core import chat_store

    assert client.portal.call(chat_store.messages_for, ana_id) == []


def test_only_chats_offered(client, phone):
    phone.chats = _chats(12)
    _sign_in(client, OWNER)
    # A group, or a number that isn't one of the chats shown, is refused.
    assert (
        client.post(
            "/whatsapp/import", json={"chat_ids": ["120363000000000001@g.us"]}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/whatsapp/import", json={"chat_ids": ["15550000000@c.us"]}
        ).status_code
        == 400
    )
    assert phone.ops("chat_messages") == []


def test_a_chat_that_cannot_be_read_says_so(client, phone):
    _sign_in(client, OWNER)

    async def broken(chat_id, limit):
        from core.whatsapp_gateway import WhatsAppError

        raise WhatsAppError("read a chat: HTTP 500", 500)

    phone.chat_messages = broken
    client.post("/whatsapp/import", json={"chat_ids": ["447700900001@c.us"]})
    (ana,) = _wait_done(client)
    assert ana["status"] == "failed"
    assert ana["messages"] == 0


def test_switched_off_or_without_a_key_nothing_is_read(client, phone, monkeypatch):
    _sign_in(client, OWNER)
    monkeypatch.setenv("DIADI_CHAT_IMPORT", "off")
    assert client.get("/whatsapp/chats").status_code == 404
    assert (
        client.post(
            "/whatsapp/import", json={"chat_ids": ["447700900001@c.us"]}
        ).status_code
        == 404
    )
    monkeypatch.delenv("DIADI_CHAT_IMPORT")
    # Production needs its own key; the development one is never used there.
    monkeypatch.setenv("DIADI_ENV", "production")
    monkeypatch.delenv("DIADI_CHAT_KEY", raising=False)
    assert client.get("/whatsapp/chats").status_code == 503
    assert phone.ops("chat_messages") == []


def test_contacts_are_offered_to_the_owner_only(client, phone):
    phone.contacts = [
        Contact("447700900001@c.us", "Ana", None),
        Contact("447700900005@c.us", "Zoe", "555@lid"),
        Contact(f"{phone.link_phone}@c.us", "Me", None),
    ]
    assert client.get("/whatsapp/contacts").status_code == 403
    assert (
        client.post("/whatsapp/picture", json={"chat_id": "447700900005@c.us"}).status_code
        == 403
    )
    _sign_in(client, OWNER)
    listed = client.get("/whatsapp/contacts").json()["contacts"]
    assert [c["name"] for c in listed] == ["Ana", "Zoe"]
    assert listed[1]["other_id"] == "555@lid"
    assert phone.ops("chat_messages") == []
    phone.status = "not_linked"
    assert client.get("/whatsapp/contacts").status_code == 409


def test_a_contact_without_a_recent_chat_can_be_brought_in(client, phone):
    phone.contacts = [
        Contact("447700900005@c.us", "Zoe", None),
        # Ben, whose chat is listed under his private id.
        Contact("447700900002@c.us", "Ben", "29384756@lid"),
    ]
    _sign_in(client, OWNER)
    started = client.post("/whatsapp/import", json={"chat_ids": ["447700900005@c.us"]})
    assert started.status_code == 202, started.text
    (zoe,) = _wait_done(client)
    assert started.json()["picked"] == [zoe["partner_id"]]
    assert (zoe["name"], zoe["status"], zoe["messages"]) == ("Zoe", "done", 0)

    # Picked from chats, then as a contact: the same person, not a second one.
    first = client.post("/whatsapp/import", json={"chat_ids": ["29384756@lid"]}).json()
    _wait_done(client)
    again = client.post("/whatsapp/import", json={"chat_ids": ["447700900002@c.us"]}).json()
    assert again["picked"] == first["picked"]
    _wait_done(client)
    listed = {c["name"]: c for c in client.get("/whatsapp/contacts").json()["contacts"]}
    assert listed["Ben"]["partner_id"] == first["picked"][0]
    assert {c["chat_id"] for c in phone.ops("chat_messages")} == {
        "447700900005@c.us",
        "29384756@lid",
    }


def test_a_contact_brought_in_is_known_when_their_chat_shows_up(client, phone):
    """Ben is added by number; later his chat is listed under a private id."""
    ben_chat = phone.chats.pop(2)
    phone.contacts = [Contact("447700900002@c.us", "Ben", "29384756@lid")]
    _sign_in(client, OWNER)
    first = client.post("/whatsapp/import", json={"chat_ids": ["447700900002@c.us"]}).json()
    assert first["already_in"] == []
    _wait_done(client)

    phone.chats.append(ben_chat)
    listed = {c["name"]: c for c in client.get("/whatsapp/chats").json()["chats"]}
    assert listed["Ben"]["partner_id"] == first["picked"][0]
    assert listed["Ana"]["partner_id"] is None
    again = client.post("/whatsapp/import", json={"chat_ids": ["29384756@lid"]}).json()
    assert again["picked"] == again["already_in"] == first["picked"]
    assert len(_wait_done(client)) == 1


def test_adding_someone_twice_at_once_adds_them_once(client, phone):
    from concurrent.futures import ThreadPoolExecutor

    _sign_in(client, OWNER)
    listing = phone.list_chats

    async def slow(limit):
        await asyncio.sleep(0.3)
        return await listing(limit)

    phone.list_chats = slow

    def add(_):
        return client.post("/whatsapp/import", json={"chat_ids": ["447700900001@c.us"]})

    with ThreadPoolExecutor(2) as pool:
        both = [r.json() for r in pool.map(add, range(2))]
    assert both[0]["picked"] == both[1]["picked"]
    assert len(_wait_done(client)) == 1


def test_people_can_be_added_one_at_a_time_without_a_cap(client, phone):
    phone.chats = _chats(40)
    _sign_in(client, OWNER)
    for chat in phone.chats:
        added = client.post("/whatsapp/import", json={"chat_ids": [chat.chat_id]})
        assert added.status_code == 202, added.text
    assert len(_wait_done(client)) == 40


def test_everyone_can_be_brought_in_at_once(client, phone):
    phone.chats = _chats(100)
    phone.contacts = [Contact(f"44780000{i:04d}@c.us", f"Saved {i}") for i in range(150)]
    _sign_in(client, OWNER)
    everyone = [c.chat_id for c in phone.chats + phone.contacts]
    # Someone new writes after the list was shown: who was picked still stands.
    phone.chats = [ChatSummary("447999999999@c.us", "Newcomer"), *phone.chats]
    added = client.post("/whatsapp/import", json={"chat_ids": everyone})
    assert added.status_code == 202, added.text
    assert len(set(added.json()["picked"])) == 250
    assert added.json()["already_in"] == []
    assert len(_wait_done(client, timeout=60)) == 250


def test_an_address_book_leaves_room_for_people_added_by_hand(
    client, phone, monkeypatch
):
    monkeypatch.setattr("app.diadi_routes.MAX_PARTNERS", 2)
    phone.chats = _chats(5)
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": [c.chat_id for c in phone.chats]})
    assert len(_wait_done(client)) == 5
    assert client.post("/partners", json={"name": "Sam"}).status_code == 201
    # Someone named for a call is kept too, and the cap still holds by hand.
    _create_talk(client, partner_name="Tess")
    names = {p["name"]: p["source"] for p in client.get("/partners").json()["partners"]}
    assert names["Tess"] == "manual"
    assert client.post("/partners", json={"name": "Uma"}).status_code == 429


def test_one_person_picked_under_both_ids_is_added_once(client, phone):
    phone.contacts = [Contact("447700900002@c.us", "Ben", "29384756@lid")]
    _sign_in(client, OWNER)
    added = client.post(
        "/whatsapp/import",
        json={"chat_ids": ["29384756@lid", "447700900002@c.us"]},
    ).json()
    assert len(added["picked"]) == 1
    assert added["already_in"] == []
    assert len(_wait_done(client)) == 1


def test_a_picked_persons_picture(client, phone):
    phone.pictures = {
        "447700900001@c.us": b"\xff\xd8\xff" + b"0" * 20,
        "29384756@lid": b"<svg onload=alert(1)>",
    }
    _sign_in(client, OWNER)

    def picture(chat_id):
        return client.post("/whatsapp/picture", json={"chat_id": chat_id})

    ana = picture("447700900001@c.us")
    assert (ana.status_code, ana.headers["content-type"]) == (200, "image/jpeg")
    assert "no-store" in ana.headers["cache-control"]
    assert picture("29384756@lid").status_code == 204  # not a picture
    assert picture("447700900009@c.us").status_code == 204  # none to show
    assert picture("120363000000000001@g.us").status_code == 400
    phone.fail = True
    assert picture("447700900001@c.us").status_code == 204


def _waha(handler):
    return WahaGateway(
        "http://waha.test", "key", transport=httpx.MockTransport(handler)
    )


@pytest.mark.asyncio
async def test_waha_chats_leave_out_groups_and_never_show_a_whole_number():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/default/chats"
        assert request.url.params["sortBy"] == "conversationTimestamp"
        return httpx.Response(
            200,
            json=[
                {
                    "id": "447700900001@c.us",
                    "name": "Ana",
                    "conversationTimestamp": 1765828800,
                },
                {"id": {"_serialized": "120363000000000001@g.us"}, "name": "Family"},
                {
                    "id": {"user": "29384756", "server": "lid"},
                    "name": None,
                    "timestamp": 1765700000000,
                },
                {"id": "status@broadcast", "name": "Status"},
            ],
        )

    chats = await _waha(handler).list_chats(10)
    assert [(c.chat_id, c.name) for c in chats] == [
        ("447700900001@c.us", "Ana"),
        ("29384756@lid", "Number ending 4756"),
    ]
    assert chats[0].last_at.startswith("2025-12-15")
    assert chats[1].last_at is not None


@pytest.mark.asyncio
async def test_waha_messages_are_text_only_oldest_first():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/default/chats/447700900001@c.us/messages"
        assert request.url.params["downloadMedia"] == "false"
        return httpx.Response(
            200,
            json=[
                {"id": "b", "timestamp": 1765828900, "fromMe": False, "body": "Second"},
                {
                    "id": {"_serialized": "a"},
                    "timestamp": 1765828800,
                    "fromMe": True,
                    "body": "First",
                },
                {
                    "id": "c",
                    "timestamp": 1765829000,
                    "fromMe": False,
                    "body": "",
                    "hasMedia": True,
                    "type": "image",
                },
                {"id": "d", "timestamp": None, "body": "no time"},
            ],
        )

    messages = await _waha(handler).chat_messages("447700900001@c.us", 50)
    assert [(m.message_id, m.from_me, m.text) for m in messages] == [
        ("a", True, "First"),
        ("b", False, "Second"),
        ("c", False, "[photo]"),
    ]


def test_while_whatsapp_is_still_taking_in_history_the_list_says_so(
    client, phone, monkeypatch
):
    """Right after linking, WAHA is busy with the phone's history and the
    chat list can time out. The picker says to try again, not that the
    gateway is down."""
    from core.whatsapp_gateway import WhatsAppError

    async def busy(limit):
        raise WhatsAppError("list chats: gateway unreachable", timed_out=True)

    _sign_in(client, OWNER)
    monkeypatch.setattr(phone, "list_chats", busy)
    answer = client.get("/whatsapp/chats")
    assert answer.status_code == 504
    assert "still bringing in your history" in answer.json()["detail"]

    async def down(limit):
        raise WhatsAppError("list chats: gateway unreachable")

    monkeypatch.setattr(phone, "list_chats", down)
    answer = client.get("/whatsapp/chats")
    assert answer.status_code == 502


@pytest.mark.asyncio
async def test_waha_chat_reads_wait_longer_and_report_a_timeout():
    from core.whatsapp_gateway import READ_TIMEOUT_SECONDS, WhatsAppError

    waits = []

    def slow(request: httpx.Request) -> httpx.Response:
        waits.append(request.extensions["timeout"]["read"])
        raise httpx.ReadTimeout("slow", request=request)

    gateway = _waha(slow)
    with pytest.raises(WhatsAppError) as caught:
        await gateway.list_chats(30)
    assert caught.value.timed_out
    with pytest.raises(WhatsAppError):
        await gateway.chat_messages("447700900001@c.us", 10)
    assert waits == [READ_TIMEOUT_SECONDS, READ_TIMEOUT_SECONDS]

    def refused(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(WhatsAppError) as caught:
        await _waha(refused).list_chats(30)
    assert not caught.value.timed_out


@pytest.mark.asyncio
async def test_waha_contacts_are_saved_people_once_each():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/default/lids":
            return httpx.Response(200, json=[{"lid": "77@lid", "pn": "447700900001@c.us"}])
        assert request.url.path == "/api/contacts/all"
        assert request.url.params["session"] == "default"
        return httpx.Response(
            200,
            json=[
                {"id": "447700900002@c.us", "name": "Zoe", "pushname": "zo"},
                {"id": "447700900001@c.us", "name": "Ana", "pushname": "Ana P"},
                {"id": "77@lid", "name": "Ana"},
                # Not saved contacts: only a push name, or said not to be one.
                {"id": "447700900003@c.us", "name": "", "pushname": "Stranger"},
                {"id": "447700900004@c.us", "name": "Stranger", "pushname": "Stranger"},
                {"id": "447700900005@c.us", "name": "Shop", "isMyContact": False},
                {"id": "447700900006@c.us", "name": "+44 7700 900006"},
                {"id": "447700900007@c.us", "name": "Me", "isMe": True},
                {"id": "120363000000000001@g.us", "name": "Family"},
                # Saved under the very name they use.
                {"id": "447700900008@c.us", "name": "Mo", "pushname": "Mo", "isMyContact": True},
            ],
        )

    found = await _waha(handler).list_contacts()
    assert [(c.name, c.chat_id, c.other_id) for c in found] == [
        ("Ana", "447700900001@c.us", "77@lid"),
        ("Mo", "447700900008@c.us", None),
        ("Zoe", "447700900002@c.us", None),
    ]


@pytest.mark.asyncio
async def test_waha_contacts_still_list_when_it_wont_pair_ids():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/default/lids":
            return httpx.Response(500)
        return httpx.Response(200, json=[{"id": "447700900002@c.us", "name": "Zoe"}])

    assert [c.name for c in await _waha(handler).list_contacts()] == ["Zoe"]
    assert await _waha(handler).other_ids() == {}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url, fetched",
    [
        ("https://pps.whatsapp.net/v/a.jpg?oh=1", True),
        ("http://pps.whatsapp.net/a.jpg", False),
        ("https://pps.whatsapp.net.evil.test/a.jpg", False),
        ("https://evil.test/?x=.whatsapp.net", False),
        ("https://169.254.169.254/latest", False),
        ("https://pps.whatsapp.net:8443/a.jpg", False),
        (None, False),
    ],
)
async def test_pictures_come_only_from_whatsapp_and_never_get_the_key(url, fetched):
    asked = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "waha.test":
            assert "refresh" not in request.url.params
            return httpx.Response(200, json={"url": url})
        asked.append(str(request.url))
        assert "x-api-key" not in request.headers
        return httpx.Response(200, content=b"picture")

    picture = await _waha(handler).profile_picture("447700900001@c.us")
    assert picture == (b"picture" if fetched else None)
    assert asked == ([url] if fetched else [])


@pytest.mark.asyncio
async def test_a_picture_that_is_too_big_is_left_out():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "waha.test":
            return httpx.Response(200, json={"url": "https://pps.whatsapp.net/a.jpg"})
        return httpx.Response(200, content=b"x" * (2 * 1024 * 1024 + 1))

    assert await _waha(handler).profile_picture("447700900001@c.us") is None
