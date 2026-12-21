"""Emoji reactions in kept chats (core/chat_reactions.py): who, which emoji,
to which message, when. Everyone here is made up."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

import pytest

from core import chat_reactions, database, health
from core.health import Evidence
from core.relationship_health import HealthStatus
from core.whatsapp_gateway import ChatMessage, WhatsAppError, _message_from
from tests.test_activity import NOW, _bring
from tests.test_chat_analysis import _ready, model  # noqa: F401
from tests.test_diadi_flow import _sign_in, client  # noqa: F401  (fixtures)
from tests.test_live_sync import ANA, HMAC_KEY, OWN, live  # noqa: F401
from tests.test_whatsapp_import import phone  # noqa: F401

DAY = NOW - timedelta(days=3)
THEIRS, MINE = f"false_{ANA}_3EB0THEIRS", f"true_{ANA}_3EB0MINE"


def _messages():
    return [
        ChatMessage(MINE, True, DAY.isoformat(), "Dinner on Friday?"),
        ChatMessage(THEIRS, False, (DAY + timedelta(minutes=5)).isoformat(), "Shall I bring dessert?"),
    ]


@pytest.fixture
def ana(client, phone, model, live):
    return _bring(client, phone, _messages())


def _react(client, target, emoji, from_me=False, at=None, signed=True, status=200, **changes):
    """The event WAHA's GOWS engine sends for a reaction. It names the message
    from the reacting person's side, so the start of its id can differ."""
    at = at or DAY + timedelta(minutes=10)
    ms = int(at.timestamp() * 1000)
    bare = target.split("_")[-1]
    payload = {
        "id": f"{str(from_me).lower()}_{ANA}_R{ms}",
        "timestamp": ms // 1000,
        "from": ANA,
        "fromMe": from_me,
        "to": None,
        "reaction": {"text": emoji, "messageId": f"true_{ANA}_{bare}"},
        "_data": {"Message": {"reactionMessage": {"senderTimestampMS": ms}}},
        **changes.pop("payload", {}),
    }
    event = {
        "event": "message.reaction",
        "session": "default",
        "me": {"id": OWN},
        "payload": payload,
        "engine": "GOWS",
        **changes,
    }
    body = json.dumps(event).encode()
    key = HMAC_KEY if signed else "someone else's"
    answer = client.post(
        "/whatsapp/webhook",
        content=body,
        headers={
            "content-type": "application/json",
            "x-webhook-hmac": hmac.new(key.encode(), body, hashlib.sha512).hexdigest(),
            "x-webhook-hmac-algorithm": "sha512",
        },
    )
    assert answer.status_code == status, answer.text
    return answer.json().get("outcome")


def _kept(client, partner_id):
    async def go():
        ids = [MINE, THEIRS]
        return await chat_reactions.for_messages(partner_id, ids)

    return [(r["message_id"], r["from_me"], r["emoji"]) for r in client.portal.call(go)]


def _rows(client):
    async def go():
        cursor = await database.get_db().execute(
            "SELECT target_id, from_me, at, emoji FROM chat_reactions ORDER BY at"
        )
        return [tuple(r) for r in await cursor.fetchall()]

    return client.portal.call(go)


def test_who_reacted_with_what_to_which_message_and_when(client, ana):
    assert _react(client, MINE, "\U0001f602") == "reaction kept"
    at = DAY + timedelta(minutes=12)
    assert _react(client, THEIRS, "\U0001f44d", from_me=True, at=at) == "reaction kept"
    assert _kept(client, ana) == [(MINE, False, "\U0001f602"), (THEIRS, True, "\U0001f44d")]
    rows = _rows(client)
    assert datetime.fromisoformat(rows[1][2]) == at
    # Kept encrypted, as messages are.
    assert "\U0001f602".encode() not in bytes(rows[0][3])


def test_a_changed_reaction_replaces_and_one_taken_back_goes(client, ana):
    at = DAY + timedelta(minutes=10)
    _react(client, MINE, "\U0001f602", at=at)
    _react(client, MINE, "\u2764\ufe0f", at=at + timedelta(milliseconds=300))
    assert _kept(client, ana) == [(MINE, False, "\u2764\ufe0f")]
    gone = at + timedelta(seconds=5)
    assert _react(client, MINE, "", at=gone) == "reaction taken back"
    assert _kept(client, ana) == []
    # An older one arriving late, or sent again, doesn't bring it back.
    _react(client, MINE, "\U0001f602", at=at)
    assert _kept(client, ana) == []
    shared = client.get(f"/partners/{ana}/history/shared").json()
    assert shared["from_them"]["reactions"] == 0 and shared["days"] == []


def test_the_same_event_twice_is_one_reaction(client, ana):
    for _ in range(2):
        _react(client, MINE, "\U0001f602")
    assert len(_rows(client)) == 1


def test_only_reactions_in_kept_chats_are_kept(client, ana, monkeypatch):
    other = {"from": "447700900099@c.us"}
    assert _react(client, MINE, "\U0001f602", payload=other) == "not a kept chat"
    group = {"from": "120363000000000001@g.us"}
    assert _react(client, MINE, "\U0001f602", payload=group) == "not a kept chat"
    assert _react(client, MINE, "\U0001f602", session="another") == "other session"
    assert _react(client, MINE, "\U0001f602", payload={"reaction": None}) == "nothing to keep"
    _react(client, MINE, "\U0001f602", signed=False, status=401)
    monkeypatch.setenv("DIADI_LIVE_SYNC", "off")
    assert _react(client, MINE, "\U0001f602") == "off"
    assert _rows(client) == []


def test_a_hidden_whatsapp_id_finds_the_chat(client, phone, ana):
    phone.lids["99887766"] = "447700900001"
    outcome = _react(client, MINE, "\U0001f602", payload={"from": "99887766@lid"})
    assert outcome == "reaction kept"
    assert _kept(client, ana) == [(MINE, False, "\U0001f602")]


def test_one_that_couldnt_be_kept_is_asked_for_again(client, ana, monkeypatch):
    async def fails(*_, **__):
        raise WhatsAppError("down")

    monkeypatch.setattr(chat_reactions, "save", fails)
    _react(client, MINE, "\U0001f602", status=500)


def test_a_reaction_to_a_message_that_isnt_kept_counts_nowhere(client, ana):
    _react(client, f"false_{ANA}_3EB0UNKNOWN", "\U0001f602")
    assert client.get(f"/partners/{ana}/history/shared").json()["days"] == []
    assert [d["reactions"] for d in client.get("/activity").json()["days"]] == [0]
    # And goes with a message left out by a word.
    _react(client, THEIRS, "\U0001f44d", from_me=True)
    client.put("/whatsapp/manage/words", json={"words": ["dessert"]})
    assert [r[0] for r in _rows(client)] == ["3EB0UNKNOWN"]


def test_forgetting_the_chat_forgets_its_reactions(client, ana):
    from core import chat_store

    _react(client, MINE, "\U0001f602")
    client.portal.call(chat_store.purge, ana)
    assert _rows(client) == []
    assert _react(client, MINE, "\U0001f602") == "not a kept chat"


def _from_history(reactions, message_id="3EB0MINE"):
    return _message_from(
        {
            "id": f"true_{ANA}_{message_id}",
            "timestamp": int(DAY.timestamp()),
            "fromMe": True,
            "body": "Dinner on Friday?",
            "hasMedia": False,
            "_data": {"SourceWebMsg": {"key": {"ID": message_id}, "reactions": reactions}},
        }
    )


def test_the_phones_history_brings_the_reactions_it_had(client, phone, model, live):
    ms = int((DAY + timedelta(minutes=3)).timestamp() * 1000)
    message = _from_history(
        [
            {"key": {"fromMe": False, "ID": "R1"}, "text": "\U0001f602", "senderTimestampMS": ms},
            {"key": {"fromMe": True, "ID": "R2"}, "text": "\U0001f44d", "senderTimestampMS": str(ms)},
            # Can't say who, or when: not guessed.
            {"key": {"fromMe": True, "ID": "3EB0MINE"}, "text": "\U0001f525", "senderTimestampMS": ms},
            {"key": {"fromMe": False, "ID": "R3"}, "text": "\U0001f525"},
            "nonsense",
        ]
    )
    assert [(r.from_me, r.emoji) for r in message.reactions] == [
        (False, "\U0001f602"),
        (True, "\U0001f44d"),
    ]
    ana = _bring(client, phone, [message])
    assert sorted(_kept(client, ana)) == [(MINE, False, "\U0001f602"), (MINE, True, "\U0001f44d")]
    # Taken back since: reading the same history again doesn't revive it.
    _react(client, MINE, "", at=DAY + timedelta(minutes=30))
    client.post(f"/partners/{ana}/history/sync")
    client.portal.call(_settled)
    assert _kept(client, ana) == [(MINE, True, "\U0001f44d")]


async def _settled():
    import asyncio

    from core import chat_store

    for _ in range(100):
        await asyncio.sleep(0.02)
        rows = await database.get_db().execute("SELECT partner_id FROM chat_imports")
        if not any([chat_store.import_running(r[0]) for r in await rows.fetchall()]):
            return
    raise AssertionError("still reading")


def test_they_are_counted_by_day_and_move_the_mark(client, ana):
    def mark():
        return client.get("/people/changes").json()["stamp"]

    before = mark()
    next_day = DAY + timedelta(days=1)
    _react(client, MINE, "\U0001f602", at=next_day)
    kept = mark()
    assert kept != before
    shared = client.get(f"/partners/{ana}/history/shared").json()
    assert (shared["from_them"]["reactions"], shared["from_you"]["reactions"]) == (1, 0)
    assert [d["date"] for d in shared["days"]] == [next_day.date().isoformat()]
    days = {d["date"]: d for d in client.get("/activity").json()["days"]}
    on = days[next_day.date().isoformat()]
    assert (on["messages"], on["reactions"]) == (0, 1)
    _react(client, MINE, "", at=next_day + timedelta(minutes=1))
    assert mark() != kept


def test_no_reaction_reaches_the_model(client, phone, model, live):
    ms = int((DAY + timedelta(minutes=3)).timestamp() * 1000)
    reacted = _from_history(
        [{"key": {"fromMe": False, "ID": "R1"}, "text": "\U0001f602", "senderTimestampMS": ms}]
    )
    more = [
        ChatMessage(f"n{n}", n % 2 == 0, (DAY + timedelta(hours=n)).isoformat(), f"Hello {n}")
        for n in range(1, 8)
    ]
    ana = _bring(client, phone, [reacted, *more])
    _ready(client, ana)
    assert model.calls and _kept(client, ana)
    said = "".join(m["content"] for c in model.calls for m in c["messages"])
    assert "\U0001f602" not in said


# --- What they mean for the status ---------------------------------------------

AT = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)


def _back(days, minutes=0):
    return AT - timedelta(days=days) + timedelta(minutes=minutes)


def _evidence(**changes):
    """In touch every other day for two months; the owner's last few messages
    then went unanswered."""
    times = []
    for n, back in enumerate(range(60, 12, -2)):
        times += [(_back(back), n % 2 == 0), (_back(back, 20), n % 2 != 0)]
    times += [(_back(b), True) for b in (11, 9, 8, 7, 6, 5)]
    return Evidence(name="Ana", times=times, current=True, read=True, **changes)


def test_their_reaction_ends_a_silence_and_says_nothing_of_tone():
    without = health.assess(_evidence(), AT)
    assert without.status == HealthStatus.NEEDS_CARE
    answered = health.assess(_evidence(reactions=[(_back(4), False)]), AT)
    assert answered.status == HealthStatus.STEADY
    # Your own reaction is no answer from them.
    mine = health.assess(_evidence(reactions=[(_back(4), True)]), AT)
    assert mine.status == HealthStatus.NEEDS_CARE
    # However many hearts: contact, never warmth.
    many = [(_back(4, n), False) for n in range(50)]
    assert health.assess(_evidence(reactions=many), AT).signs["tone"] == answered.signs["tone"]


def test_your_reaction_answers_their_last_message_and_a_sticker_asks_nothing():
    last = {"message_id": "m9", "text": "Shall I bring dessert?", "media": None}
    assert health.asks_for_answer(last)
    assert health.answered_by_reaction(last, [{"message_id": "m9", "from_me": True}])
    assert not health.answered_by_reaction(last, [{"message_id": "m9", "from_me": False}])
    assert not health.answered_by_reaction(last, [{"message_id": "m8", "from_me": True}])
    assert not health.asks_for_answer({**last, "text": "[attachment]", "media": "sticker"})
    assert health.asks_for_answer({**last, "text": "[attachment]", "media": "voice"})


def test_coming_up_stops_asking_once_you_reacted(client, phone, model, live):
    start = NOW - timedelta(days=20)
    talk = [
        ChatMessage(f"n{n}", n % 2 == 0, (start + timedelta(days=n)).isoformat(), f"Hello {n}")
        for n in range(16)
    ]
    talk.append(ChatMessage(THEIRS, False, DAY.isoformat(), "Shall I bring dessert?"))
    ana = _bring(client, phone, talk)
    _ready(client, ana)

    def waiting():
        items = client.get("/coming-up").json()["items"]
        return [i for i in items if "dessert" in json.dumps(i)]

    assert waiting()
    _react(client, THEIRS, "\U0001f44d", from_me=True, at=DAY + timedelta(hours=3))
    assert not waiting()
