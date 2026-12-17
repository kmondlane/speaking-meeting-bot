"""One person's chat history: WhatsApp exports and syncing again."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import base64
import io
import time
import zipfile

import pytest

from core import whatsapp_export
from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    _another_browser,
    _sign_in,
    client,
)
from tests.test_whatsapp_import import OWNER, _wait_done, phone  # noqa: F401

ANDROID = (
    "13/03/2025, 09:41 - Messages and calls are end-to-end encrypted. Tap to learn more.\n"
    "13/03/2025, 09:41 - Dana Reyes: Are we still on for Sunday?\n"
    "13/03/2025, 09:43 - Kris: Yes! I'll bring the kids.\n"
    "And the cake.\n"
    "14/03/2025, 18:02 - Dana Reyes: <Media omitted>\n"
)
IPHONE = (
    "﻿[3/13/25, 9:41:22 AM] Dana: ‎Messages and calls are end-to-end encrypted.\n"
    "[3/13/25, 9:41:22 AM] Dana: Are we still on for Sunday?\n"
    "[3/13/25, 1:05:00 PM] Kris M: Yes!\n"
    "[3/14/25, 6:02:10 PM] Dana: ‎image omitted\n"
)


def test_android_export_two_lines_and_a_continuation():
    parsed = whatsapp_export.parse(ANDROID.encode())
    assert parsed.senders == ["Dana Reyes", "Kris"]
    assert [b for _, _, b in parsed.lines] == [
        "Are we still on for Sunday?",
        "Yes! I'll bring the kids.\nAnd the cake.",
        "[media]",
    ]
    assert parsed.lines[0][1].isoformat().startswith("2025-03-13T09:41")


def test_iphone_export_month_first_with_am_pm():
    parsed = whatsapp_export.parse(IPHONE.encode())
    assert parsed.senders == ["Dana", "Kris M"]
    whens = [w.isoformat() for _, w, _ in parsed.lines]
    assert len(whens) == 3  # the encryption notice is left out
    assert whens[1].startswith("2025-03-13T13:05")
    assert parsed.lines[-1][2] == "[photo]"


def test_who_is_me_and_the_offset():
    parsed = whatsapp_export.parse(ANDROID.encode())
    assert whatsapp_export.who_is_me(parsed, "Dana", None) == "Kris"
    assert whatsapp_export.who_is_me(parsed, "Someone else", None) is None
    assert whatsapp_export.who_is_me(parsed, "x", "Kris") == "Kris"
    assert whatsapp_export.who_is_me(parsed, "x", "Nobody") is None
    london_summer = whatsapp_export.to_messages(parsed, "Kris", 60)
    assert london_summer[0].sent_at.startswith("2025-03-13T08:41")
    assert [m.from_me for m in london_summer] == [False, True, False]


def test_not_an_export():
    with pytest.raises(whatsapp_export.ExportError):
        whatsapp_export.parse(b"Dear Dana,\nhow are you?\n")


def _b64(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


def _add_dana(client) -> str:
    made = client.post("/partners", json={"name": "Dana"})
    assert made.status_code == 201, made.text
    return made.json()["id"]


def test_an_export_fills_in_someone_you_added(client, phone):
    _sign_in(client, "ana@example.com")
    dana = _add_dana(client)
    before = client.get(f"/partners/{dana}/history").json()
    assert before["messages"] == 0 and before["from_phone"] is False
    assert before["can_sync"] is False and before["enabled"] is True

    sent = client.post(
        f"/partners/{dana}/history/export",
        json={"name": "WhatsApp Chat with Dana.txt", "data_base64": _b64(ANDROID)},
    )
    assert sent.status_code == 200, sent.text
    body = sent.json()
    assert body["added"] == 3
    assert body["history"]["messages"] == 3
    assert body["history"]["oldest_at"].startswith("2025-03-13")

    # The same file again adds nothing.
    again = client.post(
        f"/partners/{dana}/history/export",
        json={"name": "chat.txt", "data_base64": _b64(ANDROID)},
    )
    assert again.json()["added"] == 0
    assert again.json()["history"]["messages"] == 3

    # Somebody else can't see or add to Dana's history.
    other = _another_browser(client)
    assert other.get(f"/partners/{dana}/history").status_code == 404
    assert (
        other.post(
            f"/partners/{dana}/history/export",
            json={"name": "c.txt", "data_base64": _b64(ANDROID)},
        ).status_code
        == 404
    )


def test_when_diadi_cant_tell_who_you_are_it_asks(client, phone):
    _sign_in(client, "ana@example.com")
    dana = client.post("/partners", json={"name": "My sister"}).json()["id"]
    asked = client.post(
        f"/partners/{dana}/history/export",
        json={"name": "c.txt", "data_base64": _b64(ANDROID)},
    )
    assert asked.status_code == 409
    assert asked.json()["senders"] == ["Dana Reyes", "Kris"]
    told = client.post(
        f"/partners/{dana}/history/export",
        json={"name": "c.txt", "data_base64": _b64(ANDROID), "me": "Kris"},
    )
    assert told.status_code == 200
    from core import chat_store

    kept = client.portal.call(chat_store.messages_for, dana)
    assert [m["from_me"] for m in kept] == [False, True, False]


def test_an_iphone_zip_and_files_that_arent_chats(client, phone):
    _sign_in(client, "ana@example.com")
    dana = _add_dana(client)
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        archive.writestr("_chat.txt", IPHONE)
    sent = client.post(
        f"/partners/{dana}/history/export",
        json={
            "name": "WhatsApp Chat - Dana.zip",
            "data_base64": base64.b64encode(packed.getvalue()).decode(),
        },
    )
    assert sent.status_code == 200, sent.text
    assert sent.json()["added"] == 3
    bad = client.post(
        f"/partners/{dana}/history/export",
        json={"name": "notes.txt", "data_base64": _b64("just some notes")},
    )
    assert bad.status_code == 400
    assert "WhatsApp chat export" in bad.json()["detail"]


def test_switched_off_no_export_is_read(client, phone, monkeypatch):
    _sign_in(client, "ana@example.com")
    dana = _add_dana(client)
    monkeypatch.setenv("DIADI_CHAT_IMPORT", "off")
    assert client.get(f"/partners/{dana}/history").json()["enabled"] is False
    assert (
        client.post(
            f"/partners/{dana}/history/export",
            json={"name": "c.txt", "data_base64": _b64(ANDROID)},
        ).status_code
        == 404
    )


def test_sync_again_and_an_export_overlapping_the_phone_counts_once(client, phone):
    from core.whatsapp_gateway import ChatMessage

    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": ["447700900001@c.us"]})
    (ana,) = _wait_done(client)
    history = client.get(f"/partners/{ana['partner_id']}/history").json()
    assert history["from_phone"] and history["can_sync"]
    assert history["messages"] == 3

    # A new message on the phone; sync again.
    phone.messages["447700900001@c.us"].append(
        ChatMessage("m4", False, "2026-03-04T08:00:00+00:00", "Thanks for today")
    )
    synced = client.post(f"/partners/{ana['partner_id']}/history/sync")
    assert synced.status_code == 202
    end = time.time() + 10
    while (
        client.get(f"/partners/{ana['partner_id']}/history").json()["status"] != "done"
    ):
        assert time.time() < end
        time.sleep(0.05)
    assert client.get(f"/partners/{ana['partner_id']}/history").json()["messages"] == 4

    # An export of the same chat, in UK winter time, adds only what's older.
    export = (
        "01/02/2026, 10:00 - Ana: An older message from before linking\n"
        "01/03/2026, 09:00 - Kris: Morning! Coffee later?\n"
        "02/03/2026, 10:00 - Ana: Can we talk about the move?\n"
    )
    sent = client.post(
        f"/partners/{ana['partner_id']}/history/export",
        json={"name": "c.txt", "data_base64": _b64(export), "utc_offset_minutes": 0},
    )
    assert sent.status_code == 200, sent.text
    assert sent.json()["added"] == 1
    assert sent.json()["history"]["messages"] == 5
    assert sent.json()["history"]["oldest_at"].startswith("2026-02-01")


def test_only_the_whatsapp_owner_syncs_from_the_phone(client, phone):
    _sign_in(client, "someone@example.com")
    dana = _add_dana(client)
    assert client.post(f"/partners/{dana}/history/sync").status_code == 403
