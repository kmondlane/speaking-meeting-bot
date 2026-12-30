"""A model writes the last day of what it suggests in the year just gone, around
New Year most of all: "2026-01-03" on 29 December 2026. Eight of 60 drafts asked
for vanished that way in a test on made-up chats, without a word
(core/moments.py). Everyone and every message here is made up, and a stand-in
answers for the model."""

import asyncio
import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from core import (
    chat_analysis,
    greetings,
    holiday_messages,
    keep_rules,
    message_drafts,
    moments,
    talk_coach,
)

NOW = datetime(2026, 12, 29, 17, tzinfo=timezone.utc)
YES = "Yes, let's paint the boat! I'll bring the brushes."


class Model:
    def __init__(self, answer):
        self.answer = answer
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **body):
        said = SimpleNamespace(content=json.dumps(self.answer))
        return SimpleNamespace(choices=[SimpleNamespace(message=said)])


def chat(now, ago=1):
    """Ana asks for help with her boat `ago` days before `now`."""
    lines = [
        (ago + 3, True, "how is the boat"),
        (ago + 3, False, "Still leaking"),
        (ago + 2, True, "poor boat"),
        (ago + 2, False, "It needs paint too"),
        (ago + 1, True, "ha"),
        (ago, False, "Would you help me paint the boat?"),
    ]
    return [
        {
            "message_id": f"x{n}",
            "from_me": mine,
            "sent_at": (now - timedelta(days=days)).isoformat(),
            "text": text,
        }
        for n, (days, mine, text) in enumerate(lines, start=1)
    ]


def drafted(monkeypatch, until, now=NOW, ago=1, text=YES):
    monkeypatch.setattr(moments, "now", lambda: now)
    item = {"text": text, "why": "Plain", "uses": ["m6"], "reply_to": "m6", "until": until}
    monkeypatch.setattr(
        talk_coach, "client", Model({"vague": False, "drafts": [item], "safety": False})
    )
    return asyncio.run(
        message_drafts.draft(about="yes to painting the boat", other="Ana", messages=chat(now, ago))
    )


def idea(monkeypatch, until, now=NOW, ago=1):
    monkeypatch.setattr(moments, "now", lambda: now)
    item = {
        "kind": "reply", "title": "Painting the boat", "opener": YES,
        "why": "Ana asked about the boat", "uses": ["m6"], "until": until,
    }
    monkeypatch.setattr(talk_coach, "client", Model({"ideas": [item], "safety": False}))
    message_drafts._ideas_kept.clear()
    made = message_drafts.ideas(partner_id="p", other="Ana", messages=chat(now, ago))
    return asyncio.run(made)["ideas"]


def suggested(monkeypatch, until, now=NOW, ago=1):
    monkeypatch.setattr(moments, "now", lambda: now)
    item = {"kind": "reply", "reason": "Ana asked.", "draft": YES, "cites": ["m6"], "until": until}
    read = {
        "insight": {"text": "You talk about the boat.", "cites": ["m1"]},
        "heated": False, "safety": False, "suggestions": [item],
    }
    result = chat_analysis.parse(json.dumps(read), {f"m{n}": f"x{n}" for n in range(1, 7)})
    return asyncio.run(chat_analysis.finish(result, chat(now, ago), "Ana"))["suggestions"]


WAYS = [lambda *a, **k: drafted(*a, **k)["drafts"], idea, suggested]


@pytest.mark.parametrize("shown", WAYS)
def test_a_last_day_in_the_year_just_gone_is_the_coming_one(monkeypatch, shown):
    now = datetime(2026, 12, 1, 17, tzinfo=timezone.utc)
    while now.date() < date(2027, 2, 1):
        for ahead in (0, 2, 9, 30):
            day = (now + timedelta(days=ahead)).date()
            assert shown(monkeypatch, day.isoformat(), now), day
            slip = day.replace(year=day.year - 1).isoformat()
            assert shown(monkeypatch, slip, now), (now, slip)
        now += timedelta(days=6)


@pytest.mark.parametrize("shown", WAYS)
@pytest.mark.parametrize("ago", [3, 21, 90, 300, 362])
def test_what_is_really_over_is_still_not_offered(monkeypatch, shown, ago):
    """The day after Ana asked was the last one, however long ago, a year too."""
    until = (NOW - timedelta(days=ago - 1)).date().isoformat()
    assert not shown(monkeypatch, until, ago=ago)


def test_a_suggestion_ends_on_the_day_that_was_meant():
    moments.set_zone("Europe/London")
    try:
        cited = [{"text": "Help with the boat?", "sent_at": "2026-12-28T10:00:00+00:00"}]
        over = moments.over_at(draft=YES, made_at=NOW, cited=cited, until="2026-01-03")
        assert over == datetime(2027, 1, 4, tzinfo=timezone.utc)
        assert moments.still_fits(over, datetime(2027, 1, 3, 20, tzinfo=timezone.utc))
        assert not moments.still_fits(over, datetime(2027, 1, 4, 8, tzinfo=timezone.utc))
        # Half a year off is no slip of the year.
        assert moments.over_at(draft=YES, made_at=NOW, cited=cited, until="2026-08-01") < NOW
        assert moments.over_at(draft=YES, made_at=NOW, cited=cited, until="2024-02-29") < NOW
        # Nor is a day that an older message of the same chat was about.
        old = {"text": "Boat on the 9th?", "sent_at": "2026-01-05T10:00:00+00:00"}
        assert moments.over_at(draft=YES, made_at=NOW, cited=[old, *cited], until="2026-01-09") < NOW
        # Nor in a chat quiet since just after it.
        after = [{"text": "Shame you missed the boat", "sent_at": "2026-01-10T10:00:00+00:00"}]
        assert moments.over_at(draft=YES, made_at=NOW, cited=after, until="2026-01-09") < NOW
        # The 29th of February in a year without one still ends.
        leap = datetime(2028, 2, 20, 17, tzinfo=timezone.utc)
        said = [{"text": "Help with the boat?", "sent_at": "2028-02-19T10:00:00+00:00"}]
        assert moments.over_at(
            draft=YES, made_at=leap, cited=said, until="2027-02-29"
        ) == datetime(2028, 3, 1, tzinfo=timezone.utc)
        assert moments.over_at(
            draft=YES, made_at=NOW, cited=cited, until="2027-02-29"
        ) == datetime(2027, 3, 1, tzinfo=timezone.utc)
    finally:
        moments.set_zone(None)


def test_diadi_says_so_when_the_day_has_passed(monkeypatch):
    made = drafted(monkeypatch, "2026-12-24", ago=8)
    assert made["drafts"] == []
    assert made["missing"] == message_drafts.MOMENT_OVER and made["unsure"] is True
    # Nothing to say about a day when a draft is shown, or there was none.
    assert drafted(monkeypatch, "2026-01-03")["missing"] is None
    assert drafted(monkeypatch, None, text="")["missing"] is None


@pytest.mark.parametrize(
    ("now", "text", "until", "ago", "shown"),
    [
        # Still ahead, and written a year early.
        (NOW, "Happy New Year Ana! See you at the boat", "2026-01-09", 1, True),
        (NOW, "Happy New Year Ana! See you at the boat", "2027-01-09", 1, True),
        # The holiday itself is no last day for its message, in any year.
        (datetime(2027, 1, 2, 9, tzinfo=timezone.utc), "Happy New Year Ana! See you at the boat", "2026-01-01", 4, True),
        # What is on that day is over after it, whatever the year given.
        (datetime(2027, 1, 5, 9, tzinfo=timezone.utc), "Happy New Year Ana! See you for brunch", "2026-01-01", 7, False),
        (datetime(2027, 1, 5, 9, tzinfo=timezone.utc), "Happy New Year Ana! See you for brunch", "2027-01-01", 7, False),
        # The holiday a year ago, in a chat from back then, is one.
        (NOW, "Happy New Year Ana! See you at the boat", "2026-01-01", 362, False),
        # Ahead back then, in a chat a year old.
        (NOW, "Happy New Year Ana! See you at the boat", "2026-01-09", 362, False),
        (NOW, "Happy New Year Ana! See you at the boat", "2026-12-20", 12, False),
    ],
)
def test_holiday_messages_too(monkeypatch, now, text, until, ago, shown):
    monkeypatch.setattr(moments, "now", lambda: now)
    messages = chat(now, ago)
    if "brunch" in text:
        messages[-1]["text"] = "Brunch at mine on New Year's Day?"
    item = {"text": text, "why": "The boat", "uses": ["m6"], "until": until}
    monkeypatch.setattr(talk_coach, "client", Model({"drafts": [item], "someone_at_risk": False}))
    made = asyncio.run(
        holiday_messages.draft(
            other="Ana", holiday="New Year", opening="Happy New Year", greeting=greetings.NEW_YEAR,
            since="2026-12-29T00:00:00+00:00", day="2027-01-01", messages=messages,
        )
    )
    assert bool(made["drafts"]) is shown, made["dropped"]


# --- dates kept in mind ---------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "said", "given", "kept"),
    [
        ("My exam is on 14 January", "14 January", "2026-01-14", "2027-01-14"),
        ("Moving house on the 9th!", "on the 9th", "2026-01-09", "2027-01-09"),
        ("We're away from 9 January", "9 January", "2026-01-09", "2027-01-09"),
        ("Saturday 9 January, my place?", "Saturday 9 January", "2026-01-09", "2027-01-09"),
        ("My exam is on 14 January", "14 January", "2027-01-14", "2027-01-14"),
        # Gone by, given with its year, or too far off to tell.
        ("My exam was on 14 January", "14 January", "2026-01-14", None),
        ("We moved in on 14 January", "14 January", "2026-01-14", None),
        ("Grandpa died on 4 January", "4 January", "2026-01-04", None),
        ("We moved to Leeds on 4 January, it is lovely", "4 January", "2026-01-04", None),
        ("The twins, born 9 January, are crawling", "9 January", "2026-01-09", None),
        ("Bought this house on 9 January", "9 January", "2026-01-09", None),
        # Another language, where the tense isn't read.
        ("El 14 de enero fue mi examen", "14 de enero", "2026-01-14", None),
        ("Nos casamos el 9 de enero", "9 de enero", "2026-01-09", None),
        ("The lease runs from 14 January 2026", "14 January 2026", "2026-01-14", None),
        ("My exam is on 14 August", "14 August", "2026-08-14", None),
        ("See you on the 27th", "on the 27th", "2026-12-27", None),
        # The weekday says it is another day.
        ("Friday 9 January, my place?", "Friday 9 January", "2026-01-09", None),
    ],
)
def test_a_planned_day_kept_in_mind_is_the_coming_one(text, said, given, kept):
    window = [{"message_id": "x1", "from_me": False, "sent_at": "2026-12-28T10:00:00+00:00", "text": text}]
    point = {"title": "Ana's day", "date": given, "said": said, "yearly": False, "cites": ["x1"]}
    found = {"getting_on": [], "keep_in_mind": [], "dates": keep_rules.coming_years([point], window)}
    keep_rules.apply(found, window, "Ana")
    assert [p["date"] for p in found["dates"]] == ([kept] if kept else [])


def test_a_birthday_is_left_to_come_round():
    window = [{"message_id": "x1", "from_me": False, "sent_at": "2026-12-28T10:00:00+00:00", "text": "My birthday is 14 January"}]
    point = {"title": "Ana's birthday", "date": "2026-01-14", "said": "14 January", "yearly": True, "cites": ["x1"]}
    assert keep_rules.coming_years([point], window) == [point]


def test_a_read_keeps_the_planned_day_once():
    messages = chat(NOW)
    messages[-1]["text"] = "Will you paint the boat with me on 14 January?"
    day = {
        "title": "Painting Ana's boat", "said": "on 14 January", "yearly": False, "cites": ["m6"], "health": False,
    }
    read = {
        "insight": {"text": "You talk about the boat.", "cites": ["m1"]}, "heated": False, "safety": False,
        "dates": [{**day, "date": "2026-01-14"}, {**day, "date": "2027-01-14"}],
    }
    result = chat_analysis.parse(json.dumps(read), {f"m{n}": f"x{n}" for n in range(1, 7)})
    dates = asyncio.run(chat_analysis.finish(result, messages, "Ana"))["dates"]
    assert [d["date"] for d in dates] == ["2027-01-14"]
    # Known by its own day, so that putting it away holds.
    right = chat_analysis._with_ids([{k: v for k, v in dates[0].items() if k != "id"}])
    assert dates[0]["id"] == right[0]["id"]
