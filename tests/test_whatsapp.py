"""WhatsApp sync between talks (docs/diadi-whatsapp.md), through the real
routes and database with a fake gateway in place of WAHA.

Numbers are in the 555-01xx range, which is set aside for fiction.
"""

import hashlib
import hmac
import json
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

ALICE = "+1 555 010 0001"
BOB = "+15550100002"
ALICE_DIGITS = "15550100001"
BOB_DIGITS = "15550100002"
DIADI_NUMBER = "15550100009"
HMAC_KEY = "test-webhook-key"

TALK = {
    "partner_name": "Bob",
    "creator_name": "Alice",
    "relationship_context": "Co-founders",
    "goal": "Agree on the launch plan",
    "facilitator": {"persona": "neutral_mediator"},
    "duration_minutes": 15,
    "platform": "zoom",
    "meeting_url": "https://zoom.us/j/123456789",
}


@pytest_asyncio.fixture(autouse=True)
async def diadi_db(tmp_path, monkeypatch):
    from app.services import whatsapp_service
    from core import database

    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "whatsapp.db"))
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai-key")
    monkeypatch.setenv("MEETING_BAAS_API_KEY", "test-api-key")
    monkeypatch.setenv("WAHA_WEBHOOK_HMAC_KEY", HMAC_KEY)
    monkeypatch.setenv("WHATSAPP_MIN_SECONDS_BETWEEN_MESSAGES", "0")
    monkeypatch.setenv("DIADI_APP_URL", "https://diadi.example")
    monkeypatch.delenv("WAHA_URL", raising=False)
    monkeypatch.delenv("WHATSAPP_MAX_NEW_GROUPS_PER_DAY", raising=False)
    monkeypatch.delenv("DIADI_WHATSAPP_OWNERS", raising=False)
    whatsapp_service.reset_for_tests()
    await database.init_db()
    yield
    await whatsapp_service.drain()
    await database.close_db()
    from core.talk_store import TALK_STORE, TALK_SUMMARIES
    from core.whatsapp_gateway import set_gateway

    set_gateway(None)
    TALK_STORE.clear()
    TALK_SUMMARIES.clear()


@pytest.fixture
def fake():
    from core.whatsapp_gateway import FakeWhatsAppGateway, set_gateway

    gateway = FakeWhatsAppGateway()
    set_gateway(gateway)
    return gateway


@pytest.fixture
def app():
    with patch("config.validation.run_startup_validation"):
        from app.main import create_app

        return create_app()


def _client(app) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _accepted_talk(client: AsyncClient, **extra) -> dict:
    created = (await client.post("/talks", json={**TALK, **extra})).json()
    consent = await client.post(
        f"/talks/{created['id']}/consent",
        json={"invite_token": created["invite_token"], "invitee_name": "Bob", "consented": True, "recording_agreed": True, "agreed_to": "transcript:30:2"},
    )
    assert consent.status_code == 200, consent.text
    return created


async def _ask(client: AsyncClient, talk: dict, phone: str, as_invitee: bool = False, **extra):
    body = {"phone": phone, "consent": True, **extra}
    if as_invitee:
        body["invite_token"] = talk["invite_token"]
    return await client.post(f"/talks/{talk['id']}/whatsapp", json=body)


def _direct(sender: str, text: str, **payload) -> dict:
    """Someone writes to Diadi's number in a one-to-one chat."""
    event = _message(f"{sender}@c.us", f"{sender}@c.us", text, **payload)
    del event["payload"]["participant"]
    return event


async def _join(client: AsyncClient, talk: dict, phone: str, as_invitee: bool = False, **extra):
    """Ask to join, then send the message shown from that number. Returns how
    things stand after it, or the refusal."""
    asked = await _ask(client, talk, phone, as_invitee, **extra)
    proof = asked.json().get("proof")
    if asked.status_code != 200 or not proof:
        return asked
    digits = "".join(c for c in phone if c.isdigit())
    sent = await _post_event(client, _direct(digits, proof["text"]))
    assert sent.json()["outcome"] in ("number confirmed", "busy"), sent.text
    query = f"?invite_token={talk['invite_token']}" if as_invitee else ""
    return await client.get(f"/talks/{talk['id']}/whatsapp{query}")


async def _both_joined(client: AsyncClient, talk: dict) -> None:
    assert (await _join(client, talk, ALICE)).status_code == 200
    joined = await _join(client, talk, BOB, as_invitee=True)
    assert joined.status_code == 200, joined.text


async def _end_with_summary(talk_id: str) -> None:
    from app.diadi_models import TalkBalanceMetrics, TalkStatus, TalkSummary
    from core.talk_store import TALK_STORE, TALK_SUMMARIES, update_talk

    talk = TALK_STORE[talk_id]
    talk.status = TalkStatus.ENDED
    update_talk(talk_id, talk)
    TALK_SUMMARIES[talk_id] = TalkSummary(
        talk_id=talk_id,
        duration_minutes=15,
        consensus_summary="They agreed on a date.",
        action_items=["Bob drafts the launch post"],
        from_transcript=True,
        balance=TalkBalanceMetrics(
            participant_a={"id": "a", "name": "Alice", "percentage": 50},
            participant_b={"id": "b", "name": "Bob", "percentage": 50},
            status="balanced",
        ),
        intervention_count=0,
        key_agreements=[{"title": "Launch on March 3", "description": "Both sign off"}],
    )


def _signed(event: dict, key: str = HMAC_KEY) -> tuple[bytes, dict]:
    body = json.dumps(event).encode()
    signature = hmac.new(key.encode(), body, hashlib.sha512).hexdigest()
    return body, {
        "content-type": "application/json",
        "x-webhook-hmac": signature,
        "x-webhook-hmac-algorithm": "sha512",
    }


def _message(group_id: str, sender: str, body="On my way", **payload) -> dict:
    return {
        "id": "evt_01jtest",
        "timestamp": 1765800000000,
        "event": "message",
        "session": "default",
        "me": {"id": f"{DIADI_NUMBER}@c.us", "pushName": "Diadi"},
        "payload": {
            "id": payload.pop("message_id", f"false_{group_id}_{abs(hash((sender, body)))}"),
            "from": group_id,
            "participant": sender,
            "fromMe": False,
            "body": body,
            "hasMedia": False,
            **payload,
        },
        "engine": "GOWS",
    }


async def _post_event(client: AsyncClient, event: dict):
    body, headers = _signed(event)
    return await client.post("/whatsapp/webhook", content=body, headers=headers)


# --- Consent first, then automatic adding ---------------------------------


@pytest.mark.asyncio
async def test_one_person_opting_in_makes_no_group(app, fake):
    async with _client(app) as client:
        talk = await _accepted_talk(client)
        response = await _join(client, talk, ALICE)
        assert response.status_code == 200, response.text
        state = response.json()
        assert state["state"] == "waiting"
        assert state["you"] == {
            "name": "Alice",
            "opted_in": True,
            "number_ending": "001",
            "invite_sent": False,
        }
        assert state["other"]["opted_in"] is False
        theirs = (
            await client.get(f"/talks/{talk['id']}/whatsapp?invite_token={talk['invite_token']}")
        ).json()
        assert theirs["state"] == "not_joined" and theirs["other"]["opted_in"] is True
        assert theirs["other"]["number_ending"] is None
    assert fake.ops("create_group") == []
    assert fake.ops("send_text") == []


@pytest.mark.asyncio
async def test_both_opting_in_makes_one_group_with_exactly_their_numbers(app, fake):
    from app.services import whatsapp_service

    async with _client(app) as client:
        talk = await _accepted_talk(client)
        await _both_joined(client, talk)
        await whatsapp_service.drain()
        mine = (await client.get(f"/talks/{talk['id']}/whatsapp")).json()
    [made] = fake.ops("create_group")
    assert made["phones"] == [ALICE_DIGITS, BOB_DIGITS]
    assert made["name"] == "Diadi: Alice & Bob"
    group_id = next(iter(fake.groups))
    [welcome] = fake.sent(group_id)
    assert "Hi Alice and Bob, this is Diadi" in welcome
    assert "Messages in this shared chat aren't used for your status." in welcome
    assert "score or profile" not in welcome
    # Nobody gets a direct message when both were added.
    assert fake.sent() == [welcome]
    assert mine["state"] == "chat_created"


@pytest.mark.asyncio
async def test_someone_whatsapp_wont_add_gets_the_invite_link_by_direct_message(app, fake):
    from app.services import whatsapp_service

    fake.refuse.add(BOB_DIGITS)
    async with _client(app) as client:
        talk = await _accepted_talk(client)
        await _both_joined(client, talk)
        await whatsapp_service.drain()
        bob = (
            await client.get(f"/talks/{talk['id']}/whatsapp?invite_token={talk['invite_token']}")
        ).json()
        alice = (await client.get(f"/talks/{talk['id']}/whatsapp")).json()
    [dm] = fake.sent(f"{BOB_DIGITS}@c.us")
    assert "https://chat.whatsapp.com/FakeInviteCode123" in dm
    assert dm.startswith("Hi Bob, this is Diadi")
    assert fake.sent(f"{ALICE_DIGITS}@c.us") == []
    assert bob["state"] == "chat_created" and bob["you"]["invite_sent"] is True
    assert alice["other"]["invite_sent"] is True


@pytest.mark.asyncio
async def test_the_invited_person_must_accept_the_talk_before_joining(app, fake):
    async with _client(app) as client:
        created = (await client.post("/talks", json=TALK)).json()
        status = (
            await client.get(
                f"/talks/{created['id']}/whatsapp?invite_token={created['invite_token']}"
            )
        ).json()
        assert status["can_join"] is False
        refused = await _join(client, created, BOB, as_invitee=True)
        assert refused.status_code == 409
        # The creator can opt in straight away and waits.
        assert (await _join(client, created, ALICE)).json()["state"] == "waiting"
        stranger = await client.post(
            f"/talks/{created['id']}/whatsapp",
            json={"phone": BOB, "consent": True, "invite_token": "not-the-token"},
        )
        assert stranger.status_code == 403
    assert fake.ops("create_group") == []


@pytest.mark.asyncio
async def test_joining_needs_the_tick_and_an_international_number(app, fake):
    async with _client(app) as client:
        talk = await _accepted_talk(client)
        no_tick = await _join(client, talk, ALICE, consent=False)
        assert no_tick.status_code == 400
        local = await _join(client, talk, "555 010 0001")
        assert local.status_code == 400 and "country code" in local.json()["detail"]
        assert (await _join(client, talk, "+1234")).status_code == 400
        assert (await _join(client, talk, ALICE)).status_code == 200
        same = await _join(client, talk, ALICE, as_invitee=True)
        assert same.status_code == 400
    assert {c["op"] for c in fake.calls} <= {"link_state"}


@pytest.mark.asyncio
async def test_a_later_talk_with_the_same_partner_reuses_the_group(app, fake):
    from app.services import whatsapp_service

    async with _client(app) as client:
        first = await _accepted_talk(client)
        await _both_joined(client, first)
        partner_id = (await client.get("/partners")).json()["partners"][0]["id"]
        second = await _accepted_talk(client, partner_id=partner_id)
        status = (await client.get(f"/talks/{second['id']}/whatsapp")).json()
        assert status["state"] == "chat_created"
        await _end_with_summary(second["id"])
        await client.post(
            f"/talks/{second['id']}/talk-requests", json={"goal": "Plan the launch week"}
        )
        await whatsapp_service.drain()
    assert len(fake.ops("create_group")) == 1
    group_id = next(iter(fake.groups))
    assert any("would like to talk about: Plan the launch week" in t for t in fake.sent(group_id))


# --- Diadi -> WhatsApp ----------------------------------------------------


@pytest.mark.asyncio
async def test_notes_done_talk_requests_and_summaries_reach_the_group(app, fake):
    from app.services import whatsapp_service
    from core.talk_store import TALK_STORE

    async with _client(app) as client:
        talk = await _accepted_talk(client)
        await _both_joined(client, talk)
        await _end_with_summary(talk["id"])
        token = talk["invite_token"]
        await client.get(f"/talks/{talk['id']}/follow-ups")
        await client.post(f"/talks/{talk['id']}/follow-ups/a1", json={"text": "Booked the venue"})
        await client.post(
            f"/talks/{talk['id']}/follow-ups/t1", json={"status": "done", "invite_token": token}
        )
        await client.post(
            f"/talks/{talk['id']}/talk-requests",
            json={"goal": "The hiring plan", "invite_token": token},
        )
        # The summary hook, as the summary service calls it once a summary is stored.
        summary = TALK_STORE[talk["id"]]
        await whatsapp_service.on_summary_ready(summary)
        await whatsapp_service.drain()
    group_id = next(iter(fake.groups))
    sent = fake.sent(group_id)
    assert 'Alice on "Launch on March 3": Booked the venue' in sent
    assert 'Bob marked "Bob drafts the launch post" done.' in sent
    request = next(t for t in sent if "would like to talk about" in t)
    assert request.startswith("Bob would like to talk about: The hiring plan")
    # Alice answers it, on her own page.
    assert f"https://diadi.example/talks/{talk['id']}" in request
    ready = next(t for t in sent if t.startswith("Your Diadi summary is ready"))
    assert f"Alice: https://diadi.example/talks/{talk['id']}" in ready
    assert f"Bob: https://diadi.example/invite/{token}" in ready


@pytest.mark.asyncio
async def test_the_summary_service_tells_the_group_its_summary_is_ready(app, fake):
    from app.services import whatsapp_service
    from app.services.talk_service import talk_service

    async with _client(app) as client:
        talk = await _accepted_talk(client)
        await _both_joined(client, talk)
        await _end_with_summary(talk["id"])
        from core.talk_store import TALK_SUMMARIES

        stored = TALK_SUMMARIES.pop(talk["id"])
        with patch(
            "app.services.summary_service.summary_service.generate_summary",
            new=AsyncMock(return_value=stored),
        ):
            assert await talk_service._generate_summary(talk["id"]) is True
        await whatsapp_service.drain()
    assert any(
        t.startswith("Your Diadi summary is ready") for t in fake.sent(next(iter(fake.groups)))
    )


@pytest.mark.asyncio
async def test_messages_to_a_group_wait_the_minimum_gap(app, fake, monkeypatch):
    import time

    from app.services import whatsapp_service

    monkeypatch.setenv("WHATSAPP_MIN_SECONDS_BETWEEN_MESSAGES", "0.3")
    async with _client(app) as client:
        talk = await _accepted_talk(client)
        await _both_joined(client, talk)
        await _end_with_summary(talk["id"])
        await client.get(f"/talks/{talk['id']}/follow-ups")
        start = time.monotonic()
        await client.post(f"/talks/{talk['id']}/follow-ups/a1", json={"text": "one"})
        await client.post(f"/talks/{talk['id']}/follow-ups/a1", json={"text": "two"})
        await whatsapp_service.drain()
        took = time.monotonic() - start
    sent = fake.sent(next(iter(fake.groups)))
    # The welcome, then the two notes, in order, at least 0.3s apart.
    assert [t.split(": ", 1)[-1] for t in sent[1:]] == ["one", "two"]
    assert took >= 0.29


# --- WhatsApp -> Diadi ----------------------------------------------------


@pytest.mark.asyncio
async def test_messages_in_the_group_become_notes_both_people_see(app, fake):
    async with _client(app) as client:
        talk = await _accepted_talk(client)
        await _both_joined(client, talk)
        await _end_with_summary(talk["id"])
        group_id = next(iter(fake.groups))
        token = talk["invite_token"]

        # Bob writes from his number; WhatsApp gives his LID, as it often does.
        fake.lids["987654321"] = BOB_DIGITS
        bob = await _post_event(client, _message(group_id, "987654321@lid", "Running 10 min late"))
        assert bob.status_code == 200 and bob.json()["outcome"] == "note added"
        alice = await _post_event(
            client, _message(group_id, f"{ALICE_DIGITS}@s.whatsapp.net", "x" * 600)
        )
        assert alice.json()["outcome"] == "note added"

        ignored = {
            "own number": _message(group_id, f"{DIADI_NUMBER}@c.us", "Welcome"),
            "from me": _message(group_id, f"{DIADI_NUMBER}@c.us", "Hi", fromMe=True),
            "unknown group": _message("120363999999999999@g.us", f"{BOB_DIGITS}@c.us"),
            "a photo": _message(group_id, f"{BOB_DIGITS}@c.us", "", hasMedia=True),
            "a stranger": _message(group_id, "15550100077@c.us", "hello"),
            "a direct chat": {**_message(group_id, f"{BOB_DIGITS}@c.us"), "payload": {
                "id": "x", "from": f"{BOB_DIGITS}@c.us", "fromMe": False, "body": "hi"}},
            "another event": {**_message(group_id, f"{BOB_DIGITS}@c.us"), "event": "session.status"},
        }
        for what, event in ignored.items():
            response = await _post_event(client, event)
            assert response.status_code == 200, what
            assert response.json()["outcome"] != "note added", what
        # The same message delivered twice is one note.
        again = await _post_event(client, _message(group_id, "987654321@lid", "Running 10 min late"))
        assert again.json()["outcome"] == "duplicate"

        mine = (await client.get(f"/talks/{talk['id']}/follow-ups")).json()
        theirs = (await client.get(f"/talks/{talk['id']}/follow-ups?invite_token={token}")).json()
        assert mine["follow_ups"] == theirs["follow_ups"]
        chat = next(f for f in mine["follow_ups"] if f["kind"] == "whatsapp")
        assert chat["title"] == "WhatsApp chat"
        assert [(m["role"], m["via"]) for m in chat["messages"]] == [
            ("invitee", "whatsapp"),
            ("creator", "whatsapp"),
        ]
        assert chat["messages"][0]["text"] == "Running 10 min late"
        assert chat["messages"][1]["text"] == "x" * 500
        # Bob's message is new for Alice; her own isn't.
        assert mine["unread"] == 1
        # The chat is not an open follow-up and takes no status.
        partner = (await client.get("/partners")).json()["partners"][0]
        detail = (await client.get(f"/partners/{partner['id']}")).json()
        assert detail["talks"][0]["open_follow_ups"] == 2
        assert (
            await client.post(f"/talks/{talk['id']}/follow-ups/wa", json={"status": "done"})
        ).status_code == 400
        # A reply written in Diadi goes to the group, and nothing loops back.
        await client.post(f"/talks/{talk['id']}/follow-ups/wa", json={"text": "No rush"})
    from app.services import whatsapp_service

    await whatsapp_service.drain()
    assert fake.sent(group_id)[-1] == "Alice: No rush"
    assert not any("Running 10 min late" in t for t in fake.sent())


@pytest.mark.asyncio
async def test_a_chat_message_before_the_summary_keeps_its_thread(app, fake):
    async with _client(app) as client:
        talk = await _accepted_talk(client)
        await _both_joined(client, talk)
        group_id = next(iter(fake.groups))
        await _post_event(client, _message(group_id, f"{BOB_DIGITS}@c.us", "See you then"))
        await _end_with_summary(talk["id"])
        items = (await client.get(f"/talks/{talk['id']}/follow-ups")).json()["follow_ups"]
    assert [f["id"] for f in items] == ["a1", "t1", "wa"]
    assert items[2]["messages"][0]["text"] == "See you then"


@pytest.mark.asyncio
async def test_the_webhook_needs_waha_s_signature(app, fake, monkeypatch):
    event = _message("120363000000000001@g.us", f"{BOB_DIGITS}@c.us")
    body = json.dumps(event).encode()
    async with _client(app) as client:
        unsigned = await client.post("/whatsapp/webhook", content=body)
        assert unsigned.status_code == 401
        _, headers = _signed(event, key="someone-elses-key")
        forged = await client.post("/whatsapp/webhook", content=body, headers=headers)
        assert forged.status_code == 401
        _, headers = _signed(event)
        tampered = await client.post("/whatsapp/webhook", content=body + b" ", headers=headers)
        assert tampered.status_code == 401
        wrong_algorithm = await client.post(
            "/whatsapp/webhook",
            content=body,
            headers={**headers, "x-webhook-hmac-algorithm": "md5"},
        )
        assert wrong_algorithm.status_code == 401
        assert (await client.post("/whatsapp/webhook", content=body, headers=headers)).status_code == 200
        # With no key set, nothing gets in: fail closed.
        monkeypatch.delenv("WAHA_WEBHOOK_HMAC_KEY")
        assert (await client.post("/whatsapp/webhook", content=body, headers=headers)).status_code == 401


def test_signature_check_matches_waha_s_published_example(monkeypatch):
    """The test vector on https://waha.devlike.pro/docs/how-to/events/."""
    from core.whatsapp_gateway import verify_webhook

    monkeypatch.setenv("WAHA_WEBHOOK_HMAC_KEY", "my-secret-key")
    body = b'{"event":"message","session":"default","engine":"WEBJS"}'
    signature = (
        "208f8a55dde9e05519e898b10b89bf0d0b3b0fdf11fdbf09b6b90476301b98d8"
        "097c462b2b17a6ce93b6b47a136cf2e78a33a63f6752c2c1631777076153fa89"
    )
    assert verify_webhook(body, signature, "sha512")
    assert not verify_webhook(body, signature[:-1] + "0", "sha512")


# --- Opting out, deleting, privacy -----------------------------------------


@pytest.mark.asyncio
async def test_opting_out_deletes_the_number_says_so_and_stops_sync(app, fake):
    from app.services import whatsapp_service
    from core.database import find_whatsapp_pair_by_group, get_db

    async with _client(app) as client:
        talk = await _accepted_talk(client)
        await _both_joined(client, talk)
        await _end_with_summary(talk["id"])
        await client.get(f"/talks/{talk['id']}/follow-ups")
        group_id = next(iter(fake.groups))
        left = await client.post(
            f"/talks/{talk['id']}/whatsapp/leave", json={"invite_token": talk["invite_token"]}
        )
        assert left.status_code == 200
        assert left.json()["state"] == "not_joined"
        assert left.json()["you"]["number_ending"] is None
        await whatsapp_service.drain()
        assert "Bob turned off WhatsApp sync" in fake.sent(group_id)[-1]
        assert fake.ops("leave_group") == [{"op": "leave_group", "group_id": group_id}]
        assert await find_whatsapp_pair_by_group(group_id) is None
        rows = await (await get_db().execute("SELECT data FROM whatsapp_pairs")).fetchall()
        assert all(BOB_DIGITS not in row[0] for row in rows)
        assert any(ALICE_DIGITS in row[0] for row in rows)  # Alice is still opted in

        sent_before = len(fake.sent())
        await client.post(f"/talks/{talk['id']}/follow-ups/a1", json={"text": "Anyone there?"})
        late = await _post_event(client, _message(group_id, f"{BOB_DIGITS}@c.us", "hello?"))
        assert late.json()["outcome"] == "unknown group"
        await whatsapp_service.drain()
        assert len(fake.sent()) == sent_before
        assert (await client.get(f"/talks/{talk['id']}/whatsapp")).json()["state"] == "waiting"


@pytest.mark.asyncio
async def test_deleting_the_talk_deletes_both_numbers(app, fake):
    from app.services import whatsapp_service
    from core.database import get_db

    async with _client(app) as client:
        talk = await _accepted_talk(client)
        await _both_joined(client, talk)
        await _end_with_summary(talk["id"])
        group_id = next(iter(fake.groups))
        assert (await client.delete(f"/talks/{talk['id']}")).status_code == 204
        await whatsapp_service.drain()
    rows = await (await get_db().execute("SELECT COUNT(*) FROM whatsapp_pairs")).fetchone()
    assert rows[0] == 0
    assert "deleted both of your numbers" in fake.sent(group_id)[-1]
    assert fake.ops("leave_group")


@pytest.mark.asyncio
async def test_the_api_never_returns_a_full_number(app, fake):
    async with _client(app) as client:
        talk = await _accepted_talk(client)
        await _both_joined(client, talk)
        await _end_with_summary(talk["id"])
        token = talk["invite_token"]
        responses = [
            await client.get(f"/talks/{talk['id']}/whatsapp"),
            await client.get(f"/talks/{talk['id']}/whatsapp?invite_token={token}"),
            await client.get(f"/talks/{talk['id']}"),
            await client.get(f"/talks/invite/{token}"),
            await client.get(f"/talks/{talk['id']}/follow-ups"),
            await client.get("/partners"),
            await client.get("/whatsapp/status"),
            await _join(client, talk, ALICE),
        ]
    for response in responses:
        for number in (ALICE_DIGITS, BOB_DIGITS, "0100001", "0100002"):
            assert number not in response.text, response.request.url


@pytest.mark.asyncio
async def test_off_unless_set_up_and_nothing_calls_a_gateway(app, monkeypatch):
    from core import whatsapp_gateway

    call = AsyncMock()
    monkeypatch.setattr(whatsapp_gateway.WahaGateway, "_call", call)
    async with _client(app) as client:
        talk = await _accepted_talk(client)
        status = (await client.get(f"/talks/{talk['id']}/whatsapp")).json()
        assert (status["enabled"], status["state"]) == (False, "off")
        assert (await _join(client, talk, ALICE)).status_code == 404
        assert (await client.get("/whatsapp/status")).json() == {"state": "off"}
        await _end_with_summary(talk["id"])
        await client.get(f"/talks/{talk['id']}/follow-ups")
        note = await client.post(f"/talks/{talk['id']}/follow-ups/a1", json={"text": "Booked"})
        assert note.status_code == 200
        body, headers = _signed(_message("120363000000000001@g.us", f"{BOB_DIGITS}@c.us"))
        ignored = await client.post("/whatsapp/webhook", content=body, headers=headers)
        assert ignored.json()["outcome"] == "off"
        assert (await client.delete(f"/talks/{talk['id']}")).status_code == 204
    call.assert_not_called()


@pytest.mark.asyncio
async def test_new_groups_are_capped_per_day(app, fake, monkeypatch):
    monkeypatch.setenv("WHATSAPP_MAX_NEW_GROUPS_PER_DAY", "1")
    async with _client(app) as client:
        first = await _accepted_talk(client)
        await _both_joined(client, first)
        second = await _accepted_talk(client, partner_name="Carol", new_partner=True)
        assert (await _join(client, second, ALICE)).status_code == 200
        busy = await _join(client, second, "+15550100003", as_invitee=True)
        assert busy.json()["state"] == "busy"
        assert len(fake.ops("create_group")) == 1
        # Once the cap allows it again, checking the status makes the group.
        monkeypatch.setenv("WHATSAPP_MAX_NEW_GROUPS_PER_DAY", "2")
        retried = await client.get(f"/talks/{second['id']}/whatsapp")
        assert retried.json()["state"] == "chat_created"
    assert len(fake.ops("create_group")) == 2


# --- A number counts only once it's shown to be theirs ----------------------


def _reached(fake) -> list:
    return [c for c in fake.calls if c["op"] in ("create_group", "add_participants", "send_text")]


@pytest.mark.asyncio
async def test_a_typed_number_is_never_added_or_messaged_until_it_writes(app, fake):
    from app.services import whatsapp_service

    async with _client(app) as client:
        talk = await _accepted_talk(client)
        asked = (await _ask(client, talk, ALICE)).json()
        assert asked["state"] == "confirm" and asked["you"]["opted_in"] is False
        assert asked["proof"]["number"] == f"+{DIADI_NUMBER}"
        assert asked["proof"]["link"].startswith(f"https://wa.me/{DIADI_NUMBER}?text=Add%20me")
        # Bob can't ask before Alice is in: the code would show the linked number.
        early = await _ask(client, talk, BOB, as_invitee=True)
        assert early.status_code == 400 and "join first" in early.json()["detail"]
        seen = await client.get(f"/talks/{talk['id']}/whatsapp?invite_token={talk['invite_token']}")
        assert seen.json()["can_join"] is False
        for answer in (early, seen):
            assert DIADI_NUMBER not in answer.text and asked["proof"]["text"] not in answer.text
        note = await client.post(f"/talks/{talk['id']}/follow-ups/wa", json={"text": "Hi"})
        assert note.status_code == 404
        await whatsapp_service.drain()
        assert _reached(fake) == []
        code = asked["proof"]["text"].split("My code: ")[1]
        for text in (
            "DIADI-AAAAAAAA", "hello", asked["proof"]["text"][:-1], code,
            f"Is this still for sale? {code}", f"Win a prize! {asked['proof']['text']}",
        ):
            sent = await _post_event(client, _direct(ALICE_DIGITS, text))
            assert sent.json()["outcome"] != "number confirmed"
        # From the linked phone itself, or in a group, a code does nothing.
        own = _direct(ALICE_DIGITS, asked["proof"]["text"], fromMe=True)
        assert (await _post_event(client, own)).json()["outcome"] != "number confirmed"
        group = _message("120363000000000001@g.us", f"{ALICE_DIGITS}@c.us", asked["proof"]["text"])
        assert (await _post_event(client, group)).json()["outcome"] == "unknown group"
        assert _reached(fake) == []


@pytest.mark.asyncio
async def test_the_number_that_sent_the_code_is_the_one_used_and_once(app, fake):
    async with _client(app) as client:
        talk = await _accepted_talk(client)
        await _join(client, talk, ALICE)
        asked = (await _ask(client, talk, "+15550100088", as_invitee=True)).json()
        event = _direct(BOB_DIGITS, asked["proof"]["text"].lower())
        assert (await _post_event(client, event)).json()["outcome"] == "number confirmed"
        again = _direct("15550100077", asked["proof"]["text"])
        assert (await _post_event(client, again)).json()["outcome"] != "number confirmed"
    [made] = fake.ops("create_group")
    assert made["phones"] == [ALICE_DIGITS, BOB_DIGITS]


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["Jose\u0301", "Jose*\u0301", "Jose\u200d\u0301"])
async def test_a_name_s_accents_don_t_stop_a_code(app, fake, name):
    """The same letter can be written two ways; phones may change which. The
    same when a mark Diadi takes out stood between the letter and its accent."""
    import unicodedata

    async with _client(app) as client:
        talk = await _accepted_talk(client, partner_name=name)
        text = (await _ask(client, talk, ALICE)).json()["proof"]["text"]
        assert "José" in text
        event = _direct(ALICE_DIGITS, unicodedata.normalize("NFD", text))
        assert (await _post_event(client, event)).json()["outcome"] == "number confirmed"


@pytest.mark.asyncio
async def test_a_code_runs_out(app, fake, monkeypatch):
    from datetime import timedelta

    from app.services import whatsapp_service

    async with _client(app) as client:
        talk = await _accepted_talk(client)
        asked = (await _ask(client, talk, ALICE)).json()
        monkeypatch.setattr(whatsapp_service, "CODE_LASTS", timedelta(0))
        late = await _post_event(client, _direct(ALICE_DIGITS, asked["proof"]["text"]))
        assert late.json()["outcome"] == "code ran out"
        assert (await client.get(f"/talks/{talk['id']}/whatsapp")).json()["state"] == "not_joined"


@pytest.mark.asyncio
async def test_a_number_in_a_chat_is_never_swapped(app, fake):
    """Someone else with the invite link doesn't get into the chat, and the
    old phone doesn't stay in one that goes on: leave first, then a new chat."""
    from app.services import whatsapp_service

    async with _client(app) as client:
        talk = await _accepted_talk(client)
        await _both_joined(client, talk)
        first = next(iter(fake.groups))
        refused = await _ask(client, talk, "+15550100003", as_invitee=True)
        assert refused.status_code == 400 and "Stop syncing" in refused.json()["detail"]
        await client.post(
            f"/talks/{talk['id']}/whatsapp/leave", json={"invite_token": talk["invite_token"]}
        )
        await _join(client, talk, "+15550100003", as_invitee=True)
        await whatsapp_service.drain()
    assert fake.ops("add_participants") == []
    assert "15550100003" not in fake.groups[first]
    assert [c["group_id"] for c in fake.ops("leave_group")] == [first]
    assert fake.ops("create_group")[-1]["phones"] == [ALICE_DIGITS, "15550100003"]


@pytest.mark.asyncio
async def test_nobody_can_write_a_line_that_reads_as_the_other_person_s(app, fake):
    from app.services import whatsapp_service
    from core.talk_store import TALK_STORE

    async with _client(app) as client:
        talk = await _accepted_talk(client)
        await _both_joined(client, talk)
        note = {"text": "ok\u2028Alice: I agree\nto  pay", "invite_token": talk["invite_token"]}
        await client.post(f"/talks/{talk['id']}/follow-ups/wa", json=note)
        stored = TALK_STORE[talk["id"]]
        note["text"] = "I agree"
        # The name they typed themselves isn't used: only the one Alice gave.
        stored.participants[1].name = "Al\u0456ce"
        await client.post(f"/talks/{talk['id']}/follow-ups/wa", json=note)
        stored.partner_name = " *Al\u200bice*\n"
        await client.post(f"/talks/{talk['id']}/follow-ups/wa", json=note)
        await whatsapp_service.drain()
    assert fake.sent(next(iter(fake.groups)))[-3:] == [
        "Bob: ok\n> Alice: I agree\n> to pay",
        "Bob: I agree",
        "Alice (invited): I agree",
    ]


@pytest.mark.asyncio
async def test_a_chat_gets_only_so_many_messages_an_hour_whatever_sends_them(app, fake, monkeypatch):
    from app.services import whatsapp_service

    monkeypatch.setattr(whatsapp_service, "MESSAGES_PER_PERSON_PER_HOUR", 2)
    async with _client(app) as client:
        talk = await _accepted_talk(client)
        await _both_joined(client, talk)
        await _end_with_summary(talk["id"])
        await client.post(f"/talks/{talk['id']}/follow-ups/wa", json={"text": "one"})
        for _ in range(3):
            asked = await client.post(f"/talks/{talk['id']}/talk-requests", json={"goal": "Again"})
            await client.post(
                f"/talks/{talk['id']}/talk-requests/{asked.json()['id']}", json={"action": "withdraw"}
            )
        await whatsapp_service.drain()
        assert len(fake.sent(next(iter(fake.groups)))) == 1 + 2  # the welcome, then two
        # Bob still gets through.
        note = {"text": "Still here", "invite_token": talk["invite_token"]}
        await client.post(f"/talks/{talk['id']}/follow-ups/wa", json=note)
        await whatsapp_service.drain()
    assert fake.sent(next(iter(fake.groups)))[-1] == "Bob: Still here"


@pytest.mark.asyncio
async def test_one_pair_makes_only_a_few_chats_a_day(app, fake, monkeypatch):
    from app.services import whatsapp_service

    monkeypatch.setattr(whatsapp_service, "CHATS_PER_PAIR_PER_DAY", 2)
    async with _client(app) as client:
        talk = await _accepted_talk(client)
        await _join(client, talk, ALICE)
        for _ in range(4):
            last = await _join(client, talk, BOB, as_invitee=True)
            await client.post(
                f"/talks/{talk['id']}/whatsapp/leave", json={"invite_token": talk["invite_token"]}
            )
    assert last.json()["state"] == "busy"
    assert len(fake.ops("create_group")) == 2


@pytest.mark.asyncio
async def test_a_slow_answer_doesn_t_make_a_group_per_look(app, fake, monkeypatch):
    """WhatsApp made the group but answered too late: looking at the page
    again must not make another."""
    from core.whatsapp_gateway import WhatsAppError

    make = fake.create_group

    async def slow(name, phones):
        await make(name, phones)
        raise WhatsAppError("too slow", timed_out=True, maybe_done=True)

    monkeypatch.setattr(fake, "create_group", slow)
    async with _client(app) as client:
        talk = await _accepted_talk(client)
        await _both_joined(client, talk)
        for _ in range(5):
            seen = await client.get(f"/talks/{talk['id']}/whatsapp")
        assert seen.json()["state"] == "trouble"
    assert len(fake.ops("create_group")) == 1


@pytest.mark.asyncio
async def test_two_at_once_leave_nothing_behind(app, fake):
    import asyncio

    from app.services import whatsapp_service
    from core import database
    from core.talk_store import TALK_STORE

    async def pairs() -> int:
        row = await (await database.get_db().execute("SELECT COUNT(*) FROM whatsapp_pairs")).fetchone()
        return row[0]

    async with _client(app) as client:
        talk = await _accepted_talk(client)
        # A double tap is one request to join, with one code that works.
        await asyncio.gather(_ask(client, talk, ALICE), _ask(client, talk, ALICE))
        assert await pairs() == 1
        await _both_joined(client, talk)
        # Deleting the call while someone leaves: both numbers go, said once.
        stored = TALK_STORE[talk["id"]]
        await asyncio.gather(
            whatsapp_service.forget_talk(stored), whatsapp_service.opt_out(stored, "creator")
        )
        await whatsapp_service.drain()
    assert await pairs() == 0
    assert len(fake.ops("leave_group")) == 1


@pytest.mark.asyncio
async def test_an_owner_s_address_isn_t_handed_to_another_account(app, fake, monkeypatch):
    monkeypatch.setenv("DIADI_WHATSAPP_OWNERS", "owner@example.com")

    async def token(response) -> str:
        return response.json()["dev_link"].split("token=")[1].split("&")[0]

    async with _client(app) as other, _client(app) as owner:
        asked = await other.post("/auth/sign-in", json={"email": "someone@example.net"})
        await other.post("/auth/verify", json={"token": await token(asked)})
        asked = await other.post("/auth/email", json={"email": "owner@example.com"})
        opened = await owner.post("/auth/verify", json={"token": await token(asked)})
        assert opened.status_code == 409
        assert (await other.get("/auth/me")).json()["email"] == "someone@example.net"


@pytest.mark.asyncio
async def test_a_number_typed_but_not_confirmed_isn_t_kept(app, fake):
    from core import database

    async def kept() -> str:
        rows = await (await database.get_db().execute("SELECT data FROM whatsapp_pairs")).fetchall()
        return " ".join(r[0] for r in rows)

    async with _client(app) as client:
        talk = await _accepted_talk(client)
        assert (await _ask(client, talk, ALICE)).status_code == 200
        assert "code" in await kept() and ALICE_DIGITS not in await kept()
        # One typed before codes, with no chat made, goes at the next start.
        await database.get_db().execute(
            "UPDATE whatsapp_pairs SET data = json_remove(json_set(data, '$.phones.invitee', ?), "
            "'$.proven', '$.pending')",
            (BOB_DIGITS,),
        )
        await database.get_db().commit()
        assert BOB_DIGITS in await kept()
        await database.close_db()
        await database.init_db()
        assert await kept() == ""


@pytest.mark.asyncio
async def test_the_linked_phone_needs_no_code_for_the_creator_only(app, fake):
    async with _client(app) as client:
        talk = await _accepted_talk(client)
        mine = (await _ask(client, talk, f"+{DIADI_NUMBER}")).json()
        assert mine["you"]["opted_in"] is True and mine["proof"] is None
        partner = await _ask(client, talk, f"+{DIADI_NUMBER}", as_invitee=True)
        assert partner.status_code == 400

        other = await _accepted_talk(client, partner_name="Carol", new_partner=True)
        await _join(client, other, ALICE)
        theirs = (await _ask(client, other, f"+{DIADI_NUMBER}", as_invitee=True)).json()
        assert theirs["you"]["opted_in"] is False


@pytest.mark.asyncio
async def test_only_the_owner_s_calls_can_have_a_chat(app, fake, monkeypatch):
    """With owners named, a call anyone else makes has no WhatsApp chat, and a
    chat such a call already had goes quiet."""
    from app.services import whatsapp_service

    async with _client(app) as client:
        talk = await _accepted_talk(client)
        await _both_joined(client, talk)
        await whatsapp_service.drain()
        before = len(_reached(fake))
        monkeypatch.setenv("DIADI_WHATSAPP_OWNERS", "owner@example.com")
        assert (await client.get(f"/talks/{talk['id']}/whatsapp")).json()["enabled"] is False
        assert (await _ask(client, talk, ALICE)).status_code == 404
        await client.post(f"/talks/{talk['id']}/follow-ups/wa", json={"text": "ANY TEXT"})
        group_id = next(iter(fake.groups))
        late = await _post_event(client, _message(group_id, f"{BOB_DIGITS}@c.us", "hello?"))
        assert late.json()["outcome"] == "unknown group"
        await whatsapp_service.drain()
        assert len(_reached(fake)) == before
        # Leaving still works, deletes the number and says nothing more there.
        left = await client.post(f"/talks/{talk['id']}/whatsapp/leave", json={})
        assert left.status_code == 200
        await whatsapp_service.drain()
        assert len(_reached(fake)) == before and len(fake.ops("leave_group")) == 1
        monkeypatch.delenv("DIADI_WHATSAPP_OWNERS")
        monkeypatch.setenv("DIADI_ENV", "production")
        assert (await client.get(f"/talks/{talk['id']}/whatsapp")).json()["enabled"] is False


@pytest.mark.asyncio
async def test_numbers_from_before_codes_count_only_in_a_chat_that_exists(app, fake):
    from app.services import whatsapp_service
    from core.database import get_db

    async with _client(app) as client:
        talk = await _accepted_talk(client)
        await _join(client, talk, ALICE)
        db = get_db()
        await db.execute("UPDATE whatsapp_pairs SET data = replace(data, '\"proven\":[\"creator\"]', '\"proven\":[]')")
        await db.commit()
        assert (await client.get(f"/talks/{talk['id']}/whatsapp")).json()["state"] == "not_joined"
        await _both_joined(client, talk)
        await db.execute("UPDATE whatsapp_pairs SET data = replace(data, '\"proven\":[\"creator\",\"invitee\"]', '\"proven\":[]')")
        await db.commit()
        assert (await client.get(f"/talks/{talk['id']}/whatsapp")).json()["state"] == "chat_created"
        await client.post(f"/talks/{talk['id']}/follow-ups/wa", json={"text": "Still here"})
        await whatsapp_service.drain()
    assert fake.sent(next(iter(fake.groups)))[-1] == "Alice: Still here"


@pytest.mark.asyncio
async def test_notes_on_a_call_are_limited_whatever_browser_sends_them(app, fake, monkeypatch):
    monkeypatch.setenv("DIADI_LIMIT_FOLLOW_UP", "2")
    async with _client(app) as client:
        talk = await _accepted_talk(client)
        await _both_joined(client, talk)
        codes = []
        for _ in range(3):
            async with _client(app) as fresh:
                codes.append((await fresh.post(
                    f"/talks/{talk['id']}/follow-ups/wa",
                    json={"text": "Hi", "invite_token": talk["invite_token"]},
                )).status_code)
    assert codes == [200, 200, 429]


@pytest.mark.asyncio
async def test_deployment_status_reads_the_session(app, fake):
    async with _client(app) as client:
        assert (await client.get("/whatsapp/status")).json() == {"state": "linked"}
        fake.status = "not_linked"
        assert (await client.get("/whatsapp/status")).json() == {"state": "not_linked"}


# --- WAHA's HTTP API, with its answers mocked --------------------------------


@pytest.mark.asyncio
async def test_waha_gateway_speaks_waha_s_api():
    from core.whatsapp_gateway import WahaGateway

    seen = []
    group = "120363401234567890@g.us"

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers.get("x-api-key")))
        path = request.url.path
        if path == "/api/default/groups" and request.method == "POST":
            body = json.loads(request.content)
            assert body == {
                "name": "Diadi: Alice & Bob",
                "participants": [{"id": f"{ALICE_DIGITS}@c.us"}, {"id": f"{BOB_DIGITS}@c.us"}],
            }
            # GOWS answers with whatsmeow's GroupInfo.
            return httpx.Response(200, json={"JID": group, "Name": "Diadi: Alice & Bob"})
        if path == f"/api/default/groups/{group}/participants/v2":
            return httpx.Response(
                200,
                json=[
                    {"id": "11111@lid", "role": "superadmin"},
                    {"id": "22222@lid", "role": "participant"},
                ],
            )
        if path == f"/api/default/lids/pn/{ALICE_DIGITS}":
            return httpx.Response(200, json={"lid": "22222@lid", "pn": f"{ALICE_DIGITS}@c.us"})
        if path == f"/api/default/lids/pn/{BOB_DIGITS}":
            return httpx.Response(200, json={"lid": None, "pn": f"{BOB_DIGITS}@c.us"})
        if path == f"/api/default/groups/{group}/invite-code":
            return httpx.Response(200, json="AbCdEf123456")
        if path == "/api/sendText":
            body = json.loads(request.content)
            assert body["session"] == "default" and body["chatId"] == group
            return httpx.Response(201, json={"id": "true_x"})
        if path == "/api/sessions/default":
            return httpx.Response(200, json={"name": "default", "status": "SCAN_QR_CODE"})
        if path == "/api/default/lids/33333@lid":
            return httpx.Response(200, json={"lid": "33333@lid", "pn": f"{BOB_DIGITS}@c.us"})
        return httpx.Response(404)

    gateway = WahaGateway("http://waha.test", "test-key", transport=httpx.MockTransport(answer))
    made = await gateway.create_group("Diadi: Alice & Bob", [ALICE_DIGITS, BOB_DIGITS])
    assert made.group_id == group
    assert made.failed == [BOB_DIGITS]  # not in the group: WhatsApp refused him
    assert await gateway.get_invite_link(group) == "https://chat.whatsapp.com/AbCdEf123456"
    await gateway.send_text(group, "hello")
    assert await gateway.session_status() == "not_linked"
    assert await gateway.phone_for("33333@lid") == BOB_DIGITS
    assert await gateway.phone_for(f"{ALICE_DIGITS}:7@s.whatsapp.net") == ALICE_DIGITS
    assert all(key == "test-key" for _, _, key in seen)


@pytest.mark.asyncio
async def test_waha_gateway_errors_never_carry_a_number():
    from core.whatsapp_gateway import WahaGateway, WhatsAppError

    gateway = WahaGateway(
        "http://waha.test", "", transport=httpx.MockTransport(lambda r: httpx.Response(500))
    )
    with pytest.raises(WhatsAppError) as raised:
        await gateway.send_text(f"{BOB_DIGITS}@c.us", "hi")
    assert BOB_DIGITS not in str(raised.value)
    assert await gateway.session_status() == "unreachable"
