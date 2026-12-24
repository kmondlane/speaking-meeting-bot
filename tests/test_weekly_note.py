"""The weekly note (core/weekly_note.py, app/weekly_note_routes.py)."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import re
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from core import database, notify, weekly_note
from tests.test_coming_up import _ana, _chat, reader  # noqa: F401
from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    _another_browser,
    _create_talk,
    _sign_in,
    client,
    many_links,
)
from tests.test_whatsapp_import import OWNER, phone  # noqa: F401

TOKEN = "scheduler-token"
# A Monday, 09:00 UTC.
MONDAY = datetime(2030, 3, 4, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
def mail(monkeypatch):
    """Reminders on, with the mail service stood in for. Sign-in still hands
    back its link, as with no provider."""
    monkeypatch.setenv("DIADI_REMINDERS", "on")
    monkeypatch.setenv("DIADI_REMINDERS_TOKEN", TOKEN)
    monkeypatch.setenv("DIADI_APP_URL", "https://diadi.test")
    monkeypatch.setattr("app.weekly_note_routes.weekly_note.email_configured", lambda: True)
    clock = SimpleNamespace(at=MONDAY)
    monkeypatch.setattr(weekly_note, "now", lambda: clock.at)
    sent = AsyncMock(return_value=True)
    monkeypatch.setattr(notify, "send_weekly_note", sent)
    return SimpleNamespace(sent=sent, clock=clock)


def _send(client, token=TOKEN):
    return client.post("/weekly-note/send", headers={"x-reminders-token": token})


def _turn_on(client, on=True, zone="UTC"):
    return client.put("/me/weekly-note", json={"on": on, "time_zone": zone})


def _asks_for_a_call(client, **talk):
    """A call of yours where the other person has asked for the next one."""
    talk_id = _create_talk(client, **talk)
    token = client.get(f"/talks/{talk_id}").json()["invite_token"]
    from app.diadi_models import TalkStatus
    from core.talk_store import TALK_STORE

    TALK_STORE[talk_id].status = TalkStatus.ENDED
    asked = _another_browser(client).post(
        f"/talks/{talk_id}/talk-requests",
        json={"goal": "Plan the summer", "invite_token": token},
    )
    assert asked.status_code == 201, asked.text
    return talk_id


def test_off_until_turned_on_and_only_for_an_account(client, mail):
    assert client.get("/me/weekly-note").json()["available"] is False
    assert _turn_on(client).status_code == 401
    _sign_in(client, "ana@example.com")
    view = client.get("/me/weekly-note").json()
    assert (view["available"], view["on"]) == (True, False)
    _asks_for_a_call(client)
    assert _send(client).json() == {"sent": 0, "failed": 0}
    mail.sent.assert_not_called()
    assert _turn_on(client, zone="Mars/Base").status_code == 422
    assert _turn_on(client).json()["on"] is True


def test_nothing_is_offered_or_sent_with_reminders_off(client, mail, monkeypatch):
    _sign_in(client, "ana@example.com")
    _turn_on(client)
    _asks_for_a_call(client)
    monkeypatch.delenv("DIADI_REMINDERS")
    assert client.get("/me/weekly-note").json()["available"] is False
    assert _turn_on(client).status_code == 404
    assert _send(client).status_code == 404
    mail.sent.assert_not_called()
    # Turning it off is always possible.
    assert _turn_on(client, on=False).json()["on"] is False


def test_the_scheduler_needs_its_token(client, mail):
    assert _send(client, "wrong").status_code == 404
    assert client.post("/weekly-note/send").status_code == 404


def test_the_note_counts_and_names_nothing(client, mail):
    _sign_in(client, "ana@example.com")
    _turn_on(client)
    _asks_for_a_call(client, partner_name="Zebedee")
    assert _send(client).json() == {"sent": 1, "failed": 0}
    to, note, stop_link = mail.sent.call_args.args
    assert to == "ana@example.com"
    assert note["subject"] == "Something in Diadi for this week"
    assert "- 1 request for a call\n" in note["text"]
    assert "https://diadi.test/hub" in note["text"] and stop_link in note["text"]
    for private in ("Zebedee", "summer"):
        assert private not in note["subject"] + note["text"]


def test_nothing_to_say_sends_nothing(client, mail):
    _sign_in(client, "ana@example.com")
    _turn_on(client)
    assert _send(client).json() == {"sent": 0, "failed": 0}
    mail.sent.assert_not_called()


def test_only_on_monday_between_the_hours_where_they_are(client, mail):
    _sign_in(client, "ana@example.com")
    _turn_on(client, zone="America/New_York")  # 09:00 UTC is 04:00 there
    _asks_for_a_call(client)
    assert _send(client).json()["sent"] == 0
    mail.clock.at = MONDAY + timedelta(days=1, hours=5)  # Tuesday
    assert _send(client).json()["sent"] == 0
    mail.clock.at = MONDAY + timedelta(hours=5)  # Monday 09:00 there
    assert _send(client).json()["sent"] == 1


def test_one_a_week_even_after_a_restart_or_switching_it_off_and_on(client, mail):
    _sign_in(client, "ana@example.com")
    _turn_on(client)
    _asks_for_a_call(client)
    assert _send(client).json()["sent"] == 1
    assert _send(client).json()["sent"] == 0
    _turn_on(client, on=False)
    _turn_on(client)

    async def reopen():
        await database.close_db()
        await database.init_db()

    client.portal.call(reopen)
    mail.clock.at = MONDAY + timedelta(hours=8)
    assert _send(client).json()["sent"] == 0
    mail.clock.at = MONDAY + timedelta(days=7)
    assert _send(client).json()["sent"] == 1
    keys = [c.kwargs["idempotency_key"] for c in mail.sent.call_args_list]
    assert keys[0].endswith("2030-W10") and keys[1].endswith("2030-W11")


def test_a_failed_send_is_tried_again(client, mail):
    _sign_in(client, "ana@example.com")
    _turn_on(client)
    _asks_for_a_call(client)
    mail.sent.return_value = False
    assert _send(client).json() == {"sent": 0, "failed": 1}
    mail.sent.side_effect = RuntimeError("down")
    assert _send(client).json() == {"sent": 0, "failed": 1}
    mail.sent.side_effect, mail.sent.return_value = None, True
    assert _send(client).json() == {"sent": 1, "failed": 0}


def test_someone_heard_to_be_unsafe_on_a_call_is_left_out(client, mail):
    _sign_in(client, "ana@example.com")
    _turn_on(client)
    talk_id = _asks_for_a_call(client)
    from core.talk_store import TALK_STORE

    TALK_STORE[talk_id].intervention_counts["safety"] = 1
    assert _send(client).json() == {"sent": 0, "failed": 0}


def test_a_quiet_person_counts_until_muted_or_at_risk(client, phone, reader, mail):
    ana = _ana(client, phone, _chat([2] * 10, since=timedelta(days=12)))
    # The chat is current by the real clock, so only the sending day is made up.
    mail.clock.at = datetime.now(timezone.utc)
    _turn_on(client)
    with patch.object(weekly_note, "due_week", lambda *_: "2030-W10"):
        client.put(f"/partners/{ana}/suggestions/muted", json={"muted": True})
        assert _send(client).json()["sent"] == 0
    client.put(f"/partners/{ana}/suggestions/muted", json={"muted": False})
    with patch.object(weekly_note, "due_week", lambda *_: "2030-W11"):
        assert _send(client).json()["sent"] == 1
    assert "1 person it's been quiet with" in mail.sent.call_args.args[1]["text"]
    with patch("core.chat_analysis.for_coming_up", AsyncMock(return_value={"safety": True})):
        with patch.object(weekly_note, "due_week", lambda *_: "2030-W12"):
            assert _send(client).json()["sent"] == 0


def test_the_stop_link_asks_first_and_works_signed_out(client, mail):
    _sign_in(client, "ana@example.com")
    _turn_on(client)
    _asks_for_a_call(client)
    _send(client)
    link = mail.sent.call_args.args[2]
    assert link.startswith("https://diadi.test/api/weekly-note/stop?token=")
    path = link.split("/api", 1)[1]
    visitor = _another_browser(client)
    opened = visitor.get(path)
    assert opened.status_code == 200 and '<form method="post">' in opened.text
    assert not opened.headers.get("set-cookie")
    assert client.get("/me/weekly-note").json()["on"] is True  # a scanner stops nothing
    # As a mail program's one-click unsubscribe posts it.
    stopped = visitor.post(path, data={"List-Unsubscribe": "One-Click"})
    assert stopped.status_code == 200 and "Stopped" in stopped.text
    assert client.get("/me/weekly-note").json()["on"] is False
    assert visitor.post("/weekly-note/stop?token=nonsense").status_code == 404

    async def kept():
        cursor = await database.get_db().execute("SELECT * FROM weekly_note_stops")
        return [tuple(row) for row in await cursor.fetchall()]

    token = re.search(r"token=(.+)", link).group(1)
    assert token not in str(client.portal.call(kept))


def test_deleting_the_account_removes_the_note(client, mail):
    _sign_in(client, "ana@example.com")
    _turn_on(client)
    _asks_for_a_call(client)
    _send(client)
    assert client.delete("/auth/me").status_code == 204

    async def rows():
        db = database.get_db()
        out = []
        for table in ("weekly_notes", "weekly_note_stops"):
            cursor = await db.execute(f"SELECT COUNT(*) FROM {table}")
            out.append((await cursor.fetchone())[0])
        return out

    assert client.portal.call(rows) == [0, 0]


@pytest.mark.parametrize(
    "day, yearly, today, expected",
    [
        ("2030-03-09", False, date(2030, 3, 4), date(2030, 3, 9)),
        ("2030-03-01", False, date(2030, 3, 4), None),
        ("1990-01-02", True, date(2030, 12, 30), date(2031, 1, 2)),
        ("2028-02-29", True, date(2030, 2, 1), date(2030, 2, 28)),
    ],
)
def test_the_next_time_a_date_comes(day, yearly, today, expected):
    assert weekly_note.next_time(day, yearly, today) == expected


def test_only_dates_quiet_messages_and_requests_are_counted():
    def item(type, **fields):
        return SimpleNamespace(type=type, **{"kind": None, "date": None, **fields})

    items = [
        item("date", date="2030-03-11", yearly=False),  # in 7 days
        item("date", date="2030-03-12", yearly=False),  # in 8
        item("insight"),
        item("call"),
        item("open_thread", kind="goal"),
        item("open_thread", kind="message"),
        item("drifting"),
        item("drifting"),
    ]
    assert weekly_note.counts_of(items, date(2030, 3, 4)) == {
        "dates": 1,
        "quiet": 2,
        "messages": 1,
    }


def test_the_mail_service_gets_the_unsubscribe_headers_and_key(monkeypatch):
    import asyncio

    monkeypatch.setenv("RESEND_API_KEY", "k")
    monkeypatch.setenv("DIADI_EMAIL_FROM", "Diadi <hello@example.com>")
    seen = AsyncMock(return_value=True)
    monkeypatch.setattr(notify, "_send", seen)
    message = {"subject": "s", "text": "t"}
    asyncio.run(notify.send_weekly_note("a@example.com", message, "https://x/stop", "key"))
    assert seen.call_args.kwargs == {
        "mail_headers": {
            "List-Unsubscribe": "<https://x/stop>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
        "idempotency_key": "key",
    }
