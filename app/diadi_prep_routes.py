"""Talk preparation: shared files both people see, and private preparation
(a note and files) that only its writer sees.

Shared text files also reach the facilitator as background for the talk.
Private preparation never does, and never reaches the other person, so the
facilitator stays even-handed: it is a place to get your own thoughts in
order, not a channel for coaching one side.

The invite link makes someone the partner, but it doesn't show who wrote the
partner's private preparation: the creator has the link too. So that also
needs the browser or the signed-in account that wrote it.
"""

import base64
import binascii
import os
import uuid
from datetime import datetime
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.diadi_access import people as people_i_talk_with
from app.diadi_models import (
    PrepNote,
    PrepNoteUpdate,
    TalkFileInfo,
    TalkFileListResponse,
    TalkFileUpload,
)
from app.diadi_routes import _limit, _me, _role_for
from meetingbaas_pipecat.utils.logger import logger

router = APIRouter(include_in_schema=False)

MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_FILES_PER_TALK = 20

# Content types accepted, by kind. Chat exports are plain text; voice memos
# are the audio formats phones record in.
_KINDS = {
    "text": {"text/plain", "text/markdown", "text/csv"},
    "audio": {
        "audio/mpeg", "audio/mp3", "audio/mp4", "audio/m4a", "audio/x-m4a", "audio/aac",
        "audio/wav", "audio/x-wav", "audio/wave", "audio/webm", "audio/ogg",
    },
    "pdf": {"application/pdf"},
    "image": {"image/png", "image/jpeg", "image/webp"},
}
_EXTENSIONS = {
    ".txt": ("text", "text/plain"),
    ".md": ("text", "text/markdown"),
    ".csv": ("text", "text/csv"),
    ".mp3": ("audio", "audio/mpeg"),
    ".m4a": ("audio", "audio/mp4"),
    ".aac": ("audio", "audio/aac"),
    ".wav": ("audio", "audio/wav"),
    ".webm": ("audio", "audio/webm"),
    ".ogg": ("audio", "audio/ogg"),
    ".opus": ("audio", "audio/ogg"),
    ".pdf": ("pdf", "application/pdf"),
    ".png": ("image", "image/png"),
    ".jpg": ("image", "image/jpeg"),
    ".jpeg": ("image", "image/jpeg"),
    ".webp": ("image", "image/webp"),
}
ACCEPTED_EXTENSIONS = sorted(_EXTENSIONS)


def _kind_of(name: str, content_type: str) -> tuple[str, str]:
    """The file's kind and the content type to store, from its type or, when
    the browser gave none or a generic one, its extension. 415 otherwise."""
    content_type = content_type.split(";")[0].strip().lower()
    for kind, types in _KINDS.items():
        if content_type in types:
            return kind, content_type
    extension = os.path.splitext(name.lower())[1]
    if extension in _EXTENSIONS:
        return _EXTENSIONS[extension]
    raise HTTPException(
        status_code=415,
        detail="Add a text file, chat export, voice memo, PDF or picture",
    )


def _content_matches(kind: str, content_type: str, data: bytes) -> bool:
    """A light check that the bytes are what the type says, so a file can't
    pass for something else."""
    if kind == "text":
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            return False
        return b"\x00" not in data
    if kind == "pdf":
        return data.startswith(b"%PDF")
    if content_type == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if content_type == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if content_type == "image/webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return True  # audio formats vary too much to check by their first bytes


def _clean_name(name: str) -> str:
    base = os.path.basename(name.replace("\\", "/")).strip()
    base = "".join(ch for ch in base if ch.isprintable() and ch not in '"<>')
    return base[:120] or "file"


def _info(row: dict, role: str) -> TalkFileInfo:
    return TalkFileInfo(
        id=row["id"],
        owner_role=row["owner_role"],
        visibility=row["visibility"],
        name=row["name"],
        content_type=row["content_type"],
        kind=row["kind"],
        size=row["size"],
        created_at=row["created_at"],
        mine=row["owner_role"] == role,
    )


def _author(role: str, client_request: Request) -> str:
    """Who private preparation belongs to. The creator is already known by
    session or account; a partner may be known only by the invite link, so
    theirs belongs to their account or, until they sign in, this browser."""
    if role == "creator":
        return "creator"
    session_id, account_id = _me(client_request)
    if account_id:
        return f"account:{account_id}"
    if session_id:
        return f"session:{session_id}"
    raise HTTPException(status_code=403, detail="Not part of this talk")


def _visible_to(row: dict, author: str) -> bool:
    return row["visibility"] == "shared" or row["author"] == author


async def _talk_and_role(talk_id: str, invite_token: Optional[str], client_request: Request):
    from core.talk_store import get_talk_async

    talk = await get_talk_async(talk_id)
    if not talk:
        raise HTTPException(status_code=404, detail="Talk not found")
    return talk, _role_for(talk, invite_token, client_request)


@router.get(
    "/talks/{talk_id}/files",
    tags=["talks"],
    response_model=TalkFileListResponse,
    responses={403: {"description": "Not part of this talk"}, 404: {"description": "Talk not found"}},
)
async def list_files(talk_id: str, client_request: Request, invite_token: Optional[str] = None):
    """Shared files, and your own private ones. The other person's private
    files are not listed."""
    from core.database import list_talk_files

    talk, role = await _talk_and_role(talk_id, invite_token, client_request)
    author = _author(role, client_request)
    rows = await list_talk_files(talk.id)
    return TalkFileListResponse(
        talk_id=talk.id,
        role=role,
        files=[_info(row, role) for row in rows if _visible_to(row, author)],
        max_bytes=MAX_FILE_BYTES,
    )


@router.post(
    "/talks/{talk_id}/files",
    tags=["talks"],
    response_model=TalkFileInfo,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"description": "The content isn't valid base64 or doesn't match its type"},
        403: {"description": "Not part of this talk"},
        404: {"description": "Talk not found"},
        409: {"description": "The talk already has the most files it can hold"},
        413: {"description": "The file is too large"},
        415: {"description": "Not a kind of file the talk accepts"},
    },
)
async def add_file(talk_id: str, body: TalkFileUpload, client_request: Request):
    """Add a file: shared with the other person, or private to you."""
    from core.database import list_talk_files, save_talk_file

    talk, role = await _talk_and_role(talk_id, body.invite_token, client_request)
    name = _clean_name(body.name)
    kind, content_type = _kind_of(name, body.content_type)
    if len(body.data_base64) > (MAX_FILE_BYTES * 4) // 3 + 8:
        raise HTTPException(status_code=413, detail="Files can be up to 4 MB")
    try:
        data = base64.b64decode(body.data_base64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=400, detail="The file's content couldn't be read")
    if not data:
        raise HTTPException(status_code=400, detail="The file is empty")
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="Files can be up to 4 MB")
    if not _content_matches(kind, content_type, data):
        raise HTTPException(status_code=400, detail="The file's content doesn't match its type")
    if len(await list_talk_files(talk.id)) >= MAX_FILES_PER_TALK:
        raise HTTPException(status_code=409, detail="A talk can hold up to 20 files")
    _limit(client_request, "talk_files", 40, "Too many files added. Try again later.")
    row = {
        "id": "f_" + uuid.uuid4().hex[:16],
        "talk_id": talk.id,
        "owner_role": role,
        "visibility": body.visibility,
        "name": name,
        "content_type": content_type,
        "kind": kind,
        "size": len(data),
        "created_at": datetime.utcnow().isoformat(),
        "author": _author(role, client_request) if body.visibility == "private" else None,
    }
    await save_talk_file(row, data)
    logger.info(f"Talk {talk.id}: {role} added a {body.visibility} {kind} file")
    return _info(row, role)


@router.get(
    "/talks/{talk_id}/files/{file_id}/content",
    tags=["talks"],
    responses={403: {"description": "Not part of this talk"}, 404: {"description": "File not found"}},
)
async def file_content(
    talk_id: str, file_id: str, client_request: Request, invite_token: Optional[str] = None
):
    """A file's content. Another person's private file reads as not found."""
    from core.database import get_talk_file

    talk, role = await _talk_and_role(talk_id, invite_token, client_request)
    row = await get_talk_file(talk.id, file_id, with_data=True)
    if not row or not _visible_to(row, _author(role, client_request)):
        raise HTTPException(status_code=404, detail="File not found")
    content_type = row["content_type"]
    if row["kind"] == "text":
        content_type = "text/plain; charset=utf-8"
    return Response(
        content=row["data"],
        media_type=content_type,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(row['name'])}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
            "Content-Security-Policy": "sandbox",
        },
    )


@router.delete(
    "/talks/{talk_id}/files/{file_id}",
    tags=["talks"],
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        403: {"description": "Only the person who added it can remove it"},
        404: {"description": "File not found"},
    },
)
async def remove_file(
    talk_id: str, file_id: str, client_request: Request, invite_token: Optional[str] = None
):
    """Remove a file you added."""
    from core.database import delete_talk_file, get_talk_file

    talk, role = await _talk_and_role(talk_id, invite_token, client_request)
    row = await get_talk_file(talk.id, file_id)
    if not row or not _visible_to(row, _author(role, client_request)):
        raise HTTPException(status_code=404, detail="File not found")
    if row["owner_role"] != role:
        raise HTTPException(status_code=403, detail="Only the person who added it can remove it")
    await delete_talk_file(talk.id, file_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/talks/{talk_id}/prep",
    tags=["talks"],
    response_model=PrepNote,
    responses={403: {"description": "Not part of this talk"}, 404: {"description": "Talk not found"}},
)
async def get_prep(talk_id: str, client_request: Request, invite_token: Optional[str] = None):
    """Your private preparation note. Each person sees only their own; with
    only the invite link, a note written elsewhere reads as empty."""
    from core.database import get_private_note

    talk, role = await _talk_and_role(talk_id, invite_token, client_request)
    row = await get_private_note(talk.id, _author(role, client_request))
    return PrepNote(
        talk_id=talk.id,
        role=role,
        text=row["text"] if row else "",
        updated_at=row["updated_at"] if row else None,
    )


@router.put(
    "/talks/{talk_id}/prep",
    tags=["talks"],
    response_model=PrepNote,
    responses={403: {"description": "Not part of this talk"}, 404: {"description": "Talk not found"}},
)
async def save_prep(talk_id: str, body: PrepNoteUpdate, client_request: Request):
    """Save your private preparation note. An empty note removes it."""
    from core.database import set_private_note

    talk, role = await _talk_and_role(talk_id, body.invite_token, client_request)
    _limit(client_request, "prep_notes", 120, "Too many saves. Try again later.")
    text = body.text.strip()
    now = datetime.utcnow().isoformat()
    await set_private_note(talk.id, _author(role, client_request), text, now)
    return PrepNote(talk_id=talk.id, role=role, text=text, updated_at=now if text else None)


async def shared_text_sources(talk_id: str) -> list[dict]:
    """Shared text files, as background the facilitator reads before the
    talk. Private files and notes are never included."""
    from core.database import get_talk_file, list_talk_files

    sources = []
    try:
        rows = await list_talk_files(talk_id)
    except Exception as e:  # no database (some tests, local runs)
        logger.debug(f"Talk {talk_id}: no shared files read: {e}")
        return sources
    for row in rows:
        if row["visibility"] != "shared" or row["kind"] != "text":
            continue
        full = await get_talk_file(talk_id, row["id"], with_data=True)
        if not full:
            continue
        text = full["data"].decode("utf-8", errors="replace").strip()
        if not text:
            continue
        sources.append(
            {
                "name": f"Shared file: {row['name']}"[:120],
                "type": "text",
                "text": text,
                "token_limit": 2000,
            }
        )
        if len(sources) == 10:
            break
    return sources


# ---------------------------------------------------------------------------
# Artifacts: every talk file you can see, by the person it's with
# ---------------------------------------------------------------------------


async def _artifacts_of(talks, client_request: Request) -> list:
    """Files from these talks that the caller may see: shared ones, and the
    caller's own private ones. The same rule as GET /talks/{id}/files."""
    from app.diadi_models import Artifact
    from core.database import list_talk_files
    from core.talk_store import get_talk_async

    out = []
    for summary in talks:
        talk = await get_talk_async(summary.id)
        if talk is None:
            continue
        try:
            role = _role_for(talk, None, client_request)
            author = _author(role, client_request)
        except HTTPException:
            continue
        for row in await list_talk_files(talk.id):
            if _visible_to(row, author):
                out.append(
                    Artifact(
                        **_info(row, role).model_dump(),
                        talk_id=talk.id,
                        talk_title=summary.goal or summary.title or "A talk",
                    )
                )
    out.sort(key=lambda a: a.created_at, reverse=True)
    return out


@router.get("/partners/{partner_id}/artifacts", tags=["partners"])
async def partner_artifacts(partner_id: str, client_request: Request):
    """The files from your talks with this person that you can see."""
    from app.diadi_models import PartnerArtifacts
    from app.diadi_routes import get_partner

    partner = await get_partner(partner_id, client_request)
    return PartnerArtifacts(
        partner_id=partner.id,
        name=partner.name,
        files=await _artifacts_of(partner.talks, client_request),
    )


@router.get("/artifacts", tags=["partners"])
async def all_artifacts(client_request: Request):
    """Every file you can see, by the person the talk was with."""
    from app.diadi_models import ArtifactsByPerson, PartnerArtifacts
    from app.diadi_routes import get_partner, list_partners

    # Files can be added before a talk takes place, so anyone with a talk counts.
    with_talks = await people_i_talk_with(*_me(client_request))
    people = []
    for summary in (await list_partners(client_request)).partners:
        if summary.id not in with_talks:
            continue
        partner = await get_partner(summary.id, client_request)
        files = await _artifacts_of(partner.talks, client_request)
        people.append(PartnerArtifacts(partner_id=partner.id, name=partner.name, files=files))
    return ArtifactsByPerson(people=people)

