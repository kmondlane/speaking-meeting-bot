"""WhatsApp sync for Diadi: async messages between talks, in a WhatsApp group
of the two people (Diadi's linked number is the third member).

How it works (docs/diadi-whatsapp.md):

- Consent first. Each person opts in themselves with their own number and
  an explicit tick. Nobody who hasn't opted in is added or messaged.
- Then proof. A number counts only once a message with that person's code has
  come from it to Diadi's number. Until then it is never added or messaged.
- Only calls of this Diadi's owner (DIADI_WHATSAPP_OWNERS) can have a chat:
  the linked phone is theirs, and everything goes out from it.
- When both people of a talk have opted in, Diadi makes the group
  "Diadi: {A} & {B}" with exactly their two numbers and posts a welcome. If
  WhatsApp won't add someone (their privacy setting), Diadi sends that
  person, who opted in, the group's invite link.
- One group per pair: later talks between the same two people use it.
- Diadi -> WhatsApp: follow-up notes and "done", talk requests, and "your
  summary is ready". WhatsApp -> Diadi: text messages in the group from
  either person become notes in a "WhatsApp chat" thread on the pair's
  latest talk, which both see.
- Messages are for the pair. Diadi never uses them for the health status
  or any scoring.
- Either person can opt out: Diadi deletes their number, says so in the
  group and leaves it. Deleting a talk does the same for both numbers.
- Limits that keep the linked number from looking like a spam bot: two
  people per group, a daily cap on new groups and added numbers, a minimum gap between
  messages to a group, and no broadcasts.

Phone numbers never appear in logs or API responses (only their last 3
digits, to the person who gave them).
"""

from __future__ import annotations

import asyncio
import os
import re
import secrets
import time
import uuid
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional
from urllib.parse import quote

from loguru import logger

from app.diadi_access import UNNAMED
from app.diadi_models import (
    FollowUp,
    FollowUpMessage,
    Talk,
    TalkRequest,
    TalkStatus,
    WhatsAppPair,
    WhatsAppPending,
    WhatsAppPerson,
    WhatsAppProof,
    WhatsAppStatus,
)
from core import whatsapp_gateway as gw
from core.diadi_env import is_development

BOTH = ("creator", "invitee")
MAX_NOTE = 500
THREAD_ID = "wa"
THREAD_TITLE = "WhatsApp chat"
# A code to send from your own WhatsApp. No 0, O, 1, I or L, to read out or copy.
CODE_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE = re.compile(rf"\bDIADI-([{CODE_LETTERS}]{{8}})\b", re.IGNORECASE)
CODE_LASTS = timedelta(hours=1)

_pair_locks: Dict[str, asyncio.Lock] = {}
_group_locks: Dict[str, asyncio.Lock] = {}
_last_sent: Dict[str, float] = {}
_pending: set = set()
_seen_messages: "OrderedDict[str, None]" = OrderedDict()


class WhatsAppOff(Exception):
    pass


class JoinRefused(Exception):
    """Why someone can't opt in, in words for them."""


# ---------------------------------------------------------------------------
# Who's who
# ---------------------------------------------------------------------------


def enabled() -> bool:
    return gw.enabled()


def owner_emails() -> set:
    listed = os.getenv("DIADI_WHATSAPP_OWNERS", "").split(",")
    return {e.strip().lower() for e in listed if e.strip()}


async def owns_whatsapp(account_id: Optional[str]) -> bool:
    """Whether the linked phone is this account's to use."""
    from core.database import get_account

    owners = owner_emails()
    if not account_id:
        return False
    if not owners:
        return is_development()
    account = await get_account(account_id)
    return bool(account) and str(account.get("email") or "").lower() in owners


async def _may_have_chat(account_id: Optional[str]) -> bool:
    """A pair's chat goes out from the linked phone, so only its owner's calls
    can have one. With no owners named, any call can on a developer's machine
    and none can anywhere else."""
    if not owner_emails():
        return is_development()
    return await owns_whatsapp(account_id)


async def on_for(talk: Talk) -> bool:
    return enabled() and await _may_have_chat(talk.owner_account_id)


def _partner_id_of(talk: Talk) -> str:
    from core.relationship_health import partner_key

    return talk.partner_id or partner_key(talk.partner_name)


def name_of(talk: Talk, role: str) -> str:
    person = next((p for p in talk.participants if p.role == role), None)
    if person and person.name:
        return person.name
    return talk.partner_name if role == "invitee" else UNNAMED


def _other(role: str) -> str:
    return "invitee" if role == "creator" else "creator"


def _accepted(talk: Talk, role: str) -> bool:
    """The creator made the talk; the invitee must have accepted it."""
    if role == "creator":
        return True
    return any(p.role == "invitee" and p.consented for p in talk.participants)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------


def _from_row(row: Optional[dict]) -> Optional[WhatsAppPair]:
    if not row:
        return None
    pair = WhatsAppPair.model_validate_json(row["data"])
    if not pair.group_id:
        # No chat yet: a number nobody has shown to be theirs counts for nothing.
        pair.phones = {r: p for r, p in pair.phones.items() if r in pair.proven}
    return pair


async def find_pair(talk: Talk) -> Optional[WhatsAppPair]:
    from core.database import find_whatsapp_pair

    if not talk.owner_session_id and not talk.owner_account_id:
        return None
    pair = _from_row(
        await find_whatsapp_pair(
            _partner_id_of(talk), talk.owner_session_id, talk.owner_account_id
        )
    )
    if pair and talk.owner_account_id and pair.owner_account_id != talk.owner_account_id:
        # The creator signed in since: keep the pair on their account.
        pair.owner_account_id = talk.owner_account_id
        await _save(pair)
    return pair


async def _pair_for(talk: Talk) -> WhatsAppPair:
    pair = await find_pair(talk)
    if pair is None:
        pair = WhatsAppPair(
            id="wa_" + uuid.uuid4().hex[:16],
            owner_session_id=talk.owner_session_id,
            owner_account_id=talk.owner_account_id,
            partner_id=_partner_id_of(talk),
            created_at=_now(),
        )
    if talk.id not in pair.talk_ids:
        pair.talk_ids.append(talk.id)
    return pair


async def _save(pair: WhatsAppPair) -> None:
    from core.database import save_whatsapp_pair

    await save_whatsapp_pair(
        {
            "id": pair.id,
            "owner_session_id": pair.owner_session_id,
            "owner_account_id": pair.owner_account_id,
            "partner_id": pair.partner_id,
            "group_id": pair.group_id,
            "data": pair.model_dump_json(),
        }
    )


def _active(pair: Optional[WhatsAppPair]) -> bool:
    return bool(pair and pair.group_id and all(r in pair.phones for r in BOTH))


# ---------------------------------------------------------------------------
# Sending, spaced out per group
# ---------------------------------------------------------------------------


def _schedule(coro) -> None:
    task = asyncio.ensure_future(coro)
    _pending.add(task)
    task.add_done_callback(_pending.discard)


async def drain() -> None:
    """Wait for messages still being sent (tests, and before shutdown)."""
    while _pending:
        await asyncio.gather(*list(_pending), return_exceptions=True)


async def _send_spaced(chat_id: str, text: str, then_leave: bool = False) -> None:
    """Send to a group no sooner than the minimum gap after the last message
    to it. A lock per group keeps the order."""
    gateway = gw.get_gateway()
    if gateway is None:
        return
    lock = _group_locks.setdefault(chat_id, asyncio.Lock())
    async with lock:
        wait = gw.min_seconds_between_messages() - (time.monotonic() - _last_sent.get(chat_id, -1e9))
        if wait > 0:
            await asyncio.sleep(wait)
        try:
            await gateway.send_text(chat_id, text)
        except gw.WhatsAppError:
            logger.warning("[WHATSAPP] A message to a pair's chat didn't go out")
        _last_sent[chat_id] = time.monotonic()
        if then_leave:
            try:
                await gateway.leave_group(chat_id)
            except gw.WhatsAppError:
                logger.warning("[WHATSAPP] Couldn't leave a pair's chat")
            _last_sent.pop(chat_id, None)


def _post(pair: WhatsAppPair, text: str) -> None:
    if _active(pair):
        _schedule(_send_spaced(pair.group_id, text))


# ---------------------------------------------------------------------------
# Making the group
# ---------------------------------------------------------------------------


def _group_name(talk: Talk) -> str:
    a, b = name_of(talk, "creator")[:40], name_of(talk, "invitee")[:40]
    return f"Diadi: {a} & {b}"


def _welcome(talk: Talk) -> str:
    a, b = name_of(talk, "creator"), name_of(talk, "invitee")
    return (
        f"Hi {a} and {b}, this is Diadi. You both asked for a WhatsApp chat for "
        "messages between your calls.\n\n"
        "What syncs: notes and \"done\" on what you agreed, requests for a next call, "
        "and a note when a summary is ready. Text you write here shows up in Diadi as "
        "a note you both see. Messages in this shared chat aren't used for your status.\n\n"
        "Working through a disagreement goes better in a call than in messages. "
        "Either of you can turn this off in Diadi at any time."
    )


def _invite_dm(talk: Talk, role: str, link: str) -> str:
    return (
        f"Hi {name_of(talk, role)}, this is Diadi. You asked to join a WhatsApp chat with "
        f"{name_of(talk, _other(role))} for messages between your calls, but WhatsApp "
        f"didn't let us add you (probably your privacy settings). Join here: {link}"
    )


async def _under_daily_cap() -> bool:
    from core.database import whatsapp_groups_made_since

    cap = gw.max_new_groups_per_day()
    since = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    return await whatsapp_groups_made_since(since) < cap


async def _ensure_group(pair: WhatsAppPair, talk: Talk) -> None:
    """Make the pair's group once both have opted in. Retried on the next
    opt-in or status check if WhatsApp couldn't be reached or the day's cap
    is reached."""
    from core.database import record_whatsapp_group_made

    if pair.group_id or not all(r in pair.phones and r in pair.proven for r in BOTH):
        return
    gateway = gw.get_gateway()
    if gateway is None:
        return
    if not await _under_daily_cap():
        pair.problem = "busy"
        logger.warning("[WHATSAPP] Daily cap on new groups reached; a pair waits")
        return
    phones = [pair.phones["creator"], pair.phones["invitee"]]
    try:
        made = await gateway.create_group(_group_name(talk), phones)
    except gw.WhatsAppError:
        pair.problem = "unreachable"
        return
    await record_whatsapp_group_made(_now())
    pair.group_id = made.group_id
    pair.problem = None
    pair.invite_sent = []
    logger.info(f"[WHATSAPP] Made a chat for pair {pair.id}")
    _schedule(_send_spaced(pair.group_id, _welcome(talk)))
    await _open_thread(pair, talk)
    refused = [r for r in BOTH if pair.phones[r] in made.failed]
    if refused:
        try:
            link = await gateway.get_invite_link(pair.group_id)
        except gw.WhatsAppError:
            link = None
        for role in refused:
            if not link:
                continue
            try:
                await gateway.send_text(gw.chat_id_for(pair.phones[role]), _invite_dm(talk, role, link))
                pair.invite_sent.append(role)
            except gw.WhatsAppError:
                logger.warning("[WHATSAPP] Couldn't send an invite link")


# ---------------------------------------------------------------------------
# What each person sees, opting in and out
# ---------------------------------------------------------------------------


def _ending(phone: Optional[str]) -> Optional[str]:
    return phone[-3:] if phone else None


def _waiting_code(pair: Optional[WhatsAppPair], role: str) -> Optional[WhatsAppPending]:
    """The code this person still has to send, if it hasn't run out."""
    pending = pair.pending.get(role) if pair else None
    if pending is None:
        return None
    asked = datetime.fromisoformat(pending.asked_at)
    return pending if datetime.now(timezone.utc) - asked < CODE_LASTS else None


async def _with_proof(
    status: WhatsAppStatus, talk: Talk, role: str, pair: Optional[WhatsAppPair]
) -> WhatsAppStatus:
    """Add what to send, and where, for a number still to be confirmed."""
    pending = _waiting_code(pair, role)
    gateway = gw.get_gateway()
    if pending is None or gateway is None:
        return status
    try:
        own = (await gateway.link_state()).phone
    except gw.WhatsAppError:
        own = None
    if status.state == "not_joined":
        status.state = "confirm" if own else "trouble"
    if own:
        text = (
            f"Add me to a WhatsApp chat with {name_of(talk, _other(role))} and Diadi. "
            f"My code: DIADI-{pending.code}"
        )
        status.proof = WhatsAppProof(
            text=text, link=f"https://wa.me/{own}?text={quote(text, safe='')}", number=f"+{own}"
        )
    return status


def _status(talk: Talk, role: str, pair: Optional[WhatsAppPair]) -> WhatsAppStatus:
    other = _other(role)
    phones = pair.phones if pair else {}
    invited = pair.invite_sent if pair else []
    you = WhatsAppPerson(
        name=name_of(talk, role),
        opted_in=role in phones,
        number_ending=_ending(phones.get(role)),
        invite_sent=role in invited,
    )
    them = WhatsAppPerson(
        name=name_of(talk, other), opted_in=other in phones, invite_sent=other in invited
    )
    if not you.opted_in:
        state = "not_joined"
    elif pair and pair.group_id and them.opted_in:
        state = "chat_created"
    elif not them.opted_in:
        state = "waiting"
    elif pair and pair.problem == "busy":
        state = "busy"
    elif pair and pair.problem == "unreachable":
        state = "trouble"
    else:
        state = "waiting"
    return WhatsAppStatus(
        enabled=True,
        talk_id=talk.id,
        role=role,
        state=state,
        can_join=_accepted(talk, role),
        you=you,
        other=them,
    )


def off_status(talk: Talk, role: str) -> WhatsAppStatus:
    return WhatsAppStatus(
        enabled=False,
        talk_id=talk.id,
        role=role,
        state="off",
        you=WhatsAppPerson(name=name_of(talk, role)),
        other=WhatsAppPerson(name=name_of(talk, _other(role))),
    )


async def status_for(talk: Talk, role: str) -> WhatsAppStatus:
    if not await on_for(talk):
        return off_status(talk, role)
    pair = await find_pair(talk)
    if pair and pair.problem and not pair.group_id:
        # Try again: WhatsApp may be back, or a new day under the cap.
        async with _pair_locks.setdefault(pair.id, asyncio.Lock()):
            pair = await find_pair(talk)
            if pair and not pair.group_id:
                await _ensure_group(pair, talk)
                await _save(pair)
    return await _with_proof(_status(talk, role, pair), talk, role, pair)


async def _add_new_number(pair: WhatsAppPair, talk: Talk, role: str, phone: str) -> bool:
    """A new number for someone already in the chat: add it, so the chat goes
    on with the number they gave now. False past the day's cap, which counts
    these with new chats."""
    from core.database import record_whatsapp_group_made

    if not await _under_daily_cap():
        logger.warning("[WHATSAPP] Daily cap reached; a new number waits")
        return False
    await record_whatsapp_group_made(_now())
    gateway = gw.get_gateway()
    try:
        refused = await gateway.add_participants(pair.group_id, [phone])
        if refused:
            link = await gateway.get_invite_link(pair.group_id)
            await gateway.send_text(gw.chat_id_for(phone), _invite_dm(talk, role, link))
            if role not in pair.invite_sent:
                pair.invite_sent.append(role)
    except gw.WhatsAppError:
        pass
    return True


async def _take_number(pair: WhatsAppPair, talk: Talk, role: str, phone: str, asked_at: str) -> str:
    """This person has shown the number is theirs: use it. The caller holds
    the pair's lock and saves the pair."""
    if pair.phones.get(_other(role)) == phone:
        pair.pending.pop(role, None)
        return "the other person's number"
    if pair.group_id and pair.phones.get(role) not in (None, phone):
        if not await _add_new_number(pair, talk, role, phone):
            return "busy"
    pair.phones[role] = phone
    if role not in pair.proven:
        pair.proven.append(role)
    pair.consented_at[role] = asked_at
    pair.pending.pop(role, None)
    await _ensure_group(pair, talk)
    return "number confirmed"


async def _confirm_number(payload: dict, chat: str) -> Optional[str]:
    """A one-to-one message to Diadi's number holding someone's code. The
    number it came from is theirs, whatever they typed: only that browser was
    shown the code, and only that phone could send it. None when the message
    has no code we're waiting for."""
    from core.database import find_whatsapp_pair_waiting
    from core.talk_store import get_talk_async

    body = payload.get("body")
    found = CODE.search(body) if isinstance(body, str) else None
    if not found:
        return None
    code = found.group(1).upper()
    pair = _from_row(await find_whatsapp_pair_waiting(code))
    if pair is None:
        return None
    gateway = gw.get_gateway()
    phone = await gateway.phone_for(chat)
    if not phone:
        logger.warning("[WHATSAPP] A code came from a number WhatsApp wouldn't name")
        return "unknown sender"
    async with _pair_locks.setdefault(pair.id, asyncio.Lock()):
        pair = _from_row(await find_whatsapp_pair_waiting(code))
        if pair is None:
            return "code already used"
        role = next((r for r in BOTH if r in pair.pending and pair.pending[r].code == code), None)
        pending = _waiting_code(pair, role) if role else None
        if pending is None:
            return "code ran out"
        talk = await get_talk_async(pending.talk_id)
        if (
            talk is None
            or talk.status == TalkStatus.ARCHIVED
            or not _accepted(talk, role)
            or not await on_for(talk)
        ):
            return "no call"
        outcome = await _take_number(pair, talk, role, phone, pending.asked_at)
        await _save(pair)
    return outcome


async def opt_in(talk: Talk, role: str, raw_phone: str) -> WhatsAppStatus:
    """Someone asks to join with a number. Nothing goes to that number until
    a message with their code comes from it (_confirm_number)."""
    if not await on_for(talk):
        raise WhatsAppOff()
    if not _accepted(talk, role):
        raise JoinRefused("Accept the invitation first")
    if talk.status == TalkStatus.ARCHIVED:
        raise JoinRefused("This call was cancelled")
    try:
        phone = gw.normalise_phone(raw_phone)
    except ValueError as exc:
        raise JoinRefused(str(exc)) from None
    try:
        own = (await gw.get_gateway().link_state()).phone
    except gw.WhatsAppError:
        own = None
    if not own:
        raise JoinRefused("Diadi's WhatsApp isn't connected right now. Try again later.")
    pair = await _pair_for(talk)
    async with _pair_locks.setdefault(pair.id, asyncio.Lock()):
        pair = await _pair_for(talk)
        if pair.phones.get(_other(role)) == phone:
            raise JoinRefused("That's the other person's number")
        if pair.phones.get(role) == phone:
            # Already theirs, and in use.
            pair.pending.pop(role, None)
        elif role == "creator" and phone == own:
            # The linked phone itself. Only its owner's calls get this far.
            await _take_number(pair, talk, role, phone, _now())
        else:
            pair.pending[role] = WhatsAppPending(
                phone=phone,
                code="".join(secrets.choice(CODE_LETTERS) for _ in range(8)),
                asked_at=_now(),
                talk_id=talk.id,
            )
        await _save(pair)
    return await _with_proof(_status(talk, role, pair), talk, role, pair)


async def _stop(pair: WhatsAppPair, notice: str) -> None:
    """Say why in the group, then leave it. The group stays the pair's."""
    if pair.group_id:
        _schedule(_send_spaced(pair.group_id, notice, then_leave=True))


async def opt_out(talk: Talk, role: str) -> WhatsAppStatus:
    """Stop syncing for this pair and delete this person's number."""
    from core.database import delete_whatsapp_pair

    on = await on_for(talk)
    pair = await find_pair(talk)
    if pair is None or (role not in pair.phones and role not in pair.pending):
        return _status(talk, role, pair) if on else off_status(talk, role)
    async with _pair_locks.setdefault(pair.id, asyncio.Lock()):
        pair = await find_pair(talk) or pair
        was_in = role in pair.phones
        pair.phones.pop(role, None)
        pair.pending.pop(role, None)
        pair.proven = [r for r in pair.proven if r != role]
        pair.consented_at.pop(role, None)
        pair.invite_sent = [r for r in pair.invite_sent if r != role]
        if pair.group_id and was_in:
            await _stop(
                pair,
                f"{name_of(talk, role)} turned off WhatsApp sync in Diadi, so Diadi has "
                "deleted their number and stopped syncing this chat. Diadi is leaving; "
                "the chat stays yours.",
            )
            pair.group_id = None
        if pair.phones or pair.pending:
            await _save(pair)
        else:
            await delete_whatsapp_pair(pair.id)
    logger.info(f"[WHATSAPP] A person opted out of pair {pair.id}")
    return _status(talk, role, pair if pair.phones else None) if on else off_status(talk, role)


async def forget_talk(talk: Talk) -> None:
    """A deleted talk takes the pair's numbers with it, and sync stops."""
    from core.database import delete_whatsapp_pair

    try:
        pair = await find_pair(talk)
    except RuntimeError:
        return  # no database
    if pair is None:
        return
    await _stop(
        pair,
        "One of your calls was deleted in Diadi, so Diadi has deleted both of your "
        "numbers and stopped syncing this chat. Diadi is leaving; the chat stays yours.",
    )
    await delete_whatsapp_pair(pair.id)
    logger.info(f"[WHATSAPP] Pair {pair.id} forgotten with a deleted talk")


# ---------------------------------------------------------------------------
# Diadi -> WhatsApp
# ---------------------------------------------------------------------------


async def _active_pair(talk: Talk) -> Optional[WhatsAppPair]:
    if not enabled():
        return None
    try:
        if not await on_for(talk):
            return None
        pair = await find_pair(talk)
    except RuntimeError:
        return None
    return pair if _active(pair) else None


def _link(talk: Talk, role: str) -> Optional[str]:
    from core.diadi_env import app_url
    from core.notify import follow_up_link

    base = app_url()
    return follow_up_link(base, talk.id, role, talk.invite_token) if base else None


async def on_follow_up(talk: Talk, item: FollowUp, message: FollowUpMessage) -> None:
    """A note or "done" added in Diadi."""
    pair = await _active_pair(talk)
    if pair is None or message.via == "whatsapp":
        return
    who = name_of(talk, message.role)
    if item.kind == "whatsapp":
        if message.text:
            _post(pair, f"{who}: {message.text}")
        return
    parts = []
    if message.status == "done":
        parts.append(f'{who} marked "{item.title}" done.')
    if message.text:
        parts.append(f'{who} on "{item.title}": {message.text}')
    if parts:
        _post(pair, "\n".join(parts))


async def on_talk_request(talk: Talk, request: TalkRequest) -> None:
    pair = await _active_pair(talk)
    if pair is None:
        return
    text = f"{name_of(talk, request.from_role)} would like to talk about: {request.goal}"
    link = _link(talk, _other(request.from_role))
    if link:
        text += f"\nAnswer in Diadi: {link}"
    _post(pair, text)


async def on_summary_ready(talk: Talk) -> None:
    pair = await _active_pair(talk)
    if pair is None:
        return
    text = f"Your Diadi summary is ready: {talk.goal}"
    links = [(name_of(talk, r), _link(talk, r)) for r in BOTH]
    if all(link for _, link in links):
        text += "\n" + "\n".join(f"{name}: {link}" for name, link in links)
    _post(pair, text)


async def safely(coro) -> None:
    """Run a sync hook without ever breaking the Diadi action that fired it."""
    try:
        await coro
    except Exception as exc:
        logger.warning(f"[WHATSAPP] Sync skipped: {type(exc).__name__}")


# ---------------------------------------------------------------------------
# WhatsApp -> Diadi
# ---------------------------------------------------------------------------


async def _latest_talk(pair: WhatsAppPair) -> Optional[Talk]:
    """The pair's latest ended talk (its follow-ups are on screen for both),
    else their latest talk."""
    from core.talk_store import talks_for_person

    talks = await talks_for_person(pair.owner_session_id, pair.owner_account_id)

    def theirs(t: Talk) -> bool:
        owner = (pair.owner_session_id and t.owner_session_id == pair.owner_session_id) or (
            pair.owner_account_id and t.owner_account_id == pair.owner_account_id
        )
        return bool(owner) and _partner_id_of(t) == pair.partner_id and t.status != TalkStatus.ARCHIVED

    mine = [t for t in talks if theirs(t)]
    ended = [t for t in mine if t.status == TalkStatus.ENDED]
    pick = ended or mine
    return pick[-1] if pick else None


def _thread(talk: Talk) -> FollowUp:
    """The talk's "WhatsApp chat" thread, added if it isn't there yet."""
    item = next((f for f in talk.follow_ups if f.kind == "whatsapp"), None)
    if item is None:
        item = FollowUp(id=THREAD_ID, kind="whatsapp", title=THREAD_TITLE)
        talk.follow_ups.append(item)
    return item


async def _open_thread(pair: WhatsAppPair, fallback: Talk) -> None:
    """Once the chat exists, its thread shows on the pair's latest talk, so
    either person can write to the chat from Diadi too."""
    from core.talk_store import broadcast_talk_event, update_talk

    talk = await _latest_talk(pair) or fallback
    if any(f.kind == "whatsapp" for f in talk.follow_ups):
        return
    item = _thread(talk)
    update_talk(talk.id, talk)
    await broadcast_talk_event(talk.id, "follow_ups_updated", {"follow_up_id": item.id})


def _seen(message_id: str) -> bool:
    if not message_id:
        return False
    if message_id in _seen_messages:
        return True
    _seen_messages[message_id] = None
    while len(_seen_messages) > 2000:
        _seen_messages.popitem(last=False)
    return False


async def handle_event(event: dict) -> str:
    """One webhook event from WAHA, already verified. Returns what happened
    (for tests and logs; never a number or message text)."""
    from core.database import find_whatsapp_pair_by_group
    from core.talk_store import broadcast_talk_event, update_talk

    gateway = gw.get_gateway()
    if gateway is None:
        return "off"
    if event.get("event") not in ("message", "message.any"):
        return "not a message"
    if event.get("session") and event.get("session") != gw.waha_session():
        return "other session"
    payload = event.get("payload")
    if not isinstance(payload, dict):
        return "no payload"
    if payload.get("fromMe"):
        return "own message"
    chat = str(payload.get("from") or "")
    if not chat.endswith("@g.us"):
        return await _confirm_number(payload, chat) or "not a group"
    pair = _from_row(await find_whatsapp_pair_by_group(chat))
    if not _active(pair) or not await _may_have_chat(pair.owner_account_id):
        return "unknown group"
    if payload.get("hasMedia") or payload.get("media"):
        return "not text"
    body = payload.get("body")
    if not isinstance(body, str) or not body.strip():
        return "not text"
    sender = str(payload.get("participant") or payload.get("author") or "")
    phone = await gateway.phone_for(sender) if sender else None
    me = event.get("me") if isinstance(event.get("me"), dict) else {}
    own = gw.phone_of_id(str(me.get("id") or ""))
    if not phone or phone == own:
        return "own message" if phone and phone == own else "unknown sender"
    role = next((r for r in BOTH if pair.phones.get(r) == phone), None)
    if role is None:
        return "unknown sender"
    if _seen(str(payload.get("id") or "")):
        return "duplicate"
    talk = await _latest_talk(pair)
    if talk is None:
        return "no call"
    item = _thread(talk)
    item.messages.append(
        FollowUpMessage(role=role, text=body.strip()[:MAX_NOTE], created_at=datetime.utcnow().isoformat(), via="whatsapp")
    )
    update_talk(talk.id, talk)
    if talk.id not in pair.talk_ids:
        pair.talk_ids.append(talk.id)
        await _save(pair)
    await broadcast_talk_event(talk.id, "follow_ups_updated", {"follow_up_id": item.id})
    return "note added"


async def deployment_status() -> str:
    gateway = gw.get_gateway()
    if gateway is None:
        return "off"
    try:
        return await gateway.session_status()
    except gw.WhatsAppError:
        return "unreachable"


def reset_for_tests() -> None:
    _pair_locks.clear()
    _group_locks.clear()
    _last_sent.clear()
    _seen_messages.clear()


__all__: List[str] = [
    "enabled",
    "status_for",
    "opt_in",
    "opt_out",
    "forget_talk",
    "on_follow_up",
    "on_talk_request",
    "on_summary_ready",
    "handle_event",
    "deployment_status",
    "drain",
]
