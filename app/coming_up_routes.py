"""GET /coming-up: what needs your attention, across everyone you talk with.

One list for Home, most pressing first (core/feed.py). Which area of Home a
thing belongs to goes by the reader's own calendar, so the page works that out.

Everything is yours alone. Calls and goals come from your own talks and
goals (app/goals_routes.py); the rest comes from chats you brought in
(core/coming_up.py), which nobody else can ask about.

- GET /coming-up: the list. Never asks the model.
- POST /coming-up/{partner_id}/insights/{insight_id}/seen: you've seen an
  insight, so it's no longer news.
"""

import re
from datetime import datetime, timedelta, timezone
from functools import partial
from typing import Optional

from fastapi import APIRouter, HTTPException, Request

from app.diadi_access import (
    calls_show,
    held_at,
    limit,
    me,
    my_partner_row,
    people,
    stored_partners,
)
from app.diadi_models import ComingUp, ComingUpItem, GoalItem
from app.goals_routes import goal_items, names_of
from core import chat_analysis, chat_store, coming_up, feed, goal_proposals, health

router = APIRouter(include_in_schema=False)

# Sent by web/src/lib/api/coming-up.ts.
SHOWS = "X-Diadi-Shows"

_INSIGHT_ID = re.compile(r"[0-9a-f]{24}")
# A goal you just set isn't one you haven't acted on.
GOAL_RESTS = timedelta(days=3)


def _call(goal: GoalItem, now: datetime) -> bool:
    if goal.stage == "live":
        return True
    if goal.stage not in ("setting_up", "asked") or not goal.scheduled_at:
        return False
    # Over for every reader; the page drops the rest by its own calendar.
    return chat_analysis._when(goal.scheduled_at) >= now - timedelta(days=2)


def _open_thread(goal: GoalItem, now: datetime) -> bool:
    if goal.stage == "saved":
        return now - chat_analysis._when(goal.when) >= GOAL_RESTS
    return goal.stage == "asked" and not goal.scheduled_at and goal.asked_by_you is False


@router.get("/coming-up", response_model=ComingUp)
async def list_coming_up(client_request: Request):
    """Dates, calls, people you're drifting from, open threads and new
    insights, in the order of the feed. Only you see them.

    Who needs a look is only for a page that says it can show that (SHOWS). One
    left open since before there was such a card, or during a deploy, would take
    it for an unanswered message, and offer to write to them."""
    items, at_risk = await coming_up_items(client_request)
    if client_request.headers.get(SHOWS) == "needs-a-look":
        items = [*at_risk.values(), *items]
    return ComingUp(items=feed.in_order(items))


async def coming_up_items(
    client_request: Request, only: Optional[str] = None
) -> tuple[list[ComingUpItem], dict[str, ComingUpItem]]:
    """What there is with everyone, and who Diadi must recommend nothing for
    (someone may be at risk), each with their one card on Home. The cards are
    apart so that only Home has them: never the weekly note, which goes out by
    email, or writing to someone. `only`: one person's, for writing to them
    (app/write_routes.py)."""
    return await coming_up_for(*me(client_request), only=only)


async def coming_up_for(
    session_id: Optional[str], account_id: Optional[str], only: Optional[str] = None
) -> tuple[list[ComingUpItem], dict[str, ComingUpItem]]:
    """coming_up_items for a person known without a request: the weekly note
    (app/weekly_note_routes.py) has only their account."""
    who = (session_id, account_id)
    known = await people(*who)
    stored = await stored_partners(*who)
    names = names_of(known, stored)
    if only is not None:
        names = {pid: name for pid, name in names.items() if pid == only}
        known = {pid: found for pid, found in known.items() if pid == only}
    now = datetime.now(timezone.utc)
    items = []

    def item_for(partner_id: str, **fields) -> ComingUpItem:
        row = stored.get(partner_id)
        return ComingUpItem(
            partner_id=partner_id,
            partner_name=names[partner_id],
            has_photo=bool(row and row["has_photo"]),
            can_write=row is not None,
            **fields,
        )

    def add(partner_id: str, **fields) -> None:
        items.append(item_for(partner_id, **fields))

    goals = await goal_items(known, names, await goal_proposals.marks_for(*who))
    calls = [g for g in goals if _call(g, now)]
    planned = {g.partner_id for g in calls}
    for goal in calls:
        add(
            goal.partner_id,
            type="call",
            id=goal.id,
            title=goal.goal,
            at=goal.scheduled_at,
            stage=goal.stage,
            talk_status=goal.talk_status,
            open_path=goal.open_path,
        )

    imports = {i["partner_id"]: i for i in await chat_store.get_imports(list(stored))}
    say_nothing: dict[str, ComingUpItem] = {}
    for partner_id in names:
        talks = known.get(partner_id, ([], {}))[0]
        held = [held_at(t) for t in talks]
        # Where Diadi heard someone may be at risk on a call, nothing nudges
        # about a tense exchange.
        heard_risk = any(t.intervention_counts.get("safety") for t in talks)
        found, at_risk = await coming_up.for_person(
            stored.get(partner_id) or {"id": partner_id},
            imports.get(partner_id),
            [chat_analysis._when(at) for at in held if at],
            partner_id in planned,
            now,
            None if heard_risk else partial(calls_show, talks),
        )
        if at_risk:
            say_nothing[partner_id] = item_for(
                partner_id, type="safety", id="safety", status_label=health.NEEDS_A_LOOK
            )
        for item in found:
            add(partner_id, **item)

    for goal in goals:
        if goal.partner_id in say_nothing or not _open_thread(goal, now):
            continue
        add(
            goal.partner_id,
            type="open_thread",
            kind="goal" if goal.stage == "saved" else "request",
            id=goal.id,
            title=goal.goal,
            at=chat_analysis._when(goal.when).isoformat(),
            open_path=goal.open_path,
        )
    return items, say_nothing


@router.post("/coming-up/{partner_id}/insights/{insight_id}/seen", status_code=204)
async def insight_seen(partner_id: str, insight_id: str, client_request: Request):
    """You've seen this insight. It leaves the list; the person's page keeps it."""
    await my_partner_row(partner_id, client_request)
    limit(client_request, "insight_seen", 300, "Too many changes. Try again later.")
    if not _INSIGHT_ID.fullmatch(insight_id) or not await chat_analysis.see_insight(
        partner_id, insight_id
    ):
        raise HTTPException(status_code=404, detail="Not found")
