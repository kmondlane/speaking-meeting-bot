"""Run the real Diadi backend with stand-ins for the outside services.

Everything Diadi itself does runs for real: the routes, the session cookie,
accounts and sign-in links, the talk store and its SQLite database, the
backup and restore, the websockets, balance tracking and the intervention
engine. Only the calls that leave the server are replaced:

- MeetingBaas: creating the meeting bot and asking it to leave.
- The Pipecat bot process (speech-to-text, the voice, the model that
  talks). The browser test plays the bot over the real /pipecat websocket.
- OpenAI, for the summary: a fixed answer in the shape the real one has.
- Email: in development nothing is sent and the sign-in link comes back to
  the page, which is the app's own behaviour without an email provider. With
  STANDIN_EMAIL_PORT set (the production run), the app sends real Resend API
  requests to a local inbox on that port instead of api.resend.com, and the
  test reads the links out of the mail, as a person would.

Run with the project's environment, for example:
    DIADI_DB_PATH=/tmp/run/diadi.db CORS_ALLOW_ORIGINS=http://localhost:3000 \
        poetry run python e2e/standin_server.py
"""

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ.setdefault("DIADI_ENV", "development")
os.environ.setdefault("OPENAI_API_KEY", "standin-openai-key")
os.environ.setdefault("MEETING_BAAS_API_KEY", "standin-meetingbaas-key")
# The token the bot process shows on /pipecat; the test plays the bot.
os.environ.setdefault("PIPECAT_INTERNAL_TOKEN", "standin-pipecat-token")

SUMMARY = {
    "consensus_summary": (
        "You agreed to launch on March 3 and to check in every Friday until then."
    ),
    "action_items": ["Alice drafts the launch plan by Friday"],
    "key_agreements": [
        {"title": "Launch on March 3", "description": "Both want the date fixed now."},
        {"title": "Friday check-ins", "description": "Fifteen minutes, every Friday."},
    ],
}


class _Completions:
    async def create(self, **_kwargs):
        content = json.dumps(SUMMARY)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


class _Inbox(BaseHTTPRequestHandler):
    """Stands in for Resend: POST /emails as Resend takes it; GET /emails?to=
    lists what was sent to an address, newest last."""

    sent: list = []
    lock = threading.Lock()

    def _json(self, status: int, body) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if not (self.headers.get("Authorization") or "").startswith("Bearer "):
            return self._json(401, {"message": "Missing API key"})
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        for key in ("from", "to", "subject", "text"):
            if not body.get(key):
                return self._json(422, {"message": f"Missing {key}"})
        with self.lock:
            self.sent.append(body)
            mail_id = f"standin-{len(self.sent)}"
        self._json(200, {"id": mail_id})

    def do_GET(self):
        to = parse_qs(urlparse(self.path).query).get("to", [""])[0].lower()
        with self.lock:
            mails = [m for m in self.sent if to in [t.lower() for t in m["to"]]]
        self._json(200, mails)

    def log_message(self, *_args):
        pass


def start_inbox(port: int) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port), _Inbox)
    threading.Thread(target=server.serve_forever, daemon=True).start()


def main() -> None:
    import uvicorn
    from datetime import timedelta

    from core.intervention_engine import InterventionEngine

    # Time shortcut: the facilitator stays quiet for a talk's first three
    # minutes; here that is five seconds so the nudges can be checked.
    InterventionEngine.FIRST_MINUTES_QUIET = timedelta(seconds=5)

    stand_ins = [
        patch("config.validation.run_startup_validation"),
        patch("core.process.start_pipecat_warmup"),
        patch("app.main.start_admin_server_from_env"),
        patch("app.main.replay_loop", new=AsyncMock()),
        patch("app.routes._poll_bot_admission", new=AsyncMock()),
        # The check that asks OpenAI whether the server's key works.
        patch("app.routes.llm_key_rejected", new=AsyncMock(return_value=False)),
        patch("app.routes.create_meeting_bot", return_value="standin-bot"),
        patch("app.routes.start_pipecat_process", return_value=MagicMock(pid=0)),
        patch("core.process.terminate_process_gracefully", return_value=True),
        patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True),
    ]
    inbox_port = os.environ.get("STANDIN_EMAIL_PORT")
    if inbox_port:
        os.environ.setdefault("RESEND_API_KEY", "standin-resend-key")
        os.environ.setdefault("DIADI_EMAIL_FROM", "Diadi <hello@example.com>")
        start_inbox(int(inbox_port))
        stand_ins.append(patch("core.notify.RESEND_URL", f"http://127.0.0.1:{inbox_port}/emails"))
    for stand_in in stand_ins:
        stand_in.start()

    from app.services.summary_service import summary_service

    summary_service.client = SimpleNamespace(chat=SimpleNamespace(completions=_Completions()))

    from app.main import create_app

    app = create_app()

    # Stand-in only: the API never shows a talk's bot ids, so the test asks
    # here which bot socket to play.
    @app.get("/_standin/talks/{talk_id}/bot", include_in_schema=False)
    async def standin_bot_for(talk_id: str):
        from core.talk_store import get_talk_async

        talk = await get_talk_async(talk_id)
        return {"client_id": talk.client_id if talk else None}

    port = int(os.environ.get("PORT", "7014"))
    host = os.environ.get("STANDIN_HOST", "127.0.0.1")
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
