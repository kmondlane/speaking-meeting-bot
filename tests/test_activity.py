"""Home's graph: messages and calls per day, across everyone (core/activity.py,
app/activity_routes.py)."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

from datetime import datetime, timedelta, timezone

import pytz

from core import activity, database, health
from core.relationship_health import HealthResult, HealthStatus, HealthTrend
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
        "INSERT INTO chat_messages (partner_id, message_id, from_me, sent_at, body, media) "
        "SELECT partner_id, 'x_' || message_id, from_me, sent_at, body, media "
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
        {"date": (NOW - timedelta(days=2)).date().isoformat(), "messages": 0, "calls": 1,
         "media": {}, "reactions": 0, "tone": None, "standing": {}}
    ]


def test_only_counts_and_statuses_leave_the_server_and_only_for_the_owner(client, phone, reader):
    _bring(client, phone, _chat(NOW - timedelta(days=2)))
    (day,) = client.get("/activity").json()["days"]
    # Words and counts: nobody's name, and nothing of what was said.
    assert set(day) == {"date", "messages", "calls", "media", "reactions", "tone", "standing"}
    assert day["tone"] is None and day["standing"] == {}
    client = _another_browser(client)
    assert _days(client) == {}


def _tones(client) -> dict:
    days = client.get("/activity", params={"tz": "UTC"}).json()["days"]
    return {d["date"]: (d["tone"], d["standing"]) for d in days}


def _two_way(days):
    """Both write every other day, up to two days ago, taking turns to start."""
    out = []
    for n in range(days):
        at = NOW - timedelta(days=2 * (days - n))
        for turn in (0, 1):
            sent = (at + timedelta(minutes=9 * turn)).isoformat()
            out.append(ChatMessage(f"d{n}{turn}", (n + turn) % 2 == 0, sent, f"Hello {n} {turn}"))
    return out


def test_a_day_has_the_status_of_that_day_not_of_today(client, phone, reader):
    # Every other day for a month. The read finds one argument, never settled,
    # on the third day from the end.
    chat = _two_way(15)
    tense_at = chat[-6].sent_at

    def found(ids):
        tense = {"text": "You argued about the plan.", "cites": [ids[-6]], "health": False}
        return {"standing": {"tense": [{**tense, "settled": False}]}}

    reader.extra = found
    _ana(client, phone, chat)
    tones = _tones(client)
    argued = tense_at[:10]
    assert len(tones) == 15
    after = {day: tone for day, (tone, _) in tones.items() if day >= argued}
    assert set(after.values()) == {"needs_care"} and len(after) == 3
    # Before it nothing was off, and the first days are too early to tell.
    before = [tone for day, (tone, _) in sorted(tones.items()) if day < argued]
    assert before == [None] * 5 + ["steady"] * 7
    assert tones[argued] == ("needs_care", {"needs_care": 1})


def test_with_the_read_switched_off_a_day_has_counts_and_no_tone(
    client, phone, reader, monkeypatch
):
    _ana(client, phone, _two_way(15))
    assert "steady" in {tone for tone, _ in _tones(client).values()}
    monkeypatch.setenv("DIADI_CHAT_ANALYSIS", "off")
    assert {tone for tone, _ in _tones(client).values()} == {None}
    assert len(_days(client)) == 15


def test_the_average_weighs_everyone_the_same_and_leans_to_care():
    assert activity.average({}) is None
    assert activity.average({"flourishing": 1}) == "flourishing"
    assert activity.average({"flourishing": 1, "strained": 1}) == "needs_care"
    assert activity.average({"flourishing": 1, "steady": 1}) == "steady"
    assert activity.average({"steady": 2, "needs_care": 1}) == "steady"
    assert activity.average({"strained": 2, "steady": 1}) == "needs_care"
    assert activity.average({"strained": 3, "needs_care": 1}) == "strained"


def test_calls_alone_give_a_day_what_they_had_shown_by_then():
    def result(status):
        return HealthResult(status, HealthTrend.STABLE, [], 2, {})

    held = [NOW - timedelta(days=d) for d in (9, 6, 3)]
    shown = [HealthStatus.TOO_EARLY, HealthStatus.STRAINED, HealthStatus.STEADY]
    person = activity.Person(health.Evidence(), held, list(zip(held, map(result, shown))))
    first = (NOW - timedelta(days=20)).date()
    assert activity.standing_by_day([person], pytz.utc, first) == {
        held[1].date(): {"strained": 1},
        held[2].date(): {"steady": 1},
    }


def test_a_person_is_only_worked_out_again_when_something_changed(monkeypatch):
    times = [(NOW - timedelta(days=d, minutes=m), m == 0) for d in range(30, 0, -1) for m in (5, 0)]
    e = health.Evidence(times=times, read=True)
    first = (NOW - timedelta(days=89)).date()
    asked = []
    as_of = health.as_of
    monkeypatch.setattr(health, "as_of", lambda e, at: asked.append(at) or as_of(e, at))
    before = activity.standing_by_day([activity.Person(e)], pytz.utc, first)
    assert len(asked) == 30 and before
    asked.clear()
    assert activity.standing_by_day([activity.Person(e)], pytz.utc, first) == before
    assert asked == []
    # An argument the read has found since: that day and those after change.
    at = times[-10][0]
    tense = health.Moment(at=at, cites=["m"], from_you=True)
    after = activity.standing_by_day(
        [activity.Person(health.Evidence(times=times, read=True, tense=[tense]))], pytz.utc, first
    )
    assert asked and after[at.date()] != before[at.date()]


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
        "INSERT INTO chat_messages (partner_id, message_id, from_me, sent_at, body, media) "
        "SELECT partner_id, 'new', 1, ?, body, media "
        "FROM chat_messages WHERE partner_id = ?",
        (NOW - timedelta(hours=30)).isoformat(),
        ana,
    )
    assert mark() != called
