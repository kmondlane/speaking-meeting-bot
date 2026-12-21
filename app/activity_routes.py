"""GET /activity: messages and calls per day across everyone, for Home's graph.

Counts only, for you alone, from chats you brought in and calls that took
place (core/activity.py). The screens fetch it again when GET /people/changes
moves, as they do statuses.
"""

import pytz
from fastapi import APIRouter, HTTPException, Query, Request

from app.diadi_access import held_at, limit, me, people, stored_partners
from app.diadi_models import Activity
from core import activity, chat_analysis

router = APIRouter(include_in_schema=False)


@router.get("/activity", response_model=Activity)
async def my_activity(
    client_request: Request,
    tz: str = Query("UTC", max_length=64, description="Your time zone, as Europe/London"),
):
    """Each day of the past year you were in touch with someone."""
    try:
        zone = pytz.timezone(tz)
    except (pytz.UnknownTimeZoneError, ValueError):
        raise HTTPException(status_code=422, detail="Unknown time zone")
    limit(client_request, "activity", 1200, "Too many requests. Try again later.")
    who = me(client_request)
    held = {
        partner_id: [chat_analysis._when(at) for at in map(held_at, talks) if at]
        for partner_id, (talks, _roles) in (await people(*who)).items()
    }
    return Activity(days=await activity.by_day(await stored_partners(*who), held, zone))
