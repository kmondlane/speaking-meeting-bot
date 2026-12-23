"""Linking WhatsApp from the account page (docs/diadi-first-run.md, step 2)."""

# ruff: noqa: F811  (pytest fixtures imported from the flow tests)

import httpx
import pytest

from core.whatsapp_gateway import FakeWhatsAppGateway, WahaGateway, set_gateway
from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    _another_browser,
    _sign_in,
    client,
)


@pytest.fixture
def fake():
    gateway = FakeWhatsAppGateway(status="not_linked")
    set_gateway(gateway)
    yield gateway
    set_gateway(None)


def test_off_when_there_is_no_gateway(client, monkeypatch):
    monkeypatch.delenv("WAHA_URL", raising=False)
    set_gateway(None)
    assert client.get("/whatsapp/link").json() == {
        "state": "off",
        "can_link": False,
        "can_export": True,
        "phone_ending": None,
        "name": None,
    }


def test_the_owner_links_a_phone_with_the_code(client, fake, monkeypatch):
    monkeypatch.setenv("DIADI_WHATSAPP_OWNERS", "kris@example.com")
    _sign_in(client, "kris@example.com", name="Kris")

    assert client.get("/whatsapp/link").json()["state"] == "stopped"
    assert client.get("/whatsapp/link/qr").status_code == 409

    started = client.post("/whatsapp/link/start")
    assert started.status_code == 200, started.text
    assert started.json()["state"] == "scan_qr"
    assert started.json()["can_link"] is True

    qr = client.get("/whatsapp/link/qr")
    assert qr.status_code == 200
    assert qr.headers["content-type"] == "image/png"
    assert "no-store" in qr.headers["cache-control"]
    assert qr.content.startswith(b"\x89PNG")

    fake.status = "linked"  # the phone scanned it
    linked = client.get("/whatsapp/link").json()
    assert linked == {
        "state": "linked",
        "can_link": True,
        "can_export": True,
        "phone_ending": "0009",
        "name": "Kris",
    }
    # Starting again while linked changes nothing.
    client.post("/whatsapp/link/start")
    assert len(fake.ops("start_session")) == 1


def test_only_the_owner_sees_the_code(client, fake, monkeypatch):
    monkeypatch.setenv("DIADI_WHATSAPP_OWNERS", "kris@example.com")

    # Not signed in.
    assert client.get("/whatsapp/link").json()["can_link"] is False
    assert client.post("/whatsapp/link/start").status_code == 403
    assert client.get("/whatsapp/link/qr").status_code == 403

    # Signed in, but not an owner.
    _sign_in(client, "someone@example.com")
    assert client.post("/whatsapp/link/start").status_code == 403
    fake.status = "scan_qr"
    assert client.get("/whatsapp/link/qr").status_code == 403
    fake.status = "linked"
    seen = client.get("/whatsapp/link").json()
    assert seen == {
        "state": "linked",
        "can_link": False,
        "can_export": True,
        "phone_ending": None,
        "name": None,
    }
    assert fake.ops("start_session") == []


def test_with_no_owners_set_only_development_may_link(client, fake, monkeypatch):
    monkeypatch.delenv("DIADI_WHATSAPP_OWNERS", raising=False)
    _sign_in(client, "kris@example.com")
    monkeypatch.setenv("DIADI_ENV", "production")
    assert client.post("/whatsapp/link/start").status_code == 403
    monkeypatch.setenv("DIADI_ENV", "development")
    assert client.post("/whatsapp/link/start").json()["state"] == "scan_qr"


def _waha(handler):
    return WahaGateway("http://waha.test", "key", transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_waha_link_state_start_and_qr():
    import base64

    png = b"\x89PNG\r\n\x1a\n" + b"\x01" * 8
    status = {"value": None}
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        assert request.headers["X-Api-Key"] == "key"
        path = request.url.path
        if path == "/api/sessions/default":
            if status["value"] is None:
                return httpx.Response(404, json={"message": "no session"})
            return httpx.Response(200, json={
                "name": "default",
                "status": status["value"],
                "me": {"id": "15550100009@c.us", "pushName": "Kris"}
                if status["value"] == "WORKING" else None,
            })
        if path == "/api/sessions/default/restart":
            return httpx.Response(404, json={"message": "no session"})
        if path == "/api/sessions" and request.method == "POST":
            status["value"] = "SCAN_QR_CODE"
            return httpx.Response(201, json={"name": "default"})
        if path == "/api/default/auth/qr":
            assert request.url.params["format"] == "image"
            return httpx.Response(200, json={
                "mimetype": "image/png", "data": base64.b64encode(png).decode()
            })
        return httpx.Response(404)

    gateway = _waha(handler)
    assert (await gateway.link_state()).state == "stopped"
    await gateway.start_session()
    assert ("POST", "/api/sessions") in calls
    assert (await gateway.link_state()).state == "scan_qr"
    assert await gateway.qr_image() == png
    status["value"] = "WORKING"
    linked = await gateway.link_state()
    assert (linked.state, linked.phone, linked.name) == ("linked", "15550100009", "Kris")


@pytest.mark.asyncio
async def test_waha_failed_session_is_restarted():
    """A code nobody scanned in time leaves WAHA's session FAILED, and WAHA's
    /start does nothing for it ("already running"). Linking again restarts."""
    status = {"value": "FAILED"}
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        path = request.url.path
        if path == "/api/sessions/default":
            return httpx.Response(200, json={"name": "default", "status": status["value"]})
        if path == "/api/sessions/default/start":
            return httpx.Response(201, json={"name": "default", "status": status["value"]})
        if path == "/api/sessions/default/restart":
            status["value"] = "SCAN_QR_CODE"
            return httpx.Response(201, json={"name": "default"})
        return httpx.Response(404)

    gateway = _waha(handler)
    assert (await gateway.link_state()).state == "failed"
    await gateway.start_session()
    assert ("POST", "/api/sessions/default/restart") in calls
    assert (await gateway.link_state()).state == "scan_qr"


@pytest.mark.asyncio
async def test_waha_unreachable_and_bad_qr():
    from core.whatsapp_gateway import WhatsAppError

    def down(request):
        raise httpx.ConnectError("down")

    assert (await _waha(down).link_state()).state == "unreachable"

    def not_a_picture(request):
        return httpx.Response(200, json={"mimetype": "image/png", "data": "bm90IGEgcG5n"})

    with pytest.raises(WhatsAppError):
        await _waha(not_a_picture).qr_image()
