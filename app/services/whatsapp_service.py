"""WhatsApp sync for Diadi: async messages between talks, in a WhatsApp group
of the two people (Diadi's linked number is the third member).

How it works (docs/diadi-whatsapp.md):

- Consent first. Each person opts in themselves with their own number and
  an explicit tick. Nobody who hasn't opted in is added or messaged.
- Then proof. A number counts only once a message with that person's code has
  come from it to Diadi's number. Until then it is never added or messaged.
  The code shows whose phone it is, not who is holding it: anyone with the
  invite link counts as the invited person, here as everywhere in Diadi.
- The creator joins first. The code goes to the linked number, so asking for
  one shows that number; nobody sees it before its owner wants the chat.
- A number in use is never swapped for another. Leave first: that ends the
  chat where both people can see it, and joining again makes a new one.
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
  people per group, a daily cap on new groups (in all, and per pair), a
  minimum gap between messages to a group and a most per hour, and no
  broadcasts. The per-pair and per-hour ones start over with the server.

The two people's numbers never appear in logs or API responses (only their
last 3 digits, to the person who gave them). The linked number is shown to
someone who asks to join, since that is where their code goes.
"""

from __future__ import annotations

import asyncio
import os
import re
import secrets
import time
import unicodedata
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
# One pair can't use up everyone's new chats for the day, or fill the chat.
CHATS_PER_PAIR_PER_DAY = 5
MESSAGES_PER_PERSON_PER_HOUR = 30
# After WhatsApp took too long to answer, the group may exist all the same.
RETRY_AFTER_SECONDS = 15 * 60
RETRY_SOON_SECONDS = 60

_pair_locks: Dict[str, asyncio.Lock] = {}
_group_locks: Dict[str, asyncio.Lock] = {}
_last_sent: Dict[str, float] = {}
_pending: set = set()
_chats_tried: Dict[str, List[float]] = {}
_not_before: Dict[str, float] = {}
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


def _one_line(text: str, most: int = 200) -> str:
    """Text people typed, as part of a sentence Diadi writes: no line breaks,
    hidden characters or WhatsApp formatting."""
    whole = unicodedata.normalize("NFC", text or "")
    seen = "".join(c for c in " ".join(whole.split()) if unicodedata.category(c) != "Cf")
    plain = re.sub(r"[*_~`]", "", seen).strip()[:most].strip()
    # Again: what was taken out can leave a letter and its accent side by side.
    return unicodedata.normalize("NFC", plain)


def _called(talk: Talk, role: str) -> str:
    """A person's name in a WhatsApp message. It goes out from the creator's
    phone, so the invited person goes by the name the creator gave them, not
    by the one they typed: that could be the creator's own."""
    creator = _one_line(name_of(talk, "creator"), 40) or UNNAMED
    if role == "creator":
        return creator
    name = _one_line(talk.partner_name, 40) or UNNAMED
    return f"{name} (invited)" if name.casefold() == creator.casefold() else name


def _proof_text(talk: Talk, role: str, code: str) -> str:
    return (
        f"Add me to a WhatsApp chat with {_called(talk, _other(role))} and Diadi. "
        f"My code: DIADI-{code}"
    )


def _quoted(text: str) -> str:
    """A note, with every line after the first marked as part of it, so it
    can't show a line that reads as someone else's."""
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n> ".join(line for line in lines if line)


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


def _lock(partner_id: str) -> asyncio.Lock:
    """One at a time per pair, by who it is with: a pair that isn't saved yet
    has no id two requests would share."""
    return _pair_locks.setdefault(partner_id, asyncio.Lock())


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
            if text:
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


def _post(pair: WhatsAppPair, text: str, by: str) -> None:
    """Send to the pair's chat, for `by`: a role, or 'diadi'."""
    from core.rate_limit import hit

    if not _active(pair):
        return
    # Here, so it holds for notes, requests and whatever is added next. Each
    # person has their own, so one can't keep the other out.
    if not hit("whatsapp_chat", f"{pair.group_id}:{by}", MESSAGES_PER_PERSON_PER_HOUR, 3600):
        logger.warning("[WHATSAPP] Someone sent a pair's chat their most for the hour")
        return
    _schedule(_send_spaced(pair.group_id, text))


# ---------------------------------------------------------------------------
# Making the group
# ---------------------------------------------------------------------------


def _group_name(talk: Talk) -> str:
    a, b = _called(talk, "creator"), _called(talk, "invitee")
    return f"Diadi: {a} & {b}"


def _welcome(talk: Talk) -> str:
    a, b = _called(talk, "creator"), _called(talk, "invitee")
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
        f"Hi {_called(talk, role)}, this is Diadi. You asked to join a WhatsApp chat with "
        f"{_called(talk, _other(role))} for messages between your calls, but WhatsApp "
        f"didn't let us add you (probably your privacy settings). Join here: {link}"
    )


async def _under_daily_cap() -> bool:
    from core.database import whatsapp_groups_made_since

    cap = gw.max_new_groups_per_day()
    since = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    return await whatsapp_groups_made_since(since) < cap


def _tries(pair: WhatsAppPair) -> List[float]:
    """When this pair's chat was made in the last day. Kept by person, not by
    pair id: leaving on both sides deletes the pair."""
    key = f"{pair.owner_account_id or pair.owner_session_id}:{pair.partner_id}"
    times = _chats_tried.setdefault(key, [])
    times[:] = [t for t in times if time.monotonic() - t < 24 * 3600]
    return times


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
    tries = _tries(pair)
    if pair.problem == "unreachable" and time.monotonic() < _not_before.get(pair.id, 0):
        return
    if len(tries) >= CHATS_PER_PAIR_PER_DAY or not await _under_daily_cap():
        pair.problem = "busy"
        logger.warning("[WHATSAPP] Cap on new groups reached; a pair waits")
        return
    phones = [pair.phones["creator"], pair.phones["invitee"]]
    try:
        made = await gateway.create_group(_group_name(talk), phones)
    except gw.WhatsAppError as exc:
        pair.problem = "unreachable"
        wait = RETRY_AFTER_SECONDS if exc.maybe_done else RETRY_SOON_SECONDS
        _not_before[pair.id] = time.monotonic() + wait
        if exc.maybe_done:
            # Counted, and not tried again at once: every try could be one
            # more group on both people's phones.
            tries.append(time.monotonic())
            await record_whatsapp_group_made(_now())
        return
    tries.append(time.monotonic())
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
    """The code this person still has to send, if it hasn't run out. The
    invited person's waits while the creator isn't in: it shows their number."""
    pending = pair.pending.get(role) if pair else None
    if pending is None or (role == "invitee" and "creator" not in pair.phones):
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
        text = _proof_text(talk, role, pending.code)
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
        can_join=_accepted(talk, role) and (role == "creator" or them.opted_in),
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
        async with _lock(pair.partner_id):
            pair = await find_pair(talk)
            if pair and not pair.group_id:
                await _ensure_group(pair, talk)
                await _save(pair)
    return await _with_proof(_status(talk, role, pair), talk, role, pair)


async def _take_number(pair: WhatsAppPair, talk: Talk, role: str, phone: str, asked_at: str) -> str:
    """This person has shown the number is theirs: use it. The caller holds
    the pair's lock and saves the pair."""
    if pair.phones.get(_other(role)) == phone:
        pair.pending.pop(role, None)
        return "the other person's number"
    if role in pair.phones:
        pair.pending.pop(role, None)
        return "already joined"
    pair.phones[role] = phone
    if role not in pair.proven:
        pair.proven.append(role)
    pair.consented_at[role] = asked_at
    pair.pending.pop(role, None)
    await _ensure_group(pair, talk)
    return "number confirmed"


async def _confirm_number(payload: dict, chat: str) -> Optional[str]:
    """A one-to-one message to Diadi's number holding someone's code. The
    number it came from is the one used, whatever they typed: only that browser
    was shown the code, and WhatsApp says which phone sent it. None when the
    message has no code we're waiting for."""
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
    async with _lock(pair.partner_id):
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
        # The whole message, so nobody is led to join by sending a code hidden
        # in other words.
        sent = unicodedata.normalize("NFC", " ".join(body.split()))
        if sent.casefold() != _proof_text(talk, role, code).casefold():
            return "other words"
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
    async with _lock(_partner_id_of(talk)):
        pair = await _pair_for(talk)
        if role == "invitee" and "creator" not in pair.phones:
            raise JoinRefused(f"{name_of(talk, 'creator')} has to join first")
        if pair.phones.get(_other(role)) == phone:
            raise JoinRefused("That's the other person's number")
        if pair.phones.get(role) == phone:
            # Already theirs, and in use.
            pair.pending.pop(role, None)
        elif role in pair.phones:
            # Never swapped in place: the chat would go on with someone new in
            # it, and the old phone would still be there.
            raise JoinRefused("Press Stop syncing first, then join with the new number")
        elif role == "creator" and phone == own:
            # The linked phone itself. Only its owner's calls get this far.
            await _take_number(pair, talk, role, phone, _now())
        else:
            # Not the number typed: it may be anyone's, and it isn't needed.
            pair.pending[role] = WhatsAppPending(
                code="".join(secrets.choice(CODE_LETTERS) for _ in range(8)),
                asked_at=_now(),
                talk_id=talk.id,
            )
        await _save(pair)
    return await _with_proof(_status(talk, role, pair), talk, role, pair)


async def _stop(pair: WhatsAppPair, notice: str) -> None:
    """Say why in the group, then leave it. The group stays the pair's. On a
    call that isn't the owner's, leave without a word: nothing more goes out
    from their phone there."""
    if pair.group_id:
        if not await _may_have_chat(pair.owner_account_id):
            notice = ""
        _schedule(_send_spaced(pair.group_id, notice, then_leave=True))


async def opt_out(talk: Talk, role: str) -> WhatsAppStatus:
    """Stop syncing for this pair and delete this person's number."""
    from core.database import delete_whatsapp_pair

    on = await on_for(talk)
    pair = await find_pair(talk)
    if pair is None or (role not in pair.phones and role not in pair.pending):
        return _status(talk, role, pair) if on else off_status(talk, role)
    async with _lock(pair.partner_id):
        pair = await find_pair(talk)
        if pair is None:
            return _status(talk, role, None) if on else off_status(talk, role)
        was_in = role in pair.phones
        pair.phones.pop(role, None)
        pair.pending.pop(role, None)
        pair.proven = [r for r in pair.proven if r != role]
        pair.consented_at.pop(role, None)
        pair.invite_sent = [r for r in pair.invite_sent if r != role]
        if pair.group_id and was_in:
            await _stop(
                pair,
                f"{_called(talk, role)} turned off WhatsApp sync in Diadi, so Diadi has "
                "deleted their number and stopped syncing this chat. Diadi is leaving; "
                "the chat stays yours.",
            )
            pair.group_id = None
            # A number from before codes counted only while that chat existed.
            pair.phones = {r: p for r, p in pair.phones.items() if r in pair.proven}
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
    # Not while a number is being confirmed: that would save the pair again.
    async with _lock(pair.partner_id):
        pair = await find_pair(talk)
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
    who = _called(talk, message.role)
    if item.kind == "whatsapp":
        if message.text:
            _post(pair, f"{who}: {_quoted(message.text)}", message.role)
        return
    parts = []
    if message.status == "done":
        parts.append(f'{who} marked "{_one_line(item.title)}" done.')
    if message.text:
        parts.append(f'{who} on "{_one_line(item.title)}": {_quoted(message.text)}')
    if parts:
        _post(pair, "\n".join(parts), message.role)


async def on_talk_request(talk: Talk, request: TalkRequest) -> None:
    pair = await _active_pair(talk)
    if pair is None:
        return
    text = f"{_called(talk, request.from_role)} would like to talk about: {_one_line(request.goal)}"
    link = _link(talk, _other(request.from_role))
    if link:
        text += f"\nAnswer in Diadi: {link}"
    _post(pair, text, request.from_role)


async def on_summary_ready(talk: Talk) -> None:
    pair = await _active_pair(talk)
    if pair is None:
        return
    text = f"Your Diadi summary is ready: {_one_line(talk.goal)}"
    links = [(_called(talk, r), _link(talk, r)) for r in BOTH]
    if all(link for _, link in links):
        text += "\n" + "\n".join(f"{name}: {link}" for name, link in links)
    _post(pair, text, "diadi")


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
        async with _lock(pair.partner_id):
            # As it is now: someone may have left since the message came in.
            pair = _from_row(await find_whatsapp_pair_by_group(chat))
            if pair:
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
    _chats_tried.clear()
    _not_before.clear()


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
