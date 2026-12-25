"""What a public deployment relies on: production defaults, abuse limits,
sign-in links that can't take someone's talks, and the partner's controls.

Most tests here switch DIADI_ENV to production for the request; the app reads
it per request, except the cookie flags, which stay development so the
test client's plain-http cookies keep working.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from app.diadi_models import TalkStatus

ZOOM = "https://zoom.us/j/123456789"
TALK = {
    "partner_name": "Bob",
    "relationship_context": "Co-founders",
    "goal": "Agree on the launch plan",
    "facilitator": {"persona": "neutral_mediator"},
    "duration_minutes": 15,
    "platform": "zoom",
    "meeting_url": ZOOM,
}


@pytest_asyncio.fixture(autouse=True)
async def diadi_db(tmp_path, monkeypatch):
    from core import database

    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "launch.db"))
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai-key")
    monkeypatch.setenv("MEETING_BAAS_API_KEY", "test-api-key")
    monkeypatch.delenv("DIADI_APP_URL", raising=False)
    monkeypatch.delenv("BOT_API_ENABLED", raising=False)
    await database.init_db()
    yield
    await database.close_db()
    from core.connection import MEETING_DETAILS
    from core.process import PIPECAT_PROCESSES
    from core.talk_store import TALK_STORE

    # Bots started here are never ended; later tests count live bots.
    TALK_STORE.clear()
    MEETING_DETAILS.clear()
    PIPECAT_PROCESSES.clear()


@pytest.fixture
def app():
    with patch("config.validation.run_startup_validation"):
        from app.main import create_app

        return create_app()


def _client(app) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.fixture
def production(monkeypatch):
    monkeypatch.setenv("DIADI_ENV", "production")
    monkeypatch.setenv("DIADI_APP_URL", "https://diadi.example")


async def _ready_talk(client: AsyncClient) -> dict:
    created = (await client.post("/talks", json=TALK)).json()
    await client.post(
        f"/talks/{created['id']}/consent",
        json={"invite_token": created["invite_token"], "invitee_name": "Bob", "consented": True, "recording_agreed": True, "agreed_to": "transcript:30:2"},
    )
    await client.post(f"/talks/{created['id']}/recording-agreement", json={"agreed": True, "agreed_to": "transcript:30:2"})
    return created


# --- Production defaults ---------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/docs", "/openapi.json", "/bots", "/personas", "/health/detailed"])
async def test_production_hides_the_bot_api_and_docs(app, production, path):
    async with _client(app) as client:
        response = await client.get(path, headers={"x-meeting-baas-api-key": "test-api-key"})
    assert response.status_code == 404


@pytest.mark.asyncio
@patch("config.validation.validate_personas", return_value=(True, 1, None))
@patch("config.validation.validate_api_connectivity", new=AsyncMock(return_value={}))
async def test_production_admin_token_opens_detailed_health(_personas, app, production, monkeypatch):
    monkeypatch.setenv("DIADI_ADMIN_TOKEN", "admin-secret-for-tests")
    async with _client(app) as client:
        refused = await client.get("/health/detailed", headers={"x-admin-token": "wrong"})
        allowed = await client.get(
            "/health/detailed", headers={"x-admin-token": "admin-secret-for-tests"}
        )
    assert refused.status_code == 404
    assert allowed.status_code == 200


@pytest.mark.asyncio
async def test_production_refuses_the_consent_shortcut(app, production):
    async with _client(app) as client:
        response = await client.post("/talks", json={**TALK, "skip_consent": True})
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_production_needs_the_web_address_before_saving_a_talk(app, production, monkeypatch):
    from core.talk_store import TALK_STORE

    monkeypatch.delenv("DIADI_APP_URL")
    async with _client(app) as client:
        response = await client.post("/talks", json=TALK, headers={"host": "evil.example"})
    assert response.status_code == 503
    assert not TALK_STORE


@pytest.mark.asyncio
async def test_production_links_use_the_configured_address_not_the_host_header(app, production):
    async with _client(app) as client:
        created = (
            await client.post("/talks", json=TALK, headers={"x-forwarded-host": "evil.example"})
        ).json()
    assert created["invite_link"].startswith("https://diadi.example/invite/")


def test_production_problems_name_what_breaks(monkeypatch):
    from core.diadi_env import production_problems

    monkeypatch.setenv("DIADI_ENV", "production")
    for name in ("RESEND_API_KEY", "DIADI_EMAIL_FROM", "DIADI_DB_BACKUP_PATH", "DIADI_APP_URL"):
        monkeypatch.delenv(name, raising=False)
    problems = "\n".join(production_problems())
    assert "DIADI_APP_URL" in problems
    assert "nobody can sign in" in problems
    assert "lost on every deploy" in problems
    monkeypatch.setenv("DIADI_ENV", "development")
    assert production_problems() == []


@pytest.mark.parametrize(
    "path, kept",
    [
        ("/hub", True),
        ("/invite/abc-DEF_1?x=1&y=%20z#top", True),
        ("//elsewhere.example", False),
        ("/\\elsewhere.example", False),
        ("/\t/elsewhere.example", False),
        ("/\n/elsewhere.example", False),
        ("/\r\n/elsewhere.example", False),
        ("/ /elsewhere.example", False),
        ("/..//elsewhere.example", False),
        ("/%2e//elsewhere.example?x=1", False),
        ("/hub/..//elsewhere.example", False),
        ("/hub?back=https://app.example/x#a//b", True),
        ("/\x7f/elsewhere.example", False),
        ("https://elsewhere.example", False),
        ("", False),
        (None, False),
    ],
)
def test_signing_in_leads_only_to_a_page_of_the_app(path, kept):
    from app.diadi_auth import _safe_next

    assert _safe_next(path) == (path if kept else None)


# --- Abuse limits ----------------------------------------------------------


@pytest.mark.asyncio
async def test_talk_creation_is_rate_limited(app, monkeypatch):
    monkeypatch.setenv("DIADI_LIMIT_CREATE_TALK", "2")
    async with _client(app) as client:
        codes = [(await client.post("/talks", json=TALK)).status_code for _ in range(3)]
    assert codes == [201, 201, 429]


@pytest.mark.asyncio
@patch("app.routes._poll_bot_admission", new=AsyncMock())
@patch("app.routes.start_pipecat_process", return_value=MagicMock())
@patch("app.routes.create_meeting_bot", return_value="mock-bot-id")
async def test_starting_talks_stops_at_the_capacity_cap(_bot, _process, app, monkeypatch):
    monkeypatch.setenv("DIADI_MAX_ACTIVE_TALKS", "1")
    async with _client(app) as client:
        first = await _ready_talk(client)
        second = await _ready_talk(client)
        started = await client.post(f"/talks/{first['id']}/start", json={"meeting_url": ZOOM})
        refused = await client.post(f"/talks/{second['id']}/start", json={"meeting_url": ZOOM})
    assert started.status_code == 200
    assert refused.status_code == 503
    assert refused.headers.get("retry-after") == "120"


def _running_child() -> MagicMock:
    child = MagicMock()
    child.poll.return_value = None  # still running
    return child


async def _answer(client: AsyncClient, talk: dict, consented: bool):
    return await client.post(
        f"/talks/{talk['id']}/consent",
        json={
            "invite_token": talk["invite_token"],
            "invitee_name": "Bob",
            "consented": consented,
            "recording_agreed": consented,
            "agreed_to": "transcript:30:2",
        },
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["in_progress", "paused", "ending", "ended", "archived"])
async def test_an_invite_is_answered_only_before_the_call_starts(app, status):
    from core.talk_store import TALK_STORE

    async with _client(app) as client:
        talk = await _ready_talk(client)
        TALK_STORE[talk["id"]].status = TalkStatus(status)
        for consented in (True, False):
            refused = await _answer(client, talk, consented)
            assert refused.status_code == 400
            assert "started or cancelled" in refused.json()["detail"]
        shown = (await client.get(f"/talks/{talk['id']}")).json()
    assert shown["status"] == status
    assert len(shown["participants"]) == 2


@pytest.mark.asyncio
async def test_a_partner_can_still_back_out_before_the_call_starts(app):
    async with _client(app) as client:
        talk = await _ready_talk(client)
        declined = await _answer(client, talk, False)
    assert declined.status_code == 200 and declined.json()["status"] == "archived"


@pytest.mark.asyncio
@patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True)
@patch("core.process.terminate_process_gracefully", return_value=True)
@patch("app.routes._poll_bot_admission", new=AsyncMock())
@patch("app.routes.start_pipecat_process")
@patch("app.routes.create_meeting_bot", return_value="mock-bot-id")
async def test_a_running_bot_counts_and_can_be_ended_whatever_its_call_says(
    _bot, process, _terminate, leave_bot, app, monkeypatch
):
    from core.talk_store import TALK_STORE

    process.return_value = _running_child()
    monkeypatch.setenv("DIADI_MAX_ACTIVE_TALKS", "1")
    async with _client(app) as client:
        first, second = await _ready_talk(client), await _ready_talk(client)
        started = await client.post(f"/talks/{first['id']}/start", json={"meeting_url": ZOOM})
        assert started.status_code == 200
        # However it came about, the call no longer says it is running.
        TALK_STORE[first["id"]].status = TalkStatus.ARCHIVED
        refused = await client.post(f"/talks/{second['id']}/start", json={"meeting_url": ZOOM})
        assert refused.status_code == 503
        assert (await client.delete(f"/talks/{first['id']}")).status_code == 409
        ended = await client.post(f"/talks/{first['id']}/end")
        assert ended.status_code == 200 and ended.json()["status"] == "ended"
        leave_bot.assert_called_once()
        again = await client.post(f"/talks/{second['id']}/start", json={"meeting_url": ZOOM})
        assert again.status_code == 200


@pytest.mark.asyncio
async def test_sign_in_links_are_rate_limited_per_browser(app, monkeypatch):
    monkeypatch.setenv("DIADI_LIMIT_SIGN_IN_LINKS", "2")
    async with _client(app) as client:
        codes = [
            (await client.post("/auth/sign-in", json={"email": f"p{i}@example.com"})).status_code
            for i in range(3)
        ]
    assert codes == [202, 202, 429]


async def _openers(app, talk: dict) -> int:
    """Asked from a browser never seen before, at an address never seen before."""
    import uuid

    async with _client(app) as fresh:
        return (
            await fresh.post(
                f"/talks/{talk['id']}/coach/openers",
                json={"invite_token": talk["invite_token"]},
                headers={"x-forwarded-for": f"{uuid.uuid4()}, 203.0.113.9"},
            )
        ).status_code


@pytest.mark.asyncio
async def test_model_calls_are_limited_whoever_asks(app, monkeypatch):
    monkeypatch.setenv("DIADI_TRUSTED_PROXY_HOPS", "2")
    monkeypatch.setenv("DIADI_LIMIT_MODEL_CALLS_EACH", "2")
    monkeypatch.setenv("DIADI_LIMIT_MODEL_CALLS_TOTAL", "3")
    lines = AsyncMock(return_value={"lines": []})
    monkeypatch.setattr("core.talk_coach.openers", lines)
    async with _client(app) as client:
        first, second, third = [await _ready_talk(client) for _ in range(3)]
        assert [await _openers(app, first) for _ in range(3)] == [200, 200, 429]
        assert [await _openers(app, second), await _openers(app, third)] == [200, 429]
        # Rehearsing and writing to someone draw on the same total.
        rehearsed = await client.post(
            f"/talks/{third['id']}/rehearse", json={"turns": [{"from": "you", "text": "Hi"}]}
        )
        ana = (await client.post("/partners", json={"name": "Ana"})).json()["id"]
        drafted = await client.post(f"/partners/{ana}/write/draft", json={"about": "Thanks"})
    assert [rehearsed.status_code, drafted.status_code] == [429, 429]
    assert lines.await_count == 3


@pytest.mark.asyncio
async def test_oversized_bodies_are_refused(app):
    async with _client(app) as client:
        response = await client.post(
            "/talks", content=b"x" * (300 * 1024), headers={"content-type": "application/json"}
        )
    assert response.status_code == 413


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url,ok",
    [
        ("https://zoom.us/j/123456789", True),
        ("https://us02web.zoom.us/j/123?pwd=abc", True),
        ("https://zoom.us.evil.example/j/1", False),
        ("http://zoom.us/j/1", False),
        ("https://zoom.us/j/" + "1" * 2100, False),
    ],
)
async def test_meeting_links_must_be_real_meeting_hosts(app, url, ok):
    async with _client(app) as client:
        response = await client.post("/talks", json={**TALK, "meeting_url": url})
    assert (response.status_code == 201) is ok, response.text


# --- Sign-in links ---------------------------------------------------------


def _token(response) -> str:
    return response.json()["dev_link"].split("token=", 1)[1]


@pytest.mark.asyncio
async def test_a_link_sent_to_someone_else_does_not_take_their_talks(app):
    from core.talk_store import TALK_STORE

    async with _client(app) as attacker, _client(app) as victim:
        token = _token(await attacker.post("/auth/sign-in", json={"email": "attacker@example.com"}))
        talk = (await victim.post("/talks", json=TALK)).json()

        preview = (await victim.get("/auth/link", params={"token": token})).json()
        assert preview == {"email": "attacker@example.com", "kind": "sign_in", "same_browser": False}

        assert (await victim.post("/auth/verify", json={"token": token})).status_code == 200
        assert TALK_STORE[talk["id"]].owner_account_id is None


@pytest.mark.asyncio
async def test_your_own_link_keeps_the_talks_you_made(app):
    from core.talk_store import TALK_STORE

    async with _client(app) as browser:
        talk = (await browser.post("/talks", json=TALK)).json()
        token = _token(await browser.post("/auth/sign-in", json={"email": "alice@example.com"}))
        preview = (await browser.get("/auth/link", params={"token": token})).json()
        assert preview["same_browser"] is True
        assert (await browser.post("/auth/verify", json={"token": token})).status_code == 200
        assert TALK_STORE[talk["id"]].owner_account_id


@pytest.mark.asyncio
async def test_a_used_link_cannot_be_previewed(app):
    async with _client(app) as browser:
        token = _token(await browser.post("/auth/sign-in", json={"email": "alice@example.com"}))
        await browser.post("/auth/verify", json={"token": token})
        assert (await browser.get("/auth/link", params={"token": token})).status_code == 400


# --- The partner's controls -------------------------------------------------


@pytest.mark.asyncio
@patch("app.routes._poll_bot_admission", new=AsyncMock())
@patch("app.routes.start_pipecat_process", return_value=MagicMock())
@patch("app.routes.create_meeting_bot", return_value="mock-bot-id")
async def test_the_invited_partner_can_pause_but_a_stranger_cannot(_bot, _process, app):
    async with _client(app) as alice, _client(app) as bob, _client(app) as stranger:
        talk = await _ready_talk(alice)
        assert (await alice.post(f"/talks/{talk['id']}/start", json={"meeting_url": ZOOM})).status_code == 200

        refused = await stranger.post(f"/talks/{talk['id']}/pause", params={"invite_token": "guess"})
        assert refused.status_code in (403, 404)
        paused = await bob.post(
            f"/talks/{talk['id']}/pause", params={"invite_token": talk["invite_token"]}
        )
        assert paused.status_code == 200
        resumed = await bob.post(
            f"/talks/{talk['id']}/resume", params={"invite_token": talk["invite_token"]}
        )
        assert resumed.status_code == 200
        # Bob alone can't bring it back: Alice has to agree too.
        assert resumed.json()["status"] == "paused"
        assert resumed.json()["resume_requested_by"] == ["invitee"]
        seen = (await bob.get(f"/talks/invite/{talk['invite_token']}")).json()
        assert seen["paused_by"] == "invitee"
        assert seen["resume_requested_by"] == ["invitee"]
        assert (await stranger.post(f"/talks/{talk['id']}/resume")).status_code in (403, 404)
        both = await alice.post(f"/talks/{talk['id']}/resume")
        assert both.json()["status"] == "in_progress"
        # A fresh pause starts a fresh agreement.
        assert (await alice.post(f"/talks/{talk['id']}/pause")).json()["status"] == "paused"
        again = await alice.post(f"/talks/{talk['id']}/resume")
        assert again.json()["status"] == "paused"


@pytest.mark.asyncio
async def test_resume_needs_only_the_people_who_accepted(app):
    """If the partner never accepted, the creator alone brings it back."""
    from app.services.talk_service import talk_service
    from core.talk_store import get_talk, update_talk

    async with _client(app) as alice:
        talk = await _ready_talk(alice)
    stored = get_talk(talk["id"])
    for p in stored.participants:
        if p.role == "invitee":
            p.consented = False
    stored.status = TalkStatus.IN_PROGRESS
    update_talk(talk["id"], stored)
    await talk_service.pause_facilitation(talk["id"], role="creator")
    resumed = await talk_service.resume_facilitation(talk["id"], role="creator")
    assert resumed.status == TalkStatus.IN_PROGRESS


# --- Smaller guards ---------------------------------------------------------


def test_events_socket_only_accepts_the_web_apps_origin(monkeypatch):
    from app.diadi_websockets import _origin_allowed

    monkeypatch.setenv("CORS_ALLOW_ORIGINS", "https://diadi.example")
    monkeypatch.delenv("DIADI_APP_URL", raising=False)
    assert _origin_allowed("https://diadi.example")
    assert _origin_allowed(None)
    assert not _origin_allowed("https://evil.example")


def test_deleting_a_talk_removes_the_bots_transcript(tmp_path, monkeypatch):
    from core import talk_store

    monkeypatch.setattr("utils.runtime.get_state_dir", lambda: str(tmp_path))
    (tmp_path / "transcripts").mkdir()
    transcript = tmp_path / "transcripts" / "client-123.json"
    transcript.write_text("[]")
    outside = tmp_path / "keep.json"
    outside.write_text("{}")

    talk_store._delete_bot_files("client-123", "../keep", None)

    assert not transcript.exists()
    assert outside.exists()


def test_access_log_hides_invite_and_sign_in_tokens():
    import logging

    from app.main import _RedactTokensInAccessLog

    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
        ("1.2.3.4", "GET", "/talks/x/summary?invite_token=secret123&a=1", "1.1", 200), None,
    )
    _RedactTokensInAccessLog().filter(record)
    assert "secret123" not in record.getMessage()


def test_meeting_links_in_logs_keep_only_the_host():
    from core.diadi_env import loggable_url

    assert loggable_url("https://us02web.zoom.us/j/123?pwd=abc") == "https://us02web.zoom.us/..."
