"""Your profile and settings.

- GET /me/profile: who you are in Diadi and what you've done there, all
  counted from your talks and the people you added. Nothing is estimated
  and there are no scores.
- GET/PUT /me/preferences: the facilitator role new talks start with. Kept
  on your account once you sign in, otherwise on this browser.
"""

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Request

from app.diadi_models import (
    Preferences,
    Profile,
    ProfileCounts,
    ProfileTalk,
    TalkStatus,
)

router = APIRouter(include_in_schema=False)

ACTIVE = {
    TalkStatus.DRAFT,
    TalkStatus.PENDING_CONSENT,
    TalkStatus.READY,
    TalkStatus.IN_PROGRESS,
    TalkStatus.PAUSED,
}
RECENT = 5


def _owner(session_id: Optional[str], account_id: Optional[str]) -> Optional[str]:
    if account_id:
        return f"account:{account_id}"
    if session_id:
        return f"session:{session_id}"
    return None


def _item(talk, role: str, yours: dict) -> ProfileTalk:
    from app.diadi_routes import _other_name

    return ProfileTalk(
        talk_id=talk.id,
        goal=talk.goal,
        other_name=yours.get(talk.id) or _other_name(talk, role),
        status=talk.status.value,
        when=talk.scheduled_at or talk.created_at,
        role=role,
        invite_token=talk.invite_token if role == "invitee" else None,
    )


@router.get("/me/profile", response_model=Profile)
async def my_profile(client_request: Request):
    """Your profile, counted from your talks."""
    from app.diadi_access import (
        UNNAMED,
        counts_as_agreed,
        renamed_calls,
    )
    from app.diadi_routes import _creator_name, _me, _people, _role_of, _seed_follow_ups, _stored
    from core.database import get_account
    from core.talk_store import get_summary_async, talks_for_person

    session_id, account_id = _me(client_request)
    account = await get_account(account_id) if account_id else None
    talks = await talks_for_person(session_id, account_id) if (session_id or account_id) else []
    mine = [(t, _role_of(t, session_id, account_id)) for t in talks]
    mine = [(t, r) for t, r in mine if r]

    ended = [
        (await _seed_follow_ups(t), r) for t, r in mine if t.status == TalkStatus.ENDED
    ]
    active = [(t, r) for t, r in mine if t.status in ACTIVE]
    minutes = 0
    follow_ups = []
    for talk, _role in ended:
        summary = await get_summary_async(talk.id)
        if summary:
            minutes += summary.duration_minutes or 0
        unheard = bool(summary and summary.unheard)
        follow_ups += [
            f
            for f in talk.follow_ups
            if f.kind in ("agreement", "action")
            and (not unheard or counts_as_agreed(f, unheard))
        ]
    people = set(await _people(session_id, account_id)) | set(await _stored(session_id, account_id))

    name = account.get("name") if account else None
    if not name:
        started = sorted((t for t, r in mine if r == "creator"), key=lambda t: t.created_at)
        name = _creator_name(started[-1]) if started else None
        if name in (UNNAMED, "Your partner"):  # calls before UNNAMED used the second
            name = None

    yours = await renamed_calls(session_id, account_id)

    def when(pair) -> str:
        return pair[0].scheduled_at or pair[0].created_at

    return Profile(
        signed_in=bool(account),
        name=name,
        email=account["email"] if account else None,
        member_since=account["created_at"] if account else None,
        counts=ProfileCounts(
            talks_held=len(ended),
            minutes_talked=minutes,
            people=len(people),
            agreements=len(follow_ups),
            follow_ups_done=sum(1 for f in follow_ups if f.status == "done"),
            coming_up=len(active),
        ),
        active=[_item(t, r, yours) for t, r in sorted(active, key=when)],
        recent=[_item(t, r, yours) for t, r in sorted(ended, key=when, reverse=True)[:RECENT]],
    )


@router.get("/me/preferences", response_model=Preferences)
async def my_preferences(client_request: Request):
    from app.diadi_routes import _me
    from core.database import get_preferences

    owner = _owner(*_me(client_request))
    row = await get_preferences(owner) if owner else None
    return Preferences(facilitator=row["facilitator"] if row else None)


@router.put("/me/preferences", response_model=Preferences)
async def save_preferences(body: Preferences, client_request: Request):
    from fastapi import HTTPException

    from app.diadi_routes import _limit, _me
    from core.database import set_preferences

    owner = _owner(*_me(client_request))
    if not owner:
        raise HTTPException(status_code=401, detail="No session")
    _limit(client_request, "preferences", 60, "Too many changes. Try again later.")
    facilitator = body.facilitator.value if body.facilitator else None
    await set_preferences(owner, facilitator, datetime.now(timezone.utc).isoformat())
    return Preferences(facilitator=facilitator)
