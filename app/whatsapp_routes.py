"""HTTP routes for Diadi's WhatsApp sync (docs/diadi-whatsapp.md).

- GET/POST /talks/{id}/whatsapp, POST /talks/{id}/whatsapp/leave: one
  person's opt-in, its state, and opting out. The creator is known by their
  session or account, the invited partner by their invite token (or the
  account they kept the talk on), as for every other talk route.
- POST /whatsapp/webhook: messages from WAHA. Only requests signed with
  WAHA_WEBHOOK_HMAC_KEY get in; with no key set, none do. A message in a
  pair's group becomes a note; one in a one-to-one chat Diadi keeps for its
  owner makes Diadi read that chat again (core/live_sync.py). A call from
  someone whose chat is kept goes on their timeline (core/whatsapp_calls.py),
  and an emoji reaction in a kept chat is kept (core/chat_reactions.py).
- GET /whatsapp/status: whether this Diadi's WhatsApp number is linked, for
  the account page. Says nothing about anyone's number.
- GET /whatsapp/link, POST /whatsapp/link/start, GET /whatsapp/link/qr:
  linking a phone to this Diadi's WhatsApp session from the account page.
  The session is one number for the whole deployment, so whoever scans the
  code owns it: only the accounts in DIADI_WHATSAPP_OWNERS (emails) may
  start it or see the code. Unset, any signed-in account may outside
  production, and none may in production.
"""

import asyncio
import json
import os
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query, Request, Response, status

from app.diadi_models import (
    ManagedPerson,
    ManageSync,
    WordsLeftOut,
    WordsSaved,
    ChatExportResult,
    ChatExportUpload,
    ChatHistory,
    ChatShared,
    TalkAccessRequest,
    WhatsAppChatChoice,
    WhatsAppChatList,
    WhatsAppContactChoice,
    WhatsAppContactList,
    WhatsAppDeploymentStatus,
    WhatsAppImportItem,
    WhatsAppImportRequest,
    WhatsAppImportStatus,
    WhatsAppJoinRequest,
    WhatsAppLink,
    WhatsAppPictureRequest,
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
        raise HTTPException(status_code=404, detail="Call not found")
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
    if str(event.get("event") or "").startswith("call."):
        from core import whatsapp_calls

        try:
            outcome = await whatsapp_calls.on_event(event)
        except Exception as exc:
            # A 500, so WAHA sends it again: nothing else would find this call.
            logger.warning(f"[WHATSAPP] Couldn't keep a call: {type(exc).__name__}")
            raise HTTPException(status_code=500, detail="Couldn't keep the call") from None
        return {"ok": True, "outcome": outcome}
    if event.get("event") == "message.reaction":
        from core import chat_reactions

        try:
            outcome = await chat_reactions.on_event(event)
        except Exception as exc:
            # As for a call: nothing else would find this reaction.
            logger.warning(f"[WHATSAPP] Couldn't keep a reaction: {type(exc).__name__}")
            raise HTTPException(status_code=500, detail="Couldn't keep the reaction") from None
        return {"ok": True, "outcome": outcome}
    outcome = await whatsapp_service.handle_event(event)
    if outcome == "note added":
        logger.info("[WHATSAPP] A message from a pair's chat became a note")
    elif outcome in ("not a group", "own message"):
        # Maybe a one-to-one chat, written by either person: if Diadi keeps
        # it, it is kept current (core/live_sync.py). The event's text is
        # never used.
        from core import live_sync

        try:
            if await live_sync.on_event(event) == "chat will be read":
                outcome = "chat will be read"
        except Exception as exc:
            logger.warning(f"[WHATSAPP] Live sync couldn't take an event: {type(exc).__name__}")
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
    from core import chat_store

    can_export = chat_store.import_enabled() and chat_store.ready()
    gateway = whatsapp_gateway.get_gateway()
    if gateway is None:
        return WhatsAppLink(state="off", can_link=False, can_export=can_export)
    may_link = await _may_link(client_request)
    try:
        link = await gateway.link_state()
    except whatsapp_gateway.WhatsAppError:
        link = whatsapp_gateway.LinkState("unreachable")
    if not may_link:
        return WhatsAppLink(state=link.state, can_link=False, can_export=can_export)
    return WhatsAppLink(
        state=link.state,
        can_link=True,
        can_export=can_export,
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


# ---------------------------------------------------------------------------
# Bringing your people in from WhatsApp (docs/diadi-first-run.md, step 3)
# ---------------------------------------------------------------------------


async def _importer(client_request: Request) -> tuple[whatsapp_gateway.WhatsAppGateway, str]:
    """Only the person who linked this Diadi's WhatsApp reads its chats."""
    from core import chat_store

    if not chat_store.import_enabled():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bringing chats in is switched off")
    gateway = await _owner_gateway(client_request)
    if not chat_store.ready():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "This Diadi has no key to keep messages with"
        )
    return gateway, client_request.state.account_id


async def _imported_partners(account_id: str) -> list[dict]:
    rows = await database.partners_for(None, account_id)
    return [r for r in rows if r.get("source") == "whatsapp_import" and r.get("whatsapp_chat_id")]


# Requests, not people. People are also added one at a time, so a low number
# here would be a cap on how many you bring in.
IMPORTS_PER_HOUR = 120

# Held while new people are saved, so two requests at once (a double tap, a
# retry) can't both find someone missing and add them twice.
_adding = asyncio.Lock()


def _under_both_ids(known: dict[str, dict], other_ids: dict[str, str]) -> dict[str, dict]:
    """The same partners, found by either of a person's WhatsApp ids: they may
    be brought in by number and listed later under a private id."""
    both = dict(known)
    for chat_id, row in known.items():
        other = other_ids.get(chat_id)
        if other:
            both.setdefault(other, row)
    return both


@router.get("/whatsapp/chats", response_model=WhatsAppChatList)
async def list_whatsapp_chats(client_request: Request):
    """Your most recent one-to-one chats, to pick who to bring in: as many as
    you like. Groups are left out, and nothing is read from a chat until you
    pick it."""
    from core import chat_store

    gateway, account_id = await _importer(client_request)
    link = await gateway.link_state()
    if link.state != "linked":
        raise HTTPException(status.HTTP_409_CONFLICT, "Link WhatsApp first")
    try:
        chats = await gateway.list_chats(chat_store.CHATS_TO_OFFER)
    except whatsapp_gateway.WhatsAppError as exc:
        if exc.timed_out:
            raise HTTPException(
                status.HTTP_504_GATEWAY_TIMEOUT,
                "WhatsApp is still bringing in your history. Try again in a minute.",
            ) from None
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "WhatsApp's gateway didn't answer") from None
    known = {r["whatsapp_chat_id"]: r for r in await _imported_partners(account_id)}
    if known.keys() - {c.chat_id for c in chats}:
        known = _under_both_ids(known, await gateway.other_ids())
    return WhatsAppChatList(
        chats=[
            WhatsAppChatChoice(
                chat_id=c.chat_id,
                name=c.name,
                last_at=c.last_at,
                partner_id=known[c.chat_id]["id"] if c.chat_id in known else None,
            )
            for c in chats
        ],
        phone_ending=link.phone[-4:] if link.phone else None,
    )


@router.get("/whatsapp/contacts", response_model=WhatsAppContactList)
async def list_whatsapp_contacts(client_request: Request):
    """People saved on the linked phone, to find someone by name who isn't in
    your recent chats. Nothing is read from a chat until you pick it."""
    gateway, account_id = await _importer(client_request)
    link = await gateway.link_state()
    if link.state != "linked":
        raise HTTPException(status.HTTP_409_CONFLICT, "Link WhatsApp first")
    try:
        contacts = await gateway.list_contacts()
    except whatsapp_gateway.WhatsAppError:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "WhatsApp's gateway didn't answer") from None
    known = {r["whatsapp_chat_id"]: r["id"] for r in await _imported_partners(account_id)}
    own = f"{link.phone}@c.us" if link.phone else None
    return WhatsAppContactList(
        contacts=[
            WhatsAppContactChoice(
                chat_id=c.chat_id,
                other_id=c.other_id,
                name=c.name,
                partner_id=known.get(c.chat_id) or known.get(c.other_id),
            )
            for c in contacts
            if own is None or own not in (c.chat_id, c.other_id)
        ]
    )


@router.post("/whatsapp/picture", responses={204: {"description": "No picture to show"}})
async def whatsapp_picture(body: WhatsAppPictureRequest, client_request: Request):
    """The WhatsApp picture of someone you picked. Only shown to you; Diadi
    keeps it once you add them. A POST, so their number stays out of logs."""
    from core.profile_pictures import image_type

    gateway, account_id = await _importer(client_request)
    if not whatsapp_gateway.is_one_to_one(body.chat_id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Pick from the people shown")
    enforce(
        "whatsapp_picture",
        [("account", account_id)],
        default_per_hour=60,
        message="Too many pictures looked up. Try again in an hour.",
    )
    try:
        data = await gateway.profile_picture(body.chat_id)
    except whatsapp_gateway.WhatsAppError:
        data = None
    content_type = image_type(data) if data else None
    if not content_type:
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    return Response(
        data,
        media_type=content_type,
        headers={"Cache-Control": "no-store, private", "X-Content-Type-Options": "nosniff"},
    )


@router.post("/whatsapp/import", response_model=WhatsAppImportStatus, status_code=202)
async def import_whatsapp_chats(body: WhatsAppImportRequest, client_request: Request):
    """Bring in the people you picked: each becomes a partner, and both sides
    of the chat are read and kept, encrypted, for you alone."""
    import uuid
    from datetime import datetime, timezone

    from core import chat_store, profile_pictures

    gateway, account_id = await _importer(client_request)
    enforce(
        "whatsapp_import",
        [("account", account_id)],
        default_per_hour=IMPORTS_PER_HOUR,
        message="Too many imports. Try again in an hour.",
    )
    picked = list(dict.fromkeys(body.chat_ids))
    try:
        # Looks past the chats offered: a message since then moves someone down
        # the list, and one person missing would refuse everybody picked.
        recent = await gateway.list_chats(chat_store.CHATS_TO_OFFER * 2)
        names = {c.chat_id: c.name for c in recent}
        if any(chat_id not in names for chat_id in picked):
            # Someone found by name who isn't in a recent chat.
            for c in await gateway.list_contacts():
                names.setdefault(c.chat_id, c.name)
    except whatsapp_gateway.WhatsAppError:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "WhatsApp's gateway didn't answer") from None
    # Only people Diadi offered: never a number typed in, and never a group.
    if any(chat_id not in names for chat_id in picked):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Pick from the chats shown")
    other_ids = await gateway.other_ids()
    # No cap on how many people (Kris, 2026-12-18): chats are read a few at
    # a time (chat_store.READS_AT_ONCE) and the rest wait as "queued".
    # Picking someone already in again only reads their chat again.
    now = datetime.now(timezone.utc).isoformat()
    rows: List[dict] = []
    already_in: List[str] = []
    included: set[str] = set()
    async with _adding:
        known = {r["whatsapp_chat_id"]: r for r in await _imported_partners(account_id)}
        known = _under_both_ids(known, other_ids)
        for chat_id in picked:
            row = known.get(chat_id)
            if row is None:
                row = dict(
                    id="p_" + uuid.uuid4().hex[:16],
                    owner_session_id=None,
                    owner_account_id=account_id,
                    name=names[chat_id],
                    relationship_context="",
                    tags=[],
                    source="whatsapp_import",
                    whatsapp_chat_id=chat_id,
                    created_at=now,
                    updated_at=now,
                )
                await database.save_partner(row)
                known[chat_id] = row
                if chat_id in other_ids:
                    known.setdefault(other_ids[chat_id], row)
            elif row["id"] in included:
                continue  # one person, picked under both of their ids
            else:
                already_in.append(row["id"])
            included.add(row["id"])
            rows.append(row)
    for row in rows:
        if not chat_store.import_running(row["id"]):
            await chat_store.start_import(row["id"], row["whatsapp_chat_id"])
    profile_pictures.soon()
    started = await whatsapp_import_status(client_request)
    return started.model_copy(
        update={"picked": [r["id"] for r in rows], "already_in": already_in}
    )


@router.get("/whatsapp/import", response_model=WhatsAppImportStatus)
async def whatsapp_import_status(client_request: Request):
    """How bringing your people in is going, one line per person: the chat
    being brought in, then Diadi's read of it, which starts by itself."""
    from core import chat_store

    account_id = getattr(client_request.state, "account_id", None)
    if not account_id:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in first")
    from core import chat_analysis

    rows = {r["id"]: r for r in await _imported_partners(account_id)}
    imports = await chat_store.get_imports(list(rows))
    reads = {}
    for i in imports:
        read = await chat_analysis.state(i["partner_id"], i)
        if read == "waiting":
            # A chat brought in before reads started by themselves, or a
            # read cut short by a restart: start it now.
            await chat_store.read_now(i["partner_id"])
            read = await chat_analysis.state(i["partner_id"], i)
        reads[i["partner_id"]] = "reading" if read == "waiting" else read
    people = [
        WhatsAppImportItem(
            partner_id=i["partner_id"],
            name=rows[i["partner_id"]]["name"],
            status=i["status"],
            messages=i["messages"] or 0,
            oldest_at=i["oldest_at"],
            newest_at=i["newest_at"],
            read=reads[i["partner_id"]],
        )
        for i in imports
    ]
    people.sort(key=lambda p: rows[p.partner_id]["created_at"])
    return WhatsAppImportStatus(people=people)


# ---------------------------------------------------------------------------
# One person's chat history: sync again, or add an export for more
# ---------------------------------------------------------------------------


async def _history_partner(partner_id: str, client_request: Request) -> dict:
    """Someone you added. Their history is yours alone, like the partner."""
    from app.diadi_routes import _my_partner_row

    return await _my_partner_row(partner_id, client_request)


async def _may_sync(client_request: Request) -> bool:
    try:
        await _owner_gateway(client_request)
    except HTTPException:
        return False
    return True


async def _history(row: dict, client_request: Request) -> ChatHistory:
    from core import chat_media, chat_store, live_sync

    (record,) = await chat_store.get_imports([row["id"]]) or [None]
    from_phone = chat_store.partner_chat_id(row) is not None
    enabled = chat_store.import_enabled() and chat_store.ready()
    kept = await chat_store.messages_for(row["id"]) if record else []
    latest = kept[-1] if kept else None
    return ChatHistory(
        latest_text=chat_media.shown(latest)[:140] if latest else None,
        latest_from_me=latest["from_me"] if latest else None,
        latest_at=latest["sent_at"] if latest else None,
        enabled=enabled,
        from_phone=from_phone,
        can_sync=enabled and from_phone and await _may_sync(client_request),
        live=bool(record) and from_phone and live_sync.enabled(),
        status=record["status"] if record else None,
        messages=(record["messages"] or 0) if record else 0,
        oldest_at=record["oldest_at"] if record else None,
        newest_at=record["newest_at"] if record else None,
        synced_at=record["finished_at"] if record else None,
        exported_at=record["exported_at"] if record else None,
    )


@router.get("/partners/{partner_id}/history", response_model=ChatHistory)
async def partner_chat_history(partner_id: str, client_request: Request):
    """How much of your chat with this person Diadi keeps, and from when."""
    row = await _history_partner(partner_id, client_request)
    return await _history(row, client_request)


@router.get("/partners/{partner_id}/history/shared", response_model=ChatShared)
async def partner_chat_shared(
    partner_id: str,
    client_request: Request,
    tz: str = Query("UTC", max_length=64, description="Your time zone, as Europe/London"),
):
    """How many photos, videos, voice notes, stickers, documents and reactions
    each of you sent, in all and by day."""
    import pytz

    from core import chat_media, chat_reactions, chat_store

    row = await _history_partner(partner_id, client_request)
    try:
        zone = pytz.timezone(tz)
    except (pytz.UnknownTimeZoneError, ValueError):
        raise HTTPException(status_code=422, detail="Unknown time zone") from None
    messages = await chat_store.messages_for(row["id"])
    reactions = await chat_reactions.times_for(row["id"], [m["message_id"] for m in messages])
    return chat_media.counts(messages, reactions, zone)


@router.post("/partners/{partner_id}/history/sync", response_model=ChatHistory, status_code=202)
async def sync_partner_chat(partner_id: str, client_request: Request):
    """Read this person's chat from the linked phone again."""
    from core import chat_store

    row = await _history_partner(partner_id, client_request)
    await _importer(client_request)
    chat_id = chat_store.partner_chat_id(row)
    if chat_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "They weren't brought in from WhatsApp")
    enforce(
        "whatsapp_import",
        [("account", client_request.state.account_id)],
        default_per_hour=IMPORTS_PER_HOUR,
        message="Too many imports. Try again in an hour.",
    )
    if not chat_store.import_running(partner_id):
        await chat_store.start_import(partner_id, chat_id)
    return await _history(row, client_request)


@router.post("/partners/{partner_id}/history/export", response_model=ChatExportResult)
async def add_chat_export(partner_id: str, body: ChatExportUpload, client_request: Request):
    """Add a WhatsApp chat export, for history from before the phone was
    linked. Messages already kept are kept once."""
    import base64
    import binascii
    import io
    import zipfile

    from fastapi.responses import JSONResponse

    from core import chat_store, whatsapp_export

    row = await _history_partner(partner_id, client_request)
    if not chat_store.import_enabled():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bringing chats in is switched off")
    if not chat_store.ready():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "This Diadi has no key to keep messages with"
        )
    session_id = getattr(client_request.state, "user_session_id", None)
    enforce(
        "chat_export",
        [("session", session_id or client_ip(client_request))],
        default_per_hour=20,
        message="Too many files. Try again in an hour.",
    )
    if len(body.data_base64) > (whatsapp_export.MAX_UPLOAD_BYTES * 4) // 3 + 8:
        raise HTTPException(413, "That file is too big. Export the chat without media.")
    try:
        data = base64.b64decode(body.data_base64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(400, "The file couldn't be read") from None
    if data[:2] == b"PK":  # an iPhone export: a .zip with _chat.txt inside
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                texts = [i for i in archive.infolist() if i.filename.lower().endswith(".txt")]
                if not texts or texts[0].file_size > whatsapp_export.MAX_BYTES:
                    raise HTTPException(400, "There's no chat in that .zip")
                data = archive.read(texts[0])
        except zipfile.BadZipFile:
            raise HTTPException(400, "The file couldn't be read") from None
    try:
        parsed = whatsapp_export.parse(data)
    except whatsapp_export.ExportError as exc:
        raise HTTPException(400, str(exc)) from None
    # The file has the name from the phone, not one you gave them here.
    me = whatsapp_export.who_is_me(parsed, row["name_before"] or row["name"], body.me)
    if me is None:
        # Ask which sender is you; the names are already the person's own file.
        return JSONResponse(
            status_code=409,
            content={"detail": "Which one is you?", "senders": parsed.senders[:20]},
        )
    if chat_store.import_running(partner_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "Diadi is still reading this chat")
    before = len(await chat_store.messages_for(partner_id))
    kept = await chat_store.keep(
        partner_id,
        whatsapp_export.to_messages(
            parsed, me, body.utc_offset_minutes, body.time_zone
        ),
    )
    if not kept:
        raise HTTPException(status_code=404, detail="Partner not found")
    await chat_store.mark_exported(partner_id)
    # Older messages change what there is to say: read the chat again now.
    await chat_store.read_now(partner_id)
    # New to Diadi: what the phone already brought in counts once.
    added = len(await chat_store.messages_for(partner_id)) - before
    return ChatExportResult(added=added, history=await _history(row, client_request))


# ---------------------------------------------------------------------------
# Manage sync: everything kept, sync or forget, words to leave out
# ---------------------------------------------------------------------------


def _signed_in(client_request: Request) -> str:
    account_id = getattr(client_request.state, "account_id", None)
    if not account_id:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in first")
    return account_id


@router.get("/whatsapp/manage", response_model=ManageSync)
async def manage_sync(client_request: Request):
    """The people whose chats Diadi keeps for you, and your words left out."""
    from core import chat_store, live_sync

    account_id = _signed_in(client_request)
    rows = {r["id"]: r for r in await database.partners_for(None, account_id)}
    imports = await chat_store.get_imports(list(rows))
    # The linked phone is the whole deployment's: nothing about it is said to
    # an account that may not link it.
    can_link = await _may_sync(client_request)
    linked, phone_ending = False, None
    if can_link:
        link = await whatsapp_gateway.get_gateway().link_state()
        linked = link.state == "linked"
        if link.phone:
            phone_ending = link.phone[-4:]
    people = [
        ManagedPerson(
            partner_id=i["partner_id"],
            name=rows[i["partner_id"]]["name"],
            from_phone=chat_store.partner_chat_id(rows[i["partner_id"]]) is not None,
            status=i["status"],
            messages=i["messages"] or 0,
            oldest_at=i["oldest_at"],
            synced_at=i["finished_at"],
        )
        for i in imports
    ]
    people.sort(key=lambda p: p.name.lower())
    return ManageSync(
        enabled=chat_store.import_enabled() and chat_store.ready(),
        can_link=can_link,
        linked=linked,
        can_sync=linked,
        live=linked and live_sync.enabled() and any(p.from_phone for p in people),
        phone_ending=phone_ending,
        people=people,
        words=await chat_store.words_left_out(account_id),
        max_words=chat_store.MAX_WORDS,
    )


@router.put("/whatsapp/manage/words", response_model=WordsSaved)
async def save_words_left_out(body: WordsLeftOut, client_request: Request):
    """Messages with any of these words aren't kept: ones kept already are
    deleted now, and new ones are skipped. A word matches at the start of a
    longer one ("loan" also matches "loans"), never inside it ("hi" doesn't
    match "this")."""
    from core import chat_store

    account_id = _signed_in(client_request)
    if not chat_store.ready():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "This Diadi has no key to keep messages with"
        )
    if any(len(w.strip()) > chat_store.MAX_WORD_LENGTH for w in body.words):
        raise HTTPException(400, f"Words can be up to {chat_store.MAX_WORD_LENGTH} letters")
    if any(len(w.strip()) == 1 for w in body.words):
        raise HTTPException(400, "Use words of at least two letters")
    removed = await chat_store.set_words_left_out(account_id, body.words)
    return WordsSaved(words=await chat_store.words_left_out(account_id), removed=removed)


@router.delete("/partners/{partner_id}/history", status_code=204)
async def forget_partner_chat(partner_id: str, client_request: Request):
    """Delete what's kept of your chat with this person; they stay."""
    from core import chat_store

    await _history_partner(partner_id, client_request)
    await chat_store.forget_messages(partner_id)
    return Response(status_code=204)

