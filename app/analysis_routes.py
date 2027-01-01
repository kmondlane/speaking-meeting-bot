"""What Diadi makes of a partner, beyond the facts (core/chat_analysis.py).

- GET /partners/{id}/analysis: the read of your WhatsApp chat with someone
  you brought in. Only the person who brought them in can ask; to anyone
  else the partner doesn't exist. Asking starts a new read when the chat
  changed.
- POST /partners/{id}/analysis/read: read it again now.
- POST /partners/{id}/analysis/clear: the read says someone may be at risk,
  and the person says nobody is.
- GET /chats/glances: for the home screen, each of your kept chats in a
  line: where the read stands, its insight and first next step. Only for
  the person who brought the chats in. Never asks the model itself, but
  starts a read that should have run and hasn't.
- GET /people/changes: a short mark that moves whenever anything a status,
  its reason, the home lines or Coming up rest on changes, such as a message
  kept by live sync or a read finishing. The screens ask for it often and
  fetch the rest only when it moves. Opens no message, asks no model and
  starts no read.
- GET /partners/{id}/journey: the pair's health status after each linked
  talk, in words. Built from talks, so both people may see it, like the
  status itself. With it, for the owner of the partner alone, when that
  person called them on WhatsApp.

The legal question about analysing the other person's messages is open;
DIADI_CHAT_IMPORT=off or DIADI_CHAT_ANALYSIS=off turns the read off.
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Request, Response

from app.diadi_access import me, stored_partners
from app.diadi_models import (
    ChatAnalysis,
    ChatGlance,
    ChatGlances,
    ClearAtRisk,
    JourneyPoint,
    PartnerJourney,
    PeopleChanges,
)
from core import chat_analysis, goal_proposals, people_changes, whatsapp_calls
from core.rate_limit import enforce

# The answer has the words of a chat in it: no browser or proxy keeps a copy.
NOT_KEPT = {"Cache-Control": "no-store, private"}

router = APIRouter(include_in_schema=False)


async def _mine(partner_id: str, client_request: Request) -> dict:
    from app.diadi_routes import _my_partner_row

    return await _my_partner_row(partner_id, client_request)


async def _analysis(row: dict, client_request: Request, again: bool = False) -> ChatAnalysis:
    dismissed = await goal_proposals.dismissed(*me(client_request), row["id"])
    read = await chat_analysis.read(
        row["id"],
        row["name"],
        chat_analysis.own_words(row.get("relationship_context"), row.get("relationship_by")),
        again=again,
    )
    result = read.pop("result", None) or {}
    return ChatAnalysis(**read, **_without_dismissed_goals(result, dismissed))


def _without_dismissed_goals(result: dict, dismissed: set[str]) -> dict:
    """A goal the person dismissed isn't offered again anywhere the read
    shows. A next step keeps its place without its goal."""
    if not dismissed or not result:
        return result
    out = dict(result)
    goal = out.get("proposed_goal")
    if goal and goal_proposals.chat_goal_id(goal) in dismissed:
        out["proposed_goal"] = None
    out["next_steps"] = [
        {**step, "goal": None} if goal_proposals.chat_goal_id(step) in dismissed else step
        for step in out.get("next_steps") or []
    ]
    return out


@router.get("/chats/glances", response_model=ChatGlances)
async def chat_glances(client_request: Request):
    """Each chat you keep, in a line. Only you see it."""
    from core import chat_store

    rows = await stored_partners(*me(client_request))
    people = []
    for kept in await chat_store.get_imports(list(rows)) if rows else []:
        partner_id = kept["partner_id"]
        dismissed = await goal_proposals.dismissed(*me(client_request), partner_id)
        await chat_analysis.catch_up(partner_id)
        seen = await chat_analysis.glance(partner_id, kept, dismissed)
        if seen["read"] == "waiting":
            # Brought in before reads started by themselves, or a read cut
            # short by a restart: start it now.
            await chat_store.read_now(partner_id)
            seen = await chat_analysis.glance(partner_id, kept, dismissed)
        if seen["read"] == "waiting":
            seen["read"] = "reading"
        people.append(
            ChatGlance(
                partner_id=partner_id,
                messages=kept["messages"] or 0,
                newest_at=kept["newest_at"],
                **seen,
            )
        )
    return ChatGlances(people=people)


@router.get("/people/changes", response_model=PeopleChanges)
async def people_changes_now(client_request: Request):
    """Whether anything behind your people's statuses changed. Only you see it,
    and it is only a mark: nothing about anyone can be read from it."""
    from app.diadi_access import people
    from core.talk_store import get_summary_async

    session_id, account_id = me(client_request)
    rows = await stored_partners(session_id, account_id)
    stamp = await people_changes.stamp(rows, rows=rows)
    # People known from calls, started or invited to (as People lists them):
    # a call ending, its summary arriving or being remembered moves their
    # status. Talk ids are the caller's own.
    talks = []
    for pid, (group, _roles) in (await people(session_id, account_id)).items():
        for t in group:
            summary = await get_summary_async(t.id) if t.status.value == "ended" else None
            talks.append(
                (
                    pid,
                    t.id,
                    t.status.value,
                    tuple(sorted(t.remembered_by)),
                    len(t.check_ins),
                    # A first note moves the open count of an item from a summary
                    # written without hearing the call.
                    tuple((f.status, bool(f.messages)) for f in t.follow_ups),
                    None if summary is None else bool(summary.fallback),
                )
            )
    if talks:
        import hashlib

        stamp = hashlib.sha256(f"{stamp}{sorted(talks)!r}".encode()).hexdigest()[:20]
    return PeopleChanges(stamp=stamp)


@router.get("/partners/{partner_id}/analysis", response_model=ChatAnalysis)
async def partner_analysis(partner_id: str, client_request: Request, response: Response):
    """What Diadi makes of your chat with this person. Only you see it."""
    response.headers.update(NOT_KEPT)
    return await _analysis(await _mine(partner_id, client_request), client_request)


@router.post("/partners/{partner_id}/analysis/read", response_model=ChatAnalysis)
async def read_again(partner_id: str, client_request: Request, response: Response):
    """Read the chat again now, if it changed or the last read failed."""
    response.headers.update(NOT_KEPT)
    row = await _mine(partner_id, client_request)
    session_id = getattr(client_request.state, "user_session_id", None)
    enforce(
        "chat_analysis",
        [("session", session_id), ("account", getattr(client_request.state, "account_id", None))],
        default_per_hour=12,
        message="Diadi has read this a lot just now. Try again in an hour.",
    )
    return await _analysis(row, client_request, again=True)


@router.post("/partners/{partner_id}/analysis/clear", response_model=ChatAnalysis)
async def clear_at_risk(
    partner_id: str,
    client_request: Request,
    response: Response,
    body: Optional[ClearAtRisk] = None,
):
    """Nobody is at risk here: takes that away, until a newer message says
    otherwise. Nothing else does. Does nothing when no read says so, and refuses
    when the chat was read again since the page showed it."""
    response.headers.update(NOT_KEPT)
    row = await _mine(partner_id, client_request)
    try:
        await chat_analysis.clear_at_risk(row["id"], seen=body.seen if body else None)
    except chat_analysis.ReadSince:
        raise HTTPException(
            status_code=409,
            detail="Diadi has read this chat again since you opened this. "
            "Look at what it shows now, then decide.",
        ) from None
    return await _analysis(row, client_request)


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
    # Only a partner you added yourself has calls, so nobody sees another's.
    calls = await whatsapp_calls.calls_for(partner_id) if partner_id in stored else []
    if partner_id not in people:
        if partner_id not in stored:
            raise HTTPException(status_code=404, detail="Partner not found")
        return PartnerJourney(
            partner_id=partner_id,
            name=stored[partner_id]["name"],
            points=[],
            whatsapp_calls=calls,
        )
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
                title=talk.goal or talk.title or "A call",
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
    return PartnerJourney(partner_id=partner_id, name=name, points=points, whatsapp_calls=calls)
