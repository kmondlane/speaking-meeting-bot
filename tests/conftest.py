import os
from unittest import mock

import httpx
import pytest

# Production is the app's default; the tests run as local development (plain
# http cookies, the sign-in link handed back, the consent shortcut).
os.environ.setdefault("DIADI_ENV", "development")


@pytest.fixture(autouse=True)
def fresh_rate_limits():
    from core import rate_limit

    rate_limit.reset()
    yield


@pytest.fixture(autouse=True)
def no_llm_key_check_over_the_network():
    with mock.patch("app.routes.llm_key_rejected", new=mock.AsyncMock(return_value=False)):
        yield


@pytest.fixture(autouse=True)
def no_text_model_over_the_network():
    """No test asks a real model: one without a stand-in finds it down."""
    down = mock.Mock(side_effect=RuntimeError("no model in this test"))
    with mock.patch("utils.text_model._make_client", new=down):
        yield


@pytest.fixture(autouse=True)
def no_amazon_over_the_network(monkeypatch):
    """Nor signs in to Amazon. Tests with a stand-in for it set their own."""
    from utils import bedrock

    def refused(request):
        raise httpx.ConnectError("no network in this test", request=request)

    monkeypatch.setattr(bedrock, "transport", httpx.MockTransport(refused))
    monkeypatch.setattr(bedrock, "_kept", None)
    yield


@pytest.fixture(autouse=True)
def no_recording_deleted_over_the_network():
    """Deleting can't be undone, so no test may reach MeetingBaas with it."""
    with mock.patch("scripts.meetingbaas_api.requests.delete") as sent:
        sent.return_value = mock.Mock(status_code=200, json=lambda: {"success": True})
        yield sent


@pytest.fixture(autouse=True)
def no_voice_check_over_the_network():
    with mock.patch(
        "config.cartesia_voices.voice_exists", new=mock.AsyncMock(return_value=None)
    ):
        yield
