"""Main application module for the Speaking Meeting Bot API."""

import argparse
import asyncio
import logging
import os
import sys

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse

from app.activity_routes import router as activity_router
from app.coming_up_routes import router as coming_up_router
from app.customer_webhooks import webhooks as customer_webhooks
from app.diadi_auth import router as diadi_auth_router
from app.device_routes import router as device_router
from app.diadi_routes import router as diadi_router
from app.diadi_prep_routes import router as diadi_prep_router
from app.diadi_websockets import diadi_websocket_router
from app.notes_routes import router as notes_router
from app.occasion_routes import router as occasion_router
from app.profile_routes import router as profile_router
from app.stage_routes import router as stage_router
from app.whatsapp_routes import router as whatsapp_router
from app.goals_routes import router as goals_router
from app.analysis_routes import router as analysis_router
from app.coach_routes import router as coach_router
from app.write_routes import router as write_router
from app.middleware import (
    AnonymousSessionMiddleware,
    ReaderTimeMiddleware,
    RequestLoggingMiddleware,
    is_diadi_path,
)
from app.routes import router as app_router
from app.weekly_note_routes import router as weekly_note_router
from app.websockets import websocket_router
from meetingbaas_pipecat.utils.logger import configure_logger
from utils.runtime import build_public_base_url, get_state_dir, parse_cors_origins
from utils.provider_usage_report import replay_loop
from utils.usage_meter import usage_dir
from utils.ngrok import load_ngrok_urls
from core.admin_server import start_admin_server_from_env
from core.drain import is_draining
from utils.pod_routing import pod_name

# Configure logging with the prettier logger
logger = configure_logger()
logger.name = "meetingbaas-api"  # Set logger name after configuring
APP_VERSION = os.getenv("APP_VERSION", "0.1.0")

# Set logging level for pipecat WebSocket client to WARNING to reduce noise
pipecat_ws_logger = logging.getLogger("pipecat.transports.websocket.client")
pipecat_ws_logger.setLevel(logging.WARNING)


def bot_api_enabled() -> bool:
    """Upstream's public bot API (/bots, /personas, the docs).

    A Diadi deploy doesn't use it, and it can spend the server's voice, speech
    and image keys for anyone who sends any MeetingBaas key. Off in production
    unless BOT_API_ENABLED=true; on in local development unless set to false.
    """
    from core.diadi_env import is_development

    configured = os.getenv("BOT_API_ENABLED", "").strip().lower()
    if configured in {"1", "true", "yes"}:
        return True
    if configured in {"0", "false", "no"}:
        return False
    return is_development()


_DOC_PATHS = {"/docs", "/openapi.json", "/redoc", "/docs/oauth2-redirect"}


MAX_DIADI_BODY_BYTES = 256 * 1024
# A file added to a talk (up to 4 MB) arrives base64-encoded, a third larger.
MAX_DIADI_FILE_BODY_BYTES = 6 * 1024 * 1024


def _diadi_body_limit(method: str, path: str) -> int:
    if method == "POST" and path.startswith("/talks/") and path.rstrip("/").endswith("/files"):
        return MAX_DIADI_FILE_BODY_BYTES
    if method == "POST" and path.startswith("/partners/") and path.endswith("/history/export"):
        from core.whatsapp_export import MAX_UPLOAD_BYTES

        # A chat export, base64 in JSON: a third bigger, plus the fields.
        return MAX_UPLOAD_BYTES * 4 // 3 + 64 * 1024
    return MAX_DIADI_BODY_BYTES


async def api_key_middleware(request: Request, call_next):
    """Middleware to check for MeetingBaas API key in headers."""
    path = request.url.path
    # Diadi's requests are small forms; refuse oversized bodies up front.
    if is_diadi_path(path):
        try:
            length = int(request.headers.get("content-length") or 0)
        except ValueError:
            length = 0
        if length > _diadi_body_limit(request.method, path):
            return JSONResponse(status_code=413, content={"detail": "Request too large"})
    if not bot_api_enabled() and not is_diadi_path(path) and (
        path in _DOC_PATHS
        or path.startswith("/bots")
        or path.startswith("/personas")
        or path == "/health/detailed"
    ):
        if path != "/health/detailed" or not _admin_ok(request):
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
    # Skip API key check for docs and openapi endpoints.
    # /webhook is exempt too: MeetingBaas status callbacks (in_call_recording,
    # call_ended, …) don't carry our API key, and the handler only matches the
    # payload's bot_id against bots we launched ourselves. Blocking it meant
    # the ready signal never arrived and every bot sat mute through the full
    # 60s ready-wait timeout before speaking its entry message.
    if request.url.path in ["/docs", "/openapi.json", "/redoc", "/health", "/ready", "/", "/webhook", "/health/detailed"]:
        return await call_next(request)
    # WhatsApp (app/whatsapp_routes.py): WAHA's webhook is authenticated by
    # its HMAC signature, and the linked/not-linked status holds nothing
    # private.
    if request.url.path in ("/whatsapp/webhook", "/whatsapp/status"):
        return await call_next(request)

    # The page that is the facilitator's camera (app/stage_routes.py): opened by
    # MeetingBaas, with a token for its one call.
    if request.url.path == "/stage":
        return await call_next(request)

    # The weekly note (app/weekly_note_routes.py): the scheduler's call carries
    # its own token, and a note's stop link works signed out.
    if request.url.path in ("/weekly-note/send", "/weekly-note/stop"):
        return await call_next(request)

    # Diadi: /talks, /partners and /auth routes are authenticated by the anonymous
    # session cookie (app/middleware.py). A header key is still passed through
    # when present, and starting a talk falls back to the server's
    # MEETING_BAAS_API_KEY.
    if is_diadi_path(request.url.path):
        header_key = request.headers.get("x-meeting-baas-api-key")
        if header_key:
            request.state.api_key = header_key
        return await call_next(request)

    api_key = request.headers.get("x-meeting-baas-api-key")
    if not api_key:
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"message": "Missing MeetingBaas API key in x-meeting-baas-api-key header"},
        )

    # Add the API key to the request state for use in routes
    request.state.api_key = api_key
    return await call_next(request)


class _RedactTokensInAccessLog(logging.Filter):
    """Invite and sign-in tokens ride in query strings (?invite_token=...,
    ?token=...); keep them out of the access log, which anyone with log access
    could otherwise use to open a talk."""

    _pattern = __import__("re").compile(r"((?:invite_)?token=)[^&\s]+")

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and len(record.args) >= 3:
            args = list(record.args)
            if isinstance(args[2], str):
                args[2] = self._pattern.sub(r"\1[redacted]", args[2])
                record.args = tuple(args)
        return True


def _admin_ok(request: Request) -> bool:
    """DIADI_ADMIN_TOKEN in the x-admin-token header opens /health/detailed."""
    import hmac

    expected = os.getenv("DIADI_ADMIN_TOKEN", "")
    given = request.headers.get("x-admin-token", "")
    return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())


def create_app() -> FastAPI:
    """
    Create and configure the FastAPI application.

    Returns:
        A configured FastAPI application
    """
    app = FastAPI(
        title="Speaking Meeting Bot API",
        description="API for deploying AI-powered speaking agents in video meetings. Combines MeetingBaas for meeting connectivity with Pipecat for voice AI processing.",
        version=APP_VERSION,
        contact={
            "name": "Speaking Bot API by MeetingBaas",
            "url": "https://meetingbaas.com",
        },
        openapi_url="/openapi.json",  # Explicitly set the OpenAPI schema URL
        docs_url="/docs",  # Swagger UI path
        # redoc_url="/redoc",  # Explicitly set the ReDoc URL
    )

    # MeetingBaas signs its callbacks with the secret each bot was created
    # with. In production, make one if none is configured, so a forged
    # "call ended" can't end someone's talk. Bots are tied to this process
    # anyway, so a secret that changes on restart loses nothing.
    from core.diadi_env import is_development

    if not is_development() and not os.getenv("WEBHOOK_SECRET"):
        import secrets as _secrets

        os.environ["WEBHOOK_SECRET"] = _secrets.token_urlsafe(32)
        logger.info("WEBHOOK_SECRET not set: generated one for this process")

    from core.diadi_env import production_problems

    for problem in production_problems():
        logger.warning(f"[DIADI] Production setting missing: {problem}")

    access_log = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, _RedactTokensInAccessLog) for f in access_log.filters):
        access_log.addFilter(_RedactTokensInAccessLog())

    # The reader's time zone, innermost: added first.
    app.add_middleware(ReaderTimeMiddleware)

    # Add API key middleware
    app.middleware("http")(api_key_middleware)

    # Diadi: session cookie for /talks, request logging, SQLite lifecycle.
    # Last added runs first, so logging wraps the session middleware.
    app.add_middleware(AnonymousSessionMiddleware)
    app.add_middleware(RequestLoggingMiddleware)

    @app.on_event("startup")
    async def _diadi_db_startup() -> None:
        from core.database import DB_PATH, init_db
        from core.db_backup import Backups, backup_interval, backup_path, restore_if_missing

        # With DIADI_DB_BACKUP_PATH set, a fresh container (a redeploy) starts
        # from the last copy, and copies keep being made while it runs.
        copy_path = backup_path()
        restore_if_missing(DB_PATH, copy_path)
        await init_db()
        if copy_path:
            app.state.diadi_backups = Backups(DB_PATH, copy_path, backup_interval())
            app.state.diadi_backups.start()

    @app.on_event("startup")
    async def _keep_chats_current() -> None:
        # Chats brought in from WhatsApp stay current by themselves.
        from core import chat_store, live_sync

        # Imports a stopped server left half-way can't finish: say so.
        if not chat_store._tasks:
            await chat_store.fail_orphaned_imports()
        await chat_store.fill_media()
        live_sync.start()

    @app.on_event("startup")
    async def _check_text_model() -> None:
        from utils import text_model

        # Kept, or the loop may drop it half-way. Nothing waits for it.
        app.state.text_model_check = asyncio.create_task(text_model.check_at_start())
        named = sorted(text_model.chosen()) if text_model.amazon_set() else []
        if named:
            from core.database import get_db

            marks = ",".join("?" for _ in named)
            cursor = await get_db().execute(
                f"SELECT COUNT(*) FROM partners WHERE id IN ({marks})", named
            )
            (here,) = await cursor.fetchone()
            # How many, never who.
            logger.info(f"[TEXT MODEL] {here} of the {len(named)} chosen are kept here")

    @app.on_event("startup")
    async def _finish_deleting_recordings() -> None:
        # Recordings MeetingBaas hasn't confirmed deleting are asked for again.
        from core import kept_transcripts, recording_deletion

        recording_deletion.start()
        kept_transcripts.start()

    @app.on_event("shutdown")
    async def _diadi_db_shutdown() -> None:
        from core import kept_transcripts, live_sync, recording_deletion
        from core.database import close_db

        await live_sync.stop()
        await recording_deletion.stop()
        await kept_transcripts.stop()

        await close_db()
        backups = getattr(app.state, "diadi_backups", None)
        if backups:
            await backups.stop()

    @app.exception_handler(RequestValidationError)
    async def _validation_error_without_input(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # FastAPI's default 422 echoes the offending input back. Request bodies
        # can carry secrets (credentials.*, mcp.servers[].headers), so return
        # the location, message and type only.
        errors = [
            {k: v for k, v in error.items() if k not in ("input", "ctx")}
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": errors},
        )

    @app.exception_handler(Exception)
    async def _unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        # Log the whole error for us; tell the person something they can act on
        # instead of a bare "Internal Server Error".
        logger.exception(f"Unhandled error on {request.method} {request.url.path}: {exc}")
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "Something went wrong on our side. Try again in a moment."},
        )

    @app.on_event("startup")
    async def _warm_pipecat_imports() -> None:
        # One throwaway --warmup child so real bot spawns don't pay the
        # multi-minute cold import of pipecat/torch/LLM SDKs (see core/process).
        from core.process import start_pipecat_warmup

        start_pipecat_warmup()

    @app.on_event("startup")
    async def _serve_rollout_admin() -> None:
        start_admin_server_from_env()

    @app.on_event("startup")
    async def _replay_unreported_usage() -> None:
        # Usage ledgers the API could not take at call end are sent again
        # from here, long after their bots are forgotten.
        from meetingbaas_pipecat.utils.logger import logger

        asyncio.get_running_loop().create_task(
            replay_loop(usage_dir(get_state_dir()), log=logger.info)
        )

    # Set the server URL for the OpenAPI schema
    app.openapi_schema = None  # Clear any existing schema

    # Override the openapi method to add server information
    def custom_openapi():
        if app.openapi_schema:
            return app.openapi_schema

        openapi_schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
            webhooks=app.webhooks.routes,
        )

        # Ensure we extend, not replace, existing components
        components = openapi_schema.setdefault("components", {})
        security_schemes = components.setdefault("securitySchemes", {})
        security_schemes["ApiKeyAuth"] = {
            "type": "apiKey",
            "in": "header",
            "name": "x-meeting-baas-api-key",
            "description": "MeetingBaas API key for authentication",
        }
        
        schemas = components.setdefault("schemas", {})
        schemas.update(
            {
                "PersonaImageRequest": {
                    "type": "object",
                    "required": ["name", "description"],
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "Name of the persona to generate an image for"
                        },
                        "description": {
                            "type": "string",
                            "description": "Detailed description of the persona's appearance and characteristics"
                        },
                        "gender": {
                            "type": "string",
                            "description": "Gender of the persona (optional)",
                            "enum": ["male", "female", "non-binary"]
                        },
                        "characteristics": {
                            "type": "array",
                            "items": {
                                "type": "string"
                            },
                            "description": "List of specific characteristics or features of the persona"
                        }
                    }
                },
                "PersonaImageResponse": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "Name of the persona"
                        },
                        "image_url": {
                            "type": "string",
                            "description": "URL of the generated image"
                        },
                        "generated_at": {
                            "type": "string",
                            "format": "date-time",
                            "description": "Timestamp when the image was generated"
                        }
                    }
                }
            }
        )

        # Apply security globally
        openapi_schema["security"] = [{"ApiKeyAuth": []}]

        # Update the paths to include the required description parameter
        if "paths" in openapi_schema:
            if "/personas/generate-image" in openapi_schema["paths"]:
                openapi_schema["paths"]["/personas/generate-image"]["post"]["requestBody"] = {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "$ref": "#/components/schemas/PersonaImageRequest"
                            }
                        }
                    }
                }

        openapi_schema["servers"] = [
            {
                "url": "https://speaking.meetingbaas.com",
                "description": "Production server",
            },
            {"url": "/", "description": "Local development server"},
        ]
        app.openapi_schema = openapi_schema
        return app.openapi_schema

    app.openapi = custom_openapi

    # Diadi's deployment used ALLOWED_ORIGINS; it still works as a fallback.
    # The Diadi frontend sends its session cookie, which needs explicit origins.
    cors_origins = parse_cors_origins(
        os.getenv("CORS_ALLOW_ORIGINS") or os.getenv("ALLOWED_ORIGINS")
    )
    allow_credentials = "*" not in cors_origins

    # Add CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=allow_credentials,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Include the routers
    app.include_router(app_router)
    app.include_router(websocket_router)
    app.include_router(diadi_router)
    app.include_router(diadi_prep_router)
    app.include_router(diadi_auth_router)
    app.include_router(device_router)
    app.include_router(diadi_websocket_router)
    app.include_router(whatsapp_router)
    app.include_router(profile_router)
    app.include_router(goals_router)
    app.include_router(coming_up_router)
    app.include_router(activity_router)
    app.include_router(occasion_router)
    app.include_router(analysis_router)
    app.include_router(coach_router)
    app.include_router(write_router)
    app.include_router(notes_router)
    app.include_router(stage_router)
    app.include_router(weekly_note_router)
    # Declared only: the callback_url events, so they appear in the OpenAPI document
    app.webhooks.include_router(customer_webhooks)

    # Add a health endpoint
    # Operational endpoints stay out of the public OpenAPI document (and the
    # generated docs); they are still served.
    @app.get("/health", tags=["system"], include_in_schema=False)
    async def health():
        """Health check endpoint"""
        public_base_url = os.getenv("BASE_URL")
        return {
            "status": "ok",
            "service": "speaking-meeting-bot",
            "version": APP_VERSION,
            "pod": pod_name(),
            "public_base_url": public_base_url,
            "endpoints": [
                {
                    "path": "/bots",
                    "method": "POST",
                    "description": "Create a bot that joins a meeting",
                },
                {
                    "path": "/bots/{bot_id}",
                    "method": "DELETE",
                    "description": "Remove a bot using its bot ID",
                },
                {
                    "path": "/personas/generate-image",
                    "method": "POST",
                    "description": "Generate a persona image",
                },
                {"path": "/", "method": "GET", "description": "API root endpoint"},
                {
                    "path": "/health",
                    "method": "GET",
                    "description": "Health check endpoint",
                },
                {
                    "path": "/ws/{client_id}",
                    "method": "WebSocket",
                    "description": "WebSocket endpoint for client connections",
                },
                {
                    "path": "/pipecat/{client_id}",
                    "method": "WebSocket",
                    "description": "WebSocket endpoint for Pipecat connections",
                },
            ],
        }

    @app.get("/health/detailed", tags=["system"], include_in_schema=False)
    async def health_detailed():
        """Diadi: checks personas and the server's provider keys."""
        from config.validation import validate_api_connectivity, validate_personas

        api_status = await validate_api_connectivity()
        personas_valid, persona_count, _ = validate_personas()
        checks = {
            "personas_loaded": personas_valid,
            "persona_count": persona_count,
            "openai_api": api_status.get("openai", False),
            "cartesia_api": api_status.get("cartesia", False),
            "deepgram_api": api_status.get(
                "deepgram", api_status.get("stt_provider", False)
            ),
        }
        all_ok = all(
            checks[k]
            for k in ("personas_loaded", "openai_api", "cartesia_api", "deepgram_api")
        )
        return {
            "status": "ok" if all_ok else "degraded",
            "service": "speaking-meeting-bot",
            "version": APP_VERSION,
            "checks": checks,
        }

    @app.get("/ready", tags=["system"], include_in_schema=False)
    async def ready(request: Request):
        """Readiness endpoint with externally visible base URL resolution."""
        # Draining: the Service must stop sending new bots here while the
        # live ones finish, so readiness fails on purpose.
        if is_draining():
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "status": "draining",
                    "service": "speaking-meeting-bot",
                    "version": APP_VERSION,
                    "pod": pod_name(),
                },
            )
        return {
            "status": "ready",
            "service": "speaking-meeting-bot",
            "version": APP_VERSION,
            "pod": pod_name(),
            "public_base_url": build_public_base_url(
                request, configured_base_url=os.getenv("BASE_URL")
            ),
            "cors": {
                "allow_origins": cors_origins,
                "allow_credentials": allow_credentials,
            },
        }

    return app


def start_server(host: str = "0.0.0.0", port: int = 7014, local_dev: bool = False):
    """Start the Uvicorn server for the FastAPI application."""
    # If the PORT environment variable is set, use it; otherwise, use the default.
    try:
        server_port = int(os.getenv("PORT", str(port)))
    except ValueError:
        logger.error(
            f"Invalid value for PORT environment variable: {os.getenv('PORT')}. "
            f"Falling back to default port {port}."
        )
        server_port = port
    logger.info(f"Starting server on {host}:{server_port}")

    if local_dev:
        print("\n⚠️ Starting in local development mode")
        # Cache the ngrok URLs at server start
        ngrok_urls = load_ngrok_urls()

        if ngrok_urls:
            print(f"✅ {len(ngrok_urls)} Bot(s) available from Ngrok")
            for i, url in enumerate(ngrok_urls):
                print(f"  Bot {i + 1}: {url}")
        else:
            print(
                "⚠️ No ngrok URLs configured. Using auto-detection for WebSocket URLs."
            )
        print("\n")

    logger.info(f"Starting WebSocket server on {host}:{server_port}")

    # Pass the local_dev flag as a command-line argument to the uvicorn process
    args = [
        sys.executable,
        "-m",
        "uvicorn",
        "app:app",  # Use the app from app/__init__.py
        "--host",
        host,
        "--port",
        str(server_port),
        # Keep websocket peers alive through load spikes: with the 20s default
        # ping timeout, a starved event loop (e.g. while a Pipecat child cold-
        # imports torch) let the audio sockets die with "keepalive ping
        # timeout" mid-warmup. Pings still flow every 20s; peers just get 60s
        # to answer before the connection is declared dead.
        "--ws-ping-interval",
        "20",
        "--ws-ping-timeout",
        "60",
    ]

    if local_dev:
        args.extend(["--reload"])

        # Create a file that uvicorn will read on startup to set LOCAL_DEV_MODE
        with open(".local_dev_mode", "w") as f:
            f.write("true")
    else:
        # Make sure we don't have the flag set if not in local dev mode
        if os.path.exists(".local_dev_mode"):
            os.remove(".local_dev_mode")

    # Use os.execv to replace the current process with uvicorn
    # This way all arguments are directly passed to uvicorn
    os.execv(sys.executable, args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Start the MeetingBaas Bot API server")
    parser.add_argument("--host", default="0.0.0.0", help="Host to bind to")
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("PORT", "7014")), # Read from env var, fallback to 7014
        help="Port to listen on",
    )
    parser.add_argument(
        "--local-dev",
        action="store_true",
        help="Run in local development mode with ngrok",
    )

    args = parser.parse_args()
    start_server(args.host, args.port, args.local_dev)
