"""Deleting a call deletes its recording at MeetingBaas, and Diadi never says
it is gone until MeetingBaas confirms. MeetingBaas is always a stand-in."""

from datetime import timedelta
from unittest.mock import AsyncMock, Mock, patch

import pytest
import pytest_asyncio
import requests
from httpx import ASGITransport, AsyncClient

from core import database, recording_deletion
from scripts.meetingbaas_api import delete_recording

BOT = "0b7c1c1e-3f0e-4a56-9d43-1d2f7a3b4c5d"
KEY = "test-api-key"


@pytest_asyncio.fixture(autouse=True)
async def diadi_db(tmp_path, monkeypatch):
    monkeypatch.setenv("MEETING_BAAS_API_KEY", KEY)
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "diadi-test.db"))
    await database.init_db()
    yield
    from core.talk_store import TALK_STORE

    TALK_STORE.clear()
    await database.close_db()


@pytest.fixture
def meetingbaas(no_recording_deleted_over_the_network):
    return no_recording_deleted_over_the_network


def _answer(status, body=None):
    return Mock(status_code=status, json=lambda: body or {"success": status == 200})


@pytest.fixture
def app():
    with patch("config.validation.run_startup_validation"):
        from app.main import create_app

        return create_app()


def _browser(app) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _call(browser, bot_id=BOT) -> str:
    """A finished call, made by this browser."""
    from app.diadi_models import TalkStatus
    from core.talk_store import get_talk_async, update_talk

    made = await browser.post(
        "/talks",
        json={
            "goal": "Pick a date",
            "relationship_context": "Friends",
            "partner_name": "Bob",
            "platform": "zoom",
            "meeting_url": "https://zoom.us/j/123456789",
        },
    )
    talk = await get_talk_async(made.json()["id"])
    if bot_id:
        talk.bot_id = bot_id
        talk.status = TalkStatus.ENDED
        update_talk(talk.id, talk)
    return talk.id


async def _rows():
    cursor = await database.get_db().execute("SELECT * FROM recording_deletions")
    return [dict(row) for row in await cursor.fetchall()]


async def _due():
    """The wait is over for everything that is waiting."""
    await database.get_db().execute(
        "UPDATE recording_deletions SET next_try_at = '2000-01-01'"
    )


def test_the_request_deletes_the_transcribers_copy_too(meetingbaas):
    assert delete_recording(BOT, KEY) == 200
    (url,), sent = meetingbaas.call_args
    assert url.endswith(f"/v2/bots/{BOT}/delete-data")
    assert sent["params"] == {"delete_from_provider": "true"}
    assert sent["headers"] == {"x-meeting-baas-api-key": KEY}


def test_only_a_clear_confirmation_counts(meetingbaas):
    meetingbaas.return_value = _answer(200, {"success": False})
    assert delete_recording(BOT, KEY) is None
    meetingbaas.return_value = Mock(status_code=200, json=Mock(side_effect=ValueError))
    assert delete_recording(BOT, KEY) is None
    meetingbaas.side_effect = requests.ConnectionError()
    assert delete_recording(BOT, KEY) is None


@pytest.mark.asyncio
async def test_deleting_a_call_deletes_its_recording(app, meetingbaas):
    async with _browser(app) as alice:
        talk_id = await _call(alice)
        gone = await alice.delete(f"/talks/{talk_id}")
        assert (gone.status_code, gone.json()) == (200, {"recording": "deleted"})
        assert (await alice.get(f"/talks/{talk_id}")).status_code == 404
        assert (await alice.get("/me/recording-deletions")).json() == {
            "waiting": 0,
            "not_found": 0,
        }
    meetingbaas.assert_called_once()
    assert await _rows() == []


@pytest.mark.asyncio
async def test_a_call_that_never_started_has_nothing_to_delete(app, meetingbaas):
    async with _browser(app) as alice:
        talk_id = await _call(alice, bot_id=None)
        assert (await alice.delete(f"/talks/{talk_id}")).status_code == 204
    meetingbaas.assert_not_called()


@pytest.mark.asyncio
async def test_nobody_else_can_delete_the_recording(app, meetingbaas):
    async with _browser(app) as alice, _browser(app) as stranger:
        talk_id = await _call(alice)
        assert (await stranger.delete(f"/talks/{talk_id}")).status_code == 403
    meetingbaas.assert_not_called()
    assert await _rows() == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "refusal, said",
    [
        (_answer(409), "waiting"),
        (_answer(401), "waiting"),
        (_answer(429), "waiting"),
        (_answer(500), "waiting"),
        (requests.ConnectionError(), "waiting"),
        (_answer(404), "not_found"),
    ],
)
async def test_a_refusal_is_told_and_asked_again(app, meetingbaas, refusal, said):
    async with _browser(app) as alice, _browser(app) as stranger:
        talk_id = await _call(alice)
        meetingbaas.side_effect = [refusal, _answer(200)]
        assert (await alice.delete(f"/talks/{talk_id}")).json() == {"recording": said}
        assert (await alice.get(f"/talks/{talk_id}")).status_code == 404
        assert (await alice.get("/me/recording-deletions")).json()[said] == 1
        assert not any((await stranger.get("/me/recording-deletions")).json().values())
        (row,) = await _rows()
        assert row["bot_id"] == BOT
        assert "Bob" not in str(row) and "Pick a date" not in str(row)

        # Not before its wait is over.
        await recording_deletion.try_due()
        assert meetingbaas.call_count == 1
        # It survives a restart.
        await database.get_db().commit()
        await database.close_db()
        await database.init_db()
        await _due()
        await recording_deletion.try_due()
        assert meetingbaas.call_count == 2
        assert await _rows() == []
        assert not any((await alice.get("/me/recording-deletions")).json().values())


@pytest.mark.asyncio
async def test_without_a_key_it_waits(app, meetingbaas, monkeypatch):
    monkeypatch.delenv("MEETING_BAAS_API_KEY")
    async with _browser(app) as alice:
        talk_id = await _call(alice)
        assert (await alice.delete(f"/talks/{talk_id}")).json() == {"recording": "waiting"}
    meetingbaas.assert_not_called()
    assert len(await _rows()) == 1


@pytest.mark.asyncio
async def test_the_recording_is_written_down_before_the_call_goes(app, meetingbaas):
    async with _browser(app) as alice:
        talk_id = await _call(alice)

        async def look(_talk_id):
            assert [row["bot_id"] for row in await _rows()] == [BOT]
            meetingbaas.assert_not_called()

        with patch("core.talk_store.forget_talk", new=AsyncMock(side_effect=look)) as f:
            await alice.delete(f"/talks/{talk_id}")
        f.assert_awaited_once()


def test_the_wait_grows_and_stops_growing():
    waits = [recording_deletion._wait_after(n) for n in range(40)]
    assert waits == sorted(waits)
    assert waits[0] == timedelta(minutes=2) and waits[-1] == timedelta(hours=6)


@pytest.mark.asyncio
async def test_deleting_an_account_leaves_recordings_alone(app, meetingbaas):
    async with _browser(app) as alice:
        asked = await alice.post("/auth/sign-in", json={"email": "alice@example.com"})
        token = asked.json()["dev_link"].split("token=")[1].split("&")[0]
        assert (await alice.post("/auth/verify", json={"token": token})).status_code == 200
        kept, removed = await _call(alice, "bot-kept"), await _call(alice)
        meetingbaas.side_effect = [_answer(409), _answer(200)]
        await alice.delete(f"/talks/{removed}")
        assert (await _rows())[0]["account_id"]
        assert (await alice.delete("/auth/me")).status_code == 204
        assert (await alice.get(f"/talks/{kept}")).status_code == 404
    # The one asked for is still deleted, with nobody's id on it.
    assert meetingbaas.call_count == 1
    (row,) = await _rows()
    assert (row["bot_id"], row["account_id"], row["session_id"]) == (BOT, None, None)
    await _due()
    await recording_deletion.try_due()
    assert await _rows() == []
