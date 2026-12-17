"""GET /goals: every talk's goal, for the Goals hub (Stitch diadi_home_hub_3,
_4, _6, _7).

Built only from what's real: each talk's goal, who it's with, where the talk
is, and the agreements and actions from its summary with their status (the
same follow-ups both people see). Talk requests not yet set up are goals
too. No categories, scores or percentages: progress is "2 of 3 done".
"""

from fastapi import APIRouter, Request

from app.diadi_models import GoalItem, GoalList, GoalStep, TalkStatus

router = APIRouter(include_in_schema=False)

_SETTING_UP = {TalkStatus.DRAFT, TalkStatus.PENDING_CONSENT, TalkStatus.READY}
_LIVE = {TalkStatus.IN_PROGRESS, TalkStatus.PAUSED, TalkStatus.ENDING}


def _stage(talk, steps) -> str:
    if talk.status in _SETTING_UP:
        return "setting_up"
    if talk.status in _LIVE:
        return "live"
    return "follow_up" if any(s.status != "done" for s in steps) else "done"


@router.get("/goals", response_model=GoalList)
async def list_goals(client_request: Request):
    """Your talks' goals, most recent first, and talks asked for but not set up."""
    from app.diadi_routes import _me, _open_path, _other_name, _people, _seed_follow_ups

    me = _me(client_request)
    goals = []
    for partner_id, (talks, roles) in (await _people(*me)).items():
        latest = talks[-1]
        name = _other_name(latest, roles.get(latest.id, "creator"))
        for talk in talks:
            if talk.status == TalkStatus.ARCHIVED:
                continue
            role = roles.get(talk.id, "creator")
            talk = await _seed_follow_ups(talk)
            steps = [
                GoalStep(id=f.id, kind=f.kind, title=f.title, status=f.status)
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
                        open_path=_open_path(talk, role),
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
                        open_path=_open_path(talk, role),
                        talk_id=talk.id,
                        asked_by_you=asked.from_role == role,
                    )
                )
    goals.sort(key=lambda g: g.when, reverse=True)
    return GoalList(goals=goals)
