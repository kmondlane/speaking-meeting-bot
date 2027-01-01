""" "This doesn't look right": on the insight, the status and its reasons."""

# ruff: noqa: F811  (pytest fixtures imported from other tests)

import json
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from core import chat_analysis, health
from core.whatsapp_gateway import ChatMessage
from tests.test_chat_analysis import _ready, few_messages_will_do
from tests.test_diadi_flow import (  # noqa: F401
    MEETING_URL,
    _another_browser,
    _create_talk,
    client,
)
from tests.test_message_drafts import ANA, CHAT, _ana
from tests.test_whatsapp_import import phone  # noqa: F401


class Reader:
    """A read with an insight and one tense moment."""

    def __init__(self):
        self.safety = False
        self.warm = False
        self.insight = "You plan things together."
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **kwargs):
        ids = re.findall(r"^(m\d+) ", kwargs["messages"][1]["content"], re.MULTILINE)
        answer = {
            "insight": {"text": self.insight, "cites": ids[1:2]},
            "standing": {
                "tense": [
                    {"text": "You were sharp.", "cites": ids[2:3], "settled": False,
                     "health": False}
                ],
            },
            "safety": self.safety,
        }
        if self.warm:
            answer["standing"] = {"warm": [{"text": "Kind words.", "cites": ids[-2:], "health": False}]}
        message = SimpleNamespace(content=json.dumps(answer))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


@pytest.fixture
def reader(monkeypatch, phone):
    fake = Reader()
    monkeypatch.setattr(chat_analysis, "client", fake)
    monkeypatch.delenv("DIADI_CHAT_ANALYSIS", raising=False)
    few_messages_will_do(monkeypatch)
    # Answered, so that the tense moment is the only concern.
    answer = ChatMessage("a7", True, "2026-12-16T09:00:00+00:00", "I will, see you then")
    phone.messages[ANA] = [*CHAT, answer]
    yield fake
    chat_analysis._tasks.clear()


def _health(client, ana) -> dict:
    return client.get(f"/partners/{ana}").json()["health"]


def _again(client, ana) -> dict:
    """Read the chat again, whatever the ten minutes say."""
    from core import database

    async def reread():
        db = database.get_db()
        await db.execute("UPDATE chat_analyses SET attempted_at = NULL, fingerprint = ''")
        await db.commit()

    client.portal.call(reread)
    client.get(f"/partners/{ana}/analysis")
    client.portal.call(chat_analysis.wait)
    return _ready(client, ana)


def _glance(client, ana) -> dict:
    people = client.get("/chats/glances").json()["people"]
    return next(p for p in people if p["partner_id"] == ana)


def _insights_coming(client) -> list:
    return [i for i in client.get("/coming-up").json()["items"] if i["type"] == "insight"]


def test_a_marked_insight_goes_everywhere_and_stays_gone(client, phone, reader):
    ana = _ana(client)
    insight = _ready(client, ana)["insight"]
    assert _glance(client, ana)["insight"] == reader.insight
    assert [i["title"] for i in _insights_coming(client)] == [reader.insight]
    path = f"/partners/{ana}/keep-in-mind/{insight['id']}/hide"
    assert _another_browser(client).post(path).status_code == 404
    assert client.post(path).status_code == 204
    assert _ready(client, ana)["insight"] is None
    assert _glance(client, ana)["insight"] is None
    assert _insights_coming(client) == []
    # Seeing it from a page still open doesn't bring it back.
    client.post(f"/coming-up/{ana}/insights/{insight['id']}/seen")
    assert _ready(client, ana)["insight"] is None
    # The same messages, worded differently by a later read.
    reader.insight = "Plans come up between you."
    assert _again(client, ana)["insight"] is None
    assert client.delete(path).status_code == 204
    assert _ready(client, ana)["insight"]["text"] == reader.insight


def test_a_marked_reason_stops_counting_until_undone(client, phone, reader):
    ana = _ana(client)
    _ready(client, ana)
    before = _health(client, ana)
    assert before["status"] == "needs_care"
    reason = next(r for r in before["reasons"] if r["signal"] == "tone")
    assert reason["counts"] is True
    path = f"/partners/{ana}/status/{reason['id']}/not-right"
    assert _another_browser(client).post(path).status_code == 404
    assert client.post(path).status_code == 204
    after = _health(client, ana)
    assert after["status"] != "needs_care"
    assert not [r for r in after["reasons"] if r["signal"] == "tone"]
    assert after["set_aside"] == [{"id": reason["id"], "message": reason["message"]}]
    # It stays that way when the same messages are read again.
    _again(client, ana)
    assert _health(client, ana)["status"] == after["status"]
    assert _another_browser(client).delete(path).status_code == 404
    assert client.delete(path).status_code == 204
    assert _health(client, ana)["status"] == "needs_care"
    assert client.delete(path).status_code == 404


@patch("scripts.meetingbaas_api.leave_meeting_bot", return_value=True)
@patch("core.process.terminate_process_gracefully", return_value=True)
@patch("app.routes.start_pipecat_process")
@patch("app.routes.create_meeting_bot", return_value="mock-bot-id")
def test_a_reason_that_rests_on_a_call_too_can_be_marked(
    _create_bot, start_process, _terminate, _leave_bot, client, phone, reader, monkeypatch
):
    start_process.return_value = MagicMock()
    monkeypatch.setattr(health, "is_current", lambda row, imported, now: True)
    # In touch every two days until four weeks ago; only the call since then
    # keeps them from drifting.
    now = datetime.now(timezone.utc)
    phone.messages[ANA] = [
        ChatMessage(f"w{n}", n % 2 == 0, (now - timedelta(days=days)).isoformat(), "Lovely")
        for n, days in enumerate(range(40, 27, -2))
    ]
    reader.warm = True
    ana = _ana(client)
    _ready(client, ana)
    assert _health(client, ana)["status"] == "needs_care"
    talk_id = _create_talk(client, partner_name="Ana", partner_id=ana)
    client.post(f"/talks/{talk_id}/start", json={"meeting_url": MEETING_URL})
    assert client.post(f"/talks/{talk_id}/end").status_code == 200
    seen = _health(client, ana)
    assert seen["status"] == "steady"
    reason = next(r for r in seen["reasons"] if r["signal"] == "tone")
    assert reason["counts"] is True
    path = f"/partners/{ana}/status/{reason['id']}/not-right"
    assert client.post(path).status_code == 204
    after = _health(client, ana)
    assert after["set_aside"] == [{"id": reason["id"], "message": reason["message"]}]


def test_the_status_word_is_only_noted(client, phone, reader):
    ana = _ana(client)
    _ready(client, ana)
    before = _health(client, ana)
    path = f"/partners/{ana}/status/status-{before['status']}/not-right"
    assert client.post(path).status_code == 204
    after = _health(client, ana)
    assert after["status_noted"] is True
    assert (after["status"], after["reason"]) == (before["status"], before["reason"])
    assert client.delete(path).status_code == 204
    assert _health(client, ana)["status_noted"] is False
    assert client.post(f"/partners/{ana}/status/anything/not-right").status_code == 404


def test_marking_never_hides_or_changes_that_someone_may_be_at_risk(client, phone, reader):
    ana = _ana(client)
    insight = _ready(client, ana)["insight"]
    reason = next(r for r in _health(client, ana)["reasons"] if r["signal"] == "tone")
    # Everything that can be marked, marked.
    client.post(f"/partners/{ana}/keep-in-mind/{insight['id']}/hide")
    client.post(f"/partners/{ana}/status/{reason['id']}/not-right")
    client.post(f"/partners/{ana}/status/status-needs_care/not-right")
    reader.safety = True
    assert _again(client, ana)["safety"] is True
    at_risk = _health(client, ana)
    assert at_risk["status"] == "not_shown"
    assert at_risk["set_aside"] == [] and at_risk["status_noted"] is False
    assert _glance(client, ana)["safety"] is True
    # The insight can't be put away any more, from a page still open either.
    hide = f"/partners/{ana}/keep-in-mind/{insight['id']}/hide"
    assert client.post(hide).status_code == 404
    # And none of it can be marked while it stands.
    line = health.assess(health.Evidence(safety=True, name="Ana")).reasons[0]
    for item in (line.id, reason["id"], "status-needs_care"):
        path = f"/partners/{ana}/status/{item}/not-right"
        assert client.post(path).status_code == 404
    assert at_risk["reasons"][0]["id"] == line.id
    assert _health(client, ana) == at_risk
