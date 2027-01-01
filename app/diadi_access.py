"""Who is asking, and who they talk with: the helpers every Diadi route shares.

Each Diadi feature has its own route module (talks, partners, prep, WhatsApp,
goals, analysis, coaching, profile, ...). They all need the same few answers:
which browser and account is calling, what their role in a talk is, how
much they may do per hour, and who the people they talk with are. Those
answers live here, in one module with no routes of its own, so a feature
module imports them at the top instead of reaching into another feature's
private helpers.

app/diadi_routes.py still exposes the old underscore names (``_me``,
``_role_for``, ...) as aliases of these, so code written against them keeps
working. New code should import from here.
"""

import hashlib
import hmac
from datetime import datetime
from typing import Optional

from fastapi import HTTPException, Request, status

from app.diadi_models import Talk, TalkStatus
from core.diadi_env import app_url, client_ip, is_development
from core.rate_limit import enforce, under_total
from meetingbaas_pipecat.utils.logger import logger

BOTH_ROLES = {"creator", "invitee"}

# What someone who gave no name is called.
UNNAMED = "The other person"

# A talk took place once it has started. One being set up, waiting for an
# answer, ready or declined is only a plan.
HELD = {TalkStatus.IN_PROGRESS, TalkStatus.PAUSED, TalkStatus.ENDING, TalkStatus.ENDED}


# =============================================================================
# Who is asking
# =============================================================================


def me(client_request: Request):
    """This browser's session and, once signed in, its account."""
    return (
        getattr(client_request.state, "user_session_id", None),
        getattr(client_request.state, "account_id", None),
    )


def role_of(talk: Talk, session_id: Optional[str], account_id: Optional[str]):
    """'creator', 'invitee' or None for a person known by session and account.

    The creator is the browser that made the talk or, once they sign in, their
    account on any device. The partner is known here only by an account they
    signed in to keep the talk; without one, their invite link is their way in."""
    if session_id and session_id == talk.owner_session_id:
        return "creator"
    if account_id and account_id == talk.owner_account_id:
        return "creator"
    if account_id and account_id == talk.invitee_account_id:
        return "invitee"
    return None


def role_for(talk: Talk, invite_token: Optional[str], client_request: Request) -> str:
    """'invitee' if the invite token matches; otherwise the caller's role by
    session or account; otherwise 403."""
    if invite_token:
        if not talk.invite_token or not hmac.compare_digest(
            invite_token.encode(), talk.invite_token.encode()
        ):
            raise HTTPException(status_code=403, detail="Invalid invite token")
        return "invitee"
    role = role_of(talk, *me(client_request))
    if role:
        return role
    raise HTTPException(status_code=403, detail="Not part of this call")


async def role_in_talk(
    talk_id: str, client_request: Request, invite_token: Optional[str] = None
) -> Optional[str]:
    """The caller's role ('creator' or 'invitee'), 403 if not part of the
    talk, or None for a talk with no owner to check (internal or very old)."""
    from core.talk_store import get_talk_async

    talk = await get_talk_async(talk_id)
    if talk is None or talk.owner_session_id is None:
        return None
    return role_for(talk, invite_token, client_request)


async def require_part_of_talk(
    talk_id: str, client_request: Request, invite_token: Optional[str] = None
) -> None:
    """403 unless the caller is the talk's creator (by session) or, where an
    invite token is accepted, its partner. A missing talk is left to the route
    to report. Talks made without a session (internal or very old ones) have
    no owner to check."""
    from core.talk_store import get_talk_async

    talk = await get_talk_async(talk_id)
    if talk is None or talk.owner_session_id is None:
        return
    role_for(talk, invite_token, client_request)


def limit(client_request: Request, bucket: str, per_hour: int, message: str) -> None:
    """Per browser, and per address (three times as much, for shared networks)."""
    session_id, _account_id = me(client_request)
    enforce(
        bucket,
        [
            ("session", session_id),
            ("ip", client_ip(client_request.headers, client_request.client)),
        ],
        default_per_hour=per_hour,
        message=message,
    )


def limit_model_calls(about: str) -> None:
    """How often Diadi asks the model for people, per hour: about one call or
    one person (its id), and in all. A new browser is free and the address can
    be made up by calling the backend directly, so these count neither."""
    message = "Diadi has helped a lot just now. Try again in an hour."
    enforce(
        "model_calls_each",
        [("about", about)],
        default_per_hour=200,
        message=message,
    )
    if not under_total("model_calls_total", 600):
        logger.warning("[DIADI] This hour's model calls are used up")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=message,
            headers={"Retry-After": "600"},
        )


def app_url_for(client_request: Request) -> str:
    """The web app's address for links in emails and invites.

    Production uses DIADI_APP_URL only: a link built from the request's Host
    header could point at any site the caller names."""
    configured = app_url()
    if configured:
        return configured
    if not is_development():
        logger.error("[DIADI] DIADI_APP_URL is not set; refusing to build links")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="This server's web address isn't set up yet (DIADI_APP_URL)",
        )
    host = client_request.headers.get("x-forwarded-host") or client_request.headers.get(
        "host", "localhost:3000"
    )
    return client_request.headers.get("x-forwarded-proto", "http") + "://" + host


# =============================================================================
# A talk, from one side
# =============================================================================


def is_remembered(talk: Talk) -> bool:
    """Both people chose 'Remember our talks' for this talk."""
    return BOTH_ROLES.issubset(talk.remembered_by)


def held_at(talk: Talk) -> Optional[str]:
    """When a talk took place, or None if it hasn't. Talks from before start
    times were kept fall back to when they were set up. Those times were saved
    in UTC without saying so; a browser would read them as its own local time,
    so the zone is added here."""
    if talk.status not in HELD:
        return None
    at = talk.started_at or talk.created_at
    return at if datetime.fromisoformat(at).tzinfo else at + "+00:00"


def partner_id_of(talk) -> str:
    """Which of the creator's partners a talk is with. Talks made before
    partner ids existed fall back to the typed name."""
    from core.relationship_health import partner_key

    return talk.partner_id or partner_key(talk.partner_name)


def creator_name(talk: Talk) -> str:
    creator = next((p for p in talk.participants if p.role == "creator"), None)
    return creator.name if creator else UNNAMED


def other_name(talk: Talk, role: str) -> str:
    """The other person's name, as this person knows them."""
    return talk.partner_name if role == "creator" else creator_name(talk)


def open_path(talk: Talk, role: str) -> str:
    """Where this person opens the talk in the web app."""
    if role == "invitee":
        return f"/invite/{talk.invite_token}"
    return f"/talks/{talk.id}"


def inviter_id(first_talk: Talk) -> str:
    """The partner id, from the invited person's side, for whoever invited
    them: taken from the first talk they were invited to, so it stays the same
    when the inviter later signs in or uses another device."""
    seed = first_talk.owner_session_id or first_talk.id
    return "i_" + hashlib.sha256(seed.encode()).hexdigest()[:16]


async def unheard_follow_ups(talk) -> set:
    """Ids of the follow-ups that came from a summary written without hearing
    the call and that nobody has acted on (no note, never marked anything).
    They are shown with that said, and left out of every count."""
    from core.talk_store import get_summary_async

    summary = await get_summary_async(talk.id)
    if not summary or not summary.unheard:
        return set()
    return {
        f.id
        for f in talk.follow_ups
        if f.kind in ("agreement", "action")
        and not (f.added_by or f.messages or f.status != "open")
    }


def counts_as_agreed(follow_up, unheard: bool) -> bool:
    """Whether an agreement or action item counts as agreed. From a summary
    written without hearing the call, only when someone added it by hand or
    marked it done: a note, or "needs a change", may be disputing it."""
    return bool(follow_up.added_by) or (unheard and follow_up.status == "done")


async def talk_record(talk):
    """What relationship health reads from one talk: check-ins, balance,
    escalations and (when a real summary exists) agreements."""
    from core.relationship_health import CheckInScores, TalkRecord
    from core.talk_store import get_summary_async

    summary = await get_summary_async(talk.id)
    # A facts-only summary says nothing about agreements, and neither does a
    # list left empty by dropping or taking out what was wrong.
    unheard = bool(summary and summary.unheard)
    listed = None
    if summary and not (summary.fallback or unheard):
        listed = len(summary.key_agreements)
        if not listed and summary.agreements_unsure:
            listed = None
    # Agreements one of them wrote down, and any marked done from a summary
    # written without hearing the call.
    added = sum(
        1
        for f in talk.follow_ups
        if f.kind == "agreement" and counts_as_agreed(f, unheard)
    )
    balance = summary.balance.status if summary and summary.balance else None
    # Older summaries filled in "balanced" when nothing had measured it.
    if unheard and balance == "balanced":
        balance = None
    return TalkRecord(
        talk_id=talk.id,
        created_at=talk.created_at,
        check_ins=[
            CheckInScores(c.role, c.felt_heard, c.understood, c.progress)
            for c in talk.check_ins
        ],
        balance_status=talk.balance_status or balance,
        escalations=talk.intervention_counts.get("escalation", 0),
        agreements=(listed or 0) + added if added else listed,
        unheard=unheard,
    )


async def calls_show(talks):
    """What the finished calls with someone show about the two of you, from
    those both agreed Diadi may remember."""
    from core.relationship_health import assess, not_remembered

    remembered = [
        await talk_record(t) for t in talks if t.status == TalkStatus.ENDED and is_remembered(t)
    ]
    return assess(remembered) if remembered else not_remembered()


# =============================================================================
# The people someone talks with
# =============================================================================


async def stored_partners(session_id: Optional[str], account_id: Optional[str]) -> dict:
    """Partners this person added themselves: id -> row."""
    from core.database import partners_for

    return {row["id"]: row for row in await partners_for(session_id, account_id)}


async def my_partner_row(partner_id: str, client_request: Request) -> dict:
    """A partner the caller added themselves, or 404."""
    row = (await stored_partners(*me(client_request))).get(partner_id)
    if not row:
        raise HTTPException(status_code=404, detail="Partner not found")
    return row


async def partner_groups(owner_session_id: Optional[str], account_id: Optional[str] = None):
    """The talks this person started, grouped by partner, oldest first."""
    from core.talk_store import talks_for_person

    if not owner_session_id and not account_id:
        return {}
    groups = {}
    for talk in await talks_for_person(owner_session_id, account_id):
        if role_of(talk, owner_session_id, account_id) == "creator":
            groups.setdefault(partner_id_of(talk), []).append(talk)
    return groups


async def people(session_id: Optional[str], account_id: Optional[str]):
    """Everyone this person has talked with: partner id -> (talks oldest first,
    their role in each talk). Talks they were invited to (kept on their
    account) join the talks they started with the same person."""
    from core.talk_store import talks_for_person

    if not session_id and not account_id:
        return {}
    started, invited = {}, {}
    roles = {}
    for talk in await talks_for_person(session_id, account_id):
        role = role_of(talk, session_id, account_id)
        roles[talk.id] = role
        if role == "creator":
            started.setdefault(partner_id_of(talk), []).append(talk)
        elif role == "invitee":
            who = talk.owner_account_id or talk.owner_session_id or talk.id
            invited.setdefault(who, []).append(talk)
    # The same person can be on both sides: they invited me, and I invited
    # them (to their account). Put those talks together.
    for talks in invited.values():
        inviter = inviter_id(talks[0])
        owner_account = talks[-1].owner_account_id
        home = inviter if inviter in started else None
        if home is None and owner_account:
            home = next(
                (
                    pid
                    for pid, mine in started.items()
                    if any(t.invitee_account_id == owner_account for t in mine)
                ),
                None,
            )
        started.setdefault(home or inviter, []).extend(talks)
    return {
        pid: (sorted(talks, key=lambda t: t.created_at), roles)
        for pid, talks in started.items()
    }


# =============================================================================
# Names you gave people yourself
# =============================================================================
#
# A call's own record is shared: the invited person's link, the facilitator
# and the summary read it. So a name you gave someone (partners.name, once
# partners.name_before is set) is never written into a call. It is put on the
# copy that goes to you, here.


async def renamed_calls(
    session_id: Optional[str], account_id: Optional[str]
) -> dict[str, str]:
    """Your calls with people you renamed: call id -> your name for them."""
    renamed = {
        pid: row["name"]
        for pid, row in (await stored_partners(session_id, account_id)).items()
        if row.get("name_before")
    }
    if not renamed:
        return {}
    return {
        talk.id: renamed[pid]
        for pid, (talks, _roles) in (await people(session_id, account_id)).items()
        if pid in renamed
        for talk in talks
    }


def as_you_call_them(talk: Talk, role: Optional[str], name: Optional[str]) -> Talk:
    """A copy of a call for one person, with their own name for the other.
    Only ever for the answer to that person: never save it."""
    if not name or role not in BOTH_ROLES:
        return talk
    other = "invitee" if role == "creator" else "creator"
    changed: dict = {
        "participants": [
            p.model_copy(update={"name": name}) if p.role == other else p
            for p in talk.participants
        ]
    }
    if role == "creator":
        changed["partner_name"] = name
        if talk.title == f"Call with {talk.partner_name}":
            changed["title"] = f"Call with {name}"
    return talk.model_copy(update=changed)


async def your_name_for(talk: Talk, role: str, client_request: Request) -> str:
    """The other person's name as the caller knows them. Someone here by an
    invite link alone has given nobody a name."""
    who = me(client_request)
    if role == role_of(talk, *who):
        yours = (await renamed_calls(*who)).get(talk.id)
        if yours:
            return yours
    return other_name(talk, role)
