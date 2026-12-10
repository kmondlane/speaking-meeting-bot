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
    signal.alarm(60)
    yield
    signal.alarm(0)
    signal.signal(signal.SIGALRM, previous)


@pytest.fixture
def client(tmp_path, monkeypatch):
    from core import database

    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "diadi-flow.db"))
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai-key")
    monkeypatch.setenv("MEETING_BAAS_API_KEY", "test-api-key")

    with patch("config.validation.run_startup_validation"), patch(
        "core.process.start_pipecat_warmup"
    ), patch("app.main.start_admin_server_from_env"), patch(
        "app.main.replay_loop", new=AsyncMock()
    ), patch("app.routes._poll_bot_admission", new=AsyncMock()):
        from app.main import create_app

        with TestClient(create_app()) as test_client:
            yield test_client


def _wire_text(payload: dict) -> bytes:
    """A protobuf text frame, as the bot's DiadiProtobufSerializer sends it."""
    from protobufs import frames_pb2

    frame = frames_pb2.Frame()
    frame.text.text = json.dumps(payload)
    return frame.SerializeToString()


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
            "skip_consent": True,
        },
    )
    assert created.status_code == 201, created.text
    talk_id = created.json()["id"]

    started = client.post(f"/talks/{talk_id}/start", json={"meeting_url": MEETING_URL})
    assert started.status_code == 200, started.text
    client_id = started.json()["client_id"]
    assert started.json()["status"] == "in_progress"

    # The bot was launched through upstream's /bots path, marked as a Diadi bot.
    assert create_bot.called and start_process.called
    assert start_process.call_args.kwargs["persona_data"]["diadi_talk_id"] == talk_id

    with client.websocket_connect(f"/talks/{talk_id}/events") as feed:
        state = feed.receive_json()
        assert state["type"] == "session_state"
        assert state["data"]["status"] == "in_progress"

        with client.websocket_connect(f"/pipecat/{client_id}") as bot:
            # Bot -> server: a generic event is relayed to the frontend feed.
            bot.send_bytes(
                _wire_text(
                    {"type": "ai_status", "data": {"status": "speaking"}, "session_id": talk_id}
                )
            )
            relayed = _receive_until(feed, "ai_status")
            assert relayed["data"] == {"status": "speaking"}

            # Bot -> server: diarized talk time lands in the balance tracker.
            bot.send_bytes(
                _wire_text(
                    {
                        "type": "speaker_durations",
                        "data": {"durations_ms": {"0": 4000, "1": 1000}},
                        "session_id": talk_id,
                    }
                )
            )
            # A second event as a barrier: once it is relayed, the first was handled.
            bot.send_bytes(
                _wire_text({"type": "ai_status", "data": {"status": "listening"}})
            )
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

    _bot_pauses_on(control_bytes)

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


def _bot_pauses_on(control_bytes: bytes) -> None:
    """Feed the server's control frame through the bot's own deserializer and
    processors, and check the facilitator goes quiet."""
    import asyncio

    from pipecat.frames.frames import LLMTextFrame
    from pipecat.processors.frame_processor import FrameDirection
    from scripts.diadi_pipeline import (
        DiadiProtobufSerializer,
        build_diadi_processors,
    )

    async def run():
        before_stt, _, before_tts = build_diadi_processors(MagicMock(), "talk")
        control, gate = before_stt[0], before_tts[0]
        control.push_frame = AsyncMock()
        gate.push_frame = AsyncMock()

        frame = await DiadiProtobufSerializer().deserialize(control_bytes)
        await control.process_frame(frame, FrameDirection.DOWNSTREAM)
        await gate.process_frame(LLMTextFrame("Bob, your turn."), FrameDirection.DOWNSTREAM)
        return control.push_frame, gate.push_frame

    control_push, gate_push = asyncio.run(run())
    control_push.assert_not_awaited()  # the control message stops in the bot
    gate_push.assert_not_awaited()  # and the facilitator's words are held back
