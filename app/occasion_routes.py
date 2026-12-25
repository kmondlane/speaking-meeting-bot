"""A holiday's page: who you have wished well, and who wished you
(core/occasions.py). Only you see any of it, nothing is sent, and no model
judges a greeting. Writing to someone from the page goes through app/write_routes.py.

- GET /occasions: the holidays whose pages are open now, for Home's banner.
- GET /occasions/{id}: one of them, with everyone you added.
- PUT /occasions/{id}/people/{partner_id}: mark that you wished someone well
  some other way, that you haven't, or that you'd rather leave them out.
"""

from fastapi import APIRouter, HTTPException, Request

from app.diadi_access import limit, me, my_partner_row, stored_partners
from app.diadi_models import OccasionMark, OccasionPage, Occasions, OccasionSummary
from core import moments, occasions

router = APIRouter(include_in_schema=False)


def _open(occasion_id: str) -> occasions.Open:
    found = occasions.find(occasion_id, moments.today())
    if found is None:
        raise HTTPException(status_code=404, detail="This holiday's page isn't open")
    return found


def _summary(found: occasions.Open, people: list[dict]) -> dict:
    return {
        "id": found.id,
        "name": found.occasion.name,
        "wish": found.occasion.wish,
        "greetings": list(found.greetings(moments.today())),
        "people_count": sum(1 for p in people if not p["skipped"]),
        "said_count": sum(1 for p in people if p["said"]),
        "waiting_count": sum(1 for p in people if p["waiting"]),
    }


@router.get("/occasions", response_model=Occasions)
async def list_occasions(client_request: Request):
    """Nothing when there is nobody to wish well yet."""
    limit(client_request, "occasions", 1200, "Too many requests. Try again later.")
    open_now = occasions.open_on(moments.today())
    rows = await stored_partners(*me(client_request)) if open_now else {}
    if not rows:
        return Occasions()
    return Occasions(
        occasions=[
            OccasionSummary(**_summary(found, await occasions.people_for(found, rows)))
            for found in open_now
        ]
    )


@router.get("/occasions/{occasion_id}", response_model=OccasionPage)
async def get_occasion(occasion_id: str, client_request: Request):
    limit(client_request, "occasions", 1200, "Too many requests. Try again later.")
    found = _open(occasion_id)
    people = await occasions.people_for(found, await stored_partners(*me(client_request)))
    return OccasionPage(**_summary(found, people), people=people)


@router.put("/occasions/{occasion_id}/people/{partner_id}", status_code=204)
async def mark_person(
    occasion_id: str, partner_id: str, body: OccasionMark, client_request: Request
):
    found = _open(occasion_id)
    await my_partner_row(partner_id, client_request)
    limit(client_request, "occasion_mark", 1200, "Too many changes. Try again later.")
    await occasions.mark(found.id, partner_id, body.mark)
