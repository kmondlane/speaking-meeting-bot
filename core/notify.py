"""Emails Diadi sends: sign-in links, telling one of a talk's two people
that the other added a follow-up note, and the weekly note (core/weekly_note.py).

A person who wants to hear about new notes leaves an email address on that
talk (opt-in, either person, removable), whether or not they have an account. The email
says only that there is a new note and links back to the talk: the note
itself, and anything else from the talk, never goes in the email.

Sending uses Resend's HTTP API when RESEND_API_KEY and DIADI_EMAIL_FROM are
set; otherwise nothing is sent and the notice is only logged, so the rest of
the app works the same without an email provider. DIADI_APP_URL is the web
app's address for the link (for example https://diadi.example.com).
"""

import os
from datetime import datetime, timedelta
from typing import Optional

from loguru import logger

RESEND_URL = "https://api.resend.com/emails"
# One email per person per talk in this window, however many notes arrive.
THROTTLE = timedelta(minutes=15)


def email_configured() -> bool:
    return bool(os.getenv("RESEND_API_KEY") and os.getenv("DIADI_EMAIL_FROM"))


def due(last_sent_iso: Optional[str], now: Optional[datetime] = None) -> bool:
    """Whether enough time has passed since the last email to this person."""
    if not last_sent_iso:
        return True
    try:
        last = datetime.fromisoformat(last_sent_iso)
    except ValueError:
        return True
    return (now or datetime.utcnow()) - last >= THROTTLE


def follow_up_link(app_url: str, talk_id: str, role: str, invite_token: Optional[str]) -> str:
    """Where the recipient reads the note: the creator's talk page, or the
    partner's invite link (their only way in)."""
    base = app_url.rstrip("/")
    if role == "invitee" and invite_token:
        return f"{base}/invite/{invite_token}"
    return f"{base}/talks/{talk_id}"


def message_for(from_name: str, link: str) -> dict:
    subject = "A new note on what you agreed in Diadi"
    text = (
        f"{from_name} added a note to one of the things you agreed in your Diadi call.\n\n"
        f"Read it and reply here: {link}\n\n"
        "You get this because you asked Diadi to email you about new notes on this call. "
        "You can turn it off on the same page."
    )
    return {"subject": subject, "text": text}


async def _send(
    to_email: str,
    subject: str,
    text: str,
    mail_headers: Optional[dict] = None,
    idempotency_key: Optional[str] = None,
) -> bool:
    import aiohttp

    payload = {
        "from": os.environ["DIADI_EMAIL_FROM"],
        "to": [to_email],
        "subject": subject,
        "text": text,
    }
    if mail_headers:
        payload["headers"] = mail_headers
    headers = {"Authorization": f"Bearer {os.environ['RESEND_API_KEY']}"}
    if idempotency_key:
        # Resend sends once for a key, however often it is asked.
        headers["Idempotency-Key"] = idempotency_key
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                RESEND_URL, json=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=10)
            ) as response:
                if response.status >= 300:
                    logger.warning(f"[DIADI] Email not sent: HTTP {response.status}")
                    return False
                return True
    except Exception as exc:
        logger.warning(f"[DIADI] Email not sent: {exc}")
        return False


async def send_follow_up_notice(to_email: str, from_name: str, link: str) -> bool:
    """Email one person that a new note is waiting. Returns whether it was sent."""
    message = message_for(from_name, link)
    if not email_configured():
        logger.info("[DIADI] Follow-up email skipped: no email provider configured")
        return False
    return await _send(to_email, message["subject"], message["text"])


def sign_in_message(link: str) -> dict:
    return {
        "subject": "Your Diadi sign-in link",
        "text": (
            f"Use this link to sign in to Diadi: {link}\n\n"
            "It works once and stops working after 15 minutes. "
            "If you didn't ask to sign in, you can ignore this email."
        ),
    }


def email_change_message(link: str) -> dict:
    return {
        "subject": "Confirm your new Diadi email address",
        "text": (
            f"Someone asked to move a Diadi account to this address. To confirm, open: {link}\n\n"
            "It works once and stops working after 15 minutes. "
            "If it wasn't you, ignore this email and nothing changes."
        ),
    }


def email_changed_message(new_email: str) -> dict:
    return {
        "subject": "Your Diadi email address changed",
        "text": (
            f"Your Diadi account now signs in with {new_email}. "
            "If you didn't make this change, sign in with that address or contact the "
            "person who runs your Diadi."
        ),
    }


async def send_message(to_email: str, message: dict) -> bool:
    if not email_configured():
        logger.info("[DIADI] Email skipped: no email provider configured")
        return False
    return await _send(to_email, message["subject"], message["text"])


async def send_sign_in_link(to_email: str, link: str) -> bool:
    """Email a sign-in link. Returns whether it was sent."""
    if not email_configured():
        logger.info("[DIADI] Sign-in email skipped: no email provider configured")
        return False
    message = sign_in_message(link)
    return await _send(to_email, message["subject"], message["text"])


async def send_weekly_note(
    to_email: str, message: dict, stop_link: str, idempotency_key: str
) -> bool:
    """The weekly note, with the headers a mail program needs to offer its own
    one-click unsubscribe (RFC 8058)."""
    if not email_configured():
        return False
    return await _send(
        to_email,
        message["subject"],
        message["text"],
        mail_headers={
            "List-Unsubscribe": f"<{stop_link}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
        idempotency_key=idempotency_key,
    )
