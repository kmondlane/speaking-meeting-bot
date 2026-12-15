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
from urllib.parse import quote

from loguru import logger

# httpx logs every request URL at INFO. A few WAHA paths carry a phone number
# (the LID lookup), so keep its request log quiet.
logging.getLogger("httpx").setLevel(logging.WARNING)

_override: Optional["WhatsAppGateway"] = None


class WhatsAppError(Exception):
    """The gateway refused or couldn't be reached. Never carries a number."""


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

    async def _call(self, method: str, path: str, what: str, json: Any = None) -> Any:
        import httpx

        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["X-Api-Key"] = self.api_key
        try:
            async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
                response = await client.request(
                    method, f"{self.base_url}{path}", json=json, headers=headers
                )
        except httpx.HTTPError as exc:
            # The exception text can hold the URL; name the step only.
            logger.warning(f"[WHATSAPP] {what}: gateway unreachable ({type(exc).__name__})")
            raise WhatsAppError(f"{what}: gateway unreachable") from None
        if response.status_code >= 300:
            logger.warning(f"[WHATSAPP] {what}: gateway answered HTTP {response.status_code}")
            raise WhatsAppError(f"{what}: HTTP {response.status_code}")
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
            raise WhatsAppError("create a group: no group id in the answer")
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

    async def phone_for(self, sender_id: str) -> Optional[str]:
        phone = phone_of_id(sender_id)
        if phone:
            return phone
        user, server = _id_parts(sender_id)
        return self.lids.get(user) if server == "lid" else None
