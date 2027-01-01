"""A suggested message stops showing once its moment is over, and shows the
conversation it comes from, both sides (core/moments.py, core/chat_analysis.py,
core/message_drafts.py). Every name and message here is made up."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

from datetime import date, datetime, timezone

import pytest

from core import chat_analysis, moments
from core.whatsapp_gateway import ChatMessage
from tests.test_chat_analysis import _ready
from tests.test_diadi_flow import client  # noqa: F401  (fixture)
from tests.test_message_drafts import ANA, _ana, model, writer  # noqa: F401
from tests.test_whatsapp_import import phone  # noqa: F401

# Ana asks on Tuesday evening, 22 December, whether the reader is coming to
# the games night she is hosting that night.
HOSTING = [
    ChatMessage("g1", True, "2026-12-14T10:00:00+00:00", "Did the parcel come?"),
    ChatMessage("g2", False, "2026-12-14T10:10:00+00:00", "Yes, thank you so much"),
    ChatMessage("g3", True, "2026-12-18T09:00:00+00:00", "Busy week here, talk soon"),
    ChatMessage("g4", False, "2026-12-18T09:30:00+00:00", "Same! Hope it calms down"),
    ChatMessage("g5", True, "2026-12-21T17:00:00+00:00", "Finally on holiday"),
    ChatMessage(
        "g6", False, "2026-12-22T17:00:00+00:00", "I'm hosting a games night tonight, come by!"
    ),
]
EVENING = datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc)
TWO_DAYS_ON = datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)

WHAT_TIME = {
    "kind": "reply",
    "reason": "Ana asked on Tuesday if you are coming to her games night.",
    "draft": "Sounds fun! What time?",
    "goal": None,
}
LATE = {
    "kind": "reply",
    "reason": "Ana asked on Tuesday if you are coming to her games night.",
    "draft": "Sorry I missed your games night, how did it go?",
    "goal": None,
}


def _clock(monkeypatch, at: datetime) -> None:
    monkeypatch.setattr(moments, "now", lambda: at)


def _answering(model, draft: dict) -> None:
    """The read suggests `draft`, citing Ana's last message."""
    model.suggest = lambda ids: [{**draft, "cites": ids[-1:]}]


# ---------------------------------------------------------------------------
# The rules on their own
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text,said,day",
    [
        ("I'm hosting tonight", date(2026, 12, 22), date(2026, 12, 22)),
        ("Free this evening?", date(2026, 12, 22), date(2026, 12, 22)),
        ("See you tomorrow", date(2026, 12, 22), date(2026, 12, 23)),
        ("Lunch this weekend?", date(2026, 12, 22), date(2026, 12, 27)),
        ("Are we on for Friday?", date(2026, 12, 22), date(2026, 12, 25)),
        ("How about next Friday?", date(2026, 12, 22), date(2027, 1, 1)),
        ("Vienes esta noche?", date(2026, 12, 22), date(2026, 12, 22)),
        ("¿Mañana por la mañana?", date(2026, 12, 22), date(2026, 12, 23)),
        ("Nos vemos esta mañana", date(2026, 12, 22), date(2026, 12, 22)),
        ("Hast du heute Morgen Zeit?", date(2026, 12, 22), date(2026, 12, 22)),
        ("Kommst du morgen?", date(2026, 12, 22), date(2026, 12, 23)),
        ("Guten Morgen, wie geht's?", date(2026, 12, 22), None),
        ("Llego por la mañana", date(2026, 12, 22), None),
        ("That was fun last Friday", date(2026, 12, 22), None),
        ("Any Thursday works for me", date(2026, 12, 22), None),
        ("Lovely to see you", date(2026, 12, 22), None),
    ],
)
def test_time_words_give_the_last_day_they_point_at(text, said, day):
    assert moments.last_day(text, said) == day


def test_without_the_reader_s_zone_a_day_ends_once_it_has_ended_everywhere():
    moments.set_zone(None)
    said = datetime(2026, 12, 22, 17, 0, tzinfo=timezone.utc)
    # Ended everywhere: at UTC+7 it was midnight, the 23rd just begun, and
    # that day ends 24 hours later.
    assert moments.ends("tonight", said) == datetime(2026, 12, 23, 17, 0, tzinfo=timezone.utc)
    # Said in a European morning: never over before that evening has ended
    # there (the day said at UTC-12 would end it at 12:00 UTC).
    morning = datetime(2026, 12, 24, 11, 0, tzinfo=timezone.utc)
    end = moments.ends("tonight", morning)
    assert end == datetime(2026, 12, 25, 11, 0, tzinfo=timezone.utc)
    for zone in ("Europe/London", "Pacific/Auckland", "America/Los_Angeles", "Pacific/Kiritimati"):
        moments.set_zone(zone)
        assert moments.ends("tonight", morning) <= end
    moments.set_zone(None)
    moments.set_zone("Europe/London")
    try:
        assert moments.ends("tonight", said) == datetime(2026, 12, 23, 0, 0, tzinfo=timezone.utc)
        moments.set_zone("Pacific/Auckland")
        # 06:00 on the 23rd there: "tonight" is the 23rd, over at its midnight.
        assert moments.ends("tonight", said) == datetime(2026, 12, 23, 11, 0, tzinfo=timezone.utc)
        moments.set_zone("Not/AZone")
        assert moments.reader_zone() is None
    finally:
        moments.set_zone(None)


def test_a_draft_written_after_the_moment_may_answer_it_but_not_as_if_ahead():
    cited = [{"text": "Games night tonight, come!", "sent_at": "2026-12-22T17:00:00+00:00"}]
    made = TWO_DAYS_ON

    def over(draft, kind="reply"):
        return moments.over_at(draft=draft, made_at=made, cited=cited, kind=kind)

    assert over("Sorry I missed it, how did it go?") is None
    assert over("Sounds fun! What time?") == made
    assert over("Count me in, see you there!") == made
    # Its own "tonight" is today's night, and ends with it.
    assert over("Free tonight instead?") == moments.ends("tonight", made)
    # Picking it up again for a new day is fine.
    assert over("Shall we do it Friday instead?") > made
    # A thank-you looks back: the evening being over doesn't end it.
    assert over("Thanks for having us round", kind="thanks") is None


def test_the_model_s_last_day_counts_and_the_earliest_end_wins():
    moments.set_zone("Europe/London")
    try:
        at = moments.over_at(
            draft="Are you still up for the walk?",
            made_at=EVENING,
            cited=[{"text": "Walk tomorrow?", "sent_at": "2026-12-22T17:00:00+00:00"}],
            until="2026-12-22",
        )
        assert at == datetime(2026, 12, 23, 0, 0, tzinfo=timezone.utc)
    finally:
        moments.set_zone(None)


def test_the_stretch_is_both_sides_around_what_is_cited():
    messages = [{"message_id": f"x{n}"} for n in range(30)]
    assert chat_analysis.around(["x10"], messages) == ["x8", "x9", "x10", "x11", "x12"]
    assert chat_analysis.around(["x0"], messages) == ["x0", "x1", "x2"]
    assert chat_analysis.around(["gone"], messages) == []
    far = chat_analysis.around(["x1", "x10", "x20", "x29"], messages)
    # At most MAX_AROUND, those nearest the latest cited message kept.
    assert len(far) == chat_analysis.MAX_AROUND and far[-1] == "x29" and "x1" not in far


# ---------------------------------------------------------------------------
# A time-bound message, read days later
# ---------------------------------------------------------------------------


def test_a_reply_to_tonight_is_gone_two_days_later_and_a_fitting_one_follows(
    client, phone, model, monkeypatch
):
    phone.messages[ANA] = list(HOSTING)
    _clock(monkeypatch, EVENING)
    _answering(model, WHAT_TIME)
    ana = _ana(client)
    body = _ready(client, ana)
    (shown,) = body["suggestions"]
    assert shown["draft"] == "Sounds fun! What time?"

    # Two days on, the chat quiet: the same read no longer offers it, on the
    # person's page, in the list of people or as Coming up's reply.
    monkeypatch.setattr(chat_analysis, "REREAD_SECONDS", 3 * 24 * 3600)
    _clock(monkeypatch, TWO_DAYS_ON)
    calls = len(model.calls)
    body = client.get(f"/partners/{ana}/analysis").json()
    assert body["suggestions"] == []
    (glance,) = client.get("/chats/glances").json()["people"]
    assert glance.get("suggestion") is None
    read = client.portal.call(chat_analysis.for_coming_up, ana)
    assert read["reply_id"] is None
    # Read again only as often as any read.
    assert len(model.calls) == calls

    # Once a read may be made, the quiet chat is read again, and what it
    # suggests now fits the day.
    monkeypatch.setattr(chat_analysis, "REREAD_SECONDS", 0)
    _answering(model, LATE)
    client.get(f"/partners/{ana}/analysis")
    body = _ready(client, ana)
    assert len(model.calls) == calls + 1
    asked = model.calls[-1]["messages"][1]["content"]
    assert "Today is Thu 2026-12-24" in asked
    assert "Tue 2026-12-22 17:00] Ana: I'm hosting a games night tonight" in asked
    assert "never answer it as if it were still ahead" in asked
    (shown,) = body["suggestions"]
    assert shown["draft"] == "Sorry I missed your games night, how did it go?"
    read = client.portal.call(chat_analysis.for_coming_up, ana)
    assert read["reply_id"] == shown["id"]


def test_a_read_made_late_keeps_no_draft_that_treats_the_evening_as_ahead(
    client, phone, model, monkeypatch
):
    phone.messages[ANA] = list(HOSTING)
    _clock(monkeypatch, TWO_DAYS_ON)
    _answering(model, WHAT_TIME)
    ana = _ana(client)
    body = _ready(client, ana)
    assert body["suggestions"] == []
    # Nothing is put away later, so nothing asks for another read.
    calls = len(model.calls)
    monkeypatch.setattr(chat_analysis, "REREAD_SECONDS", 0)
    client.get(f"/partners/{ana}/analysis")
    assert _ready(client, ana) and len(model.calls) == calls


@pytest.mark.parametrize("why", ["wrong", "not_diadis_business"])
def test_a_suggestion_turned_down_never_asks_for_another_read(
    client, phone, model, monkeypatch, why
):
    # "not_diadis_business" mutes suggestions for this person too.
    phone.messages[ANA] = list(HOSTING)
    _clock(monkeypatch, EVENING)
    _answering(model, WHAT_TIME)
    ana = _ana(client)
    (shown,) = _ready(client, ana)["suggestions"]
    client.post(
        f"/partners/{ana}/suggestions/{shown['id']}/mark",
        json={"action": "dismissed", "why": why, "kind": "reply"},
    )
    calls = len(model.calls)
    monkeypatch.setattr(chat_analysis, "REREAD_SECONDS", 0)
    _clock(monkeypatch, TWO_DAYS_ON)
    client.get(f"/partners/{ana}/analysis")
    client.get("/chats/glances")
    client.portal.call(chat_analysis.for_coming_up, ana)
    _ready(client, ana)
    client.portal.call(chat_analysis.wait)
    assert len(model.calls) == calls


@pytest.mark.parametrize("until", ["9999-12-31", "0001-01-01"])
def test_a_last_day_off_the_calendar_doesn_t_fail_the_read(
    client, phone, model, monkeypatch, until
):
    phone.messages[ANA] = list(HOSTING)
    _clock(monkeypatch, EVENING)
    _answering(model, {**WHAT_TIME, "until": until})
    (shown,) = _ready(client, _ana(client))["suggestions"]
    assert shown["draft"] == "Sounds fun! What time?"


def test_today_is_the_reader_s_own_day(client, phone, model, monkeypatch):
    # 13:30 UTC on the 24th is still the 24th in London, but already
    # Christmas morning in Auckland.
    late = datetime(2026, 12, 24, 13, 30, tzinfo=timezone.utc)
    phone.messages[ANA] = list(HOSTING)
    _clock(monkeypatch, late)
    _answering(model, LATE)
    client.headers["X-Diadi-Time-Zone"] = "Pacific/Auckland"
    try:
        ana = _ana(client)
        _ready(client, ana)
    finally:
        del client.headers["X-Diadi-Time-Zone"]
    asked = model.calls[-1]["messages"][1]["content"]
    # 02:30 on Christmas Day in Auckland; Ana wrote at 06:00 on the 23rd there.
    assert "Today is Fri 2026-12-25 where the reader lives (Pacific/Auckland)." in asked
    assert "times in Pacific/Auckland" in asked
    assert "Wed 2026-12-23 06:00] Ana: I'm hosting" in asked


def test_a_suggestion_opens_onto_the_conversation_both_sides(client, phone, model, monkeypatch):
    chat = list(HOSTING)
    # A message of the reader's just before, that touches on health: it is
    # shown as theirs, without its words.
    chat.insert(5, ChatMessage("g5b", True, "2026-12-22T09:00:00+00:00", "Back from the dentist"))
    phone.messages[ANA] = chat
    _clock(monkeypatch, EVENING)
    _answering(model, WHAT_TIME)
    ana = _ana(client)
    body = _ready(client, ana)
    (shown,) = body["suggestions"]
    assert shown["cites"] == ["g6"]
    assert shown["around"] == ["g5", "g5b", "g6"]
    quotes = body["quotes"]
    assert quotes["g5"] == {
        "from_me": True,
        "sent_at": "2026-12-21T17:00:00+00:00",
        "text": "Finally on holiday",
    }
    assert quotes["g5b"]["from_me"] is True and quotes["g5b"]["text"] is None
    assert quotes["g6"]["text"] == "I'm hosting a games night tonight, come by!"


def test_ideas_on_write_leave_out_an_evening_gone_by(client, phone, model, writer, monkeypatch):
    phone.messages[ANA] = list(HOSTING)
    _clock(monkeypatch, EVENING)
    _answering(model, LATE)
    ana = _ana(client)
    _ready(client, ana)
    _clock(monkeypatch, TWO_DAYS_ON)
    writer.answer = {
        "ideas": [
            {
                "kind": "reply",
                "title": "Ana's games night",
                "opener": "Sounds fun, what time does it start?",
                "why": "Ana invited you to her games night.",
                "uses": ["m6"],
            },
            {
                "kind": "reply",
                "title": "Ana's games night",
                "opener": "Sorry I missed the games night! Did it go well?",
                "why": "Ana invited you to her games night.",
                "uses": ["m6", "m5"],
            },
        ],
        "safety": False,
    }
    body = client.post(f"/partners/{ana}/write/ideas").json()
    assert body["status"] == "ready", body
    assert [i["opener"] for i in body["ideas"]] == [
        "Sorry I missed the games night! Did it go well?"
    ]
    (idea,) = body["ideas"]
    assert idea["around"] == ["g3", "g4", "g5", "g6"]
    assert body["quotes"]["g5"]["from_me"] is True
    asked = writer.calls[-1]["messages"][1]["content"]
    assert "Today is Thu 2026-12-24." in asked
    assert "never answer it as if it were still ahead" in writer.calls[-1]["messages"][0]["content"]


def test_a_draft_you_ask_for_isn_t_written_as_if_the_evening_were_ahead(
    client, phone, model, writer, monkeypatch
):
    phone.messages[ANA] = list(HOSTING)
    _clock(monkeypatch, EVENING)
    _answering(model, LATE)
    ana = _ana(client)
    _ready(client, ana)
    _clock(monkeypatch, TWO_DAYS_ON)
    writer.answer["drafts"] = [
        {"text": "Yes! What time?", "why": "Short", "reply_to": "m6"},
        {"text": "So sorry I missed it, was it fun?", "why": "Owns it", "reply_to": "m6"},
    ]
    body = client.post(
        f"/partners/{ana}/write/draft", json={"about": "games night", "reply_to": "g6"}
    ).json()
    assert [d["text"] for d in body["drafts"]] == ["So sorry I missed it, was it fun?"]
    assert body["drafts"][0]["around"] == ["g4", "g5", "g6"]
