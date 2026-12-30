"""Getting ready for a talk: where it could get hard, ways to open, and a
tone check on a draft (core/talk_coach.py).

Each person asks for themselves, by session, account or invite link, and
only they see the answer. Nothing is kept, and nothing reaches the other
person or the facilitator.

Where it could get hard reads your WhatsApp chat with the other person only
if you brought them in yourself (so only the talk's creator, for a partner
they added), and only while DIADI_CHAT_IMPORT and DIADI_CHAT_ANALYSIS are
on. The legal question about analysing the other person's messages is open.
"""

from typing import Optional

from fastapi import APIRouter, Request

from app.diadi_access import limit_model_calls, your_name_for
from app.diadi_models import (
    CoachAsk,
    OpenersAsk,
    RehearsalReply,
    RehearseAsk,
    TalkFriction,
    TalkOpeners,
    ToneAsk,
    ToneCheck,
)
from core import chat_analysis, chat_store, rehearsal, talk_coach
from meetingbaas_pipecat.utils.logger import logger
from utils import text_model

router = APIRouter(include_in_schema=False)


async def _ready(talk_id: str, invite_token: Optional[str], client_request: Request):
    """The talk, the asker's role and their private note."""
    from app.diadi_prep_routes import _author, _talk_and_role
    from app.diadi_routes import _limit
    from core.database import get_private_note

    talk, role = await _talk_and_role(talk_id, invite_token, client_request)
    _limit(
        client_request,
        "talk_coach",
        40,
        "Diadi has helped a lot just now. Try again in an hour.",
    )
    limit_model_calls(talk.id)
    row = await get_private_note(talk.id, _author(role, client_request))
    return talk, role, (row["text"] if row else "")


async def _whose_chat(talk, role: str, client_request: Request) -> Optional[str]:
    """The other person's id among those the asker added themselves, or None:
    someone invited to a call was never chosen by whoever set it up."""
    from app.diadi_routes import _me, _partner_id_of, _stored

    if role != "creator":
        return None
    partner_id = _partner_id_of(talk)
    return partner_id if partner_id in await _stored(*_me(client_request)) else None


async def _chat_for(talk, role: str, client_request: Request) -> Optional[list]:
    """The asker's chat with the other person, if they brought them in."""
    if not chat_analysis.analysis_enabled() or not chat_store.ready():
        return None
    partner_id = await _whose_chat(talk, role, client_request)
    if partner_id is None:
        return None
    messages = await chat_store.messages_for(partner_id)
    return messages if len(messages) >= chat_analysis.MIN_MESSAGES else None


def _context(talk, role: str) -> str:
    """The creator's own words about the pair, only for the creator."""
    if role != "creator":
        return ""
    return getattr(talk, "relationship_context", None) or ""


@router.post("/talks/{talk_id}/coach/friction", response_model=TalkFriction)
async def talk_friction(talk_id: str, body: CoachAsk, client_request: Request):
    """Where the talk could get hard, and what might help. Only you see it."""
    talk, role, note = await _ready(talk_id, body.invite_token, client_request)
    with text_model.about(await _whose_chat(talk, role, client_request)):
        if not talk_coach.model_available():
            return TalkFriction(status="no_model")
        messages = await _chat_for(talk, role, client_request)
        try:
            result = await talk_coach.friction(
                goal=talk.goal,
                other=await your_name_for(talk, role, client_request),
                context=_context(talk, role),
                note=note,
                messages=messages,
            )
        except Exception as exc:  # the person sees "couldn't", never the details
            logger.warning(f"[COACH] Friction failed: {type(exc).__name__}")
            return TalkFriction(status="failed")
    return TalkFriction(status="ready", uses_chat=bool(messages), **result)


@router.post("/talks/{talk_id}/coach/openers", response_model=TalkOpeners)
async def talk_openers(talk_id: str, body: OpenersAsk, client_request: Request):
    """Three ways to open the talk."""
    talk, role, note = await _ready(talk_id, body.invite_token, client_request)
    with text_model.about(await _whose_chat(talk, role, client_request)):
        if not talk_coach.model_available():
            return TalkOpeners(status="no_model")
        try:
            result = await talk_coach.openers(
                goal=talk.goal,
                other=await your_name_for(talk, role, client_request),
                context=_context(talk, role),
                note=note,
                instruction=body.instruction,
                previous=body.previous,
            )
        except Exception as exc:
            logger.warning(f"[COACH] Openers failed: {type(exc).__name__}")
            return TalkOpeners(status="failed")
    return TalkOpeners(status="ready", **result)


@router.post("/talks/{talk_id}/coach/tone", response_model=ToneCheck)
async def talk_tone(talk_id: str, body: ToneAsk, client_request: Request):
    """How a draft might land, in words."""
    talk, role, _note = await _ready(talk_id, body.invite_token, client_request)
    with text_model.about(await _whose_chat(talk, role, client_request)):
        if not talk_coach.model_available():
            return ToneCheck(status="no_model")
        try:
            result = await talk_coach.tone(draft=body.draft, other=await your_name_for(talk, role, client_request))
        except Exception as exc:
            logger.warning(f"[COACH] Tone check failed: {type(exc).__name__}")
            return ToneCheck(status="failed")
    return ToneCheck(status="ready", **result)


@router.post("/talks/{talk_id}/rehearse", response_model=RehearsalReply)
async def rehearse(talk_id: str, body: RehearseAsk, client_request: Request):
    """Diadi plays the other person for practice: their next line, and a
    note on yours. A rehearsal, not the person; nothing is kept."""
    from app.diadi_prep_routes import _author, _talk_and_role
    from app.diadi_routes import _limit
    from core.database import get_private_note

    talk, role = await _talk_and_role(talk_id, body.invite_token, client_request)
    _limit(client_request, "rehearsal", 150, "That's a lot of practice for one hour. Try again soon.")
    limit_model_calls(talk.id)
    with text_model.about(await _whose_chat(talk, role, client_request)):
        if not talk_coach.model_available():
            return RehearsalReply(status="no_model")
        row = await get_private_note(talk.id, _author(role, client_request))
        messages = await _chat_for(talk, role, client_request)
        try:
            result = await rehearsal.reply(
                goal=talk.goal,
                other=await your_name_for(talk, role, client_request),
                context=_context(talk, role),
                note=row["text"] if row else "",
                style=body.style,
                mode=body.mode,
                guidance=body.guidance,
                turns=[{"from": t.from_, "text": t.text} for t in body.turns],
                messages=messages,
            )
        except Exception as exc:
            logger.warning(f"[REHEARSAL] Reply failed: {type(exc).__name__}")
            return RehearsalReply(status="failed")
    return RehearsalReply(status="ready", uses_chat=bool(messages), **result)
