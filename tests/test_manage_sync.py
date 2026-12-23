"""Manage sync: everything kept from WhatsApp, and how (Stitch _5)."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

from core.whatsapp_gateway import ChatMessage
from tests.test_chat_history import _b64, _rows, _settle
from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    _another_browser,
    _sign_in,
    client,
)
from tests.test_whatsapp_import import OWNER, _wait_done, phone  # noqa: F401


def _bring_in_ana(client):
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": ["447700900001@c.us"]})
    (ana,) = _wait_done(client)
    return ana["partner_id"]


def test_signed_in_only(client, phone):
    assert client.get("/whatsapp/manage").status_code == 401
    assert (
        client.put("/whatsapp/manage/words", json={"words": ["x"]}).status_code == 401
    )


def test_the_owner_sees_their_people_and_the_number_ending(client, phone):
    ana = _bring_in_ana(client)
    seen = client.get("/whatsapp/manage").json()
    assert seen["enabled"] and seen["linked"] and seen["can_sync"]
    assert seen["can_link"] and seen["live"]
    assert seen["phone_ending"] == "0009"
    assert seen["words"] == [] and seen["max_words"] == 30
    (person,) = seen["people"]
    assert person["partner_id"] == ana and person["from_phone"]
    assert person["messages"] == 3


def test_someone_else_sees_only_their_own_and_no_number(client, phone):
    _bring_in_ana(client)
    other = _another_browser(client)
    _sign_in(other, "someone@example.com")
    dana = other.post("/partners", json={"name": "Dana"}).json()["id"]
    other.post(
        f"/partners/{dana}/history/export",
        json={
            "name": "c.txt",
            "data_base64": _b64(
                "01/03/2026, 09:00 - Dana: hi\n01/03/2026, 09:01 - Sam: hey\n"
            ),
        },
    )
    seen = other.get("/whatsapp/manage").json()
    assert seen["can_sync"] is False and seen["phone_ending"] is None
    # The linked phone is the owner's: nothing about it reaches anyone else.
    assert not (seen["can_link"] or seen["linked"] or seen["live"])
    assert [p["name"] for p in seen["people"]] == ["Dana"]


def test_nothing_is_live_with_only_exports(client, phone):
    _sign_in(client, OWNER)
    dana = client.post("/partners", json={"name": "Dana"}).json()["id"]
    client.post(
        f"/partners/{dana}/history/export",
        json={
            "name": "c.txt",
            "data_base64": _b64(
                "01/03/2026, 09:00 - Dana: hi\n01/03/2026, 09:01 - Sam: hey\n"
            ),
            "me": "Sam",
        },
    )
    seen = client.get("/whatsapp/manage").json()
    assert seen["linked"] and not seen["live"]
    assert [p["from_phone"] for p in seen["people"]] == [False]


def test_words_left_out_delete_kept_messages_and_skip_new_ones(client, phone):
    ana = _bring_in_ana(client)
    saved = client.put(
        "/whatsapp/manage/words", json={"words": ["  MOVE ", "move", "coffee"]}
    )
    assert saved.status_code == 200, saved.text
    assert saved.json() == {"words": ["move", "coffee"], "removed": 2}

    from core import chat_store

    texts = [m["text"] for m in client.portal.call(chat_store.messages_for, ana)]
    assert texts == ["[photo]"]
    assert client.get("/whatsapp/manage").json()["people"][0]["messages"] == 1

    # Syncing again doesn't bring them back, and new ones with the words stay out.
    phone.messages["447700900001@c.us"].append(
        ChatMessage("m4", False, "2026-03-04T08:00:00+00:00", "When's the move?")
    )
    phone.messages["447700900001@c.us"].append(
        ChatMessage("m5", False, "2026-03-04T08:01:00+00:00", "See you Friday")
    )
    client.post(f"/partners/{ana}/history/sync")
    _settle(client)
    texts = [m["text"] for m in client.portal.call(chat_store.messages_for, ana)]
    assert texts == ["[photo]", "See you Friday"]

    # The words are kept encrypted, like the messages.
    async def raw():
        from core import database

        cursor = await database.get_db().execute("SELECT words FROM chat_filters")
        return [bytes(r[0]) for r in await cursor.fetchall()]

    (stored,) = client.portal.call(raw)
    assert b"coffee" not in stored

    # Clearing the list keeps what's left; it can't bring deleted ones back.
    cleared = client.put("/whatsapp/manage/words", json={"words": []})
    assert cleared.json() == {"words": [], "removed": 0}
    assert client.portal.call(raw) == []


def test_words_must_be_real_words(client, phone):
    _sign_in(client, OWNER)
    assert (
        client.put("/whatsapp/manage/words", json={"words": ["a"]}).status_code == 400
    )
    assert (
        client.put("/whatsapp/manage/words", json={"words": ["x" * 41]}).status_code
        == 400
    )
    too_many = [f"word{i}" for i in range(31)]
    assert (
        client.put("/whatsapp/manage/words", json={"words": too_many}).status_code
        == 422
    )


def test_forget_a_chat_keeps_the_person(client, phone):
    ana = _bring_in_ana(client)
    other = _another_browser(client)
    assert other.delete(f"/partners/{ana}/history").status_code == 404
    assert _rows(client, "chat_messages", ana) == 3

    assert client.delete(f"/partners/{ana}/history").status_code == 204
    assert _rows(client, "chat_messages", ana) == 0
    assert _rows(client, "chat_imports", ana) == 0
    assert client.get("/whatsapp/manage").json()["people"] == []
    names = [p["name"] for p in client.get("/partners").json()["partners"]]
    assert names == ["Ana"]


def test_deleting_the_account_deletes_its_words(client, phone):
    _bring_in_ana(client)
    client.put("/whatsapp/manage/words", json={"words": ["coffee"]})
    assert client.delete("/auth/me").status_code == 204

    async def count():
        from core import database

        cursor = await database.get_db().execute("SELECT COUNT(*) FROM chat_filters")
        return (await cursor.fetchone())[0]

    assert client.portal.call(count) == 0


def test_a_message_kept_twice_counts_once_when_left_out(client, phone):
    ana = _bring_in_ana(client)
    # The export holds the phone's "Morning! Coffee later?" too.
    sent = client.post(
        f"/partners/{ana}/history/export",
        json={
            "name": "c.txt",
            "data_base64": _b64("01/03/2026, 09:00 - Kris: Morning! Coffee later?\n"),
            "me": "Kris",
        },
    )
    assert sent.json()["added"] == 0
    assert _rows(client, "chat_messages", ana) == 4
    saved = client.put("/whatsapp/manage/words", json={"words": ["coffee"]})
    assert saved.json()["removed"] == 1
    assert _rows(client, "chat_messages", ana) == 2


def test_a_word_matches_at_the_start_of_a_word_never_inside_one():
    from core.chat_store import _left_out

    assert _left_out("Can we talk about the loans?", ["loan"])
    assert _left_out("LOAN due", ["loan"])
    assert _left_out("(loan)", ["loan"])
    # Two letters can't take out every message that has them inside a word.
    assert not _left_out("I think this is which way", ["hi"])
    assert _left_out("Hi there", ["hi"])
    assert not _left_out("a+b", ["b+"])
