"""Deployment settings Diadi reads from the environment.

Production is the default. Development behaviour (a sign-in link shown on the
page when no email provider is set, non-Secure cookies, test-only shortcuts)
only turns on with DIADI_ENV=development, so a deploy that forgets the
variable is safe rather than open.
"""

import os
import socket
from typing import Optional

from utils import text_model


def is_development() -> bool:
    return os.getenv("DIADI_ENV", "production").strip().lower() == "development"


def deployment() -> str:
    """Which copy of Diadi this is: DIADI_DEPLOYMENT, else the Cloud Run
    service's name, else this machine's.

    A database can be copied from one deployment to another, so what only the
    maker may act on (deleting a recording) is written down with this.
    """
    for name in ("DIADI_DEPLOYMENT", "K_SERVICE"):
        value = os.getenv(name, "").strip()
        if value:
            return value
    return f"local:{socket.gethostname()}"


def cookie_samesite() -> str:
    """SameSite for the session cookie.

    Lax when the web app reaches the API through its own /api proxy (the
    deploy default, and what Safari needs); None only when the browser calls a
    backend on another site directly.
    """
    configured = os.getenv("DIADI_COOKIE_SAMESITE", "").strip().lower()
    if configured in {"lax", "strict", "none"}:
        return configured
    return "lax" if is_development() else "none"


def app_url() -> Optional[str]:
    """The web app's public address, for links in emails and invites."""
    url = os.getenv("DIADI_APP_URL", "").strip().rstrip("/")
    return url or None


def _trusted_proxy_hops() -> int:
    try:
        return max(1, int(os.getenv("DIADI_TRUSTED_PROXY_HOPS", "1")))
    except ValueError:
        return 1


def client_ip(headers, scope_client) -> str:
    """The caller's address, for rate limits.

    Cloud Run appends the address it saw to X-Forwarded-For, so the entries a
    caller writes themselves come first and the trustworthy ones last. With
    the web app's proxy in front there is one more hop, set by
    DIADI_TRUSTED_PROXY_HOPS=2.
    """
    forwarded = headers.get("x-forwarded-for", "") if headers is not None else ""
    entries = [part.strip() for part in forwarded.split(",") if part.strip()]
    hops = _trusted_proxy_hops()
    if len(entries) >= hops:
        return entries[-hops]
    if entries:
        return entries[0]
    if scope_client:
        try:
            return str(scope_client[0])
        except (TypeError, IndexError):
            return str(scope_client)
    return "unknown"


def loggable_url(url: str) -> str:
    """A meeting link as it may appear in logs: the host only. Zoom and Teams
    links carry passcodes and meeting ids that shouldn't sit in log storage."""
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(url or "")
    except ValueError:
        return "<invalid url>"
    return f"{parts.scheme}://{parts.hostname}/..." if parts.hostname else "<no host>"


def production_problems() -> list[str]:
    """Settings a public deployment needs, each with what breaks without it.
    Logged as warnings at startup; see docs/diadi-deploy.md."""
    if is_development():
        return []
    problems = []
    needs = {
        "MEETING_BAAS_API_KEY": "the facilitator can't join meetings",
        "OPENAI_API_KEY": "the facilitator can't think or write summaries",
        "DEEPGRAM_API_KEY": "the facilitator can't hear",
        "CARTESIA_API_KEY": "the facilitator can't speak",
        "DIADI_APP_URL": "invite and sign-in links can't be made (503)",
        "BASE_URL": "MeetingBaas can't reach the bot's audio or webhook",
    }
    for name, effect in needs.items():
        if not os.getenv(name, "").strip():
            problems.append(f"{name} is not set: {effect}")
    # Without a key the line above says so already.
    for said in dict.fromkeys(
        (text_model.problem(), text_model.amazon_problem(), text_model.ending())
    ):
        if said and said != "OPENAI_API_KEY is not set":
            problems.append(said)
    if not (os.getenv("RESEND_API_KEY") and os.getenv("DIADI_EMAIL_FROM")):
        problems.append(
            "RESEND_API_KEY or DIADI_EMAIL_FROM is not set: nobody can sign in, "
            "and follow-up emails aren't sent"
        )
    if not os.getenv("DIADI_DB_BACKUP_PATH"):
        problems.append(
            "DIADI_DB_BACKUP_PATH is not set: talks and accounts are lost on every "
            "deploy or restart"
        )
    return problems
