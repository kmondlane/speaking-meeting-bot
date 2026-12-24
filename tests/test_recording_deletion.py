"""Deleting a call deletes its recording at MeetingBaas, and Diadi never says
it is gone until MeetingBaas confirms. MeetingBaas is always a stand-in."""

from datetime import timedelta
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import pytest
import pytest_asyncio
import requests
from httpx import ASGITransport, AsyncClient

from app.diadi_models import RecordingChoice
from core import database, kept_transcripts, recording_deletion
from core.diadi_env import deployment
from scripts.meetingbaas_api import delete_recording

BOT = "0b7c1c1e-3f0e-4a56-9d43-1d2f7a3b4c5d"
KEY = "test-api-key"


@pytest_asyncio.fixture(autouse=True)
async def diadi_db(tmp_path, monkeypatch):
    monkeypatch.setenv("MEETING_BAAS_API_KEY", KEY)
    monkeypatch.setenv("DIADI_DEPLOYMENT", "live")
    monkeypatch.delenv("DIADI_DELETE_OLD_RECORDINGS", raising=False)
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


async def _call(browser, bot_id=BOT, noted=True) -> str:
    """A finished call, made by this browser. noted=False is one from before
    Diadi wrote down who made each bot."""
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
        if noted:
            await recording_deletion.note_made(bot_id)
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


OTHER_BOT = "11111111-2222-4333-8444-555555555555"


async def _second_bot(talk_id):
    """Another bot was sent to the same call."""
    choice = RecordingChoice(keep="sound", days=7)
    await kept_transcripts.keep(talk_id, OTHER_BOT, choice)
    await recording_deletion.note_made(OTHER_BOT)


@pytest.mark.asyncio
async def test_every_bot_of_a_call_is_deleted(app, meetingbaas):
    async with _browser(app) as alice:
        talk_id = await _call(alice)
        await _second_bot(talk_id)
        gone = await alice.delete(f"/talks/{talk_id}")
    assert gone.json() == {"recording": "deleted"}
    asked = sorted(call.args[0].split("/")[-2] for call in meetingbaas.call_args_list)
    assert asked == sorted([BOT, OTHER_BOT])
    assert await _rows() == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "answers, said",
    [
        ([200, 409], "waiting"),
        ([409, 200], "waiting"),
        ([409, 404], "not_found"),
    ],
)
async def test_one_bot_left_is_not_reported_deleted(app, meetingbaas, answers, said):
    meetingbaas.side_effect = [_answer(status) for status in answers]
    async with _browser(app) as alice:
        talk_id = await _call(alice)
        await _second_bot(talk_id)
        assert (await alice.delete(f"/talks/{talk_id}")).json() == {"recording": said}
    assert len(await _rows()) == sum(status != 200 for status in answers)


@pytest.mark.asyncio
async def test_a_recording_already_gone_is_not_asked_for_again(app, meetingbaas):
    async with _browser(app) as alice:
        talk_id = await _call(alice)
        await _second_bot(talk_id)
        await database.get_db().execute(
            "UPDATE call_recordings SET asked_at = '2000-01-01' WHERE bot_id = ?",
            (OTHER_BOT,),
        )
        gone = await alice.delete(f"/talks/{talk_id}")
    assert gone.json() == {"recording": "deleted"}
    meetingbaas.assert_called_once()


@pytest.mark.asyncio
async def test_a_copy_asks_for_neither_bot_of_a_call(app, meetingbaas, monkeypatch):
    async with _browser(app) as alice:
        talk_id = await _call(alice)
        await _second_bot(talk_id)
        monkeypatch.setenv("DIADI_DEPLOYMENT", "copy")
        gone = await alice.delete(f"/talks/{talk_id}")
    assert gone.json() == {"recording": "not_asked"}
    meetingbaas.assert_not_called()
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


async def _account(browser, email="alice@example.com") -> str:
    """Sign this browser in and return the account's id."""
    asked = await browser.post("/auth/sign-in", json={"email": email})
    token = asked.json()["dev_link"].split("token=")[1].split("&")[0]
    assert (await browser.post("/auth/verify", json={"token": token})).status_code == 200
    return (await database.get_account_by_email(email))["id"]


async def _row_for(talk_id, bot_id, made_by, days=30):
    """The row a call with a recording choice has (core/kept_transcripts.py)."""
    choice = Mock(keep="sound", days=days)
    with patch.object(kept_transcripts, "deployment", return_value=made_by):
        await kept_transcripts.keep(talk_id, bot_id, choice)


async def _asked():
    return sorted(row["bot_id"] for row in await _rows())


@pytest.mark.asyncio
@pytest.mark.parametrize("old_too", [False, True])
async def test_deleting_an_account_asks_for_its_recordings(
    app, meetingbaas, monkeypatch, old_too
):
    if old_too:
        monkeypatch.setenv("DIADI_DELETE_OLD_RECORDINGS", "on")
    else:
        monkeypatch.delenv("DIADI_DELETE_OLD_RECORDINGS", raising=False)
    here = kept_transcripts.deployment()
    async with _browser(app) as alice:
        await _account(alice)
        await _call(alice, "bot-old", noted=False)
        await _row_for(await _call(alice, "bot-mine"), "bot-mine", here)
        # "Until I delete it" has no date of its own.
        await _row_for(await _call(alice, "bot-forever"), "bot-forever", here, None)
        # Another deployment's: a copy of its database must not delete them.
        theirs = await _call(alice, "bot-theirs", noted=False)
        await _row_for(theirs, "bot-theirs", "production-x")
        await _call(alice, bot_id=None)

        left = 1 if old_too else 2
        assert (await alice.get("/auth/me/recordings")).json() == {"not_asked": left}
        assert await _rows() == []
        assert (await alice.delete("/auth/me")).status_code == 204

    wanted = ["bot-forever", "bot-mine"] + (["bot-old"] if old_too else [])
    assert await _asked() == wanted
    assert all(r["account_id"] is None and r["session_id"] is None for r in await _rows())
    # Nothing is asked inside the request; the loop does it.
    meetingbaas.assert_not_called()
    await _due()
    await recording_deletion.try_due()
    assert meetingbaas.call_count == len(wanted)
    assert await _rows() == []
    # Only the other deployment's row is left, and it isn't acted on here.
    cursor = await database.get_db().execute("SELECT bot_id FROM call_recordings")
    assert [row[0] for row in await cursor.fetchall()] == ["bot-theirs"]
    await kept_transcripts.try_due()
    assert await _rows() == []


@pytest.mark.asyncio
async def test_an_account_takes_nothing_of_calls_it_was_invited_to(
    app, meetingbaas, monkeypatch
):
    from core.talk_store import get_talk_async, update_talk

    monkeypatch.setenv("DIADI_DELETE_OLD_RECORDINGS", "on")
    async with _browser(app) as alice, _browser(app) as bob:
        account = await _account(alice)
        for bot, row in (("bot-theirs-old", False), ("bot-theirs-new", True)):
            talk_id = await _call(bob, bot)
            talk = await get_talk_async(talk_id)
            talk.invitee_account_id = account
            update_talk(talk_id, talk)
            if row:
                await _row_for(talk_id, bot, kept_transcripts.deployment())
        assert (await alice.get("/auth/me/recordings")).json() == {"not_asked": 0}
        assert (await alice.delete("/auth/me")).status_code == 204
    assert await _rows() == []
    meetingbaas.assert_not_called()


@pytest.mark.asyncio
async def test_a_running_call_stops_the_account_going_and_nothing_is_asked(
    app, meetingbaas, monkeypatch
):
    from app.diadi_models import TalkStatus
    from core.talk_store import get_talk_async, update_talk

    monkeypatch.setenv("DIADI_DELETE_OLD_RECORDINGS", "on")
    async with _browser(app) as alice:
        await _account(alice)
        await _call(alice, "bot-done")
        talk_id = await _call(alice)
        talk = await get_talk_async(talk_id)
        talk.status = TalkStatus.IN_PROGRESS
        update_talk(talk_id, talk)
        assert (await alice.delete("/auth/me")).status_code == 409
    assert await _rows() == []
    meetingbaas.assert_not_called()


NOTHING_PENDING = {"waiting": 0, "not_found": 0}


@pytest.mark.asyncio
@pytest.mark.parametrize("setting", [None, "on"])
async def test_a_copy_never_asks_for_the_originals_recording(
    app, meetingbaas, monkeypatch, setting
):
    """The setting is only about bots whose maker isn't written down."""
    async with _browser(app) as alice:
        talk_id = await _call(alice)
        monkeypatch.setenv("DIADI_DEPLOYMENT", "copy")
        if setting:
            monkeypatch.setenv("DIADI_DELETE_OLD_RECORDINGS", setting)
        gone = await alice.delete(f"/talks/{talk_id}")
        assert (gone.status_code, gone.json()) == (200, {"recording": "not_asked"})
        assert (await alice.get(f"/talks/{talk_id}")).status_code == 404
        assert (await alice.get("/me/recording-deletions")).json() == NOTHING_PENDING
    assert await _rows() == []
    meetingbaas.assert_not_called()


@pytest.mark.asyncio
async def test_an_account_going_leaves_no_ids_and_asks_nothing_twice(
    app, meetingbaas, monkeypatch
):
    monkeypatch.setenv("DIADI_DELETE_OLD_RECORDINGS", "on")
    here = kept_transcripts.deployment()
    async with _browser(app) as alice:
        await _account(alice)
        # Deleted by hand first, so its row names her.
        early = await _call(alice, "bot-early")
        meetingbaas.side_effect = [_answer(409), _answer(200)]
        await alice.delete(f"/talks/{early}")
        # Already confirmed gone, as a "Transcript only" call is.
        await _row_for(await _call(alice), BOT, here)
        await kept_transcripts._ask_to_delete(BOT)
        assert await _asked() == ["bot-early"]
        assert (await alice.delete("/auth/me")).status_code == 204
    (row,) = await _rows()
    assert (row["bot_id"], row["account_id"], row["session_id"]) == ("bot-early", None, None)
    assert meetingbaas.call_count == 2


@pytest.mark.asyncio
async def test_a_call_is_not_forgotten_before_its_recording_is_written_down(
    app, meetingbaas, monkeypatch
):
    monkeypatch.setenv("DIADI_DELETE_OLD_RECORDINGS", "on")
    async with _browser(app) as alice:
        await _account(alice)
        await _call(alice)

        async def dies(_talk_id):
            assert await _asked() == [BOT]
            raise RuntimeError("the server stops here")

        with patch("core.talk_store.forget_talk", new=AsyncMock(side_effect=dies)):
            with pytest.raises(RuntimeError):
                await alice.delete("/auth/me")
    assert await _asked() == [BOT]


@pytest.mark.asyncio
@pytest.mark.parametrize("before_this_change", [False, True])
async def test_a_copied_waiting_row_is_left_alone(
    app, meetingbaas, monkeypatch, before_this_change
):
    meetingbaas.return_value = _answer(409)
    async with _browser(app) as alice:
        await alice.delete(f"/talks/{await _call(alice)}")
        if before_this_change:
            await database.get_db().execute(
                "UPDATE recording_deletions SET made_by = NULL"
            )
        monkeypatch.setenv("DIADI_DEPLOYMENT", "copy")
        meetingbaas.reset_mock()
        await _due()
        await recording_deletion.try_due()
        assert await recording_deletion.attempt(BOT) == "not_asked"
        assert (await alice.get("/me/recording-deletions")).json() == NOTHING_PENDING
    meetingbaas.assert_not_called()
    (row,) = await _rows()
    assert row["tries"] == 1


@pytest.mark.asyncio
async def test_a_copy_deletes_the_recordings_of_its_own_calls(
    app, meetingbaas, monkeypatch
):
    monkeypatch.setenv("DIADI_DEPLOYMENT", "copy")
    async with _browser(app) as alice:
        talk_id = await _call(alice)
        assert (await alice.delete(f"/talks/{talk_id}")).json() == {
            "recording": "deleted"
        }
    meetingbaas.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "setting, said", [(None, "not_asked"), ("off", "not_asked"), ("on", "deleted")]
)
async def test_an_unknown_maker_needs_the_setting(
    app, meetingbaas, monkeypatch, setting, said
):
    if setting:
        monkeypatch.setenv("DIADI_DELETE_OLD_RECORDINGS", setting)
    async with _browser(app) as alice:
        talk_id = await _call(alice, noted=False)
        assert (await alice.delete(f"/talks/{talk_id}")).json() == {"recording": said}
    assert meetingbaas.call_count == (said == "deleted")
    assert await _rows() == []


@pytest.mark.asyncio
async def test_a_row_from_before_is_asked_for_with_the_setting(
    app, meetingbaas, monkeypatch
):
    """A database from before this change gains the column, and production
    goes on asking for what was already waiting."""
    db = database.get_db()
    await db.execute("ALTER TABLE recording_deletions DROP COLUMN made_by")
    await db.execute(
        "INSERT INTO recording_deletions (bot_id, asked_at, next_try_at) "
        "VALUES (?, '2000-01-01', '2000-01-01')",
        (BOT,),
    )
    await db.commit()
    await database.close_db()
    await database.init_db()
    (row,) = await _rows()
    assert row["made_by"] is None

    await recording_deletion.try_due()
    meetingbaas.assert_not_called()
    monkeypatch.setenv("DIADI_DELETE_OLD_RECORDINGS", "on")
    await recording_deletion.try_due()
    meetingbaas.assert_called_once()
    assert await _rows() == []


@pytest.mark.asyncio
async def test_a_maker_that_cannot_be_written_down_is_not_known(monkeypatch):
    monkeypatch.setattr(recording_deletion, "NOTE_WAIT_SECONDS", 0)
    broken = Mock(side_effect=RuntimeError("no database"))
    monkeypatch.setattr(recording_deletion, "get_db", broken)
    await recording_deletion.note_made(BOT)
    assert broken.call_count == recording_deletion.NOTE_TRIES


def test_the_deployments_name(monkeypatch):
    monkeypatch.setenv("K_SERVICE", "a-service")
    assert deployment() == "live"
    monkeypatch.delenv("DIADI_DEPLOYMENT")
    assert deployment() == "a-service"
    monkeypatch.delenv("K_SERVICE")
    assert deployment().startswith("local:")


ROOT = Path(__file__).resolve().parents[1]


def test_only_production_asks_for_recordings_of_unknown_makers():
    production = {".github/workflows/deploy-gcp.yml", "scripts/deploy_gcp.sh"}
    deploys = [*(ROOT / ".github" / "workflows").glob("*.yml")]
    deploys += (ROOT / "scripts").glob("*.sh")
    setting = {
        path.relative_to(ROOT).as_posix()
        for path in deploys
        if "DIADI_DELETE_OLD_RECORDINGS" in path.read_text(encoding="utf-8")
    }
    assert setting == production
    for name in production:
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "DIADI_DELETE_OLD_RECORDINGS=on" in text


def test_there_is_one_way_to_meetingbaas_delete():
    sources = [
        path
        for folder in ("app", "core", "scripts", "utils", "config")
        for path in (ROOT / folder).rglob("*.py")
    ]
    users = {
        path.relative_to(ROOT).as_posix()
        for path in sources
        if "delete_recording" in path.read_text(encoding="utf-8")
    }
    assert users == {"core/recording_deletion.py", "scripts/meetingbaas_api.py"}


@pytest.mark.asyncio
async def test_a_calls_recording_choice_also_says_who_made_it(meetingbaas):
    """Writing down the maker failed at the start, but the row kept for the
    call's recording choice has it: the sound promised not to be kept goes."""
    db = database.get_db()
    for bot, maker in (("bot-here", deployment()), ("bot-copied", "another-service")):
        await db.execute(
            "INSERT INTO call_recordings (bot_id, talk_id, made_by, keep, created_at) "
            "VALUES (?, ?, ?, 'transcript', '2026-01-01T00:00:00+00:00')",
            (bot, bot, maker),
        )
        await recording_deletion.ask(bot, None, None)
    assert await recording_deletion.attempt("bot-here") == recording_deletion.DELETED
    assert await recording_deletion.attempt("bot-copied") == recording_deletion.NOT_ASKED


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "maker, asked",
    [
        ("staging", False),  # a database copied from another deployment
        ("live", True),
        (None, True),  # can't be told, and a bot left in a meeting is worse
    ],
)
async def test_ending_a_call_leaves_another_deployments_bot_alone(app, maker, asked):
    from app.diadi_models import TalkStatus
    from app.services.talk_service import talk_service
    from core.talk_store import get_talk_async, update_talk

    async with _browser(app) as browser:
        talk = await get_talk_async(await _call(browser, noted=False))
    talk.status = TalkStatus.IN_PROGRESS
    update_talk(talk.id, talk)
    if maker:
        await database.get_db().execute(
            "INSERT INTO bots_made (bot_id, made_by) VALUES (?, ?)", (BOT, maker)
        )

    with patch(
        "scripts.meetingbaas_api.leave_meeting_bot", return_value=True
    ) as leave, patch.object(
        talk_service, "_generate_summary", new=AsyncMock(return_value=False)
    ):
        ended = await talk_service.end_talk(talk.id, KEY)

    assert ended["status"] == TalkStatus.ENDED
    assert leave.called is asked
