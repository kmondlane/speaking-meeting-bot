"""For today: a message about today goes first on Home while there's still
time to answer it (core/coming_up.py _for_today, core/moments.py today_ends).

Names and messages are made up."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

from datetime import datetime, timedelta, timezone

import pytest
import pytz

from core import chat_analysis, chat_reactions, chat_store, moments
from core.whatsapp_gateway import ChatMessage, Reaction
from tests.test_chat_analysis import _ready
from tests.test_coming_up import _ana, _items, reader  # noqa: F401  (fixtures)
from tests.test_diadi_flow import client  # noqa: F401
from tests.test_whatsapp_import import phone  # noqa: F401

NOW = datetime.now(timezone.utc).replace(second=0, microsecond=0)


def _zone_at_five_pm() -> str:
    """A zone where it is 5 PM now, so "tonight" is three hours off."""
    hours = (17 - NOW.hour) % 24
    if hours > 14:
        hours -= 24
    if hours == 0:
        return "Etc/GMT"
    # Etc/GMT names count the other way: Etc/GMT-5 is five hours ahead.
    return f"Etc/GMT{'-' if hours > 0 else '+'}{abs(hours)}"


ZONE = _zone_at_five_pm()
LOCAL = pytz.timezone(ZONE)


def _local(days: int, hour: int, minute: int = 0) -> str:
    """`days` from today, at that time on the reader's clock, in UTC."""
    today = NOW.astimezone(LOCAL).date()
    at = LOCAL.localize(datetime.combine(today + timedelta(days=days), datetime.min.time()))
    return (at + timedelta(hours=hour, minutes=minute)).astimezone(timezone.utc).isoformat()


def _next_day_replier(*last: ChatMessage) -> list[ChatMessage]:
    """Eleven days of Ana writing at 6 PM and the owner answering the next
    evening, then `last`."""
    out = []
    for n, day in enumerate(range(-12, -1)):
        out.append(ChatMessage(f"b{n}", False, _local(day, 18), f"How was the climb {n}?"))
        out.append(ChatMessage(f"o{n}", True, _local(day + 1, 19), f"Sorry, busy day {n}!"))
    return [*out, *last]


INVITE = ChatMessage(
    "invite", False, (NOW - timedelta(minutes=1)).isoformat(),
    "Having a few people round tonight at 8, can you come?",
)


@pytest.fixture
def in_zone(client):
    client.headers["X-Diadi-Time-Zone"] = ZONE
    yield client
    client.headers.pop("X-Diadi-Time-Zone", None)


def _today(client):
    return [i for i in _items(client, "open_thread") if i.get("today")]


def _save(client, partner_id, *messages):
    client.portal.call(chat_store.save_messages, partner_id, list(messages))


# --- The moment ---------------------------------------------------------------


def test_today_ends_with_the_readers_own_day():
    moments.set_zone("America/New_York")
    try:
        five = datetime(2026, 12, 24, 22, 0, tzinfo=timezone.utc)  # 5 PM there
        text = "Party at mine tonight at 8, you in?"
        end = moments.today_ends(text, five, five + timedelta(minutes=1))
        assert end == datetime(2026, 12, 25, 5, 0, tzinfo=timezone.utc)  # midnight there
        assert moments.today_ends(text, five, end) is None  # over
        # "Tomorrow" said yesterday is today; "tonight" said yesterday is gone.
        yesterday = five - timedelta(days=1)
        assert moments.today_ends("Quiz tomorrow?", yesterday, five) == end
        assert moments.today_ends(text, yesterday, five) is None
        assert moments.today_ends("How was the climb?", five, five) is None
    finally:
        moments.set_zone(None)


# --- On the list ----------------------------------------------------------------


def test_a_5pm_invite_for_8pm_from_someone_you_answer_the_next_day_shows_at_once(
    in_zone, phone, reader
):
    # Waiting your usual day would put it after the party.
    _ana(in_zone, phone, _next_day_replier(INVITE))
    (item,) = _today(in_zone)
    assert item["kind"] == "message" and item["id"] == "message:invite"
    assert item["title"] == "Having a few people round tonight at 8, can you come?"
    assert item["partner_name"] == "Ana"
    end = LOCAL.localize(
        datetime.combine(NOW.astimezone(LOCAL).date() + timedelta(days=1), datetime.min.time())
    )
    assert datetime.fromisoformat(item["ends_at"]) == end
    # Once, not again as an ordinary unanswered message.
    assert len(_items(in_zone, "open_thread")) == 1


def test_it_shows_without_a_time_zone_too(client, phone, reader):
    _ana(client, phone, _next_day_replier(INVITE))
    assert len(_today(client)) == 1


def test_a_later_message_of_theirs_does_not_hide_it(in_zone, phone, reader):
    ana = _ana(in_zone, phone, _next_day_replier(INVITE))
    _save(in_zone, ana, ChatMessage("ok", False, NOW.isoformat(), "👍"))
    _save(in_zone, ana, ChatMessage("more", False, NOW.isoformat(), "Bring a jumper, it's cold"))
    (item,) = _today(in_zone)
    assert item["id"] == "message:invite"


def test_it_goes_once_you_answer(in_zone, phone, reader):
    ana = _ana(in_zone, phone, _next_day_replier(INVITE))
    assert _today(in_zone)
    _save(in_zone, ana, ChatMessage("yes", True, NOW.isoformat(), "Yes! See you at 8"))
    assert _today(in_zone) == []


def test_a_reaction_to_it_is_an_answer(in_zone, phone, reader):
    ana = _ana(in_zone, phone, _next_day_replier(INVITE))
    reaction = Reaction("invite", True, "\u2764\ufe0f", NOW.isoformat())
    in_zone.portal.call(chat_reactions.save, ana, [reaction])
    assert _today(in_zone) == []


def test_tomorrow_said_yesterday_is_for_today(in_zone, phone, reader):
    quiz = ChatMessage("quiz", False, _local(-1, 21), "Are you coming to the quiz tomorrow?")
    _ana(in_zone, phone, _next_day_replier(quiz))
    (item,) = _today(in_zone)
    assert item["id"] == "message:quiz"


def test_tonight_said_yesterday_is_over(in_zone, phone, reader):
    old = ChatMessage("old", False, _local(-1, 21), "Drinks tonight, can you come?")
    _ana(in_zone, phone, _next_day_replier(old))
    assert _today(in_zone) == []


def test_only_what_asks_something_of_you_jumps_the_queue(in_zone, phone, reader):
    tired = ChatMessage("tired", False, (NOW - timedelta(minutes=1)).isoformat(),
                        "So tired today")
    _ana(in_zone, phone, _next_day_replier(tired))
    assert _today(in_zone) == []


def test_health_stays_off_the_list_but_the_day_is_still_said(in_zone, phone, reader):
    ask = ChatMessage("ask", False, (NOW - timedelta(minutes=1)).isoformat(),
                      "Can you drive me to the hospital tonight?")
    _ana(in_zone, phone, _next_day_replier(ask))
    (item,) = _today(in_zone)
    assert item["title"] is None


def test_muted_means_nothing_for_today_either(in_zone, phone, reader):
    ana = _ana(in_zone, phone, _next_day_replier(INVITE))
    in_zone.put(f"/partners/{ana}/suggestions/muted", json={"muted": True})
    assert _items(in_zone, "open_thread") == []


def test_nothing_for_today_when_someone_may_be_at_risk(in_zone, phone, reader):
    reader.extra = {"safety": True}
    _ana(in_zone, phone, _next_day_replier(INVITE))
    # Only that they need a look, with none of their words.
    assert [(i["type"], i["title"]) for i in _items(in_zone)] == [("safety", None)]


@pytest.mark.parametrize(
    "text",
    [
        "Had lunch with Sam today",
        "I'm coming home late tonight",
        "Got invited to a party tonight",
        "Dinner was lovely tonight",
    ],
)
def test_news_about_today_that_asks_nothing_of_you_does_not_go_first(
    in_zone, phone, reader, text
):
    news = ChatMessage("news", False, (NOW - timedelta(minutes=1)).isoformat(), text)
    _ana(in_zone, phone, _next_day_replier(news))
    assert _today(in_zone) == []


def test_nothing_goes_first_before_the_read_has_looked_at_it(
    in_zone, phone, reader, monkeypatch
):
    # The invitation arrives after the last read: nobody has looked at it for
    # signs that someone is at risk yet, so it waits for the next read.
    ana = _ana(in_zone, phone, _next_day_replier())
    _save(in_zone, ana, INVITE)
    assert _today(in_zone) == []
    monkeypatch.setattr(chat_analysis, "REREAD_SECONDS", 0)
    _ready(in_zone, ana)
    (item,) = _today(in_zone)
    assert item["id"] == "message:invite"


def test_without_a_zone_today_lasts_until_it_has_ended_everywhere():
    moments.set_zone(None)
    # 23:00 UTC on the 24th: evening of the 24th in New York, morning of the
    # 25th in Auckland.
    said = datetime(2026, 12, 24, 23, 0, tzinfo=timezone.utc)
    text = "Drinks tonight, can you come?"
    end = moments.today_ends(text, said, said + timedelta(hours=2))
    # The latest place where both times fall on one day is UTC+1: said just
    # after midnight on the 25th there, so it lasts until that day ends.
    assert end == datetime(2026, 12, 25, 23, 0, tzinfo=timezone.utc)
    for zone in ("America/New_York", "Europe/London", "Pacific/Auckland"):
        moments.set_zone(zone)
        try:
            own = moments.today_ends(text, said, said + timedelta(hours=2))
            assert own is None or own <= end
        finally:
            moments.set_zone(None)
    # Two days on it is today nowhere.
    assert moments.today_ends(text, said, said + timedelta(days=2)) is None
