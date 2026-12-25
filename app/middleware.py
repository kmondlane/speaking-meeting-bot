"""Middleware for anonymous user sessions and request logging.

Sets a browser cookie to identify returning visitors without requiring login.
Each visitor gets a unique session token stored in SQLite.
"""

import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from core.database import create_user_session, get_user_session, touch_user_session
from core.diadi_env import cookie_samesite, is_development
from meetingbaas_pipecat.utils.logger import logger

COOKIE_NAME = "diadi_session"
COOKIE_MAX_AGE = 60 * 60 * 24 * 365  # 1 year
COOKIE_PATH = "/"
COOKIE_HTTPONLY = True

# Secure cookies unless DIADI_ENV=development (localhost over plain http).
# Production is the default, so a deploy that forgets DIADI_ENV stays safe.
_is_dev = is_development()
COOKIE_SECURE = not _is_dev
# Lax when the web app reaches the API through its own /api proxy (same site,
# which Safari requires); None only for a backend called directly from
# another site. See core/diadi_env.cookie_samesite.
COOKIE_SAMESITE = cookie_samesite()
if COOKIE_SAMESITE == "none" and not COOKIE_SECURE:
    COOKIE_SAMESITE = "lax"

# Paths that skip session handling
SKIP_PATHS = frozenset({
    "/health",
    "/health/detailed",
    "/docs",
    "/openapi.json",
    "/redoc",
})


def is_diadi_path(path: str) -> bool:
    """Diadi's product routes, authenticated by the anonymous session cookie."""
    return (
        path.startswith("/talks")
        or path == "/partners"
        or path.startswith("/partners/")
        or path.startswith("/auth/")
        # Your profile and settings.
        or path.startswith("/me/")
        # Linking this Diadi's WhatsApp, for its signed-in owner.
        or path == "/whatsapp/link"
        or path.startswith("/whatsapp/link/")
        # Bringing people in from that WhatsApp, for the same owner.
        or path in ("/whatsapp/chats", "/whatsapp/contacts", "/whatsapp/picture", "/whatsapp/import")
        # Your talks' goals, and the ones Diadi proposes.
        or path == "/goals"
        or path.startswith("/goals/")
        # Whether anything behind your people's statuses changed.
        or path == "/people/changes"
        # What needs your attention, across everyone.
        or path == "/coming-up"
        or path.startswith("/coming-up/")
        # Who you wished well for a holiday.
        or path == "/occasions"
        or path.startswith("/occasions/")
        # Messages and calls per day, across everyone.
        or path == "/activity"
        # Every talk file you can see, by person.
        or path == "/artifacts"
        # The home screen's line about each chat you keep.
        or path in ("/chats/glances", "/chats/suggestion-counts")
        or path == "/whatsapp/manage"
        or path.startswith("/whatsapp/manage/")
    )


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Log method, path, status code, and duration for each HTTP request."""

    SKIP_PATHS = frozenset({"/health", "/health/detailed"})

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if request.url.path in self.SKIP_PATHS:
            return await call_next(request)

        if request.headers.get("upgrade", "").lower() == "websocket":
            return await call_next(request)

        if request.method == "OPTIONS":
            return await call_next(request)

        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = (time.perf_counter() - start) * 1000

        logger.info(
            f"{request.method} {request.url.path} -> {response.status_code} ({duration_ms:.0f}ms)"
        )
        return response


# How stale a session's last_seen_at may get before a request refreshes it.
# Refreshing on every request meant a SQLite write and commit for each one,
# and the talk, invite and import pages poll every few seconds. Nothing
# needs last_seen_at finer than this.
TOUCH_INTERVAL = timedelta(minutes=5)


def needs_touch(last_seen_at: Optional[str], now: datetime) -> bool:
    """Whether a session last seen at this ISO time should be refreshed.

    A missing or unreadable time is refreshed, so a bad row fixes itself."""
    if not last_seen_at:
        return True
    try:
        seen = datetime.fromisoformat(last_seen_at)
    except ValueError:
        return True
    if seen.tzinfo is None:
        seen = seen.replace(tzinfo=timezone.utc)
    return now - seen >= TOUCH_INTERVAL


class AnonymousSessionMiddleware(BaseHTTPMiddleware):
    """Middleware that assigns an anonymous session cookie to every visitor."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        # Only Diadi's /talks and /partners routes use the session; the upstream
        # bot API (/bots, /personas, /webhook, ...) is keyed by API key instead.
        if not is_diadi_path(request.url.path) or request.url.path in SKIP_PATHS:
            return await call_next(request)

        # Skip for CORS preflight requests (handled by CORSMiddleware)
        if request.method == "OPTIONS":
            return await call_next(request)

        # Skip for WebSocket upgrade requests (cookies are read from
        # the initial handshake headers, not via middleware)
        if request.headers.get("upgrade", "").lower() == "websocket":
            return await call_next(request)

        session_id = request.cookies.get(COOKIE_NAME)
        needs_cookie = False
        account_id = None

        if session_id:
            # Validate the session exists in DB
            existing = await get_user_session(session_id)
            if existing:
                # Valid session: refresh last_seen, at most every few minutes
                if needs_touch(existing.get("last_seen_at"), datetime.now(timezone.utc)):
                    await touch_user_session(session_id)
                account_id = existing.get("account_id")
            else:
                # Cookie references a deleted/invalid session — create new
                session_id = str(uuid.uuid4())
                await create_user_session(session_id)
                needs_cookie = True
                logger.debug(f"Replaced invalid session cookie with {session_id}")
        else:
            # No cookie — first visit
            session_id = str(uuid.uuid4())
            await create_user_session(session_id)
            needs_cookie = True
            logger.debug(f"Created new anonymous session {session_id}")

        # Attach to request state so routes can access it. account_id is set
        # once this browser has signed in with an email link.
        request.state.user_session_id = session_id
        request.state.account_id = account_id

        response = await call_next(request)

        # A route that set its own session (signing in or out) wins.
        route_set_session = any(
            value.startswith(f"{COOKIE_NAME}=")
            for value in response.headers.getlist("set-cookie")
        )
        if needs_cookie and not route_set_session:
            response.set_cookie(
                key=COOKIE_NAME,
                value=session_id,
                max_age=COOKIE_MAX_AGE,
                path=COOKIE_PATH,
                httponly=COOKIE_HTTPONLY,
                samesite=COOKIE_SAMESITE,
                secure=COOKIE_SECURE,
            )

        return response


# The header the web app sends its time zone in ("Europe/London").
TIME_ZONE_HEADER = b"x-diadi-time-zone"


class ReaderTimeMiddleware:
    """Note the reader's time zone, from the header the web app sends with
    every request, for this request and any read it starts: a suggested
    message's moment ends with the reader's own day (core/moments.py).
    Plain ASGI, so the note reaches the route as it is."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            from core import moments

            zone = dict(scope.get("headers") or []).get(TIME_ZONE_HEADER)
            moments.set_zone(zone.decode("latin-1", "ignore") if zone else None)
        await self.app(scope, receive, send)
