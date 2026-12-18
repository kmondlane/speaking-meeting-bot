"""What Diadi makes of a partner, beyond the facts (core/chat_analysis.py).

- GET /partners/{id}/analysis: the read of your WhatsApp chat with someone
  you brought in. Only the person who brought them in can ask; to anyone
  else the partner doesn't exist. Asking starts a new read when the chat
  changed.
- POST /partners/{id}/analysis/read: read it again now.
- GET /partners/{id}/journey: the pair's health status after each linked
  talk, in words. Built from talks, so both people may see it, like the
  status itself.

The legal question about analysing the other person's messages is open;
DIADI_CHAT_IMPORT=off or DIADI_CHAT_ANALYSIS=off turns the read off.
"""

from fastapi import APIRouter, HTTPException, Request

from app.diadi_models import ChatAnalysis, JourneyPoint, PartnerJourney
from core import chat_analysis
from core.rate_limit import enforce

router = APIRouter(include_in_schema=False)


async def _mine(partner_id: str, client_request: Request) -> dict:
    from app.diadi_routes import _my_partner_row

    return await _my_partner_row(partner_id, client_request)


async def _analysis(row: dict, again: bool = False) -> ChatAnalysis:
    read = await chat_analysis.read(
        row["id"],
        row["name"],
        chat_analysis.own_words(row.get("relationship_context"), row.get("relationship_by")),
        again=again,
    )
    result = read.pop("result", None) or {}
    return ChatAnalysis(**read, **result)


@router.get("/partners/{partner_id}/analysis", response_model=ChatAnalysis)
async def partner_analysis(partner_id: str, client_request: Request):
    """What Diadi makes of your chat with this person. Only you see it."""
    return await _analysis(await _mine(partner_id, client_request))


@router.post("/partners/{partner_id}/analysis/read", response_model=ChatAnalysis)
async def read_again(partner_id: str, client_request: Request):
    """Read the chat again now, if it changed or the last read failed."""
    row = await _mine(partner_id, client_request)
    session_id = getattr(client_request.state, "user_session_id", None)
    enforce(
        "chat_analysis",
        [("session", session_id), ("account", getattr(client_request.state, "account_id", None))],
        default_per_hour=12,
        message="Diadi has read this a lot just now. Try again in an hour.",
    )
    return await _analysis(row, again=True)


@router.get("/partners/{partner_id}/journey", response_model=PartnerJourney)
async def partner_journey(partner_id: str, client_request: Request):
    """How the pair's status stood after each linked talk, oldest first."""
    from app.diadi_models import TalkStatus
    from app.diadi_routes import (
        _is_remembered,
        _me,
        _open_path,
        _other_name,
        _people,
        _stored,
        _talk_record,
    )
    from core.relationship_health import assess

    me = _me(client_request)
    people = await _people(*me)
    stored = await _stored(*me)
    if partner_id not in people:
        if partner_id not in stored:
            raise HTTPException(status_code=404, detail="Partner not found")
        return PartnerJourney(partner_id=partner_id, name=stored[partner_id]["name"], points=[])
    talks, roles = people[partner_id]
    records = []
    points = []
    for talk in talks:
        if talk.status != TalkStatus.ENDED or not _is_remembered(talk):
            continue
        records.append(await _talk_record(talk))
        result = assess(list(records))
        points.append(
            JourneyPoint(
                talk_id=talk.id,
                created_at=talk.created_at,
                title=talk.goal or talk.title or "A talk",
                status=result.status.value,
                label=result.label,
                open_path=_open_path(talk, roles.get(talk.id, "creator")),
            )
        )
    latest = talks[-1]
    name = (
        stored[partner_id]["name"]
        if partner_id in stored
        else _other_name(latest, roles.get(latest.id, "creator"))
    )
    return PartnerJourney(partner_id=partner_id, name=name, points=points)
