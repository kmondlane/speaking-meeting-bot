"""What to keep in mind about someone: from your chat, and your own notes."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import json
import re
from types import SimpleNamespace

import pytest

from core import chat_analysis, database, keep_rules, partner_notes
from tests.test_chat_analysis import _ready
from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    _another_browser,
    _sign_in,
    client,
)
from tests.test_message_drafts import ANA, _ana
from tests.test_whatsapp_import import phone  # noqa: F401


class Reader:
    """A model whose read has things to keep in mind."""

    def __init__(self):
        self.calls = []
        self.safety = False
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        ids = re.findall(r"^(m\d+) ", kwargs["messages"][1]["content"], re.MULTILINE)
        answer = {
            "insight": {"text": "You plan things together.", "cites": ids[:1]},
            "keep_in_mind": [
                {"text": "Ana likes coffee at ten.", "cites": ids[1:2], "health": False},
                {"text": "Ana brings back what you forget.", "cites": ids[2:3], "health": False},
                {"text": "No source.", "cites": ["m99"], "health": False},
                {"text": "Ana is 80% reliable.", "cites": ids[2:3], "health": False},
                {"text": "Ana has trouble sleeping.", "cites": ids[1:2], "health": True},
                {"text": "The model didn't say.", "cites": ids[1:2]},
            ],
            "getting_on": [
                {"kind": "works", "text": "Ana said yes to a catch-up at once.",
                 "cites": ids[1:2], "health": False},
                {"kind": "open", "text": "Ana asked about Sunday.", "cites": ids[4:5],
                 "health": False},
                {"kind": "weakness", "text": "Not a kind.", "cites": ids[:1], "health": False},
                {"kind": "careful", "text": "No source.", "cites": ["m99"], "health": False},
                {"kind": "careful", "text": "Ana is worn out.", "cites": ids[:1], "health": True},
                {"kind": "careful", "text": "The model didn't say.", "cites": ids[:1]},
            ],
            "dates": [
                {"title": "Ana's birthday", "date": "2026-03-05", "said": "yes, at ten",
                 "yearly": True, "cites": ids[1:2], "health": False},
            ],
            "safety": self.safety,
        }
        message = SimpleNamespace(content=json.dumps(answer))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


@pytest.fixture
def reader(monkeypatch, phone):
    from tests.test_message_drafts import CHAT

    fake = Reader()
    monkeypatch.setattr(chat_analysis, "client", fake)
    monkeypatch.delenv("DIADI_CHAT_ANALYSIS", raising=False)
    phone.messages[ANA] = list(CHAT)
    yield fake
    chat_analysis._tasks.clear()


def test_the_chat_gives_only_what_real_messages_show(client, phone, reader):
    ana = _ana(client)
    body = _ready(client, ana)
    assert [p["text"] for p in body["keep_in_mind"]] == [
        "Ana likes coffee at ten.",
        "Ana brings back what you forget.",
    ]
    first = body["keep_in_mind"][0]
    assert body["quotes"][first["cites"][0]]["text"] == "Yes, at ten"
    assert _another_browser(client).get(f"/partners/{ana}/analysis").status_code == 404


def test_nothing_is_kept_in_mind_when_someone_may_be_at_risk(client, phone, reader):
    reader.safety = True
    assert _ready(client, _ana(client))["keep_in_mind"] == []


def test_what_you_put_away_stays_away(client, phone, reader):
    ana = _ana(client)
    first, second = _ready(client, ana)["keep_in_mind"]
    path = f"/partners/{ana}/keep-in-mind/{first['id']}/hide"
    assert _another_browser(client).post(path).status_code == 404
    assert client.post(path).status_code == 204
    left = client.get(f"/partners/{ana}/analysis").json()["keep_in_mind"]
    assert [p["id"] for p in left] == [second["id"]]
    assert client.post(f"/partners/{ana}/keep-in-mind/*/hide").status_code == 404
    # Only what Diadi showed can be put away: no mark is kept for anything else.
    assert client.post(f"/partners/{ana}/keep-in-mind/{'0' * 24}/hide").status_code == 404
    assert len(client.portal.call(chat_analysis._hidden, ana)) == 2
    # It isn't counted as something done with a suggested message, or muting.
    counts = client.get("/chats/suggestion-counts").json()
    assert counts == {"copied": 0, "opened": 0, "dismissed": 0}


def test_what_you_put_away_stays_away_when_the_chat_is_read_again(client, phone, reader):
    """A later read may cite newer messages for it, or word it differently."""
    ana = _ana(client)
    first, _ = _ready(client, ana)["keep_in_mind"]
    client.post(f"/partners/{ana}/keep-in-mind/{first['id']}/hide")
    hidden = client.portal.call(chat_analysis._hidden, ana)

    def shown(text, cites) -> bool:
        point_id = chat_analysis._keep_id({"text": text, "cites": cites})
        return hidden.isdisjoint(chat_analysis._keep_halves(point_id))

    assert not shown("Ana likes coffee at ten", ["newer"])
    assert not shown("Coffee at ten suits Ana.", first["cites"])
    assert shown("Ana is allergic to nuts.", ["newer"])


def test_putting_one_away_leaves_another_from_the_same_message():
    both = chat_analysis._with_ids(
        [{"text": "Ana loves jazz.", "cites": ["m"]}, {"text": "Ana hates mornings.", "cites": ["m"]}]
    )
    away = set(chat_analysis._keep_halves(both[0]["id"]))
    assert away.isdisjoint(chat_analysis._keep_halves(both[1]["id"]))


def _read(points=(), dates=(), **messages) -> dict:
    """What is left of a read of these messages, all sent on Friday
    2026-12-18. Points and dates are (words, message, ...)."""
    window = [
        {"message_id": m, "from_me": False, "sent_at": "2026-12-18T10:00:00+00:00", "text": text}
        for m, text in messages.items()
    ]
    result = {
        "keep_in_mind": [{"text": text, "cites": [m]} for text, m in points],
        "dates": [
            {"title": title, "date": day, "said": said, "yearly": yearly, "cites": [m]}
            for title, day, said, yearly, m in dates
        ],
    }
    keep_rules.apply(result, window)
    return result


def test_nothing_about_health_is_kept():
    chat = {"a": "I can't have nuts, I'm allergic", "b": "Jazz is my thing", "c": "Bring cake"}
    kept = _read(
        points=[
            ("Ana avoids nuts.", "a"),  # only the message says why
            ("Ana sees a therapist on Mondays.", "c"),
            ("Ana loves jazz.", "b"),
        ],
        dates=[("Ana's surgery", "2027-01-05", "cake", False, "c")],
        **chat,
    )
    assert [p["text"] for p in kept["keep_in_mind"]] == ["Ana loves jazz."]
    assert kept["dates"] == []


@pytest.mark.parametrize(
    "words",
    [
        "I'm so anxious about it",
        "on painkillers since Tuesday",
        "the cut got infected",
        "she's 20 weeks, second trimester",
        "gluten free for me please",
        "back from the hospice",
        "seeing the cardiologist again",
        "my blood sugar was off",
        "burnt out, honestly",
        "feeling rough \U0001F912",
        "they kept him in overnight \U0001F3E5",
    ],
)
def test_the_word_list_knows_health_when_the_model_does_not(words):
    kept = _read(points=[("Ana is having a hard week.", "a")], a=words)
    assert kept["keep_in_mind"] == []
    assert _read(points=[(words, "a")], a="See you there")["keep_in_mind"] == []


@pytest.mark.parametrize(
    "words", ["I'll bring the cake", "Jazz is my thing", "Still at work", "We painted the hall"]
)
def test_the_word_list_leaves_everyday_things(words):
    assert len(_read(points=[("Ana said so.", "a")], a=words)["keep_in_mind"]) == 1


def test_an_older_fact_is_checked_for_health_again_when_carried_over():
    """Its messages are too old for the read to see, but they are still kept."""
    window = [{"message_id": "new", "text": "ok"}]
    kept = [
        {"message_id": "new", "text": "ok"},
        {"message_id": "old1", "text": "No nuts for me, I'm allergic"},
        {"message_id": "old2", "text": "Jazz is my thing"},
    ]
    before = {
        "keep_in_mind": [
            {"id": "a", "text": "Ana avoids nuts.", "cites": ["old1"]},
            {"id": "b", "text": "Ana loves jazz.", "cites": ["old2"]},
            {"id": "c", "text": "Ana is in therapy.", "cites": ["old2"]},
        ],
        "dates": [
            {"id": "d", "title": "Ana's scan", "date": "2099-01-09", "yearly": False,
             "cites": ["old2"]},
        ],
    }
    result = {"safety": False, "keep_in_mind": [], "dates": []}
    chat_analysis._carry_over(result, before, window, kept)
    assert [p["id"] for p in result["keep_in_mind"]] == ["b"]
    assert result["dates"] == []


def test_a_kept_fact_is_checked_for_health_again_when_shown(client, phone, reader, monkeypatch):
    """A word added to the list covers reads made before it was."""
    ana = _ana(client)
    assert len(_ready(client, ana)["keep_in_mind"]) == 2
    monkeypatch.setattr(keep_rules, "_HEALTH", re.compile(r"\bcoffee\b", re.IGNORECASE))
    left = client.get(f"/partners/{ana}/analysis").json()["keep_in_mind"]
    assert [p["text"] for p in left] == ["Ana brings back what you forget."]


@pytest.mark.parametrize(
    "day, said, yearly, kept",
    [
        ("2027-01-09", "Saturday 9 Jan", False, True),
        ("2027-01-10", "Saturday 9 Jan", False, False),  # a Sunday
        ("2027-01-09", "the 9th of January", False, False),  # nobody wrote that
        ("2026-12-19", "Saturday 9 Jan", False, False),  # tomorrow
        ("2026-12-01", "Saturday 9 Jan", False, False),  # over
        ("2031-01-09", "Saturday 9 Jan", False, False),
        ("2027-13-40", "Saturday 9 Jan", False, False),
        ("1990-01-09", "saturday  9 jan", True, True),  # comes round again
    ],
)
def test_a_date_is_kept_only_when_a_message_makes_it_plain(day, said, yearly, kept):
    read = _read(
        dates=[("Maya's recital", day, said, yearly, "a")], a="The recital is Saturday 9 Jan!"
    )
    assert len(read["dates"]) == kept
    assert all("said" not in p for p in read["dates"])


def test_dates_come_with_the_read_and_can_be_put_away(client, phone, reader):
    ana = _ana(client)
    (birthday,) = _ready(client, ana)["dates"]
    assert (birthday["title"], birthday["date"]) == ("Ana's birthday", "2026-03-05")
    assert birthday["yearly"] is True
    prompt = reader.calls[-1]["messages"][1]["content"]
    assert re.search(r"^m1 \[(Mon|Tue|Wed|Thu|Fri|Sat|Sun) 20", prompt, re.MULTILINE)
    assert client.post(f"/partners/{ana}/keep-in-mind/{birthday['id']}/hide").status_code == 204
    after = client.get(f"/partners/{ana}/analysis").json()
    assert after["dates"] == []
    assert len(after["keep_in_mind"]) == 2


def test_older_dates_are_kept_until_they_pass_or_move():
    def date_(title, day, yearly=False):
        return {"id": title, "title": title, "date": day, "yearly": yearly, "cites": ["old"]}

    before = {
        "dates": [
            date_("Recital", "2099-01-09"),
            date_("Trip", "2099-02-01"),
            date_("Party", "2020-01-01"),
            date_("Birthday", "2020-03-05", yearly=True),
        ]
    }
    moved = {**date_("Recital", "2099-01-16"), "id": "new", "cites": ["new"]}
    result = {"safety": False, "keep_in_mind": [], "dates": [moved]}
    chat_analysis._carry_over(result, before, [{"message_id": "new"}])
    assert [p["id"] for p in result["dates"]] == ["new", "Trip", "Birthday"]


def test_what_matters_outlives_the_messages_a_read_covers():
    window = [{"message_id": m} for m in ("new1", "new2")]
    fresh = {"id": "a", "text": "x", "cites": ["new1"]}
    old = {"id": "b", "text": "y", "cites": ["old1"]}
    # This read could still see new2, and left the point out.
    dropped = {"id": "c", "text": "z", "cites": ["old1", "new2"]}
    result = {"safety": False, "keep_in_mind": [fresh], "dates": []}
    chat_analysis._carry_over(result, {"keep_in_mind": [dropped, old]}, window)
    assert [p["id"] for p in result["keep_in_mind"]] == ["a", "b"]
    risky = {"safety": True, "keep_in_mind": [], "dates": []}
    chat_analysis._carry_over(risky, {"keep_in_mind": [old]}, window)
    assert risky["keep_in_mind"] == []


def _carol(client) -> str:
    return client.post("/partners", json={"name": "Carol"}).json()["id"]


def _raw(client, partner_id) -> list:
    async def rows():
        cursor = await database.get_db().execute(
            "SELECT body FROM partner_notes WHERE partner_id = ?", (partner_id,)
        )
        return [bytes(row[0]) for row in await cursor.fetchall()]

    return client.portal.call(rows)


def test_your_notes_are_yours_alone_and_encrypted(client):
    carol = _carol(client)
    path = f"/partners/{carol}/notes"
    assert client.get(path).json() == {"notes": []}
    made = client.post(path, json={"text": "  Allergic to nuts "})
    assert made.status_code == 201 and made.json()["text"] == "Allergic to nuts"
    note = f"{path}/{made.json()['id']}"
    assert b"nuts" not in _raw(client, carol)[0]

    stranger = _another_browser(client)
    assert stranger.get(path).status_code == 404
    assert stranger.post(path, json={"text": "x"}).status_code == 404
    assert stranger.put(note, json={"text": "x"}).status_code == 404
    assert stranger.delete(note).status_code == 404
    # Nor through another person of your own.
    other = f"/partners/{_carol(client)}/notes/{made.json()['id']}"
    assert client.put(other, json={"text": "x"}).status_code == 404
    assert client.delete(other).status_code == 404

    assert client.put(note, json={"text": "Allergic to walnuts"}).status_code == 204
    assert [n["text"] for n in client.get(path).json()["notes"]] == ["Allergic to walnuts"]
    assert client.post(path, json={"text": "   "}).status_code == 422
    assert client.post(path, json={"text": "x" * 501}).status_code == 422
    assert client.delete(note).status_code == 204
    assert client.get(path).json() == {"notes": []}


def test_notes_have_a_limit(client, monkeypatch):
    monkeypatch.setattr(partner_notes, "MAX_NOTES", 1)
    path = f"/partners/{_carol(client)}/notes"
    assert client.post(path, json={"text": "One"}).status_code == 201
    assert client.post(path, json={"text": "Two"}).status_code == 409


def test_notes_go_with_the_person(client):
    carol = _carol(client)
    client.post(f"/partners/{carol}/notes", json={"text": "Likes tea"})
    assert client.delete(f"/partners/{carol}").status_code == 204
    assert _raw(client, carol) == []


def test_notes_survive_signing_in_and_go_with_the_account(client):
    carol = _carol(client)
    client.post(f"/partners/{carol}/notes", json={"text": "Likes tea"})
    _sign_in(client, "notes@example.com")
    assert len(client.get(f"/partners/{carol}/notes").json()["notes"]) == 1
    assert client.delete("/auth/me").status_code == 204
    assert _raw(client, carol) == []


def test_notes_are_not_kept_without_a_key(client, monkeypatch):
    carol = _carol(client)
    monkeypatch.setattr(partner_notes, "available", lambda: False)
    assert client.post(f"/partners/{carol}/notes", json={"text": "x"}).status_code == 503


@pytest.mark.parametrize(
    "day, said, words, yearly, expected",
    [
        # A birthday or an anniversary: the one to come, whatever was said.
        ("2026-01-02", "el 2 de enero", "Nuestro aniversario es el 2 de enero", True, "2027-01-02"),
        ("2026-01-09", "9 January", "Her birthday was 9 January", True, "2027-01-09"),
        # The weekday fits next year only.
        ("2026-01-09", "Saturday 9th Jan", "The recital is Saturday 9th Jan!", False, "2027-01-09"),
        ("2026-01-09", "Friday 9 Jan", "The recital, Friday 9 Jan", False, "2026-01-09"),
        # It may be a day already gone.
        ("2026-01-09", "9 January", "We moved in on 9 January", False, "2026-01-09"),
        ("2026-01-09", "9 January", "The recital is 9 January", False, "2026-01-09"),
        ("2026-11-20", "20 November", "The recital is 20 November", False, "2026-11-20"),
        # Right already, or not a slip of the year.
        ("2027-01-09", "9 January", "The recital is 9 January", False, "2027-01-09"),
        ("2026-12-28", "28 Dec", "The recital is 28 Dec", False, "2026-12-28"),
        ("1990-01-09", "9 January", "Her birthday is 9 January", True, "1990-01-09"),
        ("2026-07-20", "20 July", "Her birthday is 20 July", True, "2026-07-20"),
        # The year was said.
        ("2026-01-09", "9 January 2026", "Born 9 January 2026", True, "2026-01-09"),
        ("2026-01-09", "Saturday 9 Jan", "Saturday 9 Jan '26", False, "2026-01-09"),
        ("2026-01-09", "9/1/26", "Born 9/1/26", True, "2026-01-09"),
        # Not what the message says, or no such day.
        ("2026-01-10", "9 January", "Her birthday is 9 January", True, "2026-01-10"),
        ("2026-01-09", "9 January", "See you there", True, "2026-01-09"),
        ("not a day", "9 January", "Her birthday is 9 January", True, "not a day"),
    ],
)
def test_a_day_early_next_year_is_not_dated_this_year(day, said, words, yearly, expected):
    window = [
        {"message_id": "a", "from_me": False, "sent_at": "2026-12-24T10:00:00+00:00", "text": words}
    ]
    point = {"title": "It", "date": day, "said": said, "yearly": yearly, "cites": ["a"]}
    assert keep_rules.right_years([point], window) == [{**point, "date": expected}]


def test_a_leap_day_has_no_next_year():
    window = [
        {"message_id": "a", "from_me": False, "sent_at": "2028-12-24T10:00:00+00:00",
         "text": "The party is 29 February"}
    ]
    point = {"title": "Party", "date": "2028-02-29", "said": "29 February", "yearly": True, "cites": ["a"]}
    assert keep_rules.right_years([point], window) == [point]


def test_a_read_shows_a_january_date_in_the_right_year():
    """The date is put right before it is judged, and has the id it would
    have had if the model had given the right year."""
    window = [
        {"message_id": "a", "from_me": False, "sent_at": "2026-12-24T10:00:00+00:00",
         "text": "The recital is Saturday 9 Jan!"}
    ]

    def left(day):
        point = {"title": "Maya's recital", "date": day, "said": "Saturday 9 Jan", "yearly": False,
                 "cites": ["m1"], "health": False}
        read = chat_analysis.parse(json.dumps({"dates": [point], "safety": False}), {"m1": "a"})
        chat_analysis.check(read, window, "Ana")
        return read["dates"]

    assert left("2026-01-09") == left("2027-01-09") != []


def test_a_day_that_may_be_gone_is_not_shown_as_coming():
    window = [
        {"message_id": "a", "from_me": False, "sent_at": "2026-12-24T10:00:00+00:00",
         "text": "We moved in on 9 January, remember?"}
    ]
    point = {"title": "Moving in", "date": "2026-01-09", "said": "9 January", "yearly": False,
             "cites": ["m1"], "health": False}
    read = chat_analysis.parse(json.dumps({"dates": [point], "safety": False}), {"m1": "a"})
    chat_analysis.check(read, window, "Ana")
    assert read["dates"] == []


def test_a_day_given_in_both_years_is_kept_once():
    window = [
        {"message_id": "a", "from_me": False, "sent_at": "2026-12-24T10:00:00+00:00",
         "text": "My birthday is 9 January"}
    ]
    point = {"title": "Birthday", "said": "9 January", "yearly": True, "cites": ["m1"], "health": False}
    dates = [{**point, "date": "2026-01-09"}, {**point, "date": "2027-01-09"}]
    read = chat_analysis.parse(json.dumps({"dates": dates, "safety": False}), {"m1": "a"})
    chat_analysis.check(read, window, "Ana")
    assert [d["date"] for d in read["dates"]] == ["2027-01-09"]
