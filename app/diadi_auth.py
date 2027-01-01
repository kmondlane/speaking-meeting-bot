"""Diadi accounts: sign in with an emailed link, no password.

Without an account a person is their browser (the anonymous session cookie in
app/middleware.py). Signing in ties that browser to an account, so the talks,
partners, check-ins and health they have there follow them to any device where
they sign in with the same email. Losing a device loses nothing: asking for a
new link is the recovery.

The link is sent with the same Resend setup as follow-up notices
(core/notify.py). With no email provider, local development gets the link back
in the response (``dev_link``) and production refuses with 503, because a
sign-in link must reach only the owner of the email address.
"""

import hashlib
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.diadi_models import (
    AccountRecordingsResponse,
    AccountResponse,
    ChangeEmailRequest,
    LinkPreviewResponse,
    RenameRequest,
    SignInRequest,
    SignInResponse,
    TalkStatus,
    VerifyRequest,
)
from app.diadi_routes import _app_url, _me, _role_of
from app.services.talk_service import ALREADY_STARTING, deleting, has_live_bot, is_starting
from core import db_backup, sessions
from core.diadi_env import client_ip, is_development
from core.rate_limit import enforce
from meetingbaas_pipecat.utils.logger import logger

router = APIRouter(prefix="/auth", include_in_schema=False)

LINK_LIFETIME = timedelta(minutes=15)
# One link a minute and five an hour per address, so the form can't be used
# to flood someone's inbox.
PER_MINUTE = 1
PER_HOUR = 5


def _is_dev() -> bool:
    return is_development()


def _limit_links(client_request: Request) -> None:
    """Per browser and per address, on top of the per-email limits below, so one
    caller can't send links to a long list of addresses."""
    session_id, _account_id = _me(client_request)
    enforce(
        "sign_in_links",
        [
            ("session", session_id),
            ("ip", client_ip(client_request.headers, client_request.client)),
        ],
        default_per_hour=10,
        message="Too many links asked for from this browser. Try again later.",
    )


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _safe_next(path: Optional[str]) -> Optional[str]:
    """Only a path inside the app, so a link can't send anyone elsewhere."""
    if not path or not path.startswith("/") or path.startswith("//") or "\\" in path:
        return None
    # Browsers drop tabs and line breaks, so "/<tab>/site" would read as "//site".
    if any(c <= " " or c == "\x7f" for c in path):
        return None
    # And they work out dots, so "/..//site" would read as "//site" too.
    if "//" in re.split(r"[?#]", path, maxsplit=1)[0]:
        return None
    return path


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _fresh_session(
    client_request: Request, response: Response, account_id: Optional[str], why: str
) -> None:
    """End this browser's session and give it a new one. Done at sign-in and
    sign-out, so a session seen before signing in never carries the account,
    and a copy of the old cookie opens nothing."""
    from app.middleware import set_session_cookie

    old_session, _old_account = _me(client_request)
    session_id, token = await sessions.start(
        account_id, client_request.headers.get("user-agent")
    )
    lasts = sessions.SIGN_IN_LIMIT if account_id else sessions.ANONYMOUS_COOKIE
    set_session_cookie(response, token, lasts)
    await sessions.end([old_session], why)
    client_request.state.user_session_id = session_id
    client_request.state.account_id = account_id


async def _require_recent(client_request: Request) -> None:
    """For what can't be undone, or would hand the account to someone else: a
    sign-in that is still open isn't enough, only a link opened just now."""
    session_id, _account_id = _me(client_request)
    if not await sessions.is_recent(session_id):
        raise HTTPException(
            status_code=403, detail="Open a new link from your email first, then try again."
        )


async def _account_view(
    client_request: Request, next_path: Optional[str] = None, email_changed: bool = False
):
    from core.database import get_account
    from core.notify import email_configured

    session_id, account_id = _me(client_request)
    available = email_configured() or _is_dev()
    account = await get_account(account_id) if account_id else None
    if not account:
        return AccountResponse(
            signed_in=False,
            sign_in_available=available,
            email_changed=email_changed,
            keeps_here=await sessions.has_its_own(session_id),
        )
    return AccountResponse(
        signed_in=True,
        email=account["email"],
        name=account["name"],
        sign_in_available=available,
        next=next_path,
        email_changed=email_changed,
        recent=await sessions.is_recent(session_id),
    )


@router.post("/sign-in", response_model=SignInResponse, status_code=status.HTTP_202_ACCEPTED)
async def request_sign_in(body: SignInRequest, client_request: Request):
    """Email a one-time sign-in link. The answer is the same whether or not
    the address has an account, so the form doesn't tell anyone who uses Diadi."""
    from core.notify import send_sign_in_link

    name = (body.name or "").strip() or None
    return await _send_link(
        client_request,
        body.email.strip().lower(),
        name=name,
        next_path=_safe_next(body.next),
        send=send_sign_in_link,
    )


async def _send_link(
    client_request: Request,
    email: str,
    send,
    name: Optional[str] = None,
    next_path: Optional[str] = None,
    account_id: Optional[str] = None,
) -> SignInResponse:
    """Make a one-time link for this address and email it (or, in local
    development with no email provider, hand it back)."""
    from core.database import recent_sign_in_tokens, save_sign_in_token
    from core.notify import email_configured

    now = _now()
    if not email_configured() and not _is_dev():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Sign-in emails aren't set up on this server yet",
        )
    _limit_links(client_request)
    if await recent_sign_in_tokens(email, (now - timedelta(minutes=1)).isoformat()) >= PER_MINUTE:
        raise HTTPException(status_code=429, detail="A link was just sent. Check your email.")
    if await recent_sign_in_tokens(email, (now - timedelta(hours=1)).isoformat()) >= PER_HOUR:
        raise HTTPException(status_code=429, detail="Too many links asked for. Try again later.")

    token = secrets.token_urlsafe(32)
    session_id, _current = _me(client_request)
    await save_sign_in_token(
        _hash(token),
        email,
        name,
        next_path,
        (now + LINK_LIFETIME).isoformat(),
        account_id,
        requested_by_session=session_id,
    )
    link = f"{_app_url(client_request).rstrip('/')}/sign-in?token={token}"
    if email_configured():
        if not await send(email, link):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="The email couldn't be sent. Try again in a minute.",
            )
        return SignInResponse(sent=True)
    logger.info("[DIADI] No email provider: returning the link (development only)")
    return SignInResponse(sent=False, dev_link=link)


@router.get("/link", response_model=LinkPreviewResponse)
async def preview_link(token: str, client_request: Request):
    """What a sign-in link would do, without using it, so the page can ask
    "Sign in as ...?" before anything happens."""
    from core.database import peek_sign_in_token

    if not (10 <= len(token) <= 200):
        raise HTTPException(status_code=400, detail="This link isn't valid")
    used = await peek_sign_in_token(_hash(token), _now().isoformat())
    if not used:
        raise HTTPException(
            status_code=400,
            detail="This link has expired or was already used. Ask for a new one.",
        )
    session_id, _account_id = _me(client_request)
    return LinkPreviewResponse(
        email=used["email"],
        kind="email_change" if used["account_id"] else "sign_in",
        same_browser=bool(session_id) and used.get("requested_by_session") == session_id,
    )


@router.post("/verify", response_model=AccountResponse)
async def verify_sign_in(body: VerifyRequest, client_request: Request, response: Response):
    """Use a sign-in link: once, within 15 minutes. Makes the account on first
    use, signs this browser in, and keeps the talks this browser made. A link
    sent to confirm a new email address moves the account to it instead."""
    from core.database import (
        create_account,
        get_account_by_email,
        move_private_prep,
        use_sign_in_token,
    )
    from core.talk_store import talks_for_person, update_talk

    used = await use_sign_in_token(_hash(body.token), _now().isoformat())
    if not used:
        raise HTTPException(
            status_code=400,
            detail="This link has expired or was already used. Ask for a new one.",
        )
    if used["account_id"]:
        return await _confirm_new_email(used, client_request)
    account = await get_account_by_email(used["email"])
    if not account:
        account = await create_account("a_" + uuid.uuid4().hex, used["email"], used["name"])
    account_id = account["id"]

    old_session, old_account = _me(client_request)
    # Talks this browser started before signing in now belong to the account,
    # but only when this is the browser that asked for the link. Someone who
    # sends you a link to their own account must not get your talks with it.
    same_browser = bool(old_session) and used.get("requested_by_session") == old_session
    if same_browser and old_account in (None, account_id):
        for talk in await talks_for_person(old_session, None):
            if talk.owner_session_id == old_session and not talk.owner_account_id:
                talk.owner_account_id = account_id
                update_talk(talk.id, talk)
        # So does private preparation written here as an invited partner.
        await move_private_prep(f"session:{old_session}", f"account:{account_id}")
        from core.database import adopt_partners

        await adopt_partners(old_session, account_id)
    await _fresh_session(client_request, response, account_id, sessions.REPLACED)
    return await _account_view(client_request, used["next"])


async def _confirm_new_email(used: dict, client_request: Request) -> AccountResponse:
    """Opening the link proves the new address is theirs. This browser stays
    as it was: signed in if it already was, not signed in otherwise. Every
    other device is signed out, but the one that asked for the change."""
    from core.database import change_account_email, get_account, get_account_by_email
    from core.notify import email_changed_message, send_message

    account_id = used["account_id"]
    if not await get_account(account_id):
        raise HTTPException(status_code=400, detail="That account no longer exists")
    owner = await get_account_by_email(used["email"])
    # An address that may use this Diadi's WhatsApp isn't taken on by another
    # account, even when its owner opens the link: they'd hand over their chats.
    from app.services.whatsapp_service import owner_emails, owns_whatsapp

    reserved = used["email"].lower() in owner_emails() and not await owns_whatsapp(account_id)
    if reserved or (owner and owner["id"] != account_id):
        raise HTTPException(status_code=409, detail="Another account already uses that email")
    old_email = await change_account_email(account_id, used["email"])
    if old_email and old_email != used["email"]:
        # Tell the old address, so a change nobody meant to make doesn't go unnoticed.
        await send_message(old_email, email_changed_message(used["email"]))
    session_id, _current = _me(client_request)
    await sessions.end_others(account_id, keep=[used["requested_by_session"], session_id])
    db_backup.soon()
    return await _account_view(client_request, email_changed=True)


@router.post("/email", response_model=SignInResponse, status_code=status.HTTP_202_ACCEPTED)
async def change_email(body: ChangeEmailRequest, client_request: Request):
    """Send a link to the new address. The account moves to it once that link
    is opened; until then nothing changes."""
    from core.database import get_account
    from core.notify import email_change_message, send_message

    _session_id, account_id = _me(client_request)
    if not account_id:
        raise HTTPException(status_code=401, detail="Sign in first")
    account = await get_account(account_id)
    email = body.email.strip().lower()
    if account and account["email"] == email:
        raise HTTPException(status_code=400, detail="That's already your email")
    await _require_recent(client_request)

    async def send(to: str, link: str) -> bool:
        return await send_message(to, email_change_message(link))

    return await _send_link(client_request, email, send=send, account_id=account_id)


@router.get("/me", response_model=AccountResponse)
async def who_am_i(client_request: Request):
    return await _account_view(client_request)


@router.patch("/me", response_model=AccountResponse)
async def rename(body: RenameRequest, client_request: Request):
    from core.database import rename_account

    _session_id, account_id = _me(client_request)
    if not account_id:
        raise HTTPException(status_code=401, detail="Sign in first")
    await rename_account(account_id, body.name.strip())
    return await _account_view(client_request)


@router.post("/sign-out", response_model=AccountResponse)
async def sign_out(client_request: Request, response: Response):
    """Sign this browser out, on the server too. Talks stay on the account for
    next time. Without an account there is nothing to sign out of, and the
    cookie is the only way to this browser's calls, so it stays."""
    _session_id, account_id = _me(client_request)
    if not account_id:
        return await _account_view(client_request)
    await _fresh_session(client_request, response, None, sessions.SIGNED_OUT)
    return await _account_view(client_request)


@router.post("/confirm", response_model=SignInResponse, status_code=status.HTTP_202_ACCEPTED)
async def confirm_its_you(client_request: Request):
    """Email the account's own address a new sign-in link, for the steps that
    need one opened just now. It leads back to Settings."""
    from core.database import get_account
    from core.notify import send_sign_in_link

    _session_id, account_id = _me(client_request)
    account = await get_account(account_id) if account_id else None
    if not account:
        raise HTTPException(status_code=401, detail="Sign in first")
    return await _send_link(
        client_request, account["email"], send=send_sign_in_link, next_path="/account"
    )


async def _calls_of(account_id: str, session_id: str) -> tuple[list, list, set]:
    """Every call of this account: all of them, those it started, and its
    sessions."""
    from core.database import sessions_for_account
    from core.talk_store import talks_for_person

    its_sessions = set(await sessions_for_account(account_id)) | {session_id}
    talks = await talks_for_person(None, account_id)
    for s in its_sessions:
        talks += await talks_for_person(s, None)
    talks = list({t.id: t for t in talks}.values())
    started = [
        t
        for t in talks
        if t.owner_account_id == account_id or t.owner_session_id in its_sessions
    ]
    return talks, started, its_sessions


@router.get("/me/recordings", response_model=AccountRecordingsResponse)
async def recordings_of_my_calls(client_request: Request):
    """What deleting the account would leave at MeetingBaas, so it can be said
    before the person confirms."""
    from core import kept_transcripts

    session_id, account_id = _me(client_request)
    if not account_id:
        raise HTTPException(status_code=401, detail="Sign in first")
    _talks, started, _sessions = await _calls_of(account_id, session_id)
    not_asked = 0
    for talk in started:
        _ask, left = await kept_transcripts.recordings_of(talk.id, talk.bot_id)
        not_asked += bool(left)
    return AccountRecordingsResponse(not_asked=not_asked)


async def _forget_calls(talks: list, mine: set, account_id: str) -> None:
    """Deleting an account: forget the calls it started (mine) and take what is
    theirs off the calls they were invited to."""
    from core import kept_transcripts, recording_deletion
    from core.talk_store import forget_talk, update_talk

    for talk in talks:
        if talk.id in mine:
            ask, _left = await kept_transcripts.recordings_of(talk.id, talk.bot_id)
            for bot_id in ask:
                # Written down before the call that names it goes, with nobody's
                # id; the loop does the asking (core/recording_deletion.py).
                await recording_deletion.ask(bot_id, None, None)
            await forget_talk(talk.id)
            for bot_id in ask:
                await kept_transcripts.drop(bot_id)
        elif _role_of(talk, None, account_id) == "invitee":
            talk.invitee_account_id = None
            talk.check_ins = [c for c in talk.check_ins if c.role != "invitee"]
            talk.notify_emails.pop("invitee", None)
            talk.notified_at.pop("invitee", None)
            talk.remembered_by = [r for r in talk.remembered_by if r != "invitee"]
            update_talk(talk.id, talk)
            from app.services import whatsapp_service

            await whatsapp_service.safely(whatsapp_service.opt_out(talk, "invitee"))


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_my_account(client_request: Request, response: Response):
    """Delete the account and what's yours in Diadi: every talk you started
    (with its summary, notes and check-ins, and MeetingBaas is asked to delete
    its recording and transcript; see kept_transcripts.recordings_of) and, on
    talks you were invited to, your private preparation, check-ins, email address, WhatsApp number
    and 'Remember our talks'.
    Your partner keeps their side of those talks and the notes you both
    wrote. It can't be undone."""
    from core.database import delete_account, delete_private_prep

    session_id, account_id = _me(client_request)
    if not account_id:
        raise HTTPException(status_code=401, detail="Sign in first")
    await _require_recent(client_request)

    talks, started, its_sessions = await _calls_of(account_id, session_id)
    if any(
        t.status in (TalkStatus.IN_PROGRESS, TalkStatus.PAUSED) or has_live_bot(t)
        for t in started
    ):
        raise HTTPException(status_code=409, detail="End your call in progress first")
    mine = {t.id for t in started}
    if any(is_starting(talk_id) for talk_id in mine):
        raise HTTPException(status_code=409, detail=ALREADY_STARTING)

    with deleting(*mine):
        await _forget_calls(talks, mine, account_id)
    await delete_private_prep(f"account:{account_id}")
    from core.database import delete_partners_of

    await delete_partners_of(account_id, [s for s in its_sessions if s])
    await _fresh_session(client_request, response, None, sessions.SIGNED_OUT)
    await sessions.end(its_sessions, sessions.DELETED)
    await delete_account(account_id)
    # Or a restart from an older copy would bring the account back.
    db_backup.soon()
    response.status_code = status.HTTP_204_NO_CONTENT
