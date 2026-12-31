"""A whole Diadi talk through the server, with MeetingBaas and the bot faked.

Create -> start -> the bot connects on /pipecat and sends talk events -> the
frontend's /talks/{id}/events feed receives them -> pause reaches the bot as a
control message the bot's own processors act on -> end. Only the MeetingBaas
API calls and the Pipecat child process are mocked; the routes, websockets,
talk storage and wire format are the real ones.
"""

import json
import signal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

MEETING_URL = "https://meet.google.com/abc-defg-hij"


@pytest.fixture(autouse=True)
def fail_instead_of_hanging():
    """A websocket read that never gets its message would block forever."""

    def _timeout(signum, frame):
        raise TimeoutError("Diadi flow test timed out waiting on a websocket")

    previous = signal.signal(signal.SIGALRM, _timeout)
    signal.alarm(600)
    yield
    signal.alarm(0)
    signal.signal(signal.SIGALRM, previous)


class _NoModel:
    """Stands in for the model in tests that don't ask for one: always down."""

    def __init__(self):
        self.chat = self
        self.completions = self

    async def create(self, **_kwargs):
        raise RuntimeError("no model in this test")


@pytest.fixture
def client(tmp_path, monkeypatch):
    from core import database

    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "diadi-flow.db"))
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai-key")
    monkeypatch.setenv("MEETING_BAAS_API_KEY", "test-api-key")
    # A chat is read as soon as it is brought in. Tests that don't bring
    # their own model get one that is down, never the real one.
    from core import chat_analysis

    monkeypatch.setattr(chat_analysis, "client", _NoModel())

    with patch("config.validation.run_startup_validation"), patch(
        "core.process.start_pipecat_warmup"
    ), patch("app.main.start_admin_server_from_env"), patch(
        "app.main.replay_loop", new=AsyncMock()
    ), patch("app.routes._poll_bot_admission", new=AsyncMock()):
        from app.main import create_app

        with TestClient(create_app()) as test_client:
            yield test_client

    # Bots a test started but never ended would count as live in later tests.
    from core.connection import MEETING_DETAILS
    from core.process import PIPECAT_PROCESSES

    MEETING_DETAILS.clear()
    PIPECAT_PROCESSES.clear()
    chat_analysis._tasks.clear()
    chat_analysis._later.clear()
    from core import live_sync

    live_sync.reset_for_tests()


def _receive_until(ws, event_type, limit=20):
    for _ in range(limit):
        message = ws.receive_json()
        if message.get("type") == event_type:
            return message
    raise AssertionError(f"no {event_type} event in {limit} messages")


@patch("scripts.meetingbaas_api.leave_meeting_bot")
@patch("core.process.terminate_process_gracefully", return_value=True)
@patch("app.routes.start_pipecat_process")
@patch("app.routes.create_meeting_bot")
def test_talk_runs_end_to_end_with_the_bot_faked(
    create_bot, start_process, _terminate, leave_bot, client
):
    from tests.diadi_bot_side import bot_receives_control, bot_serializes_events

    create_bot.return_value = "mock-bot-id"
    start_process.return_value = MagicMock()
    leave_bot.return_value = True

    created = client.post(
        "/talks",
        json={
            "goal": "Agree on the launch date",
            "relationship_context": "Co-founders",
            "partner_name": "Bob",
            "platform": "meet",
            "meeting_url": MEETING_URL,
            "skip_consent": True,
        },
    )
    assert created.status_code == 201, created.text
    talk_id = created.json()["id"]

    # The exact bytes the bot's serializer would send for three events.
    speaking, durations, listening = bot_serializes_events(
        [
            {"type": "ai_status", "data": {"status": "speaking"}, "session_id": talk_id},
            {
                "type": "speaker_durations",
                "data": {"durations_ms": {"0": 4000, "1": 1000}},
                "session_id": talk_id,
            },
            {"type": "ai_status", "data": {"status": "listening"}, "session_id": talk_id},
        ]
    )

    started = client.post(f"/talks/{talk_id}/start", json={"meeting_url": MEETING_URL})
    assert started.status_code == 200, started.text
    assert started.json()["status"] == "in_progress"
    # The bot's ids stay on the server: not in the answer, not on the talk.
    assert "client_id" not in started.json() and "bot_id" not in started.json()
    shown = client.get(f"/talks/{talk_id}").json()
    assert shown.get("client_id") is None and shown.get("bot_id") is None
    from core.talk_store import TALK_STORE
    from utils.runtime import pipecat_internal_token

    client_id = TALK_STORE[talk_id].client_id
    token = pipecat_internal_token()

    # Without the server's token, nobody can attach to the bot's socket.
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/pipecat/{client_id}") as stranger:
            stranger.receive_bytes()

    # The bot was launched through upstream's /bots path, marked as a Diadi bot.
    assert create_bot.called and start_process.called
    persona_data = start_process.call_args.kwargs["persona_data"]
    assert persona_data["diadi_talk_id"] == talk_id
    # It stays through a 20-minute break (core/referee.py BREAK_WAIT_SECS).
    assert create_bot.call_args.kwargs["silence_timeout"] == 1500

    # It speaks only when called on or when the policy triggers: no answer to
    # every turn, no filling silences, and it says how to call on it.
    from utils.idle_reengagement import max_nudges_for

    assert persona_data["respond_mode"] == "mentioned"
    assert max_nudges_for(persona_data["respond_mode"], 3) == 0
    assert "Diadi" in persona_data["wake_phrases"]
    # Neither person picked anything, so it keeps to the defaults: short,
    # no ground rules, and it asks the invited person to begin rather than
    # leading (core/step_in.py, tests/test_step_in.py).
    entry = persona_data["entry_message"]
    assert entry.startswith("Hi, I'm Diadi, an AI.")
    assert "Say my name if you want me." in entry and "ground rules" not in entry
    # A call is a disagreement unless told otherwise: the guide every call
    # gets (short answers, it's an AI), and nothing for the kind.
    from core import referee

    assert persona_data["diadi_guide"] == referee.guide_for(referee.DISAGREEMENT)
    # Neither person answered when Diadi may step in, so nothing is agreed and
    # it claims no agreement.
    assert "I'll stay quiet unless you call on me." in entry
    assert "You've both" not in entry
    assert entry.endswith("Bob, do you want to start?")

    with client.websocket_connect(f"/talks/{talk_id}/events") as feed:
        state = feed.receive_json()
        assert state["type"] == "session_state"
        assert state["data"]["status"] == "in_progress"
        # The bot's ids would let a follower join its audio socket.
        assert not {"botId", "clientId"} & set(state["data"])

        with client.websocket_connect(f"/pipecat/{client_id}?token={token}") as bot:
            # Bot -> server: a generic event is relayed to the frontend feed.
            bot.send_bytes(speaking)
            relayed = _receive_until(feed, "ai_status")
            assert relayed["data"] == {"status": "speaking"}

            # Bot -> server: diarized talk time lands in the balance tracker.
            bot.send_bytes(durations)
            # A second event as a barrier: once it is relayed, the first was handled.
            bot.send_bytes(listening)
            _receive_until(feed, "ai_status")

            from core.talk_store import TALK_BALANCE_TRACKERS, get_talk

            tracker = TALK_BALANCE_TRACKERS[talk_id]
            speaking = sorted(
                tracker.get_current_speaking_time(p.id) for p in get_talk(talk_id).participants
            )
            assert speaking[-1] >= 4000 and speaking[0] >= 1000

            # Server -> bot: pausing sends a control frame the bot acts on.
            paused = client.post(f"/talks/{talk_id}/pause")
            assert paused.status_code == 200, paused.text
            control_bytes = _receive_control(bot)

    # The bot's own deserializer and processors act on it: paused, words held back.
    assert bot_receives_control(control_bytes) == {
        "is_text_frame": True,
        "paused": True,
        "control_passed_on": 0,
        "bot_words_passed_on": 0,
    }

    ended = client.post(f"/talks/{talk_id}/end")
    assert ended.status_code == 200, ended.text
    leave_bot.assert_called_once()
    assert client.get(f"/talks/{talk_id}").json()["status"] == "ended"


def _receive_control(bot, limit=20) -> bytes:
    """The next control frame the server sends the bot, skipping any audio."""
    from protobufs import frames_pb2

    for _ in range(limit):
        data = bot.receive_bytes()
        frame = frames_pb2.Frame()
        frame.ParseFromString(data)
        if frame.HasField("text") and json.loads(frame.text.text).get("type") == "control":
            return data
    raise AssertionError(f"no control frame in {limit} messages")


def _create_talk(client, **extra):
    created = client.post(
        "/talks",
        json={
            "goal": "Agree on the launch date",
            "relationship_context": "Co-founders",
            "partner_name": "Bob",
            "platform": "meet",
            "meeting_url": MEETING_URL,
            "skip_consent": True,
            **extra,
        },
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _accept(client, talk_id, **extra):
    """Bob accepts through his invite link; returns the invite token."""
    talk = client.get(f"/talks/{talk_id}").json()
    accepted = client.post(
        f"/talks/{talk_id}/consent",
        json={
            "invite_token": talk["invite_token"],
            "invitee_name": "Bob",
            "consented": True,
            "recording_agreed": True,
            "agreed_to": talk["recording_terms"]["key"],
            **extra,
        },
    )
    assert accepted.status_code == 200, accepted.text
    return talk["invite_token"]


def test_remember_is_asked_with_the_recording_agreement(client, many_links):
    talk_id = _create_talk(client, skip_consent=False)

    def talk():
        return client.get(f"/talks/{talk_id}").json()

    def agree(**extra):
        response = client.post(
            f"/talks/{talk_id}/recording-agreement",
            json={"agreed": True, "agreed_to": talk()["recording_terms"]["key"], **extra},
        )
        assert response.status_code == 200, response.text

    # Accepting without the box leaves it off.
    token = _accept(client, talk_id)
    assert talk()["remembered_by"] == []
    # Each person's tick is for their own side only.
    agree(remember=True)
    assert talk()["remembered_by"] == ["creator"]
    # Unticked changes nothing that was chosen before.
    agree()
    agree(invite_token=token, remember=False)
    assert talk()["remembered_by"] == ["creator"]
    agree(invite_token=token, remember=True)
    assert talk()["remembered_by"] == ["creator", "invitee"]
    # A new recording choice asks for agreement again, not for this.
    changed = client.put(
        f"/talks/{talk_id}/recording", json={"keep": "sound", "days": 30}
    )
    assert changed.status_code == 200, changed.text
    assert not any(p["recording_agreed_at"] for p in talk()["participants"])
    assert talk()["remembered_by"] == ["creator", "invitee"]


def test_remember_ticked_on_the_invite_is_for_the_invited_person_only(client):
    talk_id = _create_talk(client, skip_consent=False)
    _accept(client, talk_id, remember=True)
    assert client.get(f"/talks/{talk_id}").json()["remembered_by"] == ["invitee"]


@patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True)
@patch("core.process.terminate_process_gracefully", return_value=True)
@patch("app.routes.start_pipecat_process")
@patch("app.routes.create_meeting_bot")
def test_failed_bot_launch_leaves_the_talk_ready_to_retry(
    create_bot, start_process, _terminate, _leave_bot, client
):
    talk_id = _create_talk(client)

    create_bot.return_value = None  # MeetingBaas refused the bot
    failed = client.post(f"/talks/{talk_id}/start", json={"meeting_url": MEETING_URL})
    assert failed.status_code >= 400
    assert client.get(f"/talks/{talk_id}").json()["status"] == "ready"
    start_process.assert_not_called()

    create_bot.return_value = "mock-bot-id"
    start_process.return_value = MagicMock()
    retried = client.post(f"/talks/{talk_id}/start", json={"meeting_url": MEETING_URL})
    assert retried.status_code == 200, retried.text
    assert retried.json()["status"] == "in_progress"
    assert client.post(f"/talks/{talk_id}/end").status_code == 200


@patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True)
@patch("core.process.terminate_process_gracefully", return_value=True)
@patch("app.routes.start_pipecat_process")
@patch("app.routes.create_meeting_bot", return_value="mock-bot-id")
def test_bot_uses_the_servers_key_whatever_the_browser_sends(
    create_bot, start_process, _terminate, leave_bot, client
):
    start_process.return_value = MagicMock()
    stale_header = {"x-meeting-baas-api-key": "dev-key"}  # what an old frontend build sends
    talk_id = _create_talk(client)

    started = client.post(
        f"/talks/{talk_id}/start", json={"meeting_url": MEETING_URL}, headers=stale_header
    )
    assert started.status_code == 200, started.text
    assert create_bot.call_args.kwargs["api_key"] == "test-api-key"

    ended = client.post(f"/talks/{talk_id}/end", headers=stale_header)
    assert ended.status_code == 200, ended.text
    assert leave_bot.call_args.kwargs["api_key"] == "test-api-key"


@patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True)
@patch("core.process.terminate_process_gracefully", return_value=True)
@patch("app.routes.start_pipecat_process")
@patch("app.routes.create_meeting_bot", return_value="mock-bot-id")
def test_talk_ends_and_bot_leaves_when_time_runs_out(
    create_bot, start_process, _terminate, leave_bot, client
):
    import time
    from datetime import datetime, timedelta

    from core.talk_store import TALK_TIMER_STATE

    start_process.return_value = MagicMock()
    talk_id = _create_talk(client, duration_minutes=15)
    started = client.post(f"/talks/{talk_id}/start", json={"meeting_url": MEETING_URL})
    assert started.status_code == 200, started.text

    # Wind the talk's clock past its 15 minutes; the timer checks every second.
    TALK_TIMER_STATE[talk_id].started_at = datetime.utcnow() - timedelta(minutes=16)

    status = None
    for _ in range(50):
        status = client.get(f"/talks/{talk_id}").json()["status"]
        if status == "ended":
            break
        time.sleep(0.2)
    assert status == "ended"
    leave_bot.assert_called_once()
    assert leave_bot.call_args.kwargs["api_key"] == "test-api-key"


@patch("app.routes._send_call_ended", new_callable=AsyncMock)
@patch("app.routes._report_usage", return_value=None)
@patch("app.routes.shutdown_bot", new_callable=AsyncMock)
@patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True)
@patch("core.process.terminate_process_gracefully", return_value=True)
@patch("app.routes.start_pipecat_process")
@patch("app.routes.create_meeting_bot")
def test_talk_ends_when_meetingbaas_says_the_bot_is_out(
    create_bot, start_process, _terminate, leave_bot, shutdown, _usage, _call_ended, client
):
    import time
    import uuid

    bot_id = str(uuid.uuid4())  # the webhook only accepts bots we launched, by UUID
    create_bot.return_value = bot_id
    start_process.return_value = MagicMock()
    talk_id = _create_talk(client)
    started = client.post(f"/talks/{talk_id}/start", json={"meeting_url": MEETING_URL})
    assert started.status_code == 200, started.text

    # Someone removed the bot from the call.
    hook = client.post(
        "/webhook",
        json={"event": "bot.status_change", "data": {"bot_id": bot_id, "status": {"code": "bot_left"}}},
    )
    assert hook.status_code == 200, hook.text
    shutdown.assert_awaited_once()

    status = None
    for _ in range(50):
        status = client.get(f"/talks/{talk_id}").json()["status"]
        if status == "ended":
            break
        time.sleep(0.1)
    assert status == "ended"
    leave_bot.assert_not_called()  # it's already gone; no second removal


@patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True)
@patch("core.process.terminate_process_gracefully", return_value=True)
@patch("app.routes.start_pipecat_process")
@patch("app.routes.create_meeting_bot", return_value="mock-bot-id")
def test_check_ins_after_talks_give_the_pair_a_health_status(
    _create_bot, start_process, _terminate, _leave_bot, client
):
    start_process.return_value = MagicMock()

    def finished_talk():
        talk_id = _create_talk(client)
        assert client.post(
            f"/talks/{talk_id}/start", json={"meeting_url": MEETING_URL}
        ).status_code == 200
        assert client.post(f"/talks/{talk_id}/end").status_code == 200
        return talk_id

    first = finished_talk()
    shown = client.get(f"/talks/{first}").json()
    token = shown["invite_token"]
    # The owner's session id is the creator's cookie: it never leaves the server.
    assert shown["owner_session_id"] is None
    answers = {"felt_heard": 5, "understood": 4, "progress": 4}

    mine = client.post(f"/talks/{first}/check-in", json=answers)
    assert mine.status_code == 200, mine.text
    assert mine.json()["role"] == "creator"
    theirs = client.post(
        f"/talks/{first}/check-in", json={**answers, "invite_token": token}
    )
    assert theirs.json() == {
        "talk_id": first, "role": "invitee", "check_ins_recorded": 2, "checked_in": True
    }
    # Coming back later, each person sees that they checked in, not the answers.
    assert client.get(f"/talks/{first}/check-in").json()["checked_in"] is True
    seen = client.get(f"/talks/{first}/check-in", params={"invite_token": token}).json()
    assert seen == {"talk_id": first, "role": "invitee", "check_ins_recorded": 2, "checked_in": True}
    # Until then answers can change; now neither person's can.
    for who in ({}, {"invite_token": token}):
        again = client.post(f"/talks/{first}/check-in", json={**answers, **who})
        assert again.status_code == 409, again.text
    forged = client.post(
        f"/talks/{first}/check-in", json={**answers, "invite_token": "not-the-token"}
    )
    assert forged.status_code == 403

    # Someone else's session is neither the creator nor holding the invite.
    from fastapi.testclient import TestClient

    stranger = TestClient(client.app)
    assert stranger.post(f"/talks/{first}/check-in", json=answers).status_code == 403
    assert stranger.get("/partners").json() == {"partners": []}
    assert stranger.post(
        f"/talks/{first}/remember", json={"remember": True}
    ).status_code == 403

    # Check-in answers stay private, including from the talk itself.
    assert client.get(f"/talks/invite/{token}").json()["check_ins"] == []

    # Until both people turn on "Remember our talks", Diadi links nothing.
    partners = client.get("/partners").json()["partners"]
    assert len(partners) == 1
    assert partners[0]["health"]["status"] == "too_early"
    assert partners[0]["health"]["reasons"][0]["signal"] == "memory"
    assert partners[0]["remembered_talks"] == 0

    assert client.post(
        f"/talks/{first}/remember", json={"remember": True}
    ).json()["remembered_by"] == ["creator"]
    assert client.post(
        f"/talks/{first}/remember", json={"remember": True, "invite_token": token}
    ).json()["remembered_by"] == ["creator", "invitee"]

    # One remembered talk is still too early to tell.
    partners = client.get("/partners").json()["partners"]
    assert partners[0]["health"]["status"] == "too_early"
    assert partners[0]["health"]["reasons"][0]["signal"] == "talks"
    assert partners[0]["remembered_talks"] == 1
    assert partners[0]["you_remember"] is True

    second = finished_talk()
    second_token = client.get(f"/talks/{second}").json()["invite_token"]
    # The creator's choice carries to the next talk; the partner agrees again
    # because their invite link is new.
    assert client.get(f"/talks/{second}").json()["remembered_by"] == ["creator"]
    client.post(
        f"/talks/{second}/remember",
        json={"remember": True, "invite_token": second_token},
    )
    pending = _create_talk(client)
    assert client.post(f"/talks/{pending}/check-in", json=answers).status_code == 409
    assert client.get(f"/talks/{second}/check-in").json()["checked_in"] is False
    low = {"felt_heard": 1, "understood": 1, "progress": 1}
    client.post(f"/talks/{second}/check-in", json=low)
    # Changed while they haven't answered, and not counted until they do.
    changed = client.post(f"/talks/{second}/check-in", json=answers)
    assert changed.status_code == 200 and changed.json()["check_ins_recorded"] == 1

    partner = client.get("/partners").json()["partners"][0]
    # The one still waiting for an answer isn't a talk you had.
    assert partner["talk_count"] == 2
    assert partner["last_talk_at"] == client.get(f"/talks/{second}").json()["started_at"]
    assert partner["health"]["status"] == "steady", partner["health"]
    assert partner["health"]["label"] == "Steady"
    assert "signals" not in partner["health"]

    detail = client.get(f"/partners/{partner['id']}").json()
    assert [t["id"] for t in detail["talks"]][1:] == [second, first]
    assert detail["talks"][2]["check_ins_recorded"] == 2
    assert "check_in_score" not in detail["talks"][2]  # each person's answers stay private

    # With no chat brought in, the status rests on the calls alone, so the
    # partner's invite link shows the same status and reasons. What differs is
    # that yours is marked private and leads with one reason; theirs never is.
    shared = client.get(f"/talks/invite/{token}/health").json()
    mine = partner["health"]
    assert mine["basis"] == "calls" and mine["private"] is True
    assert shared["private"] is False and shared["reason"] is None
    for same in ("status", "label", "trend", "reasons"):
        if same == "reasons":
            # Only your own page names each reason, for "This doesn't look right".
            mine[same] = [{**r, "id": ""} for r in mine[same]]
        assert shared[same] == mine[same], same
    assert client.get("/talks/invite/not-the-token/health").status_code == 404
    assert client.get("/partners/unknown").status_code == 404
    assert detail["talks"][2]["remembered"] is True

    # The partner's link still works for an ended talk after a restart, when
    # it is no longer held in memory.
    from core.talk_store import TALK_STORE

    TALK_STORE.pop(first)
    assert client.get(f"/talks/invite/{token}").status_code == 200
    # And so does the creator's own page for it (this was "Talk not found").
    reopened = client.get(f"/talks/{first}")
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["id"] == first

    # Either person can stop it at any time; the creator for the whole pair.
    stopped = client.post(f"/partners/{partner['id']}/remember", json={"remember": False})
    assert stopped.json()["talks_updated"] == 3
    after = client.get("/partners").json()["partners"][0]
    assert after["health"]["reasons"][0]["signal"] == "memory"
    assert client.get(f"/talks/invite/{token}/health").json()["status"] == "too_early"


@patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True)
@patch("core.process.terminate_process_gracefully", return_value=True)
@patch("app.routes.start_pipecat_process")
@patch("app.routes.create_meeting_bot", return_value="mock-bot-id")
def test_both_people_follow_up_on_what_they_agreed(
    _create_bot, start_process, _terminate, _leave_bot, client
):
    import time

    from app.diadi_models import TalkBalanceMetrics, TalkSummary
    from core.talk_store import TALK_SUMMARIES

    start_process.return_value = MagicMock()
    talk_id = _create_talk(client)
    client.post(f"/talks/{talk_id}/start", json={"meeting_url": MEETING_URL})
    client.post(f"/talks/{talk_id}/end")
    token = client.get(f"/talks/{talk_id}").json()["invite_token"]
    for _ in range(50):
        if client.get(f"/talks/{talk_id}/summary").status_code == 200:
            break
        time.sleep(0.1)

    # The AI summary failed here (fake key), so its stand-in action items are
    # not agreements: follow-ups wait for a real summary.
    waiting = client.get(f"/talks/{talk_id}/follow-ups").json()
    assert (waiting["ready"], waiting["follow_ups"]) == (False, [])

    TALK_SUMMARIES[talk_id] = TalkSummary(
        talk_id=talk_id,
        duration_minutes=30,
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
    mine = client.get(f"/talks/{talk_id}/follow-ups").json()
    theirs = client.get(f"/talks/{talk_id}/follow-ups?invite_token={token}").json()
    assert mine["follow_ups"] == theirs["follow_ups"]  # both see the same list
    assert (mine["role"], theirs["role"]) == ("creator", "invitee")
    assert mine["ready"] is True
    assert [(f["id"], f["kind"], f["title"]) for f in mine["follow_ups"]] == [
        ("a1", "agreement", "Launch on March 3"),
        ("t1", "action", "Bob drafts the launch post"),
    ]

    # The creator asks to be emailed about new notes; the address stays private.
    assert client.post(
        f"/talks/{talk_id}/notify", json={"email": "not-an-email"}
    ).status_code == 422
    on = client.post(f"/talks/{talk_id}/notify", json={"email": "ana@example.com"})
    assert on.json() == {"talk_id": talk_id, "role": "creator", "email_notices": True}
    assert client.get(f"/talks/{talk_id}").json()["notify_emails"] == {}
    assert client.get(f"/talks/invite/{token}").json()["notify_emails"] == {}

    sent = AsyncMock(return_value=True)
    with patch("core.notify.email_configured", return_value=True), patch(
        "core.notify._send", sent
    ), patch.dict("os.environ", {"DIADI_APP_URL": "https://diadi.test"}):
        note = client.post(
            f"/talks/{talk_id}/follow-ups/t1",
            json={"invite_token": token, "text": "Running a day late, sorry"},
        )
        assert note.status_code == 200, note.text
        # A second note soon after doesn't send a second email.
        client.post(
            f"/talks/{talk_id}/follow-ups/a1",
            json={"invite_token": token, "text": "Still good for March 3"},
        )
    sent.assert_awaited_once()
    to_email, subject, text = sent.await_args.args
    assert to_email == "ana@example.com"
    assert f"https://diadi.test/talks/{talk_id}" in text
    assert "Running a day late" not in text  # the note itself stays in Diadi

    # The creator sees two unread notes until they read the follow-ups.
    assert client.get(f"/talks/{talk_id}/follow-ups").json()["unread"] == 2
    partner = client.get("/partners").json()["partners"][0]
    assert partner["unread_follow_ups"] == 2
    seen = client.post(f"/talks/{talk_id}/follow-ups/seen", json={}).json()
    assert seen["unread"] == 0
    assert client.get("/partners").json()["partners"][0]["unread_follow_ups"] == 0
    # The partner wrote them, so none are unread for them.
    assert client.get(
        f"/talks/{talk_id}/follow-ups?invite_token={token}"
    ).json()["unread"] == 0

    done = client.post(f"/talks/{talk_id}/follow-ups/t1", json={"status": "done"}).json()
    assert done["status"] == "done"
    assert [(m["role"], m["text"], m["status"]) for m in done["messages"]] == [
        ("invitee", "Running a day late, sorry", None),
        ("creator", None, "done"),
    ]
    assert client.get(
        f"/talks/{talk_id}/follow-ups?invite_token={token}"
    ).json()["unread"] == 1
    assert client.get(
        f"/talks/{talk_id}/follow-ups?invite_token={token}"
    ).json()["follow_ups"][1]["status"] == "done"

    stranger = TestClient(client.app)
    assert stranger.get(f"/talks/{talk_id}/follow-ups").status_code == 403
    assert client.post(f"/talks/{talk_id}/follow-ups/t1", json={}).status_code == 400
    assert client.post(
        f"/talks/{talk_id}/follow-ups/t1", json={"text": "x" * 501}
    ).status_code == 422
    assert client.post(
        f"/talks/{talk_id}/follow-ups/zz", json={"status": "done"}
    ).status_code == 404


@patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True)
@patch("core.process.terminate_process_gracefully", return_value=True)
@patch("app.routes.start_pipecat_process")
@patch("app.routes.create_meeting_bot", return_value="mock-bot-id")
def test_only_the_two_people_can_see_or_run_a_talk(
    _create_bot, start_process, _terminate, _leave_bot, client
):
    import time

    from starlette.websockets import WebSocketDisconnect

    start_process.return_value = MagicMock()
    talk_id = _create_talk(client)
    token = client.get(f"/talks/{talk_id}").json()["invite_token"]

    # Anyone who learns a talk's id, but isn't one of its two people.
    stranger = TestClient(client.app)
    assert stranger.get(f"/talks/{talk_id}").status_code == 403
    for action in ("start", "pause", "resume", "end"):
        response = stranger.post(
            f"/talks/{talk_id}/{action}", json={"meeting_url": MEETING_URL}
        )
        assert response.status_code == 403, action
    assert stranger.get("/talks").json()["talks"] == []
    with stranger.websocket_connect(f"/talks/{talk_id}/events") as ws:
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
    assert closed.value.code == 4003

    assert client.post(
        f"/talks/{talk_id}/start", json={"meeting_url": MEETING_URL}
    ).status_code == 200
    assert client.post(f"/talks/{talk_id}/end").status_code == 200
    for _ in range(50):
        if client.get(f"/talks/{talk_id}/summary").status_code == 200:
            break
        time.sleep(0.1)
    assert client.get(f"/talks/{talk_id}/summary").status_code == 200
    assert stranger.get(f"/talks/{talk_id}/summary").status_code == 403
    # The partner reads the summary with their invite token.
    assert stranger.get(
        f"/talks/{talk_id}/summary?invite_token={token}"
    ).status_code == 200


def test_partners_are_people_not_just_names(client):
    first = _create_talk(client, creator_name="Ana")
    # The invite shows the creator's own name, not a placeholder.
    shown = client.get(f"/talks/{first}").json()
    creator = next(p for p in shown["participants"] if p["role"] == "creator")
    assert creator["name"] == "Ana"

    # The same name joins the same partner unless the creator says otherwise.
    _create_talk(client)
    partners = client.get("/partners").json()["partners"]
    assert len(partners) == 1
    bob = partners[0]["id"]
    assert len(client.get(f"/partners/{bob}").json()["talks"]) == 2

    # A second Bob is someone new.
    _create_talk(client, new_partner=True)
    partners = client.get("/partners").json()["partners"]
    assert len(partners) == 2
    other_bob = next(p["id"] for p in partners if p["id"] != bob)

    # Picking a partner keeps talks together even if the name is typed differently.
    _create_talk(client, partner_name="Robert", partner_id=bob)
    partners = {p["id"]: p for p in client.get("/partners").json()["partners"]}
    assert len(client.get(f"/partners/{bob}").json()["talks"]) == 3
    # They keep the name they were first saved with, like anyone you added.
    assert partners[bob]["name"] == "Bob"
    assert len(client.get(f"/partners/{other_bob}").json()["talks"]) == 1

    # Nobody can file a talk under someone else's partner.
    stranger = TestClient(client.app)
    refused = stranger.post(
        "/talks",
        json={
            "goal": "Agree on the launch date",
            "relationship_context": "Co-founders",
            "partner_name": "Bob",
            "partner_id": bob,
            "platform": "meet",
            "meeting_url": MEETING_URL,
            "skip_consent": True,
        },
    )
    assert refused.status_code == 404


def test_the_creator_can_delete_a_talk_and_everything_kept_with_it(client):
    talk_id = _create_talk(client)
    token = client.get(f"/talks/{talk_id}").json()["invite_token"]
    stranger = TestClient(client.app)
    assert stranger.delete(f"/talks/{talk_id}").status_code == 403

    assert client.delete(f"/talks/{talk_id}").status_code == 204
    assert client.get(f"/talks/{talk_id}").status_code == 404
    assert client.get(f"/talks/invite/{token}").status_code == 404
    # Who it was with stays one of your people, with no talks.
    bob = client.get("/partners").json()["partners"][0]
    assert client.get(f"/partners/{bob['id']}").json()["talks"] == []
    assert client.delete(f"/talks/{talk_id}").status_code == 404


# =============================================================================
# Accounts: email sign-in links
# =============================================================================


def test_what_the_creator_wrote_about_the_two_of_you_stays_theirs(client, many_links):
    """It can come from Diadi's reading of their chat, so the invited person
    never gets it: not by the invite link, and not on their own account."""
    talk_id = _create_talk(client, creator_name="Ana", skip_consent=False)
    mine = client.get(f"/talks/{talk_id}").json()
    assert mine["relationship_context"] == "Co-founders" and mine["partner_id"]
    assert client.get("/talks").json()["talks"][0]["relationship_context"] == "Co-founders"
    token = mine["invite_token"]

    bob = _another_browser(client)
    _sign_in(bob, "bob@example.com")

    def hidden(talk):
        assert talk["relationship_context"] == "" and talk["partner_id"] is None, talk

    hidden(bob.get(f"/talks/invite/{token}").json())
    consent = bob.post(
        f"/talks/{talk_id}/consent",
        json={"invite_token": token, "invitee_name": "Bob", "consented": True, "recording_agreed": True, "agreed_to": "transcript:30:2"},
    )
    assert consent.status_code == 200, consent.text
    hidden(bob.get(f"/talks/invite/{token}").json())
    hidden(bob.get(f"/talks/{talk_id}").json())
    hidden(bob.get("/talks").json()["talks"][0])
    # Hiding it from them changes nothing for the creator.
    assert client.get(f"/talks/{talk_id}").json()["relationship_context"] == "Co-founders"


def _another_browser(client):
    """A second browser (its own cookies) served on the app's own event loop.

    A TestClient that isn't entered runs each request on a short-lived loop.
    Database writes the app leaves running in the background then finish on a
    closed loop, which stops the shared database connection for good and
    hangs every later test."""
    other = TestClient(client.app)
    other.portal = client.portal
    return other


def _sign_in(client, email, **extra):
    from urllib.parse import parse_qs, urlparse

    asked = client.post("/auth/sign-in", json={"email": email, **extra})
    assert asked.status_code == 202, asked.text
    assert asked.json()["sent"] is False  # no email provider in tests
    token = parse_qs(urlparse(asked.json()["dev_link"]).query)["token"][0]
    verified = client.post("/auth/verify", json={"token": token})
    assert verified.status_code == 200, verified.text
    return token, verified.json()


@pytest.fixture
def many_links(monkeypatch):
    from app import diadi_auth

    monkeypatch.setattr(diadi_auth, "PER_MINUTE", 100)
    monkeypatch.setattr(diadi_auth, "PER_HOUR", 100)


def test_signing_in_keeps_your_talks_on_any_device(client, many_links):
    laptop = client
    first = _create_talk(laptop, creator_name="Ana")
    assert laptop.get("/auth/me").json()["signed_in"] is False

    token, me = _sign_in(laptop, "Ana@Example.com", name="Ana", next="/hub")
    assert me["signed_in"] and me["email"] == "ana@example.com"
    assert me["name"] == "Ana" and me["next"] == "/hub"
    # A link works once.
    assert laptop.post("/auth/verify", json={"token": token}).status_code == 400
    # The talk made before signing in came along.
    assert [t["id"] for t in laptop.get("/talks").json()["talks"]] == [first]

    phone = _another_browser(client)
    assert phone.get("/talks").json()["talks"] == []
    assert phone.get(f"/talks/{first}").status_code == 403
    _sign_in(phone, "ana@example.com", next="//elsewhere.example")
    assert phone.get(f"/talks/{first}").status_code == 200
    partners = phone.get("/partners").json()["partners"]
    assert len(partners) == 1 and partners[0]["role"] == "creator"

    # A talk started on the phone shows on the laptop, with the same partner.
    second = _create_talk(phone)
    assert {t["id"] for t in laptop.get("/talks").json()["talks"]} == {first, second}
    shared = laptop.get("/partners").json()["partners"]
    assert len(shared) == 1
    assert len(laptop.get(f"/partners/{shared[0]['id']}").json()["talks"]) == 2
    # No account details leak through a talk.
    shown = laptop.get(f"/talks/{second}").json()
    assert shown["owner_account_id"] is None and shown["owner_session_id"] is None

    renamed = phone.patch("/auth/me", json={"name": "Ana M"})
    assert renamed.json()["name"] == "Ana M"

    # Signing out leaves the talks on the account, not on the browser.
    assert laptop.post("/auth/sign-out").json()["signed_in"] is False
    assert laptop.get("/talks").json()["talks"] == []
    assert laptop.get(f"/talks/{first}").status_code == 403
    assert len(phone.get("/talks").json()["talks"]) == 2


def test_sign_in_links_are_limited_and_need_an_email_provider_in_production(
    client, monkeypatch
):
    assert client.post("/auth/sign-in", json={"email": "not-an-email"}).status_code == 422
    assert client.post("/auth/sign-in", json={"email": "a@example.com"}).status_code == 202
    # One link a minute per address.
    assert client.post("/auth/sign-in", json={"email": "a@example.com"}).status_code == 429
    assert client.post("/auth/verify", json={"token": "x" * 40}).status_code == 400
    assert client.patch("/auth/me", json={"name": "A"}).status_code == 401
    assert client.delete("/auth/me").status_code == 401

    monkeypatch.setenv("DIADI_ENV", "production")
    refused = client.post("/auth/sign-in", json={"email": "b@example.com"})
    assert refused.status_code == 503


def test_the_partner_keeps_their_talks_with_an_account(client, many_links):
    talk_id = _create_talk(client, creator_name="Ana", skip_consent=False)
    token = client.get(f"/talks/{talk_id}").json()["invite_token"]

    bob = _another_browser(client)
    claim = {"invite_token": token}
    assert bob.post(f"/talks/{talk_id}/claim", json=claim).status_code == 401
    _sign_in(bob, "bob@example.com")
    assert bob.post(f"/talks/{talk_id}/claim", json={"invite_token": "wrong"}).status_code == 403
    consent = bob.post(
        f"/talks/{talk_id}/consent",
        json={"invite_token": token, "invitee_name": "Bob", "consented": True, "recording_agreed": True, "agreed_to": "transcript:30:2"},
    )
    assert consent.status_code == 200, consent.text

    # On another device Bob finds the talk without the invite link.
    bob_phone = _another_browser(client)
    _sign_in(bob_phone, "bob@example.com")
    partners = bob_phone.get("/partners").json()["partners"]
    assert len(partners) == 1
    ana = partners[0]
    assert ana["name"] == "Ana" and ana["role"] == "invitee"
    assert ana["relationship_context"] == ""  # Ana's own framing stays hers
    detail = bob_phone.get(f"/partners/{ana['id']}").json()
    assert detail["talks"][0]["open_path"] == f"/invite/{token}"
    assert bob_phone.get(f"/talks/{talk_id}").status_code == 200
    # The talk is in Bob's own talk list too, marked as one he was invited to.
    listed = bob_phone.get("/talks").json()["talks"]
    assert [(t["id"], t["viewer_role"]) for t in listed] == [(talk_id, "invitee")]
    assert client.get("/talks").json()["talks"][0]["viewer_role"] == "creator"

    # Bob's "Remember our talks" is his side only.
    remembered = bob_phone.post(f"/partners/{ana['id']}/remember", json={"remember": True})
    assert remembered.status_code == 200
    assert client.get(f"/talks/{talk_id}").json()["remembered_by"] == ["invitee"]

    # Nobody else can take the talk, and the creator can't claim her own.
    carol = _another_browser(client)
    _sign_in(carol, "carol@example.com")
    assert carol.post(f"/talks/{talk_id}/claim", json=claim).status_code == 409
    _sign_in(client, "ana@example.com")
    assert client.post(f"/talks/{talk_id}/claim", json=claim).status_code == 400

    # Bob invites Ana back: one partner on each side, not two.
    back = _create_talk(bob_phone, partner_name="Ana", partner_id=ana["id"])
    assert len(bob_phone.get("/partners").json()["partners"]) == 1
    back_token = bob_phone.get(f"/talks/{back}").json()["invite_token"]
    assert client.post(f"/talks/{back}/claim", json={"invite_token": back_token}).json()[
        "claimed"
    ]
    ana_partners = client.get("/partners").json()["partners"]
    assert len(ana_partners) == 1
    assert len(client.get(f"/partners/{ana_partners[0]['id']}").json()["talks"]) == 2


def test_deleting_an_account_removes_what_is_yours(client, many_links):
    _sign_in(client, "ana@example.com")
    mine = _create_talk(client, creator_name="Ana")
    mine_token = client.get(f"/talks/{mine}").json()["invite_token"]

    carol = _another_browser(client)
    invited = _create_talk(carol, creator_name="Carol", partner_name="Ana")
    invited_token = carol.get(f"/talks/{invited}").json()["invite_token"]
    claim = {"invite_token": invited_token}
    assert client.post(f"/talks/{invited}/claim", json=claim).status_code == 200
    noted = client.post(
        f"/talks/{invited}/notify",
        json={"invite_token": invited_token, "email": "ana@example.com"},
    )
    assert noted.status_code == 200, noted.text
    client.post(f"/talks/{invited}/remember", json={"remember": True, **claim})
    from app.diadi_models import TalkStatus
    from core.talk_store import TALK_STORE

    TALK_STORE[invited].status = TalkStatus.ENDED
    answers = {"felt_heard": 4, "understood": 4, "progress": 4}
    assert client.post(f"/talks/{invited}/check-in", json={**answers, **claim}).status_code == 200
    assert carol.post(f"/talks/{invited}/check-in", json=answers).status_code == 200

    assert client.delete("/auth/me").status_code == 204
    assert client.get("/auth/me").json()["signed_in"] is False
    # Talks she started are gone, invite links included.
    assert client.get(f"/talks/invite/{mine_token}").status_code == 404
    # Carol keeps her talk, without Ana's account, email or memory choice on it.
    kept = carol.get(f"/talks/{invited}")
    assert kept.status_code == 200
    assert kept.json()["remembered_by"] == []
    assert "invitee" not in TALK_STORE[invited].notify_emails
    # Her answers are gone, and nobody can answer again in their place.
    assert [c.role for c in TALK_STORE[invited].check_ins] == ["creator"]
    again = client.post(f"/talks/{invited}/check-in", json={**answers, **claim})
    assert again.status_code == 409, again.text

    # Signing in again starts a new, empty account.
    _sign_in(client, "ana@example.com")
    assert client.get("/talks").json()["talks"] == []
    assert client.get("/partners").json()["partners"] == []


def test_changing_your_account_email(client, many_links):
    from urllib.parse import parse_qs, urlparse

    talk_id = _create_talk(client)
    _sign_in(client, "ana@old.example")

    # Not signed in, or the same address: refused.
    stranger = _another_browser(client)
    assert stranger.post("/auth/email", json={"email": "x@new.example"}).status_code == 401
    assert client.post("/auth/email", json={"email": "ANA@old.example"}).status_code == 400

    asked = client.post("/auth/email", json={"email": "Ana@New.example"})
    assert asked.status_code == 202, asked.text
    token = parse_qs(urlparse(asked.json()["dev_link"]).query)["token"][0]
    # Nothing changes until the new address confirms.
    assert client.get("/auth/me").json()["email"] == "ana@old.example"

    # Opened on another device: the email moves, that device isn't signed in.
    confirmed = stranger.post("/auth/verify", json={"token": token}).json()
    assert confirmed["email_changed"] is True and confirmed["signed_in"] is False
    assert client.get("/auth/me").json()["email"] == "ana@new.example"
    assert stranger.post("/auth/verify", json={"token": token}).status_code == 400

    # The new address signs in to the same account, with its talks.
    phone = _another_browser(client)
    _sign_in(phone, "ana@new.example")
    assert [t["id"] for t in phone.get("/talks").json()["talks"]] == [talk_id]
    # The old address is a new, empty account now.
    other = _another_browser(client)
    _sign_in(other, "ana@old.example")
    assert other.get("/talks").json()["talks"] == []

    # An address another account uses can't be taken.
    taken = phone.post("/auth/email", json={"email": "ana@old.example"})
    token = parse_qs(urlparse(taken.json()["dev_link"]).query)["token"][0]
    assert phone.post("/auth/verify", json={"token": token}).status_code == 409


@patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True)
@patch("core.process.terminate_process_gracefully", return_value=True)
@patch("app.routes.start_pipecat_process")
@patch("app.routes.create_meeting_bot", return_value="mock-bot-id")
def test_either_person_can_ask_for_the_next_talk(
    _create_bot, start_process, _terminate, _leave_bot, client
):
    start_process.return_value = MagicMock()
    talk_id = _create_talk(client)
    token = client.get(f"/talks/{talk_id}").json()["invite_token"]
    ask = {"invite_token": token, "goal": "Plan the March launch", "times": [
        "2027-01-05T17:00:00Z", "2027-01-06T09:30:00Z"], "note": "Short one?"}

    # Not before the talk has ended.
    assert client.get(f"/talks/{talk_id}/talk-requests").json()["can_ask"] is False
    assert client.post(f"/talks/{talk_id}/talk-requests", json=ask).status_code == 409
    client.post(f"/talks/{talk_id}/start", json={"meeting_url": MEETING_URL})
    client.post(f"/talks/{talk_id}/end")

    # The partner asks; both people see the same request.
    made = client.post(f"/talks/{talk_id}/talk-requests", json=ask)
    assert made.status_code == 201, made.text
    rid = made.json()["id"]
    assert (made.json()["from_role"], made.json()["status"]) == ("invitee", "open")
    mine = client.get(f"/talks/{talk_id}/talk-requests").json()
    theirs = client.get(f"/talks/{talk_id}/talk-requests?invite_token={token}").json()
    assert mine["requests"] == theirs["requests"]
    assert (mine["role"], theirs["role"], mine["can_ask"]) == ("creator", "invitee", True)
    # One open request per person at a time.
    assert client.post(f"/talks/{talk_id}/talk-requests", json=ask).status_code == 409

    # Bad input and the wrong person are refused.
    assert client.post(
        f"/talks/{talk_id}/talk-requests", json={"goal": "x", "times": ["next week"]}
    ).status_code == 400
    assert client.post(
        f"/talks/{talk_id}/talk-requests", json={"goal": "x", "times": ["2027-01-01T10:00"] * 4}
    ).status_code == 422
    assert client.post(
        f"/talks/{talk_id}/talk-requests", json={"goal": "x" * 201}
    ).status_code == 422
    stranger = TestClient(client.app)
    assert stranger.get(f"/talks/{talk_id}/talk-requests").status_code == 403
    answer = f"/talks/{talk_id}/talk-requests/{rid}"
    assert client.post(answer, json={"action": "withdraw"}).status_code == 403
    assert client.post(
        answer, json={"action": "accept", "invite_token": token, "time": ask["times"][0]}
    ).status_code == 403
    assert client.post(answer, json={"action": "accept", "time": "2027-02-01T10:00:00Z"}).status_code == 400

    # Setting up a talk needs an accepted request.
    assert client.post("/talks", json={
        "goal": "Plan the March launch", "relationship_context": "Co-founders",
        "partner_name": "Bob", "platform": "meet", "meeting_url": MEETING_URL,
        "from_talk_id": talk_id, "from_request_id": rid,
    }).status_code == 409

    accepted = client.post(answer, json={"action": "accept", "time": ask["times"][1], "reply": "Works"})
    assert accepted.status_code == 200, accepted.text
    assert (accepted.json()["status"], accepted.json()["chosen_time"]) == ("accepted", ask["times"][1])
    assert client.post(answer, json={"action": "decline"}).status_code == 409

    # The creator sets up the next talk from it: same partner, request linked.
    next_id = _create_talk(
        client, goal="Plan the March launch", partner_name="Robert",
        scheduled_at=ask["times"][1], from_talk_id=talk_id, from_request_id=rid,
    )
    done = client.get(f"/talks/{talk_id}/talk-requests?invite_token={token}").json()["requests"][0]
    assert (done["status"], done["next_talk_id"]) == ("scheduled", next_id)
    partners = client.get("/partners").json()["partners"]
    assert len(partners) == 1 and partners[0]["talk_count"] == 1
    assert len(client.get(f"/partners/{partners[0]['id']}").json()["talks"]) == 2
    # Only once, and only by the talk's creator.
    assert client.post("/talks", json={
        "goal": "Again", "relationship_context": "Co-founders", "partner_name": "Bob",
        "platform": "meet", "meeting_url": MEETING_URL,
        "from_talk_id": talk_id, "from_request_id": rid,
    }).status_code == 409

    # The creator can ask too, and withdraw; the partner can decline.
    second = client.post(f"/talks/{talk_id}/talk-requests", json={"goal": "Budget"}).json()
    assert client.post(
        f"/talks/{talk_id}/talk-requests/{second['id']}", json={"action": "withdraw"}
    ).json()["status"] == "withdrawn"
    third = client.post(f"/talks/{talk_id}/talk-requests", json={"goal": "Hiring"}).json()
    declined = client.post(
        f"/talks/{talk_id}/talk-requests/{third['id']}",
        json={"action": "decline", "invite_token": token, "reply": "Let's wait a week"},
    ).json()
    assert (declined["status"], declined["reply"]) == ("declined", "Let's wait a week")


# =============================================================================
# Shared files and private preparation
# =============================================================================


def _b64(data: bytes) -> str:
    import base64

    return base64.b64encode(data).decode()


def test_shared_files_and_private_preparation(client):
    talk_id = _create_talk(client)
    token = client.get(f"/talks/{talk_id}").json()["invite_token"]
    files = f"/talks/{talk_id}/files"
    chat = "Alice: can we move the launch?\nBob: only if QA signs off".encode()

    # The partner shares a chat export; the creator keeps a private note file.
    shared = client.post(files, json={
        "invite_token": token, "name": "WhatsApp Chat.txt", "content_type": "text/plain",
        "visibility": "shared", "data_base64": _b64(chat)})
    assert shared.status_code == 201, shared.text
    assert (shared.json()["kind"], shared.json()["owner_role"]) == ("text", "invitee")
    private = client.post(files, json={
        "name": "my thoughts.md", "content_type": "", "visibility": "private",
        "data_base64": _b64(b"Stay calm about the date.")})
    assert private.status_code == 201, private.text
    assert private.json()["content_type"] == "text/markdown"
    memo = client.post(files, json={
        "name": "memo.m4a", "content_type": "audio/x-m4a", "visibility": "shared",
        "data_base64": _b64(b"\x00\x00\x00\x20ftypM4A ")})
    assert (memo.status_code, memo.json()["kind"]) == (201, "audio")

    # Each person sees the shared files and only their own private ones.
    mine = client.get(files).json()
    theirs = client.get(f"{files}?invite_token={token}").json()
    assert {f["name"] for f in mine["files"]} == {"WhatsApp Chat.txt", "my thoughts.md", "memo.m4a"}
    assert {f["name"] for f in theirs["files"]} == {"WhatsApp Chat.txt", "memo.m4a"}
    assert mine["max_bytes"] == 4 * 1024 * 1024
    pid, sid = private.json()["id"], shared.json()["id"]
    assert client.get(f"{files}/{pid}/content?invite_token={token}").status_code == 404
    got = client.get(f"{files}/{sid}/content")
    assert got.status_code == 200 and got.content == chat
    assert got.headers["content-type"].startswith("text/plain")
    assert got.headers["x-content-type-options"] == "nosniff"
    assert "attachment" in got.headers["content-disposition"]

    # Only the person who added a file can remove it.
    assert client.delete(f"{files}/{sid}").status_code == 403
    assert client.delete(f"{files}/{pid}?invite_token={token}").status_code == 404

    # Wrong kinds, fakes, oversize files and strangers are refused.
    bad = {"name": "x.exe", "content_type": "application/octet-stream",
           "visibility": "shared", "data_base64": _b64(b"MZ")}
    assert client.post(files, json=bad).status_code == 415
    fake_pdf = {**bad, "name": "x.pdf", "content_type": "application/pdf"}
    assert client.post(files, json=fake_pdf).status_code == 400
    assert client.post(files, json={**fake_pdf, "data_base64": "not base64!"}).status_code == 400
    assert client.post(files, json={**bad, "visibility": "everyone"}).status_code == 422
    big = {**bad, "name": "big.txt", "content_type": "text/plain",
           "data_base64": _b64(b"a" * (4 * 1024 * 1024 + 1))}
    assert client.post(files, json=big).status_code == 413
    stranger = TestClient(client.app)
    assert stranger.get(files).status_code == 403
    assert stranger.get(f"/talks/{talk_id}/prep").status_code == 403

    # The facilitator gets shared text files only, never private ones.
    from app.diadi_prep_routes import shared_text_sources

    sources = client.portal.call(shared_text_sources, talk_id)
    assert [s["name"] for s in sources] == ["Shared file: WhatsApp Chat.txt"]
    assert sources[0]["text"] == chat.decode()

    # Private preparation notes: each person reads and writes only their own.
    prep = f"/talks/{talk_id}/prep"
    assert client.get(prep).json()["text"] == ""
    saved = client.put(prep, json={"text": "  I want us to agree a date.  "})
    assert (saved.status_code, saved.json()["text"]) == (200, "I want us to agree a date.")
    assert client.get(f"{prep}?invite_token={token}").json()["text"] == ""
    client.put(prep, json={"invite_token": token, "text": "Ask about QA."})
    assert client.get(prep).json()["text"] == "I want us to agree a date."
    assert client.get(f"{prep}?invite_token={token}").json()["text"] == "Ask about QA."
    assert client.put(prep, json={"text": "x" * 5001}).status_code == 422
    assert client.put(prep, json={"text": ""}).json()["updated_at"] is None

    # The owner removes their file; deleting the talk removes the rest.
    assert client.delete(f"{files}/{sid}?invite_token={token}").status_code == 204
    assert client.delete(f"/talks/{talk_id}").status_code in (200, 204)
    from core.database import list_talk_files

    assert client.portal.call(list_talk_files, talk_id) == []


def _add_private_file(browser, talk_id, name, **extra):
    added = browser.post(f"/talks/{talk_id}/files", json={
        "name": name, "content_type": "text/plain", "visibility": "private",
        "data_base64": _b64(b"I might leave."), **extra})
    assert added.status_code == 201, added.text
    return added.json()["id"]


def _file_names(browser, talk_id, query=""):
    return {f["name"] for f in browser.get(f"/talks/{talk_id}/files{query}").json()["files"]}


def test_the_invite_link_does_not_open_the_partners_private_prep(client):
    talk_id = _create_talk(client)
    token = client.get(f"/talks/{talk_id}").json()["invite_token"]
    link = f"?invite_token={token}"
    prep, files = f"/talks/{talk_id}/prep", f"/talks/{talk_id}/files"
    partner = TestClient(client.app)
    partner.put(prep, json={"invite_token": token, "text": "I might leave."})
    file_id = _add_private_file(partner, talk_id, "mine.txt", invite_token=token)

    # The creator made the link, so they hold it; someone else may have been
    # sent it. Neither can read, list, open or remove what the partner wrote.
    for other in (client, TestClient(client.app)):
        assert other.get(prep + link).json()["text"] == ""
        assert _file_names(other, talk_id, link) == set()
        assert other.get(f"{files}/{file_id}/content{link}").status_code == 404
        assert other.delete(f"{files}/{file_id}{link}").status_code == 404
        # Writing through the link doesn't replace it either.
        other.put(prep, json={"invite_token": token, "text": "Not the partner"})
        other.put(prep, json={"invite_token": token, "text": ""})

    # The partner still has it all in their own browser.
    assert partner.get(prep + link).json()["text"] == "I might leave."
    assert partner.get(f"{files}/{file_id}/content{link}").content == b"I might leave."
    assert partner.delete(f"{files}/{file_id}{link}").status_code == 204


def test_private_prep_follows_the_partner_who_signs_in(client, many_links):
    talk_id = _create_talk(client)
    token = client.get(f"/talks/{talk_id}").json()["invite_token"]
    link = f"?invite_token={token}"
    prep = f"/talks/{talk_id}/prep"
    phone, laptop = TestClient(client.app), TestClient(client.app)
    phone.put(prep, json={"invite_token": token, "text": "From my phone"})
    _add_private_file(phone, talk_id, "phone.txt", invite_token=token)
    laptop.put(prep, json={"invite_token": token, "text": "From my laptop"})

    _sign_in(phone, "bob@example.com")
    assert phone.get(prep + link).json()["text"] == "From my phone"
    # Signing in on a second device that has its own note loses neither.
    _sign_in(laptop, "bob@example.com")
    for device in (phone, laptop):
        assert device.get(prep + link).json()["text"] == "From my phone\n\nFrom my laptop"
        assert _file_names(device, talk_id, link) == {"phone.txt"}
    assert client.get(prep + link).json()["text"] == ""

    # Signed out, that browser is like anyone else with the link.
    phone.post("/auth/sign-out")
    assert phone.get(prep + link).json()["text"] == ""

    # Deleting the account deletes it, rather than leaving it unreachable.
    from core.database import get_db

    async def stored():
        notes = await get_db().execute_fetchall("SELECT 1 FROM private_notes")
        kept = await get_db().execute_fetchall("SELECT 1 FROM talk_files")
        return len(list(notes)), len(list(kept))

    assert client.portal.call(stored) == (1, 1)
    assert laptop.delete("/auth/me").status_code == 204
    assert client.portal.call(stored) == (0, 0)


def test_a_sign_in_link_someone_sends_you_does_not_take_your_private_prep(client, many_links):
    from urllib.parse import parse_qs, urlparse

    talk_id = _create_talk(client)
    token = client.get(f"/talks/{talk_id}").json()["invite_token"]
    prep = f"/talks/{talk_id}/prep"
    partner, attacker = TestClient(client.app), TestClient(client.app)
    partner.put(prep, json={"invite_token": token, "text": "I might leave."})
    asked = attacker.post("/auth/sign-in", json={"email": "attacker@example.com"}).json()
    sent = parse_qs(urlparse(asked["dev_link"]).query)["token"][0]
    assert partner.post("/auth/verify", json={"token": sent}).status_code == 200

    _sign_in(attacker, "attacker@example.com")
    assert attacker.get(f"{prep}?invite_token={token}").json()["text"] == ""


def test_private_prep_from_before_it_had_an_author_is_kept_but_not_shown_to_link_holders(
    tmp_path, monkeypatch
):
    import asyncio
    import sqlite3

    from core import database

    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(
        """
        CREATE TABLE user_sessions (id TEXT PRIMARY KEY, created_at TEXT, last_seen_at TEXT);
        CREATE TABLE talks (id TEXT PRIMARY KEY, owner_session_id TEXT, data TEXT,
            created_at TEXT, updated_at TEXT);
        CREATE TABLE talk_files (id TEXT PRIMARY KEY, talk_id TEXT, owner_role TEXT,
            visibility TEXT, name TEXT, content_type TEXT, kind TEXT, size INTEGER,
            data BLOB, created_at TEXT);
        CREATE TABLE talk_prep_notes (talk_id TEXT, role TEXT, text TEXT, updated_at TEXT,
            PRIMARY KEY (talk_id, role));
        INSERT INTO talks VALUES ('kept', 's', '{"invitee_account_id": "a_bob"}', '', '');
        INSERT INTO talks VALUES ('link', 's', '{"invitee_account_id": null}', '', '');
        INSERT INTO talk_prep_notes VALUES ('kept', 'creator', 'c1', ''), ('kept', 'invitee', 'i1', ''),
            ('link', 'creator', 'c2', ''), ('link', 'invitee', 'i2', '');
        INSERT INTO talk_files VALUES
            ('f1', 'kept', 'invitee', 'private', 'n', 't', 'text', 1, 'x', ''),
            ('f2', 'link', 'invitee', 'private', 'n', 't', 'text', 1, 'x', ''),
            ('f3', 'link', 'creator', 'private', 'n', 't', 'text', 1, 'x', ''),
            ('f4', 'link', 'invitee', 'shared', 'n', 't', 'text', 1, 'x', '');
        """
    )
    old.close()
    monkeypatch.setattr(database, "DB_PATH", str(path))

    async def upgrade_twice():
        for _ in range(2):  # a second start changes nothing
            await database.init_db()
            try:
                db = database.get_db()
                notes = await db.execute_fetchall(
                    "SELECT talk_id, author, text FROM private_notes"
                )
                files = await db.execute_fetchall("SELECT id, author FROM talk_files")
            finally:
                await database.close_db()
        return {tuple(row) for row in notes}, {tuple(row) for row in files}

    notes, files = asyncio.run(upgrade_twice())
    assert notes == {
        ("kept", "creator", "c1"), ("kept", "account:a_bob", "i1"),
        ("link", "creator", "c2"), ("link", "invitee", "i2"),
    }
    assert files == {("f1", "account:a_bob"), ("f2", "invitee"), ("f3", "creator"), ("f4", None)}


def test_anonymous_mode_and_live_analysis_switches(client):
    from core.intervention_engine import InterventionEngine
    from core.talk_store import (
        display_names,
        get_balance_snapshot,
        get_talk,
        record_speaker_durations,
        start_balance_tracker,
        tone_label,
    )

    talk_id = _create_talk(client, facilitator={
        "anonymous_mode": True, "sentiment_analysis": True,
        "tension_alerts": False, "dialogue_equity": True})
    talk = get_talk(talk_id)
    assert talk.facilitator.anonymous_mode is True
    names = display_names(talk)
    assert sorted(names.values()) == ["Person A", "Person B"]
    assert "Bob" not in names.values()

    # The balance view uses the same names and carries each person's time.
    start_balance_tracker(talk)
    record_speaker_durations(talk_id, {"0": 90_000, "1": 30_000})
    snapshot = get_balance_snapshot(talk_id)
    assert {snapshot["participantA"]["name"], snapshot["participantB"]["name"]} == {
        "Person A", "Person B"}
    assert sorted([snapshot["participantA"]["seconds"], snapshot["participantB"]["seconds"]]) == [30, 90]

    # Defaults: names shown, all live analysis on.
    plain = get_talk(_create_talk(client))
    assert "Bob" in display_names(plain).values()
    assert (plain.facilitator.sentiment_analysis, plain.facilitator.tension_alerts,
            plain.facilitator.dialogue_equity, plain.facilitator.anonymous_mode) == (
        True, True, True, False)

    assert [tone_label(x) for x in (0.1, 0.5, 0.9)] == ["calm", "warming", "tense"]

    # Switched-off alerts never fire, however tense or lopsided the talk.
    from datetime import datetime, timedelta

    engine = InterventionEngine(
        talk_id="t", talk_start=datetime.utcnow() - timedelta(minutes=5),
        talk_duration_minutes=60,
        facilitator_config={"tension_alerts": False, "dialogue_equity": False},
    )
    lopsided = {"participantA": {"id": "a", "percentage": 90},
                "participantB": {"id": "b", "percentage": 10},
                "quiet_speaker": "b", "dominant_speaker": "a"}
    for _ in range(3):
        engine.tension_start = datetime.utcnow() - timedelta(minutes=5)
        assert engine.evaluate("severe_imbalance", lopsided, tension_score=0.95) is None
