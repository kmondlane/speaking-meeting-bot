"""Integration tests for Diadi talk lifecycle.

Tests the complete flow:
1. Talk creation -> Invite -> Consent -> Start -> Pause/Resume -> End -> Summary
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from config.cartesia_voices import CHOICES, FALLBACK_VOICE_IDS, USUAL

# We need to patch external dependencies before importing the app
with patch.dict(
    "os.environ",
    {
        "MEETING_BAAS_API_KEY": "test-api-key",
        "OPENAI_API_KEY": "test-openai-key",
        "CARTESIA_API_KEY": "test-cartesia-key",
        "DEEPGRAM_API_KEY": "test-deepgram-key",
    },
):
    # Mock external API calls
    import sys
    import os

    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest_asyncio.fixture(autouse=True)
async def diadi_db(tmp_path, monkeypatch):
    """Talk storage on a throwaway SQLite file; the app's startup hook that
    opens it does not run under these tests."""
    from core import database

    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "diadi-test.db"))
    await database.init_db()
    yield
    await database.close_db()


@pytest.fixture(autouse=True)
def bot_launch_offline(monkeypatch):
    """Starting a talk goes through app.routes.launch_bot: give it a server LLM
    key and keep its admission poller off the network."""
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai-key")
    monkeypatch.setenv("MEETING_BAAS_API_KEY", "test-api-key")
    with patch("app.routes._poll_bot_admission", new=AsyncMock()):
        yield


# Test API key for authentication
TEST_API_KEY = "test-api-key"
HEADERS = {"x-meeting-baas-api-key": TEST_API_KEY}


class TestTalkCRUD:
    """Tests for talk CRUD operations."""

    @pytest_asyncio.fixture
    async def client(self):
        """Create test client with mocked dependencies."""
        # Import with mocked validation
        with patch("config.validation.run_startup_validation"):
            from app.main import create_app

            app = create_app()

            transport = ASGITransport(app=app)
            async with AsyncClient(
                transport=transport, base_url="http://test"
            ) as client:
                yield client

    @pytest.mark.asyncio
    async def test_create_talk(self, client):
        """Test creating a new talk."""
        request_data = {
            "partner_name": "Test Partner",
            "goal": "Discuss project timeline and deliverables",
            "relationship_context": "Team members working on the same project",
            "facilitator": {
                "persona": "neutral_mediator",
                "interrupt_authority": True,
                "direct_inquiry": True,
                "silence_detection": True,
            },
            "duration_minutes": 30,
            "platform": "diadi",
        }

        response = await client.post("/talks", json=request_data, headers=HEADERS)

        assert response.status_code == 201
        data = response.json()
        assert "id" in data
        assert data["status"] == "pending_consent"
        assert "invite_link" in data
        assert "invite_token" in data

    @pytest.mark.asyncio
    async def test_create_talk_missing_required_fields(self, client):
        """Test creating talk without required fields."""
        request_data = {
            "partner_name": "Test Partner",
            "relationship_context": "Test pair",
            # Missing goal
        }

        response = await client.post("/talks", json=request_data, headers=HEADERS)

        assert response.status_code == 422  # Validation error

    @pytest.mark.asyncio
    async def test_create_talk_requires_meeting_url_for_external(self, client):
        """Test meeting URL requirement for external platforms."""
        request_data = {
            "partner_name": "Test Partner",
            "goal": "Discuss next steps",
            "relationship_context": "Colleagues preparing a launch",
            "facilitator": {"persona": "neutral_mediator"},
            "duration_minutes": 30,
            "platform": "meet",
        }

        response = await client.post("/talks", json=request_data, headers=HEADERS)

        assert response.status_code == 400
        assert "Meeting URL is required" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_a_name_and_a_meeting_are_enough(self, client):
        """What the setup screen sends untouched, and the links it leads to."""
        meeting = "https://meet.google.com/abc-defg-hij"
        made = await client.post(
            "/talks",
            json={
                "partner_name": "Test Partner",
                "goal": "Talk things through together",
                "relationship_context": "",
                "facilitator": {"persona": "neutral_mediator", "activity": "lead"},
                "duration_minutes": 30,
                "platform": "meet",
                "meeting_url": meeting,
            },
            headers=HEADERS,
        )
        assert made.status_code == 201, made.text
        token = made.json()["invite_token"]

        # Call prep builds the invite link from this token: it is the call's own.
        prep = (await client.get(f"/talks/{made.json()['id']}")).json()
        assert (prep["invite_token"], prep["meeting_url"]) == (token, meeting)
        client.cookies.clear()
        invited = await client.get(f"/talks/invite/{token}")
        assert invited.status_code == 200, invited.text
        assert invited.json()["meeting_url"] == meeting

    @pytest.mark.asyncio
    async def test_create_talk_rejects_invalid_meet_url(self, client):
        """Test Meet URL validation on talk creation."""
        request_data = {
            "partner_name": "Test Partner",
            "goal": "Discuss next steps",
            "relationship_context": "Colleagues preparing a launch",
            "facilitator": {"persona": "neutral_mediator"},
            "duration_minutes": 30,
            "platform": "meet",
            "meeting_url": "https://example.com/invalid",
        }

        response = await client.post("/talks", json=request_data, headers=HEADERS)

        assert response.status_code == 400
        assert "Google Meet" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_list_talks(self, client):
        """Test listing all talks."""
        # Create a talk first
        create_response = await client.post(
            "/talks",
            json={
                "partner_name": "Test Partner",
                "relationship_context": "Test pair",
                "goal": "Test goal",
                "facilitator": {"persona": "neutral_mediator"},
                "duration_minutes": 30,
                "platform": "diadi",
            },
            headers=HEADERS,
        )
        assert create_response.status_code == 201

        # List talks
        response = await client.get("/talks", headers=HEADERS)

        assert response.status_code == 200
        data = response.json()
        assert "talks" in data
        assert "total" in data
        assert "hasMore" in data
        assert len(data["talks"]) >= 1

    @pytest.mark.asyncio
    async def test_list_talks_with_status_filter(self, client):
        """Test listing talks with status filter."""
        response = await client.get(
            "/talks?status_filter=pending_consent",
            headers=HEADERS,
        )

        assert response.status_code == 200
        data = response.json()
        # All returned talks should have pending_consent status
        for talk in data["talks"]:
            assert talk["status"] == "pending_consent"

    @pytest.mark.asyncio
    async def test_get_talk_by_id(self, client):
        """Test getting a talk by ID."""
        # Create a talk first
        create_response = await client.post(
            "/talks",
            json={
                "partner_name": "Test Partner",
                "relationship_context": "Test pair",
                "goal": "Test goal",
                "facilitator": {"persona": "neutral_mediator"},
                "duration_minutes": 30,
                "platform": "diadi",
            },
            headers=HEADERS,
        )
        talk_id = create_response.json()["id"]

        # Get talk by ID
        response = await client.get(f"/talks/{talk_id}", headers=HEADERS)

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == talk_id
        assert data["goal"] == "Test goal"

    @pytest.mark.asyncio
    async def test_get_talk_not_found(self, client):
        """Test getting a non-existent talk."""
        response = await client.get("/talks/non-existent-id", headers=HEADERS)

        assert response.status_code == 404


class TestInviteAndConsent:
    """Tests for invite token lookup and consent flow."""

    @pytest_asyncio.fixture
    async def client(self):
        """Create test client with mocked dependencies."""
        with patch("config.validation.run_startup_validation"):
            from app.main import create_app

            app = create_app()

            transport = ASGITransport(app=app)
            async with AsyncClient(
                transport=transport, base_url="http://test"
            ) as client:
                yield client

    @pytest.mark.asyncio
    async def test_get_talk_by_invite_token(self, client):
        """Test looking up talk by invite token."""
        # Create a talk
        create_response = await client.post(
            "/talks",
            json={
                "partner_name": "Test Partner",
                "relationship_context": "Test pair",
                "goal": "Test goal",
                "facilitator": {"persona": "neutral_mediator"},
                "duration_minutes": 30,
                "platform": "diadi",
            },
            headers=HEADERS,
        )
        invite_token = create_response.json()["invite_token"]

        # Look up by invite token
        response = await client.get(f"/talks/invite/{invite_token}", headers=HEADERS)

        assert response.status_code == 200
        data = response.json()
        assert data["invite_token"] == invite_token

    @pytest.mark.asyncio
    async def test_get_talk_by_invalid_invite_token(self, client):
        """Test looking up talk with invalid invite token."""
        response = await client.get("/talks/invite/invalid-token", headers=HEADERS)

        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_record_consent_accept(self, client):
        """Test recording partner consent (accept)."""
        # Create a talk
        create_response = await client.post(
            "/talks",
            json={
                "partner_name": "Test Partner",
                "relationship_context": "Test pair",
                "goal": "Test goal",
                "facilitator": {"persona": "neutral_mediator"},
                "duration_minutes": 30,
                "platform": "diadi",
            },
            headers=HEADERS,
        )
        data = create_response.json()
        talk_id = data["id"]
        invite_token = data["invite_token"]

        # Record consent
        consent_response = await client.post(
            f"/talks/{talk_id}/consent",
            json={
                "invite_token": invite_token,
                "invitee_name": "Partner Name",
                "consented": True,
                "recording_agreed": True, "agreed_to": "transcript:30:2",
            },
            headers=HEADERS,
        )

        assert consent_response.status_code == 200
        consent_data = consent_response.json()
        assert consent_data["status"] == "ready"  # Both parties consented
        assert len(consent_data["participants"]) == 2

    @pytest.mark.asyncio
    async def test_record_consent_decline(self, client):
        """Test recording partner consent (decline)."""
        # Create a talk
        create_response = await client.post(
            "/talks",
            json={
                "partner_name": "Test Partner",
                "relationship_context": "Test pair",
                "goal": "Test goal",
                "facilitator": {"persona": "neutral_mediator"},
                "duration_minutes": 30,
                "platform": "diadi",
            },
            headers=HEADERS,
        )
        data = create_response.json()
        talk_id = data["id"]
        invite_token = data["invite_token"]

        # Decline consent
        consent_response = await client.post(
            f"/talks/{talk_id}/consent",
            json={
                "invite_token": invite_token,
                "invitee_name": "Partner Name",
                "consented": False,
            },
            headers=HEADERS,
        )

        assert consent_response.status_code == 200
        consent_data = consent_response.json()
        assert consent_data["status"] == "archived"

    @pytest.mark.asyncio
    async def test_record_consent_invalid_token(self, client):
        """Test recording consent with invalid invite token."""
        # Create a talk
        create_response = await client.post(
            "/talks",
            json={
                "partner_name": "Test Partner",
                "relationship_context": "Test pair",
                "goal": "Test goal",
                "facilitator": {"persona": "neutral_mediator"},
                "duration_minutes": 30,
                "platform": "diadi",
            },
            headers=HEADERS,
        )
        talk_id = create_response.json()["id"]

        # Try consent with wrong token
        consent_response = await client.post(
            f"/talks/{talk_id}/consent",
            json={
                "invite_token": "wrong-token",
                "invitee_name": "Partner Name",
                "consented": True,
                "recording_agreed": True, "agreed_to": "transcript:30:2",
            },
            headers=HEADERS,
        )

        assert consent_response.status_code == 400


class TestTalkLifecycle:
    """Tests for talk start, pause, resume, and end."""

    @pytest_asyncio.fixture
    async def client(self):
        """Create test client with mocked dependencies."""
        with patch("config.validation.run_startup_validation"):
            from app.main import create_app

            app = create_app()

            transport = ASGITransport(app=app)
            async with AsyncClient(
                transport=transport, base_url="http://test"
            ) as client:
                yield client

    @pytest_asyncio.fixture
    async def ready_talk(self, client):
        """Create a talk in 'ready' status (both parties consented)."""
        # Create talk
        create_response = await client.post(
            "/talks",
            json={
                "partner_name": "Test Partner",
                "relationship_context": "Test pair",
                "goal": "Test goal for lifecycle testing",
                "facilitator": {"persona": "neutral_mediator"},
                "duration_minutes": 30,
                "platform": "zoom",
                "meeting_url": "https://zoom.us/j/123456789",
            },
            headers=HEADERS,
        )
        data = create_response.json()

        # Record consent to make it ready
        await client.post(
            f"/talks/{data['id']}/consent",
            json={
                "invite_token": data["invite_token"],
                "invitee_name": "Partner Name",
                "consented": True,
                "recording_agreed": True, "agreed_to": "transcript:30:2",
            },
            headers=HEADERS,
        )
        await client.post(
            f"/talks/{data['id']}/recording-agreement", json={"agreed": True, "agreed_to": "transcript:30:2"}, headers=HEADERS
        )

        return data["id"]

    @pytest.mark.asyncio
    @patch("app.routes.create_meeting_bot")
    @patch("app.routes.start_pipecat_process")
    async def test_start_talk(
        self, mock_pipecat, mock_meetingbaas, client, ready_talk
    ):
        """Test starting a talk."""
        # Mock MeetingBaas bot creation
        mock_meetingbaas.return_value = "mock-bot-id"
        mock_pipecat.return_value = MagicMock()

        response = await client.post(
            f"/talks/{ready_talk}/start",
            json={"meeting_url": "https://zoom.us/j/123456789"},
            headers=HEADERS,
        )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "in_progress"
        # The bot's ids would let a caller join its audio socket.
        assert "bot_id" not in data
        assert "client_id" not in data
        assert "event_url" in data
        # Only whoever made the bot may delete its recording.
        from core.database import get_db
        from core.diadi_env import deployment

        cursor = await get_db().execute("SELECT bot_id, made_by FROM bots_made")
        assert [tuple(r) for r in await cursor.fetchall()] == [
            ("mock-bot-id", deployment())
        ]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "persona, chosen, gone, spoken",
        [
            ("deep_empath", "ronan", (), CHOICES["ronan"]),
            # Nobody chose: each facilitator keeps its own.
            ("neutral_mediator", None, (), CHOICES["jacqueline"]),
            ("deep_empath", None, (), USUAL["deep_empath"]),
            # Cartesia retired the one they chose.
            ("deep_empath", "ronan", (CHOICES["ronan"],), FALLBACK_VOICE_IDS[0]),
        ],
    )
    async def test_the_chosen_voice_is_saved_and_spoken(
        self, client, monkeypatch, persona, chosen, gone, spoken
    ):
        monkeypatch.setenv("CARTESIA_API_KEY", "ct-key")
        monkeypatch.delenv("CARTESIA_VOICE_ID", raising=False)

        async def exists(voice_id, api_key):
            return voice_id not in gone

        config = {"persona": persona, **({"voice": chosen} if chosen else {})}
        created = await client.post(
            "/talks",
            json={
                "partner_name": "Bob",
                "relationship_context": "Co-founders",
                "goal": "Agree on the launch date",
                "facilitator": config,
                "platform": "meet",
                "meeting_url": "https://meet.google.com/abc-defg-hij",
                "skip_consent": True,
            },
            headers=HEADERS,
        )
        assert created.status_code == 201, created.text
        talk_id = created.json()["id"]
        saved = (await client.get(f"/talks/{talk_id}", headers=HEADERS)).json()
        assert saved["facilitator"]["voice"] == chosen

        with (
            patch("config.cartesia_voices.voice_exists", new=exists),
            patch("app.routes.create_meeting_bot", return_value="mock-bot-id"),
            patch("app.routes.start_pipecat_process") as start,
        ):
            started = await client.post(
                f"/talks/{talk_id}/start",
                json={"meeting_url": "https://meet.google.com/abc-defg-hij"},
                headers=HEADERS,
            )
        assert started.status_code == 200, started.text
        # The bot has one voice, for the greeting and all it says after.
        assert start.call_args.kwargs["persona_data"]["cartesia_voice_id"] == spoken

    @pytest.mark.asyncio
    async def test_a_voice_that_is_not_offered_is_refused(self, client):
        refused = await client.post(
            "/talks",
            json={
                "partner_name": "Bob",
                "relationship_context": "Co-founders",
                "goal": "Agree on the launch date",
                "facilitator": {"persona": "neutral_mediator", "voice": "someone"},
            },
            headers=HEADERS,
        )
        assert refused.status_code == 422

    @pytest.mark.asyncio
    async def test_start_talk_not_ready(self, client):
        """Test starting a talk that's not in ready status."""
        # Create talk (still pending_consent)
        create_response = await client.post(
            "/talks",
            json={
                "partner_name": "Test Partner",
                "relationship_context": "Test pair",
                "goal": "Test goal",
                "facilitator": {"persona": "neutral_mediator"},
                "duration_minutes": 30,
                "platform": "zoom",
                "meeting_url": "https://zoom.us/j/123456789",
            },
            headers=HEADERS,
        )
        talk_id = create_response.json()["id"]

        # Try to start without consent
        response = await client.post(
            f"/talks/{talk_id}/start",
            json={"meeting_url": "https://zoom.us/j/123456789"},
            headers=HEADERS,
        )

        assert response.status_code == 400

    @pytest.mark.asyncio
    @patch("app.routes.create_meeting_bot")
    @patch("app.routes.start_pipecat_process")
    async def test_pause_talk(
        self, mock_pipecat, mock_meetingbaas, client, ready_talk
    ):
        """Test pausing a talk (kill switch)."""
        mock_meetingbaas.return_value = "mock-bot-id"
        mock_pipecat.return_value = MagicMock()

        # Start the talk first
        await client.post(
            f"/talks/{ready_talk}/start",
            json={"meeting_url": "https://zoom.us/j/123456789"},
            headers=HEADERS,
        )

        # Pause the talk
        response = await client.post(
            f"/talks/{ready_talk}/pause",
            headers=HEADERS,
        )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "paused"

    @pytest.mark.asyncio
    @patch("app.routes.create_meeting_bot")
    @patch("app.routes.start_pipecat_process")
    async def test_resume_talk(
        self, mock_pipecat, mock_meetingbaas, client, ready_talk
    ):
        """Test resuming a paused talk."""
        mock_meetingbaas.return_value = "mock-bot-id"
        mock_pipecat.return_value = MagicMock()

        # Start the talk
        await client.post(
            f"/talks/{ready_talk}/start",
            json={"meeting_url": "https://zoom.us/j/123456789"},
            headers=HEADERS,
        )

        # Pause the talk
        await client.post(f"/talks/{ready_talk}/pause", headers=HEADERS)

        # One person asking isn't enough: both agreed to the facilitator, so
        # both must agree to bring it back (PRD 7.6).
        response = await client.post(
            f"/talks/{ready_talk}/resume",
            headers=HEADERS,
        )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "paused"
        assert data["resume_requested_by"] == ["creator"]

        talk = (await client.get(f"/talks/{ready_talk}", headers=HEADERS)).json()
        assert talk["resume_requested_by"] == ["creator"]
        assert talk["paused_by"] == "creator"

        token = talk["invite_token"]
        response = await client.post(
            f"/talks/{ready_talk}/resume",
            params={"invite_token": token},
            headers=HEADERS,
        )
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "in_progress"
        assert data["resume_requested_by"] == []

    @pytest.mark.asyncio
    async def test_pause_talk_not_in_progress(self, client, ready_talk):
        """Test pausing a talk that's not in progress."""
        # Try to pause without starting
        response = await client.post(
            f"/talks/{ready_talk}/pause",
            headers=HEADERS,
        )

        assert response.status_code == 400

    @pytest.mark.asyncio
    @patch("app.routes.create_meeting_bot")
    @patch("app.routes.start_pipecat_process")
    @patch("core.process.terminate_process_gracefully")
    @patch("scripts.meetingbaas_api.leave_meeting_bot")
    async def test_end_talk(
        self,
        mock_leave,
        mock_terminate,
        mock_pipecat,
        mock_meetingbaas,
        client,
        ready_talk,
    ):
        """Test ending a talk."""
        mock_meetingbaas.return_value = "mock-bot-id"
        mock_pipecat.return_value = MagicMock()
        mock_terminate.return_value = True
        mock_leave.return_value = True

        # Start the talk
        await client.post(
            f"/talks/{ready_talk}/start",
            json={"meeting_url": "https://zoom.us/j/123456789"},
            headers=HEADERS,
        )

        # End the talk
        response = await client.post(
            f"/talks/{ready_talk}/end",
            headers=HEADERS,
        )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ended"
        assert "summary_available" in data


class TestTalkSummary:
    """Tests for talk summary endpoint."""

    @pytest_asyncio.fixture
    async def client(self):
        """Create test client with mocked dependencies."""
        with patch("config.validation.run_startup_validation"):
            from app.main import create_app

            app = create_app()

            transport = ASGITransport(app=app)
            async with AsyncClient(
                transport=transport, base_url="http://test"
            ) as client:
                yield client

    @pytest.mark.asyncio
    async def test_get_summary_talk_not_found(self, client):
        """Test getting summary for non-existent talk."""
        response = await client.get("/talks/non-existent/summary", headers=HEADERS)

        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_get_summary_not_available(self, client):
        """Test getting summary when not yet generated."""
        # Create a talk
        create_response = await client.post(
            "/talks",
            json={
                "partner_name": "Test Partner",
                "relationship_context": "Test pair",
                "goal": "Test goal",
                "facilitator": {"persona": "neutral_mediator"},
                "duration_minutes": 30,
                "platform": "diadi",
            },
            headers=HEADERS,
        )
        talk_id = create_response.json()["id"]

        # Try to get summary (not available yet)
        response = await client.get(f"/talks/{talk_id}/summary", headers=HEADERS)

        assert response.status_code == 404
        assert "not available" in response.json()["detail"].lower()


class TestAPIAuthentication:
    """Tests for API authentication."""

    @pytest_asyncio.fixture
    async def client(self):
        """Create test client with mocked dependencies."""
        with patch("config.validation.run_startup_validation"):
            from app.main import create_app

            app = create_app()

            transport = ASGITransport(app=app)
            async with AsyncClient(
                transport=transport, base_url="http://test"
            ) as client:
                yield client

    @pytest.mark.asyncio
    async def test_talks_do_not_need_api_key(self, client):
        """Talk routes use the session cookie, so no MeetingBaas key header is needed."""
        response = await client.post(
            "/talks",
            json={
                "partner_name": "Test Partner",
                "relationship_context": "Test pair",
                "goal": "Test goal",
                "facilitator": {"persona": "neutral_mediator"},
                "duration_minutes": 30,
                "platform": "diadi",
            },
            # No headers
        )

        assert response.status_code == 201

    @pytest.mark.asyncio
    async def test_health_endpoint_no_auth(self, client):
        """Test health endpoint doesn't require auth."""
        response = await client.get("/health")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"


class TestFacilitatorPersonas:
    """Tests for facilitator persona selection."""

    @pytest_asyncio.fixture
    async def client(self):
        """Create test client with mocked dependencies."""
        with patch("config.validation.run_startup_validation"):
            from app.main import create_app

            app = create_app()

            transport = ASGITransport(app=app)
            async with AsyncClient(
                transport=transport, base_url="http://test"
            ) as client:
                yield client

    @pytest.mark.asyncio
    async def test_create_talk_neutral_mediator(self, client):
        """Test creating talk with neutral_mediator persona."""
        response = await client.post(
            "/talks",
            json={
                "partner_name": "Test Partner",
                "relationship_context": "Test pair",
                "goal": "Test goal",
                "facilitator": {"persona": "neutral_mediator"},
                "duration_minutes": 30,
                "platform": "diadi",
            },
            headers=HEADERS,
        )

        assert response.status_code == 201

        # Get talk to verify persona
        talk_id = response.json()["id"]
        get_response = await client.get(f"/talks/{talk_id}", headers=HEADERS)
        data = get_response.json()
        assert data["facilitator"]["persona"] == "neutral_mediator"

    @pytest.mark.asyncio
    async def test_create_talk_deep_empath(self, client):
        """Test creating talk with deep_empath persona."""
        response = await client.post(
            "/talks",
            json={
                "partner_name": "Test Partner",
                "relationship_context": "Test pair",
                "goal": "Test goal",
                "facilitator": {"persona": "deep_empath"},
                "duration_minutes": 45,
                "platform": "diadi",
            },
            headers=HEADERS,
        )

        assert response.status_code == 201

        talk_id = response.json()["id"]
        get_response = await client.get(f"/talks/{talk_id}", headers=HEADERS)
        data = get_response.json()
        assert data["facilitator"]["persona"] == "deep_empath"

    @pytest.mark.asyncio
    async def test_create_talk_decision_catalyst(self, client):
        """Test creating talk with decision_catalyst persona."""
        response = await client.post(
            "/talks",
            json={
                "partner_name": "Test Partner",
                "relationship_context": "Test pair",
                "goal": "Make a decision about project direction",
                "facilitator": {"persona": "decision_catalyst"},
                "duration_minutes": 60,
                "platform": "diadi",
            },
            headers=HEADERS,
        )

        assert response.status_code == 201

        talk_id = response.json()["id"]
        get_response = await client.get(f"/talks/{talk_id}", headers=HEADERS)
        data = get_response.json()
        assert data["facilitator"]["persona"] == "decision_catalyst"


# Run tests if executed directly
if __name__ == "__main__":
    pytest.main([__file__, "-v", "--asyncio-mode=auto"])
