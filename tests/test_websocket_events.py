"""Integration tests for WebSocket talk events.

Tests the WebSocket endpoint for real-time talk updates:
- Connection management
- Event broadcasting (balance_update, intervention, etc.)
- Ping/pong heartbeat
"""

import asyncio
from unittest.mock import patch

import pytest
import pytest_asyncio

# The live-socket tests drive the app through httpx-ws, which is not a project
# dependency; they are skipped unless it is installed.
_HAS_HTTPX_WS = True
try:
    import httpx_ws  # noqa: F401
except ImportError:
    _HAS_HTTPX_WS = False
needs_httpx_ws = pytest.mark.skipif(not _HAS_HTTPX_WS, reason="httpx-ws not installed")


@pytest_asyncio.fixture(autouse=True)
async def diadi_db(tmp_path, monkeypatch):
    """Talk storage on a throwaway SQLite file; the app's startup hook that
    opens it does not run under these tests."""
    from core import database

    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "diadi-test.db"))
    await database.init_db()
    yield
    await database.close_db()

# Test talk data for WebSocket tests
TEST_API_KEY = "test-api-key"
HEADERS = {"x-meeting-baas-api-key": TEST_API_KEY}


class TestWebSocketTalkEvents:
    """Tests for WebSocket talk events endpoint."""

    @pytest_asyncio.fixture
    async def test_talk(self):
        """Create a test talk in the store."""
        from core.talk_store import create_talk
        from app.diadi_models import (
            Talk,
            TalkStatus,
            Platform,
            Participant,
            FacilitatorConfig,
            FacilitatorPersona,
        )
        from datetime import datetime

        talk = Talk(
            id="test-talk-123",
            status=TalkStatus.IN_PROGRESS,
            goal="Test goal for WebSocket testing",
            relationship_context="Test pair",
            partner_name="Bob",
            participants=[
                Participant(
                    id="participant-1",
                    name="Alice",
                    role="creator",
                    consented=True,
                ),
                Participant(
                    id="participant-2",
                    name="Bob",
                    role="invitee",
                    consented=True,
                ),
            ],
            facilitator=FacilitatorConfig(
                persona=FacilitatorPersona.NEUTRAL_MEDIATOR,
                interrupt_authority=True,
                direct_inquiry=True,
                silence_detection=True,
            ),
            duration_minutes=30,
            platform=Platform.DIADI,
            invite_token="test-invite-token",
            created_at=datetime.utcnow().isoformat(),
        )

        create_talk(talk)
        return talk.id

    @needs_httpx_ws
    @pytest.mark.asyncio
    async def test_websocket_connection(self, test_talk):
        """Test WebSocket connection to talk events."""
        with patch("config.validation.run_startup_validation"):
            from app.main import create_app
            from httpx_ws import aconnect_ws

            app = create_app()

            async with aconnect_ws(
                f"http://test/talks/{test_talk}/events",
                app,
            ) as ws:
                # Should receive initial talk state
                message = await asyncio.wait_for(ws.receive_json(), timeout=5.0)

                assert message["type"] == "session_state"
                assert "data" in message
                assert message["data"]["goal"] == "Test goal for WebSocket testing"
                assert message["data"]["durationMinutes"] == 30
                assert len(message["data"]["participants"]) == 2
                assert message["data"]["facilitatorPaused"] is False
                assert message["data"]["aiStatus"] == "listening"

    @needs_httpx_ws
    @pytest.mark.asyncio
    async def test_websocket_ping_pong(self, test_talk):
        """Test WebSocket ping/pong heartbeat."""
        with patch("config.validation.run_startup_validation"):
            from app.main import create_app
            from httpx_ws import aconnect_ws

            app = create_app()

            async with aconnect_ws(
                f"http://test/talks/{test_talk}/events",
                app,
            ) as ws:
                # Receive initial state
                await ws.receive_json()

                # Send ping
                await ws.send_json({"type": "ping"})

                # Should receive pong
                message = await asyncio.wait_for(ws.receive_json(), timeout=5.0)
                assert message["type"] == "pong"

    @needs_httpx_ws
    @pytest.mark.asyncio
    async def test_websocket_update_settings(self, test_talk):
        """Test update_settings payload uses data envelope."""
        with patch("config.validation.run_startup_validation"):
            from app.main import create_app
            from httpx_ws import aconnect_ws

            app = create_app()

            async with aconnect_ws(
                f"http://test/talks/{test_talk}/events",
                app,
            ) as ws:
                # Receive initial state
                await ws.receive_json()

                # Send settings update with data envelope
                settings_payload = {"silence_detection": False}
                await ws.send_json(
                    {
                        "type": "update_settings",
                        "data": settings_payload,
                    }
                )

                message = await asyncio.wait_for(ws.receive_json(), timeout=5.0)
                assert message["type"] == "settings_updated"
                assert message["data"] == settings_payload

    @needs_httpx_ws
    @pytest.mark.asyncio
    async def test_websocket_nonexistent_talk(self):
        """Test WebSocket connection to non-existent talk."""
        with patch("config.validation.run_startup_validation"):
            from app.main import create_app
            from httpx_ws import aconnect_ws
            from httpx_ws._exceptions import WebSocketDisconnect

            app = create_app()

            # Should disconnect with 4004 code (not found)
            with pytest.raises(WebSocketDisconnect) as exc_info:
                async with aconnect_ws(
                    "http://test/talks/nonexistent/events",
                    app,
                ) as ws:
                    await ws.receive_json()

            assert exc_info.value.code == 4004


class TestBalanceUpdateEvents:
    """Tests for balance update event broadcasting."""

    @pytest.mark.asyncio
    async def test_balance_update_broadcast(self):
        """Test broadcasting balance update events."""
        from core.talk_store import (
            create_talk,
            register_event_connection,
            broadcast_talk_event,
        )
        from app.diadi_models import (
            Talk,
            TalkStatus,
            Platform,
            Participant,
            FacilitatorConfig,
            FacilitatorPersona,
        )
        from datetime import datetime
        from unittest.mock import AsyncMock

        # Create a talk
        talk = Talk(
            id="balance-test-talk",
            status=TalkStatus.IN_PROGRESS,
            goal="Test balance updates",
            relationship_context="Test pair",
            partner_name="Bob",
            participants=[
                Participant(
                    id="p1", name="Alice", role="creator", consented=True
                ),
                Participant(
                    id="p2", name="Bob", role="invitee", consented=True
                ),
            ],
            facilitator=FacilitatorConfig(persona=FacilitatorPersona.NEUTRAL_MEDIATOR),
            duration_minutes=30,
            platform=Platform.DIADI,
            invite_token="test-token",
            created_at=datetime.utcnow().isoformat(),
        )
        create_talk(talk)

        # Create mock WebSocket
        mock_ws = AsyncMock()
        mock_ws.send_json = AsyncMock()

        # Register the mock connection
        register_event_connection(talk.id, mock_ws)

        # Broadcast balance update
        await broadcast_talk_event(
            talk.id,
            "balance_update",
            {
                "participantA": {"id": "p1", "name": "Alice", "percentage": 60},
                "participantB": {"id": "p2", "name": "Bob", "percentage": 40},
                "status": "mild_imbalance",
            },
        )

        # Verify broadcast was called
        mock_ws.send_json.assert_called_once()
        call_args = mock_ws.send_json.call_args[0][0]
        assert call_args["type"] == "balance_update"
        assert call_args["data"]["status"] == "mild_imbalance"


class TestInterventionEvents:
    """Tests for intervention event handling."""

    @pytest.mark.asyncio
    async def test_intervention_event_broadcast(self):
        """Test broadcasting intervention events."""
        from core.talk_store import (
            create_talk,
            register_event_connection,
            broadcast_talk_event,
        )
        from app.diadi_models import (
            Talk,
            TalkStatus,
            Platform,
            Participant,
            FacilitatorConfig,
            FacilitatorPersona,
        )
        from datetime import datetime
        from unittest.mock import AsyncMock

        # Create a talk
        talk = Talk(
            id="intervention-test-talk",
            status=TalkStatus.IN_PROGRESS,
            goal="Test intervention events",
            relationship_context="Test pair",
            partner_name="Bob",
            participants=[
                Participant(
                    id="p1", name="Alice", role="creator", consented=True
                ),
                Participant(
                    id="p2", name="Bob", role="invitee", consented=True
                ),
            ],
            facilitator=FacilitatorConfig(persona=FacilitatorPersona.DEEP_EMPATH),
            duration_minutes=30,
            platform=Platform.DIADI,
            invite_token="test-token",
            created_at=datetime.utcnow().isoformat(),
        )
        create_talk(talk)

        # Create mock WebSocket
        mock_ws = AsyncMock()
        mock_ws.send_json = AsyncMock()

        # Register connection
        register_event_connection(talk.id, mock_ws)

        # Broadcast intervention
        await broadcast_talk_event(
            talk.id,
            "intervention",
            {
                "id": "intervention-1",
                "type": "balance",
                "message": "I notice one person has been doing most of the talking...",
                "priority": "medium",
                "modality": "visual",
            },
        )

        # Verify
        mock_ws.send_json.assert_called_once()
        call_args = mock_ws.send_json.call_args[0][0]
        assert call_args["type"] == "intervention"
        assert call_args["data"]["type"] == "balance"
        assert call_args["data"]["priority"] == "medium"


class TestTalkStateEvents:
    """Tests for talk state change events."""

    @pytest.mark.asyncio
    async def test_talk_pause_event(self):
        """Test talk pause state event."""
        from core.talk_store import (
            create_talk,
            register_event_connection,
            broadcast_talk_event,
        )
        from app.diadi_models import (
            Talk,
            TalkStatus,
            Platform,
            Participant,
            FacilitatorConfig,
            FacilitatorPersona,
        )
        from datetime import datetime
        from unittest.mock import AsyncMock

        talk = Talk(
            id="pause-test-talk",
            status=TalkStatus.IN_PROGRESS,
            goal="Test pause events",
            relationship_context="Test pair",
            partner_name="Bob",
            participants=[
                Participant(
                    id="p1", name="Alice", role="creator", consented=True
                ),
            ],
            facilitator=FacilitatorConfig(persona=FacilitatorPersona.NEUTRAL_MEDIATOR),
            duration_minutes=30,
            platform=Platform.DIADI,
            invite_token="test-token",
            created_at=datetime.utcnow().isoformat(),
        )
        create_talk(talk)

        mock_ws = AsyncMock()
        mock_ws.send_json = AsyncMock()
        register_event_connection(talk.id, mock_ws)

        # Broadcast pause event
        await broadcast_talk_event(
            talk.id,
            "session_state",
            {"facilitatorPaused": True},
        )

        mock_ws.send_json.assert_called_once()
        call_args = mock_ws.send_json.call_args[0][0]
        assert call_args["type"] == "session_state"
        assert call_args["data"]["facilitatorPaused"] is True


class TestInviteeView:
    """The invited person follows with their invite link and gets less."""

    @staticmethod
    def _talk(talk_id):
        from datetime import datetime

        from app.diadi_models import (
            FacilitatorConfig,
            Participant,
            Platform,
            Talk,
            TalkStatus,
        )
        from core.talk_store import create_talk

        talk = Talk(
            id=talk_id,
            status=TalkStatus.IN_PROGRESS,
            goal="A private goal",
            relationship_context="Test pair",
            partner_name="Bob",
            participants=[
                Participant(id="p1", name="Alice", role="creator", consented=True),
                Participant(id="p2", name="Bob", role="invitee", consented=True),
            ],
            facilitator=FacilitatorConfig(),
            duration_minutes=30,
            platform=Platform.DIADI,
            invite_token="their-token",
            owner_session_id="owner",
            client_id="bot-client",
            bot_id="bot-id",
            created_at=datetime.utcnow().isoformat(),
        )
        create_talk(talk)
        return talk

    def test_the_invite_link_follows_without_bot_ids_or_names(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from app.diadi_websockets import diadi_websocket_router

        self._talk("invitee-follows")
        app = FastAPI()
        app.include_router(diadi_websocket_router)
        url = "/talks/invitee-follows/events?invite_token=their-token"
        with TestClient(app).websocket_connect(url) as socket:
            first = socket.receive_json()
        assert first["type"] == "session_state"
        assert first["data"] == {
            "status": "in_progress",
            "facilitatorPaused": False,
            "aiStatus": "listening",
        }

    @pytest.mark.asyncio
    async def test_numbers_and_tone_stay_with_the_creator(self):
        from unittest.mock import AsyncMock

        from core.talk_store import (
            broadcast_talk_event,
            register_event_connection,
            unregister_event_connection,
        )

        talk = self._talk("invitee-filtered")
        creator, invitee = AsyncMock(), AsyncMock()
        register_event_connection(talk.id, creator)
        register_event_connection(talk.id, invitee, invitee=True)

        await broadcast_talk_event(talk.id, "balance_update", {"status": "balanced"})
        await broadcast_talk_event(talk.id, "tone_update", {"level": 0.8})
        await broadcast_talk_event(
            talk.id,
            "intervention",
            {
                "id": "i1",
                "type": "conduct",
                "message": "Let me pause us there.",
                "target_participant": "p2",
                "metadata": {"step": "break", "kind": "insult", "count": 4},
            },
        )

        assert creator.send_json.await_count == 3
        invitee.send_json.assert_awaited_once()
        got = invitee.send_json.await_args.args[0]["data"]
        assert got["message"] == "Let me pause us there."
        assert got["metadata"] == {"step": "break"}
        assert "target_participant" not in got
        unregister_event_connection(talk.id, creator)
        unregister_event_connection(talk.id, invitee)


# Run tests if executed directly
if __name__ == "__main__":
    pytest.main([__file__, "-v", "--asyncio-mode=auto"])
