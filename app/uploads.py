"""Files people add to Diadi: what is accepted, and how one is sent back.

Shared by a call's files (app/diadi_prep_routes.py) and the files you keep
about someone (app/notes_routes.py), so both accept the same kinds, check
them the same way and never let a browser run one.
"""

import base64
import binascii
import os
from typing import NamedTuple
from urllib.parse import quote

from fastapi import HTTPException, Response

MAX_FILE_BYTES = 4 * 1024 * 1024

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


class Upload(NamedTuple):
    """A file that passed the checks."""

    name: str
    kind: str
    content_type: str
    data: bytes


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


def read_upload(name: str, content_type: str, data_base64: str) -> Upload:
    """The file in a request, checked: 415 for a kind Diadi doesn't take, 413
    when it is too large, 400 when its content is empty or isn't what it says."""
    name = _clean_name(name)
    kind, content_type = _kind_of(name, content_type)
    if len(data_base64) > (MAX_FILE_BYTES * 4) // 3 + 8:
        raise HTTPException(status_code=413, detail="Files can be up to 4 MB")
    try:
        data = base64.b64decode(data_base64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=400, detail="The file's content couldn't be read")
    if not data:
        raise HTTPException(status_code=400, detail="The file is empty")
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="Files can be up to 4 MB")
    if not _content_matches(kind, content_type, data):
        raise HTTPException(status_code=400, detail="The file's content doesn't match its type")
    return Upload(name, kind, content_type, data)


def file_response(name: str, kind: str, content_type: str, data: bytes) -> Response:
    """A file's content, as a download a browser won't run or keep."""
    return Response(
        content=data,
        media_type="text/plain; charset=utf-8" if kind == "text" else content_type,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
            "Content-Security-Policy": "sandbox",
        },
    )
