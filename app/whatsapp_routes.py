"""HTTP routes for Diadi's WhatsApp sync (docs/diadi-whatsapp.md).

- GET/POST /talks/{id}/whatsapp, POST /talks/{id}/whatsapp/leave: one
  person's opt-in, its state, and opting out. The creator is known by their
  session or account, the invited partner by their invite token (or the
  account they kept the talk on), as for every other talk route.
- POST /whatsapp/webhook: messages from WAHA. Only requests signed with
  WAHA_WEBHOOK_HMAC_KEY get in; with no key set, none do.
- GET /whatsapp/status: whether this Diadi's WhatsApp number is linked, for
  the account page. Says nothing about anyone's number.
- GET /whatsapp/link, POST /whatsapp/link/start, GET /whatsapp/link/qr:
  linking a phone to this Diadi's WhatsApp session from the account page.
  The session is one number for the whole deployment, so whoever scans the
  code owns it: only the accounts in DIADI_WHATSAPP_OWNERS (emails) may
  start it or see the code. Unset, any signed-in account may outside
  production, and none may in production.
"""

import json
import os
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.diadi_models import (
    TalkAccessRequest,
    WhatsAppDeploymentStatus,
    WhatsAppJoinRequest,
    WhatsAppLink,
    WhatsAppStatus,
)
from app.services import whatsapp_service
from core import database, whatsapp_gateway
from core.diadi_env import client_ip, is_development
from core.rate_limit import enforce
from meetingbaas_pipecat.utils.logger import logger

router = APIRouter(include_in_schema=False)

MAX_WEBHOOK_BYTES = 256 * 1024


async def _talk_and_role(talk_id: str, invite_token: Optional[str], client_request: Request):
    from app.diadi_routes import _role_for
    from core.talk_store import get_talk_async

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Talk not found")
    return talk, _role_for(talk, invite_token, client_request)


@router.get(
    "/talks/{talk_id}/whatsapp",
    tags=["talks"],
    response_model=WhatsAppStatus,
    responses={403: {"description": "Not part of this talk"}, 404: {"description": "Talk not found"}},
)
async def get_whatsapp(talk_id: str, client_request: Request, invite_token: Optional[str] = None):
    """Whether you, and the other person, have joined the pair's WhatsApp
    chat. `enabled` is false when this Diadi doesn't sync with WhatsApp."""
    talk, role = await _talk_and_role(talk_id, invite_token, client_request)
    return await whatsapp_service.status_for(talk, role)


@router.post(
    "/talks/{talk_id}/whatsapp",
    tags=["talks"],
    response_model=WhatsAppStatus,
    responses={
        400: {"description": "No consent, or not a usable number"},
        403: {"description": "Not part of this talk"},
        404: {"description": "Talk not found, or WhatsApp is off here"},
        409: {"description": "Accept the invitation first"},
    },
)
async def join_whatsapp(talk_id: str, body: WhatsAppJoinRequest, client_request: Request):
    """You ask to be added to a WhatsApp chat with the other person, with
    your own number. Once you've both asked, Diadi makes the chat."""
    from app.diadi_routes import _limit

    talk, role = await _talk_and_role(talk_id, body.invite_token, client_request)
    if not whatsapp_service.enabled():
        raise HTTPException(status_code=404, detail="WhatsApp isn't set up on this Diadi")
    if body.consent is not True:
        raise HTTPException(status_code=400, detail="Tick the box to say Diadi may add you")
    _limit(client_request, "whatsapp", 10, "Too many changes to WhatsApp. Try again later.")
    try:
        return await whatsapp_service.opt_in(talk, role, body.phone)
    except whatsapp_service.JoinRefused as exc:
        code = 409 if "Accept" in str(exc) or "cancelled" in str(exc) else 400
        raise HTTPException(status_code=code, detail=str(exc))


@router.post(
    "/talks/{talk_id}/whatsapp/leave",
    tags=["talks"],
    response_model=WhatsAppStatus,
    responses={403: {"description": "Not part of this talk"}, 404: {"description": "Talk not found"}},
)
async def leave_whatsapp(talk_id: str, body: TalkAccessRequest, client_request: Request):
    """Stop syncing with WhatsApp for this pair. Diadi deletes your number,
    says so in the chat and leaves it."""
    talk, role = await _talk_and_role(talk_id, body.invite_token, client_request)
    return await whatsapp_service.opt_out(talk, role)


@router.get("/whatsapp/status", response_model=WhatsAppDeploymentStatus)
async def whatsapp_status():
    """Whether this Diadi's WhatsApp number is linked: 'off' (not set up),
    'linked', 'not_linked' (scan the QR code in WAHA's dashboard) or
    'unreachable'."""
    return WhatsAppDeploymentStatus(state=await whatsapp_service.deployment_status())


@router.post("/whatsapp/webhook", status_code=status.HTTP_200_OK)
async def whatsapp_webhook(request: Request):
    """Events from WAHA. Text messages in a pair's chat become notes in Diadi."""
    try:
        length = int(request.headers.get("content-length") or 0)
    except ValueError:
        length = 0
    if length > MAX_WEBHOOK_BYTES:
        raise HTTPException(status_code=413, detail="Request too large")
    body = await request.body()
    if len(body) > MAX_WEBHOOK_BYTES:
        raise HTTPException(status_code=413, detail="Request too large")
    if not whatsapp_gateway.verify_webhook(
        body,
        request.headers.get("x-webhook-hmac"),
        request.headers.get("x-webhook-hmac-algorithm"),
    ):
        raise HTTPException(status_code=401, detail="Bad or missing signature")
    try:
        event = json.loads(body)
    except ValueError:
        raise HTTPException(status_code=400, detail="Not JSON")
    if not isinstance(event, dict):
        raise HTTPException(status_code=400, detail="Not an event")
    outcome = await whatsapp_service.handle_event(event)
    if outcome == "note added":
        logger.info("[WHATSAPP] A message from a pair's chat became a note")
    # WAHA retries anything but a 2xx, so an ignored event is still a 200.
    return {"ok": True, "outcome": outcome}


# ---------------------------------------------------------------------------
# Linking a phone from the account page
# ---------------------------------------------------------------------------


async def _may_link(client_request: Request) -> bool:
    account_id = getattr(client_request.state, "account_id", None)
    if not account_id:
        return False
    owners = {
        e.strip().lower()
        for e in os.getenv("DIADI_WHATSAPP_OWNERS", "").split(",")
        if e.strip()
    }
    if not owners:
        return is_development()
    account = await database.get_account(account_id)
    return bool(account) and str(account.get("email") or "").lower() in owners


async def _owner_gateway(client_request: Request) -> whatsapp_gateway.WhatsAppGateway:
    gateway = whatsapp_gateway.get_gateway()
    if gateway is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "WhatsApp is off on this Diadi")
    if not await _may_link(client_request):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only this Diadi's owner can link WhatsApp"
        )
    return gateway


@router.get("/whatsapp/link", response_model=WhatsAppLink)
async def get_whatsapp_link(client_request: Request):
    """Whether a phone is linked; to the owner, also which one."""
    gateway = whatsapp_gateway.get_gateway()
    if gateway is None:
        return WhatsAppLink(state="off", can_link=False)
    may_link = await _may_link(client_request)
    try:
        link = await gateway.link_state()
    except whatsapp_gateway.WhatsAppError:
        link = whatsapp_gateway.LinkState("unreachable")
    if not may_link:
        return WhatsAppLink(state=link.state, can_link=False)
    return WhatsAppLink(
        state=link.state,
        can_link=True,
        phone_ending=link.phone[-4:] if link.phone else None,
        name=link.name,
    )


@router.post("/whatsapp/link/start", response_model=WhatsAppLink)
async def start_whatsapp_link(client_request: Request):
    """Start the session so it shows a code to scan. Does nothing if linked."""
    gateway = await _owner_gateway(client_request)
    enforce(
        "whatsapp_link",
        [
            ("account", getattr(client_request.state, "account_id", None)),
            ("ip", client_ip(client_request.headers, client_request.client)),
        ],
        default_per_hour=30,
        message="Too many tries to link WhatsApp. Try again in an hour.",
    )
    link = await gateway.link_state()
    if link.state in ("stopped", "failed"):
        try:
            await gateway.start_session()
        except whatsapp_gateway.WhatsAppError:
            raise HTTPException(
                status.HTTP_502_BAD_GATEWAY, "WhatsApp's gateway didn't start"
            ) from None
    return await get_whatsapp_link(client_request)


@router.get("/whatsapp/link/qr")
async def whatsapp_link_qr(client_request: Request):
    """The code to scan, while the session waits for a phone."""
    gateway = await _owner_gateway(client_request)
    try:
        png = await gateway.qr_image()
    except whatsapp_gateway.WhatsAppError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "There's no code to scan right now"
        ) from None
    return Response(
        png,
        media_type="image/png",
        headers={"Cache-Control": "no-store, private", "X-Content-Type-Options": "nosniff"},
    )
