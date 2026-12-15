"""HTTP routes for Diadi's WhatsApp sync (docs/diadi-whatsapp.md).

- GET/POST /talks/{id}/whatsapp, POST /talks/{id}/whatsapp/leave: one
  person's opt-in, its state, and opting out. The creator is known by their
  session or account, the invited partner by their invite token (or the
  account they kept the talk on), as for every other talk route.
- POST /whatsapp/webhook: messages from WAHA. Only requests signed with
  WAHA_WEBHOOK_HMAC_KEY get in; with no key set, none do.
- GET /whatsapp/status: whether this Diadi's WhatsApp number is linked, for
  the account page. Says nothing about anyone's number.
"""

import json
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, status

from app.diadi_models import (
    TalkAccessRequest,
    WhatsAppDeploymentStatus,
    WhatsAppJoinRequest,
    WhatsAppStatus,
)
from app.services import whatsapp_service
from core import whatsapp_gateway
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
