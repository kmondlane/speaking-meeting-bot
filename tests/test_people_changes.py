"""The screens find out when a status may have changed (core/people_changes.py).

A message kept by live sync, a read finishing or the re-read after the
questions change all move one mark, GET /people/changes. Home, People, a
person's page and Coming up ask for it often and fetch again only when it
moved, so none of them shows a status the others no longer do.
"""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import json
from datetime import datetime, timezone

from core import chat_analysis, live_sync, people_changes
from core.whatsapp_gateway import ChatMessage
from tests.test_chat_analysis import _ana, _ready, model  # noqa: F401
from tests.test_diadi_flow import (  # noqa: F401  (fixtures)
    _another_browser,
    _sign_in,
    client,
)
from tests.test_live_sync import ANA, _event, _kept, live  # noqa: F401
from tests.test_whatsapp_import import phone  # noqa: F401


def _stamp(client) -> str:
    answer = client.get("/people/changes")
    assert answer.status_code == 200, answer.text
    return answer.json()["stamp"]


def _settled(client) -> None:
    """Live sync's look has finished, and so has the read it started."""
    client.portal.call(live_sync.wait)
    client.portal.call(chat_analysis.wait)


def _same_everywhere(client, partner_id: str) -> dict:
    """The person's status on the list (Home and People) and on their page."""
    (listed,) = [p for p in client.get("/partners").json()["partners"] if p["id"] == partner_id]
    page = client.get(f"/partners/{partner_id}").json()
    for key in ("status", "label", "reason", "trend", "drifting"):
        assert listed["health"][key] == page["health"][key], key
    return page["health"]


def test_the_mark_stays_put_while_nothing_changes_and_costs_no_read(client, phone, model):
    ana = _ana(client)
    _ready(client, ana)
    calls = len(model.calls)
    first = _stamp(client)
    for _ in range(5):
        assert _stamp(client) == first
    assert len(model.calls) == calls
    assert not chat_analysis.running(ana)


def test_a_message_kept_by_live_sync_moves_the_mark_and_the_status_follows(
    client, phone, model, live, monkeypatch
):
    ana = _ana(client)
    _ready(client, ana)
    monkeypatch.setattr(chat_analysis, "REREAD_SECONDS", 0)
    before = _stamp(client)
    _same_everywhere(client, ana)

    phone.messages[ANA].append(
        ChatMessage("m4", False, "2026-03-04T08:00:00+00:00", "Friday works for me")
    )
    assert _event(client) == "chat will be read"
    _kept(client, ana, 4)
    _settled(client)
    # Nobody opened the person's page, and the mark moved anyway.
    after = _stamp(client)
    assert after != before
    assert len(model.calls) == 2
    # The list and the person's page agree on the new status and its reason.
    _same_everywhere(client, ana)
    assert _stamp(client) == after


def test_the_end_of_a_read_moves_the_mark(client, phone, model, monkeypatch):
    import asyncio

    gate = asyncio.Event()
    asked = model.create

    async def slow(**kwargs):
        await gate.wait()
        return await asked(**kwargs)

    monkeypatch.setattr(model, "create", slow)
    ana = _ana(client)
    reading = _stamp(client)
    assert chat_analysis.running(ana)
    client.portal.call(gate.set)
    _ready(client, ana)
    assert _stamp(client) != reading


def test_the_re_read_after_the_questions_change_moves_the_mark(client, phone, model, monkeypatch):
    ana = _ana(client)
    _ready(client, ana)
    before = _stamp(client)
    monkeypatch.setattr(chat_analysis, "VERSION", chat_analysis.VERSION + 1)
    monkeypatch.setattr(chat_analysis, "REREAD_SECONDS", 0)
    # Asking for the mark never starts the re-read; the lists do (#75).
    assert _stamp(client) == before
    assert len(model.calls) == 1
    client.get("/partners")
    _ready(client, ana)
    assert len(model.calls) == 2
    assert _stamp(client) != before


def test_a_burst_of_messages_while_every_screen_is_open_reads_the_chat_once(
    client, phone, model, live, monkeypatch
):
    """Screens fetching again whenever the mark moves must not cost a read
    each: one read per REREAD_SECONDS, whoever asks, still holds."""
    ana = _ana(client)
    _ready(client, ana)
    monkeypatch.setattr(chat_analysis, "REREAD_SECONDS", 300)
    stamps = {_stamp(client)}
    for n in range(4, 9):
        phone.messages[ANA].append(
            ChatMessage(f"m{n}", n % 2 == 0, f"2026-03-04T08:0{n}:00+00:00", f"Message {n}")
        )
        _event(client)
        _kept(client, ana, n)
        client.portal.call(live_sync.wait)
        # What Home, People, the person's page and Coming up ask for.
        stamps.add(_stamp(client))
        client.get("/partners")
        client.get("/chats/glances")
        client.get(f"/partners/{ana}")
        client.get(f"/partners/{ana}/analysis")
        client.get("/coming-up")
    # Each message moved the mark, so every screen fetched again ...
    assert len(stamps) == 6
    # ... and none of it read the chat: the read waits its turn, once.
    assert len(model.calls) == 1
    assert len(chat_analysis._later) == 1

    # Its turn comes: one read, of everything that arrived.
    async def turn_now():
        for task in list(chat_analysis._later.values()):
            task.cancel()
        chat_analysis._later.clear()

    client.portal.call(turn_now)
    monkeypatch.setattr(chat_analysis, "REREAD_SECONDS", 0)
    client.portal.call(chat_analysis.soon, ana)
    _settled(client)
    assert len(model.calls) == 2
    assert "Message 8" in model.calls[1]["messages"][1]["content"]


def test_the_mark_is_the_owners_alone(client, phone, model, live, monkeypatch):
    # The mark also moves with the hour: hold the clock, or this fails
    # whenever the hour turns between the two looks.
    started = datetime.now(timezone.utc)

    class Held(datetime):
        @classmethod
        def now(cls, tz=None):
            return started

    monkeypatch.setattr(people_changes, "datetime", Held)
    # And don't wait out the real delay before the chat is read again.
    monkeypatch.setattr(chat_analysis, "REREAD_SECONDS", 0)
    ana = _ana(client)
    _ready(client, ana)
    other = _another_browser(client)
    _sign_in(other, "stranger@example.com")
    theirs = _stamp(other)
    phone.messages[ANA].append(ChatMessage("m4", False, "2026-03-04T08:00:00+00:00", "Hi"))
    _event(client)
    _kept(client, ana, 4)
    _settled(client)
    # Someone else's chat moving changes nothing for them, and the mark is
    # only a mark: no name, count or time in it.
    assert _stamp(other) == theirs
    body = client.get("/people/changes").json()
    assert set(body) == {"stamp"}
    assert "Ana" not in json.dumps(body) and "2026" not in json.dumps(body)


def test_no_status_for_someone_who_may_be_at_risk_on_every_screen(client, phone, model):
    create = model.create

    async def risky(**kwargs):
        answer = await create(**kwargs)
        message = answer.choices[0].message
        message.content = json.dumps({**json.loads(message.content), "safety": True})
        return answer

    model.create = risky
    ana = _ana(client)
    _ready(client, ana)
    health = _same_everywhere(client, ana)
    assert health["status"] == "not_shown"


def test_hiding_an_open_point_moves_the_mark(client, phone, model):
    """An open point hidden on the person's page changes what is still open,
    so Home and People (and other tabs) must fetch again too."""
    from core import database

    ana = _ana(client)
    _ready(client, ana)
    before = _stamp(client)

    async def hide():
        db = database.get_db()
        await db.execute(
            "INSERT INTO chat_suggestion_marks (partner_id, suggestion_id, action, at) "
            "VALUES (?, ?, 'hidden', ?)",
            (ana, "open-1", "2026-03-04T08:00:00+00:00"),
        )
        await db.commit()

    client.portal.call(hide)
    assert _stamp(client) != before
    assert len(model.calls) == 1


def test_a_chat_no_longer_current_moves_the_mark_within_the_hour(
    client, phone, model, monkeypatch
):
    """The phone stopping answering lapses "current" after a few sweeps; the
    mark follows then, not at the next hour."""
    from core import health

    ana = _ana(client)
    _ready(client, ana)
    monkeypatch.setattr(health, "is_current", lambda row, imported, now: True)
    current = _stamp(client)
    assert _stamp(client) == current
    monkeypatch.setattr(health, "is_current", lambda row, imported, now: False)
    assert _stamp(client) != current


def test_a_calls_summary_arriving_moves_the_mark(client, monkeypatch):
    """A call's status counts its agreements, which come with the summary
    after the call ended; the mark moves when it lands, also for calls the
    owner was invited to."""
    from types import SimpleNamespace

    from app import diadi_access
    from core import talk_store

    talk = SimpleNamespace(
        id="t1",
        status=SimpleNamespace(value="ended"),
        remembered_by=[],
        check_ins=[],
        follow_ups=[],
    )

    async def people(session_id, account_id):
        return {"i_someone": ([talk], {"t1": "invitee"})}

    summary = {"value": None}

    async def get_summary(talk_id):
        return summary["value"]

    monkeypatch.setattr(diadi_access, "people", people)
    monkeypatch.setattr(talk_store, "get_summary_async", get_summary)
    before = _stamp(client)
    summary["value"] = SimpleNamespace(fallback=False)
    after = _stamp(client)
    assert after != before
    assert _stamp(client) == after

def test_adding_or_retagging_someone_moves_the_mark(client):
    """Home draws a circle only for the kinds of relationship someone is in,
    so a new person or a changed tag must reach it without a reload: both
    move the mark, and a type taken away moves it again."""
    _sign_in(client, "ana@example.com")
    first = _stamp(client)

    made = client.post("/partners", json={"name": "Dana", "tags": ["Family"]})
    assert made.status_code == 201, made.text
    dana = made.json()["id"]
    added = _stamp(client)
    assert added != first

    both = client.put(
        f"/partners/{dana}/relationship",
        json={"relationship_context": "", "tags": ["Family", "Co-Parent"]},
    )
    assert both.status_code == 200, both.text
    assert both.json()["tags"] == ["Family", "Co-Parent"]
    retagged = _stamp(client)
    assert retagged not in (first, added)

    none = client.put(
        f"/partners/{dana}/relationship", json={"relationship_context": "", "tags": []}
    )
    assert none.status_code == 200, none.text
    (listed,) = client.get("/partners").json()["partners"]
    assert listed["tags"] == []
    assert _stamp(client) not in (first, added, retagged)


def test_a_goal_kept_or_put_away_moves_the_mark(client):
    """Each person's page shows the goals with them (and "Add goal"). Keeping
    one, or putting it away, from another tab or device shows there without a
    reload: the mark moves, and the page fetches ["goals"] again."""
    carol = client.post("/partners", json={"name": "Carol"}).json()["id"]
    before = _stamp(client)
    assert _stamp(client) == before

    answer = client.post("/goals/saved", json={"partner_id": carol, "goal": "Cook together"})
    assert answer.status_code == 204, answer.text
    kept = _stamp(client)
    assert kept != before
    (goal,) = [g for g in client.get("/goals").json()["goals"] if g["partner_id"] == carol]
    assert (goal["goal"], goal["stage"]) == ("Cook together", "saved")

    assert client.delete(f"/goals/saved/{goal['id']}").status_code == 204
    assert _stamp(client) not in (before, kept)
