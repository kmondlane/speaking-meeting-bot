"""What to keep in mind about someone (core/partner_notes.py,
core/partner_files.py).

For someone you added yourself; to anyone else the partner doesn't exist.

- GET/POST /partners/{id}/notes: your own notes about them.
- PUT/DELETE /partners/{id}/notes/{note_id}: reword or remove one.
- GET/POST /partners/{id}/files: your own files about them.
- GET /partners/{id}/files/{file_id}/content: open one.
- DELETE /partners/{id}/files/{file_id}: remove one.
- POST /partners/{id}/keep-in-mind/{point_id}/hide: put away something
  Diadi took from your chat, for good.

What Diadi takes from the chat comes with the read (GET
/partners/{id}/analysis, "getting_on", "keep_in_mind" and "dates").
"""

import re

from fastapi import APIRouter, HTTPException, Request

from app.diadi_access import limit, my_partner_row
from app.diadi_models import (
    PartnerFile,
    PartnerFiles,
    PartnerFileUpload,
    PartnerNote,
    PartnerNotes,
    PartnerNoteText,
)
from app.uploads import MAX_FILE_BYTES, file_response, read_upload
from core import chat_analysis, partner_files, partner_notes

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
    note = await partner_notes.add(partner_id, body.text)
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
    if not await partner_notes.change(partner_id, note_id, body.text):
        raise HTTPException(status_code=404, detail="Note not found")


@router.delete("/partners/{partner_id}/notes/{note_id}", status_code=204)
async def remove_note(partner_id: str, note_id: str, client_request: Request):
    await my_partner_row(partner_id, client_request)
    limit(client_request, "partner_note", 200, _TOO_MANY)
    if not await partner_notes.remove(partner_id, note_id):
        raise HTTPException(status_code=404, detail="Note not found")


@router.get("/partners/{partner_id}/files", response_model=PartnerFiles)
async def list_files(partner_id: str, client_request: Request):
    """Your own files about this person. Only you see them."""
    await my_partner_row(partner_id, client_request)
    return PartnerFiles(
        files=await partner_files.files_for(partner_id), max_bytes=MAX_FILE_BYTES
    )


@router.post("/partners/{partner_id}/files", response_model=PartnerFile, status_code=201)
async def add_file(partner_id: str, body: PartnerFileUpload, client_request: Request):
    await _writable(partner_id, client_request)
    limit(client_request, "partner_file", 40, "Too many files added. Try again later.")
    upload = read_upload(body.name, body.content_type, body.data_base64)
    kept = await partner_files.add(partner_id, *upload)
    if kept is None:
        raise HTTPException(
            status_code=409,
            detail=f"There's no room for this one. Diadi keeps up to {partner_files.MAX_FILES} "
            f"files about a person, and {partner_files.MAX_TOTAL_BYTES // 1024 // 1024} MB "
            "for all your people together. Remove one first.",
        )
    return kept


@router.get("/partners/{partner_id}/files/{file_id}/content")
async def open_file(partner_id: str, file_id: str, client_request: Request):
    await my_partner_row(partner_id, client_request)
    kept = await partner_files.content(partner_id, file_id)
    if kept is None:
        raise HTTPException(status_code=404, detail="File not found")
    return file_response(kept["name"], kept["kind"], kept["content_type"], kept["data"])


@router.delete("/partners/{partner_id}/files/{file_id}", status_code=204)
async def remove_file(partner_id: str, file_id: str, client_request: Request):
    await my_partner_row(partner_id, client_request)
    limit(client_request, "partner_note", 200, _TOO_MANY)
    if not await partner_files.remove(partner_id, file_id):
        raise HTTPException(status_code=404, detail="File not found")


@router.post("/partners/{partner_id}/keep-in-mind/{point_id}/hide", status_code=204)
async def hide_point(partner_id: str, point_id: str, client_request: Request):
    """Put away something Diadi took from your chat. It stays away when the
    chat is read again."""
    await my_partner_row(partner_id, client_request)
    limit(client_request, "partner_note", 200, _TOO_MANY)
    if not _POINT_ID.fullmatch(point_id) or not await chat_analysis.hide(partner_id, point_id):
        raise HTTPException(status_code=404, detail="Not found")
