"""The weekly note (core/weekly_note.py).

- GET/PUT /me/weekly-note: the switch in Settings, for an account.
- POST /weekly-note/send: an hourly scheduler's call, with x-reminders-token.
  All the work happens inside the request, so it has CPU on Cloud Run.
- GET/POST /weekly-note/stop?token=: the link in a note, signed out. Opening it
  only shows a button, so a link scanner stops nothing; the POST stops it, and
  is also the mail program's one-click unsubscribe (RFC 8058).
"""

import hmac
from datetime import datetime
from html import escape
from typing import Optional

import pytz
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse

from app.coming_up_routes import coming_up_for
from app.diadi_access import limit, me, people
from app.diadi_models import WeeklyNote, WeeklyNoteSent, WeeklyNoteUpdate
from core import chat_store, message_drafts, notify, weekly_note
from core.diadi_env import app_url, client_ip
from core.rate_limit import enforce
from meetingbaas_pipecat.utils.logger import logger

router = APIRouter(include_in_schema=False)


async def _view(account_id) -> WeeklyNote:
    kept = await weekly_note.get(account_id) if account_id else None
    return WeeklyNote(
        available=bool(account_id) and weekly_note.available(),
        on=bool(kept and kept["enabled"]),
        time_zone=kept["time_zone"] if kept else None,
        example=weekly_note.example(),
    )


@router.get("/me/weekly-note", response_model=WeeklyNote)
async def my_weekly_note(client_request: Request):
    _session_id, account_id = me(client_request)
    return await _view(account_id)


@router.put("/me/weekly-note", response_model=WeeklyNote)
async def set_weekly_note(body: WeeklyNoteUpdate, client_request: Request):
    _session_id, account_id = me(client_request)
    if not account_id:
        raise HTTPException(status_code=401, detail="Sign in first")
    if body.on and not weekly_note.available():
        raise HTTPException(status_code=404, detail="The weekly note isn't available here")
    try:
        pytz.timezone(body.time_zone)
    except (pytz.UnknownTimeZoneError, ValueError):
        raise HTTPException(status_code=422, detail="Unknown time zone")
    limit(client_request, "weekly_note", 60, "Too many changes. Try again later.")
    await weekly_note.save(account_id, body.on, body.time_zone)
    return await _view(account_id)


# --- Sending -------------------------------------------------------------------


async def _counts(account_id: str, at: datetime, time_zone: str) -> dict[str, int]:
    """How much there is for one account. People they muted are left out, and
    so is anyone who may be at risk: by what the chat shows, or by what Diadi
    heard on a call."""
    items, say_nothing = await coming_up_for(None, account_id)
    left_out = set(say_nothing)
    for partner_id, (talks, _roles) in (await people(None, account_id)).items():
        if any(talk.intervention_counts.get("safety") for talk in talks):
            left_out.add(partner_id)
    for partner_id in {item.partner_id for item in items} - left_out:
        if chat_store.ready() and message_drafts.MUTED in await message_drafts.marks_for(
            partner_id
        ):
            left_out.add(partner_id)
    today = at.astimezone(pytz.timezone(time_zone)).date()
    return weekly_note.counts_of(
        (item for item in items if item.partner_id not in left_out), today
    )


async def _send_one(row: dict, week: str, at: datetime) -> Optional[bool]:
    """True when sent, False when sending failed, None when there was nothing
    to say."""
    counts = await _counts(row["account_id"], at, row["time_zone"])
    if not counts:
        return None
    base = app_url()
    token = await weekly_note.new_stop_token(row["account_id"])
    # Through the web app, which forwards /api to here (web/next.config.mjs).
    stop_link = f"{base}/api/weekly-note/stop?token={token}"
    return await notify.send_weekly_note(
        row["email"],
        weekly_note.message(counts, f"{base}/hub", stop_link),
        stop_link,
        idempotency_key=f"weekly-note-{row['account_id']}-{week}",
    )


@router.post("/weekly-note/send", response_model=WeeklyNoteSent)
async def send_weekly_notes(client_request: Request):
    """Send this week's note to everyone it is time for."""
    enforce(
        "weekly_note_send",
        [("ip", client_ip(client_request.headers, client_request.client))],
        default_per_hour=20,
        message="Too many requests. Try again later.",
    )
    expected = weekly_note.reminders_token()
    given = client_request.headers.get("x-reminders-token", "")
    if not weekly_note.available() or not hmac.compare_digest(
        given.encode(), expected.encode()
    ):
        raise HTTPException(status_code=404, detail="Not Found")

    at = weekly_note.now()
    sent = failed = 0
    for row in await weekly_note.subscribers():
        account_id, before = row["account_id"], row["week"]
        try:
            week = weekly_note.due_week(at, row["time_zone"])
            if not week or not await weekly_note.claim(account_id, week):
                continue
            try:
                result = await _send_one(row, week, at)
            except Exception:
                await weekly_note.release(account_id, week, before)
                raise
            if result is False:
                await weekly_note.release(account_id, week, before)
                failed += 1
            elif result:
                sent += 1
        except Exception as exc:
            # One account's trouble doesn't stop the others. No address, no words.
            logger.warning(f"[DIADI] Weekly note not sent: {type(exc).__name__}")
            failed += 1
    logger.info(f"[DIADI] Weekly notes: {sent} sent, {failed} failed")
    return WeeklyNoteSent(sent=sent, failed=failed)


# --- Stopping ------------------------------------------------------------------


def _page(title: str, body: str, status_code: int = 200) -> HTMLResponse:
    """A small page of our own: it has to work signed out, from any mail app."""
    settings = escape(f"{app_url() or ''}/account")
    return HTMLResponse(
        f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} | Diadi</title>
<style>
body {{ font-family: system-ui, sans-serif; max-width: 30rem; margin: 3rem auto;
  padding: 0 1.25rem; line-height: 1.5; color: #222; background: #fff; }}
button, a {{ display: inline-block; min-height: 44px; font: inherit; }}
button {{ padding: 0 1.25rem; border: 0; border-radius: 22px; background: #222;
  color: #fff; cursor: pointer; }}
a {{ color: inherit; line-height: 44px; }}
</style></head>
<body><main><h1>{title}</h1>{body}<p><a href="{settings}">Open Settings</a></p></main></body>
</html>""",
        status_code=status_code,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


async def _account_to_stop(client_request: Request, token: str):
    enforce(
        "weekly_note_stop",
        [("ip", client_ip(client_request.headers, client_request.client))],
        default_per_hour=60,
        message="Too many requests. Try again later.",
    )
    return await weekly_note.account_for_stop(token)


def _unknown_link() -> HTMLResponse:
    return _page(
        "This link doesn't work",
        "<p>You can turn the weekly note off in Settings.</p>",
        status_code=404,
    )


@router.get("/weekly-note/stop", response_class=HTMLResponse)
async def stop_page(client_request: Request, token: str = Query("", max_length=200)):
    if not await _account_to_stop(client_request, token):
        return _unknown_link()
    return _page(
        "Stop the weekly note?",
        '<form method="post"><button type="submit">Stop the weekly note</button></form>',
    )


@router.post("/weekly-note/stop", response_class=HTMLResponse)
async def stop_weekly_note(client_request: Request, token: str = Query("", max_length=200)):
    account_id = await _account_to_stop(client_request, token)
    if not account_id:
        return _unknown_link()
    await weekly_note.stop(account_id)
    return _page(
        "Stopped",
        "<p>Diadi won't send you the weekly note. You can turn it on again in Settings.</p>",
    )
