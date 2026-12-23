"""GET /goals: every talk's goal, for the Goals hub (Stitch diadi_home_hub_3,
_4, _6, _7).

Built only from what's real: each talk's goal, who it's with, where the talk
is, and the agreements and actions from its summary with their status (the
same follow-ups both people see). Talk requests not yet set up are goals
too. No categories, scores or percentages: progress is "2 of 3 done".

For someone with no open goal, Diadi proposes one, from a talk you had or the
chat you brought in (core/goal_proposals.py), never from anything else:

- POST /goals/proposals/{id}/accept: keep it, as it is or in your own words.
  It joins your goals, for you alone, until a talk is set up with it.
- POST /goals/proposals/{id}/dismiss: put it away for good.
- POST /goals/saved: keep a goal of your own with someone, in your words.
  No call is planned, and only you see it.
- DELETE /goals/saved/{id}: stop keeping a goal. It isn't proposed again.
"""

import re
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request

from app.diadi_access import limit, me, open_path, other_name, people, stored_partners
from app.diadi_models import (
    GoalItem,
    GoalList,
    GoalProposal,
    GoalStep,
    OwnGoal,
    ProposalAccept,
    ProposalDismiss,
    TalkStatus,
)
from core import goal_proposals

router = APIRouter(include_in_schema=False)

# As core/goal_proposals.py makes them: from a chat or from a talk.
_PROPOSAL_ID = re.compile(r"[ct][0-9a-f]{12}")

_SETTING_UP = {TalkStatus.DRAFT, TalkStatus.PENDING_CONSENT, TalkStatus.READY}
_LIVE = {TalkStatus.IN_PROGRESS, TalkStatus.PAUSED, TalkStatus.ENDING}


def _stage(talk, steps) -> str:
    if talk.status in _SETTING_UP:
        return "setting_up"
    if talk.status in _LIVE:
        return "live"
    waiting = any(s.status != "done" and not s.unheard for s in steps)
    return "follow_up" if waiting else "done"


async def goal_items(
    known: dict, names: dict[str, str], marks: list[dict]
) -> list[GoalItem]:
    """Every goal of one person's: their talks', the talks asked for but not
    set up, and the ones they keep for themselves. "Coming up"
    (app/coming_up_routes.py) takes its planned calls from these too."""
    from app.diadi_access import unheard_follow_ups
    from app.diadi_routes import _seed_follow_ups

    goals = []
    for partner_id, (talks, roles) in known.items():
        name = names[partner_id]
        for talk in talks:
            if talk.status == TalkStatus.ARCHIVED:
                continue
            role = roles.get(talk.id, "creator")
            talk = await _seed_follow_ups(talk)
            untouched = await unheard_follow_ups(talk)
            steps = [
                GoalStep(
                    id=f.id,
                    kind=f.kind,
                    title=f.title,
                    status=f.status,
                    unheard=f.id in untouched,
                )
                for f in talk.follow_ups
                if f.kind != "whatsapp"
            ]
            if talk.goal.strip():
                goals.append(
                    GoalItem(
                        id=talk.id,
                        goal=talk.goal,
                        partner_id=partner_id,
                        partner_name=name,
                        stage=_stage(talk, steps),
                        talk_status=talk.status.value,
                        when=talk.scheduled_at or talk.created_at,
                        scheduled_at=talk.scheduled_at,
                        open_path=open_path(talk, role),
                        talk_id=talk.id,
                        invite_token=talk.invite_token if role == "invitee" else None,
                        steps=steps,
                        steps_done=sum(1 for s in steps if s.status == "done"),
                    )
                )
            for asked in talk.talk_requests:
                if asked.status not in ("open", "accepted") or asked.next_talk_id:
                    continue
                goals.append(
                    GoalItem(
                        id=asked.id,
                        goal=asked.goal,
                        partner_id=partner_id,
                        partner_name=name,
                        stage="asked",
                        when=asked.chosen_time or asked.created_at,
                        scheduled_at=asked.chosen_time,
                        open_path=open_path(talk, role),
                        talk_id=talk.id,
                        asked_by_you=asked.from_role == role,
                    )
                )
    for kept in marks:
        partner_id = kept["partner_id"]
        if kept["status"] != "saved" or partner_id not in names:
            continue
        goals.append(
            GoalItem(
                id=kept["id"],
                goal=kept["goal"],
                partner_id=partner_id,
                partner_name=names[partner_id],
                stage="saved",
                when=kept["created_at"],
                open_path=f"/talks/new?partner={quote(partner_id, safe='')}&goal={kept['id']}",
            )
        )
    return goals


@router.get("/goals", response_model=GoalList)
async def list_goals(client_request: Request):
    """Your talks' goals, most recent first, and talks asked for but not set up."""
    who = me(client_request)
    known = await people(*who)
    stored = await stored_partners(*who)
    names = names_of(known, stored)
    marks = await goal_proposals.marks_for(*who)
    goals = await goal_items(known, names, marks)
    goals.sort(key=lambda g: g.when, reverse=True)

    have_one = {g.partner_id for g in goals if g.stage != "done"}
    proposals = []
    for partner_id, name in names.items():
        if partner_id not in have_one:
            proposals += await _proposals(partner_id, name, known, stored, marks)
    return GoalList(goals=goals, proposals=proposals)


def names_of(known: dict, stored: dict) -> dict[str, str]:
    """Everyone this person talks with or added: partner id -> name."""
    names = {pid: row["name"] for pid, row in stored.items()}
    for pid, (talks, roles) in known.items():
        names.setdefault(pid, other_name(talks[-1], roles.get(talks[-1].id, "creator")))
    return names


async def _proposals(
    partner_id: str, name: str, known: dict, stored: dict, marks: list[dict]
) -> list[GoalProposal]:
    """What Diadi can propose with one person, without what was already
    accepted or dismissed. The chat is read only for who brought it in."""
    from core.talk_store import get_summary_async

    if partner_id in stored and await goal_proposals.at_risk(partner_id):
        return []
    found = []
    talks, roles = known.get(partner_id, ([], {}))
    ended = [t for t in talks if t.status == TalkStatus.ENDED]
    if ended:
        idea = goal_proposals.from_talk(ended[-1], await get_summary_async(ended[-1].id))
        if idea:
            found.append((idea, open_path(ended[-1], roles.get(ended[-1].id, "creator"))))
    if partner_id in stored:
        found += [(idea, None) for idea in await goal_proposals.from_chat(partner_id)]
    seen = {m["proposal_id"] for m in marks if m["partner_id"] == partner_id}
    return [
        GoalProposal(
            id=idea["id"],
            partner_id=partner_id,
            partner_name=name,
            goal=idea["goal"],
            why=idea["why"],
            source=idea["source"],
            quotes=idea["quotes"],
            talk_at=idea["talk_at"],
            talk_path=path,
        )
        for idea, path in found
        if idea["id"] not in seen
    ]


async def _mine(proposal_id: str, partner_id: str, client_request: Request) -> None:
    """404 unless it's a proposal's id and someone the caller knows. It need
    not be on offer this minute: a new message can start a new read, with
    other ids, while the person is still editing the one they saw."""
    who = me(client_request)
    known = names_of(await people(*who), await stored_partners(*who))
    if partner_id not in known or not _PROPOSAL_ID.fullmatch(proposal_id):
        raise HTTPException(status_code=404, detail="That suggestion is no longer here")


@router.post("/goals/proposals/{proposal_id}/accept", status_code=204)
async def accept_proposal(proposal_id: str, body: ProposalAccept, client_request: Request):
    """Keep a proposed goal, in its own words or yours. Only you see it."""
    limit(client_request, "goal_proposal", 120, "Too many changes. Try again later.")
    await _mine(proposal_id, body.partner_id, client_request)
    await goal_proposals.mark(
        *me(client_request), body.partner_id, proposal_id, "saved", body.goal
    )


@router.post("/goals/proposals/{proposal_id}/dismiss", status_code=204)
async def dismiss_proposal(proposal_id: str, body: ProposalDismiss, client_request: Request):
    """Put a proposed goal away. It isn't proposed again."""
    limit(client_request, "goal_proposal", 120, "Too many changes. Try again later.")
    await _mine(proposal_id, body.partner_id, client_request)
    await goal_proposals.mark(*me(client_request), body.partner_id, proposal_id, "dismissed")


# Goals of your own have no proposal behind them, so nothing else bounds them.
MAX_SAVED_GOALS = 100


@router.post("/goals/saved", status_code=204)
async def add_own_goal(body: OwnGoal, client_request: Request):
    """Keep a goal of your own with someone. Only you see it, and no call is
    planned."""
    limit(client_request, "goal_proposal", 120, "Too many changes. Try again later.")
    who = me(client_request)
    if body.partner_id not in names_of(await people(*who), await stored_partners(*who)):
        raise HTTPException(status_code=404, detail="Partner not found")
    kept = [m for m in await goal_proposals.marks_for(*who) if m["status"] == "saved"]
    if len(kept) >= MAX_SAVED_GOALS:
        raise HTTPException(
            status_code=409, detail="You're keeping a lot of goals. Remove one first."
        )
    await goal_proposals.add_own(*who, body.partner_id, body.goal)


@router.delete("/goals/saved/{goal_id}", status_code=204)
async def remove_saved_goal(goal_id: str, client_request: Request):
    """Stop keeping a goal you accepted or wrote. Its words are deleted."""
    if not await goal_proposals.let_go(*me(client_request), goal_id, "dismissed"):
        raise HTTPException(status_code=404, detail="Goal not found")
