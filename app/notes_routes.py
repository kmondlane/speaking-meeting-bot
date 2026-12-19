"""What to keep in mind about someone (core/partner_notes.py).

For someone you added yourself; to anyone else the partner doesn't exist.

- GET/POST /partners/{id}/notes: your own notes and links about them.
- PUT/DELETE /partners/{id}/notes/{note_id}: reword or remove one.
- POST /partners/{id}/keep-in-mind/{point_id}/hide: put away something
  Diadi took from your chat, for good. DELETE brings it back.

What Diadi takes from the chat comes with the read (GET
/partners/{id}/analysis, "getting_on", "keep_in_mind" and "dates").
"""

import re

from fastapi import APIRouter, HTTPException, Request

from app.diadi_access import limit, my_partner_row
from app.diadi_models import PartnerNote, PartnerNotes, PartnerNoteText
from core import chat_analysis, partner_notes

router = APIRouter(include_in_schema=False)

_POINT_ID = re.compile(r"[0-9a-f]{24}")
_TOO_MANY = "Too many changes. Try again later."


async def _writable(partner_id: str, client_request: Request) -> None:
    await my_partner_row(partner_id, client_request)
    limit(client_request, "partner_note", 200, _TOO_MANY)
    if not partner_notes.available():
        raise HTTPException(status_code=503, detail="Diadi can't keep notes on this server right now")


@router.get("/partners/{partner_id}/notes", response_model=PartnerNotes)
async def list_notes(partner_id: str, client_request: Request):
    """Your own notes about this person. Only you see them."""
    await my_partner_row(partner_id, client_request)
    return PartnerNotes(notes=await partner_notes.notes_for(partner_id))


@router.post("/partners/{partner_id}/notes", response_model=PartnerNote, status_code=201)
async def add_note(partner_id: str, body: PartnerNoteText, client_request: Request):
    await _writable(partner_id, client_request)
    note = await partner_notes.add(partner_id, body.text, body.url)
    if note is None:
        raise HTTPException(
            status_code=409,
            detail=f"That's {partner_notes.MAX_NOTES} notes, as many as Diadi keeps. Remove one first.",
        )
    return note


@router.put("/partners/{partner_id}/notes/{note_id}", status_code=204)
async def change_note(
    partner_id: str, note_id: str, body: PartnerNoteText, client_request: Request
):
    await _writable(partner_id, client_request)
    if not await partner_notes.change(partner_id, note_id, body.text, body.url):
        raise HTTPException(status_code=404, detail="Note not found")


@router.delete("/partners/{partner_id}/notes/{note_id}", status_code=204)
async def remove_note(partner_id: str, note_id: str, client_request: Request):
    await my_partner_row(partner_id, client_request)
    limit(client_request, "partner_note", 200, _TOO_MANY)
    if not await partner_notes.remove(partner_id, note_id):
        raise HTTPException(status_code=404, detail="Note not found")


@router.post("/partners/{partner_id}/keep-in-mind/{point_id}/hide", status_code=204)
async def hide_point(partner_id: str, point_id: str, client_request: Request):
    """Put away something Diadi took from your chat. It stays away when the
    chat is read again."""
    await my_partner_row(partner_id, client_request)
    limit(client_request, "partner_note", 200, _TOO_MANY)
    if not _POINT_ID.fullmatch(point_id) or not await chat_analysis.hide(partner_id, point_id):
        raise HTTPException(status_code=404, detail="Not found")


@router.delete("/partners/{partner_id}/keep-in-mind/{point_id}/hide", status_code=204)
async def unhide_point(partner_id: str, point_id: str, client_request: Request):
    """Bring back something put away by mistake."""
    await my_partner_row(partner_id, client_request)
    limit(client_request, "partner_note", 200, _TOO_MANY)
    if not _POINT_ID.fullmatch(point_id) or not await chat_analysis.unhide(partner_id, point_id):
        raise HTTPException(status_code=404, detail="Not found")
