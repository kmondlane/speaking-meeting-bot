"""The page that is the facilitator's camera on Google Meet and Teams.

MeetingBaas opens ``/stage?token=...`` in a browser of its own and streams it
into the call as the bot's video and voice
(https://docs.meetingbaas.com/api-v2/meeting-agents/output-media). The page
follows ``/stage/feed`` for the card to show and the audio to play. The token
is made for one call and stops working when that call ends (core/stage.py).
"""

import asyncio
import base64
import json
import secrets
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, PlainTextResponse

from core import stage
from meetingbaas_pipecat.utils.logger import logger

router = APIRouter(include_in_schema=False)

_HERE = Path(__file__).parent / "stage"
TOKEN_WAIT_SECS = 10.0


@lru_cache(maxsize=1)
def _template() -> str:
    """The page with its fonts inside it, so it draws from one request."""
    page = (_HERE / "page.html").read_text(encoding="utf-8")
    for slot, name in (("MANROPE", "manrope"), ("NOTO_SERIF", "noto-serif")):
        font = (_HERE / "fonts" / f"{name}-latin.woff2").read_bytes()
        data = "data:font/woff2;base64," + base64.b64encode(font).decode()
        page = page.replace("{{" + slot + "}}", data)
    return page


def page_html(nonce: str) -> str:
    """The page, with the nonce its one script runs under."""
    return _template().replace("{{NONCE}}", nonce)


@router.get("/stage")
async def stage_page(token: str = ""):
    """The camera page for one bot."""
    if stage.client_for_token(token) is None:
        return PlainTextResponse("Not Found", status_code=404)
    nonce = secrets.token_urlsafe(16)
    return HTMLResponse(
        page_html(nonce),
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Robots-Tag": "noindex",
            "Content-Security-Policy": (
                "default-src 'none'; img-src https:; font-src data:; "
                f"style-src 'unsafe-inline'; script-src 'nonce-{nonce}'; "
                "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"
            ),
        },
    )


@router.websocket("/stage/feed")
async def stage_feed(websocket: WebSocket):
    """The card to show and the voice to play, for the page that sends its token."""
    await websocket.accept()
    client_id = None
    try:
        first = await asyncio.wait_for(websocket.receive_text(), TOKEN_WAIT_SECS)
        client_id = stage.client_for_token(str(json.loads(first).get("token") or ""))
    except (asyncio.TimeoutError, ValueError, AttributeError, KeyError):
        pass
    except WebSocketDisconnect:
        return
    if client_id is None:
        await websocket.close(code=4004, reason="Not Found")
        return
    logger.info(f"[STAGE] Camera page connected for client {client_id}")
    try:
        await stage.open_page(client_id, websocket)
        while True:
            # The page sends nothing more; this waits for it to go.
            await websocket.receive_text()
    except WebSocketDisconnect:
        logger.info(f"[STAGE] Camera page disconnected for client {client_id}")
    finally:
        stage.close_page(client_id, websocket)
