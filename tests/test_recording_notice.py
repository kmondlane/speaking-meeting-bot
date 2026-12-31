"""Everyone on a call is told it is recorded and transcribed, and both people
agree before it can start."""

import asyncio
import json
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
import requests
from httpx import ASGITransport, AsyncClient

import core.recording_notice as notice
from app.diadi_models import RecordingChoice
from core import recording_choice
from scripts.meetingbaas_api import send_chat_message

ROOT = Path(__file__).resolve().parents[1]
ZOOM = "https://zoom.us/j/123456789"
TALK = {
    "goal": "Pick a date",
    "relationship_context": "Friends",
    "partner_name": "Bob",
    "platform": "zoom",
    "meeting_url": ZOOM,
}


@pytest_asyncio.fixture(autouse=True)
async def diadi_db(tmp_path, monkeypatch):
    """Talk storage on a throwaway file, and a server that can start calls."""
    from core import database

    monkeypatch.setenv("OPENAI_API_KEY", "test-openai-key")
    monkeypatch.setenv("MEETING_BAAS_API_KEY", "test-api-key")
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "diadi-test.db"))
    await database.init_db()
    yield
    from core.connection import MEETING_DETAILS
    from core.process import PIPECAT_PROCESSES
    from core.talk_store import TALK_STORE, stop_talk_timer

    for talk_id in list(TALK_STORE):
        stop_talk_timer(talk_id)
        notice.forget(talk_id)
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
        patch("app.routes.create_meeting_bot", return_value="bot-1") as made,
    ):
        yield made


def _browser(app) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


CHOSEN = recording_choice.key(RecordingChoice())


async def _accept(browser, talk, **answer):
    if answer.get("recording_agreed"):
        answer.setdefault("agreed_to", CHOSEN)
    return await browser.post(
        f"/talks/{talk['id']}/consent",
        json={
            "invite_token": talk["invite_token"],
            "invitee_name": "Bob",
            "consented": True,
            **answer,
        },
    )


async def _agree(browser, talk, **body):
    return await browser.post(
        f"/talks/{talk['id']}/recording-agreement",
        json={"agreed": True, "agreed_to": CHOSEN, **body},
    )


async def _start(browser, talk):
    return await browser.post(f"/talks/{talk['id']}/start", json={"meeting_url": ZOOM})


@pytest.mark.asyncio
async def test_a_call_starts_only_once_both_agreed_to_the_recording(app, create_bot):
    async with _browser(app) as alice, _browser(app) as bob:
        talk = (await alice.post("/talks", json=TALK)).json()

        # Accepting without agreeing to the recording isn't accepting.
        refused = await _accept(bob, talk)
        assert refused.status_code == 400 and "recorded" in refused.json()["detail"]
        assert (await alice.get(f"/talks/{talk['id']}")).json()["status"] == "pending_consent"

        assert (await _accept(bob, talk, recording_agreed=True)).status_code == 200
        blocked = await _start(alice, talk)
        assert blocked.status_code == 400 and "recorded and transcribed" in blocked.json()["detail"]
        create_bot.assert_not_called()

        assert (await _agree(alice, talk)).json()["role"] == "creator"
        shown = (await alice.get(f"/talks/{talk['id']}")).json()
        assert shown["viewer_role"] == "creator"
        assert all(p["recording_agreed_at"] for p in shown["participants"])
        assert (await _start(alice, talk)).status_code == 200
        create_bot.assert_called_once()


@pytest.mark.asyncio
async def test_nobody_can_agree_for_someone_else(app, create_bot):
    async with _browser(app) as alice, _browser(app) as bob, _browser(app) as stranger:
        talk = (await alice.post("/talks", json=TALK)).json()
        # Before accepting, the partner isn't in the call to agree.
        assert (await _agree(bob, talk, invite_token=talk["invite_token"])).status_code == 400
        await _accept(bob, talk, recording_agreed=True)

        assert (await _agree(stranger, talk)).status_code == 403
        assert (await _agree(stranger, talk, invite_token="wrong")).status_code == 403
        assert (await _agree(alice, talk, agreed=False)).status_code == 422
        # The partner agreeing again says nothing for the creator.
        await _agree(bob, talk, invite_token=talk["invite_token"])
        assert (await _start(alice, talk)).status_code == 400


@pytest.mark.asyncio
async def test_a_partner_who_accepted_before_diadi_asked_is_asked(app, create_bot):
    from core.talk_store import TALK_STORE

    async with _browser(app) as alice, _browser(app) as bob:
        talk = (await alice.post("/talks", json=TALK)).json()
        await _accept(bob, talk, recording_agreed=True)
        await _agree(alice, talk)
        for person in TALK_STORE[talk["id"]].participants:
            if person.role == "invitee":
                person.recording_agreed_at = None
        assert (await _start(alice, talk)).status_code == 400

        assert (await _agree(bob, talk, invite_token=talk["invite_token"])).status_code == 200
        assert (await _start(alice, talk)).status_code == 200


@pytest.mark.asyncio
async def test_declining_needs_no_agreement(app):
    async with _browser(app) as alice, _browser(app) as bob:
        talk = (await alice.post("/talks", json=TALK)).json()
        assert (await _accept(bob, talk, consented=False)).status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("activity", ["lead", "background"])
async def test_the_greeting_said_and_posted_in_the_meeting_says_so(
    app, create_bot, activity
):
    async with _browser(app) as alice, _browser(app) as bob:
        made = await alice.post(
            "/talks", json={**TALK, "facilitator": {"activity": activity}}
        )
        talk = made.json()
        await _accept(bob, talk, recording_agreed=True)
        await _agree(alice, talk)
        await _start(alice, talk)
    sent = create_bot.call_args.kwargs
    greeting = _said()
    assert recording_choice.notice(RecordingChoice()) in greeting
    # MeetingBaas posts entry_message in the chat: the same, kept short.
    assert recording_choice.notice(RecordingChoice()) in sent["entry_message"]
    assert "Say my name if you want me." in sent["entry_message"]
    assert "ground rules" not in sent["entry_message"]
    assert sent["bot_name"] == "Diadi (transcribing)"
    assert sent["recording_mode"] == "audio_only"
    assert "Say my name if you want me." in greeting
    # Neither picked "lead" (core/step_in.py), whatever the old setting says:
    # no ground rules, and the question to begin comes after the recording.
    assert "ground rules" not in greeting
    assert greeting.endswith("do you want to start?")
    assert greeting.index("recorded") < greeting.index("do you want to start?")
    # What people are told has to stay true.
    assert sent["transcription_enabled"] is True


def _said() -> str:
    """What the bot will say when it joins."""
    from core.connection import MEETING_DETAILS

    return list(MEETING_DETAILS.values())[-1][5]["entry_message"]


@pytest.mark.asyncio
@pytest.mark.parametrize("keep", ["transcript", "sound", "picture"])
@pytest.mark.parametrize("activity", ["lead", "background"])
@pytest.mark.parametrize(
    "persona", ["neutral_mediator", "deep_empath", "decision_catalyst"]
)
async def test_the_chat_message_is_one_meetingbaas_takes(
    app, create_bot, persona, activity, keep
):
    choice = RecordingChoice(keep=keep)
    async with _browser(app) as alice, _browser(app) as bob:
        made = await alice.post(
            "/talks",
            json={
                **TALK,
                "facilitator": {"persona": persona, "activity": activity},
                "recording": {"keep": keep, "days": 30},
            },
        )
        talk = made.json()
        chosen = recording_choice.key(choice)
        await _accept(bob, talk, recording_agreed=True, agreed_to=chosen)
        await _agree(alice, talk, agreed_to=chosen)
        assert (await _start(alice, talk)).status_code == 200
    message = create_bot.call_args.kwargs["entry_message"]
    assert len(message) <= 500
    assert recording_choice.notice(choice) in message
    # The persona's own greeting fits too.
    assert not message.startswith(recording_choice.notice(choice))


@pytest.mark.asyncio
async def test_a_call_set_up_before_the_choice_is_as_it_was(app, create_bot):
    from core.talk_store import TALK_STORE

    async with _browser(app) as alice, _browser(app) as bob:
        talk = (await alice.post("/talks", json=TALK)).json()
        TALK_STORE[talk["id"]].recording = None
        shown = (await alice.get(f"/talks/{talk['id']}")).json()
        assert shown["recording"] is None and shown["recording_terms"] is None
        # No choice to read, so nothing about one is sent back.
        assert (await _accept(bob, talk, recording_agreed=True, agreed_to=None)).status_code == 200
        assert (await _agree(alice, talk, agreed_to=None)).status_code == 200
        assert (await _start(alice, talk)).status_code == 200
    sent = create_bot.call_args.kwargs
    assert notice.RECORDING_NOTICE in sent["entry_message"]
    assert sent["entry_message"] == _said()
    assert sent["bot_name"] == "Neutral Mediator"
    assert sent["recording_mode"] is None


@pytest.fixture
def meeting(monkeypatch):
    talk = SimpleNamespace(id="t-rec", bot_id="bot-1", recording=None)
    said, posted = AsyncMock(), MagicMock(return_value=True)
    monkeypatch.setattr(notice, "WAIT_FOR_OTHERS_SECONDS", 0)
    monkeypatch.setattr("core.talk_store.get_talk_by_client_id", lambda c: talk if c == "c" else None)
    monkeypatch.setattr("core.talk_store.get_talk", lambda _id: talk)
    monkeypatch.setattr("app.services.talk_service.talk_service._notify_pipecat", said)
    monkeypatch.setattr("scripts.meetingbaas_api.send_chat_message", posted)

    async def there(*names, client="c"):
        people = [{"name": n, "isSpeaking": False} for n in names]
        notice.handle_meeting_people(json.dumps(people), client, "Diadi Bot")
        if task := notice._tasks.get("t-rec"):
            await task
            await asyncio.sleep(0)

    yield SimpleNamespace(there=there, said=said, posted=posted)
    notice.forget("t-rec")


@pytest.mark.asyncio
async def test_someone_who_joins_later_is_told_once(meeting):
    await meeting.there("Diadi Bot")
    await meeting.there("Ann", "Bob", "Diadi Bot")
    meeting.said.assert_not_called()  # there for the greeting

    await meeting.there("Ann", "Bob", "Zed", "Diadi Bot")
    meeting.said.assert_awaited_once_with(
        "c",
        {
            "action": "speak",
            "text": notice.JOINED_LATER_NOTICE,
            # In a gap, never over someone or over the greeting.
            "wait": True,
            "keep": True,
        },
    )
    assert meeting.posted.call_args.args[:2] == ("bot-1", notice.JOINED_LATER_NOTICE)

    await meeting.there("Ann")
    await meeting.there("Ann", "Zed", "Diadi Bot")
    meeting.said.assert_awaited_once()


@pytest.mark.asyncio
async def test_the_bot_is_told_once_when_both_people_are_there(meeting, monkeypatch):
    connected = MagicMock(return_value=None)
    monkeypatch.setattr("core.connection.registry.get_pipecat", connected)
    here = ("c", {"action": "everyone_here"})

    def told():
        return [c.args for c in meeting.said.await_args_list if c.args == here]

    await meeting.there("Ann", "Diadi Bot")
    await meeting.there("Ann", "Bob", "Diadi Bot")
    await asyncio.sleep(0)
    assert told() == []  # its process isn't connected yet
    connected.return_value = object()
    for _ in range(3):
        await meeting.there("Ann", "Bob", "Diadi Bot")
        await asyncio.sleep(0)
    assert told() == [here]


def test_the_late_notice_says_who_is_speaking():
    assert notice.JOINED_LATER_NOTICE.startswith(
        "For anyone who just joined: I'm Diadi, an AI."
    )


@pytest.mark.asyncio
async def test_people_who_join_together_hear_it_once(meeting):
    await meeting.there("Ann")
    for names in (("Ann", "Bob"), ("Ann", "Bob", "Zed")):
        notice.handle_meeting_people(
            json.dumps([{"name": n} for n in names]), "c", "Diadi Bot"
        )
    await meeting.there("Ann", "Bob", "Zed")
    meeting.said.assert_awaited_once()


@pytest.mark.asyncio
async def test_the_chat_message_still_goes_if_it_cannot_be_said(meeting):
    meeting.said.side_effect = RuntimeError("gone")
    await meeting.there("Ann")
    await meeting.there("Ann", "Zed")
    meeting.posted.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["not json", "{}", '["x", null, {"name": null}]'])
async def test_an_odd_message_or_another_bot_is_left_alone(meeting, text):
    notice.handle_meeting_people(text, "c", "Diadi Bot")
    await meeting.there("Ann", client="someone-elses-bot")
    assert "t-rec" not in notice._seen


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        (SimpleNamespace(status_code=200), True),
        (SimpleNamespace(status_code=422), False),
        (requests.ConnectionError("down"), False),
    ],
)
def test_posting_in_the_chat_never_raises(answer, expected):
    with patch("scripts.meetingbaas_api.requests.post", side_effect=[answer]) as post:
        assert send_chat_message("b1", "Hello", "k") is expected
    assert post.call_args.args[0].endswith("/v2/bots/b1/send-chat-message")
    assert post.call_args.kwargs["json"] == {"message": "Hello"}


def test_nothing_people_read_says_a_call_is_not_recorded():
    """The claims this replaced, so they don't come back."""
    untrue = re.compile(
        r"keeps no transcript|no transcript is kept|none is kept|not recorded"
        r"|isn(?:'|&apos;)t recorded|Nothing is stored (?:by|unless)|no recording unless",
        re.IGNORECASE,
    )
    files = [
        *(ROOT / "web/src").rglob("*.tsx"),
        *(ROOT / "app").rglob("*.py"),
        *(ROOT / "core").rglob("*.py"),
        ROOT / "docs/DIADI_PRD.md",
        ROOT / "docs/DIADI_STRATEGY.md",
        ROOT / "PRODUCT.md",
    ]
    assert len(files) > 50
    found = [str(f) for f in files if untrue.search(f.read_text(encoding="utf-8"))]
    assert found == []
