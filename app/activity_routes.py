"""GET /activity: messages and calls per day across everyone, and how things
stood on average that day, for Home's graph.

Counts and status words only, for you alone, from chats you brought in and
calls that took place (core/activity.py). No names. The screens fetch it again when GET /people/changes
moves, as they do statuses.
"""

import pytz
from fastapi import APIRouter, HTTPException, Query, Request

from app.diadi_access import held_at, limit, me, people, stored_partners
from app.diadi_models import Activity
from app.diadi_routes import calls_over_time
from core import activity, chat_analysis, chat_store, health

router = APIRouter(include_in_schema=False)


@router.get("/activity", response_model=Activity)
async def my_activity(
    client_request: Request,
    tz: str = Query("UTC", max_length=64, description="Your time zone, as Europe/London"),
):
    """Each of the past 90 days you were in touch with someone."""
    try:
        zone = pytz.timezone(tz)
    except (pytz.UnknownTimeZoneError, ValueError):
        raise HTTPException(status_code=422, detail="Unknown time zone")
    limit(client_request, "activity", 1200, "Too many requests. Try again later.")
    who = me(client_request)
    talked = await people(*who)
    held = {
        partner_id: [chat_analysis._when(at) for at in map(held_at, talks) if at]
        for partner_id, (talks, _roles) in talked.items()
    }
    stored = await stored_partners(*who)
    imports = {i["partner_id"]: i for i in await chat_store.get_imports(list(stored))}
    known = {}
    for partner_id in stored.keys() | talked.keys():
        when = held.get(partner_id, [])
        evidence = health.Evidence()
        if partner_id in stored:
            evidence, _ = await health.gather(
                stored[partner_id], imports.get(partner_id), held=when
            )
        calls = await calls_over_time(talked[partner_id][0]) if partner_id in talked else []
        known[partner_id] = activity.Person(evidence, when, calls)
    return Activity(days=await activity.by_day(stored, held, zone, people=known))
