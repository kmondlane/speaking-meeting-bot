"""A holiday's page: who you have wished well, and who wished you
(core/occasions.py). Only you see any of it, nothing is sent, and no model
judges a greeting.

- GET /occasions: the holidays whose pages are open now, for Home's banner.
- GET /occasions/{id}: one of them, with everyone you added.
- PUT /occasions/{id}/people/{partner_id}: mark that you wished someone well
  some other way, that you haven't, or that you'd rather leave them out.
- POST /occasions/{id}/people/{partner_id}/draft: messages to them made from
  your kept chat (core/holiday_messages.py). One person at a time, asked for by
  pressing Write; the choice of them asks the model once. Nothing is kept.
"""

from fastapi import APIRouter, HTTPException, Request

from app.diadi_access import limit, limit_model_calls, me, my_partner_row, stored_partners
from app.diadi_models import (
    OccasionDraftAsk,
    OccasionDrafts,
    OccasionMark,
    OccasionPage,
    Occasions,
    OccasionSummary,
)
from core import (
    chat_analysis,
    chat_store,
    holiday_messages,
    message_drafts,
    moments,
    occasions,
    talk_coach,
)
from meetingbaas_pipecat.utils.logger import logger
from utils import text_model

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


@router.post("/occasions/{occasion_id}/people/{partner_id}/draft", response_model=OccasionDrafts)
async def draft_for_person(
    occasion_id: str, partner_id: str, body: OccasionDraftAsk, client_request: Request
):
    """Messages for this holiday to choose from, from your chat with them and your words.
    Only opened, not asked for, it holds back where someone may be at risk or
    suggestions are muted, and says that it did but not why: others may see the
    screen. Asked for all the same, the model looks at the chat knowing that,
    still says no where it shows someone at risk, and otherwise keeps to a short
    kind wish."""
    found = _open(occasion_id)
    row = await my_partner_row(partner_id, client_request)
    about = body.about.strip()
    messages: list[dict] = []
    if chat_analysis.drafts_enabled() and chat_store.ready():
        messages = await chat_store.messages_for(row["id"])
    read = await chat_analysis.kept_result(row["id"]) if messages else None
    muted = message_drafts.MUTED in await message_drafts.marks_for(row["id"])
    marked = bool((read or {}).get("safety"))
    if not about and not body.anyway and (muted or marked):
        logger.info("[OCCASION] Held back before drafting")
        return OccasionDrafts(status="ready", uses_chat=bool(messages), held_back=True)
    if not about:
        if len(messages) < chat_analysis.MIN_MESSAGES:
            return OccasionDrafts(
                status="ready", uses_chat=bool(messages), missing=holiday_messages.MISSING
            )
    with text_model.about(row["id"]):
        if not talk_coach.model_available():
            return OccasionDrafts(status="no_model")
        limit(client_request, "occasion_draft", 150, "Diadi has drafted a lot just now. Try again in an hour.")
        limit_model_calls(row["id"])
        offered = found.greetings(moments.today())
        since = found.since.isoformat()
        greeting = found.occasion.greeting
        mine, theirs = occasions.greeted([m for m in messages if m["sent_at"] >= since], greeting)
        # How you described them, in your words and by the kind you picked; never
        # Diadi's own guess (chat_analysis.own_words).
        context = chat_analysis.own_words(row.get("relationship_context"), row.get("relationship_by"))
        if row.get("relationship_by") != "diadi":
            context = ". ".join(filter(None, [", ".join(row["tags"]), context]))
        answered = bool(mine and theirs and mine["sent_at"] >= theirs["sent_at"])
        try:
            made = await holiday_messages.draft(
                other=row["name"],
                holiday=found.occasion.name,
                opening=body.greeting if body.greeting in offered else offered[0],
                greeting=greeting,
                since=since,
                day=found.on.isoformat(),
                about=about,
                not_this=body.not_this,
                context=context,
                messages=messages,
                facts=await chat_analysis.facts_for(row["id"], messages) if messages else [],
                theirs=None if answered else theirs,
                heated=bool((read or {}).get("heated")),
                # Held back for no mute, it was for what the chat shows.
                careful=marked or (body.anyway and not muted),
                wishes=await occasions.wishes_sent(
                    found,
                    # How you greet others is counted from your chats with them: for
                    # someone whose chat goes to Amazon, only from others whose do.
                    [
                        pid
                        for pid in await stored_partners(*me(client_request))
                        if text_model.at_amazon(pid) or not text_model.at_amazon(row["id"])
                    ],
                    row["id"],
                ),
            )
        except Exception as exc:
            logger.warning(f"[OCCASION] Drafting failed: {type(exc).__name__}")
            return OccasionDrafts(status="failed")
    # Which checks dropped one, and nothing of what it said.
    logger.info(
        f"[OCCASION] Drafts shown: {len(made['drafts'])}, "
        f"dropped: {', '.join(made['dropped']) or 'none'}, safety: {made['safety']}"
    )
    if made["safety"]:
        return OccasionDrafts(
            status="help" if about else "ready", uses_chat=bool(messages), held_back=True
        )
    return OccasionDrafts(
        status="ready",
        uses_chat=bool(messages),
        drafts=made["drafts"],
        missing=made["missing"],
        as_it_is=made["as_it_is"],
        quotes=made["quotes"],
    )
