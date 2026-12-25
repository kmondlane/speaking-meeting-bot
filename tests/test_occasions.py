"""A holiday's page: who you wished well, and who wished you
(core/occasions.py, core/greetings.py, app/occasion_routes.py).

Names and messages are made up."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

from datetime import date, datetime, timedelta, timezone

import pytest

from core import chat_analysis, chat_reactions, chat_store, database, greetings, moments, occasions
from core.whatsapp_gateway import ChatMessage, Reaction
from tests.test_coming_up import reader  # noqa: F401  (fixtures)
from tests.test_coming_up import _ana as _bring_in
from tests.test_diadi_flow import _another_browser, _sign_in, client  # noqa: F401
from tests.test_whatsapp_import import OWNER, phone  # noqa: F401

ZONE = "America/New_York"
# 4 PM on Christmas Day in New York.
CHRISTMAS_DAY = datetime(2026, 12, 25, 21, 0, tzinfo=timezone.utc)
PAGE = "christmas-2026"
HELLO = [
    ChatMessage("h1", False, "2026-12-01T10:00:00+00:00", "Did you find the ladder?"),
    ChatMessage("h2", True, "2026-12-01T10:05:00+00:00", "Yes, behind the shed"),
    ChatMessage("h3", False, "2026-12-01T10:06:00+00:00", "Of course it was"),
]


def _at(hours_ago: float) -> str:
    return (CHRISTMAS_DAY - timedelta(hours=hours_ago)).isoformat()


@pytest.fixture
def christmas(client, monkeypatch):
    monkeypatch.setattr(moments, "now", lambda: CHRISTMAS_DAY)
    client.headers["X-Diadi-Time-Zone"] = ZONE
    yield client
    client.headers.pop("X-Diadi-Time-Zone", None)


def _page(client) -> dict:
    response = client.get(f"/occasions/{PAGE}")
    assert response.status_code == 200, response.text
    return response.json()


def _person(client, name="Ana") -> dict:
    return next(p for p in _page(client)["people"] if p["name"] == name)


def _mark(client, partner_id, mark, page=PAGE):
    return client.put(f"/occasions/{page}/people/{partner_id}", json={"mark": mark})


def _save(client, partner_id, *messages):
    client.portal.call(chat_store.save_messages, partner_id, list(messages))


# --- The words ------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Merry Christmas!",
        "MERRYYYY CHRISTMASSS",
        "Merry 🎄 Christmas",
        "_Merry Christmas_ you lot",
        "merry X-mas",
        "Happy holidays!!",
        "Season's greetings",
        "Compliments of the season",
        "Hope you had a lovely Christmas",
        "Hope you're having a great Xmas",
        "Hope you and the kids have a wonderful Christmas",
        "Wishing you and yours a peaceful Christmas",
        "Feliz Navidad",
        "Joyeux Noël",
        "Fröhliche Weihnachten",
        "Buon Natale!",
        "Geseënde Kersfees",
        "С Рождеством!",
        "メリークリスマス！",
        "Gledelig jul",
        "Happpy Christmas",
        "Happy Holiday!",
        "Hope you had an awesome Christmas",
        "Hope your Christmas was lovely",
        "Just wanted to say Merry Christmas!",
        "Sorry I forgot to say merry christmas",
        "Love you, have a great Christmas",
        "Thanks for the card and have a lovely Christmas",
        "> Merry Christmas Sam\nMerry Christmas to you too",
    ],
)
def test_a_christmas_greeting_is_recognised(text):
    assert greetings.says(text, greetings.CHRISTMAS)


@pytest.mark.parametrize(
    "text",
    [
        "Did you have a good Christmas?",
        "What are you doing for Christmas?",
        "I had a great Christmas",
        "See you after Christmas",
        "Hope you can make it to Christmas dinner",
        "So happy! Holidays start today",
        "Happy birthday!",
        "Happy New Year!",
        "Did you guys have a good Christmas?",
        "Did the kids have a lovely Christmas?",
        "Did you enjoy your Christmas?",
        "Have a good Christmas?",
        "I didn't have a good Christmas",
        "We always have a great Christmas",
        "I enjoy Christmas so much",
        "I have a great Christmas gift for you",
        "You have a lovely Christmas tree",
        "Hope your Christmas shopping is done",
        "Did you say merry Christmas to the neighbours?",
        "I haven't said merry Christmas to anyone yet",
        "So happy, Christmas is finally here",
        "I'm so happy Christmas is here",
        "Tell your parents merry Christmas from me",
        "Please say Merry Christmas to your mum for me",
        "Merry Christmas to me 😂",
        "Not much of a merry Christmas this year",
        "Happy everything went ok",
        "Really happy holidays are finally here",
        # Theirs, quoted above an answer, isn't yours.
        "> Merry Christmas Sam\nthanks!",
    ],
)
def test_talking_about_christmas_is_no_greeting(text):
    assert not greetings.says(text, greetings.CHRISTMAS)


def test_a_new_year_greeting_counts_beside_a_christmas_one():
    text = "Merry Christmas and a happy New Year!"
    assert greetings.says(text, greetings.CHRISTMAS)
    assert greetings.says(text, greetings.NEW_YEAR)
    assert greetings.says("Happy 2027!", greetings.NEW_YEAR)
    for text in ("HNY", "あけましておめでとう", "Have a great new year"):
        assert greetings.says(text, greetings.NEW_YEAR), text
    for text in ("What are your new year plans", "I have a great new year resolution"):
        assert not greetings.says(text, greetings.NEW_YEAR), text


def test_giving_a_greeting_back():
    for text in (
        "You too!", "You tooo ❤️", "u too x", "Same to you", "And to you and the family",
        "Likewise", "Thanks, and you!", "Você também", "Toi aussi",
    ):
        assert greetings.returns(text), text
    for text in (
        "Thank you", "thanks!", "I'm well, and you?", "Love you too", "See you too",
        "Can you also send me the address?", "Good to hear from you too", "Did you also get snow?",
    ):
        assert not greetings.returns(text), text


# --- When a page is open -----------------------------------------------------------


def _open(day: date) -> list[str]:
    return [found.id for found in occasions.open_on(day)]


def test_each_page_opens_around_its_own_day():
    assert _open(date(2026, 12, 17)) == []
    assert _open(date(2026, 12, 18)) == ["christmas-2026"]
    assert _open(date(2026, 12, 28)) == ["christmas-2026"]
    assert _open(date(2026, 12, 29)) == ["new-year-2027"]
    assert _open(date(2027, 1, 7)) == ["new-year-2027"]
    assert _open(date(2027, 1, 8)) == []


def test_the_greetings_to_choose_from_move_on_with_the_day():
    (found,) = occasions.open_on(date(2026, 12, 25))
    assert found.greetings(date(2026, 12, 26))[0] == "Merry Christmas"
    late = found.greetings(date(2026, 12, 27))
    assert late and not any("merry" in greeting.lower() for greeting in late)


def test_the_day_is_the_readers_own(client, monkeypatch):
    # Already the 29th in Sydney, still the 28th in New York.
    monkeypatch.setattr(moments, "now", lambda: datetime(2026, 12, 28, 20, 0, tzinfo=timezone.utc))
    client.post("/partners", json={"name": "Sam"})
    for zone, page in (("Australia/Sydney", "new-year-2027"), (ZONE, PAGE)):
        found = client.get("/occasions", headers={"X-Diadi-Time-Zone": zone}).json()["occasions"]
        assert [o["id"] for o in found] == [page]


# --- Who stands where ---------------------------------------------------------------


def test_no_banner_without_anyone_to_wish(christmas):
    assert christmas.get("/occasions").json() == {"occasions": []}


def test_your_own_greeting_ticks_itself(christmas, phone, reader):
    ana = _bring_in(christmas, phone, HELLO)
    assert _person(christmas)["said"] is False
    _save(christmas, ana, ChatMessage("x1", True, _at(1), "Merry Christmas Ana! 🎄"))
    person = _person(christmas)
    assert (person["said"], person["said_by"], person["said_at"]) == (True, "message", _at(1))
    (banner,) = christmas.get("/occasions").json()["occasions"]
    assert (banner["said_count"], banner["people_count"], banner["waiting_count"]) == (1, 1, 0)


def test_last_years_greeting_does_not_count(christmas, phone, reader):
    old = ChatMessage("old", True, "2025-12-25T10:00:00+00:00", "Merry Christmas!")
    _bring_in(christmas, phone, [old, *HELLO])
    assert _person(christmas)["said"] is False


def test_someone_who_wished_you_waits_until_you_answer(christmas, phone, reader):
    theirs = ChatMessage("t1", False, _at(3), "Merry Christmas! Love to all of you")
    ana = _bring_in(christmas, phone, [*HELLO, theirs])
    person = _person(christmas)
    assert person["waiting"] is True and person["wished_you_at"] == _at(3)
    # An answer that isn't a greeting: they aren't waiting, and aren't wished.
    _save(christmas, ana, ChatMessage("a1", True, _at(2), "Thanks! Is the oven still broken?"))
    person = _person(christmas)
    assert (person["waiting"], person["said"]) == (False, False)
    _save(christmas, ana, ChatMessage("a2", True, _at(1), "And you too!"))
    assert _person(christmas)["said"] is True


def test_you_too_is_a_greeting_only_after_theirs():
    yours = {"from_me": True, "sent_at": _at(2), "text": "You too, drive safe"}
    theirs = {"from_me": False, "sent_at": _at(1), "text": "Merry Christmas"}
    assert occasions.greeted([yours, theirs], greetings.CHRISTMAS) == (None, theirs)
    later = {**yours, "sent_at": (CHRISTMAS_DAY + timedelta(days=4)).isoformat()}
    assert occasions.greeted([theirs, later], greetings.CHRISTMAS) == (None, theirs)


def test_todays_greeting_counts_though_an_earlier_one_was_answered(christmas, phone, reader):
    ana = _bring_in(
        christmas,
        phone,
        [
            *HELLO,
            ChatMessage("e1", False, _at(7 * 24), "Happy holidays if I don't see you!"),
            ChatMessage("e2", True, _at(7 * 24 - 1), "Thank you, safe trip"),
            ChatMessage("t1", False, _at(3), "Merry Christmas!! Love to you all"),
        ],
    )
    person = _person(christmas)
    assert person["waiting"] is True and person["wished_you_at"] == _at(3)
    _save(christmas, ana, ChatMessage("a1", True, _at(1), "You too!"))
    assert _person(christmas)["said"] is True


def test_a_heart_on_what_they_sent_after_it_is_an_answer(christmas, phone, reader):
    ana = _bring_in(
        christmas,
        phone,
        [
            *HELLO,
            ChatMessage("t1", False, _at(3), "Merry Christmas!"),
            ChatMessage("t2", False, _at(2.9), "Look at the tree this year"),
        ],
    )
    assert _person(christmas)["waiting"] is True
    christmas.portal.call(chat_reactions.save, ana, [Reaction("t2", True, "\u2764\ufe0f", _at(2))])
    assert _person(christmas)["waiting"] is False


def test_a_reaction_to_theirs_is_an_answer(christmas, phone, reader):
    ana = _bring_in(christmas, phone, [*HELLO, ChatMessage("t1", False, _at(3), "Merry Christmas!")])
    assert _person(christmas)["waiting"] is True
    christmas.portal.call(chat_reactions.save, ana, [Reaction("t1", True, "\u2764\ufe0f", _at(2))])
    assert _person(christmas)["waiting"] is False


def test_nobody_is_said_to_wait_in_a_chat_that_is_not_current(christmas, phone, reader, monkeypatch):
    _bring_in(christmas, phone, [*HELLO, ChatMessage("t1", False, _at(3), "Merry Christmas!")])
    monkeypatch.setenv("DIADI_LIVE_SYNC", "off")
    person = _person(christmas)
    assert person["waiting"] is False and person["wished_you_at"] == _at(3)


def test_nothing_is_said_of_someone_who_may_be_at_risk(christmas, phone, reader):
    reader.extra = {"safety": True}
    _bring_in(christmas, phone, [*HELLO, ChatMessage("t1", False, _at(3), "Merry Christmas!")])
    person = _person(christmas)
    assert person["waiting"] is False and person["wished_you_at"] is None


def test_no_nudge_while_suggestions_are_muted(christmas, phone, reader):
    ana = _bring_in(christmas, phone, [*HELLO, ChatMessage("t1", False, _at(3), "Merry Christmas!")])
    christmas.put(f"/partners/{ana}/suggestions/muted", json={"muted": True})
    assert _person(christmas)["waiting"] is False


def test_no_chat_is_read_while_reading_is_switched_off(christmas, phone, reader, monkeypatch):
    ana = _bring_in(christmas, phone, [*HELLO, ChatMessage("x1", True, _at(1), "Merry Christmas!")])
    monkeypatch.setenv("DIADI_CHAT_ANALYSIS", "off")
    assert chat_analysis.analysis_enabled() is False
    assert _person(christmas)["said"] is False
    assert _mark(christmas, ana, "said").status_code == 204
    assert _person(christmas)["said"] is True


def test_the_ones_you_write_with_most_come_first(christmas, phone, reader):
    christmas.post("/partners", json={"name": "Aaron"})
    _bring_in(christmas, phone, HELLO)
    assert [p["name"] for p in _page(christmas)["people"]] == ["Ana", "Aaron"]


# --- What you mark ------------------------------------------------------------------


def test_marking_someone_by_hand_and_taking_it_back(christmas):
    sam = christmas.post("/partners", json={"name": "Sam", "tags": ["Friend"]}).json()["id"]
    assert _mark(christmas, sam, "said").status_code == 204
    person = _person(christmas, "Sam")
    assert (person["said"], person["said_by"], person["tags"]) == (True, "you", ["Friend"])
    _mark(christmas, sam, "not_said")
    assert _person(christmas, "Sam")["said"] is False
    _mark(christmas, sam, "skipped")
    assert _person(christmas, "Sam")["skipped"] is True
    assert _page(christmas)["people_count"] == 0


def test_a_greeting_taken_back_stays_back_until_you_write_another(
    christmas, phone, reader, monkeypatch
):
    ana = _bring_in(christmas, phone, [*HELLO, ChatMessage("x1", True, _at(1), "Merry Christmas!")])
    _mark(christmas, ana, "not_said")
    assert _person(christmas)["said"] is False
    after = (CHRISTMAS_DAY + timedelta(minutes=5)).isoformat()
    _save(christmas, ana, ChatMessage("x2", True, after, "Merry Christmas, properly this time"))
    assert _person(christmas)["said_by"] == "message"


def test_a_mark_moves_the_stamp_so_other_screens_follow(christmas):
    sam = christmas.post("/partners", json={"name": "Sam"}).json()["id"]
    before = christmas.get("/people/changes").json()["stamp"]
    _mark(christmas, sam, "said")
    assert christmas.get("/people/changes").json()["stamp"] != before


def test_marks_go_with_the_person(christmas):
    sam = christmas.post("/partners", json={"name": "Sam"}).json()["id"]
    _mark(christmas, sam, "said")
    assert christmas.delete(f"/partners/{sam}").status_code == 204

    async def left():
        cursor = await database.get_db().execute("SELECT COUNT(*) FROM occasion_marks")
        return (await cursor.fetchone())[0]

    assert christmas.portal.call(left) == 0


def test_it_is_yours_alone(christmas):
    sam = christmas.post("/partners", json={"name": "Sam"}).json()["id"]
    other = _another_browser(christmas)
    other.headers["X-Diadi-Time-Zone"] = ZONE
    assert other.get(f"/occasions/{PAGE}").json()["people"] == []
    assert _mark(other, sam, "said").status_code == 404
    assert _person(christmas, "Sam")["said"] is False


def test_a_page_that_is_not_open_is_not_there(christmas):
    _sign_in(christmas, OWNER)
    sam = christmas.post("/partners", json={"name": "Sam"}).json()["id"]
    for page in ("christmas-2025", "new-year-2027", "nothing", "christmas-2026-"):
        assert christmas.get(f"/occasions/{page}").status_code == 404, page
        assert _mark(christmas, sam, "said", page).status_code == 404, page
    assert _mark(christmas, sam, "maybe").status_code == 422
