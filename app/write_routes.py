"""Writing to someone between talks, with Diadi's help (core/message_drafts.py).

Since 2026-12-18 Diadi may coach one person in private (docs/DIADI_PRD.md,
section 2). These routes are for someone you added yourself; to anyone else
the partner doesn't exist. Diadi never sends anything: you copy the message
and send it from your own WhatsApp.

- POST /partners/{id}/write/draft: say what you want to say, get up to two
  messages in your voice, or write the message, and get it back with its
  mistakes put right and up to two other ways of saying it. Reads your kept chat with them, if you brought it
  in, for how you write and what the message can be about, with what there
  is to keep in mind from it (never your own notes). Nothing is kept.
- POST /partners/{id}/write/change: the message, changed the way you ask and no
  more. What you ask is said to Diadi and isn't kept.
- POST /partners/{id}/write/check: how a message you wrote might land.
  Nothing is kept.
- POST /partners/{id}/suggestions/{suggestion_id}/mark: you copied a
  suggested message, opened WhatsApp with it, or dismissed it (and why).
- PUT /partners/{id}/suggestions/muted: stop, or start again, suggesting
  messages for this person.
- POST, GET and DELETE /partners/{id}/write/changes: only for someone chosen to
  try another model with (DIADI_GEMMA_PEOPLE), a message as Diadi wrote it
  beside what you copied or opened in WhatsApp, so you can see what you change.
  Kept encrypted until you delete it (core/draft_changes.py).
- GET /chats/suggestion-counts: how many suggestions you copied, opened or dismissed.
- GET /partners/{id}/write/context: what helps beside the message: the last
  messages of your kept chat, what is coming up with them, your open goals
  with them, and their WhatsApp number so the button opens your chat with
  them. When it's been quiet or tense, and Diadi has their number, it says a
  phone call is worth suggesting: an ordinary one, with no invite, recording
  or facilitator. The status and what to keep in mind come with the person and the
  read. Never asks the model.
- POST /partners/{id}/write/ideas: a few things you could say, from your
  chat, each citing the messages it comes from. None where someone may be at
  risk, nor while suggestions are muted for this person. Made again only when
  the chat changes; nothing is stored.

The suggestions themselves come with the read (GET /partners/{id}/analysis).
"""

import asyncio
import re
from typing import Optional

from fastapi import APIRouter, HTTPException, Request

from app.diadi_access import (
    limit,
    limit_model_calls,
    me,
    my_partner_row,
    people,
    stored_partners,
)
from app.diadi_models import (
    DraftAsk,
    DraftChangeAsk,
    DraftChanges,
    MessageAbout,
    MessageChangeAsk,
    MessageChanged,
    MessageCheckAsk,
    MessageDrafts,
    SuggestionMark,
    SuggestionsMuted,
    ToneCheck,
    WriteContext,
    WriteIdeas,
)
from core import (
    chat_analysis,
    chat_store,
    draft_changes,
    goal_proposals,
    message_drafts,
    talk_coach,
    whatsapp_gateway,
)
from meetingbaas_pipecat.utils.logger import logger
from utils import text_model

router = APIRouter(include_in_schema=False)

_SUGGESTION_ID = re.compile(r"[0-9a-f]{12}")

# Writing never waits long on WhatsApp's gateway: without a number the button
# still opens WhatsApp, where you choose the chat.
_NUMBER_SECONDS = 3.0


async def _kept_chat(row: dict) -> Optional[list]:
    """Your chat with them, when you brought it in and drafts may read it."""
    if not chat_analysis.drafts_enabled() or not chat_store.ready():
        return None
    messages = await chat_store.messages_for(row["id"])
    return messages or None


async def _started(row: dict, body: MessageAbout) -> list[message_drafts.Started]:
    """The suggestions the message was started from. Why each was made comes
    from the kept read, or from the ideas made lately, never from the page. One
    that a newer read has put away still has its messages."""
    if not body.started_from:
        return []
    read = await chat_analysis.kept_result(row["id"]) or {}
    if read.get("safety"):
        # Someone may be at risk: a page still open from before suggests nothing.
        return []
    made = {s["id"]: s for s in read.get("suggestions") or []}
    out = []
    for one in body.started_from:
        found = made.get(one.id) or message_drafts.kept_idea(row["id"], one.id)
        if found:
            reason = found.get("reason") or f"{found['title']}. {found['why']}"
            alone = found["kind"] in chat_analysis.CALM_KINDS
            out.append(message_drafts.Started(reason, tuple(found["cites"]), one.in_box, alone))
        else:
            out.append(message_drafts.Started(cites=tuple(one.cites), in_box=one.in_box))
    return out


@router.post("/partners/{partner_id}/write/draft", response_model=MessageDrafts)
async def draft_message(partner_id: str, body: DraftAsk, client_request: Request):
    """Put what you want to say into a message you could send."""
    row = await my_partner_row(partner_id, client_request)
    limit(client_request, "message_draft", 40, "Diadi has drafted a lot just now. Try again in an hour.")
    limit_model_calls(row["id"])
    with text_model.about(row["id"]):
        if not talk_coach.model_available():
            return MessageDrafts(status="no_model")
        messages = await _kept_chat(row)
        came_from = await _started(row, body) if messages else []
        if not came_from and not body.about.strip() and not body.message.strip():
            # Only topics, and none that may be taken up any more.
            return MessageDrafts(status="failed")
        try:
            result = await message_drafts.draft(
                about=body.about,
                message=body.message,
                not_these=body.not_these,
                other=row["name"],
                context=chat_analysis.own_words(
                    row.get("relationship_context"), row.get("relationship_by")
                ),
                messages=messages,
                facts=await chat_analysis.facts_for(row["id"], messages) if messages else [],
                reply_to=body.reply_to,
                came_from=came_from,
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
        unsure=result["unsure"],
        as_it_is=result["as_it_is"],
        quotes=result["quotes"],
    )


@router.post("/partners/{partner_id}/write/change", response_model=MessageChanged)
async def change_message(partner_id: str, body: MessageChangeAsk, client_request: Request):
    """The message, changed the way you ask."""
    row = await my_partner_row(partner_id, client_request)
    limit(client_request, "message_draft", 40, "Diadi has drafted a lot just now. Try again in an hour.")
    limit_model_calls(row["id"])
    with text_model.about(row["id"]):
        if not talk_coach.model_available():
            return MessageChanged(status="no_model")
        try:
            result = await message_drafts.change(
                message=body.message,
                how=body.how,
                other=row["name"],
                messages=await _kept_chat(row),
                context=chat_analysis.own_words(
                    row.get("relationship_context"), row.get("relationship_by")
                ),
            )
        except Exception as exc:
            logger.warning(f"[WRITE] Changing a message failed: {type(exc).__name__}")
            return MessageChanged(status="failed")
    if result["safety"]:
        return MessageChanged(status="help")
    return MessageChanged(status="ready" if result["text"] else "unchanged", text=result["text"])


@router.post("/partners/{partner_id}/write/check", response_model=ToneCheck)
async def check_message(partner_id: str, body: MessageCheckAsk, client_request: Request):
    """How a message you wrote might land, in words."""
    row = await my_partner_row(partner_id, client_request)
    limit(client_request, "message_draft", 40, "Diadi has drafted a lot just now. Try again in an hour.")
    limit_model_calls(row["id"])
    with text_model.about(row["id"]):
        if not talk_coach.model_available():
            return ToneCheck(status="no_model")
        try:
            messages = await _kept_chat(row)
            result = await message_drafts.tone(
                text=body.text,
                other=row["name"],
                about=body.about,
                messages=messages,
                reply_to=body.reply_to,
                came_from=await _started(row, body) if messages else [],
            )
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


@router.post("/partners/{partner_id}/write/changes", status_code=204)
async def keep_change(partner_id: str, body: DraftChangeAsk, client_request: Request):
    """What you made of a message Diadi wrote. Kept only for someone chosen to
    try another model with; for anyone else nothing is, and nothing is said."""
    row = await my_partner_row(partner_id, client_request)
    limit(client_request, "suggestion_mark", 300, "Too many changes. Try again later.")
    await draft_changes.keep(row["id"], body.wrote, body.used, body.how, body.read_by)


@router.get("/partners/{partner_id}/write/changes", response_model=DraftChanges)
async def kept_changes(partner_id: str, client_request: Request):
    """Each message Diadi wrote to this person beside what you made of it."""
    row = await my_partner_row(partner_id, client_request)
    return DraftChanges(changes=await draft_changes.listed(row["id"]))


@router.delete("/partners/{partner_id}/write/changes", status_code=204)
async def delete_changes(partner_id: str, client_request: Request):
    """Delete what is kept of your changes for this person."""
    row = await my_partner_row(partner_id, client_request)
    limit(client_request, "suggestion_mark", 300, "Too many changes. Try again later.")
    await draft_changes.forget(row["id"])


@router.get("/chats/suggestion-counts")
async def suggestion_counts(client_request: Request):
    """How many suggested messages you copied, opened in WhatsApp or
    dismissed. Your own actions only; Diadi can't know what a message did."""
    rows = await stored_partners(*me(client_request))
    return await message_drafts.counts_for(list(rows))


async def _open_goals(partner_id: str, client_request: Request) -> list:
    """Your goals with this person that aren't done."""
    from app.goals_routes import goal_items, names_of

    who = me(client_request)
    known = {pid: found for pid, found in (await people(*who)).items() if pid == partner_id}
    stored = await stored_partners(*who)
    names = {pid: n for pid, n in names_of(known, stored).items() if pid == partner_id}
    goals = await goal_items(known, names, await goal_proposals.marks_for(*who))
    return [g for g in goals if g.stage != "done"]


async def _whatsapp_number(row: dict) -> Optional[str]:
    """Their number in digits, from the WhatsApp chat you brought in. A chat
    kept under a private id (123@lid) needs the gateway to know the number."""
    chat_id = chat_store.partner_chat_id(row)
    if not chat_id:
        return None
    number = whatsapp_gateway.phone_of_id(chat_id)
    gateway = whatsapp_gateway.get_gateway()
    if number or gateway is None:
        return number
    try:
        return await asyncio.wait_for(gateway.phone_for(chat_id), _NUMBER_SECONDS)
    except Exception as exc:
        logger.warning(f"[WRITE] Looking up a number failed: {type(exc).__name__}")
        return None


@router.get("/partners/{partner_id}/write/context", response_model=WriteContext)
async def write_context(partner_id: str, client_request: Request):
    """The last messages, what is coming up and your open goals with this
    person, for writing to them. Only you see it."""
    from app.coming_up_routes import coming_up_items

    row = await my_partner_row(partner_id, client_request)
    items, say_nothing = await coming_up_items(client_request, only=row["id"])
    at_risk = row["id"] in say_nothing
    messages = await chat_store.messages_for(row["id"]) if chat_store.ready() else []
    goals = await _open_goals(row["id"], client_request)
    number = await _whatsapp_number(row)
    return WriteContext(
        chat="kept" if messages else "none",
        whatsapp_number=number,
        at_risk=at_risk,
        ring=await _ring(row, client_request) if number and not at_risk else None,
        trying=draft_changes.kept_for(row["id"]),
        messages=message_drafts.latest(messages),
        coming_up=items,
        goals=goals,
    )


@router.post("/partners/{partner_id}/write/ideas", response_model=WriteIdeas)
async def write_ideas(partner_id: str, client_request: Request):
    """A few things you could say, each from messages it cites."""
    row = await my_partner_row(partner_id, client_request)
    if not chat_analysis.drafts_enabled() or not chat_store.ready():
        return WriteIdeas(status="off")
    messages = await chat_store.messages_for(row["id"])
    if len(messages) < chat_analysis.MIN_DRAFT_MESSAGES:
        return WriteIdeas(status="no_chat")
    # The read is what looks for signs that someone may be at risk: no
    # ideas before it, and none when it found any.
    read = await chat_analysis.kept_result(row["id"])
    if read is None:
        return WriteIdeas(status="reading")
    if read.get("safety"):
        return WriteIdeas(status="not_shown")
    heated = bool(read.get("heated"))
    if message_drafts.MUTED in await message_drafts.marks_for(row["id"]):
        return WriteIdeas(status="muted", heated=heated)
    with text_model.about(row["id"]):
        if not talk_coach.model_available():
            return WriteIdeas(status="no_model", heated=heated)
        limit(client_request, "write_ideas", 40, "Diadi has suggested a lot just now. Try again in an hour.")
        limit_model_calls(row["id"])
        standing = await _standing_reason(row)
        if standing is None:
            return WriteIdeas(status="not_shown")
        goals = [g.goal for g in await _open_goals(row["id"], client_request)][:3]
        try:
            found = await message_drafts.ideas(
                partner_id=row["id"],
                other=row["name"],
                messages=messages,
                context=chat_analysis.own_words(
                    row.get("relationship_context"), row.get("relationship_by")
                ),
                facts=await chat_analysis.facts_for(row["id"], messages),
                goals=goals,
                standing=standing,
                heated=heated,
            )
        except Exception as exc:
            logger.warning(f"[WRITE] Suggesting what to say failed: {type(exc).__name__}")
            return WriteIdeas(status="failed", heated=heated)
    if found["safety"]:
        return WriteIdeas(status="not_shown")
    return WriteIdeas(status="ready", heated=heated, ideas=found["ideas"], quotes=found["quotes"])


async def _ring(row: dict, client_request: Request) -> Optional[str]:
    """Why a phone call might help now (core/health.py:ring), from the same
    status as their page. None while their suggestions are muted."""
    from app.diadi_routes import page_standing
    from core import health

    if message_drafts.MUTED in await message_drafts.marks_for(row["id"]):
        return None
    imported = next(iter(await chat_store.get_imports([row["id"]])), None)
    return health.ring(await page_standing(row, imported, client_request))


async def _standing_reason(row: dict) -> Optional[str]:
    """The plain reason the person's status gives, or None when Diadi gives
    no status (someone may be at risk). Calls are left out: the reason is
    only for the chat's ideas."""
    from core import health

    imported = next(iter(await chat_store.get_imports([row["id"]])), None)
    evidence, _ = await health.gather(row, imported)
    found = health.assess(evidence)
    if found.status is None:
        return None
    return found.reason or ""
