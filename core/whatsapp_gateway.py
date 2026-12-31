"""Talking to WhatsApp for Diadi, through a gateway.

Diadi never speaks WhatsApp's protocol itself. A gateway does, behind the
small WhatsAppGateway interface here:

- WahaGateway: WAHA (https://github.com/devlikeapro/waha, Apache-2.0), a
  self-hosted WhatsApp HTTP API. Run it with the GOWS engine
  (WHATSAPP_DEFAULT_ENGINE=GOWS), which is built on whatsmeow. WAHA holds the
  linked WhatsApp number (Diadi's own); Kris links it by scanning the QR code
  in WAHA's own dashboard. See docs/diadi-whatsapp.md.
- FakeWhatsAppGateway: records calls, for tests.

The feature is off unless WAHA_URL is set (or a test installs a fake), and
the rest of Diadi works the same without it.

Phone numbers are personal data: they never go in a log line, an error
message or a URL that httpx would log, and they're kept as digits only
(international format without the +).

WAHA API pages this follows (checked Dec 2026):
- Groups: https://waha.devlike.pro/docs/how-to/groups/
- Send messages: https://waha.devlike.pro/docs/how-to/send-messages/
- Sessions: https://waha.devlike.pro/docs/how-to/sessions/
- Contacts and LIDs: https://waha.devlike.pro/docs/how-to/contacts/
- Events and webhook HMAC: https://waha.devlike.pro/docs/how-to/events/
- Configuration: https://waha.devlike.pro/docs/how-to/config/
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlsplit

from loguru import logger

from core import chat_media

# Reading chats can be slow: for a few minutes after a phone is linked, WAHA
# is busy taking in the phone's history and a chat list can take well over
# the usual 15 seconds on a small machine.
READ_TIMEOUT_SECONDS = 60
# How much of one message is taken, in characters: far more than anyone writes.
LONGEST = 10_000

# httpx logs every request URL at INFO. A few WAHA paths carry a phone number
# (the LID lookup), so keep its request log quiet.
logging.getLogger("httpx").setLevel(logging.WARNING)

_override: Optional["WhatsAppGateway"] = None


class WhatsAppError(Exception):
    """The gateway refused or couldn't be reached. Never carries a number."""

    def __init__(
        self,
        message: str,
        status: Optional[int] = None,
        timed_out: bool = False,
        maybe_done: bool = False,
    ):
        super().__init__(message)
        # The gateway's HTTP status, when it answered.
        self.status = status
        # It was reached but took too long (busy, e.g. syncing history).
        self.timed_out = timed_out
        # The request reached it, so it may have done what was asked.
        self.maybe_done = maybe_done


@dataclass
class LinkState:
    """Whether a phone is linked to the gateway's session.

    state is 'linked', 'scan_qr' (waiting for a phone to scan the code),
    'starting', 'stopped', 'failed' or 'unreachable'. phone and name are the
    linked account's number (digits) and WhatsApp name."""

    state: str
    phone: Optional[str] = None
    name: Optional[str] = None


@dataclass
class ChatSummary:
    """A one-to-one chat on the linked phone, newest first in a listing.

    chat_id is WhatsApp's id for it (123@c.us or 123@lid); last_at is the
    last message's time, ISO 8601 in UTC, when the gateway says."""

    chat_id: str
    name: str
    last_at: Optional[str] = None


@dataclass
class Contact:
    """Someone saved in the linked phone's contacts.

    other_id is the same person's other WhatsApp id when the gateway knows
    it: a chat may be listed under a private id (123@lid) and the contact
    under their number (123@c.us)."""

    chat_id: str
    name: str
    other_id: Optional[str] = None


@dataclass
class Reaction:
    """One person's emoji on one message; None once they took it back."""

    message_id: str
    from_me: bool
    emoji: Optional[str]
    at: str


@dataclass
class ChatMessage:
    """One message from a chat: text only. Media is kept as a word in
    brackets, like "[photo]", and never downloaded. `media` is its kind
    (core/chat_media.py), also when the text is its caption."""

    message_id: str
    from_me: bool
    sent_at: str
    text: str
    media: Optional[str] = None
    # Those the message already had in the phone's history.
    reactions: List[Reaction] = field(default_factory=list)


@dataclass
class GroupResult:
    group_id: str
    # Numbers WhatsApp didn't add (usually the person's privacy setting).
    failed: List[str] = field(default_factory=list)


class WhatsAppGateway:
    """What Diadi needs from WhatsApp. Phones are digits (no +)."""

    async def create_group(self, name: str, phones: List[str]) -> GroupResult:
        raise NotImplementedError

    async def add_participants(self, group_id: str, phones: List[str]) -> List[str]:
        """Add people to a group; returns the numbers that couldn't be added."""
        raise NotImplementedError

    async def get_invite_link(self, group_id: str) -> str:
        raise NotImplementedError

    async def send_text(self, chat_id: str, text: str) -> None:
        raise NotImplementedError

    async def leave_group(self, group_id: str) -> None:
        raise NotImplementedError

    async def session_status(self) -> str:
        """'linked', 'not_linked' or 'unreachable'."""
        raise NotImplementedError

    async def phone_for(self, sender_id: str) -> Optional[str]:
        """The phone number (digits) behind a sender id: 123@c.us,
        123@s.whatsapp.net, or a WhatsApp LID (123@lid)."""
        raise NotImplementedError

    async def link_state(self) -> LinkState:
        raise NotImplementedError

    async def start_session(self) -> None:
        """Start the session (creating it if needed), so it shows a QR code."""
        raise NotImplementedError

    async def qr_image(self) -> bytes:
        """The QR code to link a phone, as PNG bytes, while state is scan_qr."""
        raise NotImplementedError

    async def list_chats(self, limit: int) -> List[ChatSummary]:
        """One-to-one chats on the linked phone, most recent first. Groups,
        broadcast lists and status updates are left out."""
        raise NotImplementedError

    async def list_contacts(self) -> List[Contact]:
        """People saved in the linked phone's contacts, by name. Strangers
        WhatsApp only knows from a shared group are left out."""
        raise NotImplementedError

    async def other_ids(self) -> Dict[str, str]:
        """Each person's private id (123@lid) and number (123@c.us) that the
        gateway knows belong together, each mapped to the other. Empty when
        it won't say: never an error."""
        return {}

    async def profile_picture(self, chat_id: str) -> Optional[bytes]:
        """Someone's WhatsApp picture, or None when they have none or it
        isn't shown to the linked phone."""
        raise NotImplementedError

    async def chat_messages(self, chat_id: str, limit: int) -> List[ChatMessage]:
        """Up to `limit` of a chat's latest messages, oldest first. A newly
        linked phone only has part of each chat's history."""
        raise NotImplementedError


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


def waha_url() -> str:
    return os.getenv("WAHA_URL", "").strip().rstrip("/")


def waha_session() -> str:
    return os.getenv("WAHA_SESSION", "").strip() or "default"


def max_new_groups_per_day() -> int:
    try:
        return max(0, int(os.getenv("WHATSAPP_MAX_NEW_GROUPS_PER_DAY", "20")))
    except ValueError:
        return 20


def min_seconds_between_messages() -> float:
    try:
        return max(0.0, float(os.getenv("WHATSAPP_MIN_SECONDS_BETWEEN_MESSAGES", "3")))
    except ValueError:
        return 3.0


def set_gateway(gateway: Optional[WhatsAppGateway]) -> None:
    """Tests: use this gateway (None goes back to the environment's)."""
    global _override
    _override = gateway


def get_gateway() -> Optional[WhatsAppGateway]:
    """The gateway, or None when WhatsApp is off on this deployment."""
    if _override is not None:
        return _override
    url = waha_url()
    if not url:
        return None
    return WahaGateway(url, os.getenv("WAHA_API_KEY", ""), waha_session())


def enabled() -> bool:
    return get_gateway() is not None


# ---------------------------------------------------------------------------
# Numbers and ids
# ---------------------------------------------------------------------------

_SEPARATORS = re.compile(r"[\s\-().]")


def normalise_phone(raw: str) -> str:
    """A number someone typed, as digits in international format.

    It must start with + (or 00) and the country code: WhatsApp ids are
    international, and guessing a country would add the wrong person."""
    text = (raw or "").strip()
    if text.startswith("00"):
        text = "+" + text[2:]
    if not text.startswith("+"):
        raise ValueError("Start with + and your country code, like +44 7700 900123")
    digits = _SEPARATORS.sub("", text[1:])
    if not digits.isdigit() or not 8 <= len(digits) <= 15:
        raise ValueError("That doesn't look like a phone number")
    return digits


def chat_id_for(phone: str) -> str:
    return f"{phone}@c.us"


def _id_parts(value: str) -> tuple[str, str]:
    user, _, server = (value or "").partition("@")
    # A device suffix (123:4@s.whatsapp.net) is not part of the number.
    return user.split(":", 1)[0], server


def phone_of_id(value: str) -> Optional[str]:
    """Digits for a phone-number id (123@c.us or 123@s.whatsapp.net)."""
    user, server = _id_parts(value)
    if server in ("c.us", "s.whatsapp.net") and user.isdigit():
        return user
    return None


def verify_webhook(body: bytes, signature: Optional[str], algorithm: Optional[str]) -> bool:
    """WAHA signs each webhook body with HMAC-SHA512 (hex) in X-Webhook-Hmac,
    with the key set as WHATSAPP_HOOK_HMAC_KEY on WAHA. Diadi checks it with
    WAHA_WEBHOOK_HMAC_KEY and refuses everything when that's not set."""
    key = os.getenv("WAHA_WEBHOOK_HMAC_KEY", "")
    if not key or not signature:
        return False
    if algorithm and algorithm.strip().lower() != "sha512":
        return False
    expected = hmac.new(key.encode(), body, hashlib.sha512).hexdigest()
    return hmac.compare_digest(expected, signature.strip().lower())


# ---------------------------------------------------------------------------
# WAHA
# ---------------------------------------------------------------------------


def _group_id_from(data: Any) -> Optional[str]:
    """The new group's id from WAHA's create-group answer. Its shape depends
    on the engine (GOWS answers with whatsmeow's GroupInfo, JID first), so
    look in the places each one uses."""
    if isinstance(data, str):
        return data if data.endswith("@g.us") else None
    if not isinstance(data, dict):
        return None
    for key in ("id", "JID", "jid", "gid", "groupId"):
        value = data.get(key)
        if isinstance(value, str) and value.endswith("@g.us"):
            return value
        if isinstance(value, dict):
            serialized = value.get("_serialized")
            if isinstance(serialized, str) and serialized.endswith("@g.us"):
                return serialized
            user, server = value.get("user"), value.get("server")
            if user and server == "g.us":
                return f"{user}@g.us"
    return None


def _invite_link_from(data: Any) -> Optional[str]:
    code = data
    if isinstance(data, dict):
        code = data.get("inviteCode") or data.get("code") or data.get("link") or data.get("url")
    if not isinstance(code, str) or not code.strip():
        return None
    code = code.strip()
    if code.startswith("https://"):
        return code
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,64}", code):
        return None
    return f"https://chat.whatsapp.com/{code}"


def _iso_from_timestamp(value: Any) -> Optional[str]:
    """WAHA gives seconds (some engines milliseconds) since 1970."""
    from datetime import datetime, timezone

    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number <= 0:
        return None
    if number > 1e12:
        number /= 1000
    return datetime.fromtimestamp(number, tz=timezone.utc).isoformat()


def _serialized_id(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        serialized = value.get("_serialized")
        if isinstance(serialized, str):
            return serialized
        user, server = value.get("user"), value.get("server")
        if user and server:
            return f"{user}@{server}"
    return ""


def is_one_to_one(chat_id: str) -> bool:
    """A chat with one person: not a group, broadcast list or status."""
    user, server = _id_parts(chat_id)
    return bool(user) and server in ("c.us", "s.whatsapp.net", "lid") and user != "status"


def _chat_from(entry: Any) -> Optional[ChatSummary]:
    if not isinstance(entry, dict):
        return None
    chat_id = _serialized_id(entry.get("id"))
    if not is_one_to_one(chat_id):
        return None
    name = entry.get("name") or entry.get("pushName") or ""
    last = entry.get("lastMessage") if isinstance(entry.get("lastMessage"), dict) else {}
    last_at = _iso_from_timestamp(
        entry.get("conversationTimestamp") or entry.get("timestamp") or last.get("timestamp")
    )
    if not isinstance(name, str) or not name.strip():
        # No saved name: show the number's last four digits, never the whole number.
        digits = _id_parts(chat_id)[0]
        name = f"Number ending {digits[-4:]}"
    return ChatSummary(chat_id=chat_id, name=name.strip()[:100], last_at=last_at)


# For an engine that names the type; GOWS doesn't (core/chat_media.py).
_MEDIA_TYPES = {
    "image": "image",
    "video": "video",
    "audio": "other",
    "ptt": "voice",
    "document": "document",
    "sticker": "sticker",
}


def _raw(entry: Dict[str, Any]) -> Dict[str, Any]:
    """The message as the engine had it from WhatsApp."""
    raw = entry.get("_data")
    return raw if isinstance(raw, dict) else {}


def _media_kind(entry: Dict[str, Any]) -> Optional[str]:
    kind = chat_media.kind_in(_raw(entry).get("Message"))
    kind = kind or _MEDIA_TYPES.get(str(entry.get("type") or "").lower())
    return kind or ("other" if entry.get("hasMedia") else None)


def reaction(message_id: str, from_me: bool, text: Optional[str], at: str) -> Reaction:
    """As kept: the time always to the millisecond, so times sort as text."""
    from datetime import datetime

    when = datetime.fromisoformat(at).isoformat(timespec="milliseconds")
    return Reaction(message_id, from_me, (text or "").strip()[:32] or None, when)


def _reactions_in(entry: Dict[str, Any], message_id: str) -> List[Reaction]:
    """The reactions a message had when the phone's history reached the
    gateway. GOWS keeps WhatsApp's own record of such a message in
    _data.SourceWebMsg; messages that arrived later have none."""
    source = _raw(entry).get("SourceWebMsg")
    if not isinstance(source, dict) or not isinstance(source.get("reactions"), list):
        return []
    key = source.get("key")
    own = key.get("ID") if isinstance(key, dict) else None
    out = []
    for item in source["reactions"]:
        if not isinstance(item, dict) or not isinstance(item.get("key"), dict):
            continue
        # The key is the reaction's own, so it says who reacted. One that
        # names the message instead can't say, and Diadi doesn't guess.
        if own and item["key"].get("ID") == own:
            continue
        at, text = _iso_from_timestamp(item.get("senderTimestampMS")), item.get("text")
        if at and (text is None or isinstance(text, str)):
            out.append(reaction(message_id, bool(item["key"].get("fromMe")), text, at))
    return out


def _message_from(entry: Any) -> Optional[ChatMessage]:
    if not isinstance(entry, dict):
        return None
    message_id = _serialized_id(entry.get("id"))
    sent_at = _iso_from_timestamp(entry.get("timestamp"))
    if not message_id or not sent_at:
        return None
    text = entry.get("body")
    media = _media_kind(entry)
    if not isinstance(text, str) or not text.strip():
        if media:
            text = chat_media.WORDS[media]
        elif entry.get("type"):
            text = "[location]" if entry["type"] == "location" else chat_media.PLAIN
        else:
            return None
    return ChatMessage(
        message_id=message_id[:200],
        from_me=bool(entry.get("fromMe")),
        sent_at=sent_at,
        text=text[:LONGEST],
        media=media,
        reactions=_reactions_in(entry, message_id[:200]),
    )


# WAHA's session statuses, as Diadi names them.
_WAHA_STATES = {
    "WORKING": "linked",
    "SCAN_QR_CODE": "scan_qr",
    "STARTING": "starting",
    "STOPPED": "stopped",
    "FAILED": "failed",
}


class WahaGateway(WhatsAppGateway):
    """WAHA's HTTP API, authenticated with its X-Api-Key header."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        session: str = "default",
        timeout: float = 15,
        transport: Any = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.session = session
        self.timeout = timeout
        # Tests hand in an httpx.MockTransport.
        self.transport = transport

    async def _call(
        self,
        method: str,
        path: str,
        what: str,
        json: Any = None,
        timeout: Optional[float] = None,
    ) -> Any:
        import httpx

        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["X-Api-Key"] = self.api_key
        try:
            async with httpx.AsyncClient(
                timeout=timeout or self.timeout, transport=self.transport
            ) as client:
                response = await client.request(
                    method, f"{self.base_url}{path}", json=json, headers=headers
                )
        except httpx.HTTPError as exc:
            # The exception text can hold the URL; name the step only.
            logger.warning(f"[WHATSAPP] {what}: gateway unreachable ({type(exc).__name__})")
            raise WhatsAppError(
                f"{what}: gateway unreachable",
                timed_out=isinstance(exc, httpx.TimeoutException),
                maybe_done=not isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout)),
            ) from None
        if response.status_code >= 300:
            logger.warning(f"[WHATSAPP] {what}: gateway answered HTTP {response.status_code}")
            raise WhatsAppError(
                f"{what}: HTTP {response.status_code}",
                response.status_code,
                maybe_done=response.status_code >= 500,
            )
        if not response.content:
            return None
        try:
            return response.json()
        except ValueError:
            return response.text

    def _group_path(self, group_id: str, rest: str = "") -> str:
        return f"/api/{quote(self.session, safe='')}/groups/{quote(group_id, safe='')}{rest}"

    async def _member_keys(self, group_id: str) -> Optional[set]:
        """Who is in a group now, as 'pn:<digits>' and 'lid:<digits>'. None if
        the engine won't say."""
        try:
            members = await self._call(
                "GET", self._group_path(group_id, "/participants/v2"), "list group members"
            )
        except WhatsAppError:
            return None
        if not isinstance(members, list):
            return None
        keys = set()
        for member in members:
            if not isinstance(member, dict) or member.get("role") == "left":
                continue
            user, server = _id_parts(str(member.get("id") or ""))
            if server == "lid":
                keys.add(f"lid:{user}")
            elif server in ("c.us", "s.whatsapp.net"):
                keys.add(f"pn:{user}")
            pn = phone_of_id(str(member.get("pn") or ""))
            if pn:
                keys.add(f"pn:{pn}")
        return keys

    async def _lid_for(self, phone: str) -> Optional[str]:
        try:
            # POST bodies aren't logged, but this lookup is a GET by design;
            # httpx's request log is kept quiet above.
            found = await self._call(
                "GET",
                f"/api/{quote(self.session, safe='')}/lids/pn/{phone}",
                "look up a number's WhatsApp LID",
            )
        except WhatsAppError:
            return None
        lid = found.get("lid") if isinstance(found, dict) else None
        return _id_parts(lid)[0] if isinstance(lid, str) and lid else None

    async def _not_in(self, group_id: str, phones: List[str], answer: Any) -> List[str]:
        """Which of these numbers are not in the group after an add."""
        keys = await self._member_keys(group_id)
        if keys is not None:
            missing = []
            for phone in phones:
                if f"pn:{phone}" in keys:
                    continue
                lid = await self._lid_for(phone)
                if lid and f"lid:{lid}" in keys:
                    continue
                missing.append(phone)
            return missing
        # The engine wouldn't list members: use the per-person errors in the
        # answer if it has them (whatsmeow reports an Error code per person).
        failed = []
        entries = []
        if isinstance(answer, dict):
            entries = answer.get("Participants") or answer.get("participants") or []
        elif isinstance(answer, list):
            entries = answer
        for entry in entries if isinstance(entries, list) else []:
            if not isinstance(entry, dict):
                continue
            error = entry.get("Error") or entry.get("error") or entry.get("code")
            if error in (None, 0, "0", 200, "200"):
                continue
            for key in ("PhoneNumber", "phoneNumber", "JID", "jid", "id"):
                phone = phone_of_id(str(entry.get(key) or ""))
                if phone in phones:
                    failed.append(phone)
                    break
        return failed

    async def create_group(self, name: str, phones: List[str]) -> GroupResult:
        answer = await self._call(
            "POST",
            f"/api/{quote(self.session, safe='')}/groups",
            "create a group",
            json={"name": name, "participants": [{"id": chat_id_for(p)} for p in phones]},
        )
        group_id = _group_id_from(answer)
        if not group_id:
            raise WhatsAppError("create a group: no group id in the answer", maybe_done=True)
        return GroupResult(group_id=group_id, failed=await self._not_in(group_id, phones, answer))

    async def add_participants(self, group_id: str, phones: List[str]) -> List[str]:
        answer = await self._call(
            "POST",
            self._group_path(group_id, "/participants/add"),
            "add people to a group",
            json={"participants": [{"id": chat_id_for(p)} for p in phones]},
        )
        return await self._not_in(group_id, phones, answer)

    async def get_invite_link(self, group_id: str) -> str:
        answer = await self._call("GET", self._group_path(group_id, "/invite-code"), "get an invite link")
        link = _invite_link_from(answer)
        if not link:
            raise WhatsAppError("get an invite link: no code in the answer")
        return link

    async def send_text(self, chat_id: str, text: str) -> None:
        await self._call(
            "POST",
            "/api/sendText",
            "send a message",
            json={"session": self.session, "chatId": chat_id, "text": text, "linkPreview": False},
        )

    async def leave_group(self, group_id: str) -> None:
        await self._call("POST", self._group_path(group_id, "/leave"), "leave a group")

    async def session_status(self) -> str:
        try:
            answer = await self._call(
                "GET", f"/api/sessions/{quote(self.session, safe='')}", "read the session"
            )
        except WhatsAppError:
            return "unreachable"
        status = answer.get("status") if isinstance(answer, dict) else None
        return "linked" if status == "WORKING" else "not_linked"

    async def link_state(self) -> LinkState:
        try:
            answer = await self._call(
                "GET", f"/api/sessions/{quote(self.session, safe='')}", "read the session"
            )
        except WhatsAppError as exc:
            # No such session yet: it can be started.
            return LinkState("stopped" if exc.status == 404 else "unreachable")
        if not isinstance(answer, dict):
            return LinkState("unreachable")
        state = _WAHA_STATES.get(str(answer.get("status") or "").upper(), "failed")
        me = answer.get("me") if isinstance(answer.get("me"), dict) else {}
        if state != "linked":
            return LinkState(state)
        name = me.get("pushName")
        return LinkState(
            state,
            phone=phone_of_id(str(me.get("id") or "")),
            name=name if isinstance(name, str) and name.strip() else None,
        )

    async def start_session(self) -> None:
        # Restart, not start: WAHA counts a FAILED session (a code nobody
        # scanned in time) as still running, so /start does nothing for it.
        path = f"/api/sessions/{quote(self.session, safe='')}/restart"
        try:
            await self._call("POST", path, "start the session")
        except WhatsAppError as exc:
            if exc.status != 404:
                raise
            await self._call(
                "POST", "/api/sessions", "create the session", json={"name": self.session}
            )

    async def qr_image(self) -> bytes:
        import base64
        import binascii

        answer = await self._call(
            "GET",
            f"/api/{quote(self.session, safe='')}/auth/qr?format=image",
            "get the QR code",
        )
        data = answer.get("data") if isinstance(answer, dict) else None
        try:
            png = base64.b64decode(data or "", validate=True)
        except (binascii.Error, ValueError):
            png = b""
        if not png.startswith(b"\x89PNG"):
            raise WhatsAppError("get the QR code: no picture in the answer")
        return png

    async def phone_for(self, sender_id: str) -> Optional[str]:
        phone = phone_of_id(sender_id)
        if phone:
            return phone
        user, server = _id_parts(sender_id)
        if server != "lid" or not user.isdigit():
            return None
        try:
            found = await self._call(
                "GET",
                f"/api/{quote(self.session, safe='')}/lids/{quote(user + '@lid', safe='')}",
                "look up who sent a message",
            )
        except WhatsAppError:
            return None
        pn = found.get("pn") if isinstance(found, dict) else None
        return phone_of_id(pn) if isinstance(pn, str) else None


# Reading chats, for bringing people in (docs/diadi-first-run.md, step 3).
# WAHA: GET /api/{session}/chats and /api/{session}/chats/{id}/messages,
# both on the GOWS engine (checked 2026-12-15).


async def _waha_list_chats(gateway: "WahaGateway", limit: int) -> List[ChatSummary]:
    session = quote(gateway.session, safe="")
    # Ask for more than needed: groups come out of the same list.
    answer = await gateway._call(
        "GET",
        f"/api/{session}/chats?sortBy=conversationTimestamp&sortOrder=desc&limit={limit * 3}",
        "list chats",
        timeout=READ_TIMEOUT_SECONDS,
    )
    chats = []
    for entry in answer if isinstance(answer, list) else []:
        chat = _chat_from(entry)
        if chat:
            chats.append(chat)
    return chats[:limit]


async def _waha_chat_messages(
    gateway: "WahaGateway", chat_id: str, limit: int
) -> List[ChatMessage]:
    session = quote(gateway.session, safe="")
    answer = await gateway._call(
        "GET",
        f"/api/{session}/chats/{quote(chat_id, safe='')}/messages"
        f"?limit={limit}&downloadMedia=false",
        "read a chat",
        timeout=READ_TIMEOUT_SECONDS,
    )
    messages = [m for m in (_message_from(e) for e in (answer if isinstance(answer, list) else [])) if m]
    messages.sort(key=lambda m: m.sent_at)
    return messages


# More than any address book: WAHA gives no total, and answers in one go.
CONTACTS_TO_READ = 5000
MAX_PICTURE_BYTES = 2 * 1024 * 1024


def _contact_from(entry: Any) -> Optional[Contact]:
    """A saved contact, or None for anyone else in WAHA's list: groups, the
    linked number itself, and people it only knows by the name they gave
    themselves (a push name, seen in a shared group)."""
    if not isinstance(entry, dict) or entry.get("isGroup") or entry.get("isMe"):
        return None
    chat_id = _serialized_id(entry.get("id"))
    if not is_one_to_one(chat_id) or entry.get("isMyContact") is False:
        return None
    name = entry.get("name")
    if not isinstance(name, str) or not any(c.isalpha() for c in name):
        return None
    name = name.strip()
    push = entry.get("pushname")
    # GOWS doesn't say who is a saved contact, so a name that is only the
    # push name again doesn't count as one.
    if entry.get("isMyContact") is not True and isinstance(push, str) and push.strip() == name:
        return None
    return Contact(chat_id=chat_id, name=name[:100])


async def _waha_list_contacts(gateway: "WahaGateway") -> List[Contact]:
    session = quote(gateway.session, safe="")
    answer = await gateway._call(
        "GET",
        f"/api/contacts/all?session={session}&limit={CONTACTS_TO_READ}&offset=0&sortBy=name",
        "list contacts",
        timeout=READ_TIMEOUT_SECONDS,
    )
    found = [c for c in (_contact_from(e) for e in (answer if isinstance(answer, list) else [])) if c]
    # Without the pairs, someone may show both as a chat and as a contact.
    other = await gateway.other_ids() if found else {}
    contacts: Dict[str, Contact] = {}
    for contact in found:
        contact.other_id = other.get(contact.chat_id)
        # The same person saved under both ids is one contact.
        if contact.chat_id not in contacts and contact.other_id not in contacts:
            contacts[contact.chat_id] = contact
    return sorted(contacts.values(), key=lambda c: c.name.lower())


async def _waha_other_ids(gateway: "WahaGateway") -> Dict[str, str]:
    session = quote(gateway.session, safe="")
    try:
        pairs = await gateway._call(
            "GET",
            f"/api/{session}/lids?limit={CONTACTS_TO_READ}&offset=0",
            "list known LIDs",
            timeout=READ_TIMEOUT_SECONDS,
        )
    except WhatsAppError:
        return {}
    other: Dict[str, str] = {}
    for pair in pairs if isinstance(pairs, list) else []:
        if isinstance(pair, dict):
            lid, pn = _serialized_id(pair.get("lid")), _serialized_id(pair.get("pn"))
            if lid and pn:
                other[lid], other[pn] = pn, lid
    return other


def _is_whatsapp_picture_url(url: Any) -> bool:
    """Only WhatsApp's own picture servers are ever fetched from."""
    if not isinstance(url, str):
        return False
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and port in (None, 443) and host.endswith(".whatsapp.net")


async def _waha_profile_picture(gateway: "WahaGateway", chat_id: str) -> Optional[bytes]:
    import httpx

    session = quote(gateway.session, safe="")
    # WAHA keeps the answer for a day; never ask it to refresh, which
    # WhatsApp limits.
    answer = await gateway._call(
        "GET", f"/api/{session}/chats/{quote(chat_id, safe='')}/picture", "look up a picture"
    )
    url = answer.get("url") if isinstance(answer, dict) else None
    if not _is_whatsapp_picture_url(url):
        return None
    # A plain client: the gateway's key is for the gateway only.
    try:
        async with httpx.AsyncClient(
            timeout=gateway.timeout, transport=gateway.transport, follow_redirects=False
        ) as client:
            async with client.stream("GET", url) as response:
                if response.status_code != 200:
                    return None
                data = b""
                async for chunk in response.aiter_bytes():
                    data += chunk
                    if len(data) > MAX_PICTURE_BYTES:
                        return None
                return data or None
    except httpx.HTTPError as exc:
        logger.warning(f"[WHATSAPP] get a picture: {type(exc).__name__}")
        return None


WahaGateway.list_contacts = _waha_list_contacts  # type: ignore[method-assign]
WahaGateway.other_ids = _waha_other_ids  # type: ignore[method-assign]
WahaGateway.profile_picture = _waha_profile_picture  # type: ignore[method-assign]
WahaGateway.list_chats = _waha_list_chats  # type: ignore[method-assign]
WahaGateway.chat_messages = _waha_chat_messages  # type: ignore[method-assign]


# ---------------------------------------------------------------------------
# The fake, for tests
# ---------------------------------------------------------------------------


class FakeWhatsAppGateway(WhatsAppGateway):
    """Records every call. `refuse` holds numbers WhatsApp won't add (as a
    privacy setting would); `lids` maps LIDs to numbers for senders."""

    def __init__(self, refuse: Optional[List[str]] = None, status: str = "linked"):
        self.calls: List[Dict[str, Any]] = []
        self.refuse = set(refuse or [])
        self.lids: Dict[str, str] = {}
        self.status = status
        self.fail = False
        self.groups: Dict[str, List[str]] = {}
        # Chats on the linked phone, newest first, and their messages.
        self.chats: List[ChatSummary] = []
        self.messages: Dict[str, List[ChatMessage]] = {}
        self.contacts: List[Contact] = []
        self.pictures: Dict[str, bytes] = {}

    def _record(self, op: str, **kwargs) -> None:
        if self.fail:
            raise WhatsAppError(f"{op}: gateway unreachable")
        self.calls.append({"op": op, **kwargs})

    def sent(self, chat_id: Optional[str] = None) -> List[str]:
        return [
            c["text"]
            for c in self.calls
            if c["op"] == "send_text" and (chat_id is None or c["chat_id"] == chat_id)
        ]

    def ops(self, op: str) -> List[Dict[str, Any]]:
        return [c for c in self.calls if c["op"] == op]

    async def create_group(self, name: str, phones: List[str]) -> GroupResult:
        self._record("create_group", name=name, phones=list(phones))
        group_id = f"1203630000{len(self.groups) + 1:08d}@g.us"
        self.groups[group_id] = [p for p in phones if p not in self.refuse]
        return GroupResult(group_id, [p for p in phones if p in self.refuse])

    async def add_participants(self, group_id: str, phones: List[str]) -> List[str]:
        self._record("add_participants", group_id=group_id, phones=list(phones))
        self.groups.setdefault(group_id, []).extend(p for p in phones if p not in self.refuse)
        return [p for p in phones if p in self.refuse]

    async def get_invite_link(self, group_id: str) -> str:
        self._record("get_invite_link", group_id=group_id)
        return "https://chat.whatsapp.com/FakeInviteCode123"

    async def send_text(self, chat_id: str, text: str) -> None:
        self._record("send_text", chat_id=chat_id, text=text)

    async def leave_group(self, group_id: str) -> None:
        self._record("leave_group", group_id=group_id)

    async def session_status(self) -> str:
        self._record("session_status")
        return self.status

    # A phone to link: 'linked' (as status says) or scan_qr after start.
    link_phone = "15550100009"

    async def link_state(self) -> LinkState:
        self._record("link_state")
        if self.status == "linked":
            return LinkState("linked", phone=self.link_phone, name="Kris")
        return LinkState(self.status if self.status != "not_linked" else "stopped")

    async def start_session(self) -> None:
        self._record("start_session")
        if self.status != "linked":
            self.status = "scan_qr"

    async def qr_image(self) -> bytes:
        self._record("qr_image")
        if self.status != "scan_qr":
            raise WhatsAppError("get the QR code: HTTP 422", 422)
        return b"\x89PNG\r\n\x1a\n" + b"\x00" * 16

    async def phone_for(self, sender_id: str) -> Optional[str]:
        phone = phone_of_id(sender_id)
        if phone:
            return phone
        user, server = _id_parts(sender_id)
        return self.lids.get(user) if server == "lid" else None

    async def list_chats(self, limit: int) -> List[ChatSummary]:
        self._record("list_chats", limit=limit)
        return [c for c in self.chats if is_one_to_one(c.chat_id)][:limit]

    async def list_contacts(self) -> List[Contact]:
        self._record("list_contacts")
        return list(self.contacts)

    async def other_ids(self) -> Dict[str, str]:
        pairs = [(c.chat_id, c.other_id) for c in self.contacts if c.other_id]
        return {**dict(pairs), **{other: chat_id for chat_id, other in pairs}}

    async def profile_picture(self, chat_id: str) -> Optional[bytes]:
        self._record("profile_picture", chat_id=chat_id)
        return self.pictures.get(chat_id)

    async def chat_messages(self, chat_id: str, limit: int) -> List[ChatMessage]:
        self._record("chat_messages", chat_id=chat_id, limit=limit)
        return sorted(self.messages.get(chat_id, []), key=lambda m: m.sent_at)[-limit:]
