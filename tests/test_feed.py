"""The order of Home's feed (core/feed.py). Everyone here is made up."""

import random
from datetime import datetime, timedelta, timezone

import pytest

from app.diadi_models import ComingUpItem
from core import feed, moments

# A Thursday, 3 PM in New York.
NOW = datetime(2026, 6, 11, 19, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def new_york():
    moments.set_zone("America/New_York")
    yield
    moments.set_zone(None)


def _item(name: str, type: str, **fields) -> ComingUpItem:
    fields.setdefault("id", f"{type}:{name}")
    return ComingUpItem(partner_id=name.lower(), partner_name=name, type=type, **fields)


def _ago(**kwargs) -> str:
    return (NOW - timedelta(**kwargs)).isoformat()


def _wrote(name: str, usual_days=None, asks=False, **ago) -> ComingUpItem:
    return _item(
        name, "open_thread", kind="message", at=_ago(**ago), usual_days=usual_days, asks=asks
    )


def _today(name: str, **ago) -> ComingUpItem:
    return _item(name, "open_thread", kind="message", at=_ago(**ago), today=True, asks=True)


def _quiet(name: str, usual_days: float, way="message", **ago) -> ComingUpItem:
    return _item(name, "drifting", usual_days=usual_days, at=_ago(**ago), way=way)


def _unsettled(name: str, status: str, usual_days=None, **ago) -> ComingUpItem:
    return _item(name, "unsettled", status=status, usual_days=usual_days, at=_ago(**ago))


def _call(name: str, stage="setting_up", **ahead) -> ComingUpItem:
    return _item(name, "call", stage=stage, at=(NOW + timedelta(**ahead)).isoformat())


def _date(name: str, day: str, **fields) -> ComingUpItem:
    return _item(name, "date", date=day, **fields)


def _order(*items, at=NOW) -> list[str]:
    """Who comes when, whatever order they were found in."""
    mixed = list(items)
    random.Random(7).shuffle(mixed)
    return [item.partner_name for item in feed.in_order(mixed, at)]


def test_the_seven_parts_come_in_order():
    assert _order(
        _call("Juniper", stage="live", minutes=-10),
        _today("Marlow", hours=1),
        _date("Sorrel", "2026-06-12"),
        _wrote("Tamsin", hours=30),
        _date("Orrin", "2026-06-14"),
        _quiet("Wren", 7, days=3),
        _item("Isolde", "insight", at=_ago(hours=2)),
        _date("Caspian", "2026-07-20"),
    ) == ["Juniper", "Marlow", "Sorrel", "Tamsin", "Orrin", "Wren", "Isolde", "Caspian"]


def test_a_call_about_to_start_comes_before_a_message_about_today():
    assert _order(
        _today("Marlow", minutes=5),
        _call("Juniper", minutes=40),
        _call("Orrin", hours=4),
    ) == ["Juniper", "Marlow", "Orrin"]


def test_what_is_only_today_is_not_left_under_everyone_who_is_waiting():
    assert _order(
        _wrote("Tamsin", usual_days=1, asks=True, hours=5),
        _date("Birthday", "1990-06-11", yearly=True),
        _call("Tonight", hours=4),
        _call("Missed", hours=-4),
        _date("InTwoDays", "2026-06-13"),
    ) == ["Birthday", "Tonight", "Tamsin", "Missed", "InTwoDays"]


def test_tomorrow_is_not_left_under_everyone_who_is_waiting():
    waiting = [_wrote(f"Person{n}", usual_days=1, asks=True, hours=5 + n) for n in range(40)]
    order = _order(
        *waiting,
        _date("Birthday", "1990-06-12", yearly=True),
        _call("Lunchtime", hours=21),
        _date("InTwoDays", "2026-06-13"),
        _today("Tonight", hours=1),
    )
    assert order[:3] == ["Tonight", "Birthday", "Lunchtime"]
    assert order[-1] == "InTwoDays"


def test_a_question_comes_before_the_rest_of_who_is_waiting():
    assert _order(
        _wrote("Daily", usual_days=1, hours=30),
        _wrote("Asked", usual_days=30, asks=True, hours=2),
        _item("Caller", "open_thread", kind="request", at=_ago(hours=1)),
    ) == ["Caller", "Asked", "Daily"]


def test_then_who_you_are_closest_to_then_who_waited_longest():
    def asked(name, usual_days=None, **ago):
        return _wrote(name, usual_days=usual_days, asks=True, **ago)

    assert _order(
        asked("Unknown", hours=150),
        asked("Monthly", 30, hours=140),
        asked("Daily", 1, hours=3),
        asked("Weekly", 6, hours=20),
        # Two days or four, both are most weeks: the wait decides.
        asked("Longer", 2, hours=90),
        asked("Shorter", 4, hours=25),
    ) == ["Daily", "Longer", "Shorter", "Weekly", "Monthly", "Unknown"]


def test_what_wants_no_answer_now_comes_newest_first():
    assert _order(
        _wrote("Weeks", usual_days=2, days=20),
        _wrote("Yesterday", usual_days=2, days=1),
        _wrote("Days", usual_days=2, days=5),
        _wrote("Closer", usual_days=1, days=25),
    ) == ["Closer", "Yesterday", "Days", "Weeks"]


def test_a_question_about_a_day_gone_by_does_not_outrank_a_fresh_one():
    def wrote(name, text, **ago):
        asks = feed.wants_answer(text, NOW - timedelta(**ago), NOW)
        return _wrote(name, usual_days=1, asks=asks, **ago)

    assert _order(
        wrote("Gone", "Could you pick up the cake today?", days=20),
        wrote("Over", "Are you free tomorrow morning?", days=3),
        wrote("Old", "Did you ever find that book?", days=12),
        wrote("Fresh", "What should I bring?", hours=4),
        wrote("Ahead", "Shall we go on Saturday?", days=2),
    ) == ["Ahead", "Fresh", "Over", "Old", "Gone"]


def test_days_ahead_come_soonest_first_and_split_after_a_week():
    assert _order(
        _date("EighthDay", "2026-06-19"),
        _date("SeventhDay", "2026-06-18"),
        _call("Tomorrow", days=1),
        _date("Today", "1990-06-11", yearly=True),
        _quiet("Quiet", 7, days=1),
    ) == ["Today", "Tomorrow", "SeventhDay", "Quiet", "EighthDay"]


def test_the_days_are_the_readers_own():
    # 9 PM on the 11th in New York, already the 12th in UTC.
    late = datetime(2026, 6, 12, 1, 0, tzinfo=timezone.utc)
    items = (_date("SeventhDay", "2026-06-18"), _date("EighthDay", "2026-06-19"), _quiet("Quiet", 7))
    assert _order(*items, at=late) == ["SeventhDay", "Quiet", "EighthDay"]
    moments.set_zone("UTC")
    assert _order(*items, at=late) == ["SeventhDay", "EighthDay", "Quiet"]


def test_tomorrow_is_the_readers_own_too():
    late = datetime(2026, 6, 12, 1, 0, tzinfo=timezone.utc)
    items = (_date("Dated", "2026-06-13"), _wrote("Waiting", hours=5))
    assert _order(*items, at=late) == ["Waiting", "Dated"]
    moments.set_zone("UTC")
    assert _order(*items, at=late) == ["Dated", "Waiting"]


def test_what_is_strained_comes_first_then_what_needs_care_then_the_quiet_then_goals():
    strained = _quiet("StrainedAndQuiet", 30, days=9)
    strained.status = "strained"
    assert _order(
        _item("Goal", "open_thread", kind="goal", at=_ago(days=4)),
        _quiet("Daily", 1, days=2),
        _unsettled("NeedsCare", "needs_care", usual_days=1, days=2),
        strained,
        _quiet("Weekly", 6, days=1),
        _unsettled("Strained", "strained", usual_days=1, hours=5),
    ) == ["Strained", "StrainedAndQuiet", "NeedsCare", "Daily", "Weekly", "Goal"]


def test_a_word_from_the_read_alone_does_not_move_anyone():
    # "way" is call where the read said "heated", which counts for nothing
    # without a tense message to show for it (core/health.py).
    assert _order(_quiet("Heated", 30, way="call", days=9), _quiet("Daily", 1, days=2)) == [
        "Daily", "Heated",
    ]


def test_new_things_from_chats_come_newest_first():
    assert _order(
        _item("Older", "insight", at=_ago(days=3)), _item("Newer", "insight", at=_ago(hours=3))
    ) == ["Newer", "Older"]


def test_one_person_does_not_fill_a_part():
    goals = [
        _item("Juniper", "open_thread", kind="goal", id=f"g{n}", at=_ago(days=n)) for n in (4, 5, 6)
    ]
    assert _order(
        *goals, _item("Marlow", "open_thread", kind="goal", at=_ago(days=20)), _quiet("Wren", 7)
    ) == ["Wren", "Juniper", "Marlow", "Juniper", "Juniper"]
    # Days keep their order, whoever they are with.
    assert _order(
        _date("Juniper", "2026-06-12", id="a"),
        _date("Juniper", "2026-06-13", id="b"),
        _date("Marlow", "2026-06-14"),
    ) == ["Juniper", "Juniper", "Marlow"]


def test_the_same_list_always_comes_out_the_same():
    items = [_wrote(f"Person{n}", usual_days=1, hours=5) for n in range(30)]
    first = _order(*items)
    for seed in range(5):
        random.Random(seed).shuffle(items)
        assert [item.partner_name for item in feed.in_order(items, NOW)] == first


@pytest.mark.parametrize(
    "text, asks",
    [
        ("Are we on?", True),
        ("¿Vienes el sábado", True),
        ("Dinner on Friday then", True),
        ("Lunch was lovely", False),
        ("Look at this https://example.com/a?b=c", False),
        ("Last Friday was fun", False),
        ("今晚来吗？", True),
        ("هل أنت بخير؟", True),
    ],
)
def test_what_asks_for_an_answer(text, asks):
    assert feed.wants_answer(text, NOW - timedelta(hours=3), NOW) is asks


@pytest.mark.parametrize("mark", ["", "?"])
def test_a_day_that_has_passed_asks_nothing_any_more(mark):
    sent = NOW - timedelta(days=5)
    assert feed.wants_answer("Dinner tomorrow then" + mark, sent, sent) is True
    assert feed.wants_answer("Dinner tomorrow then" + mark, sent, NOW) is False


def test_the_last_day_named_is_the_one_that_counts():
    sent = NOW - timedelta(days=2)  # a Tuesday
    assert feed.wants_answer("Tomorrow or Friday?", sent, NOW) is True
    assert feed.wants_answer("Tomorrow or Friday?", sent, NOW + timedelta(days=2)) is False
    # A day gone by beside one ahead.
    text = "Yesterday was lovely. Again on Saturday"
    assert feed.wants_answer(text, sent, NOW) is True
    assert feed.wants_answer(text, sent, NOW + timedelta(days=3)) is False


@pytest.mark.parametrize(
    "text",
    [
        "How did your interview go today?",
        "I can't make it tomorrow. Can we find another day?",
        "Long day today! When are you coming to visit?",
        "¿Cenamos esta noche?",
    ],
)
def test_last_night_s_question_still_wants_an_answer_in_the_morning(text):
    """Its day is over, and what it asks often isn't."""
    for hours, asks in ((20, True), (47, True), (49, False), (24 * 20, False)):
        assert feed.wants_answer(text, NOW - timedelta(hours=hours), NOW) is asks


@pytest.mark.parametrize(
    "text", ["Guten Morgen, hast du das Buch gefunden?", "¿Te va mejor por la mañana?"]
)
def test_morning_in_another_language_is_not_tomorrow(text):
    assert feed.wants_answer(text, NOW - timedelta(days=4), NOW) is True


def test_a_day_still_ahead_counts_however_long_ago_it_was_asked():
    sent = NOW - timedelta(days=8)  # Wednesday; "next Friday" may be the one after
    assert feed.wants_answer("Are you coming next Friday?", sent, NOW) is True


def test_a_question_without_a_day_is_fresh_for_a_week():
    for days, fresh in ((6, True), (8, False)):
        assert feed.wants_answer("What should I bring?", NOW - timedelta(days=days), NOW) is fresh


def test_the_day_is_the_readers_when_it_was_sent_and_now():
    # Asked at 9 PM on Wednesday in New York, already Thursday in UTC.
    sent = datetime(2026, 6, 11, 1, 0, tzinfo=timezone.utc)
    text = "The plumber comes tomorrow"
    late = datetime(2026, 6, 12, 3, 0, tzinfo=timezone.utc)  # Thursday, 11 PM there
    assert feed.wants_answer(text, sent, late) is True
    assert feed.wants_answer(text, sent, late + timedelta(hours=2)) is False
    moments.set_zone("UTC")
    assert feed.wants_answer(text, sent, late + timedelta(hours=2)) is True


@pytest.mark.parametrize(
    "text, asks",
    [
        *((sound, False) for sound in ("Hm?", "Hmmm?", "eh??", "Huh?", "Oh? 😅", "¿eh?")),
        *(
            (short, True)
            for short in ("Why?", "So?", "r u ok?", "??", "¿Qué?", "Sí?", "Où?", "Ты идёшь в IT?")
        ),
    ],
)
def test_a_reaction_is_not_a_question(text, asks):
    assert feed.wants_answer(text, NOW - timedelta(hours=3), NOW) is asks
