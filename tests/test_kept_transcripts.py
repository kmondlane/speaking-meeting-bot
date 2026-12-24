"""What is recorded and kept, chosen when a call is set up: consent that matches
it, Diadi's copy of the transcript, and deleting what was kept only for a
while. MeetingBaas is always a stand-in."""

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from loguru import logger

from app.diadi_models import Participant, RecordingChoice
from app.services import talk_service
from core import database, kept_transcripts, recording_choice, recording_deletion
from scripts import meetingbaas_api

BOT = "0b7c1c1e-3f0e-4a56-9d43-1d2f7a3b4c5d"
URL = "https://files.example/transcript.json?signature=not-for-logs"
SAID = "We could do the second weekend."
TALK = {
    "goal": "Pick a date",
    "relationship_context": "Friends",
    "partner_name": "Bob",
    "platform": "zoom",
    "meeting_url": "https://zoom.us/j/123456789",
}
TRANSCRIPT = {"result": {"utterances": [{"speaker": "Bob", "text": SAID}]}}


@pytest_asyncio.fixture(autouse=True)
async def diadi_db(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai-key")
    monkeypatch.setenv("MEETING_BAAS_API_KEY", "test-api-key")
    monkeypatch.setenv("DIADI_DEPLOYMENT", "production-here")
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "diadi-test.db"))
    await database.init_db()
    # Calls other test files left running have timers on loops now closed.
    from core import talk_store

    talk_store.TALK_STORE.clear()
    talk_store.TALK_TIMER_TASKS.clear()
    yield
    from core.connection import MEETING_DETAILS
    from core.process import PIPECAT_PROCESSES
    from core.talk_store import TALK_STORE, stop_talk_timer

    for talk_id in list(TALK_STORE):
        stop_talk_timer(talk_id)
    TALK_STORE.clear()
    MEETING_DETAILS.clear()
    PIPECAT_PROCESSES.clear()
    await database.close_db()


@pytest.fixture
def app():
    with patch("config.validation.run_startup_validation"):
        from app.main import create_app

        return create_app()


@pytest.fixture
def create_bot():
    with (
        patch("app.routes._poll_bot_admission", new=AsyncMock()),
        patch("app.routes.start_pipecat_process", return_value=MagicMock()),
        patch("app.routes.create_meeting_bot", return_value=BOT) as made,
    ):
        yield made


@pytest.fixture
def meetingbaas():
    """A finished bot with a transcript; delete requests are counted."""
    bot = {"status": "completed", "transcription": URL}
    with (
        patch.object(meetingbaas_api, "get_bot", return_value=(200, bot)) as get,
        patch.object(
            meetingbaas_api, "fetch_transcript", return_value=TRANSCRIPT
        ) as fetch,
        patch.object(meetingbaas_api, "delete_recording", return_value=200) as delete,
    ):
        yield MagicMock(bot=bot, get=get, fetch=fetch, delete=delete)


def _browser(app) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _row(bot_id=BOT):
    cursor = await database.get_db().execute(
        "SELECT * FROM call_recordings WHERE bot_id = ?", (bot_id,)
    )
    row = await cursor.fetchone()
    return dict(row) if row else None


async def _set(**values):
    """Move a row's times, as if they had passed."""
    db = database.get_db()
    for column, value in values.items():
        await db.execute(f"UPDATE call_recordings SET {column} = ?", (value,))
    await db.commit()


def _ago(**delta) -> str:
    return (kept_transcripts._now() - timedelta(**delta)).isoformat()


async def _due(**values):
    await _set(next_try_at=_ago(seconds=1), **values)
    await kept_transcripts.try_due()


async def _keep(keep="transcript", days=30, talk_id="t-1"):
    await kept_transcripts.keep(talk_id, BOT, RecordingChoice(keep=keep, days=days))


async def _set_up(browser, **recording):
    body = {**TALK, **({"recording": recording} if recording else {})}
    made = await browser.post("/talks", json=body)
    assert made.status_code == 201, made.text
    return (await browser.get(f"/talks/{made.json()['id']}")).json() | {
        "invite_token": made.json()["invite_token"]
    }


async def _agree_both(alice, bob, talk):
    key = talk["recording_terms"]["key"]
    accepted = await bob.post(
        f"/talks/{talk['id']}/consent",
        json={
            "invite_token": talk["invite_token"],
            "invitee_name": "Bob",
            "consented": True,
            "recording_agreed": True,
            "agreed_to": key,
        },
    )
    assert accepted.status_code == 200, accepted.text
    mine = await alice.post(
        f"/talks/{talk['id']}/recording-agreement",
        json={"agreed": True, "agreed_to": key},
    )
    assert mine.status_code == 200, mine.text


async def _start(browser, talk):
    return await browser.post(
        f"/talks/{talk['id']}/start",
        json={},
        headers={"x-meeting-baas-api-key": "test-api-key"},
    )


# --- one bot for each call ---


async def _sign_in(browser):
    asked = await browser.post("/auth/sign-in", json={"email": "alice@example.com"})
    token = asked.json()["dev_link"].split("token=")[1].split("&")[0]
    assert (await browser.post("/auth/verify", json={"token": token})).status_code == 200


@pytest.mark.asyncio
async def test_two_starts_at_once_send_one_bot(app, create_bot):
    async with _browser(app) as alice, _browser(app) as bob:
        talk = await _set_up(alice)
        await _agree_both(alice, bob, talk)
        answers = await asyncio.gather(_start(alice, talk), _start(alice, talk))
    assert sorted(a.status_code for a in answers) == [200, 400]
    (refused,) = [a for a in answers if a.status_code == 400]
    assert refused.json()["detail"] == talk_service.ALREADY_STARTING
    create_bot.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [None, RuntimeError("out of reach")])
async def test_a_failed_start_can_be_tried_again(app, create_bot, failure):
    create_bot.side_effect = [failure, BOT]
    async with _browser(app) as alice, _browser(app) as bob:
        talk = await _set_up(alice)
        await _agree_both(alice, bob, talk)
        assert (await _start(alice, talk)).status_code == 500
        again = await _start(alice, talk)
    assert again.status_code == 200, again.text


@pytest.mark.asyncio
@pytest.mark.parametrize("url", ["/talks/{}", "/auth/me"])
async def test_nothing_is_deleted_while_a_call_starts(app, create_bot, url):
    async with _browser(app) as alice, _browser(app) as bob:
        if url == "/auth/me":
            await _sign_in(alice)
        talk = await _set_up(alice)
        await _agree_both(alice, bob, talk)
        url = url.format(talk["id"])
        with talk_service.deleting(talk["id"]):
            refused = await _start(alice, talk)
        assert refused.json()["detail"] == talk_service.BEING_DELETED
        create_bot.assert_not_called()

        talk_service._STARTING.add(talk["id"])
        try:
            refused = await alice.delete(url)
        finally:
            talk_service._STARTING.discard(talk["id"])
        assert refused.status_code == 409
        assert refused.json()["detail"] == talk_service.ALREADY_STARTING
        assert (await alice.get(f"/talks/{talk['id']}")).status_code == 200
        assert (await alice.delete(url)).status_code in (200, 204)
    assert not talk_service._DELETING


# --- what is never touched ---


@pytest.mark.asyncio
async def test_a_call_without_a_choice_is_never_touched(app, create_bot, meetingbaas):
    """Deleting at MeetingBaas is for good: older calls must not get near it."""
    from core.talk_store import TALK_STORE

    async with _browser(app) as alice, _browser(app) as bob:
        talk = await _set_up(alice)
        TALK_STORE[talk["id"]].recording = None
        database_row = TALK_STORE[talk["id"]]
        database_row.participants[0].recording_agreed_at = None
        for browser, path, body in (
            (
                bob,
                "consent",
                {
                    "invite_token": talk["invite_token"],
                    "invitee_name": "Bob",
                    "consented": True,
                    "recording_agreed": True,
                },
            ),
            (alice, "recording-agreement", {"agreed": True}),
        ):
            await browser.post(f"/talks/{talk['id']}/{path}", json=body)
        assert (await _start(alice, talk)).status_code == 200
        await kept_transcripts.wake(BOT)
        await kept_transcripts.try_due()
        assert (await alice.get(f"/talks/{talk['id']}/transcript")).json()[
            "status"
        ] == "not_offered"

    assert await _row() is None
    assert await _count("recording_deletions") == 0
    meetingbaas.get.assert_not_called()
    meetingbaas.delete.assert_not_called()


async def _count(table) -> int:
    cursor = await database.get_db().execute(f"SELECT COUNT(*) FROM {table}")
    return (await cursor.fetchone())[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("keep", ["transcript", "sound"])
async def test_another_deployments_rows_are_left_alone(meetingbaas, monkeypatch, keep):
    """Staging runs on a copy of production's database and shares its
    MeetingBaas account."""
    await _keep(keep=keep, days=7)
    await _set(transcript=b"copied", created_at=_ago(days=40))
    monkeypatch.setenv("DIADI_DEPLOYMENT", "staging")

    await _due(expires_at=_ago(days=1))
    await kept_transcripts.try_due()

    meetingbaas.get.assert_not_called()
    meetingbaas.delete.assert_not_called()
    assert await _count("recording_deletions") == 0
    # The days are up for the copy in this database all the same.
    assert (await _row())["transcript"] is None


def test_each_cloud_run_service_is_its_own_deployment(monkeypatch):
    monkeypatch.delenv("DIADI_DEPLOYMENT")
    monkeypatch.setenv("K_SERVICE", "meeting-bot-backend")
    assert kept_transcripts.deployment() == "meeting-bot-backend"
    monkeypatch.delenv("K_SERVICE")
    assert kept_transcripts.deployment().startswith("local:")


# --- copying, then deleting ---


@pytest.mark.asyncio
async def test_transcript_only_is_copied_then_deleted_at_meetingbaas(meetingbaas):
    said = []
    sink = logger.add(said.append, level="DEBUG")
    await _keep()
    await _due()

    row = await _row()
    assert row["copied_at"] and SAID.encode() not in bytes(row["transcript"])
    shown = await kept_transcripts.transcript_for("t-1")
    assert shown["status"] == "kept"
    assert shown["lines"] == [{"speaker": "Bob", "text": SAID}]
    # Not before the copy has had time to reach the database's backup.
    meetingbaas.delete.assert_not_called()
    await kept_transcripts.try_due()
    meetingbaas.delete.assert_not_called()

    await _due()
    meetingbaas.delete.assert_called_once_with(BOT, "test-api-key")
    assert (await _row())["expires_at"] == (await _row())["next_try_at"]
    assert (await kept_transcripts.transcript_for("t-1"))["status"] == "kept"
    logger.remove(sink)
    logged = "".join(said)
    assert SAID not in logged and "signature" not in logged


@pytest.mark.asyncio
async def test_a_copy_that_does_not_read_back_keeps_meetingbaas_copy(meetingbaas):
    await _keep()
    await _due()
    await _due(transcript=b"damaged")
    meetingbaas.delete.assert_not_called()
    # The time alone isn't enough to give up on it.
    for _ in range(kept_transcripts.ENOUGH_TRIES - 1):
        await _due(created_at=_ago(days=8))
        meetingbaas.delete.assert_not_called()
    await _due()
    meetingbaas.delete.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bot,data,limit",
    [
        # Nothing to copy: a day.
        ({"status": "completed"}, TRANSCRIPT, timedelta(hours=24)),
        ({"status": "failed"}, TRANSCRIPT, timedelta(hours=24)),
        ({"status": "completed", "transcription": URL}, {"result": {"utterances": []}},
         timedelta(hours=24)),
        # There may be one and it couldn't be had: a week.
        ({"status": "completed", "transcription": URL}, None, timedelta(days=7)),
        ({"status": "completed", "transcription": URL}, {"other": 1},
         timedelta(days=7)),
    ],
)
async def test_transcript_only_is_deleted_after_a_limit(meetingbaas, bot, data, limit):
    meetingbaas.get.return_value = (200, bot)
    meetingbaas.fetch.return_value = data
    await _keep()
    for _ in range(kept_transcripts.ENOUGH_TRIES + 1):
        await _due(created_at=(kept_transcripts._now() - limit / 2).isoformat())
    meetingbaas.delete.assert_not_called()
    assert (await kept_transcripts.transcript_for("t-1"))["status"] == "waiting"

    for _ in range(kept_transcripts.ENOUGH_TRIES):
        await _due(created_at=(kept_transcripts._now() - limit).isoformat())
    meetingbaas.delete.assert_called_once()
    assert (await kept_transcripts.transcript_for("t-1"))["status"] == "none"


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", [(503, None), (200, {"status": "completed"})])
async def test_a_server_that_slept_past_the_limit_tries_again(meetingbaas, answer):
    """Staging sleeps when nobody has it open: the first look, days later, must
    not be the last."""
    found = meetingbaas.get.return_value
    meetingbaas.get.return_value = answer
    await _keep()
    for minutes in range(1, 31):  # looks while the call goes on, and just after
        await _due(created_at=_ago(minutes=minutes))
    for _ in range(kept_transcripts.ENOUGH_TRIES - 1):
        await _due(created_at=_ago(days=9))
        meetingbaas.delete.assert_not_called()
        assert (await _row())["next_try_at"] > kept_transcripts._now().isoformat()
    meetingbaas.get.return_value = found
    await _due()
    assert (await _row())["copied_at"]
    meetingbaas.delete.assert_not_called()  # until the copy has settled
    await _due()
    meetingbaas.delete.assert_called_once()
    assert (await kept_transcripts.transcript_for("t-1"))["status"] == "kept"


@pytest.mark.asyncio
async def test_nothing_to_copy_is_settled_about_a_day_after(meetingbaas):
    """What people read before they agree says so."""
    meetingbaas.get.return_value = (200, {"status": "completed"})
    await _keep()
    await _due(created_at=_ago(hours=24))
    soon = (kept_transcripts._now() + timedelta(minutes=11)).isoformat()
    assert (await _row())["next_try_at"] < soon


@pytest.mark.asyncio
async def test_failures_dont_count_as_nothing_to_copy(meetingbaas):
    """After an outage the first answer may be "still transcribing"."""
    await _keep()
    meetingbaas.get.return_value = (503, None)
    for _ in range(kept_transcripts.ENOUGH_TRIES + 1):
        await _due(created_at=_ago(days=2))
    meetingbaas.get.return_value = (200, {"status": "transcribing"})
    for _ in range(kept_transcripts.ENOUGH_TRIES - 1):
        await _due()
        meetingbaas.delete.assert_not_called()
    await _due()
    meetingbaas.delete.assert_called_once()


@pytest.mark.asyncio
async def test_without_meetingbaas_key_nothing_counts_as_a_try(
    meetingbaas, monkeypatch
):
    monkeypatch.delenv("MEETING_BAAS_API_KEY", raising=False)
    await _keep()
    for _ in range(kept_transcripts.ENOUGH_TRIES + 1):
        await _due(created_at=_ago(days=9))
    assert (await _row())["tries"] == 0 and (await _row())["asked_at"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("keep", ["sound", "picture"])
async def test_a_recording_is_kept_until_its_days_are_up(meetingbaas, keep):
    await _keep(keep=keep, days=7)
    await _due()
    await _due(created_at=_ago(days=8))
    meetingbaas.delete.assert_not_called()

    await _due(expires_at=_ago(seconds=1))
    meetingbaas.delete.assert_called_once()
    assert (await _row())["transcript"] is None
    assert (await kept_transcripts.transcript_for("t-1"))["status"] == "deleted"


@pytest.mark.asyncio
async def test_until_i_delete_it_never_expires(meetingbaas):
    await _keep(keep="picture", days=None)
    await _due(created_at=_ago(days=4000))
    await _due()
    meetingbaas.delete.assert_not_called()
    assert (await _row())["expires_at"] is None
    assert (await _row())["next_try_at"] is None
    assert (await kept_transcripts.transcript_for("t-1"))["status"] == "kept"


@pytest.mark.asyncio
async def test_without_a_key_nothing_is_stored_in_the_clear(meetingbaas, monkeypatch):
    await _keep()
    monkeypatch.setattr(kept_transcripts.chat_store, "_fernet", lambda: None)
    await _due()
    assert (await _row())["transcript"] is None
    meetingbaas.delete.assert_not_called()


# --- through the app ---


@pytest.mark.asyncio
async def test_without_a_key_no_choice_is_offered(app, monkeypatch):
    monkeypatch.setattr(kept_transcripts.chat_store, "_fernet", lambda: None)
    async with _browser(app) as alice:
        assert (await alice.get("/me/recording-options")).json() == {"offered": False}
        talk = await _set_up(alice, keep="sound")
    assert talk["recording"] is None and talk["recording_terms"] is None


@pytest.mark.asyncio
async def test_the_default_is_the_transcript_for_30_days(app):
    async with _browser(app) as alice:
        talk = await _set_up(alice)
        assert (await alice.get("/me/recording-options")).json() == {"offered": True}
    assert talk["recording"] == {"keep": "transcript", "days": 30}
    facts = " ".join(talk["recording_terms"]["facts"])
    for who in ("MeetingBaas", "Deepgram", "OpenAI", "Cartesia", "30 days"):
        assert who in facts


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "keep,mode,name",
    [
        ("transcript", "audio_only", "Diadi (transcribing)"),
        ("sound", "audio_only", "Diadi (recording)"),
        ("picture", "speaker_view", "Diadi (recording)"),
    ],
)
async def test_the_bot_records_what_was_chosen(app, create_bot, keep, mode, name):
    async with _browser(app) as alice, _browser(app) as bob:
        talk = await _set_up(alice, keep=keep, days=90)
        await _agree_both(alice, bob, talk)
        assert (await _start(alice, talk)).status_code == 200
        link = talk["recording_terms"]["link_line"]
    sent = create_bot.call_args.kwargs
    assert sent["recording_mode"] == mode and sent["bot_name"] == name
    assert recording_choice.notice(RecordingChoice(keep=keep)) in sent["entry_message"]
    assert ("picture" in link) == (keep == "picture")
    row = await _row()
    assert (row["keep"], row["made_by"]) == (keep, "production-here")


@pytest.mark.asyncio
async def test_changing_the_choice_asks_both_again(app, create_bot):
    async with _browser(app) as alice, _browser(app) as bob:
        talk = await _set_up(alice)
        await _agree_both(alice, bob, talk)
        url = f"/talks/{talk['id']}/recording"
        assert (await bob.put(url, json={"keep": "picture"})).status_code == 403
        changed = (await alice.put(url, json={"keep": "picture", "days": None})).json()
        assert [p["recording_agreed_at"] for p in changed["participants"]] == [
            None,
            None,
        ]
        refused = await _start(alice, talk)
        assert refused.status_code >= 400 and "agree" in refused.text
        create_bot.assert_not_called()
        # What was agreed to before is no answer to what is asked now.
        stale = await alice.post(
            f"/talks/{talk['id']}/recording-agreement",
            json={"agreed": True, "agreed_to": talk["recording_terms"]["key"]},
        )
        assert stale.status_code == 400

        key = changed["recording_terms"]["key"]
        for browser, token in ((alice, None), (bob, talk["invite_token"])):
            body = {"agreed": True, "agreed_to": key, "invite_token": token}
            answer = await browser.post(
                f"/talks/{talk['id']}/recording-agreement", json=body
            )
            assert answer.status_code == 200, answer.text
        assert (await _start(alice, talk)).status_code == 200
        assert (await alice.put(url, json={"keep": "sound"})).status_code == 400


@pytest.mark.asyncio
async def test_adding_the_summary_sentence_asks_both_again(
    app, create_bot, monkeypatch
):
    monkeypatch.setattr(recording_choice, "SUMMARY_FROM_TRANSCRIPT", False)
    person = Participant(id="p", name="A", role="creator", consented=True)
    async with _browser(app) as alice, _browser(app) as bob:
        talk = await _set_up(alice)
        await _agree_both(alice, bob, talk)
        sentence = recording_choice.SUMMARY_SENTENCE
        assert sentence not in talk["recording_terms"]["facts"]

        monkeypatch.setattr(recording_choice, "SUMMARY_FROM_TRANSCRIPT", True)
        now = (await alice.get(f"/talks/{talk['id']}")).json()
        assert sentence in now["recording_terms"]["facts"]
        assert now["recording_terms"]["key"] != talk["recording_terms"]["key"]
        # Both had agreed without reading it, so both are asked again.
        assert not any(p["recording_agreed_at"] for p in now["participants"])
        assert (await _start(alice, talk)).status_code >= 400
    assert not recording_choice.agreed(RecordingChoice(), person)


@pytest.mark.asyncio
async def test_only_the_two_of_you_read_the_transcript(app, create_bot, meetingbaas):
    async with _browser(app) as alice, _browser(app) as bob, _browser(app) as other:
        talk = await _set_up(alice)
        await _agree_both(alice, bob, talk)
        await _start(alice, talk)
        await _due()
        url = f"/talks/{talk['id']}/transcript"
        mine = (await alice.get(url)).json()
        theirs = await bob.get(url, params={"invite_token": talk["invite_token"]})
        assert mine["status"] == "kept" and mine["delete_on"]
        assert theirs.json() == mine
        assert (await other.get(url)).status_code == 403
        wrong = await other.get(url, params={"invite_token": "guess"})
        assert wrong.status_code == 403


async def _ended(talk):
    from app.diadi_models import TalkStatus
    from core.talk_store import get_talk_async, update_talk

    stored = await get_talk_async(talk["id"])
    stored.status = TalkStatus.ENDED
    update_talk(stored.id, stored)


@pytest.mark.asyncio
async def test_deleting_a_call_deletes_diadis_copy_too(app, create_bot, meetingbaas):
    async with _browser(app) as alice, _browser(app) as bob:
        talk = await _set_up(alice, keep="sound")
        await _agree_both(alice, bob, talk)
        await _start(alice, talk)
        await _due()
        await _ended(talk)
        gone = await alice.delete(f"/talks/{talk['id']}")
    assert gone.json() == {"recording": "deleted"}
    meetingbaas.delete.assert_called_once()
    assert await _row() is None


@pytest.mark.asyncio
async def test_deleting_after_the_recording_went_does_not_ask_again(
    app, create_bot, meetingbaas
):
    async with _browser(app) as alice, _browser(app) as bob:
        talk = await _set_up(alice)
        await _agree_both(alice, bob, talk)
        await _start(alice, talk)
        await _due()
        await _due()
        await _ended(talk)
        gone = await alice.delete(f"/talks/{talk['id']}")
    assert gone.json() == {"recording": "deleted"}
    meetingbaas.delete.assert_called_once()
    assert await _row() is None


@pytest.mark.asyncio
async def test_a_call_lost_without_being_deleted_keeps_no_copy(meetingbaas):
    """Deleting an account takes the call with it."""
    await _keep()
    await _due()
    await database.delete_talk_from_db("t-1")
    row = await _row()
    assert row["talk_id"] is None and row["transcript"] is None
    await kept_transcripts.try_due()
    meetingbaas.delete.assert_called_once()


@pytest.mark.asyncio
async def test_a_deletion_meetingbaas_refuses_is_asked_again(meetingbaas):
    meetingbaas.delete.return_value = 409
    await _keep(keep="sound", days=7)
    await _due(expires_at=_ago(seconds=1))
    assert await _count("recording_deletions") == 1
    meetingbaas.delete.return_value = 200
    db = database.get_db()
    await db.execute("UPDATE recording_deletions SET next_try_at = ?", (_ago(days=1),))
    await recording_deletion.try_due()
    assert await _count("recording_deletions") == 0


# --- reading what MeetingBaas sends ---


def test_parsing():
    lines = [{"speaker": "Speaker 1", "text": "Hello"}]
    spoken = [{"speaker": 0, "text": " Hello "}]
    for data in (spoken, {"utterances": spoken}, {"result": {"utterances": spoken}}):
        assert kept_transcripts.parse(data) == lines
    assert kept_transcripts.parse({"result": {"utterances": []}}) == []
    assert kept_transcripts.parse({"result": "?"}) is None
    assert kept_transcripts.parse([{"words": []}]) is None


def _download(status=200, chunks=(b'{"a": 1}',)):
    response = MagicMock(status_code=status)
    response.__enter__.return_value = response
    response.iter_content.return_value = iter(chunks)
    return response


def test_only_https_without_redirects_and_not_too_large(monkeypatch):
    with patch.object(meetingbaas_api.requests, "get") as get:
        assert meetingbaas_api.fetch_transcript("http://files.example/x") is None
        get.assert_not_called()
        get.return_value = _download()
        assert meetingbaas_api.fetch_transcript(URL) == {"a": 1}
        assert get.call_args.kwargs["allow_redirects"] is False
        assert get.call_args.kwargs["timeout"]
        get.return_value = _download(status=302)
        assert meetingbaas_api.fetch_transcript(URL) is None
        monkeypatch.setattr(meetingbaas_api, "MAX_TRANSCRIPT_BYTES", 4)
        get.return_value = _download()
        assert meetingbaas_api.fetch_transcript(URL) is None


@pytest.mark.parametrize("given,sent", [(None, "speaker_view"), ("audio_only", None)])
def test_the_recording_mode_sent_to_meetingbaas(given, sent):
    """A bot nobody chose for (the public /bots) is recorded as before."""
    answer = Mock(status_code=201, json=lambda: {"data": {"bot_id": BOT}})
    with patch.object(meetingbaas_api.requests, "post", return_value=answer) as post:
        meetingbaas_api.create_meeting_bot(
            meeting_url="https://zoom.us/j/1",
            websocket_url="wss://example/ws",
            bot_id="c",
            bot_name="P",
            api_key="k",
            **({"recording_mode": given} if given else {}),
        )
    assert post.call_args.kwargs["json"]["recording_mode"] == (sent or given)


@pytest.mark.parametrize("keep", ["transcript", "sound", "picture"])
def test_diadi_is_still_called_on_by_name(keep):
    from app.services.talk_service import FACILITATOR_WAKE_PHRASES
    from core.voice_commands import BREAK, CommandMatcher
    from utils.wake_phrases import wake_phrases_for

    name = recording_choice.bot_name(RecordingChoice(keep=keep))
    matcher = CommandMatcher(wake_phrases_for(name, FACILITATOR_WAKE_PHRASES))
    assert matcher.match("Diadi, take a break", {BREAK}) == BREAK
