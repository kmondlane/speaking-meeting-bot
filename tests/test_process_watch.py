"""A bot whose Pipecat child dies on its own is taken out of the meeting.

Found in local testing: when the facilitator process crashed mid-call, the
meeting bot stayed in the call, silent and still billed, and the Diadi talk
kept showing "in progress". The watcher started with every child now takes the
bot out of the meeting, forgets it and ends its talk. A child that exits
because the bot was ended on purpose is left alone.
"""

import asyncio
import os
import subprocess
import sys
import unittest
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from core import lifecycle
from core.connection import BOT_CREDENTIALS, MEETING_DETAILS, PIPECAT_PROCESSES, registry
from core.lifecycle import STOPPING_BOTS, shutdown_bot, watch_bot_process
from core.router import router as message_router


def crashing_child(code: int = 3, after_secs: float = 0.0) -> subprocess.Popen:
    """A real child process that exits with ``code``, as a crashed bot does."""
    return subprocess.Popen(
        [sys.executable, "-c", f"import sys, time; time.sleep({after_secs}); sys.exit({code})"]
    )


class FakeSocket:
    async def close(self, code=1000, reason=""):
        pass


def register_bot(client_id: str, bot_id: str, process, talk_id: str | None = None) -> None:
    persona = {"name": "Vibe", "prompt": "You are Vibe."}
    if talk_id:
        persona["diadi_talk_id"] = talk_id
    MEETING_DETAILS[client_id] = (
        "https://meet.google.com/abc-defg-hij", "Vibe", bot_id, False, "16khz", persona, []
    )
    BOT_CREDENTIALS[client_id] = {"llm_api_key": "sk-test"}
    PIPECAT_PROCESSES[client_id] = process
    registry.pipecat_connections[client_id] = FakeSocket()
    registry.active_connections[client_id] = FakeSocket()


class UnexpectedExitTest(unittest.TestCase):
    def setUp(self):
        self.client_id, self.bot_id = str(uuid.uuid4()), str(uuid.uuid4())
        self.leave = patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True)
        self.end_talk = patch("core.talk_store.schedule_talk_end_after_call_ended")
        self.mock_leave = self.leave.start()
        self.mock_end_talk = self.end_talk.start()

    def tearDown(self):
        self.leave.stop()
        self.end_talk.stop()
        message_router.closing_clients.clear()
        STOPPING_BOTS.discard(self.client_id)
        for table in (
            MEETING_DETAILS,
            BOT_CREDENTIALS,
            PIPECAT_PROCESSES,
            registry.pipecat_connections,
            registry.active_connections,
        ):
            table.pop(self.client_id, None)

    def _watch(self, process) -> None:
        asyncio.run(watch_bot_process(self.client_id, process, poll_secs=0.05))

    def test_crashed_child_takes_the_bot_out_of_the_meeting(self):
        process = crashing_child(code=3)
        register_bot(self.client_id, self.bot_id, process)
        with patch.dict("os.environ", {"MEETING_BAAS_API_KEY": "server-key"}):
            self._watch(process)
        self.mock_leave.assert_called_once_with(self.bot_id, "server-key")
        self.assertNotIn(self.client_id, MEETING_DETAILS)
        self.assertNotIn(self.client_id, PIPECAT_PROCESSES)
        self.assertNotIn(self.client_id, BOT_CREDENTIALS)
        self.assertNotIn(self.client_id, registry.pipecat_connections)
        self.assertNotIn(self.client_id, registry.active_connections)
        self.mock_end_talk.assert_not_called()  # not a Diadi talk

    def test_crashed_child_ends_its_diadi_talk(self):
        talk_id = str(uuid.uuid4())
        process = crashing_child(code=1)
        register_bot(self.client_id, self.bot_id, process, talk_id=talk_id)
        with patch.dict("os.environ", {"MEETING_BAAS_API_KEY": "server-key"}):
            self._watch(process)
        self.mock_end_talk.assert_called_once()
        self.assertEqual(self.mock_end_talk.call_args.args[0], talk_id)
        self.assertIn("exited with code 1", self.mock_end_talk.call_args.args[1])

    def test_without_a_server_key_the_bot_is_still_forgotten(self):
        process = crashing_child()
        register_bot(self.client_id, self.bot_id, process)
        with patch.dict("os.environ", {"MEETING_BAAS_API_KEY": ""}):
            self._watch(process)
        self.mock_leave.assert_not_called()
        self.assertNotIn(self.client_id, MEETING_DETAILS)

    def test_child_ended_by_shutdown_is_left_alone(self):
        process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        register_bot(self.client_id, self.bot_id, process)

        async def run():
            watcher = asyncio.create_task(
                watch_bot_process(self.client_id, process, poll_secs=0.05)
            )
            await shutdown_bot(self.client_id, reason="test", exit_grace_secs=0.1)
            await asyncio.wait_for(watcher, 5)

        with patch.dict("os.environ", {"MEETING_BAAS_API_KEY": "server-key"}):
            asyncio.run(run())
        self.assertIsNotNone(process.poll())
        self.mock_leave.assert_not_called()
        self.mock_end_talk.assert_not_called()

    def test_child_exiting_while_its_bot_is_being_stopped_is_left_alone(self):
        process = crashing_child()
        register_bot(self.client_id, self.bot_id, process)
        STOPPING_BOTS.add(self.client_id)
        self._watch(process)
        self.mock_leave.assert_not_called()
        self.assertIn(self.client_id, MEETING_DETAILS)

    def test_replaced_child_is_left_alone(self):
        old = crashing_child()
        register_bot(self.client_id, self.bot_id, old)
        PIPECAT_PROCESSES[self.client_id] = MagicMock()  # a respawned child
        self._watch(old)
        self.mock_leave.assert_not_called()
        self.assertIn(self.client_id, MEETING_DETAILS)

    def test_stand_in_process_is_not_watched(self):
        stand_in = MagicMock(pid=0)  # what the browser tests spawn
        register_bot(self.client_id, self.bot_id, stand_in)
        self._watch(stand_in)
        self.mock_leave.assert_not_called()
        self.assertIn(self.client_id, MEETING_DETAILS)

        async def track():
            lifecycle.track_bot_process(self.client_id, stand_in)
            return self.client_id in lifecycle.WATCH_TASKS

        self.assertFalse(asyncio.run(track()))
        self.assertIs(PIPECAT_PROCESSES[self.client_id], stand_in)


class ChildEnvTest(unittest.TestCase):
    """Found with the smoke test: run as ``python scripts/meetingbaas.py``
    outside Docker, the child could not import the repo's own packages."""

    def test_repo_root_is_put_on_the_path(self):
        from core.process import REPO_ROOT, child_env

        env = child_env({"PYTHONPATH": "/somewhere/else"})
        self.assertEqual(env["PYTHONPATH"].split(os.pathsep), [REPO_ROOT, "/somewhere/else"])

    def test_repo_root_is_not_added_twice(self):
        from core.process import REPO_ROOT, child_env

        env = child_env({"PYTHONPATH": REPO_ROOT})
        self.assertEqual(env["PYTHONPATH"], REPO_ROOT)


# --- A Diadi talk, through the API ------------------------------------------


@pytest_asyncio.fixture
async def diadi_db(tmp_path, monkeypatch):
    from core import database

    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "diadi-test.db"))
    await database.init_db()
    yield
    await database.close_db()


@pytest_asyncio.fixture
async def client(diadi_db, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai-key")
    monkeypatch.setenv("MEETING_BAAS_API_KEY", "test-api-key")
    monkeypatch.setattr(lifecycle, "WATCH_POLL_SECS", 0.05)
    with patch("config.validation.run_startup_validation"), patch(
        "app.routes._poll_bot_admission", new=AsyncMock()
    ):
        from app.main import create_app

        transport = ASGITransport(app=create_app())
        async with AsyncClient(transport=transport, base_url="http://test") as c:
            yield c


HEADERS = {"x-meeting-baas-api-key": "test-api-key"}


async def ready_talk(client) -> str:
    created = (
        await client.post(
            "/talks",
            json={
                "partner_name": "Test Partner",
                "relationship_context": "Test pair",
                "goal": "Check a facilitator crash ends the talk",
                "facilitator": {"persona": "neutral_mediator"},
                "duration_minutes": 30,
                "platform": "zoom",
                "meeting_url": "https://zoom.us/j/123456789",
            },
            headers=HEADERS,
        )
    ).json()
    await client.post(
        f"/talks/{created['id']}/consent",
        json={
            "invite_token": created["invite_token"],
            "invitee_name": "Partner Name",
            "consented": True,
            "recording_agreed": True, "agreed_to": "transcript:30:2",
        },
        headers=HEADERS,
    )
    await client.post(
        f"/talks/{created['id']}/recording-agreement", json={"agreed": True, "agreed_to": "transcript:30:2"}, headers=HEADERS
    )
    return created["id"]


async def wait_for_status(client, talk_id: str, wanted: str, timeout: float = 10.0) -> str:
    status = ""
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        status = (await client.get(f"/talks/{talk_id}", headers=HEADERS)).json()["status"]
        if status == wanted:
            break
        await asyncio.sleep(0.1)
    return status


@pytest.mark.asyncio
async def test_facilitator_crash_ends_the_talk_and_removes_the_bot(client):
    talk_id = await ready_talk(client)
    with patch("app.routes.create_meeting_bot", return_value="crash-bot"), patch(
        "app.routes.start_pipecat_process", side_effect=lambda **_: crashing_child(3, 0.5)
    ), patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True) as leave:
        started = await client.post(
            f"/talks/{talk_id}/start",
            json={"meeting_url": "https://zoom.us/j/123456789"},
            headers=HEADERS,
        )
        assert started.status_code == 200, started.text
        assert started.json()["status"] == "in_progress"

        assert await wait_for_status(client, talk_id, "ended") == "ended"
        leave.assert_called_once_with("crash-bot", "test-api-key")


@pytest.mark.asyncio
async def test_a_running_facilitator_keeps_the_talk_going(client):
    talk_id = await ready_talk(client)
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        with patch("app.routes.create_meeting_bot", return_value="live-bot"), patch(
            "app.routes.start_pipecat_process", return_value=child
        ), patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True) as leave:
            await client.post(
                f"/talks/{talk_id}/start",
                json={"meeting_url": "https://zoom.us/j/123456789"},
                headers=HEADERS,
            )
            await asyncio.sleep(0.5)
            status = (await client.get(f"/talks/{talk_id}", headers=HEADERS)).json()["status"]
            assert status == "in_progress"

            # Ending it on purpose stops the child without a second removal.
            ended = await client.post(f"/talks/{talk_id}/end", headers=HEADERS)
            assert ended.json()["status"] == "ended"
            await asyncio.sleep(0.3)
            assert leave.call_count == 1  # the end itself, not the watcher
    finally:
        if child.poll() is None:
            child.kill()
