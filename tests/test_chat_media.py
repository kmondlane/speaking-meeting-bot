"""Files in a chat are counted by kind, and nothing about them goes to the
model (core/chat_media.py). Everyone here is made up."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import json
from datetime import timedelta

import pytest

from core import chat_media, chat_store, database, live_sync
from core.whatsapp_gateway import ChatMessage, ChatSummary, _message_from
from tests.test_activity import NOW, _run
from tests.test_chat_analysis import _ana, _ready, model  # noqa: F401
from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    _another_browser,
    _sign_in,
    client,
)
from tests.test_live_sync import ANA, live  # noqa: F401
from tests.test_whatsapp_import import OWNER, phone  # noqa: F401


def _entry(message=None, body="", **more):
    """A message as WAHA's GOWS engine lists it: no type, only hasMedia, and
    WhatsApp's own record in _data."""
    return {
        "id": f"false_{ANA}_3EB0AA",
        "timestamp": 1741860000,
        "fromMe": False,
        "body": body,
        "hasMedia": True,
        "_data": {"Message": message or {}},
        **more,
    }


@pytest.mark.parametrize(
    "message, kind",
    [
        ({"imageMessage": {"mimetype": "image/jpeg"}}, "image"),
        ({"videoMessage": {"seconds": 3}}, "video"),
        ({"ptvMessage": {"seconds": 3}}, "video"),
        ({"audioMessage": {"PTT": True}}, "voice"),
        ({"audioMessage": {"ptt": True}}, "voice"),
        ({"audioMessage": {"seconds": 200}}, "other"),
        ({"stickerMessage": {"mimetype": "image/webp"}}, "sticker"),
        ({"documentMessage": {"fileName": "x"}}, "document"),
        (
            {"documentWithCaptionMessage": {"message": {"documentMessage": {"fileName": "x"}}}},
            "document",
        ),
        (
            {"ephemeralMessage": {"message": {"viewOnceMessageV2": {"message": {"imageMessage": {"a": 1}}}}}},
            "image",
        ),
        ({}, "other"),
        (None, "other"),
    ],
)
def test_the_kind_comes_from_whatsapps_own_record(message, kind):
    kept = _message_from(_entry(message))
    assert (kept.media, kept.text) == (kind, chat_media.WORDS[kind])


def test_a_caption_is_text_and_the_file_still_counts():
    kept = _message_from(_entry({"imageMessage": {"a": 1}}, body="Look at this view"))
    assert (kept.media, kept.text) == ("image", "Look at this view")


def test_words_are_no_file():
    entry = _entry({"conversation": "Hello"}, body="Hello", hasMedia=False)
    assert _message_from(entry).media is None


def test_words_from_an_export_and_what_the_model_gets():
    assert chat_media.kind_of_text("[voice note]") == "voice"
    assert chat_media.kind_of_text("<Media omitted>\nOur table") == "other"
    assert chat_media.kind_of_text("I love that [photo]") is None
    assert chat_media.plain("<Media omitted>\nOur table", "other") == "[attachment] Our table"
    for word in chat_media._KIND_OF_WORD:
        assert chat_media.plain(word, chat_media.kind_of_text(word)) == "[attachment]"
    # Words someone wrote are left alone, whatever they say.
    assert chat_media.plain("[photo]", None) == "[photo]"


def _files(day):
    """Each kind from both of them, the owner's a minute later."""
    out = []
    for n, kind in enumerate(chat_media.KINDS):
        at = day + timedelta(minutes=2 * n)
        out.append(ChatMessage(f"a{n}", False, at.isoformat(), chat_media.WORDS[kind], kind))
    out.append(
        ChatMessage("mine", True, (day + timedelta(hours=1)).isoformat(), "Our garden", "image")
    )
    out.append(ChatMessage("t", False, (day + timedelta(hours=2)).isoformat(), "Lovely!"))
    return out


def _shared(client, partner_id, tz="UTC"):
    answer = client.get(f"/partners/{partner_id}/history/shared", params={"tz": tz})
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_files_are_counted_per_chat_and_day_for_both_sides(client, phone, model):
    day = NOW - timedelta(days=3)
    late = (NOW - timedelta(days=5)).replace(hour=23, minute=30)
    phone.messages[ANA] = [
        *_files(day),
        ChatMessage("late", True, late.isoformat(), "[video]", "video"),
    ]
    ana = _ana(client)
    shared = _shared(client, ana)
    assert shared["from_them"] == {**dict.fromkeys(chat_media.KINDS, 1), "reactions": 0}
    mine = dict.fromkeys(chat_media.KINDS, 0)
    assert shared["from_you"] == {**mine, "image": 1, "video": 1, "reactions": 0}
    assert [d["date"] for d in shared["days"]] == [
        day.date().isoformat(),
        late.date().isoformat(),
    ]
    assert shared["days"][1]["from_you"]["video"] == 1
    # A day is a day where the reader is.
    tokyo = _shared(client, ana, "Asia/Tokyo")["days"][-1]["date"]
    assert tokyo == (late.date() + timedelta(days=1)).isoformat()
    unknown = client.get(f"/partners/{ana}/history/shared", params={"tz": "Nowhere/Else"})
    assert unknown.status_code == 422
    # Home's graph has them by kind, among the day's messages.
    days = {d["date"]: d for d in client.get("/activity").json()["days"]}
    on = days[day.date().isoformat()]
    assert on["messages"] == 8
    assert on["media"] == {**dict.fromkeys(chat_media.KINDS, 1), "image": 2}
    # Nobody else's to see.
    other = _another_browser(client)
    assert other.get(f"/partners/{ana}/history/shared").status_code in (401, 403, 404)


def test_the_model_never_learns_what_kind_of_file_it_was(client, phone, model):
    phone.messages[ANA] = _files(NOW - timedelta(days=3))
    read = _ready(client, _ana(client))
    assert model.calls
    # The owner still sees it, in the messages a point rests on.
    assert {q["text"] for q in read["quotes"].values()} >= {"[photo]", "[video]"}
    sent = json.dumps([c["messages"] for c in model.calls])
    for word in set(chat_media._KIND_OF_WORD) - {chat_media.PLAIN}:
        assert word not in sent
    said = "\n".join(c["messages"][1]["content"] for c in model.calls)
    assert "[attachment]" in said and "Our garden" in said


def test_a_file_from_the_phone_and_an_export_is_one(client, phone, model):
    at = NOW - timedelta(days=2)
    phone.messages[ANA] = [ChatMessage("p", False, at.isoformat(), "[photo]", "image")]
    ana = _ana(client)

    async def export():
        same = ChatMessage("x_1", False, at.isoformat(), "[media]", "other")
        await chat_store.save_messages(ana, [same])

    client.portal.call(export)
    shared = _shared(client, ana)
    assert (shared["from_them"]["image"], shared["from_them"]["other"]) == (1, 0)
    (day,) = client.get("/activity").json()["days"]
    assert day["messages"] == 1 and day["media"] == {"image": 1}


async def _media_of(partner_id):
    cursor = await database.get_db().execute(
        "SELECT message_id, media FROM chat_messages WHERE partner_id = ?", (partner_id,)
    )
    return dict(await cursor.fetchall())


def test_a_chat_kept_before_this_is_read_in_full_once_more(client, phone, model, live):
    at = NOW - timedelta(days=2)
    bare = ChatMessage("p", False, at.isoformat(), "[attachment]")
    phone.messages[ANA] = [bare]
    phone.chats = [ChatSummary(ANA, "Ana", at.isoformat())]
    ana = _ana(client)
    _run(client, "UPDATE chat_messages SET media = NULL WHERE partner_id = ?", ana)
    _run(client, "UPDATE chat_imports SET detailed = 0 WHERE partner_id = ?", ana)
    asked, reads = len(model.calls), len(phone.ops("chat_messages"))
    phone.messages[ANA] = [ChatMessage("p", False, at.isoformat(), "[voice message]", "voice")]
    assert client.portal.call(live_sync.sweep) == 1
    client.portal.call(live_sync.wait)
    assert client.portal.call(_media_of, ana) == {"p": "voice"}
    assert _shared(client, ana)["from_them"]["voice"] == 1
    assert client.portal.call(live_sync.sweep) == 0
    read = phone.ops("chat_messages")[reads:]
    assert [r["limit"] for r in read] == [chat_store.MESSAGES_PER_CHAT]
    assert len(model.calls) == asked


def test_an_export_kept_before_this_is_filled_in_at_the_start(client, phone, model):
    phone.messages[ANA] = []
    ana = _ana(client)

    async def older():
        at = (NOW - timedelta(days=2)).isoformat()
        await chat_store.save_messages(
            ana,
            [ChatMessage("x_1", False, at, "[sticker]"), ChatMessage("x_2", True, at, "Ha")],
        )

    client.portal.call(older)
    _run(client, "UPDATE chat_messages SET media = NULL WHERE partner_id = ?", ana)
    assert client.portal.call(chat_store.fill_media) == 2
    assert client.portal.call(_media_of, ana) == {"x_1": "sticker", "x_2": ""}
    assert client.portal.call(chat_store.fill_media) == 0


def test_leaving_out_the_word_photo_leaves_out_no_photo(client, phone, model):
    phone.messages[ANA] = _files(NOW - timedelta(days=3))
    ana = _ana(client)
    answer = client.put("/whatsapp/manage/words", json={"words": ["photo", "lovely"]})
    assert answer.status_code == 200, answer.text
    assert client.get(f"/partners/{ana}/history").json()["messages"] == 7
    assert _shared(client, ana)["from_them"]["image"] == 1
