"""The devices your account is signed in on, and signing them out
(core/sessions.py). Shown in Settings."""

from typing import List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.diadi_access import me
from core import sessions

router = APIRouter(prefix="/auth/devices", include_in_schema=False)


class Device(BaseModel):
    id: str = Field(..., description="Names it on this page; opens nothing")
    browser: Optional[str] = Field(None, description="e.g. Chrome; None when it didn't say")
    system: Optional[str] = Field(None, description="e.g. Windows; None when it didn't say")
    last_used_at: str = Field(..., description="To within a few minutes")
    this_device: bool


class DevicesResponse(BaseModel):
    devices: List[Device]


def _signed_in(client_request: Request) -> tuple[str, str]:
    session_id, account_id = me(client_request)
    if not session_id or not account_id:
        raise HTTPException(status_code=401, detail="Sign in first")
    return session_id, account_id


async def _listed(session_id: str, account_id: str) -> DevicesResponse:
    """This device first, then the latest used."""
    rows = await sessions.on_account(account_id)
    rows.sort(key=lambda row: row["id"] != session_id)
    return DevicesResponse(
        devices=[
            Device(
                id=sessions.device_id(row["id"]),
                browser=row["browser"],
                system=row["system"],
                last_used_at=row["last_seen_at"],
                this_device=row["id"] == session_id,
            )
            for row in rows
        ]
    )


@router.get("", response_model=DevicesResponse)
async def devices(client_request: Request):
    return await _listed(*_signed_in(client_request))


@router.post("/sign-out-others", response_model=DevicesResponse)
async def sign_out_everywhere_else(client_request: Request):
    session_id, account_id = _signed_in(client_request)
    await sessions.end_others(account_id, keep=[session_id])
    return await _listed(session_id, account_id)


@router.delete("/{device_id}", response_model=DevicesResponse)
async def sign_out_device(device_id: str, client_request: Request):
    """One of your other devices. One already signed out is no error: it is
    what was asked for. This one has its own button (/auth/sign-out)."""
    session_id, account_id = _signed_in(client_request)
    if device_id == sessions.device_id(session_id):
        raise HTTPException(status_code=400, detail="Use Sign out for this device")
    rows = await sessions.on_account(account_id)
    await sessions.end(
        [row["id"] for row in rows if sessions.device_id(row["id"]) == device_id],
        sessions.REVOKED,
    )
    return await _listed(session_id, account_id)
