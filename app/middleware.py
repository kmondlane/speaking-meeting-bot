"""Middleware for browser sessions and request logging.

Every visitor's browser gets a session cookie, signed in or not. What the
cookie is, how long it lasts and what ends it: core/sessions.py.
"""

import time
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import urlsplit

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import JSONResponse

from core import sessions
from core.diadi_env import cookie_samesite, is_development
from meetingbaas_pipecat.utils.logger import logger

COOKIE_NAME = "diadi_session"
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

# Set on the answer to a browser whose sign-in ended without its doing (signed
# out from another device, or past a limit), so the page asks for a new one.
SIGNED_OUT_HEADER = "X-Diadi-Signed-Out"


def set_session_cookie(response: Response, token: str, lasts: timedelta) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=int(lasts.total_seconds()),
        path=COOKIE_PATH,
        httponly=COOKIE_HTTPONLY,
        samesite=COOKIE_SAMESITE,
        secure=COOKIE_SECURE,
    )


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


def sent_by_another_site(request: Request) -> bool:
    """A page of some other site sending a form or a call here. Browsers say so
    themselves (Sec-Fetch-Site), and only Diadi's own pages change anything.
    Links from elsewhere (GET) are fine. With SameSite=None the web app itself
    is on another site, and the CORS list decides.

    Older browsers don't say. There an Origin that isn't Diadi's tells, when no
    cookie came along: SameSite keeps it back on a call from elsewhere, while
    Diadi's own pages have one before they change anything."""
    if COOKIE_SAMESITE == "none" or request.method in ("GET", "HEAD"):
        return False
    said = request.headers.get("sec-fetch-site")
    if said:
        return said == "cross-site"
    origin = request.headers.get("origin")
    return bool(origin) and COOKIE_NAME not in request.cookies and not _is_diadis(origin, request)


def _is_diadis(origin: str, request: Request) -> bool:
    """Whether an Origin is the address this request was sent to, or one the
    web app is known by."""
    from app.diadi_websockets import _origin_allowed

    asked = {request.headers.get("host"), request.headers.get("x-forwarded-host")}
    return urlsplit(origin).netloc in asked or _origin_allowed(origin)


class AnonymousSessionMiddleware(BaseHTTPMiddleware):
    """Middleware that finds, or starts, the session of every visitor's browser."""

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

        # Before any session is looked up or started.
        if sent_by_another_site(request):
            return JSONResponse({"detail": "Open Diadi to do this"}, status_code=403)

        cookie = request.cookies.get(COOKIE_NAME)
        user_agent = request.headers.get("user-agent")
        found = await sessions.find(cookie)
        session = found.session
        account_id = None
        # A cookie to hand out with the answer, and for how long.
        token, lasts = None, sessions.ANONYMOUS_COOKIE

        if session:
            session_id = session["id"]
            account_id = session["account_id"]
            # Used: refresh last_seen, at most every few minutes
            if needs_touch(session["last_seen_at"], datetime.now(timezone.utc)):
                await sessions.touch(session_id)
            token = await sessions.move(session, cookie, user_agent)
            lasts = sessions.cookie_age(session)
        else:
            # A first visit, or a cookie that opens nothing any more.
            session_id, token = await sessions.start()
            if found.just_now:
                token = None

        # Attach to request state so routes can access it. account_id is set
        # once this browser has signed in with an email link.
        request.state.user_session_id = session_id
        request.state.account_id = account_id

        response = await call_next(request)

        # A route that set its own session (signing in or out) wins, and so
        # does one that did while this request was still being answered.
        route_set_session = any(
            value.startswith(f"{COOKIE_NAME}=")
            for value in response.headers.getlist("set-cookie")
        )
        if token and session and not route_set_session:
            now_is = await sessions.by_id(session_id)
            if now_is and now_is["ended_at"]:
                token = None
        if token and not route_set_session:
            set_session_cookie(response, token, lasts)
        if found.ended in sessions.NOT_BY_THIS_BROWSER:
            response.headers[SIGNED_OUT_HEADER] = "1"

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
