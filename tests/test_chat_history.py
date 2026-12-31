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


def test_each_message_gets_its_own_dates_offset_across_a_clock_change():
    # New York: winter is UTC-5, summer UTC-4 (from 9 March 2025). An export
    # sent in December still reads a March message in summer time.
    export = (
        "01/01/2025, 09:00 - Dana: Happy new year!\n"
        "13/03/2025, 06:00 - Dana: Are we still on for Sunday?\n"
        "02/11/2025, 01:30 - Kris: Clocks go back tonight\n"
    )
    parsed = whatsapp_export.parse(export.encode())
    stamps = [
        m.sent_at
        for m in whatsapp_export.to_messages(parsed, "Kris", -300, "America/New_York")
    ]
    assert stamps == [
        "2025-01-01T14:00:00+00:00",
        "2025-03-13T10:00:00+00:00",
        # 01:30 happens twice on 2 November: the later one, in winter time.
        "2025-11-02T06:30:00+00:00",
    ]


def test_without_a_zone_diadi_knows_todays_offset_is_used():
    parsed = whatsapp_export.parse(ANDROID.encode())
    for zone in (None, "", "Not/AZone"):
        messages = whatsapp_export.to_messages(parsed, "Kris", 60, zone)
        assert messages[0].sent_at.startswith("2025-03-13T08:41")


def test_not_an_export():
    with pytest.raises(whatsapp_export.ExportError):
        whatsapp_export.parse(b"Dear Dana,\nhow are you?\n")


GROUP = (
    "13/03/2025, 09:40 - Kris created group \"Lunch\"\n"
    "13/03/2025, 09:41 - Dana Reyes: Are we still on for Sunday?\n"
    "13/03/2025, 09:43 - Kris: Yes!\n"
    "13/03/2025, 09:44 - +44 7700 900001: I'll be late\n"
)


def test_a_group_isnt_one_persons_chat():
    """Everyone in it but you would be put down as the one person."""
    with pytest.raises(whatsapp_export.ExportError, match="group"):
        whatsapp_export.parse(GROUP.encode())
    # Also when only two of them wrote, one of whom isn't you.
    for made in (
        '13/03/2025, 09:40 - Kris created group "Lunch"\n13/03/2025, 09:41 - Dana: Hi\n'
        "13/03/2025, 09:43 - Eli: Hello\n",
        "[13/03/2025, 09:40:00] Lunch: \u200eKris created this group\n"
        "[13/03/2025, 09:41:00] Dana: Hi\n[13/03/2025, 09:43:00] Eli: Hello\n",
    ):
        with pytest.raises(whatsapp_export.ExportError, match="group"):
            whatsapp_export.parse(made.encode())
    # Saying so in a message is no notice, and lines pasted from another chat
    # are the words of whoever pasted them.
    pasted = "13/03/2025, 09:44 - Kris: I created group chats\n[12/03/2025, 08:00:01] Mum: hi\n"
    parsed = whatsapp_export.parse(f"{ANDROID}{pasted}".encode())
    assert parsed.senders == ["Dana Reyes", "Kris"]
    assert parsed.lines[-1][2] == "I created group chats\n[12/03/2025, 08:00:01] Mum: hi"
    # A notice of WhatsApp's that reads like a sender is no third person.
    notice = "13/03/2025, 09:42 - " + "Messages you send to this chat are kept for a day, and then " * 2
    assert len(whatsapp_export.parse(f"{ANDROID}{notice}: tap to change\n".encode()).lines) == 4


@pytest.mark.parametrize(
    "stamp", ["13/03/2025, 9:41\u202fam", "3/13/25, 9:41\u202fAM", "13.03.25, 09:41", "2025-03-13, 9:41 a.m."]
)
def test_how_androids_write_the_time(stamp):
    export = f"{stamp} - Dana Reyes: On for Sunday?\n{stamp} - Kris: Yes!\n"
    parsed = whatsapp_export.parse(export.encode())
    assert parsed.senders == ["Dana Reyes", "Kris"]
    assert {when.isoformat()[:16] for _, when, _ in parsed.lines} == {"2025-03-13T09:41"}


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


def test_an_export_keeps_the_day_it_was_added(client, phone):
    from core import chat_store

    _sign_in(client, "ana@example.com")
    dana = _add_dana(client)
    assert client.get(f"/partners/{dana}/history").json()["exported_at"] is None
    # Offered wherever chats can be brought in, linked phone or not.
    assert client.get("/whatsapp/link").json()["can_export"] is True

    sent = client.post(
        f"/partners/{dana}/history/export",
        json={"name": "c.txt", "data_base64": _b64(ANDROID)},
    )
    added = sent.json()["history"]["exported_at"]
    assert added

    # Leaving a word out changes what's kept, not when the export was added.
    client.put("/whatsapp/manage/words", json={"words": ["sunday"]})
    after = client.get(f"/partners/{dana}/history").json()
    assert after["messages"] == 2
    assert after["exported_at"] == added
    (record,) = client.portal.call(chat_store.get_imports, [dana])
    assert record["finished_at"] > added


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
    # The status counts them once too: the same number the page says are kept.
    (person,) = [
        p
        for p in client.get("/partners").json()["partners"]
        if p["id"] == ana["partner_id"]
    ]
    assert person["health"]["reason"].startswith("Only 5 messages so far")


def test_an_export_across_a_clock_change_overlaps_the_phone_once(client, phone):
    from core.whatsapp_gateway import ChatMessage

    # The phone has a summer message; the export is sent from New York in
    # winter, when today's offset (UTC-5) is an hour off for July (UTC-4).
    phone.messages["447700900001@c.us"].append(
        ChatMessage("m5", False, "2026-07-01T16:00:00+00:00", "See you at the lake")
    )
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": ["447700900001@c.us"]})
    (ana,) = _wait_done(client)
    assert client.get(f"/partners/{ana['partner_id']}/history").json()["messages"] == 4

    export = (
        "01/02/2026, 05:00 - Ana: An older message from before linking\n"
        "01/03/2026, 04:00 - Kris: Morning! Coffee later?\n"
        "01/07/2026, 12:00 - Ana: See you at the lake\n"
    )
    sent = client.post(
        f"/partners/{ana['partner_id']}/history/export",
        json={
            "name": "c.txt",
            "data_base64": _b64(export),
            "utc_offset_minutes": -300,
            "time_zone": "America/New_York",
        },
    )
    assert sent.status_code == 200, sent.text
    assert sent.json()["added"] == 1
    assert sent.json()["history"]["messages"] == 5


def test_only_the_whatsapp_owner_syncs_from_the_phone(client, phone):
    _sign_in(client, "someone@example.com")
    dana = _add_dana(client)
    assert client.post(f"/partners/{dana}/history/sync").status_code == 403


# --- From the adversarial review -------------------------------------------


def _rows(client, table: str, partner_id: str) -> int:
    async def count():
        from core import database

        cursor = await database.get_db().execute(
            f"SELECT COUNT(*) FROM {table} WHERE partner_id = ?", (partner_id,)
        )
        return (await cursor.fetchone())[0]

    return client.portal.call(count)


def _held_import(client, phone):
    """Start bringing Ana in with the phone's answer held back."""
    release = {"go": False}
    real = phone.chat_messages

    async def held(chat_id, limit):
        import asyncio

        while not release["go"]:
            await asyncio.sleep(0.01)
        return await real(chat_id, limit)

    phone.chat_messages = held
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": ["447700900001@c.us"]})
    ana = client.get("/partners").json()["partners"][0]["id"]
    return ana, release


def _settle(client):
    from core import chat_store

    client.portal.call(chat_store.wait_for_imports)
    time.sleep(0.1)


def test_removing_someone_mid_import_leaves_nothing_behind(client, phone):
    ana, release = _held_import(client, phone)
    assert client.delete(f"/partners/{ana}").status_code == 204
    release["go"] = True
    _settle(client)
    assert _rows(client, "chat_messages", ana) == 0
    assert _rows(client, "chat_imports", ana) == 0


def test_deleting_the_account_mid_import_leaves_nothing_behind(client, phone):
    ana, release = _held_import(client, phone)
    assert client.delete("/auth/me").status_code == 204
    release["go"] = True
    _settle(client)
    assert _rows(client, "chat_messages", ana) == 0
    assert _rows(client, "chat_imports", ana) == 0


def test_the_same_words_twice_in_a_minute_are_two_messages(client, phone):
    from core.whatsapp_gateway import ChatMessage

    phone.messages["447700900001@c.us"] = [
        ChatMessage("p1", True, "2026-03-01T09:00:05+00:00", "ok"),
        ChatMessage("p2", True, "2026-03-01T09:00:40+00:00", "ok"),
    ]
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": ["447700900001@c.us"]})
    (ana,) = _wait_done(client)
    assert ana["messages"] == 2
    # An export of the same two, plus a third "ok" a minute later: three.
    export = (
        "01/03/2026, 09:00 - Kris: ok\n"
        "01/03/2026, 09:00 - Kris: ok\n"
        "01/03/2026, 09:01 - Ana: ok\n"
    )
    sent = client.post(
        f"/partners/{ana['partner_id']}/history/export",
        json={"name": "c.txt", "data_base64": _b64(export), "me": "Kris"},
    )
    assert sent.status_code == 200, sent.text
    assert sent.json()["added"] == 1
    assert sent.json()["history"]["messages"] == 3


def test_more_than_ten_people_can_be_brought_in(client, phone):
    """No cap on people (Kris, 2026-12-18): twelve in one go, a thirteenth
    later, and the chats are read a few at a time."""
    from core import chat_store
    from tests.test_whatsapp_import import _chats

    phone.chats = _chats(13)
    reading = {"now": 0, "most": 0}
    read = phone.chat_messages

    async def counted(chat_id, limit):
        import asyncio

        reading["now"] += 1
        reading["most"] = max(reading["most"], reading["now"])
        await asyncio.sleep(0.02)
        try:
            return await read(chat_id, limit)
        finally:
            reading["now"] -= 1

    phone.chat_messages = counted
    _sign_in(client, OWNER)
    ids = [c.chat_id for c in phone.chats]
    sent = client.post("/whatsapp/import", json={"chat_ids": ids[:12]})
    assert sent.status_code == 202, sent.text
    assert len(sent.json()["people"]) == 12
    assert all(p["status"] == "done" for p in _wait_done(client))
    assert 1 <= reading["most"] <= chat_store.READS_AT_ONCE
    later = client.post("/whatsapp/import", json={"chat_ids": [ids[12]]})
    assert later.status_code == 202, later.text
    _wait_done(client)
    # Someone already in can be read again, and stays one person.
    assert (
        client.post("/whatsapp/import", json={"chat_ids": [ids[0]]}).status_code == 202
    )
    _wait_done(client)
    assert len(client.get("/partners").json()["partners"]) == 13


def test_a_real_sized_export_gets_through(client, phone):
    _sign_in(client, "ana@example.com")
    dana = _add_dana(client)
    lines = [
        f"{1 + i % 28:02d}/{1 + i // 28 % 12:02d}/2025, 10:{i % 60:02d} - "
        f"{'Dana' if i % 2 else 'Kris'}: message number {i} " + "x" * 60
        for i in range(12_000)
    ]
    text = "\n".join(lines) + "\n"
    assert len(text) > 1024 * 1024  # well past the 256 KB form limit
    sent = client.post(
        f"/partners/{dana}/history/export",
        json={"name": "WhatsApp Chat with Dana.txt", "data_base64": _b64(text)},
    )
    assert sent.status_code == 200, sent.text[:200]
    assert sent.json()["history"]["messages"] == 12_000


def test_sync_requests_that_arrive_together_read_the_phone_once(client, phone):
    # Two tabs, or a client with no guard of its own: the requests overlap on
    # the server, and the phone is still read once.
    import asyncio

    from core import chat_store

    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": ["447700900001@c.us"]})
    (ana,) = _wait_done(client)
    read_before = len(phone.ops("chat_messages"))

    async def together():
        await asyncio.gather(
            *(
                chat_store.start_import(ana["partner_id"], "447700900001@c.us")
                for _ in range(3)
            )
        )
        await chat_store.wait_for_imports()

    client.portal.call(together)
    assert len(phone.ops("chat_messages")) == read_before + 1
    history = client.get(f"/partners/{ana['partner_id']}/history").json()
    assert history["status"] == "done" and history["messages"] == 3


def test_an_import_a_stopped_server_left_half_way_says_it_failed(client, phone):
    """Nothing will finish it after a restart, so it mustn't wait forever."""
    from core import chat_store, database
    from tests.test_whatsapp_import import _chats

    phone.chats = _chats(1)
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": [phone.chats[0].chat_id]})
    (person,) = _wait_done(client)

    async def restarted():
        db = database.get_db()
        await db.execute("UPDATE chat_imports SET status = 'queued'")
        await db.commit()
        return await chat_store.fail_orphaned_imports()

    assert client.portal.call(restarted) == 1
    assert client.get("/whatsapp/import").json()["people"][0]["status"] == "failed"
    # Syncing again brings it back.
    again = client.post(f"/partners/{person['partner_id']}/history/sync")
    assert again.status_code == 202, again.text
    assert _wait_done(client)[0]["status"] == "done"


def test_a_very_long_message_in_an_export_is_read_quickly_and_kept_in_part():
    """Put together line by line, a file of nothing but new lines took minutes."""
    long = "Dana: one" + "\nmore" * 400_000
    export = f"13/03/2025, 09:41 - {long}\n13/03/2025, 09:42 - Kris: ok\n".encode()
    began = time.perf_counter()
    parsed = whatsapp_export.parse(export)
    first, second = whatsapp_export.to_messages(parsed, "Kris")
    assert time.perf_counter() - began < 5
    assert first.text == ("one" + "\nmore" * 400_000)[: whatsapp_export.LONGEST]
    assert second.text == "ok"
    # Two that only differ further on are still two.
    other = whatsapp_export.parse(export.replace(b"more\n13/", b"less\n13/"))
    assert whatsapp_export.to_messages(other, "Kris")[0].message_id != first.message_id


def test_a_very_long_message_kept_before_is_opened_in_part(client, phone):
    """The phone's copy was always cut; the export's now matches it, so the two
    count as one."""
    from core import chat_store
    from core.whatsapp_gateway import LONGEST, ChatMessage

    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": ["447700900001@c.us"]})
    ana = _wait_done(client)[0]["partner_id"]
    at, long = "2026-02-01T10:00:00+00:00", "word " * 5_000

    async def keep():
        await chat_store.save_messages(
            ana,
            [
                ChatMessage("long1", False, at, long[:LONGEST]),
                ChatMessage("x_long1", False, at, long),
            ],
        )
        return [m for m in await chat_store.messages_for(ana) if m["sent_at"] == at]

    (one,) = client.portal.call(keep)
    assert one["text"] == long[:LONGEST]
