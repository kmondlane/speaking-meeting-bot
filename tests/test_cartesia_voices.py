"""A bot never goes into a meeting with a voice Cartesia doesn't have."""

import asyncio
import re
import uuid
from pathlib import Path
from unittest import mock

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.diadi_models import FacilitatorVoice
from config.cartesia_voices import (
    CHOICES,
    FALLBACK_VOICE_IDS,
    USUAL,
    voice_id_or_none,
    working_voice_id,
)
from config.persona_utils import persona_manager
from core.connection import BOT_CREDENTIALS, MEETING_DETAILS, PIPECAT_PROCESSES

RETIRED = "34575e71-908f-4ab6-ab54-b08c95d6597d"
FACILITATORS = ("neutral_mediator", "deep_empath", "decision_catalyst")


def _resolve(voice_id, gone=(), answer=True, key="ct-key"):
    async def exists(candidate, api_key):
        return False if candidate in gone else answer

    with mock.patch("config.cartesia_voices.voice_exists", new=exists):
        return asyncio.run(working_voice_id(voice_id, key))


@pytest.fixture(autouse=True)
def no_server_default(monkeypatch):
    monkeypatch.delenv("CARTESIA_VOICE_ID", raising=False)


@pytest.mark.parametrize("name", FACILITATORS)
def test_each_facilitator_has_a_real_voice_id(name):
    voice = persona_manager.get_persona(name)["cartesia_voice_id"]
    assert voice_id_or_none(voice) and voice != RETIRED


def test_the_voices_offered_match_on_the_server_and_the_web():
    web = Path(__file__).resolve().parents[1] / "web"
    page = (web / "src/components/talk/voice-selector.tsx").read_text("utf-8")
    assert {v.value for v in FacilitatorVoice} == set(CHOICES)
    assert set(re.findall(r'\{ id: "(\w+)"', page)) == set(CHOICES)
    assert all(voice_id_or_none(v) for v in CHOICES.values())
    clips = set(CHOICES) | set(re.findall(r'clip: "(\w+)"', page))
    for clip in clips:
        assert (web / f"public/voices/{clip}.mp3").stat().st_size > 10_000, clip


@pytest.mark.parametrize("name", FACILITATORS)
def test_the_preview_of_a_facilitators_own_voice_is_that_voice(name):
    # Changed a persona's voice? Update USUAL, record its clip again
    # (scripts/make_voice_previews.py) and check voice-selector.tsx.
    assert persona_manager.get_persona(name)["cartesia_voice_id"] == USUAL[name]


@pytest.mark.parametrize("value", [None, "", "TBD", "TBD (matched at runtime)"])
def test_a_placeholder_is_no_voice(value):
    assert voice_id_or_none(value) is None


def test_a_voice_cartesia_has_is_kept():
    assert _resolve(RETIRED) == RETIRED


def test_a_retired_voice_falls_back():
    assert _resolve(RETIRED, gone={RETIRED}) == FALLBACK_VOICE_IDS[0]


def test_a_retired_fallback_is_skipped():
    gone = {RETIRED, FALLBACK_VOICE_IDS[0]}
    assert _resolve(RETIRED, gone=gone) == FALLBACK_VOICE_IDS[1]


def test_the_servers_default_voice_comes_before_the_fallbacks(monkeypatch):
    default = str(uuid.uuid4())
    monkeypatch.setenv("CARTESIA_VOICE_ID", default)
    assert _resolve(RETIRED, gone={RETIRED}) == default


def test_no_voice_gets_a_fallback():
    assert _resolve(None) == FALLBACK_VOICE_IDS[0]


def test_the_voice_stands_when_cartesia_cannot_be_asked():
    assert _resolve(RETIRED, answer=None) == RETIRED
    assert _resolve(RETIRED, gone={RETIRED}, key=None) == RETIRED


def test_the_bot_is_sent_with_a_working_voice_and_no_placeholder_picture(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "o-key")
    monkeypatch.setenv("CARTESIA_API_KEY", "ct-key")
    persona = {
        **persona_manager.get_persona("deep_empath"),
        "image": "TBD (generated at runtime)",
        "cartesia_voice_id": RETIRED,
    }
    bot_id = str(uuid.uuid4())

    async def exists(candidate, api_key):
        return candidate != RETIRED

    with (
        mock.patch("config.cartesia_voices.voice_exists", new=exists),
        mock.patch("app.routes.persona_manager.get_persona", return_value=persona),
        mock.patch("app.routes.create_meeting_bot", return_value=bot_id) as create,
        mock.patch("app.routes.start_pipecat_process") as start,
        mock.patch("app.routes._poll_bot_admission", new=mock.AsyncMock()),
        mock.patch(
            "app.routes.image_service.generate_persona_image",
            new=mock.AsyncMock(return_value=None),
        ),
    ):
        start.return_value.poll.return_value = 0
        response = TestClient(create_app()).post(
            "/bots",
            headers={"x-meeting-baas-api-key": "mb-key"},
            json={
                "meeting_url": "https://meet.google.com/abc-defg-hij",
                "personas": ["deep_empath"],
                "llm_provider": "openai",
            },
        )
    assert response.status_code == 201, response.text
    client_id = next(c for c, d in MEETING_DETAILS.items() if d[2] == bot_id)
    try:
        sent = MEETING_DETAILS[client_id][5]
        assert sent["cartesia_voice_id"] == FALLBACK_VOICE_IDS[0]
        assert create.call_args.kwargs["bot_image"] is None
    finally:
        MEETING_DETAILS.pop(client_id, None)
        BOT_CREDENTIALS.pop(client_id, None)
        PIPECAT_PROCESSES.pop(client_id, None)
