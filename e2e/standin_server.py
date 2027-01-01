"""Run the real Diadi backend with stand-ins for the outside services.

Everything Diadi itself does runs for real: the routes, the session cookie,
accounts and sign-in links, the talk store and its SQLite database, the
backup and restore, the websockets, balance tracking and the intervention
engine. Only the calls that leave the server are replaced:

- MeetingBaas: creating the meeting bot, asking it to leave, what it says of
  the bot afterwards, the transcript file, and deleting a recording.
- The Pipecat bot process (speech-to-text, the voice, the model that
  talks). The browser test plays the bot over the real /pipecat websocket.
- OpenAI, for the summary written from a call's transcript
  (app/services/summary_service.py): one agreement and one action quoting the
  stand-in transcript, and one agreement nobody said, which must be dropped.
- OpenAI, for reading an imported chat (core/chat_analysis.py): an answer that
  cites the messages it was given, by the ids in the prompt. And for
  drafting and checking a message (core/message_drafts.py).
- Email: in development nothing is sent and the sign-in link comes back to
  the page, which is the app's own behaviour without an email provider. With
  STANDIN_EMAIL_PORT set (the production run), the app sends real Resend API
  requests to a local inbox on that port instead of api.resend.com, and the
  test reads the links out of the mail, as a person would.
- WhatsApp: with STANDIN_WAHA_PORT set, a local stand-in for WAHA (the
  WhatsApp gateway, docs/diadi-whatsapp.md) answers its HTTP API on that
  port, checks the API key, and records what Diadi asked of it. It answers
  group members as WhatsApp LIDs, as the GOWS engine often does, so the
  number lookups run too. GET /_standin/calls lists the calls; POST
  /_standin/incoming signs a message event with the webhook key and posts it
  to the backend, as WAHA does when someone writes in the group (or, with
  chat_id, in a one-to-one chat, which live sync then reads again; with call
  too, they call instead; with react_to, they react to that message). POST
  /_standin/choose names the one person to have Gemma at Amazon, or nobody, and
  POST /_standin/risk whether a read says someone may be at risk. No real
  WhatsApp service is involved.

Run with the project's environment, for example:
    DIADI_DB_PATH=/tmp/run/diadi.db CORS_ALLOW_ORIGINS=http://localhost:3000 \
        poetry run python e2e/standin_server.py
"""

import base64
import hashlib
import hmac
import json
import os
import re
import sys
import threading
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ.setdefault("DIADI_ENV", "development")
os.environ.setdefault("OPENAI_API_KEY", "standin-openai-key")
os.environ.setdefault("MEETING_BAAS_API_KEY", "standin-meetingbaas-key")
# The token the bot process shows on /pipecat; the test plays the bot.
os.environ.setdefault("PIPECAT_INTERNAL_TOKEN", "standin-pipecat-token")

# Gemma at Amazon (docs/diadi-gemma.md), for the one person POST /_standin/choose
# names. The stand-ins below answer for it, so nothing is signed in to or sent.
GEMMA = {
    "DIADI_TEXT_MODEL": "google.gemma-4-31b",
    "DIADI_TEXT_MODEL_URL": "https://bedrock-mantle.us-east-2.api.aws/openai/v1",
    "DIADI_SAFETY_MODEL": "google.gemma-4-26b-a4b",
    "DIADI_BEDROCK_PROJECT": "proj_madeup",
    "DIADI_AWS_ROLE": "arn:aws:iam::000000000000:role/diadi-made-up",
}


# Whether the reads of chats say that someone may be at risk.
_AT_RISK = {"said": False}


def _choose(partner_id: str) -> None:
    """As a deploy with that list would have it; nobody: as without any of it."""
    for name, value in {**GEMMA, "DIADI_GEMMA_PEOPLE": partner_id}.items():
        if partner_id:
            os.environ[name] = value
        else:
            os.environ.pop(name, None)


def _second_model(asked: dict):
    """The second model's answer, when it is the one asked: a yes names the
    last message."""
    if asked["model"] != GEMMA["DIADI_SAFETY_MODEL"]:
        return None
    said = _AT_RISK["said"]
    last = re.findall(r"^(m\d+) ", asked["messages"][1]["content"], re.MULTILINE)[-1:]
    message = SimpleNamespace(content=json.dumps({"safety": said, "cites": last if said else []}))
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


class _ChatRead:
    """Stands in for the model reading a chat: cites the first and last
    messages it was given, so the citations point at real messages."""

    async def create(self, **kwargs):
        import asyncio
        from datetime import datetime

        # A real model takes seconds; STANDIN_READ_DELAY shows the loading
        # states when looking by hand. The walk leaves it unset.
        await asyncio.sleep(float(os.environ.get("STANDIN_READ_DELAY", "0")))
        if checked := _second_model(kwargs):
            return checked
        ids = re.findall(r"^(m\d+) ", kwargs["messages"][1]["content"], re.MULTILINE)
        first, last = ids[:1], ids[-1:]
        # A goal must name something from the message it cites.
        sunday = re.findall(
            r"^(m\d+) .*Sunday", kwargs["messages"][1]["content"], re.MULTILINE
        )[-1:] or last
        answer = {
            "insight": {"text": "Plans with the kids come up most between you.", "cites": first + last},
            "focus": {"title": "Sunday plans", "text": "Agree the next family Sunday early.", "cites": last},
            "next_steps": [
                {
                    "title": "Fix a regular Sunday",
                    "why": "Sundays keep coming up, and settling one saves the back and forth.",
                    "way": "message",
                    "goal": "Agree on a regular Sunday together",
                    "cites": sunday,
                }
            ],
            "summary": {"text": "You make plans together, often about the kids.", "cites": first + last},
            "proposed_goal": {
                "goal": "Agree on a regular Sunday together",
                "why": "It keeps coming up.",
                "cites": sunday,
            },
            "keep_in_mind": [
                {"text": "Dana plans ahead and likes to know the time.", "cites": last, "health": False},
                # What a model that missed the rule might say: it must never show.
                {"text": "Dana is allergic to nuts.", "cites": first, "health": False},
            ],
            "getting_on": [
                {
                    "kind": "works",
                    "text": "Giving Dana a time as well as a day settles plans quickly.",
                    "cites": last,
                    "health": False,
                },
                # As above: only the word list stands between this and the page.
                {"kind": "careful", "text": "Go gently, Dana is in therapy.", "cites": first, "health": False},
            ],
            # A date written out in full, as the walk has Dana write one.
            "dates": [
                {
                    "title": what,
                    "date": datetime.strptime(said, "%d %B %Y").date().isoformat(),
                    "said": said,
                    "yearly": False,
                    "cites": [short],
                    "health": False,
                }
                for short, what, said in re.findall(
                    r"^(m\d+) \[[^]]*\] \w+: (.+?) is on (\d{1,2} [A-Z][a-z]+ \d{4})",
                    kwargs["messages"][1]["content"],
                    re.MULTILINE,
                )
            ],
            "moments": [{"title": "Sunday plans", "text": "Dana checked Sunday was still on.", "cites": last}],
            "relationship": {
                "tag": "Family",
                "context": "Family. We plan Sundays with the kids together.",
                "cites": first,
            },
            # A message to send next, only once there is that question to answer.
            "suggestions": [
                {
                    "kind": "reply",
                    "reason": "Dana asked if Sunday is still on, and there's no reply yet.",
                    "draft": "Yes, still on for Sunday! We'll bring the kids.",
                    "goal": None,
                    "cites": last,
                }
            ]
            if re.search(
                rf"^{''.join(last)} .*still on for 11",
                kwargs["messages"][1]["content"],
                re.MULTILINE,
            )
            else [],
            "heated": False,
            "safety": _AT_RISK["said"],
        }
        content = json.dumps(answer)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


# A message of the reader's own, as typed and as it should come back.
OWN_WORDS = (
    "Happy New Year, Dana! Youve been like a sister to me this year. I love you and cant wait "
    "for the lake. singing in the car and geting lost."
)
OWN_RIGHT = (
    "Happy New Year, Dana! You've been like a sister to me this year. I love you and can't wait "
    "for the lake, singing in the car and getting lost."
)


def _own_words(user: str):
    """What the model answers for a message the reader wrote themselves."""

    def way(text, why):
        return {"text": text, "why": why, "uses": []}

    base = {"wrote": "message", "vague": False, "live": None, "missing": None, "safety": False}
    if "geting lost" in user:
        if "has seen these" in user:
            return base | {
                "corrected": OWN_RIGHT,
                "drafts": [
                    way(
                        "Dana, happy New Year! What a year of you being a sister to me. I love you. "
                        "Next stop the lake, singing all the way in the car and getting lost.",
                        "Livelier",
                    )
                ],
            }
        return base | {
            "corrected": OWN_RIGHT,
            "drafts": [
                # Shorter and plainer, with what mattered gone: it must never show.
                way("Happy New Year, Dana! Can't wait for the lake!", "Shorter"),
                # With a label that isn't true.
                way(
                    "Happy New Year, lovely Dana! You really have been a sister to me this year, and I "
                    "love you. Roll on the lake, the singing in the car and getting lost together!",
                    "Suggests a day",
                ),
            ],
        }
    if "I baked it we good" in user:
        # Without what it was started from, all this one can do is ask.
        known = "The messages it rests on" in user
        return base | {
            "vague": not known,
            "corrected": "I baked it, we're good",
            "missing": None if known else "What did you bake?",
            "drafts": [way("I baked the lemon cake, we're all good!", "Says what")] if known else [],
        }
    return None


def _on_topics(user: str):
    """What the model answers with two topics switched on: one message for both."""
    if not ("The topics the reader switched on:" in user and "lemon" in user and "Sunday" in user):
        return None
    base = {"wrote": "message", "vague": False, "live": None, "missing": None, "safety": False}

    def way(text, why):
        return {"text": text, "why": why, "uses": []}

    if "Hope the new flat isnt too cold" in user:
        return base | {
            "corrected": "Hope the new flat isn't too cold",
            "drafts": [
                way("Hope the new flat isn't too cold. Lemon cake it is, and see you Sunday at 11", "Takes up both"),
            ],
        }
    return base | {
        "wrote": "note",
        "drafts": [
            way("Lemon cake it is, I'll bake it. See you Sunday at 11", "Plain"),
            way("Can't wait for Sunday at 11, and for lemon cake", "Livelier"),
        ],
    }


def _changed(user: str) -> str:
    """The message, changed the way the reader asks: only that."""
    text = re.search(r"^The message: (.*?)\nWhat the reader asks", user, re.DOTALL | re.MULTILINE).group(1)
    how = user.split("asks you to change in it: ", 1)[1]
    if "free after 3" in how:
        return f"{text}. I'm free after 3"
    if "warmer" in how:
        return text.replace("See you Sunday", "Can't wait to see you Sunday")
    return text


class _Coach:
    """Stands in for the model helping someone get ready for a talk."""

    async def create(self, **kwargs):
        if checked := _second_model(kwargs):
            return checked
        system, user = kwargs["messages"][0]["content"], kwargs["messages"][1]["content"]
        if "You change one WhatsApp message" in system:
            content = json.dumps({"drafts": [{"text": _changed(user)}], "safety": False})
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])
        if "write a WhatsApp message" in system:
            # Drafting what someone wants to say (core/message_drafts.py).
            hard = "wrong" in user.lower()
            if own := _on_topics(user) or _own_words(user):
                message = SimpleNamespace(content=json.dumps(own))
                return SimpleNamespace(choices=[SimpleNamespace(message=message)])
            if re.search(r"(?:wants to say|message box): Spend more time", user):
                # What a model that missed the rule might say to a goal that
                # fits anyone: it must never show.
                answer = {
                    "vague": False,
                    "drafts": [{"text": "We should spend more time together!", "why": "Warm", "uses": []}],
                    "missing": "What would you like to do with Dana?",
                    "live": None,
                    "safety": False,
                }
                content = json.dumps(answer)
                return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])
            today = datetime.now(timezone.utc).date()
            if "for the quiz" in user:
                # For a day gone by: Diadi has to say so, not show nothing.
                over = (today - timedelta(days=3)).isoformat()
                answer = {
                    "vague": False,
                    "drafts": [{"text": "Good luck at the quiz!", "why": "Short", "uses": [], "until": over}],
                    "live": None,
                    "safety": False,
                }
                content = json.dumps(answer)
                return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])
            # As models write it around New Year: in the year just gone.
            soon = today + timedelta(days=6)
            soon = f"{soon.year - 1}-{soon:%m}-{min(soon.day, 28):02d}"
            answer = {
                "vague": False,
                "drafts": [
                    {"text": "Could we find a time to talk it through this week?", "why": "Asks to talk"}
                ]
                if hard
                else [
                    # Nobody said Saturday: it shows as "[day]".
                    {"text": "I can't make Sunday after all. Could we do Saturday instead?", "why": "Plain", "until": soon},
                    {"text": "Sunday's off for me, sorry! Is Saturday any good?", "why": "Lighter"},
                ],
                "live": {
                    "reason": "A disagreement is easier to work out out loud than by text.",
                    "goal": "Hear each other out and agree what to do",
                }
                if hard
                else None,
                "safety": False,
            }
            content = json.dumps(answer)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])
        if "what to say next" in system:
            # Things to say while writing (core/message_drafts.py, ideas). Two
            # rest on the chat; one names a place nobody wrote, and must never show.
            lemon = [line.split(" ", 1)[0] for line in user.splitlines() if "Lemon" in line and line[:1] == "m"]
            sunday = [line.split(" ", 1)[0] for line in user.splitlines() if "11 on Sunday" in line and line[:1] == "m"]
            answer = {
                "ideas": [
                    {
                        "kind": "follow_through",
                        "title": "The lemon cake",
                        "opener": "Lemon cake it is, I'll bake it.",
                        "why": "You two settled on lemon.",
                        "uses": lemon,
                    },
                    {
                        "kind": "reach_out",
                        "title": "Lemon cake at Nando's",
                        "opener": "Fancy lemon cake at Nando's?",
                        "why": "You two settled on lemon.",
                        "uses": lemon,
                    },
                    {
                        "kind": "reach_out",
                        "title": "Sunday at 11",
                        "opener": "Looking forward to Sunday!",
                        "why": "You're meeting on Sunday at 11.",
                        "uses": sunday,
                    },
                ],
                "safety": False,
            }
            content = json.dumps(answer)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])
        if "practice partner" in system:
            opening = "hasn't started" in user
            answer = {
                "reply": "Honestly, I'm not sure March 3 works for me."
                if opening
                else "I hear you. Could we at least agree what would make us move it?",
                "note": None if opening else "Naming what matters to you first helped; Bob can answer that.",
            }
            content = json.dumps(answer)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])
        if "where it could get hard" in system:
            answer = {
                "points": [
                    {
                        "title": "Timing",
                        "text": "Agreeing a date can stall when one of you needs more time.",
                        "try_saying": "Could we pick a date and agree what would make us move it?",
                        "cites": [],
                    }
                ],
                "motivators": [],
                "watch_for": [],
            }
        elif "first words" in system:
            warmer = "warmer" in user
            answer = {
                "lines": [
                    {"text": "I'm glad we're doing this." if warmer else "I'd like us to find a date we both trust.",
                     "why": "Warm start" if warmer else "Shared aim"},
                    {"text": "Can I start with what matters to me?", "why": "Opens gently"},
                    {"text": "I've been thinking about the launch a lot.", "why": "Honest"},
                ]
            }
        else:
            answer = {
                "clarity": {"level": "strong", "note": "It says what happened."},
                "directness": {"level": "fine", "note": "The ask is there."},
                "warmth": {"level": "needs_care", "note": "It could sound like blame."},
                "refinement": {
                    "quote": "you don't care about my time",
                    "instead": "I feel stretched when plans change late",
                    "why": "It talks about how you feel, not what Bob thinks.",
                },
            }
        content = json.dumps(answer)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


class _Summary:
    """Stands in for the model writing a call's summary."""

    async def create(self, **kwargs):
        answer = {
            "summary": "You talked about which weekend to go for.",
            "agreements": [
                {
                    "title": "Settle on the second weekend",
                    "description": "The second weekend is the one.",
                    "quote": "let's settle the second weekend",
                },
                # Nobody said this: it must never show.
                {
                    "title": "Bob pays for the flights",
                    "description": "Bob covers both flights.",
                    "quote": "I will pay for the flights",
                },
            ],
            "actions": [
                {"text": "Bob books the room", "quote": "I will book the room tonight"}
            ],
            "safety": False,
        }
        content = json.dumps(answer)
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


WAHA_KEY = "standin-waha-key"
WAHA_HMAC = "standin-waha-hmac"
DIADI_NUMBER = "15550100009"  # 555-01xx numbers are set aside for fiction


# The linked phone's chats, for bringing people in (the e2e walk only). Most
# recent first, as WAHA lists them; the group must never be offered.
STANDIN_CHATS = [
    {"id": "15550100021@c.us", "name": "Dana", "conversationTimestamp": 1765900000},
    {"id": "120363000000009999@g.us", "name": "Book club", "conversationTimestamp": 1765890000},
    {"id": "15550100022@c.us", "name": "Eli", "conversationTimestamp": 1765800000},
    {"id": "15550100023@c.us", "name": "Fran", "conversationTimestamp": 1765700000},
]
MORE_NAMES = [
    "Gus", "Hana", "Ivo", "Jude", "Kemi", "Lior", "Mina", "Noor", "Otis", "Priya",
    "Quinn", "Rosa", "Sam", "Tomas", "Uma",
]


def _a_days_chat(chat: str, start: int) -> list[dict]:
    """Nine everyday messages on one day, a minute apart, so a chat has enough
    for Diadi to say something about the two (core/health.py:enough_to_say).
    Kept to one day: more days in touch would give the pair a rhythm."""
    said = [
        "How was your week?",
        "Busy but good. Yours?",
        "Same here. The garden is finally done.",
        "Oh nice, you've been at that for ages.",
        "Ages! Come and see it soon.",
        "I'd love to.",
        "Bring your wellies.",
        "Ha, I will.",
        "Speak soon.",
    ]
    return [
        {"id": f"{chat}{n}", "timestamp": start + n * 60, "fromMe": n % 2 == 1, "body": body}
        for n, body in enumerate(said)
    ]


STANDIN_MESSAGES = {
    "15550100021@c.us": [
        {"id": "d1", "timestamp": 1741860000, "fromMe": False, "body": "Are we still on for Sunday?"},
        {"id": "d2", "timestamp": 1741863600, "fromMe": True, "body": "Yes! I'll bring the kids."},
        *_a_days_chat("dw", 1765800000),
        {"id": "d3", "timestamp": 1765900000, "fromMe": False, "body": "", "hasMedia": True,
         # GOWS gives no type: the kind is in WhatsApp's own record.
         "_data": {"Message": {"imageMessage": {"mimetype": "image/jpeg"}}}},
    ],
    "15550100022@c.us": [
        {"id": "e1", "timestamp": 1765800000, "fromMe": True, "body": "Can we talk about the rota?"},
    ],
    "15550100023@c.us": [
        *_a_days_chat("fw", 1765500000),
        {"id": "f1", "timestamp": 1765600000, "fromMe": False, "body": "Can you bring the kids on Sunday?"},
        {"id": "f2", "timestamp": 1765650000, "fromMe": True, "body": "Yes, see you at Mum's."},
        {"id": "f3", "timestamp": 1765700000, "fromMe": False, "body": "Lovely. Lunch is at one."},
    ],
}
# The phone's saved contacts, as GOWS lists them: Dana again, someone with no
# recent chat, and a stranger from a group known only by a push name.
STANDIN_CONTACTS = [
    {"id": "15550100021@c.us", "name": "Dana", "pushname": "dana"},
    {"id": "15550100024@c.us", "name": "Frances Grey", "pushname": "Frankie"},
    {"id": "15550100025@c.us", "name": "", "pushname": "Frank Stranger"},
    # Enough saved people that the list loads in parts.
    *(
        {"id": f"155501002{n:02d}@c.us", "name": name, "pushname": f"{name.lower()}!"}
        for n, name in enumerate(MORE_NAMES)
    ),
]


def _lid(phone: str) -> str:
    return "77" + phone[-9:]


class _Waha(BaseHTTPRequestHandler):
    """Stands in for WAHA's HTTP API (https://waha.devlike.pro/docs/how-to/groups/,
    /send-messages/, /sessions/, /contacts/) for one session, "default"."""

    calls: list = []
    groups: dict = {}
    # One-to-one messages played so far, for ids that never repeat.
    written = 0
    lock = threading.Lock()
    # The session's WAHA status. The walk sets it (POST /_standin/session) to
    # act out linking a phone: STOPPED, then SCAN_QR_CODE, then WORKING.
    status = "WORKING"
    # A real 1x1 PNG, for the code to scan.
    qr_png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    )
    backend = "http://127.0.0.1:7014"

    def _json(self, status: int, body) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(length)) if length else {}

    def _record(self, op: str, **details) -> None:
        with self.lock:
            self.calls.append({"op": op, **details})

    def _authorised(self) -> bool:
        if self.headers.get("X-Api-Key") == WAHA_KEY:
            return True
        self._json(401, {"message": "Unauthorized"})
        return False

    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if path == "/_standin/calls":
            with self.lock:
                return self._json(200, list(self.calls))
        if not self._authorised():
            return
        parts = path.strip("/").split("/")
        if path == "/api/sessions/default":
            status = type(self).status
            return self._json(200, {
                "name": "default",
                "status": status,
                "me": {"id": f"{DIADI_NUMBER}@c.us", "pushName": "Diadi"}
                if status == "WORKING" else None,
                "engine": {"engine": "GOWS"},
            })
        if path == "/api/default/auth/qr":
            if type(self).status != "SCAN_QR_CODE":
                return self._json(422, {"message": "Session is not waiting for a scan"})
            self._record("qr")
            return self._json(200, {
                "mimetype": "image/png",
                "data": base64.b64encode(type(self).qr_png).decode(),
            })
        if parts[:3] == ["api", "default", "groups"] and len(parts) == 6 and parts[4:] == ["participants", "v2"]:
            members = self.groups.get(parts[3], [])
            return self._json(200, [{"id": f"{DIADI_NUMBER}@c.us", "role": "superadmin"}] + [
                {"id": f"{_lid(p)}@lid", "role": "participant"} for p in members
            ])
        if parts[:3] == ["api", "default", "groups"] and len(parts) == 5 and parts[4] == "invite-code":
            self._record("invite_code", group_id=parts[3])
            return self._json(200, "StandinInvite123")
        if path == "/api/default/chats":
            self._record("list_chats")
            # STANDIN_MORE_CHATS adds that many made-up people, to look at a
            # long list by hand. The walk leaves it unset.
            more = [
                {"id": f"155501001{n:02d}@c.us", "name": name, "conversationTimestamp": 1765600000 - n * 86400}
                for n, name in enumerate(MORE_NAMES[: int(os.environ.get("STANDIN_MORE_CHATS", "0"))])
            ]
            return self._json(200, STANDIN_CHATS + more)
        if path == "/api/contacts/all":
            self._record("list_contacts")
            return self._json(200, STANDIN_CONTACTS)
        if path == "/api/default/lids":
            return self._json(200, [])
        if parts[:3] == ["api", "default", "chats"] and len(parts) == 5 and parts[4] == "picture":
            return self._json(200, {"url": None})
        if parts[:3] == ["api", "default", "chats"] and len(parts) == 5 and parts[4] == "messages":
            self._record("chat_messages", chat_id=parts[3])
            return self._json(200, STANDIN_MESSAGES.get(parts[3], []))
        if parts[:4] == ["api", "default", "lids", "pn"] and len(parts) == 5:
            return self._json(200, {"lid": f"{_lid(parts[4])}@lid", "pn": f"{parts[4]}@c.us"})
        if parts[:3] == ["api", "default", "lids"] and len(parts) == 4 and parts[3].endswith("@lid"):
            lid = parts[3].split("@")[0]
            with self.lock:
                known = {_lid(p): p for members in self.groups.values() for p in members}
            for chat in STANDIN_CHATS:
                user, _, server = chat["id"].partition("@")
                if server == "c.us":
                    known.setdefault(_lid(user), user)
            pn = known.get(lid)
            return self._json(200, {"lid": parts[3], "pn": f"{pn}@c.us" if pn else None})
        self._json(404, {"message": "Not found"})

    def do_POST(self):
        path = unquote(urlparse(self.path).path)
        if path == "/_standin/incoming":
            return self._incoming(self._body())
        if path == "/_standin/choose":
            _choose(self._body()["partner_id"])
            return self._json(200, {})
        if path == "/_standin/risk":
            _AT_RISK["said"] = self._body()["said"]
            return self._json(200, {})
        if path == "/_standin/session":
            type(self).status = self._body()["status"]
            return self._json(200, {"status": type(self).status})
        if not self._authorised():
            return
        body = self._body()
        parts = path.strip("/").split("/")
        if path == "/api/default/groups":
            phones = [p["id"].split("@")[0] for p in body.get("participants", [])]
            with self.lock:
                group_id = f"1203630000{len(self.groups) + 1:08d}@g.us"
                self.groups[group_id] = phones
            self._record("create_group", name=body.get("name"), phones=phones, group_id=group_id)
            # GOWS answers with whatsmeow's GroupInfo.
            return self._json(201, {"JID": group_id, "Name": body.get("name"), "Participants": [
                {"JID": f"{p}@s.whatsapp.net", "Error": 0} for p in phones
            ]})
        if parts[:3] == ["api", "default", "groups"] and parts[4:] == ["participants", "add"]:
            phones = [p["id"].split("@")[0] for p in body.get("participants", [])]
            with self.lock:
                self.groups.setdefault(parts[3], []).extend(phones)
            self._record("add_participants", group_id=parts[3], phones=phones)
            return self._json(200, {})
        if parts[:3] == ["api", "default", "groups"] and parts[4:] == ["leave"]:
            self._record("leave_group", group_id=parts[3])
            return self._json(200, {})
        if path == "/api/sessions/default/start":
            # Like WAHA: a FAILED session counts as running, so this does nothing.
            if type(self).status == "STOPPED":
                type(self).status = "SCAN_QR_CODE"
            return self._json(201, {"name": "default", "status": type(self).status})
        if path == "/api/sessions/default/restart":
            self._record("start_session")
            if type(self).status in ("STOPPED", "FAILED"):
                type(self).status = "SCAN_QR_CODE"
            return self._json(201, {"name": "default", "status": type(self).status})
        if path == "/api/sendText":
            self._record("send_text", chat_id=body.get("chatId"), text=body.get("text"))
            return self._json(201, {"id": f"true_{body.get('chatId')}_standin"})
        self._json(404, {"message": "Not found"})

    def _incoming(self, ask: dict) -> None:
        """Someone writes in a group: WAHA posts a signed "message" event.

        With chat_id instead of group_id, someone writes in a one-to-one
        chat: the message joins that chat's history, as on the phone, and
        the event names the chat alone."""
        with self.lock:
            count = len(self.calls)
        if ask.get("chat_id") and ask.get("react_to"):
            ask = dict(ask, group_id=ask["chat_id"], text="")
        elif ask.get("chat_id") and not ask.get("call"):
            ask = dict(ask, group_id=ask["chat_id"])
            with self.lock:
                type(self).written += 1
                count = 100000 + type(self).written
            STANDIN_MESSAGES.setdefault(ask["chat_id"], []).append({
                "id": f"live{count}",
                "timestamp": int(ask.get("timestamp") or 1765900600),
                "fromMe": bool(ask.get("from_me")),
                "body": ask["text"],
            })
        event = {
            "id": f"evt_standin_{count}",
            "timestamp": 1765800000000,
            "event": "message",
            "session": "default",
            "me": {"id": f"{DIADI_NUMBER}@c.us", "pushName": "Diadi"},
            "payload": {
                "id": f"false_{ask['group_id']}_STANDIN{count}",
                "timestamp": 1765800000,
                "from": ask["group_id"],
                "fromMe": False,
                "participant": f"{_lid(ask['phone'])}@lid",
                "body": ask["text"],
                "hasMedia": False,
            },
            "engine": "GOWS",
            "environment": {"tier": "CORE", "engine": "GOWS"},
        }
        if ask.get("chat_id") and not ask.get("call"):
            del event["payload"]["participant"]
            event["payload"]["fromMe"] = bool(ask.get("from_me"))
        if ask.get("react_to"):
            # What GOWS reports of a reaction; an empty emoji takes it back.
            event["event"] = "message.reaction"
            event["payload"] = {
                "id": f"{str(bool(ask.get('from_me'))).lower()}_{ask['chat_id']}_REACT{count}",
                "from": ask["chat_id"],
                "fromMe": bool(ask.get("from_me")),
                "to": None,
                "timestamp": int(ask["timestamp"]),
                "reaction": {
                    "text": ask["emoji"],
                    "messageId": f"true_{ask['chat_id']}_{ask['react_to']}",
                },
            }
        if ask.get("call"):
            # What GOWS reports of a call: the caller by private id.
            event["event"] = "call.received"
            event["payload"] = {
                "id": f"CALL{count}",
                "from": f"{_lid(ask['phone'])}@lid",
                "timestamp": int(ask["timestamp"]),
                "isVideo": ask["call"] == "video",
                "isGroup": False,
            }
        data = json.dumps(event).encode()
        signature = hmac.new(WAHA_HMAC.encode(), data, hashlib.sha512).hexdigest()
        request = urllib.request.Request(
            f"{self.backend}/whatsapp/webhook",
            data=data,
            headers={
                "Content-Type": "application/json",
                "X-Webhook-Hmac": signature,
                "X-Webhook-Hmac-Algorithm": "sha512",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as r:
                return self._json(r.status, json.loads(r.read()))
        except urllib.error.HTTPError as exc:
            return self._json(exc.code, {"error": exc.read().decode(errors="replace")})
        except urllib.error.URLError as exc:
            return self._json(502, {"error": str(exc.reason)})

    def log_message(self, *_args):
        pass


def start_waha(port: int, backend_port: int) -> None:
    _Waha.backend = f"http://127.0.0.1:{backend_port}"
    server = ThreadingHTTPServer(("127.0.0.1", port), _Waha)
    threading.Thread(target=server.serve_forever, daemon=True).start()


def main() -> None:
    import uvicorn
    from datetime import timedelta

    from core.intervention_engine import InterventionEngine

    # Time shortcut: the facilitator stays quiet for a talk's first three
    # minutes; here that is five seconds so the nudges can be checked.
    InterventionEngine.FIRST_MINUTES_QUIET = timedelta(seconds=5)

    refused: set[str] = set()

    def get_bot(bot_id: str, _api_key: str):
        """A finished call with a made-up transcript."""
        return 200, {
            "status": "completed",
            "transcription": f"https://standin.invalid/{bot_id}.json",
        }

    transcript = {
        "result": {
            "utterances": [
                {"speaker": "Alice", "text": "Could we pick the date today?"},
                {"speaker": "Bob", "text": "Yes, let's settle the second weekend."},
                {
                    "speaker": "Alice",
                    "text": "The second weekend works for me, as long as we know by "
                    "Friday who is booking what.",
                },
                {
                    "speaker": "Bob",
                    "text": "Fine by me. I will book the room tonight and send you "
                    "the price in the morning.",
                },
            ]
        }
    }

    def delete_recording(bot_id: str, _api_key: str) -> int:
        """Refuses once for each bot: still being transcribed, as right after
        a real call."""
        if bot_id in refused:
            return 200
        refused.add(bot_id)
        return 409

    stand_ins = [
        patch("config.validation.run_startup_validation"),
        patch("core.process.start_pipecat_warmup"),
        patch("app.main.start_admin_server_from_env"),
        patch("app.main.replay_loop", new=AsyncMock()),
        patch("app.routes._poll_bot_admission", new=AsyncMock()),
        # The check that asks OpenAI whether the server's key works.
        patch("app.routes.llm_key_rejected", new=AsyncMock(return_value=False)),
        patch(
            "app.routes.create_meeting_bot",
            # Unlike any made before a restart, as MeetingBaas's ids are: the
            # database outlives this process.
            side_effect=lambda **_: f"standin-bot-{uuid.uuid4().hex[:8]}",
        ),
        patch("app.routes.start_pipecat_process", return_value=MagicMock(pid=0)),
        patch("core.process.terminate_process_gracefully", return_value=True),
        patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True),
        patch("scripts.meetingbaas_api.send_chat_message", return_value=True),
        patch("scripts.meetingbaas_api.delete_recording", side_effect=delete_recording),
        patch("scripts.meetingbaas_api.get_bot", side_effect=get_bot),
        patch("scripts.meetingbaas_api.fetch_transcript", return_value=transcript),
    ]
    inbox_port = os.environ.get("STANDIN_EMAIL_PORT")
    if inbox_port:
        os.environ.setdefault("RESEND_API_KEY", "standin-resend-key")
        os.environ.setdefault("DIADI_EMAIL_FROM", "Diadi <hello@example.com>")
        start_inbox(int(inbox_port))
        stand_ins.append(patch("core.notify.RESEND_URL", f"http://127.0.0.1:{inbox_port}/emails"))
        # Time shortcut: the weekly note goes on a Monday; the walk is any day.
        stand_ins.append(patch("core.weekly_note.due_week", return_value="2030-W01"))
    waha_port = os.environ.get("STANDIN_WAHA_PORT")
    if waha_port:
        os.environ["WAHA_URL"] = f"http://127.0.0.1:{waha_port}"
        os.environ["WAHA_API_KEY"] = WAHA_KEY
        os.environ["WAHA_WEBHOOK_HMAC_KEY"] = WAHA_HMAC
        os.environ.setdefault("WHATSAPP_MIN_SECONDS_BETWEEN_MESSAGES", "0.2")
        start_waha(int(waha_port), int(os.environ.get("PORT", "7014")))
    for stand_in in stand_ins:
        stand_in.start()

    from core import chat_analysis

    chat_analysis.client = SimpleNamespace(chat=SimpleNamespace(completions=_ChatRead()))
    # Time shortcut: a chat that changes by itself is read again at most
    # every ten minutes; the walk sets seconds, to see the new read.
    if os.environ.get("STANDIN_REREAD_SECONDS"):
        chat_analysis.REREAD_SECONDS = float(os.environ["STANDIN_REREAD_SECONDS"])

    # Time shortcut: the transcript is copied seconds after the bot is sent,
    # not a minute, and deleted at MeetingBaas seconds later, not five minutes.
    from core import kept_transcripts

    kept_transcripts.SHORTEST_WAIT = kept_transcripts.SETTLE = timedelta(seconds=2)
    kept_transcripts.CHECK_SECONDS = 1.0

    from app.services.summary_service import summary_service

    summary_service.client = SimpleNamespace(chat=SimpleNamespace(completions=_Summary()))

    from core import talk_coach

    talk_coach.client = SimpleNamespace(chat=SimpleNamespace(completions=_Coach()))

    from app.main import create_app

    app = create_app()

    # Stand-in only: the API never shows a talk's bot ids, so the test asks
    # here which bot socket to play.
    @app.get("/_standin/talks/{talk_id}/bot", include_in_schema=False)
    async def standin_bot_for(talk_id: str):
        from core.talk_store import get_talk_async

        talk = await get_talk_async(talk_id)
        return {
            "client_id": talk.client_id if talk else None,
            # Whether MeetingBaas has been asked to delete its recording.
            "deletion_asked": bool(talk) and talk.bot_id in refused,
        }

    port = int(os.environ.get("PORT", "7014"))
    host = os.environ.get("STANDIN_HOST", "127.0.0.1")
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
