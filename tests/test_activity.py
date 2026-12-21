"""Home's graph: messages and calls per day, across everyone (core/activity.py,
app/activity_routes.py)."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

from datetime import datetime, timedelta, timezone

import pytz

from core import activity, database
from core.whatsapp_gateway import ChatMessage
from tests.test_coming_up import ANA, _ana, reader  # noqa: F401
from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    _another_browser,
    _sign_in,
    client,
)
from tests.test_whatsapp_import import OWNER, _wait_done, phone  # noqa: F401

NOW = datetime.now(timezone.utc).replace(hour=12, minute=0, second=0, microsecond=0)


def _days(client, tz="UTC") -> dict:
    answer = client.get("/activity", params={"tz": tz})
    assert answer.status_code == 200, answer.text
    days = answer.json()["days"]
    assert days == sorted(days, key=lambda d: d["date"])
    return {d["date"]: (d["messages"], d["calls"]) for d in days}


def _chat(*moments):
    return [
        ChatMessage(f"m{n}", n % 2 == 0, at.isoformat(), f"Hello {n}")
        for n, at in enumerate(moments)
    ]


def _bring(client, phone, messages) -> str:
    """Ana's chat, brought in. A few messages are too few for Diadi to read."""
    phone.messages[ANA] = messages
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": [ANA]})
    (ana,) = _wait_done(client)
    return ana["partner_id"]


def _run(client, query, *args) -> None:
    async def go():
        db = database.get_db()
        await db.execute(query, args)
        await db.commit()

    client.portal.call(go)


def _whatsapp_call(client, partner_id, at) -> None:
    _run(
        client,
        "INSERT INTO whatsapp_calls (partner_id, call_id, at, video) VALUES (?, ?, ?, 0)",
        partner_id,
        f"c{at}",
        at.isoformat(),
    )


def test_with_no_history_there_is_nothing(client):
    assert _days(client) == {}


def test_each_day_counts_both_sides_messages_and_calls(client, phone, reader):
    two, three = NOW - timedelta(days=2), NOW - timedelta(days=3)
    ana = _bring(client, phone, _chat(three, two, two + timedelta(minutes=1)))
    _whatsapp_call(client, ana, two)
    five = NOW - timedelta(days=5)
    _whatsapp_call(client, ana, five)
    # Only days with something on them: the gaps aren't filled in.
    assert _days(client) == {
        five.date().isoformat(): (0, 1),
        three.date().isoformat(): (1, 0),
        two.date().isoformat(): (2, 1),
    }


def test_a_day_is_a_day_where_the_reader_is(client, phone, reader):
    late = (NOW - timedelta(days=4)).replace(hour=23, minute=30)
    _bring(client, phone, _chat(late))
    assert list(_days(client)) == [late.date().isoformat()]
    assert list(_days(client, "Asia/Tokyo")) == [(late.date() + timedelta(days=1)).isoformat()]
    assert client.get("/activity", params={"tz": "Nowhere/Else"}).status_code == 422


def test_a_message_from_the_phone_and_an_export_counts_once(client, phone, reader):
    at = NOW - timedelta(days=2)
    ana = _bring(client, phone, _chat(at, at + timedelta(minutes=2)))
    _run(
        client,
        "INSERT INTO chat_messages SELECT partner_id, 'x_' || message_id, from_me, sent_at, body "
        "FROM chat_messages WHERE partner_id = ?",
        ana,
    )
    assert _days(client) == {at.date().isoformat(): (2, 0)}


def test_only_the_past_90_days_are_counted_today_included(client, phone, reader):
    assert activity.DAYS == 90
    too_old, oldest = NOW - timedelta(days=90), NOW - timedelta(days=89)
    _bring(client, phone, _chat(too_old, oldest))
    assert list(_days(client)) == [oldest.date().isoformat()]


def test_someone_who_may_be_at_risk_is_left_out_with_their_calls(client, phone, reader):
    reader.extra = {"safety": True}
    ana = _ana(client, phone, _chat(*[NOW - timedelta(days=d) for d in range(9, 1, -1)]))
    _whatsapp_call(client, ana, NOW - timedelta(days=1))
    assert _days(client) == {}

    # Their calls with Diadi too; someone else's still count.
    async def both():
        held = {ana: [NOW - timedelta(days=1)], "someone else": [NOW - timedelta(days=2)]}
        return await activity.by_day([ana], held, pytz.utc)

    assert client.portal.call(both) == [
        {"date": (NOW - timedelta(days=2)).date().isoformat(), "messages": 0, "calls": 1}
    ]


def test_only_counts_leave_the_server_and_only_for_the_owner(client, phone, reader):
    _bring(client, phone, _chat(NOW - timedelta(days=2)))
    (day,) = client.get("/activity").json()["days"]
    assert set(day) == {"date", "messages", "calls"}
    client = _another_browser(client)
    assert _days(client) == {}


def test_a_new_message_or_call_moves_the_mark_that_refreshes_the_graph(client, phone, reader):
    ana = _bring(client, phone, _chat(NOW - timedelta(days=2)))

    def mark():
        return client.get("/people/changes").json()["stamp"]

    before = mark()
    _whatsapp_call(client, ana, NOW - timedelta(days=1))
    called = mark()
    assert called != before
    _run(
        client,
        "INSERT INTO chat_messages SELECT partner_id, 'new', 1, ?, body "
        "FROM chat_messages WHERE partner_id = ?",
        (NOW - timedelta(hours=30)).isoformat(),
        ana,
    )
    assert mark() != called
