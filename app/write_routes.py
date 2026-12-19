"""Writing to someone between talks, with Diadi's help (core/message_drafts.py).

Since 2026-12-18 Diadi may coach one person in private (docs/DIADI_PRD.md,
section 2). These routes are for someone you added yourself; to anyone else
the partner doesn't exist. Diadi never sends anything: you copy the message
and send it from your own WhatsApp.

- POST /partners/{id}/write/draft: say what you want to say, get up to two
  messages in your voice. Reads your kept chat with them, if you brought it
  in, for how you write and what the message can be about, with what there
  is to keep in mind from it (never your own notes). Nothing is kept.
- POST /partners/{id}/write/check: how a message you wrote might land.
  Nothing is kept.
- POST /partners/{id}/suggestions/{suggestion_id}/mark: you copied a
  suggested message, opened WhatsApp with it, or dismissed it (and why).
- PUT /partners/{id}/suggestions/muted: stop, or start again, suggesting
  messages for this person.
- GET /chats/suggestion-counts: how many suggestions you copied, opened or dismissed.

The suggestions themselves come with the read (GET /partners/{id}/analysis).
"""

import re
from typing import Optional

from fastapi import APIRouter, HTTPException, Request

from app.diadi_access import limit, me, my_partner_row, stored_partners
from app.diadi_models import (
    DraftAsk,
    MessageCheckAsk,
    MessageDrafts,
    SuggestionMark,
    SuggestionsMuted,
    ToneCheck,
)
from core import chat_analysis, chat_store, message_drafts, talk_coach
from meetingbaas_pipecat.utils.logger import logger

router = APIRouter(include_in_schema=False)

_SUGGESTION_ID = re.compile(r"[0-9a-f]{12}")


async def _kept_chat(row: dict) -> Optional[list]:
    """Your chat with them, when you brought it in and drafts may read it."""
    if not chat_analysis.drafts_enabled() or not chat_store.ready():
        return None
    messages = await chat_store.messages_for(row["id"])
    return messages or None


@router.post("/partners/{partner_id}/write/draft", response_model=MessageDrafts)
async def draft_message(partner_id: str, body: DraftAsk, client_request: Request):
    """Put what you want to say into a message you could send."""
    row = await my_partner_row(partner_id, client_request)
    limit(client_request, "message_draft", 40, "Diadi has drafted a lot just now. Try again in an hour.")
    if not talk_coach.model_available():
        return MessageDrafts(status="no_model")
    messages = await _kept_chat(row)
    try:
        result = await message_drafts.draft(
            about=body.about,
            other=row["name"],
            context=chat_analysis.own_words(
                row.get("relationship_context"), row.get("relationship_by")
            ),
            messages=messages,
            facts=await chat_analysis.facts_for(row["id"], messages) if messages else [],
            reply_to=body.reply_to,
        )
    except Exception as exc:
        logger.warning(f"[WRITE] Drafting failed: {type(exc).__name__}")
        return MessageDrafts(status="failed")
    if result["safety"]:
        return MessageDrafts(status="help", uses_chat=bool(messages))
    return MessageDrafts(
        status="ready",
        uses_chat=bool(messages),
        drafts=result["drafts"],
        live=result["live"],
        missing=result["missing"],
        quotes=result["quotes"],
    )


@router.post("/partners/{partner_id}/write/check", response_model=ToneCheck)
async def check_message(partner_id: str, body: MessageCheckAsk, client_request: Request):
    """How a message you wrote might land, in words."""
    row = await my_partner_row(partner_id, client_request)
    limit(client_request, "message_draft", 40, "Diadi has drafted a lot just now. Try again in an hour.")
    if not talk_coach.model_available():
        return ToneCheck(status="no_model")
    try:
        result = await message_drafts.tone(text=body.text, other=row["name"])
    except Exception as exc:
        logger.warning(f"[WRITE] Checking a message failed: {type(exc).__name__}")
        return ToneCheck(status="failed")
    return ToneCheck(status="ready", **result)


@router.post("/partners/{partner_id}/suggestions/{suggestion_id}/mark", status_code=204)
async def mark_suggestion(
    partner_id: str, suggestion_id: str, body: SuggestionMark, client_request: Request
):
    """What you did with a suggested message. Dismissing puts it away for
    good; "not Diadi's business" also stops suggestions for this person."""
    await my_partner_row(partner_id, client_request)
    limit(client_request, "suggestion_mark", 300, "Too many changes. Try again later.")
    # Only ids Diadi makes (chat_analysis._suggestions): never "*", which
    # means "muted", and never text of the caller's choosing.
    if not _SUGGESTION_ID.fullmatch(suggestion_id):
        raise HTTPException(status_code=404, detail="Suggestion not found")
    await message_drafts.mark(partner_id, suggestion_id, body.action, body.why, body.kind)


@router.put("/partners/{partner_id}/suggestions/muted", response_model=SuggestionsMuted)
async def mute_suggestions(partner_id: str, body: SuggestionsMuted, client_request: Request):
    """Stop, or start again, suggesting messages for this person."""
    await my_partner_row(partner_id, client_request)
    limit(client_request, "suggestion_mark", 300, "Too many changes. Try again later.")
    await message_drafts.set_muted(partner_id, body.muted)
    return SuggestionsMuted(muted=body.muted)


@router.get("/chats/suggestion-counts")
async def suggestion_counts(client_request: Request):
    """How many suggested messages you copied, opened in WhatsApp or
    dismissed. Your own actions only; Diadi can't know what a message did."""
    rows = await stored_partners(*me(client_request))
    return await message_drafts.counts_for(list(rows))
