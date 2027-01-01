"""Coming up: what needs your attention, across everyone (core/coming_up.py,
app/coming_up_routes.py)."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import json
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from core import chat_analysis, coming_up, health, live_sync
from core.whatsapp_gateway import ChatMessage
from tests.test_chat_analysis import _ready
from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    _another_browser,
    _create_talk,
    _sign_in,
    client,
)
from tests.test_whatsapp_import import OWNER, _wait_done, phone  # noqa: F401

ANA = "447700900001@c.us"
NOW = datetime.now(timezone.utc).replace(microsecond=0)


def _ago(**kwargs) -> str:
    return (NOW - timedelta(**kwargs)).isoformat()


def _chat(gaps, last_from_me=True, last_text="Talk soon then", since=None):
    """A chat with one exchange per day in touch, `gaps` days apart, the last
    one `since` ago."""
    since = since or timedelta(hours=5)
    days, at = [], NOW - since
    for gap in [0, *reversed(gaps)]:
        at -= timedelta(days=gap)
        days.append(at)
    out = []
    for n, when in enumerate(reversed(days)):
        last = n == len(days) - 1
        # On the same day, also when the tests run just after midnight: five
        # minutes earlier would make it two days in touch.
        hello = max(when - timedelta(minutes=5), when.replace(hour=0, minute=0, second=0))
        out.append(ChatMessage(f"t{n}", False, hello.isoformat(), f"Hello {n}"))
        out.append(
            ChatMessage(
                f"y{n}",
                last_from_me if last else True,
                when.isoformat(),
                last_text if last else f"Hi back {n}",
            )
        )
    return out


class Reader:
    def __init__(self):
        self.extra = {}
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **kwargs):
        ids = re.findall(r"^(m\d+) ", kwargs["messages"][1]["content"], re.MULTILINE)
        answer = {
            "insight": {"text": "You plan things together.", "cites": ids[:1]},
            "safety": False,
        }
        answer |= self.extra(ids) if callable(self.extra) else self.extra
        message = SimpleNamespace(content=json.dumps(answer))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


@pytest.fixture
def reader(monkeypatch, phone):
    fake = Reader()
    monkeypatch.setattr(chat_analysis, "client", fake)
    for name in ("DIADI_CHAT_ANALYSIS", "DIADI_MESSAGE_DRAFTS", "DIADI_LIVE_SYNC"):
        monkeypatch.delenv(name, raising=False)
    yield fake
    chat_analysis._tasks.clear()


def _ana(client, phone, messages) -> str:
    phone.messages[ANA] = messages
    _sign_in(client, OWNER)
    client.post("/whatsapp/import", json={"chat_ids": [ANA]})
    (ana,) = _wait_done(client)
    _ready(client, ana["partner_id"])
    return ana["partner_id"]


def _items(client, *types):
    # As the web app asks, which knows the card for who needs a look.
    shows = {"X-Diadi-Shows": "needs-a-look"}
    items = client.get("/coming-up", headers=shows).json()["items"]
    return [i for i in items if not types or i["type"] in types]


# --- The rhythm of two people ------------------------------------------------


def _days(*gaps):
    at, out = datetime(2026, 1, 1, tzinfo=timezone.utc), []
    for gap in (0, *gaps):
        at += timedelta(days=gap)
        out.append(at)
    return out


def test_each_pair_is_measured_against_its_own_rhythm():
    daily = coming_up.rhythm(_days(*[1] * 20))
    monthly = coming_up.rhythm(_days(28, 31, 30, 33, 29, 30))
    assert daily.usual_days == 1 and daily.quiet_after_days <= 3
    assert monthly.usual_days == 30 and monthly.quiet_after_days >= 55


def test_a_pair_with_long_breaks_now_and_then_is_given_more_room():
    regular = coming_up.rhythm(_days(*[3] * 20))
    uneven = coming_up.rhythm(_days(*([3, 3, 3, 3, 14] * 4)))
    assert regular.usual_days == uneven.usual_days
    assert uneven.quiet_after_days > regular.quiet_after_days


def test_many_messages_in_a_day_are_one_time_in_touch():
    evening = [datetime(2026, 1, 1, 20, m, tzinfo=timezone.utc) for m in range(50)]
    assert coming_up.rhythm(evening) is None
    assert coming_up.rhythm(_days(1, 1, 1, 1)) is None  # too little to go on


# --- Drifting and open threads, from a chat ----------------------------------


def test_the_same_silence_is_drifting_for_one_pair_and_not_for_another(client, phone, reader):
    silence = timedelta(days=12)
    ana = _ana(client, phone, _chat([2] * 10, since=silence))
    (item,) = _items(client, "drifting")
    assert item["partner_id"] == ana and item["partner_name"] == "Ana"
    assert item["usual_days"] == 2 and item["by"] == "contact"
    assert item["way"] == "message" and item["can_write"] is True


def test_twelve_quiet_days_are_nothing_for_people_who_write_monthly(client, phone, reader):
    _ana(client, phone, _chat([30] * 8, since=timedelta(days=12)))
    assert _items(client, "drifting") == []


def test_an_unanswered_message_is_an_open_thread_and_not_drifting(client, phone, reader):
    chat = _chat([2] * 10, last_from_me=False, last_text="Are we on for Sunday?",
                 since=timedelta(days=12))
    _ana(client, phone, chat)
    (item,) = _items(client, "drifting", "open_thread")
    assert (item["type"], item["kind"]) == ("open_thread", "message")
    assert item["title"] == "Are we on for Sunday?"


@pytest.mark.parametrize(
    "text, since",
    [
        ("Ok, thanks!", timedelta(hours=30)),  # closes it
        ("👍", timedelta(hours=30)),
        ("Are we on for Sunday?", timedelta(minutes=10)),  # only just arrived
    ],
)
def test_a_sign_off_or_a_message_that_just_came_is_not_waiting(client, phone, reader, text, since):
    _ana(client, phone, _chat([2] * 10, last_from_me=False, last_text=text, since=since))
    assert _items(client, "open_thread") == []


def test_health_in_an_unanswered_message_is_not_shown_in_the_list(client, phone, reader):
    text = "Can you take me to the hospital on Friday?"
    _ana(client, phone, _chat([2] * 10, False, text, timedelta(hours=30)))
    (item,) = _items(client, "open_thread")
    assert item["title"] is None


def test_nothing_is_claimed_about_now_from_a_chat_that_is_not_current(
    client, phone, reader, monkeypatch
):
    _ana(client, phone, _chat([2] * 10, since=timedelta(days=12)))
    assert _items(client, "drifting")
    monkeypatch.setenv("DIADI_LIVE_SYNC", "off")
    assert _items(client, "drifting", "open_thread") == []


def test_a_chat_the_phone_stopped_answering_for_goes_quiet(client, phone, reader, monkeypatch):
    _ana(client, phone, _chat([2] * 10, since=timedelta(days=12)))
    monkeypatch.setattr(live_sync, "sweep_seconds", lambda: 0.0)
    assert _items(client, "drifting") == []


def test_a_planned_call_means_you_are_not_drifting(client, phone, reader):
    ana = _ana(client, phone, _chat([2] * 10, since=timedelta(days=12)))
    talk = _create_talk(
        client, partner_id=ana, partner_name="Ana",
        scheduled_at=(NOW + timedelta(days=3)).isoformat(),
    )
    (item,) = _items(client, "call", "drifting")
    assert (item["type"], item["id"], item["open_path"]) == ("call", talk, f"/talks/{talk}")


def test_muting_someone_stops_the_nudges(client, phone, reader):
    ana = _ana(client, phone, _chat([2] * 10, since=timedelta(days=12)))
    client.put(f"/partners/{ana}/suggestions/muted", json={"muted": True})
    assert _items(client, "drifting", "open_thread") == []


def test_nothing_is_recommended_when_someone_may_be_at_risk(client, phone, reader):
    reader.extra = {"safety": True}
    ana = _ana(client, phone, _chat([2] * 10, since=timedelta(days=12)))
    (card,) = _items(client)
    # One card, that leads to their page and says nothing of what is in the chat.
    assert {key: value for key, value in card.items() if value} == {
        "id": "safety",
        "type": "safety",
        "partner_id": ana,
        "partner_name": "Ana",
        "can_write": True,
        "status_label": "Needs a look",
    }
    # A page from before there was such a card doesn't say it can show one. It would
    # say "You haven't answered Ana", so it gets none.
    assert client.get("/coming-up").json()["items"] == []
    # Turning suggestions off isn't turning this off, and clearing it is.
    client.put(f"/partners/{ana}/suggestions/muted", json={"muted": True})
    assert [i["type"] for i in _items(client)] == ["safety"]
    client.put(f"/partners/{ana}/suggestions/muted", json={"muted": False})
    reader.extra = {}
    client.post(f"/partners/{ana}/analysis/clear")
    _ready(client, ana)
    assert "safety" not in [i["type"] for i in _items(client)]


# --- Dates and insights ------------------------------------------------------


def _with_a_date(ids):
    return {
        "dates": [
            {"title": "Ana's birthday", "date": "1990-03-05", "said": "Hello 0",
             "yearly": True, "cites": ids[:1], "health": False},
        ]
    }


def test_dates_come_from_keep_in_mind_and_go_when_put_away(client, phone, reader):
    reader.extra = _with_a_date
    ana = _ana(client, phone, _chat([2] * 10))
    (item,) = _items(client, "date")
    assert (item["title"], item["date"], item["yearly"]) == ("Ana's birthday", "1990-03-05", True)
    (point,) = client.get(f"/partners/{ana}/analysis").json()["dates"]
    client.post(f"/partners/{ana}/keep-in-mind/{point['id']}/hide")
    assert _items(client, "date") == []


def test_an_insight_is_news_until_it_is_seen(client, phone, reader):
    ana = _ana(client, phone, _chat([2] * 10))
    (item,) = _items(client, "insight")
    assert item["title"] == "You plan things together."
    path = f"/coming-up/{ana}/insights/{item['id']}/seen"
    assert _another_browser(client).post(path).status_code == 404
    assert client.post(f"/coming-up/{ana}/insights/{'0' * 24}/seen").status_code == 404
    assert client.post(path).status_code == 204
    assert _items(client, "insight") == []
    # The person's page keeps it, and so do the counts of what you did.
    assert client.get(f"/partners/{ana}/analysis").json()["insight"]["text"] == item["title"]


# --- Goals, requests and who sees it -----------------------------------------


def test_a_goal_you_set_shows_once_it_has_rested(client, monkeypatch):
    from app import coming_up_routes

    partner = client.post("/partners", json={"name": "Dana"}).json()["id"]
    client.post("/goals/saved", json={"partner_id": partner, "goal": "Plan the summer"})
    assert _items(client) == []
    monkeypatch.setattr(coming_up_routes, "GOAL_RESTS", timedelta(0))
    (item,) = _items(client)
    assert (item["type"], item["kind"], item["title"]) == ("open_thread", "goal", "Plan the summer")
    assert item["open_path"].startswith(f"/talks/new?partner={partner}&goal=")


def test_only_you_see_your_list(client, phone, reader):
    _ana(client, phone, _chat([2] * 10, since=timedelta(days=12)))
    assert _items(client)
    assert _another_browser(client).get("/coming-up").json() == {"items": []}


def test_the_person_you_invited_never_sees_your_side_of_it(client, phone, reader):
    ana = _ana(client, phone, _chat([2] * 10, since=timedelta(days=12)))
    talk = _create_talk(
        client, partner_id=ana, partner_name="Ana",
        scheduled_at=(NOW + timedelta(days=3)).isoformat(),
    )
    token = client.get(f"/talks/{talk}").json()["invite_token"]
    guest = _another_browser(client)
    assert guest.get(f"/talks/invite/{token}").status_code == 200
    assert guest.get("/coming-up").json() == {"items": []}


def test_an_insight_that_may_not_be_shown_is_not_news_either(client, phone, reader, monkeypatch):
    _ana(client, phone, _chat([2] * 10))
    assert len(_items(client, "insight")) == 1
    monkeypatch.setattr(
        chat_analysis.keep_rules, "may_show", lambda point, by_id: "date" in point
    )
    assert _items(client, "insight") == []


def test_nothing_nudges_about_a_chat_nobody_has_read(client, phone, reader, monkeypatch):
    _ana(client, phone, _chat([2] * 10, since=timedelta(days=12)))
    assert len(_items(client, "drifting")) == 1

    async def none(partner_id):
        return None

    monkeypatch.setattr(chat_analysis, "_stored", none)
    assert _items(client, "drifting", "open_thread") == []


# --- A tense exchange that isn't settled ----------------------------------------


def _with_an_argument(ids, settled=False):
    tense = {"text": "You argued about the plan.", "cites": [ids[-6]], "health": False,
             "settled": settled, "settled_cites": ids[-2:-1]}
    return {"standing": {"tense": [tense]}, "insight": None}


def _as_on_their_page(client, ana, item) -> bool:
    page = client.get(f"/partners/{ana}").json()["health"]
    return (item["status"], item["status_label"]) == (page["status"], page["label"]) and item[
        "reason"
    ] in [r["message"] for r in page["reasons"]]


def test_a_tense_exchange_not_settled_shows_with_the_status_of_their_page(client, phone, reader):
    reader.extra = _with_an_argument
    ana = _ana(client, phone, _chat([2] * 10))
    (item,) = _items(client)
    assert (item["type"], item["id"], item["way"]) == ("unsettled", "unsettled", "message")
    assert item["status"] in ("needs_care", "strained") and item["usual_days"] == 2
    assert item["reason"].startswith("A tense exchange on ")
    assert _as_on_their_page(client, ana, item)
    # Nothing from the chat or the read of it is in the list.
    assert "argued" not in json.dumps(item)


def test_one_that_was_settled_does_not(client, phone, reader):
    reader.extra = lambda ids: _with_an_argument(ids, settled=True)
    _ana(client, phone, _chat([2] * 10))
    assert _items(client) == []


def test_with_a_silence_after_it_the_two_are_one_card(client, phone, reader):
    reader.extra = _with_an_argument
    ana = _ana(client, phone, _chat([2] * 10, since=timedelta(days=12)))
    (item,) = _items(client)
    # Still a quiet one for the weekly note, which counts it as that.
    assert (item["type"], item["status"], item["usual_days"]) == ("drifting", "strained", 2)
    assert item["last_at"] and _as_on_their_page(client, ana, item)


def test_beside_an_unanswered_message_it_has_its_own(client, phone, reader):
    reader.extra = _with_an_argument
    _ana(client, phone, _chat([2] * 10, False, "Are we on for Sunday?", timedelta(days=2)))
    assert [i["type"] for i in _items(client)] == ["open_thread", "unsettled"]


def test_a_tense_exchange_is_not_raised_where_nothing_may_be(client, phone, reader, monkeypatch):
    reader.extra = _with_an_argument
    ana = _ana(client, phone, _chat([2] * 10))
    assert len(_items(client, "unsettled")) == 1
    client.put(f"/partners/{ana}/suggestions/muted", json={"muted": True})
    assert _items(client) == []
    client.put(f"/partners/{ana}/suggestions/muted", json={"muted": False})

    # Diadi heard on a call that someone may be at risk.
    from core.talk_store import TALK_STORE

    talk = _create_talk(client, partner_id=ana, partner_name="Ana")
    assert len(_items(client, "unsettled")) == 1
    TALK_STORE[talk].intervention_counts["safety"] = 1
    assert _items(client, "unsettled") == []
    TALK_STORE[talk].intervention_counts["safety"] = 0

    # A chat that isn't current may have been settled since.
    monkeypatch.setenv("DIADI_LIVE_SYNC", "off")
    assert _items(client) == []


def test_someone_at_risk_has_no_card_for_a_tense_exchange(client, phone, reader):
    reader.extra = lambda ids: {**_with_an_argument(ids), "safety": True}
    _ana(client, phone, _chat([2] * 10, since=timedelta(days=12)))
    assert [i["type"] for i in _items(client)] == ["safety"]


def test_a_planned_call_is_the_next_step_after_a_tense_exchange(client, phone, reader):
    reader.extra = _with_an_argument
    ana = _ana(client, phone, _chat([2] * 10))
    _create_talk(client, partner_id=ana, partner_name="Ana",
                 scheduled_at=(NOW + timedelta(days=3)).isoformat())
    assert [i["type"] for i in _items(client)] == ["call"]


def test_the_status_is_only_worked_out_where_the_read_found_something_tense(
    client, phone, reader, monkeypatch
):
    _ana(client, phone, _chat([2] * 10, since=timedelta(days=12)))

    async def not_asked(*args, **kwargs):
        raise AssertionError("Home asks every minute, for everyone")

    monkeypatch.setattr(health, "gather", not_asked)
    assert len(_items(client, "drifting")) == 1


# --- For the feed (core/feed.py) ----------------------------------------------


def test_an_unanswered_message_says_what_places_it_in_the_feed(client, phone, reader):
    chat = _chat([2] * 10, last_from_me=False, last_text="Are we on for Sunday?",
                 since=timedelta(days=12))
    _ana(client, phone, chat)
    (item,) = _items(client, "open_thread")
    assert item["asks"] is True and item["usual_days"] == 2


def test_the_list_comes_in_the_order_of_the_feed(client, phone, reader):
    reader.extra = _with_a_date
    chat = _chat([2] * 10, last_from_me=False, last_text="Lunch was lovely",
                 since=timedelta(days=12))
    ana = _ana(client, phone, chat)
    _create_talk(
        client, partner_id=ana, partner_name="Ana",
        scheduled_at=(NOW + timedelta(minutes=30)).isoformat(),
    )
    types = [i["type"] for i in _items(client) if i["type"] != "date"]
    assert types == ["call", "open_thread", "insight"]
